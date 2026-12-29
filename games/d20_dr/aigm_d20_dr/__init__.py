"""d20_dr: roll a d20, add an ability modifier, meet a difficulty rating (D-122).

Characters have five ability modifiers, HP and a luck pool. A test succeeds when d20 plus
the ability is at least the DR the AI as GM picked in words. In a fight only player
characters roll: to attack, and to defend when a foe attacks. Exactly 0 HP rolls on the
pack's 0-HP table; below 0 is death. The pack holds every number that is the book's, and
the book's own words (D-122); no book text is in this repo.
"""

from __future__ import annotations

import copy
from collections.abc import Iterator, Mapping
from dataclasses import replace
from pathlib import Path

from aigm.core import CLOCK_TARGET
from aigm.dice import Dice
from aigm.pipeline.orders import ORDERED
from aigm.ruleset import (
    DANGER_WORDS,
    JSON,
    Action,
    AttackRecord,
    Bar,
    CardDie,
    CardHealth,
    CardPart,
    CardVersus,
    Choice,
    ClockUnit,
    CreationStep,
    Foe,
    FoeTurn,
    IntentError,
    Panel,
    Pick,
    Resolution,
    RollCard,
    SheetView,
    StateDelta,
    StoryOnly,
    UnknownTargetError,
)
from aigm_d20_dr import (
    aims,
    casting,
    creation,
    crew,
    effects,
    features,
    fight,
    growth,
    hexes,
    panel,
    seafight,
    shanty,
    sheet,
    sheet_view,
    ships,
    voyage,
    yard,
)
from aigm_d20_dr.gear import Weapon
from aigm_d20_dr.ground import (
    FIELD,
    UNIT,
    Ground,
    Point,
    Shifts,
    begin,
    check,
    next_round,
    place_of,
)
from aigm_d20_dr.landfight import Charts
from aigm_d20_dr.magic import Effect
from aigm_d20_dr.pack import ABILITIES, RulesPack, load_rules_pack
from aigm_d20_dr.sea import HEADINGS, STORES, Sea
from aigm_d20_dr.sheet import Changes

PACK_FIELDS = {"place": {FIELD: check}}
"""See :func:`aigm.registry.pack_fields`."""
MOVE_SCHEMA: JSON = {
    "description": "Move in a fight without attacking: toward someone, behind or onto something, "
    "or, with no params, away from every foe. An attack walks up to its target by itself.",
    "properties": {
        "kind": {"const": "move"},
        "params": {
            "properties": {
                "toward": {
                    "type": "string",
                    "description": "The exact ID of who to move closer to.",
                },
                "behind": {
                    "type": "string",
                    "description": "What to take cover behind, named as in fight_board.",
                },
                "onto": {
                    "type": "string",
                    "description": "What to climb onto, named as in fight_board.",
                },
            },
        },
    },
}
ORDER_SCHEMA: JSON = {
    "description": "A standing order in a fight to companions or crew who fight beside the party "
    "(allies in fight_board). The actor is the character who gives it, never the one who gets "
    "it, and it is not listed in `also`. They follow it on their own turn until a new one. It "
    "costs the actor nothing. Anything else asked of a companion is no order of this kind.",
    "properties": {
        "kind": {"const": "order"},
        "params": {
            "required": ["order", "to"],
            "properties": {
                "order": {
                    "enum": list(aims.ORDERS),
                    "description": "attack someone, hold the spot where they stand, protect "
                    "the actor, keep_distance from the foes, or fall_back from the fight.",
                },
                "to": {"type": "string", "description": "everyone, crew, or one's exact ID."},
                "target": {"type": "string", "description": "For attack: the foe's exact ID."},
            },
        },
    },
}
LANDING_SCHEMA: JSON = {
    "description": "Aboard their own ship: some of the crew go ashore with the party and will "
    "fight beside it, or with count 0 go back aboard. Not in a fight.",
    "properties": {
        "kind": {"const": "landing_party"},
        "params": {
            "properties": {
                "count": {
                    "type": "integer",
                    "minimum": 0,
                    "maximum": ships.MOST_ASHORE,
                    "description": "How many, if the player said.",
                }
            }
        },
    },
}
SEA_FIGHT_ACTIONS = ("ship_turn", "crew_morale", "sing")
MAGIC_TESTS = (
    "use_relic",
    "cast_ritual",
    "pray",
    "cast_spell",
    "use_power",
)  # their Spirit tests take luck
"""What may be done in a sea fight: the ship's turn, and a morale test the GM calls."""
CODE_ONLY = (
    *ABILITIES,
    *casting.SHEET_KEYS,
    "hp",
    "max_hp",
    "luck",
    "luck_die",
    "armor",
    "damage",
    "morale",
    "dead",
    "out_until",
    "bleeding",
    "injuries",
    "scars",
    "unfed_days",
    "treatment_uses",
    "danger",
    "fled",
    "surrendered",
    "morale_tested",
    "loaded",
    "reloading",
    "broken_weapons",
    "armor_item",
    "hat_broken",
    "attacks",
    "per_round",
    "dr_to_hit",
    "dr_to_defend",
    "foe_kind",
    "leader",
    "rise",
    "terrify",
    "effects",
    "conditions",
    "class",
    creation.CALLING,
    growth.RISEN,
    "features",
    "feature_text",
    "coins",
    "own_ship",
    "captain",
    crew.HAND_OF,
)
"""Sheet entries a model may not create; the rules set them (issue #315)."""
NOT_FIGHTERS = ("place", "item")
DEFAULT_HP = 6
REST_KINDS = ("short", "long")


SENTENCES = {"minor": (10, 1), "serious": (50, 7), "grave": (200, 30)}
ERRAND_ABILITIES = {"ask": "presence", "buy": "presence", "scout": "agility", "deliver": "agility"}
"""The ability a person sent off on an errand rolls, by kind (D-149)."""
ERRAND_DR = 12
"""What the law asks for a crime of each size: a fine in silver and days in the cells."""


class D20DR:
    id = "d20_dr"
    name = "d20 against a difficulty"
    version = "0.1.0"

    def __init__(self, pack: RulesPack) -> None:
        self.pack = pack
        self._words = {d.text: d.dr for d in pack.difficulty}
        self._normal = next(
            (d.text for d in pack.difficulty if d.dr == pack.normal_dr), pack.difficulty[0].text
        )

    # --- sheets -----------------------------------------------------------------------

    def character_schema(self) -> JSON:
        low, high = self.pack.ability_range
        ability = {"type": "integer", "minimum": low, "maximum": high}
        return {
            "type": "object",
            "required": ["name", "hp", "max_hp", "luck", "luck_die", *ABILITIES],
            "properties": {
                "name": {"type": "string"},
                **dict.fromkeys(ABILITIES, ability),
                "hp": {"type": "integer", "minimum": 0},
                "max_hp": {"type": "integer", "minimum": 1},
                "luck": {"type": "integer", "minimum": 0},
                "luck_die": {"type": "integer", "minimum": 1},
                "armor": {"type": "integer", "minimum": 0, "maximum": 3},
                "damage": {"type": "string"},
                "morale": {"type": ["integer", "null"]},
                "dead": {"type": "boolean"},
                "out_until": {"type": "integer", "minimum": 0},
                "bleeding": {"type": ["object", "null"]},
                "injuries": {"type": "array"},
                "scars": {"type": "array", "items": {"type": "string"}},
                "conditions": {"type": "array", "items": {"type": "string"}},
                "unfed_days": {"type": "integer", "minimum": 0},
                "items": {
                    "type": "object",
                    "additionalProperties": {"type": "integer", "minimum": 1},
                },
                "coins": {
                    "type": "object",
                    "properties": {"silver": {"type": "integer", "minimum": 0}},
                    "additionalProperties": False,
                },
                "class": {"type": "string"},
            },
        }

    # --- creation (issue #482) ---------------------------------------------------------

    def creation_steps(self, draft: JSON) -> list[CreationStep]:
        if not self.pack.creation.classes:
            return []
        return creation.steps(self.pack.creation, self.pack, draft)

    def apply_creation_choice(self, draft: JSON, step: str, choice: str, dice: Dice) -> JSON:
        return creation.apply(self.pack.creation, self.pack, draft, step, choice, dice)

    def roll_rest(self, draft: JSON, dice: Dice) -> JSON:
        return creation.roll_rest(self.pack.creation, self.pack, draft, dice)

    def finish(self, draft: JSON) -> JSON:
        return creation.finish(self.pack.creation, self.pack, draft)

    def join_late(self, sheet: JSON, state: JSON, dice: Dice) -> tuple[JSON, list[str]]:
        """Nothing to catch up on until getting better is built (issue #487)."""
        return sheet, []

    def coin_units(self) -> dict[str, int]:
        return {"silver": 1}

    def order_test(self, actor: str, companion: str) -> Action | None:
        """A risky order is a presence test (D-146)."""
        return Action("test", actor, {"ability": "presence"})

    def errand(self, person: str, kind: str, state: JSON, dice: Dice) -> tuple[str, str]:
        """A d20 plus the person's ability for the kind against DR 12: 4 short is a lead,
        a natural 20 is done and a natural 1 has them caught (D-149)."""
        ability = ERRAND_ABILITIES.get(kind, "presence")
        value = state["entities"].get(person, {}).get(ability)
        bonus = value if type(value) is int else 0
        (roll,) = dice.roll(1, 20, label=f"errand: {kind}")
        if roll == 1:
            outcome = "held"
        elif roll == 20 or roll + bonus >= ERRAND_DR:
            outcome = "done"
        else:
            outcome = "part" if roll + bonus >= ERRAND_DR - 4 else "failed"
        return outcome, f"rolled {roll}{bonus:+d} against DR {ERRAND_DR}"

    def hired(self, person: str, state: JSON) -> bool:
        """These rules keep no hires (D-149)."""
        return False

    def task_action(self, actor: str, roll: str) -> Action | None:
        """A task's try is an ordinary test of the ability (D-145)."""
        return Action("test", actor, {"ability": roll}) if roll in ABILITIES else None

    def task_points(
        self, actor: str, points: Mapping[str, int], state: JSON, most: bool = False
    ) -> list[StateDelta] | None:
        """HP a task's try costs, never to 0 (D-145)."""
        have = state["entities"].get(actor, {}).get("hp")
        if set(points) != {"hp"} or type(have) is not int:
            return None
        if have - points["hp"] < 1 and not most:
            return None
        left = max(have - points["hp"], min(have, 1))
        return [StateDelta("set", actor, "hp", left)] if left != have else []

    def task_time(
        self, actor: str, amount: int, state: JSON, dice: Dice
    ) -> tuple[list[StateDelta], list[str]]:
        """Time passes; these rules read timed effects from the clock itself (D-145)."""
        return [StateDelta("add", CLOCK_TARGET, "", amount)], []

    def sentence(self, size: str) -> tuple[int, int]:
        """The law's fine in silver and the days in the cells (D-143); our own amounts."""
        fine, days = SENTENCES.get(size, SENTENCES["minor"])
        return fine, days * sheet.DAY

    def new_character(self, spec: JSON) -> JSON:
        low, high = self.pack.ability_range
        scores = {}
        for name in ABILITIES:
            value = spec.get(name, 0)
            scores[name] = max(low, min(high, value if type(value) is int else 0))
        hp = spec.get("hp")
        luck_die = spec.get("luck_die")
        return sheet.new_sheet(
            str(spec.get("name") or "Nameless"),
            scores,
            hp if type(hp) is int else DEFAULT_HP + scores["toughness"],
            luck_die if type(luck_die) is int and luck_die > 0 else 2,
        )

    def sheet_view(self, character: JSON) -> SheetView:
        """The character sheet's layout (D-157)."""
        return sheet_view.view(self.pack, character, self.sheet_facts(character))

    def sheet_facts(self, character: JSON) -> tuple[tuple[str, str], ...]:
        """An optional class with its kinds and main class, and spells with their ranks,
        in the words the rules use elsewhere."""
        facts: list[tuple[str, str]] = []
        calling = character.get(creation.CALLING)
        classes = self.pack.creation.classes
        if isinstance(calling, dict) and calling.get("class") in classes:
            kinds = [str(k) for k in calling.get("kinds") or ()]
            facts.append((classes[calling["class"]].name, ", ".join(kinds) or "-"))
            base = classes.get(str(character.get("class", "")))
            if base is not None and base.id != calling["class"]:
                facts.append(("Main class", base.name))
        known = character.get(casting.SPELL_RANKS)
        if isinstance(known, dict) and known:
            facts.append(("Spells", ", ".join(f"{n} (rank {r})" for n, r in known.items())))
        soaked = casting.last_wet(character)
        held = features.held(self.pack.features, character)
        alive = not sheet.is_dead(character)
        if alive and type(soaked) is int and any(f.dries_out for f, _ in held):
            # Death comes at the dawn after the last dry day; the screen counts days from 1.
            day = soaked + casting.dry_days(character) + 2
            facts.append(("Seawater", f"Needed before dawn of day {day}, or death"))
        gift = character.get(casting.GIFT)
        if isinstance(gift, str) and gift:
            facts.append(("Ritual from the spirits", gift))
        return tuple(facts)

    def health(self, character: JSON) -> tuple[int, int] | None:
        current, most = sheet.hp(character), sheet.max_hp(character)
        if current is None:
            return None
        return current, max(current, most or current)

    def clock_units(self) -> tuple[ClockUnit, ...]:
        return (
            ClockUnit("round", sheet.ROUND),
            ClockUnit("minute", sheet.MINUTE),
            ClockUnit("hour", sheet.HOUR),
            ClockUnit("day", sheet.DAY),
        )

    # --- actions ----------------------------------------------------------------------

    def action_schema(self) -> JSON:
        ability = {
            "enum": list(ABILITIES),
            "description": "The ability tested: "
            + "; ".join(f"{a}: {self.pack.abilities[a].text}" for a in ABILITIES),
        }
        upgrades = self.pack.sea.upgrades if self.pack.sea is not None else {}
        upgrade = {
            **({"enum": list(upgrades)} if upgrades else {"type": "string"}),
            "description": "The upgrade's id: "
            + "; ".join(
                f"{u.id}: {u.name}" + (f" ({u.text})" if u.text else "") for u in upgrades.values()
            ),
        }
        hands = self.pack.sea.specialists if self.pack.sea is not None else {}
        specialist = {
            **({"enum": list(hands)} if hands else {"type": "string"}),
            "description": "The specialist's id: "
            + "; ".join(
                f"{h.id}: {h.name}" + (f" ({h.text})" if h.text else "") for h in hands.values()
            ),
        }
        milestones = list(self.pack.levels.milestones) if self.pack.levels else []
        milestone = {**({"enum": milestones} if milestones else {"type": "string"})}
        magic = self.pack.magic
        relics, rituals = (magic.relics, magic.rituals) if magic is not None else ({}, {})
        relic = {**({"enum": list(relics)} if relics else {"type": "string"})}
        prayers = magic.prayers if magic is not None else {}
        prayer = {**({"enum": list(prayers)} if prayers else {"type": "string"})}
        spells = magic.spells if magic is not None else {}
        spell = {**({"enum": list(spells)} if spells else {"type": "string"})}
        powers = magic.powers if magic is not None else {}
        power = {**({"enum": list(powers)} if powers else {"type": "string"})}
        ritual = {**({"enum": list(rituals)} if rituals else {"type": "string"})}
        targets = {"type": "array", "items": {"type": "string"}}
        songs = self.pack.sea.shanties if self.pack.sea is not None else {}
        song = {
            **({"enum": list(songs)} if songs else {"type": "string"}),
            "description": "The shanty's id: "
            + "; ".join(f"{h.id}: {h.name}" for h in songs.values()),
        }
        difficulty = {
            "enum": list(self._words),
            "default": self._normal,
            "description": "How hard it is, judged from the scene. "
            f"Most things are {self._normal!r}.",
        }
        reason = {"type": "string", "description": "Why it is this hard, in a few plain words."}
        target = {"type": "string", "description": "The ID of the character."}
        return {
            "oneOf": [
                {
                    "description": "A risky or uncertain attempt whose outcome matters.",
                    "properties": {
                        "kind": {"const": "test"},
                        "params": {
                            "required": ["ability"],
                            "properties": {
                                "ability": ability,
                                "difficulty": difficulty,
                                "reason": reason,
                            },
                        },
                    },
                },
                {
                    "description": "Attack someone with the weapon in hand (or bare "
                    "hands). A ranged weapon shoots; a gun must be loaded.",
                    "properties": {
                        "kind": {"const": "attack"},
                        "params": {
                            "required": ["target"],
                            "properties": {
                                "target": target,
                                "close": {
                                    "type": "boolean",
                                    "default": False,
                                    "description": "True when the target is within a few "
                                    "steps (about 10 feet). With a fight_board, code decides.",
                                },
                            },
                        },
                    },
                },
                *(
                    [MOVE_SCHEMA, ORDER_SCHEMA, LANDING_SCHEMA]
                    if self.pack.movement is not None
                    else []
                ),
                {
                    "description": "Reload the gun in hand: one step of its reloading. Uses "
                    "no shot until it is fired.",
                    "properties": {"kind": {"const": "reload"}, "params": {"properties": {}}},
                },
                {
                    "description": "Take a carried weapon in hand (a dropped one picked "
                    "up, or a swap). The one in hand goes back to the pack.",
                    "properties": {
                        "kind": {"const": "wield"},
                        "params": {
                            "required": ["weapon"],
                            "properties": {"weapon": {"type": "string"}},
                        },
                    },
                },
                {
                    "description": "Take command of the ship the party is aboard: it "
                    "becomes the party's ship and this character its captain.",
                    "properties": {"kind": {"const": "take_command"}, "params": {"properties": {}}},
                },
                {
                    "description": "Sail the party's ship for one day. The first day of a "
                    "voyage names where it is bound (to: a known place, by name or id), "
                    "its length in map hexes judged "
                    "from the map or the story, and the compass heading; later days only "
                    "continue it.",
                    "properties": {
                        "kind": {"const": "sail"},
                        "params": {
                            "properties": {
                                "to": {"type": "string"},
                                "hexes": {"type": "integer"},
                                "heading": {"enum": list(HEADINGS)},
                                "reason": {"type": "string"},
                            },
                        },
                    },
                },
                {
                    "description": "Test the crew's morale (2d6 + crew skill) when the GM "
                    "calls for it: a ship raises the black, shots are fired, a crit, the hull "
                    "below a third, being boarded, the rum running out.",
                    "properties": {"kind": {"const": "crew_morale"}, "params": {"properties": {}}},
                },
                {
                    "description": "Take on stores for the party's ship in port, in days "
                    "for the whole crew.",
                    "properties": {
                        "kind": {"const": "provision"},
                        "params": {
                            "properties": {store: {"type": "integer"} for store in STORES},
                        },
                    },
                },
                {
                    "description": "Mend the party's ship (work: hull, sails, armor or careen; by: "
                    "crew or shipwright; days of hull work). The crew mends the hull to half "
                    "at sea; a shipwright, sails, armor or careening need port.",
                    "properties": {
                        "kind": {"const": "repair_ship"},
                        "params": {
                            "properties": {
                                "work": {"enum": list(yard.WORKS)},
                                "by": {"enum": list(yard.BY)},
                                "days": {"type": "integer"},
                            },
                        },
                    },
                },
                {
                    "description": "Buy a shipwright's upgrade for the party's ship in port "
                    "(once each).",
                    "properties": {
                        "kind": {"const": "upgrade_ship"},
                        "params": {"properties": {"upgrade": upgrade}},
                    },
                },
                {
                    "description": "Load (slots above 0) or unload (below 0) cargo slots on "
                    "the party's ship; what it is worth is the GM's call.",
                    "properties": {
                        "kind": {"const": "stow_cargo"},
                        "params": {
                            "properties": {
                                "slots": {"type": "integer"},
                                "what": {"type": "string"},
                            },
                        },
                    },
                },
                {
                    "description": "Use a relic the character carries (its power works, "
                    "then a Spirit test). Name the targets when it has any.",
                    "properties": {
                        "kind": {"const": "use_relic"},
                        "params": {"properties": {"relic": relic, "targets": targets}},
                    },
                },
                {
                    "description": "Say a prayer the character knows, from the day's "
                    "prayers. It takes the action; some need a Spirit test. Name the targets "
                    "when it has any.",
                    "properties": {
                        "kind": {"const": "pray"},
                        "params": {"properties": {"prayer": prayer, "targets": targets}},
                    },
                },
                {
                    "description": "Use a power one of the character's features gives "
                    "(some once a night, hour or day). It takes the action; some need a "
                    "Spirit test. Name the targets when it has any.",
                    "properties": {
                        "kind": {"const": "use_power"},
                        "params": {"properties": {"power": power, "targets": targets}},
                    },
                },
                {
                    "description": "Cast a spell the character knows, at its rank, from "
                    "the casts left before sunset. It takes the action; some need a Spirit "
                    "test. Name the targets when it has any.",
                    "properties": {
                        "kind": {"const": "cast_spell"},
                        "params": {"properties": {"spell": spell, "targets": targets}},
                    },
                },
                {
                    "description": "Cast a ritual the character knows: a Spirit test from "
                    "the day's casts (a ritual the spirits brought today needs no test "
                    "and uses no cast). "
                    "time: action, minute (DR -2) or hour (DR -4); duress: "
                    "DR added when pressed; blood: HP spent, DR -1 each; helper: the id of "
                    "another caster here who knows it and casts too (they test as well). "
                    "A failure brings a mishap.",
                    "properties": {
                        "kind": {"const": "cast_ritual"},
                        "params": {
                            "properties": {
                                "ritual": ritual,
                                "targets": targets,
                                "time": {"enum": list(casting.TIMES)},
                                "duress": {"type": "integer"},
                                "blood": {"type": "integer"},
                                "helper": {"type": "string"},
                            },
                        },
                    },
                },
                {
                    "description": "The character learns a ritual (from a tome, a teacher "
                    "or the story).",
                    "properties": {
                        "kind": {"const": "learn_ritual"},
                        "params": {"properties": {"ritual": ritual}},
                    },
                },
                {
                    "description": "The crew sings a shanty it knows (a crew skill test; "
                    "1 + the captain's Spirit songs a day). Some need a sea fight, an enemy "
                    "ship (target) or a hex side (side).",
                    "properties": {
                        "kind": {"const": "sing"},
                        "params": {
                            "properties": {
                                "shanty": song,
                                "target": {"type": "string"},
                                "side": {"enum": list(hexes.FACINGS)},
                            },
                        },
                    },
                },
                {
                    "description": "The party ship's crew learns a shanty.",
                    "properties": {
                        "kind": {"const": "learn_shanty"},
                        "params": {"properties": {"shanty": song}},
                    },
                },
                {
                    "description": "A specialist joins (add) or leaves (remove) the party "
                    "ship's crew, such as a quartermaster or a master gunner.",
                    "properties": {
                        "kind": {"const": "crew_specialist"},
                        "params": {"properties": {"add": specialist, "remove": specialist}},
                    },
                },
                {
                    "description": "Something that lifts the crew's spirits: a prize taken, "
                    "or shore leave in port.",
                    "properties": {
                        "kind": {"const": "crew_event"},
                        "params": {"properties": {"event": {"enum": list(yard.EVENTS)}}},
                    },
                },
                {
                    "description": "Divide plunder (in silver) in equal shares among the "
                    "crew and the party; the captain may take more shares.",
                    "properties": {
                        "kind": {"const": "share_plunder"},
                        "params": {
                            "properties": {
                                "silver": {"type": "integer"},
                                "captain_shares": {"type": "integer"},
                            },
                        },
                    },
                },
                {
                    "description": "The party ship's whole turn in a sea fight, or the turn "
                    "that starts one against an enemy ship: the captain's moves and the "
                    "crew's orders (D-124). Ram is the turn's only order. Board ends the sea "
                    "fight and lashes the ships together: the crews fight on as people, and "
                    "only a cast_off turn, once no one is fighting, frees the ship. "
                    "For repair, `mend` is what the player wants mended, if they said: "
                    "hull only when they mean the hull itself, not a leak. "
                    "For something_else, say `what`; for turn_wind (a specialist, or a character "
                    "whose ritual commands the weather, named in `by`), the `side` the wind "
                    "blows from and its `speed` (-1, 0 or 1); with the ritual also "
                    "the `sky`, and what is left out stays as it is. "
                    "Big ships' guns may be ordered once for each PC firing them.",
                    "properties": {
                        "kind": {"const": "ship_turn"},
                        "params": {
                            "properties": {
                                "target": {"type": "string"},
                                "environment": {"type": "string"},
                                "winds": {
                                    "type": "boolean",
                                    "description": "Roll for changing winds this round, "
                                    "when the story calls for it. Where the setting has "
                                    "a climate, its weather decides instead.",
                                },
                                "moves": {"type": "array", "items": {"enum": list(seafight.MOVES)}},
                                "orders": {
                                    "type": "array",
                                    "items": {
                                        "type": "object",
                                        "required": ["order"],
                                        "properties": {
                                            "order": {"enum": list(seafight.ORDERS)},
                                            "target": {"type": "string"},
                                            "by": {"type": "string"},
                                            "what": {"type": "string"},
                                            "mend": {"enum": list(seafight.MENDS)},
                                            "side": {"enum": list(hexes.FACINGS)},
                                            "speed": {"type": "integer"},
                                            "sky": {"enum": list(seafight.SKIES)},
                                        },
                                    },
                                },
                            },
                        },
                    },
                },
                {
                    "description": "Try to break free of whatever holds the character "
                    "(entangled, grabbed and the like).",
                    "properties": {"kind": {"const": "escape"}, "params": {"properties": {}}},
                },
                {
                    "description": "Rest: a short breather or a long night's rest. "
                    "Not while anyone is fighting.",
                    "properties": {
                        "kind": {"const": "rest"},
                        "params": {
                            "required": ["length"],
                            "properties": {"length": {"enum": list(REST_KINDS)}},
                        },
                    },
                },
                {
                    "description": "Treat someone's wounds with a carried kit: stops "
                    "bleeding and poison, heals a little.",
                    "properties": {
                        "kind": {"const": "treat"},
                        "params": {"required": ["target"], "properties": {"target": target}},
                    },
                },
                {
                    "description": "The GM's call: the party gets better after one of "
                    "these moments, now just past. Give the moment and why. Not in a fight.",
                    "properties": {
                        "kind": {"const": "level_up"},
                        "params": {
                            "required": ["milestone", "reason"],
                            "properties": {
                                "milestone": milestone,
                                "reason": {"type": "string"},
                            },
                        },
                    },
                },
                {
                    "description": "Roll how a creature whose attitude is uncertain reacts "
                    "on meeting the party.",
                    "properties": {
                        "kind": {"const": "reaction"},
                        "params": {"required": ["target"], "properties": {"target": target}},
                    },
                },
            ],
            **self._foe_kinds(),
        }

    def _foe_kinds(self) -> JSON:
        """The foe kinds the intent AI picks from on a foe's first fight (D-054)."""
        foes = self.pack.gear.foes
        if not foes:
            return {}
        return {
            "foe_kinds": {
                "description": "Give each foe's `kind` on its first fight: one of these, "
                "by what the foe is. Its creature word is shown for each.",
                "enum": list(foes),
                "creatures": {kind: foe.creature for kind, foe in foes.items()},
            }
        }

    def resolve(self, action: Action, state: JSON, dice: Dice) -> Resolution:
        changes = Changes(state)
        if action.actor not in changes:
            raise UnknownTargetError(action.actor)
        handler = {
            "test": self._test,
            "attack": self._attack,
            "rest": self._rest,
            "treat": self._treat,
            "reaction": self._reaction,
            "reload": self._reload,
            "wield": self._wield,
            "take_command": self._take_command,
            "sail": self._sail,
            "crew_morale": self._crew_morale,
            "provision": self._provision,
            "repair_ship": self._repair_ship,
            "upgrade_ship": self._upgrade_ship,
            "stow_cargo": self._stow_cargo,
            "crew_event": self._crew_event,
            "crew_specialist": self._crew_specialist,
            "sing": self._sing,
            "use_relic": self._use_relic,
            "cast_ritual": self._cast_ritual,
            "learn_ritual": self._learn_ritual,
            "level_up": self._level_up,
            "pray": self._pray,
            "cast_spell": self._cast_spell,
            "use_power": self._use_power,
            "learn_shanty": self._learn_shanty,
            "share_plunder": self._share_plunder,
            "ship_turn": self._ship_turn,
            "escape": self._escape,
            "move": self._move,
            "end_turn": self._end_turn,
            "order": self._order,
            "landing_party": self._landing_party,
        }.get(action.kind)
        if handler is None:
            raise ValueError(f"unknown action kind {action.kind!r}")
        fight_now = state.get("fight")
        if (
            isinstance(fight_now, dict)
            and fight_now.get("sea")
            and action.kind not in SEA_FIGHT_ACTIONS
        ):
            who = changes.name(action.actor)
            return Resolution(False, f"{who} is in a sea fight: give the ship's turn (D-124)")
        _bleed_out(changes)
        reason = self._cannot_act(action.actor, changes)
        if action.kind == "rest" and not sheet.is_dead(changes[action.actor]):
            reason = None  # time passes for those out cold, so they can wake
        if reason and fight_now and fight_now.get("sea") and action.kind == "ship_turn":
            aboard = [pc for pc in panel.party_here(state, action.actor) if pc in changes]
            if all(self._cannot_act(pc, changes) for pc in aboard):
                # No one aboard can act, yet the enemy and the sea still do.
                action, reason = replace(action, params={}), None
                changes.notes.append("No one aboard can act: the ship drifts.")
        if reason:
            return Resolution(False, reason, deltas=changes.deltas)
        bled = list(changes.deltas)
        changes.acted = _acted_before(state, action)
        start = len(dice.log)
        result = handler(action, state, changes, dice)
        if bled and result.deltas[: len(bled)] != bled:
            result = replace(result, deltas=bled + list(result.deltas))
        # How many deltas are this action's own, so a luck choice replaces only those.
        own = {"own": len(result.deltas), "rolls": fight.rolls_since(dice, start)}
        return replace(result, details={**result.details, **own})

    def _difficulty(self, params: JSON) -> tuple[str, int]:
        word = params.get("difficulty", self._normal)
        if word not in self._words:
            raise IntentError(f"unknown difficulty {word!r}")
        return word, self._words[word]

    def _test(
        self,
        action: Action,
        state: JSON,
        changes: Changes,
        dice: Dice,
        over: fight.Overrides | None = None,
    ) -> Resolution:
        ability = action.params.get("ability")
        if ability not in ABILITIES:
            raise IntentError(f"unknown ability {ability!r}")
        word, dr = self._difficulty(action.params)
        rows: list[list[str]] = [["Difficulty", f"{word} (DR {dr})"]]
        reason = action.params.get("reason")
        if isinstance(reason, str) and reason.strip():
            rows.append(["Why", reason.strip()])
        strike = fight.test(self.pack, changes, action.actor, ability, dr, dice, rows, over)
        ok = strike.d20 + strike.modifier >= strike.dr
        name = self.pack.abilities[ability].name
        who = changes.name(action.actor)
        return Resolution(
            success=ok,
            summary=f"{who} {'passes' if ok else 'fails'} a {name} test ({word})",
            deltas=changes.deltas,
            details={"test": _test_record(name, strike), "slip": rows},
        )

    def _first_fight(self, changes: Changes, foe: Foe, dice: Dice) -> None:
        """Give a character with no HP its fight numbers: its kind's sheet from the pack
        (D-054), else numbers from its danger word (D-033)."""
        char = changes[foe.id]
        if sheet.hp(char) is not None:
            return
        name = changes.name(foe.id)
        kind = self.pack.gear.foes.get(foe.kind or "")
        if kind is not None:
            values = fight.foe_values(kind, max(1, sheet.roll(dice, kind.hp, f"{name} HP")))
            for key, value in values.items():
                changes.set(foe.id, key, value)
            if kind.text:
                changes.notes.append(f"{name} is a {kind.kind}: {kind.text}")
            return
        word = foe.danger if foe.danger in DANGER_WORDS else "normal"
        danger = self.pack.danger[word]
        hp = max(1, sheet.roll(dice, danger.hp, f"{name} HP"))
        changes.set(foe.id, "hp", hp)
        changes.set(foe.id, "max_hp", hp)
        changes.set(foe.id, "morale", danger.morale)
        changes.set(foe.id, "armor", danger.armor)
        changes.set(foe.id, "damage", str(danger.damage))
        changes.set(foe.id, "danger", word)

    def _pcs(self, state: JSON, actor: str) -> list[str]:
        return list(state.get("party") or []) or [actor]

    def _attack(
        self,
        action: Action,
        state: JSON,
        changes: Changes,
        dice: Dice,
        over: fight.Overrides | None = None,
    ) -> Resolution:
        target = action.params.get("target")
        if not isinstance(target, str):
            raise IntentError("attack target must be an ID")
        if target not in changes:
            raise UnknownTargetError(target)
        if changes[target].get("kind") in NOT_FIGHTERS or target == action.actor:
            raise IntentError("that can't be attacked")
        who, whom = changes.name(action.actor), changes.name(target)
        weapon = fight.weapon_in_hand(self.pack, changes[action.actor])
        if (
            weapon is not None
            and weapon.gun
            and weapon.name not in (changes[action.actor].get("loaded") or ())
        ):
            return Resolution(False, f"{who}'s {weapon.name} is not loaded")
        ground = self.ground(changes, state.get("fight"), panel.party_here(state, action.actor))
        close = action.params.get("close") is True
        if ground is not None:
            self._get_at(changes, ground, action.actor, target)
            changes.deltas.append(StateDelta("set", "@fight", "", ground.into(state["fight"])))
            close = self._up_close(ground, weapon, action.actor, target)
        shifts = self._hand_shifts(changes, ground, action.actor, target)
        danger = next((f for f in action.foes if f.id == target), Foe(target))
        self._first_fight(changes, danger, dice)
        strike = fight.player_attack(
            self.pack,
            changes,
            action.actor,
            target,
            dice,
            target_is_pc=target in self._pcs(state, action.actor),
            close=close,
            over=over,
            ground=shifts,
        )
        is_pc = target in self._pcs(state, action.actor)
        more = list(
            self._more_attacks(changes, action.actor, target, dice, strike, is_pc, close, shifts)
        )
        told = [  # the roll card shows the first attack and tells the others below it
            f"Next attack: d20 {s.d20} {s.modifier:+d} vs DR {s.dr}, {_struck(s)}." for s in more
        ]
        changes.notes.extend(f"{who}'s {line[0].lower()}{line[1:]}" for line in told)
        total = sum(s.damage for s in (strike, *more) if s.hit)
        turn = {"hit": strike.hit or any(s.hit for s in more), "damage": total}
        return Resolution(
            success=strike.hit,
            summary=f"{who} attacks {whom}: " + "; then ".join(_struck(s) for s in (strike, *more)),
            deltas=changes.deltas,
            details={
                "test": _test_record(
                    self.pack.abilities[
                        "presence" if weapon and weapon.ranged else "strength"
                    ].name,
                    strike,
                ),
                "soak": strike.soak,
                "slip": strike.rows,
                "notes": changes.notes,
                "attack": {"name": who, "target": whom, **turn},
                # Always written, so a luck spend that ends the turn sooner clears them.
                "first": {"hit": strike.hit, "damage": strike.damage} if more else None,
                "more": told,
            },
        )

    def _more_attacks(
        self,
        changes: Changes,
        actor: str,
        target: str,
        dice: Dice,
        last: fight.Strike,
        is_pc: bool,
        close: bool,
        shifts: Shifts,
    ) -> Iterator[fight.Strike]:
        """The extra attacks a condition gives in a turn, at the same target while it
        stands and the weapon is ready; a fumble ends the turn. Each is made as it is asked
        for."""
        for n in range(2, fight.attacks_a_turn(self.pack, changes[actor], changes.clock) + 1):
            if last.fumble:
                break
            weapon = fight.weapon_in_hand(self.pack, changes[actor])
            if weapon is not None and weapon.gun:
                if weapon.name not in (changes[actor].get("loaded") or ()):
                    break
            if not all(sheet.can_fight(changes[e], changes.clock) for e in (actor, target)):
                break
            last = fight.player_attack(
                self.pack,
                changes,
                actor,
                target,
                fight.Labelled(dice, f"(attack {n})"),
                target_is_pc=is_pc,
                close=close,
                ground=shifts,
            )
            yield last

    # --- moving in a fight (D-432) ----------------------------------------------------

    def ground(self, changes: Changes, fight_now: JSON | None, party: list[str]) -> Ground | None:
        """The place of a land fight and who stands where; ``None`` where the setting gives
        none."""
        move, here = self.pack.movement, (fight_now or {}).get("place")
        shapes = changes[here].get(FIELD) if here in changes else None
        if move is None or not fight_now or shapes is None:
            return None

        heroes, party = party, [*party, *(fight_now.get("allies") or ())]

        def up(eid: str) -> bool:
            if eid not in changes:
                return False
            if eid in heroes:
                return sheet.awake(changes[eid], changes.clock)
            return self._standing(changes, eid)

        return Ground(move, place_of(shapes), fight_now, party, up)

    def steps_left(self, changes: Changes, ground: Ground, eid: str) -> int:
        """Feet ``eid`` can still walk this round: none while a condition holds them."""
        held = fight.held(self.pack, changes[eid], changes.clock)
        return 0 if held else ground.left(eid)

    def _hand_shifts(
        self, changes: Changes, ground: Ground | None, actor: str, target: str
    ) -> Shifts:
        """What the ground does to an attack with what ``actor`` has in hand (D-432)."""
        if ground is None:
            return ()
        return ground.shifts(actor, target, fight.hand_shoots(self.pack, changes[actor]))

    def _up_close(self, ground: Ground, weapon: Weapon | None, actor: str, target: str) -> bool:
        return (
            weapon is not None
            and weapon.close_range > 0
            and ground.in_range(actor, target, weapon.close_range)
        )

    def _get_at(self, changes: Changes, ground: Ground, actor: str, target: str) -> None:
        """Walk the attacker to where the weapon in hand gets at the target, or refuse with
        the reason. A shot is taken from where they stand."""
        who, whom = changes.name(actor), changes.name(target)
        limit = fight.hand_feet(self.pack, ground.move, changes[actor])
        if ground.in_range(actor, target, limit):
            return
        weapon = fight.weapon_in_hand(self.pack, changes[actor])
        away = ground.feet(actor, target)
        if weapon is not None and weapon.ranged:
            if limit is not None and away > limit:
                raise IntentError(
                    f"{whom} is {away} {UNIT} away: the {weapon.name} reaches {limit} {UNIT}"
                )
            raise IntentError(f"{who} has no clear shot at {whom}: something is in the way")
        steps = self.steps_left(changes, ground, actor)
        if ground.close_in(actor, target, [limit], steps):
            changes.notes.append(f"{who} closes in on {whom}.")
            return
        if held := fight.held(self.pack, changes[actor], changes.clock):
            raise IntentError(f"{whom} is out of reach, and {who} is {held} and can't move")
        if away - (limit or 0) <= steps:
            raise IntentError(f"{who} can't get to {whom} this turn: the way is too long or barred")
        raise IntentError(
            f"{whom} is out of reach: {away} {UNIT} away, with {steps} {UNIT} of movement left "
            "this turn"
        )

    def _move(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        """Walk toward someone, behind or onto something, or away from every foe, with the
        movement left this round. It rolls nothing, and the round goes on after it."""
        if not state.get("fight"):
            raise StoryOnly("moving about needs no rules outside a fight")
        actor = action.actor
        who = changes.name(actor)
        ground = self.ground(changes, state["fight"], panel.party_here(state, actor))
        if ground is None or actor not in ground.at:
            return Resolution(True, f"{who} moves")
        if held := fight.held(self.pack, changes[actor], changes.clock):
            raise IntentError(f"{who} is {held} and can't move")
        steps = ground.left(actor)
        if not steps:
            raise IntentError(f"{who} has no movement left this turn")
        toward = action.params.get("toward")
        behind, onto = action.params.get("behind"), action.params.get("onto")
        if behind or onto:
            found = ground.covers(actor, steps) if behind else ground.tops(actor, steps)
            wanted = _plain(str(behind or onto))
            thing = next((name for name in found if _plain(name) == wanted), wanted)
            spot = found.get(thing)
            told = f"takes cover behind the {thing}" if behind else f"climbs onto the {thing}"
            if spot is None:
                way = f"take cover behind the {thing}" if behind else f"climb onto the {thing}"
                raise IntentError(f"{who} can't {way} with {steps} {UNIT} of movement left")
            if spot == ground.at[actor]:
                raise IntentError(f"{who} is already behind the {thing}")
        elif toward is not None:
            if toward not in ground.at or toward == actor:
                raise UnknownTargetError(str(toward))
            whom = changes.name(toward)
            if not ground.feet(actor, toward):
                raise IntentError(f"{who} is already next to {whom}")
            spot = self.step_to(changes, ground, actor, toward)
            if spot is None:
                raise IntentError(f"{who} finds no way closer to {whom}")
            told = f"moves closer to {whom}"
        else:
            spot = ground.away(actor, steps)
            if spot is None:
                raise IntentError(f"{who} has nowhere farther from the foes to go")
            told = "moves away from the foes"
        ground.go(actor, spot, steps)
        if toward is not None and (away := ground.feet(actor, toward)):
            told += f", now {away} {UNIT} away"
        delta = StateDelta("set", "@fight", "", ground.into(state["fight"]))
        return Resolution(True, f"{who} {told}", [*changes.deltas, delta], {"moving": True})

    def step_to(self, changes: Changes, ground: Ground, actor: str, whom: str) -> Point | None:
        """Where a move toward ``whom`` ends: where the weapon in hand gets at them, or as far
        as the walk goes. Who is there already goes all the way."""
        steps = self.steps_left(changes, ground, actor)
        limit = fight.hand_feet(self.pack, ground.move, changes[actor])
        if ground.in_range(actor, whom, limit):
            limit = ground.move.melee
        spot = ground.spot_for(actor, whom, [limit], steps)
        return spot or ground.toward(actor, whom, steps)

    def _end_turn(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        """The button that ends the round for a hero who has moved and does nothing more."""
        if not state.get("fight"):
            raise StoryOnly("there is no turn to end outside a fight")
        return Resolution(True, f"{changes.name(action.actor)} ends the turn", changes.deltas)

    def _order(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        """Give companions and crew a standing order (D-432). It rolls nothing and costs
        nothing, and a hero gives at most one a round."""
        fight_now = state.get("fight")
        if not fight_now:
            raise StoryOnly("companions need no standing orders outside a fight")
        params, actor = action.params, action.actor
        allies = list(fight_now.get("allies") or ())
        to, given = params.get("to"), {}
        if actor in allies:  # the one who got the order was named as who gives it
            to, actor = actor, self._pcs(state, actor)[0]
            given = {"round": fight_now.get("round")}
        ground = self.ground(changes, fight_now, panel.party_here(state, actor))
        if ground is None:
            raise IntentError("companions and crew take these orders only in a place with a layout")
        who, order, target = changes.name(actor), params.get("order"), params.get("target")
        if order not in aims.ORDERS:
            raise IntentError(f"unknown order {order!r}")
        if actor in (fight_now.get("ordered") or ()):
            raise IntentError(panel.ordered(who))
        standing = ground.standing()
        if to in ("everyone", "crew"):
            hands = crew.deckhands(changes)
            told = [a for a in allies if a in standing and (to == "everyone" or a in hands)]
        else:
            if to in changes and to not in allies and crew.refuses(changes[to]):
                raise IntentError(
                    f"{changes.name(to)} refuses to fight: {crew.why_not(changes[to])}"
                )
            told = [a for a in allies if a in standing and a == to]
        if not told:
            raise IntentError("nobody there can take that order now")
        if order == aims.ATTACK and (target not in standing or target in ground.party):
            raise UnknownTargetError(str(target))
        orders = dict(fight_now.get("orders") or {})
        for ally in told:
            orders[ally] = {"aim": order, "by": actor, **given}
            if order == aims.ATTACK:
                orders[ally]["on"] = target
            elif order == aims.HOLD:
                orders[ally]["post"] = list(ground.at[ally])
            elif order == aims.PROTECT:
                orders[ally]["ward"] = actor
        whom = changes.name(str(target)) if order == aims.ATTACK else who
        does = panel.order_words(order, whom, many=len(told) > 1)
        text = f"{_listed([changes.name(a) for a in told])} {does}"
        given_by = [*(fight_now.get("ordered") or ()), actor]
        fight_now = {**fight_now, "orders": orders, "ordered": given_by}
        delta = StateDelta("set", "@fight", "", fight_now)
        card = {"title": "Order", "outcome": f"{text}. {who} can still act."}
        details = {"moving": True, "cards": [card]}
        return Resolution(True, f"{who} orders: {text}", [*changes.deltas, delta], details)

    def _landing_party(
        self, action: Action, state: JSON, changes: Changes, dice: Dice
    ) -> Resolution:
        here, block = self._own_ship(action, state, changes)
        if self.pack.movement is None or state.get("fight"):
            raise IntentError("none of the crew can go ashore now")
        count = crew.land(changes, here, block, action.params.get("count"))
        crowd = f"{count} of {changes.name(here)}'s crew"
        done = f"{crowd} go ashore with the party" if count else "The crew stay aboard"
        return Resolution(True, done, deltas=changes.deltas)

    def _escape(
        self,
        action: Action,
        state: JSON,
        changes: Changes,
        dice: Dice,
        over: fight.Overrides | None = None,
    ) -> Resolution:
        """Test to end a condition that holds the character, such as being entangled."""
        char = changes[action.actor]
        who = changes.name(action.actor)
        held = [
            self.pack.gear.conditions[c]
            for c in effects.active(char, changes.clock)
            if c in self.pack.gear.conditions and self.pack.gear.conditions[c].escape
        ]
        if not held:
            return Resolution(False, f"{who} is not held by anything")
        condition = held[0]
        assert condition.escape is not None
        ability, dr = condition.escape
        rows: list[list[str]] = [["Escape", condition.name]]
        # The hold's own DR penalty doesn't count against breaking it.
        strike = fight.test(
            self.pack, changes, action.actor, ability, dr - condition.dr, dice, rows, over
        )
        ok = strike.d20 + strike.modifier >= strike.dr
        if ok:
            sheet.lift_condition(changes, action.actor, condition.name)
        name = self.pack.abilities[ability].name
        return Resolution(
            ok,
            f"{who} {'breaks free of' if ok else 'fails to escape'} being {condition.name}",
            deltas=changes.deltas,
            details={"test": _test_record(name, strike), "slip": rows},
        )

    def _reload(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        char = changes[action.actor]
        who = changes.name(action.actor)
        weapon = fight.weapon_in_hand(self.pack, char)
        if weapon is None or not weapon.gun:
            return Resolution(False, f"{who} has no gun in hand to reload")
        if weapon.name in (char.get("loaded") or ()):
            return Resolution(False, f"{who}'s {weapon.name} is already loaded")
        if not sheet.carries(char, self.pack.gear.shot):
            return Resolution(False, f"{who} has no {self.pack.gear.shot} left")
        needed = features.reload_actions(self.pack.features, char) or weapon.reload
        done = (char.get("reloading") or {}).get(weapon.name, 0) + 1
        if done >= needed:
            changes.set(action.actor, "reloading", {})
            changes.set(action.actor, "loaded", [*(char.get("loaded") or []), weapon.name])
            summary = f"{who} reloads the {weapon.name}"
        else:
            changes.set(action.actor, "reloading", {weapon.name: done})
            summary = f"{who} is reloading the {weapon.name} ({done} of {needed})"
        return Resolution(True, summary, deltas=changes.deltas)

    def _wield(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        char = changes[action.actor]
        who = changes.name(action.actor)
        asked = str(action.params.get("weapon", ""))
        key = sheet.carried_key(char, (asked,))
        known = {name.lower(): w for name, w in self.pack.gear.weapons.items()}
        weapon = known.get((key or "").lower())
        if key is None or weapon is None:
            return Resolution(False, f"{who} carries no weapon called {asked!r}")
        sheet.use_item(changes, action.actor, key)
        old = char.get("weapon")
        if old:
            items = dict(changes[action.actor].get("items") or {})
            items[old] = items.get(old, 0) + 1
            changes.set(action.actor, "items", items)
        changes.set(action.actor, "weapon", weapon.name)
        return Resolution(True, f"{who} takes the {weapon.name} in hand", deltas=changes.deltas)

    def _take_command(
        self, action: Action, state: JSON, changes: Changes, dice: Dice
    ) -> Resolution:
        who = changes.name(action.actor)
        here = ships.ship_place(state, (state.get("scene") or {}).get("location"))
        if here is None or ships.block(state["entities"][here], self.pack.ships) is None:
            return Resolution(False, f"{who} is not aboard a ship")
        if state.get("fight"):
            return Resolution(False, f"{who} can't take command mid-fight")
        for pc in self._pcs(state, action.actor):
            if pc in changes:
                changes.set(pc, "own_ship", here)
                changes.set(pc, "captain", pc == action.actor)
        name = changes.name(here)
        return Resolution(True, f"{who} takes command of {name}", deltas=changes.deltas)

    def _own_ship(self, action: Action, state: JSON, changes: Changes) -> tuple[str, JSON]:
        """The party's ship the actor is aboard, outside any fight, or ``IntentError``."""
        who = changes.name(action.actor)
        here = ships.ship_place(state, (state.get("scene") or {}).get("location"))
        if here is None or changes[action.actor].get("own_ship") != here:
            raise IntentError(f"{who} is not aboard the party's ship")
        block = ships.block(changes[here], self.pack.ships) or {}
        if block.get("sunk"):
            raise IntentError(f"{changes.name(here)} lies on the sea bed")
        return here, block

    def _sail(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        if self.pack.sea is None:
            raise IntentError("this game has no sea travel")
        here, block = self._own_ship(action, state, changes)
        if state.get("fight"):
            return Resolution(False, f"{changes.name(here)} can't sail on mid-fight")
        if block.get("boarded"):
            return Resolution(False, f"{changes.name(here)} is lashed to another ship")
        if block["hp"] <= 0:
            return Resolution(False, f"{changes.name(here)} is a derelict and can't sail")
        if block.get("broken"):
            why = f"{changes.name(here)}'s crew has broken and takes no orders"
            return Resolution(False, why)
        crew.back(changes, here)
        voyage.sail_day(self.pack.sea, changes, here, block, action.params, dice)
        summary = f"{changes.name(here)} sails for a day"
        return Resolution(True, summary, deltas=changes.deltas, details={"notes": changes.notes})

    def _crew_morale(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        here, block = self._own_ship(action, state, changes)
        ok = voyage.morale(self.pack.sea, changes, here, block, dice, by=action.actor)
        summary = f"{changes.name(here)}'s crew {'holds' if ok else 'breaks'}"
        return Resolution(ok, summary, deltas=changes.deltas, details={"notes": changes.notes})

    def _provision(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        here, block = self._own_ship(action, state, changes)
        in_port = yard.in_port(changes, here)
        if state.get("fight") or isinstance(block.get("voyage"), dict) or not in_port:
            # In port: moored at a location (a town, a cove), not out in a sea region.
            return Resolution(False, f"{changes.name(here)} takes on stores only in port")
        voyage.provision(changes, here, action.params)
        summary = f"{changes.name(here)} takes on stores"
        return Resolution(True, summary, deltas=changes.deltas, details={"notes": changes.notes})

    def _at_rest(self, action: Action, state: JSON, changes: Changes) -> tuple[str, JSON, Sea]:
        """The party's ship, outside a fight and not lashed to another, or ``IntentError``."""
        sea = self.pack.sea
        if sea is None:
            raise IntentError("this game has no ships at sea")
        here, block = self._own_ship(action, state, changes)
        if state.get("fight"):
            raise IntentError(f"{changes.name(here)} is in a fight")
        if block.get("boarded"):
            raise IntentError(f"{changes.name(here)} is lashed to another ship")
        return here, block, sea

    def _done(self, here: str, what: str, changes: Changes) -> Resolution:
        summary = f"{changes.name(here)}: {what}"
        return Resolution(True, summary, deltas=changes.deltas, details={"notes": changes.notes})

    def _repair_ship(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        here, block, sea = self._at_rest(action, state, changes)
        yard.mend(sea.repair, changes, here, block, action.params)
        return self._done(here, "repairs", changes)

    def _upgrade_ship(
        self, action: Action, state: JSON, changes: Changes, dice: Dice
    ) -> Resolution:
        here, block, sea = self._at_rest(action, state, changes)
        yard.upgrade(sea.upgrades, changes, here, block, action.params)
        return self._done(here, "an upgrade", changes)

    def _stow_cargo(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        here, block, _ = self._at_rest(action, state, changes)
        yard.stow(changes, here, block, action.params)
        return self._done(here, "cargo", changes)

    def _magic_here(self, state: JSON, actor: str) -> tuple[set[str], list[str]]:
        here = {*((state.get("scene") or {}).get("present") or ()), actor}
        return here, self._pcs(state, actor)

    def _ready_targets(
        self, action: Action, changes: Changes, dice: Dice, table: Mapping[str, Effect]
    ) -> None:
        """Give a harmful power's targets with no HP yet their fight numbers, as a first
        attack would."""
        asked = [action.params.get(k) for k in ("relic", "ritual", "prayer", "spell", "power")]
        name = casting.find(table, next((a for a in asked if a), None))
        if name is None or table[name].effect != "harm":
            return
        for target in action.params.get("targets") or ():
            if isinstance(target, str) and target in changes and target != action.actor:
                if changes[target].get("kind") not in NOT_FIGHTERS:
                    found = next((f for f in action.foes if f.id == target), Foe(target))
                    self._first_fight(changes, found, dice)

    def _magic_result(
        self, ok: bool, summary: str, changes: Changes, strike: fight.Strike | None
    ) -> Resolution:
        details: JSON = {"notes": changes.notes}
        if strike is not None:  # a Spirit test that luck can change
            details["test"] = _test_record(self.pack.abilities["spirit"].name, strike)
        return Resolution(ok, summary, deltas=changes.deltas, details=details)

    def _use_relic(
        self,
        action: Action,
        state: JSON,
        changes: Changes,
        dice: Dice,
        over: fight.Overrides | None = None,
    ) -> Resolution:
        if self.pack.magic is not None:
            self._ready_targets(action, changes, dice, self.pack.magic.relics)
        here, party = self._magic_here(state, action.actor)
        ok, strike = casting.use_relic(
            self.pack, changes, action.actor, action.params, dice, here, party, over
        )
        summary = f"{changes.name(action.actor)} uses a relic"
        return self._magic_result(ok, summary, changes, strike)

    def _cast_ritual(
        self,
        action: Action,
        state: JSON,
        changes: Changes,
        dice: Dice,
        over: fight.Overrides | None = None,
    ) -> Resolution:
        if state.get("fight") and action.params.get("time", "action") != "action":
            raise IntentError("in a fight a ritual takes an action, not a minute or an hour")
        if self.pack.magic is not None:
            self._ready_targets(action, changes, dice, self.pack.magic.rituals)
        here, party = self._magic_here(state, action.actor)
        ok, strike = casting.cast(
            self.pack, changes, action.actor, action.params, dice, here, party, over
        )
        who = changes.name(action.actor)
        summary = (
            f"{who} has no rituals left today"
            if ok is None
            else f"{who} casts a ritual" + ("" if ok else ", and it fails")
        )
        return self._magic_result(bool(ok), summary, changes, strike)

    def _pray(
        self,
        action: Action,
        state: JSON,
        changes: Changes,
        dice: Dice,
        over: fight.Overrides | None = None,
    ) -> Resolution:
        if self.pack.magic is not None:
            self._ready_targets(action, changes, dice, self.pack.magic.prayers)
        here, party = self._magic_here(state, action.actor)
        ok, strike = casting.pray(
            self.pack, changes, action.actor, action.params, dice, here, party, over
        )
        who = changes.name(action.actor)
        summary = (
            f"{who} has no prayers left today"
            if ok is None
            else f"{who} prays" + ("" if ok else ", unanswered")
        )
        name = casting.find(self.pack.magic.prayers, action.params.get("prayer")) or "Prayer"
        return self._daily_result(ok, summary, changes, strike, name)

    def _cast_spell(
        self,
        action: Action,
        state: JSON,
        changes: Changes,
        dice: Dice,
        over: fight.Overrides | None = None,
    ) -> Resolution:
        magic = self.pack.magic
        name = casting.find(magic.spells, action.params.get("spell")) if magic else None
        rank = (changes[action.actor].get(casting.SPELL_RANKS) or {}).get(name) if name else None
        if magic is not None and name is not None and type(rank) is int:
            ranks = magic.spells[name]
            now = {name: ranks[max(1, min(rank, len(ranks))) - 1]}
            self._ready_targets(action, changes, dice, now)
        here, party = self._magic_here(state, action.actor)
        ok, strike = casting.cast_spell(
            self.pack, changes, action.actor, action.params, dice, here, party, over
        )
        who = changes.name(action.actor)
        summary = (
            f"{who} has no spells left until the next sunset"
            if ok is None
            else f"{who} casts a spell" + ("" if ok else ", and it fizzles")
        )
        return self._daily_result(ok, summary, changes, strike, name or "Spell")

    def _use_power(
        self,
        action: Action,
        state: JSON,
        changes: Changes,
        dice: Dice,
        over: fight.Overrides | None = None,
    ) -> Resolution:
        if self.pack.magic is not None:
            self._ready_targets(action, changes, dice, self.pack.magic.powers)
        here, party = self._magic_here(state, action.actor)
        ok, strike = casting.use_power(
            self.pack, changes, action.actor, action.params, dice, here, party, over
        )
        name = casting.find(self.pack.magic.powers, action.params.get("power")) or "Power"
        who = changes.name(action.actor)
        summary = (
            f"{who} can't use {name} again yet"
            if ok is None
            else f"{who} uses {name}" + ("" if ok else ", and it fails")
        )
        return self._daily_result(ok, summary, changes, strike, name)

    def _daily_result(
        self,
        ok: bool | None,
        summary: str,
        changes: Changes,
        strike: fight.Strike | None,
        name: str,
    ) -> Resolution:
        """A prayer or spell: the slip names it, not the day's roll, and shows its test."""
        done = self._magic_result(bool(ok), summary, changes, strike)
        done.details["test_label"] = name
        if strike is not None:
            spirit = self.pack.abilities["spirit"].name
            row = [spirit, f"{strike.d20 + strike.modifier} against DR {strike.dr}"]
            done.details["slip"] = [row]
        return done

    def _learn_ritual(
        self, action: Action, state: JSON, changes: Changes, dice: Dice
    ) -> Resolution:
        found = casting.learn(self.pack, changes, action.actor, action.params.get("ritual"))
        summary = f"{changes.name(action.actor)} learns {found}"
        return Resolution(True, summary, deltas=changes.deltas, details={"notes": changes.notes})

    def _level_up(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        levels = self.pack.levels
        if levels is None:
            raise IntentError("this game has no levelling up")
        moment = growth.milestone(levels, action.params.get("milestone"))
        if not str(action.params.get("reason") or "").strip():
            raise IntentError("say why the party gets better now")
        if state.get("fight"):
            raise IntentError("no one gets better in the middle of a fight")
        pcs = [p for p in self._pcs(state, action.actor) if p in changes]
        living = [p for p in pcs if not sheet.is_dead(changes[p])]
        slip = []
        for pc in living:
            parts = growth.level_up(self.pack, levels, changes, pc, dice)
            parts += growth.find(self.pack, levels, changes, pc, dice)
            slip.append([changes.name(pc), ", ".join(parts) or "no change"])
        details = {"notes": changes.notes, "test_label": "Getting better", "slip": slip}
        summary = f"The party gets better: {moment}"
        return Resolution(True, summary, deltas=changes.deltas, details=details)

    def _sing(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        sea = self.pack.sea
        if sea is None:
            raise IntentError("this game has no ships at sea")
        here, block = self._own_ship(action, state, changes)
        if block.get("broken"):
            return Resolution(False, f"{changes.name(here)}'s crew has broken and won't sing")
        fight_now = state.get("fight")
        sail = None
        if isinstance(fight_now, dict) and fight_now.get("sea"):
            sail = seafight.Sail(
                self.pack, sea, changes, copy.deepcopy(fight_now), dice, {here: action.actor}
            )
        elif fight_now:
            return Resolution(False, "no one sings shanties in a fight on deck")
        pcs = [pc for pc in panel.party_here(state, action.actor) if pc in changes]
        ok = shanty.sing(sea, changes, here, block, pcs, action.params, dice, sail, by=action.actor)
        if sail is not None:
            ended = seafight.over(sail)  # a song can end it; no round passes
            changes.deltas.append(StateDelta("set", "@fight", "", None if ended else sail.fight))
            if ended:
                changes.notes.append("The sea fight is over.")
        summary = f"{changes.name(here)}'s crew sings" + ("" if ok else ", badly")
        return Resolution(ok, summary, deltas=changes.deltas, details={"notes": changes.notes})

    def _learn_shanty(
        self, action: Action, state: JSON, changes: Changes, dice: Dice
    ) -> Resolution:
        here, block, sea = self._at_rest(action, state, changes)
        shanty.learn(sea, changes, here, block, action.params.get("shanty"))
        return self._done(here, "a new shanty", changes)

    def _crew_specialist(
        self, action: Action, state: JSON, changes: Changes, dice: Dice
    ) -> Resolution:
        here, block, sea = self._at_rest(action, state, changes)
        add, drop = action.params.get("add"), action.params.get("remove")
        known = {k.casefold(): k for k in sea.specialists} | {
            h.name.casefold(): h.id for h in sea.specialists.values()
        }
        asked = add if add is not None else drop
        sid = known.get(str(asked).strip().casefold()) if asked is not None else None
        if (add is None) == (drop is None) or sid is None:
            names = ", ".join(sea.specialists) or "none in this game"
            raise IntentError(f"add or remove one specialist: {names}")
        held = list(block.get("specialists") or [])
        name = sea.specialists[sid].name
        if add is not None:
            if sid in held:
                raise IntentError(f"{changes.name(here)} already has a {name}")
            held.append(sid)
        elif sid not in held:
            raise IntentError(f"{changes.name(here)} has no {name}")
        else:
            held.remove(sid)
        changes.set(here, "ship", {**dict(changes[here].get("ship") or {}), "specialists": held})
        verb = "joins" if add is not None else "leaves"
        changes.notes.append(f"A {name} {verb} the crew of {changes.name(here)}.")
        return self._done(here, f"a {name} {verb}", changes)

    def _crew_event(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        here, _, sea = self._at_rest(action, state, changes)
        event = action.params.get("event")
        if event == "shore_leave" and not yard.in_port(changes, here):
            raise IntentError("shore leave is taken in port")
        yard.crew_event(sea.spirits, changes, here, event)
        return self._done(here, "the crew's spirits", changes)

    def _share_plunder(
        self, action: Action, state: JSON, changes: Changes, dice: Dice
    ) -> Resolution:
        here, block, sea = self._at_rest(action, state, changes)
        pcs = [pc for pc in self._pcs(state, action.actor) if pc in changes]
        yard.share_plunder(sea.spirits, changes, here, block, pcs, action.params)
        return self._done(here, "the plunder is divided", changes)

    def _ship_turn(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        sea = self.pack.sea
        if sea is None or not self.pack.ships:
            raise IntentError("this game has no sea fights")
        who, params = changes.name(action.actor), action.params
        here = ships.ship_place(state, (state.get("scene") or {}).get("location"))
        if here is None or changes[action.actor].get("own_ship") != here:
            return Resolution(False, f"{who} is not aboard the party's ship")
        crew.back(changes, here)
        mine = ships.block(changes[here], self.pack.ships) or {}
        if mine.get("sunk"):
            return Resolution(False, f"{changes.name(here)} lies on the sea bed")
        fight_now = state.get("fight")
        orders = params.get("orders") if isinstance(params.get("orders"), list) else []
        cast_off = any(isinstance(o, dict) and o.get("order") == "cast_off" for o in orders)
        if mine.get("boarded") or cast_off:
            return self._lashed(here, mine.get("boarded"), cast_off, fight_now, changes)
        pcs = [pc for pc in panel.party_here(state, action.actor) if pc in changes]
        if fight_now and not fight_now.get("sea"):
            return Resolution(False, f"{who} is in a fight on deck, not at the helm")
        able = [pc for pc in pcs if self._cannot_act(pc, changes) is None]
        _, picked = seafight.check_turn(params, able, seafight.extra_orders(sea, mine))
        seafight.check_mend(picked, mine, changes.name(here))
        started = not fight_now
        if not fight_now:
            target = params.get("target")
            enemy = ships.ship_place(state, target)
            if enemy is None or enemy != target or enemy == here:
                raise IntentError("name the enemy ship to start a sea fight")
            enemy_block = ships.block(changes[enemy], self.pack.ships)
            if enemy_block is None:
                raise IntentError(f"{target} has no ship type")
            if enemy_block.get("sunk"):
                raise IntentError(f"{changes.name(enemy)} has already sunk")
            if enemy_block.get("boarded"):
                raise IntentError(f"{changes.name(enemy)} is lashed to another ship")
            env = params.get("environment")
            fight_now = seafight.start(
                sea,
                here,
                [enemy],
                pcs,
                env if isinstance(env, str) else None,
                dice,
                state.get("weather"),
            )
            changes.notes.append(f"A sea fight with {changes.name(enemy)} begins.")
        sail = seafight.Sail(
            self.pack, sea, changes, copy.deepcopy(fight_now), dice, {here: action.actor}
        )
        sail.fight["aboard"] = {here: pcs}
        if started and any("terrifying" in sail.traits(f) for f in sail.fight["foes"]):
            sail.fight["terrified"] = True  # until the crew passes a morale test
        weathered = False  # the weather's harm stands whatever the party then orders
        if sea.wind and "wind" in sail.fight:
            weathered = True
            if params.get("winds") is True and not sail.fight.get("climate"):
                seafight.change_winds(sail)
            elif (sail.fight.get("weather") or {}).get("effect") == "storm":
                seafight.storm(sail)
            else:
                weathered = False
        party_first = seafight.initiative(sail, here)
        foes = [f for f in sail.fight["foes"] if sail.afloat(f)]
        if not party_first:
            changes.notes.append("The enemy acts first.")
            for foe in foes:
                seafight.enemy_turn(sail, foe, here)
        if not sail.afloat(here):
            pass
        elif party_first and not weathered:
            rolled = len(dice.log)
            try:
                seafight.party_turn(sail, action.actor, params, able)
            except IntentError as exc:
                if len(dice.log) == rolled:
                    raise  # nothing rolled yet: the player can fix the turn
                changes.notes.append(f"The crew can't carry out the orders: {exc}.")
        elif sail.derelict(here) and (weathered or not party_first):
            changes.notes.append(f"{changes.name(here)} is a derelict: the turn is lost.")
        else:
            try:  # the enemy's shots stand even when they spoil the party's plan
                seafight.party_turn(sail, action.actor, params, able)
            except IntentError as exc:
                changes.notes.append(f"The crew can't carry out the orders: {exc}.")
        if party_first:
            for foe in foes:
                seafight.enemy_turn(sail, foe, here)
        going = seafight.end_round(sail)
        changes.tick(1)
        if going and "wind" in sail.fight:
            seafight.follow(sail, state.get("weather"))
        changes.deltas.append(StateDelta("set", "@fight", "", sail.fight if going else None))
        if not going and not sail.fight.get("boarded"):
            changes.notes.append("The sea fight is over.")
        else:
            changes.notes.append(seafight.snapshot(sail))
        summary = f"{who} commands the ship's turn"
        return Resolution(True, summary, deltas=changes.deltas, details={"notes": changes.notes})

    def _lashed(
        self, here: str, other: object, cast_off: bool, fight_now: object, changes: Changes
    ) -> Resolution:
        """A ship lashed to another after boarding takes no turn until it casts off."""
        name = changes.name(here)
        if not isinstance(other, str):
            raise IntentError(f"{name} is not lashed to any ship")
        other_name = changes.name(other) if other in changes else other
        if not cast_off:
            why = f"{name} is lashed to {other_name}: the crews fight hand to hand, or cast off"
            return Resolution(False, why)
        if fight_now:
            return Resolution(False, f"{name} can't cast off while the fight goes on")
        seafight.dealt_with(changes, [here, other])
        held = dict(changes[here].get("ship") or {})
        changes.set(here, "ship", {**held, "boarded": None})
        if other in changes and isinstance(changes[other].get("ship"), dict):
            theirs = dict(changes[other]["ship"])
            if theirs.get("boarded") == here:
                changes.set(other, "ship", {**theirs, "boarded": None})
        changes.tick(1)
        summary = f"{name} casts off from {other_name}"
        return Resolution(True, summary, deltas=changes.deltas, details={"notes": [summary + "."]})

    def _rest(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        length = action.params.get("length")
        if length not in REST_KINDS:
            raise IntentError(f"unknown rest {length!r}")
        if state.get("fight"):
            return Resolution(False, f"{changes.name(action.actor)} can't rest mid-fight")
        rest = self.pack.rest
        resters = [
            pc
            for pc in self._pcs(state, action.actor)
            if pc in changes and not sheet.is_dead(changes[pc])
        ]
        lines = []
        if length == "short":
            changes.tick(rest.short_minutes * sheet.MINUTE)
            for pc in resters:
                if features.no_rest_heal(self.pack.features, changes[pc]):
                    lines.append(f"{changes.name(pc)} can't heal by resting")
                    continue
                gained = sheet.heal(
                    changes, pc, sheet.roll(dice, rest.short_heal, "short rest", by=pc)
                )
                lines.append(f"{changes.name(pc)} heals {gained}")
        else:
            changes.tick(rest.long_hours * sheet.HOUR)
            for pc in resters:
                lines.append(self._night(changes, pc, dice))
        return Resolution(
            True,
            f"A {length} rest: " + "; ".join(lines),
            deltas=changes.deltas,
            details={"rest": length, "notes": changes.notes},
        )

    def _night(self, changes: Changes, pc: str, dice: Dice) -> str:
        """A long rest for one character: food, sickness, healing and luck."""
        rest = self.pack.rest
        char = changes[pc]
        name = changes.name(pc)
        food = sheet.carried_key(char, rest.food)
        unfed = char.get("unfed_days", 0)
        unfed = unfed if type(unfed) is int else 0
        sickly = {*rest.sick, *(c.name for c in self.pack.gear.conditions.values() if c.sick)}
        sick = [c for c in effects.active(char, changes.clock) if c in sickly]
        if food is not None:
            sheet.use_item(changes, pc, food)
            if unfed:
                changes.set(pc, "unfed_days", 0)
            unfed = 0
        else:
            unfed += 1
            changes.set(pc, "unfed_days", unfed)
        if sick:
            loss = sheet.roll(dice, rest.sick_loss, f"{name} sickness")
            sheet.take_damage(changes, pc, loss, dice, self.pack, pc=True, spec=rest.sick_loss)
            line = f"{name} is {', '.join(sick)} and loses {loss} HP"
        elif food is None:
            line = f"{name} has nothing to eat and heals nothing"
            if unfed > rest.starving_after:
                loss = sheet.roll(dice, rest.starving_loss, f"{name} starving")
                spec = rest.starving_loss
                sheet.take_damage(changes, pc, loss, dice, self.pack, pc=True, spec=spec)
                line = f"{name} is starving and loses {loss} HP"
        elif features.no_rest_heal(self.pack.features, char):
            line = f"{name} eats but can't heal by resting"
        else:
            gained = sheet.heal(
                changes, pc, sheet.roll(dice, rest.long_heal, f"{name} rest", by=pc)
            )
            line = f"{name} eats and heals {gained}"
        if changes[pc].get("luck") == 0 and not sheet.is_dead(changes[pc]):
            die = changes[pc].get("luck_die")
            if type(die) is int and die > 0:
                (luck,) = dice.roll(1, die, label=f"{name} luck", by=pc)
                changes.set(pc, "luck", luck)
                line += f", and regains {luck} luck"
        return line

    def _treat(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        target = action.params.get("target")
        if not isinstance(target, str):
            raise IntentError("treat target must be an ID")
        if target not in changes:
            raise UnknownTargetError(target)
        treatment = self.pack.treatment
        actor = changes[action.actor]
        kit = sheet.carried_key(actor, treatment.items)
        who, whom = changes.name(action.actor), changes.name(target)
        if kit is None:
            return Resolution(False, f"{who} has nothing to treat wounds with")
        if sheet.is_dead(changes[target]):
            return Resolution(False, f"{whom} is beyond help")
        uses = actor.get("treatment_uses")
        if type(uses) is not int or uses <= 0:
            presence = sheet.ability(actor, "presence", changes.clock)
            uses = max(1, treatment.uses + presence)
        uses -= 1
        if uses:
            changes.set(action.actor, "treatment_uses", uses)
        else:
            changes.set(action.actor, "treatment_uses", 0)
            sheet.use_item(changes, action.actor, kit)
        if changes[target].get("bleeding"):
            changes.set(target, "bleeding", None)
        held = effects.active(changes[target], changes.clock)
        cured = [c for c in held if c in treatment.cures]
        for condition in cured:  # lasting and timed alike
            sheet.lift_condition(changes, target, condition)
        cures = f", ends {', '.join(cured)}" if cured else ""
        if features.no_rest_heal(self.pack.features, changes[target]):
            healed = f"{whom} can't heal this way"  # stopping bleeding and cures still work
        else:
            gained = sheet.heal(
                changes, target, sheet.roll(dice, treatment.heal, "treatment", by=action.actor)
            )
            healed = f"heals {gained}"
        return Resolution(
            True,
            f"{who} treats {whom} with {kit}: {healed}{cures}",
            deltas=changes.deltas,
        )

    def _reaction(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        target = action.params.get("target")
        if not isinstance(target, str):
            raise IntentError("reaction target must be an ID")
        if target not in changes:
            raise UnknownTargetError(target)
        rolls = dice.roll(2, 6, label=f"{changes.name(target)} reaction")
        reaction = self.pack.reaction_for(sum(rolls))
        changes.set(target, "reaction", reaction.text)
        return Resolution(
            True,
            f"{changes.name(target)} reacts: {reaction.text}",
            deltas=changes.deltas,
            details={"reaction": {"roll": sum(rolls), "text": reaction.text}},
        )

    # --- fights -----------------------------------------------------------------------

    def resolve_attacks(
        self,
        action: Action,
        resolution: Resolution | None,
        state: JSON,
        dice: Dice,
        phase: str = "after",
    ) -> Resolution:
        base = resolution or Resolution(success=True, summary="")
        changes, attacks, _ = self._round(action, base, state, dice, phase, ask=False)
        details: JSON = {**base.details}
        if attacks or action.foes:
            details["defender"] = changes.name(action.actor)
            details["attacks"] = [*details.get("attacks", []), *attacks]
        notes = [*base.details.get("notes", []), *changes.notes]
        if notes:
            details["notes"] = notes
        if changes.cards:
            details["cards"] = [*details.get("cards", []), *changes.cards]
        if changes.blows:
            details["blows"] = [*details.get("blows", []), *changes.blows]
        return Resolution(base.success, base.summary, [*base.deltas, *changes.deltas], details)

    def _round(
        self,
        action: Action,
        base: Resolution,
        state: JSON,
        dice: Dice,
        phase: str,
        *,
        ask: bool,
    ) -> tuple[Changes, list[JSON], list[Choice]]:
        """The foes' part of a round in ``phase``. With ``ask``, stops at the first hit that
        has no defence pick yet and returns the choices for it."""
        changes = Changes(state)
        fight_now = state.get("fight")
        if isinstance(fight_now, dict) and fight_now.get("sea"):
            return changes, [], []  # a sea fight runs in its ship turns (D-124)
        struck = action.params.get("target") if action.kind == "attack" else None
        friends = {*((fight_now or {}).get("allies") or ())}
        foes = [
            f for f in action.foes if f.id in changes and (f.id not in friends or f.id == struck)
        ]
        if fight_now and "place" in fight_now:  # who is in it stays in it, named or not
            named = {f.id for f in foes}
            scene = state.get("scene") or {}
            here = scene.get("present") or ()
            still = scene.get("location") == fight_now["place"]
            both = dict.fromkeys(fight_now.get("foes") or ())
            both |= {struck: None} if struck in friends else {}
            foes += [
                Foe(eid)
                for eid in both
                if eid not in named
                and eid in changes
                and (eid in here or (still and changes[eid].get(crew.HAND_OF)))
                and self._standing(changes, eid)
            ]
        for foe in foes:
            self._first_fight(changes, foe, dice)
        started = not fight_now and bool(foes)
        if started:
            (side,) = dice.roll(1, 6, label="initiative", by=action.actor)
            fight_now = {"first": "foes" if side <= 3 else "pcs", "round": 1, "foes": []}
            place = (state.get("scene") or {}).get("location")
            if self.pack.movement is not None and place in changes and changes[place].get(FIELD):
                fight_now = begin(fight_now, place, [f.id for f in foes])
            changes.deltas.append(StateDelta("set", "@fight", "", fight_now))
            for foe in foes:  # morale and fleeing last one fight, so a new fight starts afresh
                for flag in ("morale_tested", "fled", "surrendered"):
                    if changes[foe.id].get(flag) is True:
                        changes.set(foe.id, flag, False)
            self._terrify(changes, foes, panel.party_here(state, action.actor), dice)
            self._nerve(changes, panel.party_here(state, action.actor), dice)
            changes.notes.append(
                "The foes act first." if fight_now["first"] == "foes" else "The party acts first."
            )
        attacks: list[JSON] = []
        here = panel.party_here(state, action.actor)
        if fight_now and "place" in fight_now:
            fight_now = self._muster(changes, state, fight_now, foes, here, started, dice)
        ground = self.ground(changes, fight_now, here)
        going = False  # in a place the hero's turn goes on after a move or a refusal
        if ground is not None:
            roster = [f.id for f in _roster(fight_now, foes, changes)]
            ground.enter(roster)
            fight_now = aims.settle(self.pack, changes, fight_now, ground, roster)
            going = phase == "after" and any(base.details.get(k) for k in ("refused", "moving"))
        if fight_now and foes:
            # A fight first seen after the action (no "before" call) lets the foes act now.
            foes_act = (phase == "before") == (fight_now["first"] == "foes") or (
                started and phase == "after"
            )
            if going or fight_now.get("foes_done"):
                foes_act = False
            allies = [] if ground is None else list(fight_now.get("allies") or ())
            if phase == "after" and not going:
                if ground is not None:
                    self._allies_act(changes, fight_now, ground, [f.id for f in foes], here, dice)
                fallen = _roster(fight_now, foes, changes)
                self._morale(changes, fallen, dice, ground, fight_now)
            if foes_act:
                picks = _defence_picks(base, phase)
                # The foes acting now, and after the action the party too, have had their turn.
                ours = {*here, *allies} if phase == "after" else set()
                changes.acted = {f.id for f in foes} | ours
                attacks, pending = self._foes_attack(
                    changes, action, foes, dice, picks, ask, here, ground, fight_now
                )
                if pending:
                    return changes, attacks, pending
                if ground is not None:
                    fight_now = {**fight_now, "foes_done": True}
        if ground is not None:
            fight_now = ground.into(fight_now)
        if phase == "after" and fight_now:
            standing = [f for f in foes if self._standing(changes, f.id)]
            if not standing:
                changes.deltas.append(StateDelta("set", "@fight", "", None))
                changes.notes.append("The fight is over.")
                fight.end_fight_conditions(self.pack, changes, changes.ids())
                seafight.dealt_with(changes, changes.ids())
                crew.leave(changes, self.pack)
            elif not going:
                changes.tick(1)
                fight_now = next_round(fight_now)
                round_ = fight_now.get("round", 1) + 1
                roster = [f.id for f in _roster(fight_now, foes, changes)]
                changes.deltas.append(
                    StateDelta("set", "@fight", "", {**fight_now, "round": round_, "foes": roster})
                )
        elif phase == "before" and ground is not None and fight_now != state.get("fight"):
            changes.deltas.append(StateDelta("set", "@fight", "", fight_now))
        return changes, attacks, []

    def _muster(
        self,
        changes: Changes,
        state: JSON,
        fight_now: JSON,
        foes: list[Foe],
        heroes: list[str],
        started: bool,
        dice: Dice,
    ) -> JSON:
        """The fight with everyone who stands by the party now, each with fight numbers.
        With ``started`` the crew ashore join."""
        if started:
            crew.leave(changes, self.pack)  # of a fight that something else ended, such as the law
            for eid, kind in crew.join(changes, heroes, self.pack):
                self._first_fight(changes, Foe(eid, "weak", kind=kind or None), dice)
            for eid in crew.companions(changes, state):
                if ORDERED in changes[eid]:  # a round of an earlier fight
                    changes.set(eid, ORDERED, None)
                if crew.refuses(changes[eid]):
                    title = f"{changes.name(eid)} refuses to fight"
                    changes.cards.append({"title": title, "outcome": crew.why_not(changes[eid])})
        against = {f.id for f in _roster(fight_now, foes, changes)}
        allies = crew.beside(changes, state, against)
        for eid in allies:
            self._first_fight(changes, Foe(eid), dice)
            crew.equip(changes, eid)
        rest = {k: v for k, v in fight_now.items() if k != "allies"}
        return {**rest, "allies": allies} if allies else rest

    def _allies_act(
        self,
        changes: Changes,
        fight_now: JSON,
        ground: Ground,
        foes: list[str],
        heroes: list[str],
        dice: Dice,
    ) -> None:
        """Companions and crew walk and strike once each, as their order says or as their
        weapon suits. The crew fall back while every hero is down. Who carried out another
        order this round (D-146) has had their turn."""
        led = any(sheet.awake(changes[pc], changes.clock) for pc in heroes)
        orders, round_ = fight_now.get("orders") or {}, fight_now.get("round")
        for ally in fight_now.get("allies") or ():
            char, row = changes[ally], dict(orders.get(ally) or {"aim": aims.ATTACK})
            if char.get(ORDERED) == round_ and row.get("round") != round_:
                continue
            if ally not in ground.at or not self._standing(changes, ally):
                continue
            if self._skipping(char, changes.clock):
                continue
            if char.get(crew.HAND_OF) and not led:
                row = {"aim": aims.RUN}
            near = row.get("ward") or ally
            up = [f for f in foes if f in ground.at and self._standing(changes, f)]
            up.sort(key=lambda f, near=near: ground.feet(near, f))
            if not up:
                return
            if row.get("on") in up:  # nobody else, however near
                up = [row["on"]]
            armed = self._arm(changes, ally, dice)
            if row["aim"] == aims.ATTACK:
                row["aim"] = aims.usual(self.pack, ground, changes[ally], False)
            said = len(changes.notes)  # the view shows where they went
            feet = [fight.hand_feet(self.pack, ground.move, changes[ally])]
            target = self._walks(changes, ground, row, ally, up, feet)
            del changes.notes[said:]
            if not target or not armed or not ground.in_range(ally, target, feet[0]):
                continue
            weapon, before = (
                fight.weapon_in_hand(self.pack, changes[ally]),
                sheet.hp(changes[target]),
            )
            close = self._up_close(ground, weapon, ally, target)
            shifts = self._hand_shifts(changes, ground, ally, target)
            strike = fight.player_attack(
                self.pack,
                changes,
                ally,
                target,
                dice,
                target_is_pc=False,
                close=close,
                ground=shifts,
            )
            self._blow(changes, "ours", ally, target, strike, strike.damage, before)
            before = sheet.hp(changes[target])
            more = self._more_attacks(changes, ally, target, dice, strike, False, close, shifts)
            for strike in more:
                self._blow(changes, "ours", ally, target, strike, strike.damage, before)
                before = sheet.hp(changes[target])

    def _arm(self, changes: Changes, ally: str, dice: Dice) -> bool:
        """Whether an ally's weapon is ready. An empty gun takes the turn: they reload it, or
        without shot take something else in hand."""
        char = changes[ally]
        weapon = fight.weapon_in_hand(self.pack, char)
        if weapon is None or not weapon.gun or weapon.name in (char.get("loaded") or ()):
            return True
        action = Action("reload", ally)
        if not sheet.carries(char, self.pack.gear.shot):
            known = {n.lower(): w for n, w in self.pack.gear.weapons.items()}
            other = next(
                (k for k in char.get("items") or {} if (w := known.get(k.lower())) and not w.gun),
                None,
            )
            if other is None:
                changes.set(ally, "weapon", None)
                items = dict(char.get("items") or {})
                changes.set(ally, "items", {**items, weapon.name: items.get(weapon.name, 0) + 1})
                changes.notes.append(f"{changes.name(ally)} puts the empty {weapon.name} away.")
                return False
            action = Action("wield", ally, {"weapon": other})
        done = (self._reload if action.kind == "reload" else self._wield)(action, {}, changes, dice)
        changes.notes.append(f"{done.summary}.")
        return False

    def _blow(
        self,
        changes: Changes,
        side: str,
        by: str,
        target: str,
        strike: fight.Strike,
        damage: int,
        before: int | None,
    ) -> None:
        """Keep a blow by one of ``ours`` or on one of them by one of ``theirs``, as the
        turn's result shows it. An ally's defence that holds is a miss."""
        hit = strike.hit if side == "ours" else not strike.hit
        ability = "Defence" if side == "theirs" else "Roll"
        changes.blows.append(
            {
                "side": side,
                "by": changes.name(by),
                "target": changes.name(target),
                "hit": hit,
                "damage": damage,
                "test": _test_record(ability, strike),
                "hp": [before, sheet.hp(changes[target]), sheet.max_hp(changes[target])],
                "down": not self._standing(changes, target),
            }
        )

    def _walks(
        self,
        changes: Changes,
        ground: Ground,
        row: JSON,
        eid: str,
        wanted: list[str],
        feet: list[int | None],
    ) -> str:
        """Walk someone whom code moves as their aim says (:mod:`aims`), or else to where one
        of their attacks gets at the first of ``wanted`` it can. Returns whom they strike;
        ``""`` when nobody is near enough, and they have come as near as they could."""
        if eid not in ground.at:
            return wanted[0]
        steps, name = self.steps_left(changes, ground, eid), changes.name(eid)
        target = aims.move(changes, ground, row, eid, wanted, feet, steps)
        if target is not None:
            return target
        before = ground.at[eid]
        for target in wanted:
            if ground.close_in(eid, target, feet, steps):
                if ground.at[eid] != before:
                    away = ground.feet(eid, target)
                    changes.notes.append(
                        f"{name} moves into range of {changes.name(target)}, {away} {UNIT} away."
                        if away
                        else f"{name} closes in on {changes.name(target)}."
                    )
                return target
        spot = ground.toward(eid, wanted[0], steps)
        if spot is not None and ground.go(eid, spot, steps):
            away = ground.feet(eid, wanted[0])
            changes.notes.append(
                f"{name} moves closer to {changes.name(wanted[0])}, now {away} {UNIT} away."
            )
        return ""

    def _terrify(self, changes: Changes, foes: list[Foe], here: list[str], dice: Dice) -> None:
        """Foes that terrify make every player character present test as the fight starts."""
        for foe in foes:
            hit = effects.on_hit_from(changes[foe.id].get("terrify"), self.pack.gear.conditions)
            if hit is None:
                continue
            for pc in here:
                if pc in changes and sheet.awake(changes[pc], changes.clock):
                    fight.befall(self.pack, changes, pc, hit, dice, pc=True)

    def _nerve(self, changes: Changes, here: list[str], dice: Dice) -> None:
        """Those with a feature tested as a fight starts test now; a condition follows."""
        fight.end_fight_conditions(self.pack, changes, here)  # what an earlier fight left
        for pc in here:
            if pc not in changes or not sheet.awake(changes[pc], changes.clock):
                continue
            for feature, _ in features.held(self.pack.features, changes[pc]):
                start = feature.fight_start
                if start is None:
                    continue
                strike = fight.test(self.pack, changes, pc, start.ability, start.dr, dice, [])
                ability = self.pack.abilities[start.ability].name
                changes.notes.append(
                    f"{changes.name(pc)}'s {feature.name}: {ability} d20 {strike.d20} "
                    f"{strike.modifier:+d} vs DR {strike.dr}, "
                    + ("passes." if strike.hit else "fails.")
                )
                condition = start.passed if strike.hit else start.fail
                told: list[str] = []
                if condition:
                    fight.give_condition(changes, pc, condition, None, dice)
                    text = self.pack.gear.conditions[condition].text
                    told = [f"{changes.name(pc)} is {condition}." + (f" {text}" if text else "")]
                    changes.notes.extend([text] if text else [])
                changes.cards.append(
                    {
                        "title": f"{changes.name(pc)}'s {feature.name}",
                        "outcome": "Pass" if strike.hit else "Fail",
                        "good": strike.hit,
                        "test": _test_record(ability, strike),
                        "notes": told,
                    }
                )

    def _standing(self, changes: Changes, eid: str) -> bool:
        char = changes[eid]
        return (
            sheet.can_fight(char, changes.clock)
            and char.get("fled") is not True
            and char.get("surrendered") is not True
        )

    def _morale(
        self,
        changes: Changes,
        foes: list[Foe],
        dice: Dice,
        ground: Ground | None,
        fight_now: JSON,
    ) -> None:
        """Foes test morale when half their group is down, their leader falls, or a lone foe
        is down to a third of its HP. A foe tests once a fight. ``foes`` is everyone who has
        fought the party in this fight, so earlier casualties still count. In a place with
        shapes those who flee run first (:func:`aims.get_away`)."""
        if ground is not None:
            aims.get_away(changes, ground, fight_now)
        down = [f for f in foes if not sheet.can_fight(changes[f.id], changes.clock)]
        standing = [f for f in foes if self._standing(changes, f.id)]
        leader_down = any(changes[f.id].get("leader") is True for f in down)
        group = len(foes) > 1 and (len(down) * 2 >= len(foes) or leader_down)
        for foe in standing:
            char = changes[foe.id]
            morale = char.get("morale")
            if type(morale) is not int or char.get("morale_tested") is True:
                continue
            current, most = sheet.hp(char) or 0, sheet.max_hp(char) or 1
            lone = len(standing) == 1 and current * 3 <= most
            if not (group or lone):
                continue
            changes.set(foe.id, "morale_tested", True)
            total = sum(dice.roll(2, 6, label=f"{changes.name(foe.id)} morale"))
            if total <= morale:
                continue
            (way,) = dice.roll(1, 6, label=f"{changes.name(foe.id)} breaks")
            fled = way <= self.pack.flee_up_to
            if fled and ground is not None and foe.id in ground.at:
                fight_now["aims"][foe.id] = {"aim": aims.RUN}
            else:
                changes.set(foe.id, "fled" if fled else "surrendered", True)
            word = "flees" if fled else "surrenders"
            changes.notes.append(f"{changes.name(foe.id)} loses heart and {word}.")
        if ground is not None:
            aims.all_gone(changes, ground, fight_now)

    def _foes_attack(
        self,
        changes: Changes,
        action: Action,
        foes: list[Foe],
        dice: Dice,
        picks: list[JSON],
        ask: bool,
        here: list[str],
        ground: Ground | None,
        fight_now: JSON,
    ) -> tuple[list[JSON], list[Choice]]:
        """Each standing foe makes its attacks on the actor, who rolls to defend each; an
        area attack strikes everyone on the party's side. A hit on the actor uses up
        the next defence pick; with ``ask`` a hit with none left pauses. Where the place has
        shapes a foe first walks as its aim says (:meth:`_walks`), and goes for the nearest of
        the actor, companions and crew, or else for another hero."""
        actor = action.actor
        allies = [] if ground is None else list(fight_now.get("allies") or ())
        ours = [*here, *allies]
        if ground is not None:  # who guards a leader walks after them
            foes = sorted(foes, key=lambda f: changes[f.id].get("leader") is not True)

        def stands(eid: str) -> bool:
            if eid in allies:
                return self._standing(changes, eid)
            return eid in changes and sheet.awake(changes[eid], changes.clock)

        rows: list[JSON] = []
        for foe in foes:
            options = fight.foe_attacks(changes[foe.id], self.pack)
            for _ in range(fight.per_round(changes[foe.id])):
                if not self._standing(changes, foe.id) or self._skipping(
                    changes[foe.id], changes.clock
                ):
                    break
                face, able = actor, options
                if ground is not None:
                    wanted = sorted(
                        (p for p in ours if p in ground.at and stands(p)),
                        key=lambda p: (
                            p != actor and p in here,
                            ground.feet(foe.id, p),
                            p != actor,
                        ),
                    )
                    if not wanted:
                        break
                    feet = [fight.attack_feet(self.pack, ground.move, o) for o in options]
                    row = fight_now["aims"].get(foe.id) or {"aim": aims.CLOSE_IN}
                    face = self._walks(changes, ground, row, foe.id, wanted, feet)
                    able = [
                        o
                        for o, limit in zip(options, feet, strict=True)
                        if face and ground.in_range(foe.id, face, limit)
                    ]
                    if not able:
                        break
                attack = able[0]
                if len(able) > 1:
                    (pick,) = dice.roll(1, len(able), label=f"{changes.name(foe.id)} attack")
                    attack = able[pick - 1]
                targets = [face]
                if attack.area:
                    targets += [
                        p
                        for p in ours
                        if p != face
                        and stands(p)
                        and (
                            ground is None
                            or ground.in_range(
                                foe.id, p, fight.attack_feet(self.pack, ground.move, attack)
                            )
                        )
                    ]
                if not any(stands(t) for t in targets):
                    if not any(o.area for o in options):
                        break  # no one left this foe can reach
                    continue
                for defender in targets:
                    if not stands(defender):
                        continue
                    shifts: Shifts = ()
                    if ground is not None:
                        shot = fight.shoots(self.pack, ground.move, attack)
                        shifts = ground.shifts(foe.id, defender, shot, defending=True)
                    spend = fight.Defence()
                    if defender == actor and (ask or picks):
                        offered = self._defence_offer(changes, defender)
                        if offered and not self._would_defend(
                            changes, defender, foe.id, dice, shifts
                        ):
                            if picks:
                                entry = picks.pop(0)
                                spend = fight.Defence(
                                    luck=entry.get("choice") == "defend:luck",
                                    hat=entry.get("choice") == "defend:hat",
                                )
                            elif ask:
                                return rows, offered
                    before, hand = sheet.hp(changes[defender]), crew.HAND_OF in changes[defender]
                    row, strike = fight.defend(
                        self.pack,
                        changes,
                        defender,
                        foe.id,
                        attack,
                        dice,
                        spend,
                        shifts,
                        pc=not hand,
                    )
                    if defender in allies:
                        damage = row["damage"]
                        self._blow(changes, "theirs", foe.id, defender, strike, damage, before)
                    else:
                        if defender != actor:
                            row["target"] = changes.name(defender)
                        rows.append(row)
                    if strike.crit:
                        self._strike_back(changes, defender, foe.id, dice, ground)
        return rows, []

    def _would_defend(
        self, changes: Changes, defender: str, foe: str, dice: Dice, ground: Shifts = ()
    ) -> bool:
        """Peek with a copy of the dice: does the next defence roll succeed?"""
        people = {defender: changes[defender], foe: changes[foe]}
        alone = Changes({"entities": people, "clock": changes.clock})
        dr = _dr_to_defend(changes[foe], self.pack)
        peek = copy.deepcopy(dice)
        return fight.test(
            self.pack, alone, defender, "defence", dr, peek, [], other=foe, ground=ground
        ).hit

    def _strike_back(
        self, changes: Changes, defender: str, foe: str, dice: Dice, ground: Ground | None
    ) -> None:
        """A natural 20 on defence: a free attack, if the weapon in hand can make one, from
        where the defender stands."""
        weapon = fight.weapon_in_hand(self.pack, changes[defender])
        unloaded = (
            weapon is not None
            and weapon.gun
            and weapon.name not in (changes[defender].get("loaded") or ())
        )
        if not self._standing(changes, foe) or unloaded:
            return
        close = False
        if ground is not None:
            limit = fight.hand_feet(self.pack, ground.move, changes[defender])
            if not ground.in_range(defender, foe, limit):
                return
            close = self._up_close(ground, weapon, defender, foe)
        free = fight.player_attack(
            self.pack,
            changes,
            defender,
            foe,
            dice,
            target_is_pc=False,
            close=close,
            ground=self._hand_shifts(changes, ground, defender, foe),
        )
        changes.notes.append(
            f"{changes.name(defender)} turns the blow and strikes back: "
            + (f"hit for {free.damage}." if free.hit else "miss.")
        )

    def _defence_offer(self, changes: Changes, defender: str) -> list[Choice]:
        """What the defender may spend when a hit lands: luck, or a breakable hat."""
        char = changes[defender]
        offer = []
        luck = char.get("luck", 0)
        if type(luck) is int and luck > 0:
            offer.append(
                Choice("defend:luck", "Spend luck", f"Take d{fight.LUCK_CUT} off this hit.")
            )
        hat = fight.worn_hat(self.pack, char)
        if hat is not None and hat.breakable:
            offer.append(Choice("defend:hat", f"Break your {hat.name}", "Ignore this hit."))
        return offer

    def choices(self, action: Action, resolution: Resolution, state: JSON) -> list[Choice]:
        """Spending a point of luck after the player's own test or attack."""
        test = resolution.details.get("test")
        char = state["entities"].get(action.actor) or {}
        luck = char.get("luck", 0)
        spent_so_far = list(resolution.details.get("luck_spent") or ())
        if type(luck) is int:
            luck -= len(spent_so_far)  # the state is from before this action's spends
        if not isinstance(test, dict) or type(luck) is not int or luck <= 0:
            return []
        spent = set(spent_so_far)
        own = resolution.player_attack
        options = []
        if "reroll" not in spent:
            options.append(("reroll", "Reroll the d20"))
        if not resolution.success and test.get("d20") != 1 and "dr" not in spent:
            options.append(("dr", f"Lower the DR by {fight.LUCK_DR}"))
        first = resolution.details.get("first")  # the luck changes the first attack only
        hit = first.get("hit") is True if isinstance(first, dict) else own and own.hit
        if hit and "max" not in spent:
            options.append(("max", "Deal the most damage"))
        if test.get("d20") == 1 and "fumble" not in spent:
            options.append(("fumble", "Cancel the fumble"))
        if not options:
            return []
        hint = f"You have {luck} luck. Each use costs one."
        return [Choice("luck", "Spend luck", hint, tuple(options))]

    def choose(
        self, action: Action, resolution: Resolution, pick: Pick, state: JSON, dice: Dice
    ) -> Resolution:
        offered = {o for c in self.choices(action, resolution, state) for o, _ in c.options}
        if pick.choice != "luck" or pick.option not in offered:
            raise IntentError(f"no choice {pick.choice!r} is offered")
        spent = [*(resolution.details.get("luck_spent") or ()), pick.option]
        test = resolution.details["test"]
        magic = action.kind in MAGIC_TESTS
        kept = resolution.details.get("rolls") if pick.option != "reroll" or magic else None
        over = fight.Overrides(
            # Kept rolls give the d20s back in order (magic may test twice, a turn may
            # hold more attacks); a reroll rolls anew.
            d20=None if pick.option == "reroll" or isinstance(kept, list) else test.get("d20"),
            dr_shift=fight.LUCK_DR * spent.count("dr"),
            max_damage="max" in spent,
            no_fumble="fumble" in spent,
        )
        changes = Changes(state)
        changes.acted = _acted_before(state, action)
        handler = {
            "test": self._test,
            "escape": self._escape,
            "use_relic": self._use_relic,
            "cast_ritual": self._cast_ritual,
            "pray": self._pray,
            "cast_spell": self._cast_spell,
            "use_power": self._use_power,
        }.get(action.kind, self._attack)
        # A reroll rolls everything anew; any other spend keeps the other rolls as they fell.
        # Magic rerolls only its Spirit tests (the caster's and a helper's): the day's casts
        # and the power's rolls stay.
        if magic and pick.option == "reroll" and isinstance(kept, list):
            spirit = self.pack.abilities["spirit"].name
            casters = [action.actor, action.params.get("helper")]
            labels = {f"{changes.name(c)} {spirit}" for c in casters if c in changes}
            kept = [r for r in kept if not (isinstance(r, dict) and r.get("label") in labels)]
        start = len(dice.log)
        rolling = fight.KeptDice(dice, list(kept)) if isinstance(kept, list) else dice
        again = handler(action, state, changes, rolling, over)
        luck = (state["entities"][action.actor].get("luck") or 0) - len(spent)
        own = resolution.details.get("own", len(resolution.deltas))
        # Deltas before this action's own (foes who went first) stay as they were.
        kept = list(resolution.deltas[: len(resolution.deltas) - own])
        mine = [*again.deltas, StateDelta("set", action.actor, "luck", max(0, luck))]
        details = {
            **resolution.details,
            **again.details,
            "luck_spent": spent,
            "own": len(mine),
            "rolls": fight.rolls_since(dice, start),
        }
        if magic and isinstance(rolling, fight.KeptDice):
            # A power not rolled this time (the test failed) keeps its roll for a later spend.
            details["rolls"] = [*details["rolls"], *rolling.unused()]
        return Resolution(again.success, again.summary, [*kept, *mine], details)

    def defence_choices(
        self,
        action: Action,
        resolution: Resolution,
        state: JSON,
        dice: Dice,
        phase: str = "after",
    ) -> list[Choice]:
        return self._round(action, resolution, state, dice, phase, ask=True)[2]

    def foe_target(
        self,
        action: Action,
        resolution: Resolution,
        state: JSON,
        dice: Dice,
        phase: str = "after",
    ) -> FoeTurn | None:
        return None  # foes attack the acting character

    def heroes(self, state: JSON) -> list[str]:
        return _heroes(state)

    def own_systems(self) -> Charts:
        return Charts(self)

    def panel(self, actor: str, state: JSON) -> Panel | None:
        return panel.panel(self, actor, state)

    def asks(self, action: Action, state: JSON) -> tuple[str, ...]:
        """Who gives up one of the day's rituals to help with one (D-410)."""
        helper = action.params.get("helper")
        return (helper,) if isinstance(helper, str) else ()

    def turn_of(self, state: JSON) -> str | None:
        return None  # the party acts in any order

    def press(self, actor: str, button: str, option: str | None, state: JSON) -> Action:
        return panel.press(self, actor, button, option, state)

    def bars(self, character: JSON) -> tuple[Bar, ...]:
        return panel.luck_bar(character)

    def cannot_act(self, action: Action, state: JSON) -> str | None:
        return self._cannot_act(action.actor, Changes(state))

    def _cannot_act(self, eid: str, changes: Changes) -> str | None:
        if eid not in changes or not isinstance(changes[eid], dict):
            return None
        char = changes[eid]
        name = char.get("name") or eid
        if sheet.is_dead(char):
            return f"{name} is dead."
        clock = changes.clock
        if sheet.is_out(char, clock):
            return f"{name} is out cold."
        held = self._skipping(char, clock)
        if held:
            return f"{name} is {held} and can't act."
        return None

    def _skipping(self, char: JSON, clock: int) -> str | None:
        """The active condition that costs the character their turn, if any."""
        return fight.skipping(self.pack, char, clock)

    def upkeep(self, state: JSON, dice: Dice) -> Resolution | None:
        """Those bleeding out die when their time runs out; a passive relic brings its
        dead carrier back, or the pack's after-death class does; summoned creatures leave
        at dawn."""
        changes = Changes(state)
        _bleed_out(changes)
        present = (state.get("scene") or {}).get("present") or []
        casting.dismiss(changes, _party(state), list(present))
        casting.dawn(self.pack, changes, _heroes(state), dice)
        fighting = bool(state.get("fight"))
        casting.return_from_death(self.pack, changes, _party(state), fighting)
        growth.rise_again(self.pack, changes, _heroes(state), dice)
        if not state.get("fight"):  # however the fight ended, its conditions end with it
            fight.end_fight_conditions(self.pack, changes, changes.ids())
            crew.leave(changes, self.pack)
        if not changes.deltas:
            return None
        return Resolution(True, " ".join(changes.notes), changes.deltas, {"notes": changes.notes})

    def campaign_over(self, state: JSON, pcs: list[str]) -> bool:
        entities = state["entities"]
        gone = [entities.get(pc) or {} for pc in pcs]
        return bool(pcs) and all(
            sheet.is_dead(c)
            and not casting.will_return(self.pack, c)
            and not growth.will_rise(self.pack, c)
            for c in gone
        )

    def validate_delta(self, delta: StateDelta, state: JSON) -> bool:
        head = delta.path.split(".")[0]
        if delta.op == "create" and head in CODE_ONLY:
            return False
        if delta.op == "create" and not delta.path and isinstance(delta.value, dict):
            if any(key in CODE_ONLY for key in delta.value):
                return False  # a new entity can't bring its own fight numbers
        ship = ships.valid(delta, state, self.pack.ships)
        if ship is not None:
            return ship
        value = delta.value
        if delta.path == "own_ship":
            return value is None or ships.ship_place(state, value) == value
        if delta.path == "captain":
            return type(value) is bool
        low, high = self.pack.ability_range
        if delta.path in ABILITIES:
            return type(value) is int and low <= value <= high
        if delta.path in ("hp", "luck", "unfed_days", "out_until", "treatment_uses"):
            return type(value) is int and value >= 0
        if delta.path in ("max_hp", "luck_die"):
            return type(value) is int and value >= 1
        if delta.path in ("dr_to_hit", "dr_to_defend"):
            return type(value) is int and 2 <= value <= 20
        if delta.path == "armor":
            return type(value) is int and value in fight.ARMOR_DIE
        if delta.path == "rituals":
            known = self.pack.magic.rituals if self.pack.magic is not None else {}
            return isinstance(value, list) and all(r in known for r in value)
        if delta.path == "coins":  # kept by code (issue #323)
            units = self.coin_units()
            return isinstance(value, dict) and all(
                k in units and type(n) is int and n >= 0 for k, n in value.items()
            )
        if delta.path in ("dead", "fled", "surrendered", "morale_tested", "leader"):
            return type(value) is bool
        return True

    # --- the player's view and the narrator's facts -----------------------------------

    def narration_brief(self, resolution: Resolution) -> str:
        lines = [resolution.summary + "."] if resolution.summary else []
        details = resolution.details
        for attack in resolution.foe_attacks:
            outcome = f"hits for {attack.damage}" if attack.hit else "is fended off"
            lines.append(f"{attack.attacker} attacks {attack.target} and {outcome}.")
        for blow in details.get("blows") or ():
            verb = f"hits for {blow['damage']}" if blow["hit"] else "misses"
            lines.append(f"{blow['by']} attacks {blow['target']} and {verb}.")
        lines += [n for n in details.get("notes", []) if isinstance(n, str)]
        return " ".join(lines)

    def roll_cards(self, resolution: Resolution) -> list[RollCard]:
        details = resolution.details
        cards: list[RollCard] = []
        test = details.get("test")
        for extra in details.get("cards") or ():
            if isinstance(extra, dict) and "test" not in extra:
                cards.append(RollCard(str(extra["title"]), str(extra["outcome"]), line=True))
            elif isinstance(extra, dict) and isinstance(extra.get("test"), dict):
                good = extra.get("good") is True
                card = _test_card(
                    str(extra.get("title")), str(extra.get("outcome")), good, extra["test"]
                )
                cards.append(replace(card, notes=tuple(str(n) for n in extra.get("notes") or ())))
        own = resolution.player_attack
        first = details.get("first")
        if own and isinstance(first, dict):  # more attacks this turn: the card is the first's
            own = AttackRecord(
                own.attacker, own.target, first.get("hit") is True, int(first.get("damage") or 0)
            )
        if isinstance(test, dict):
            title = f"{own.attacker} → {own.target}" if own else f"{test.get('ability')} test"
            if own and isinstance(first, dict):
                title += ", first attack"
            outcome = (
                ("Hit" if own.hit else "Miss")
                if own
                else ("Success" if resolution.success else "Failure")
            )
            card = _test_card(title, outcome, resolution.success, test)
            if own and own.hit:
                card = replace(card, parts=(*card.parts, CardPart("Damage", str(own.damage))))
            more = [str(n) for n in details.get("more") or ()]
            cards.append(replace(card, notes=tuple(more)) if more else card)
        rows = details.get("attacks") or []
        for attack, row in zip(resolution.foe_attacks, rows, strict=False):
            defence = row.get("defence") if isinstance(row, dict) else None
            if isinstance(defence, dict):
                cards.append(_defence_card(attack, defence))
            else:
                cards.append(RollCard(f"{attack.attacker} → {attack.target}", "Attack"))
        blows = details.get("blows") or []
        for side, title in (("ours", "Your side"), ("theirs", "Foes against your side")):
            if rows := [b for b in blows if b["side"] == side]:
                cards.append(_side_card(title, rows, side == "ours"))
        return cards


def _side_card(title: str, blows: list[JSON], ours: bool) -> RollCard:
    """One line for all the blows code threw for on one side, with each throw inside it."""
    hits = sum(b["hit"] for b in blows)
    of = f"{hits} of {len(blows)} blows hit"
    if len(blows) == 1:
        of = "1 blow, a hit" if hits else "1 blow, a miss" if ours else "1 blow, fended off"
    downed = list(dict.fromkeys(b["target"] for b in blows if b["down"]))
    fell = f". {_listed(downed)} {'is' if len(downed) == 1 else 'are'} down" if downed else ""
    parts, health = [], {}
    for b in blows:
        test = b["test"]
        done = f"Hit, {b['damage'] or 'no'} damage" if b["hit"] else "Miss" if ours else "Defended"
        lines = (
            ("d20", str(test["d20"])),
            ("Ability" if ours else "Defence", f"{test['modifier']:+d}"),
            ("needed", f"DR {test['dr']}"),
        )
        parts.append(CardPart(f"{b['by']} → {b['target']}", done, lines))
        before, after, most = b["hp"]
        if before is not None and before != after:
            first = health[b["target"]].before if b["target"] in health else before
            health[b["target"]] = CardHealth(b["target"], first, after, most or first)
    good = (hits > 0) == ours
    told = tuple(health.values())
    return RollCard(title, of + fell, good, parts=tuple(parts), health=told, line=True)


def _listed(names: list[str]) -> str:
    return " and ".join(filter(None, [", ".join(names[:-1]), names[-1]]))


def _test_card(title: str, outcome: str, good: bool, test: JSON) -> RollCard:
    d20, modifier, dr = test.get("d20"), test.get("modifier"), test.get("dr")
    if not all(type(v) is int for v in (d20, modifier, dr)):
        return RollCard(title, outcome, good)
    total = d20 + modifier
    part = CardPart(
        "Roll", str(total), (("d20", str(d20)), (str(test.get("ability", "")), f"{modifier:+d}"))
    )
    versus = CardVersus(str(total), f"DR {dr}", f"by {abs(total - dr)}", good)
    return RollCard(title, outcome, good, "Test", (), (part,), versus, dice=(CardDie(20, d20),))


def _defence_card(attack: AttackRecord, defence: JSON) -> RollCard:
    card = _test_card(
        f"{attack.attacker} → {attack.target}",
        "Hit" if attack.hit else "Defended",
        not attack.hit,
        {**defence, "ability": "Defence"},
    )
    if not attack.hit:
        return card
    return RollCard(
        card.title,
        card.outcome,
        card.good,
        "Defence",
        (),
        (*card.parts, CardPart("Damage", str(attack.damage))),
        card.versus,
        dice=card.dice,
    )


def with_rules_pack(folder: Path) -> D20DR:
    """The ruleset with the rules pack in ``folder`` (see :mod:`aigm.registry`)."""
    return D20DR(load_rules_pack(folder))


def _roster(fight: JSON, foes: list[Foe], changes: Changes) -> list[Foe]:
    """Everyone who has fought the party this fight: the fight's list, then this turn's."""
    seen = [eid for eid in fight.get("foes") or () if isinstance(eid, str) and eid in changes]
    return [*(Foe(eid) for eid in seen), *(f for f in foes if f.id not in seen)]


def _struck(strike: fight.Strike) -> str:
    return (f"hit for {strike.damage}" if strike.hit else "miss") + (
        " (critical)" if strike.crit else " (fumble)" if strike.fumble else ""
    )


def _party(state: JSON) -> list[str]:
    return [p for p in state.get("party") or () if isinstance(p, str)]


SOLO_HERO = "player"  # the engine's id for the lone player character


def _plain(name: str) -> str:
    """A thing's name as anyone may write it: "The Logs" is "logs"."""
    return name.strip().lower().removeprefix("the ")


def _heroes(state: JSON) -> list[str]:
    """The player characters: the party, or the lone hero when there is no party."""
    return _party(state) or [SOLO_HERO]


def _bleed_out(changes: Changes) -> None:
    """Those whose bleeding time has run out die, before anything else happens."""
    for eid in changes.ids():
        char = changes[eid]
        bleeding = char.get("bleeding") if isinstance(char, dict) else None
        if (
            isinstance(bleeding, dict)
            and type(bleeding.get("dies_at")) is int
            and changes.clock >= bleeding["dies_at"]
            and not sheet.is_dead(char)
        ):
            sheet.kill(changes, eid)
            changes.set(eid, "bleeding", None)
            changes.notes.append(f"{changes.name(eid)} bleeds to death.")


def _test_record(ability: str, strike: fight.Strike) -> JSON:
    return {"ability": ability, "d20": strike.d20, "modifier": strike.modifier, "dr": strike.dr}


def _dr_to_defend(foe: JSON, pack: RulesPack) -> int:
    dr = foe.get("dr_to_defend")
    return dr if type(dr) is int else pack.normal_dr


def _defence_picks(resolution: Resolution, phase: str) -> list[JSON]:
    """The defence picks made so far in this phase, in order (D-035, D-041)."""
    out = []
    for entry in resolution.details.get("picks") or ():
        if not isinstance(entry, dict) or entry.get("phase", "after") != phase:
            continue
        choice = entry.get("choice")
        if entry.get("defence") is True or (
            isinstance(choice, str) and choice.startswith("defend:")
        ):
            out.append(entry)
    return out


def _acted_before(state: JSON, action: Action) -> set[str]:
    """The foes who went first this round, when the party acts after them."""
    fight_now = state.get("fight")
    if not isinstance(fight_now, dict) or fight_now.get("first") != "foes":
        return set()
    return {*(fight_now.get("foes") or ()), *(f.id for f in action.foes)}
