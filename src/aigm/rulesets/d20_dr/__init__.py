"""d20_dr: roll a d20, add an ability modifier, meet a difficulty rating (D-122).

Characters have five ability modifiers, HP and a luck pool. A test succeeds when d20 plus
the ability is at least the DR the AI as GM picked in words. In a fight only player
characters roll: to attack, and to defend when a foe attacks. Exactly 0 HP rolls on the
pack's 0-HP table; below 0 is death. The pack holds every number that is the book's, and
the book's own words (D-122); no book text is in this repo.
"""

from __future__ import annotations

import copy
from collections.abc import Collection, Mapping, Sequence
from dataclasses import replace
from pathlib import Path

from aigm.core import CLOCK_TARGET, acts, hexes
from aigm.core.board import Square, Ways, parse_square, square_name
from aigm.core.state import IN_SIGHT_OF, SIGHTED
from aigm.core.terrain import Terrain
from aigm.dice import BACKGROUND, Dice
from aigm.ruleset import (
    ALLY,
    DANGER_WORDS,
    FIGHTS_AS,
    FOE_BREAKS,
    ITEM_WEAR,
    JSON,
    TYPED,
    UNDER,
    Action,
    AttackRecord,
    Bar,
    CardDie,
    CardPart,
    CardVersus,
    Choice,
    ClockUnit,
    CreationStep,
    Foe,
    FoeTurn,
    GearPage,
    Helm,
    HitChance,
    IntentError,
    Panel,
    Passage,
    Pick,
    Resolution,
    RollCard,
    SheetView,
    ShipHold,
    StateDelta,
    StoryOnly,
    UnknownTargetError,
)
from aigm.rulesets import mishaps, telling
from aigm.rulesets.d20_dr import (
    aid,
    aims,
    berths,
    bouts,
    captain,
    captives,
    cards,
    casting,
    convoy,
    creation,
    defeat,
    effects,
    features,
    fight,
    freight,
    growth,
    guns,
    hands,
    hold,
    loot,
    luck,
    market,
    nations,
    notoriety,
    openings,
    others,
    panel,
    pets,
    port,
    prizes,
    pursuit,
    rites,
    sailing,
    seafight,
    shanty,
    sheet,
    sheet_view,
    ships,
    spoils,
    targets,
    trade,
    voyage,
    waters,
    weather,
    weeks,
    worn,
    yard,
)
from aigm.rulesets.d20_dr.bouts import Bout
from aigm.rulesets.d20_dr.decks import Lashed, read_decks
from aigm.rulesets.d20_dr.gear import FoeAttack, Throw, Weapon
from aigm.rulesets.d20_dr.ground import UNIT, Ground, begin, next_round, ways
from aigm.rulesets.d20_dr.magic import Effect
from aigm.rulesets.d20_dr.offers import (
    Coming,
    Payday,
    Vessel,
)
from aigm.rulesets.d20_dr.pack import ABILITIES, RulesPack, load_rules_pack
from aigm.rulesets.d20_dr.purse import Purse
from aigm.rulesets.d20_dr.purse import purse as purse_of
from aigm.rulesets.d20_dr.sea import HEADINGS, STORES, Sea
from aigm.rulesets.d20_dr.sheet import INSPIRED, Changes
from aigm.rulesets.d20_dr.world.captains import CAPTAIN, new_captain
from aigm.rulesets.d20_dr.world.turns import DECKS, PirateWorld
from aigm.rulesets.d20_dr.world.works import WORKS, new_works

MOVE_SCHEMA: JSON = {
    "description": "Move on the fight board without attacking: toward someone, to a square, or "
    "away from every foe. An attack walks up to its target by itself.",
    "properties": {
        "kind": {"const": "move"},
        "params": {
            "properties": {
                "toward": {
                    "type": "string",
                    "description": "The exact ID of who to move closer to.",
                },
                "to": {
                    "type": "string",
                    "description": "The square to move to, like D8, from the board in the scene. "
                    "Code finds the way and checks the movement left.",
                },
            },
        },
    },
}
THROWN_SCHEMA: JSON = {
    "type": "boolean",
    "default": False,
    "description": "True when they throw a melee weapon that is made to be thrown.",
}
LEAP_SCHEMA: JSON = {
    "type": "boolean",
    "default": False,
    "description": "True when they strike out of a jump, a swing on a rope or the like.",
}
STAB_SCHEMA: JSON = {
    "type": "string",
    "description": "Who they strike with the blade on the gun in the same turn, if anyone.",
}
ABOUT_SCHEMA: JSON = {
    "type": "string",
    "description": "What the test is about, only if it is one of these.",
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
MEAL_LASTS = 16 * sheet.HOUR
"""How long after a long rest another one is still the same day's (D-343)."""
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
    "_meal",
    sheet.MENDED,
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
    ITEM_WEAR,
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
    sheet.INSPIRED,
    casting.BUTCHERED,
    "features",
    "feature_text",
    cards.DRAWN,
    "coins",
    "own_ship",
    "captain",
    UNDER,
    loot.CABINS,
    spoils.KEEPSAKE,
    fight.WEARS,
    defeat.CAPTIVE,
    ALLY,
    hands.HAND_OF,
)
"""Sheet entries a model may not create; the rules set them (issue #315)."""
NOT_FIGHTERS = ("place", "item")
DEFAULT_HP = 6
NO_SHIPWRIGHT = "lets no shipwright work on"
REST_KINDS = ("short", "long")
SETTLED: JSON = {"settled": True, "test_label": ""}
LOOTED: JSON = {**SETTLED, "to_tell": True}
"""Business in port that takes no time: the GM need not tell each piece of it (D-294)."""


SENTENCES = {"minor": (10, 1), "serious": (50, 7), "grave": (200, 30)}
WATCHES = ("morning", "midday", "afternoon", "evening", "night", "late night")
"""The parts of the day from dawn on, four hours each; the last three are dark (D-335)."""
MEETS_ODDS = 3
"""One walk in this many between places meets someone or something (D-335)."""
ROOM_ODDS = 6
"""One room in this many holds someone or something as the party first enters (D-339)."""
HEALING_ODDS = 4
"""One person in this many met in a fight carries something to treat wounds with (D-283)."""
ERRAND_ABILITIES = {"ask": "presence", "buy": "presence", "scout": "agility", "deliver": "agility"}
"""The ability a person sent off on an errand rolls, by kind (D-149)."""
ERRAND_DR = 12
"""What the law asks for a crime of each size: a fine in silver and days in the cells."""


PACK_FIELDS = {
    "person": {CAPTAIN: new_captain},
    "place": {WORKS: new_works},
    "file": {DECKS: read_decks},
}
"""What a pirate setting may say of its people and places, and its files, beyond the engine's
fields (:func:`aigm.registry.pack_fields`)."""
_WORLD = PirateWorld()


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

    def world(self) -> PirateWorld:
        """What the captains and nations do in a turn (:class:`aigm.pipeline.world.HasWorld`)."""
        return _WORLD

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
                "_meal": {"type": "integer", "minimum": 0},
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

    def pets(self, state: JSON) -> list[StateDelta]:
        changes = Changes(state)
        pets.let_out(self.pack.creation.pets, changes, _heroes(state))
        return changes.deltas

    def join_late(self, sheet: JSON, state: JSON, dice: Dice) -> tuple[JSON, list[str]]:
        """Nothing to catch up on until getting better is built (issue #487)."""
        return sheet, []

    def play_on(self, sheet: JSON) -> JSON | None:
        if sheet.get("pet_of") or sheet.get("creature", "humanoid") != "humanoid":
            return None
        plain = self.new_character({})
        del plain["name"]  # one known by a label stays so until the story names them
        return {**plain, **sheet}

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

    def errand_mishap(
        self, person: str, kind: str, outcome: str, state: JSON, dice: Dice
    ) -> tuple[str, list[StateDelta]]:
        """Wrong news, a wound or a follower, one in three each (D-275)."""
        return mishaps.errand_mishap(self, person, kind, outcome, state, dice)

    def hired(self, person: str, state: JSON) -> bool:
        """These rules keep no hires (D-149)."""
        return False

    def task_action(self, actor: str, roll: str) -> Action | None:
        """A task's try is an ordinary test of the ability (D-145)."""
        return Action("test", actor, {"ability": roll}) if roll in ABILITIES else None

    def spring_trap(self, trap: JSON, victim: str, state: JSON, dice: Dice) -> Resolution:
        """A normal test of the trap's ability, or its damage, which armor doesn't stop."""
        changes = Changes(state)
        ability, dr = str(trap["skill"]), self._words[self._normal]
        strike = fight.test(self.pack, changes, victim, ability, dr, dice, [])
        # As in every test outside a fight, the total decides, also on a natural 1 or 20.
        good = strike.d20 + strike.modifier >= strike.dr
        name = self.pack.abilities[ability].name
        who, done = changes.name(victim), "passes" if good else "fails"
        summary = f"{who} {done} a {name} test to avoid harm"
        if not good:
            hurt = sheet.Roll(*trap["damage"])
            amount = sheet.roll(dice, hurt, "trap damage")
            pcs = self._pcs(state, victim)
            sheet.take_damage(changes, victim, amount, dice, self.pack, pc=victim in pcs, spec=hurt)
            summary = " ".join([f"{summary} and takes {amount} damage.", *changes.notes]).rstrip(
                "."
            )
        return Resolution(
            good,
            summary,
            changes.deltas,
            {"id": victim, "good": good, "test": _test_record(name, strike)},
        )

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

    def play_screens(self) -> tuple[str, ...]:
        return ("binnacle",)

    def terms(self) -> dict[str, str]:
        return sheet_view.terms(self.pack)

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
            ClockUnit("watch", sheet.WATCH, WATCHES, WATCHES[3:]),
            ClockUnit("day", sheet.DAY),
        )

    def walk_time(self, miles: float) -> int:
        return max(1, round(miles / sheet.WALK_MILES)) * sheet.HOUR

    def meets_on_foot(self, dice: Dice, room: bool = False) -> bool:
        odds = ROOM_ODDS if room else MEETS_ODDS
        (roll,) = dice.roll(1, odds, f"{BACKGROUND}someone on the way")
        return roll == 1

    def can_rise(self, character: JSON) -> bool:
        return not defeat.undead(character)

    def stand_up(self, character: JSON) -> JSON:
        whole = {"dead": False, **({"hp": m} if (m := character.get("max_hp")) else {})}
        return whole | {k: v for k, v in sheet.HURTS.items() if character.get(k) is not None}

    # --- actions ----------------------------------------------------------------------

    def action_schema(self) -> JSON:
        ability = {
            "enum": list(ABILITIES),
            "description": "The ability tested: "
            + "; ".join(f"{a}: {self.pack.abilities[a].text}" for a in ABILITIES),
        }
        upgrades = self.pack.sea.upgrades if self.pack.sea is not None else {}
        paid = {
            "type": "integer",
            "description": "Silver the party already handed over for it on an earlier turn.",
        }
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
        subjects = features.subjects(self.pack.features)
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
                                **(
                                    {"about": {**ABOUT_SCHEMA, "enum": subjects}}
                                    if subjects
                                    else {}
                                ),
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
                                    "steps (about 10 feet). On a fight board code decides.",
                                },
                                **(
                                    {"thrown": THROWN_SCHEMA}
                                    if any(w.throw for w in self.pack.gear.weapons.values())
                                    else {}
                                ),
                                **(
                                    {"leap": LEAP_SCHEMA}
                                    if any(f.leap for f in self.pack.features.values())
                                    else {}
                                ),
                            },
                        },
                    },
                },
                *([MOVE_SCHEMA] if self.pack.movement is not None else []),
                {
                    "description": "Reload the gun in hand: one step of its reloading. Uses "
                    "no shot until it is fired.",
                    "properties": {
                        "kind": {"const": "reload"},
                        "params": {
                            "properties": {"target": STAB_SCHEMA}
                            if any(f.bayonet for f in self.pack.features.values())
                            else {}
                        },
                    },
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
                    "description": "Put on a carried hat, clothes or armor. What was worn "
                    "there goes back to the pack.",
                    "properties": {
                        "kind": {"const": "wear"},
                        "params": {
                            "required": ["item"],
                            "properties": {"item": {"type": "string"}},
                        },
                    },
                },
                {
                    "description": "Take command of the ship the party is aboard: it "
                    "becomes the party's ship and this character its captain.",
                    "properties": {"kind": {"const": "take_command"}, "params": {"properties": {}}},
                },
                {
                    "description": "What becomes of a beaten ship lashed to the party's after "
                    "boarding: the party takes command of it (old: what becomes of the "
                    "party's own ship), casts off from it, or scuttles it; or it shifts "
                    "the ship's cargo to its own hold (what: one of the goods, or left out "
                    "for all that fits), searches her cabin and stores, or takes her "
                    "surviving crew prisoner (crew). bring: some of the party's crew sail the "
                    "beaten ship along to sell her in port; as old, the party's own ship.",
                    "properties": {
                        "kind": {"const": "prize"},
                        "params": {
                            "required": ["way"],
                            "properties": {
                                "way": {"enum": list(prizes.WAYS)},
                                "old": {"enum": list(prizes.OLD)},
                                "what": {"type": "string"},
                            },
                        },
                    },
                },
                {
                    "description": "What the party does with prisoners held aboard its ship: "
                    "they join its crew, are set free, or are handed over to someone for the "
                    "law, for a ransom or in exchange. count: how many, or left out for all.",
                    "properties": {
                        "kind": {"const": "captives"},
                        "params": {
                            "required": ["way"],
                            "properties": {
                                "way": {"enum": list(captives.WAYS)},
                                "count": {"type": "integer"},
                            },
                        },
                    },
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
                            "properties": {
                                **{store: {"type": "integer"} for store in STORES},
                                "paid": paid,
                            },
                        },
                    },
                },
                {
                    "description": "Mend the party's ship (work: hull, armor or careen; by: "
                    "crew or shipwright; days of hull work). The crew mends the hull to half "
                    "at sea; a shipwright and armor or careening need port.",
                    "properties": {
                        "kind": {"const": "repair_ship"},
                        "params": {
                            "properties": {
                                "work": {"enum": list(yard.WORKS)},
                                "by": {"enum": list(yard.BY)},
                                "days": {"type": "integer"},
                                "paid": paid,
                            },
                        },
                    },
                },
                {
                    "description": "Buy a shipwright's upgrade for the party's ship in port "
                    "(once each).",
                    "properties": {
                        "kind": {"const": "upgrade_ship"},
                        "params": {"properties": {"upgrade": upgrade, "paid": paid}},
                    },
                },
                *self._bribe_schema(),
                {
                    "description": "Buy trade goods in port at the port's price (slots: how "
                    "many, 1 when left out). Code takes the silver.",
                    "properties": {
                        "kind": {"const": "buy_cargo"},
                        "params": {
                            "properties": {
                                "what": {"type": "string"},
                                "slots": {"type": "integer"},
                                "paid": paid,
                            },
                        },
                    },
                },
                {
                    "description": "Sell cargo in port at the port's price (what: one "
                    "of the goods, or left out for all; slots: how many, or left out for all of "
                    "it). Code pays the party.",
                    "properties": {
                        "kind": {"const": "sell_cargo"},
                        "params": {
                            "properties": {
                                "what": {"type": "string"},
                                "slots": {"type": "integer"},
                            },
                        },
                    },
                },
                {
                    "description": "Carry goods to another port for pay: in port, take on "
                    "freight for the port named in to, or deliver what is aboard for this port "
                    "(leave out to). Code sets the pay, half now and half on delivery.",
                    "properties": {
                        "kind": {"const": "freight"},
                        "params": {"properties": {"to": {"type": "string"}}},
                    },
                },
                {
                    "description": "Sell the captured ship the party has brought to port, with "
                    "the cargo aboard her, at the rules' fixed price. Code pays the party.",
                    "properties": {"kind": {"const": "sell_prize"}, "params": {}},
                },
                {
                    "description": "Load (slots above 0) or unload (below 0) cargo slots on "
                    "the party's ship without selling (what: the goods, never people). Trade "
                    "goods loaded this way are bought in port at their price; goods carried for "
                    "someone else are named as freight, such as 'freight for Olla'.",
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
                    "description": "Cannons on the party's ship: mount spare ones from the hold, "
                    "stow mounted ones in it, or lose them for good (thrown overboard, sold, "
                    "taken).",
                    "properties": {
                        "kind": {"const": "cannons"},
                        "params": {
                            "required": ["way", "count"],
                            "properties": {
                                "way": {"enum": list(guns.WAYS)},
                                "count": {"type": "integer"},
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
                    "when it has any. In a sea fight only one that turns the wind; side is "
                    "where it should blow from.",
                    "properties": {
                        "kind": {"const": "pray"},
                        "params": {
                            "properties": {
                                "prayer": prayer,
                                "targets": targets,
                                "side": {"enum": list(hexes.FACINGS)},
                            }
                        },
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
                    "A failure brings a mishap. wind: for one that commands the weather. "
                    "A target may be far away only for one that names someone met.",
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
                                "wind": {"enum": list(rites.WINDS)},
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
                    "description": "Hire new hands for the party ship's crew in port, at the "
                    "rules' fixed price. count: how many, or left out for all it has room "
                    "and silver for.",
                    "properties": {
                        "kind": {"const": "hire_crew"},
                        "params": {"properties": {"count": {"type": "integer"}}},
                    },
                },
                {
                    "description": "Some of the ship's crew go ashore with the party, where "
                    "they fight beside it, or go back aboard. Taking them needs the ship at "
                    "hand. count: how many are to be with the party, 0 to send them all back, "
                    "or left out for as many as may.",
                    "properties": {
                        "kind": {"const": "landing_party"},
                        "params": {"properties": {"count": {"type": "integer"}}},
                    },
                },
                {
                    "description": "Something that lifts the crew's spirits: a prize taken, "
                    "or shore leave in port, which takes a few days.",
                    "properties": {
                        "kind": {"const": "crew_event"},
                        "params": {"properties": {"event": {"enum": list(yard.EVENTS)}}},
                    },
                },
                {
                    "description": "Divide the party's plunder (silver, or left out for all "
                    "the ship earned) with the crew: equal shares, where the captain may take "
                    "more, or half to the crew.",
                    "properties": {
                        "kind": {"const": "share_plunder"},
                        "params": {
                            "properties": {
                                "silver": {"type": "integer"},
                                "captain_shares": {"type": "integer"},
                                "crew": {"enum": ["equal", "half"]},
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
                    "For something_else, say `what`; for turn_wind (a specialist), the `side` "
                    "the wind blows from and its `speed` (-1, 0 or 1). "
                    "Big ships' guns may be ordered once for each PC firing them.",
                    "properties": {
                        "kind": {"const": "ship_turn"},
                        "params": {
                            "properties": {
                                "way": {
                                    "const": "away",
                                    "description": "Only to run from the ships alongside "
                                    "that won't let the party's sail on: nothing else is "
                                    "needed then.",
                                },
                                "target": {"type": "string"},
                                "environment": {"type": "string"},
                                "winds": {
                                    "type": "boolean",
                                    "description": "Roll for changing winds this round, "
                                    "when the story calls for it.",
                                },
                                "black_flag": {
                                    "type": "boolean",
                                    "description": "The party raises the black flag as the "
                                    "fight starts, to frighten the enemy crew.",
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
                                            "side": {"enum": list(hexes.FACINGS)},
                                            "speed": {"type": "integer"},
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
                    "description": "Stay in a town or camp and let weeks pass at once, when the "
                    f"player says so, such as to spend the winter: up to {weeks.MOST} weeks, a "
                    "whole season. Costs board and lodging. For a night, use rest.",
                    "properties": {
                        "kind": {"const": "stay"},
                        "params": {
                            "required": ["weeks"],
                            "properties": {
                                "weeks": {"type": "integer", "minimum": 1, "maximum": weeks.MOST}
                            },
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

    def _bribe_schema(self) -> list[JSON]:
        fame = self.pack.sea.notoriety if self.pack.sea is not None else None
        if fame is None:
            return []
        text = (
            "Pay the officials of a nation's port to drop the price that nation has put on the "
            "party's head: silver for silver. Give the silver offered; "
            "leave it out to pay off all of it. Code takes the silver."
        )
        params = {"properties": {"silver": {"type": "integer"}}}
        kind = {"const": "pay_officials"}
        return [{"description": text, "properties": {"kind": kind, "params": params}}]

    def _foe_kinds(self) -> JSON:
        """The foe kinds the intent AI picks from on a foe's first fight (D-054)."""
        foes = {k: foe for k, foe in self.pack.gear.foes.items() if not foe.unique}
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
            "stay": self._stay,
            "treat": self._treat,
            "reaction": self._reaction,
            "reload": self._reload,
            "wield": self._wield,
            "wear": self._wield,
            "gear": self._gear,
            "take_command": self._take_command,
            "prize": self._prize,
            "captives": self._captives,
            "sail": self._sail,
            "crew_morale": self._crew_morale,
            "provision": self._provision,
            "repair_ship": self._repair_ship,
            "upgrade_ship": self._upgrade_ship,
            "pay_officials": self._pay_officials,
            "stow_cargo": self._stow_cargo,
            "buy_cargo": self._buy_cargo,
            "freight": self._freight,
            "sell_cargo": self._sell_cargo,
            "sell_prize": self._sell_prize,
            "cannons": self._cannons,
            "crew_event": self._crew_event,
            "hire_crew": self._hire_crew,
            "landing_party": self._landing_party,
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
        }.get(action.kind)
        if handler is None:
            raise ValueError(f"unknown action kind {action.kind!r}")
        fight_now = state.get("fight")
        if (
            isinstance(fight_now, dict)
            and fight_now.get("sea")
            and action.kind not in SEA_FIGHT_ACTIONS
            and self._wind_prayer(action) is None
        ):
            who = changes.name(action.actor)
            return Resolution(False, f"{who} is in a sea fight: give the ship's turn (D-124)")
        self._watch(state, changes, action.actor)
        sheet.bleed_out(changes)
        fight.perish(self.pack, changes, changes.ids())
        if (why := berths.refuses(changes, action)) and not fight_now:
            return Resolution(False, why)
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
            done = Resolution(False, reason, deltas=changes.deltas)
            return self._acted(done, state, changes, action.actor) if done.deltas else done
        bled = list(changes.deltas)
        changes.acted = _acted_before(state, action)
        start = len(dice.log)
        result = self._acted(handler(action, state, changes, dice), state, changes, action.actor)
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
        subject = action.params.get("about")
        for name, shift in features.about(self.pack.features, changes[action.actor], subject):
            dr += shift
            rows.append([name, f"DR {shift:+d}"])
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
        foes = self.pack.gear.foes
        kind = foes.get(char.get(FIGHTS_AS) or "") or foes.get(foe.kind or "")
        if kind is not None:
            values = fight.foe_values(kind, max(1, sheet.roll(dice, kind.hp, f"{name} HP")))
            for key, value in values.items():
                changes.set(foe.id, key, value)
            person = kind.creature == "humanoid"
            spoils.equip(self.pack, changes, foe.id, kind, person, dice)
            if person and not kind.penniless:
                self._packs_healing(changes, foe.id, dice)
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
        pet = "animal" if char.get("pet_of") else None
        creature = foe.creature or char.get("creature") or pet
        if creature is not None:
            changes.set(foe.id, "creature", creature)
        person = creature in (None, "humanoid")
        spoils.equip(self.pack, changes, foe.id, None, person, dice)
        if person:
            self._packs_healing(changes, foe.id, dice)

    def loot_refusal(self, holder: str, state: JSON) -> str | None:
        return spoils.refusal(holder, state)

    def worn_gear(self, holder: str, state: JSON) -> dict[str, list[StateDelta]]:
        return spoils.worn(self.pack, holder, state)

    def keepsakes(self, state: JSON) -> tuple[str, ...]:
        return spoils.keepsakes(state)

    def name_keepsake(self, holder: object, item: object, state: JSON) -> list[StateDelta]:
        return spoils.name_keepsake(self.pack, state, holder, item)

    def _packs_healing(self, changes: Changes, foe: str, dice: Dice) -> None:
        """Now and then a person met in a fight carries something to treat wounds with, unless
        they had one already (D-283). What they don't use can be looted."""
        items = self.pack.treatment.items
        if not items or sheet.carried_key(changes[foe], items):
            return
        (roll,) = dice.roll(1, HEALING_ODDS, f"{BACKGROUND}{changes.name(foe)} carries healing")
        if roll == 1:
            changes.set(foe, "items", {**(changes[foe].get("items") or {}), items[0]: 1})

    def _foe_treats(self, changes: Changes, foe: str, dice: Dice) -> bool:
        """A badly wounded foe treats itself in place of attacking, and the item is gone."""
        treatment, name = self.pack.treatment, changes.name(foe)
        kit = sheet.carried_key(changes[foe], treatment.items)
        if kit is None or not targets.badly_wounded(changes[foe]):
            return False
        sheet.use_item(changes, foe, kit)
        gained = sheet.heal(changes, foe, sheet.roll(dice, treatment.heal, f"{name} treatment"))
        changes.notes.append(f"{name} uses {kit} instead of attacking and heals {gained}.")
        return True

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
        stab = None
        if action.params.get("bayonet") is True and weapon is not None and weapon.gun:
            stab = features.bayonet(self.pack.features, changes[action.actor])
        if (
            weapon is not None
            and weapon.gun
            and stab is None
            and weapon.name not in (changes[action.actor].get("loaded") or ())
        ):
            return Resolution(False, f"{who}'s {weapon.name} is not loaded")
        ground = self.ground(changes, state.get("fight"), panel.party_here(state, action.actor))
        close = action.params.get("close") is True
        throw = weapon.throw if weapon and action.params.get("thrown") is True else None
        leap = None
        if action.params.get("leap") is True and throw is None and not (weapon and weapon.ranged):
            leap = features.leap(self.pack.features, changes[action.actor])
        if ground is not None:
            self._get_at(changes, ground, action.actor, target, throw, touch=stab is not None)
            if leap is not None and not ground.moved.get(action.actor):
                raise IntentError(panel.NO_RUN_UP)
            self._see(changes, ground)
            close = self._up_close(ground, weapon, action.actor, target)
        danger = next((f for f in action.foes if f.id == target), Foe(target))
        self._first_fight(changes, danger, dice)
        fight_now = state.get("fight") or {}
        lurking = fight_now.get("unseen", ()) if fight_now.get("round") == 1 else action.surprise
        unseen = action.actor in lurking
        here = panel.party_here(state, action.actor)
        bout = self._bout(changes, state.get("fight"), here, action.actor, target, action.foes)
        up = sheet.can_fight(changes[target], changes.clock)
        changes.acted.add(action.actor)  # what a natural 1 does to them lasts their next turn
        strike = fight.player_attack(
            self.pack,
            changes,
            action.actor,
            target,
            dice,
            target_is_pc=target in self._pcs(state, action.actor),
            close=close,
            over=over,
            unseen=unseen,
            bout=bout,
            thrown=throw is not None,
            leap=leap,
            stab=stab,
        )
        self._blow(changes, action.actor, target, strike)
        more = []
        if stab is None:
            more = self._more_attacks(
                state, changes, action, target, dice, strike, close, bout, unseen
            )
        told = [  # the roll card shows the first attack and tells the others below it
            "Next attack: "
            + ("sure to land" if s.sure else f"d20 {s.d20} {s.modifier:+d} vs DR {s.dr}")
            + f", {_struck(s)}."
            for s in more
        ]
        if strike.tried:
            told.insert(0, strike.tried)
        felled = up and not sheet.can_fight(changes[target], changes.clock)
        self._noted(state, changes, ground, action.actor, target, strike.ranged, felled)
        changes.notes.extend(f"{who}'s {line[0].lower()}{line[1:]}" for line in told)
        total = sum(s.damage for s in (strike, *more) if s.hit)
        does = f"{who} attacks {whom}"
        if throw is not None and weapon is not None:
            does = f"{who} throws the {weapon.name} at {whom}"
        elif leap is not None:
            does = f"{who} leaps at {whom}"
        elif stab is not None:
            does = f"{who} stabs at {whom}"
        befell = [n for s in (strike, *more) for n in s.befell]
        struck = "; then ".join(_struck(s) for s in (strike, *more))
        turn = {"hit": strike.hit or any(s.hit for s in more), "damage": total}
        return Resolution(
            success=strike.hit,
            summary=f"{does}: {struck}" + (". " + " ".join(befell) if befell else ""),
            deltas=changes.deltas,
            details={
                "test": _test_record(self.pack.abilities[strike.ability].name, strike),
                "soak": strike.soak,
                "slip": strike.rows,
                "notes": changes.notes,
                "attack": {"name": who, "target": whom, **turn},
                # Always written, so a luck spend that ends the turn sooner clears them.
                "first": {"hit": strike.hit, "damage": strike.damage} if more else None,
                "more": told,
                "befell": befell,
                **({"ambush": list(strike.ambush)} if strike.ambush else {}),
            },
        )

    def _more_attacks(
        self,
        state: JSON,
        changes: Changes,
        action: Action,
        target: str,
        dice: Dice,
        first: fight.Strike,
        close: bool,
        bout: Bout,
        unseen: bool,
    ) -> list[fight.Strike]:
        """The extra attacks a condition or a feature gives in a turn, at the same target
        while it stands and the weapon, or another like it, is ready; a fumble ends the turn."""
        out: list[fight.Strike] = []
        actor = action.actor
        # The first attack has shot at them by now, and has used up an ally's blow.
        bout = replace(bout, shot_before=bout.shot_before or first.ranged, set_on=False)
        for n in range(2, fight.attacks_a_turn(self.pack, changes[actor], changes.clock) + 1):
            last = out[-1] if out else first
            if last.fumble or last.thrown:
                break
            weapon = fight.weapon_in_hand(self.pack, changes[actor])
            named = weapon.name if weapon else None
            knack = features.attacks(self.pack.features, changes[actor], named)
            if weapon is not None and weapon.gun:
                if weapon.name not in (changes[actor].get("loaded") or ()):
                    if knack is None or not worn.spares(changes[actor], weapon.name)[0]:
                        break
                    worn.wear(self, changes, actor, weapon.name)  # draws the next one
            if not all(sheet.can_fight(changes[e], changes.clock) for e in (actor, target)):
                break
            out.append(
                fight.player_attack(
                    self.pack,
                    changes,
                    actor,
                    target,
                    fight.Labelled(dice, f"(attack {n})"),
                    target_is_pc=target in self._pcs(state, actor),
                    close=close,
                    unseen=unseen,
                    bout=bout,
                    sure=knack is not None and knack.follow_up and last.hit,
                )
            )
            self._blow(changes, actor, target, out[-1])
        return out

    def _bout(
        self,
        changes: Changes,
        fight_now: JSON | None,
        here: Sequence[str],
        actor: str,
        target: str,
        foes: Sequence[Foe] = (),
    ) -> Bout:
        """How the fight has gone, for an attack by ``actor`` on ``target`` (D-360)."""
        others = {*((fight_now or {}).get("foes") or ()), *(f.id for f in foes)} - {target}
        friends = {*here, *_allies(changes)} - {actor, target}
        duel = not any(self._standing(changes, e) for e in others | friends if e in changes)
        return bouts.bout(fight_now, actor, target, duel, max(1, len(here)))

    def _noted(
        self,
        state: JSON,
        changes: Changes,
        ground: Ground | None,
        actor: str,
        target: str,
        shot: bool,
        felled: bool,
    ) -> None:
        """The fight remembers who stands where after an attack, and what features ask about."""
        before = panel.person_fight(state)
        if before is None:
            return
        now = ground.into(before) if ground is not None else before
        after = bouts.set_on(now, [(actor, target, shot)])
        if felled:
            after = bouts.killed(after, actor, target)
        changes.deltas.append(StateDelta("set", "@fight", "", after))

    # --- what happens on a fight board, act by act (D-254) ------------------------------

    def _look(self, changes: Changes, ground: Ground) -> acts.Look:
        up = ground.standing()
        lying = {
            eid: acts.DEAD if sheet.is_dead(changes[eid]) else acts.DOWN
            for eid in ground.at
            if eid not in up
            and changes[eid].get("fled") is not True
            and changes[eid].get("surrendered") is not True
        }
        at = {eid: sq for eid, sq in ground.at.items() if eid in up or eid in lying}
        hp = {eid: n for eid in at if (n := sheet.hp(changes[eid])) is not None}
        return acts.Look(ground.board, at, ground.party, up, hp, lying)

    def _see(self, changes: Changes, ground: Ground | None) -> None:
        if changes.watch is not None and ground is not None:
            changes.watch.see(self._look(changes, ground))

    def _watch(self, state: JSON, changes: Changes, actor: str) -> None:
        """Start writing down what happens from here on, in a fight on a board."""
        ground = self.ground(changes, state.get("fight"), panel.party_here(state, actor))
        if ground is not None:
            changes.watch = acts.Watch(ground.ways, self._look(changes, ground))

    def _acted(self, done: Resolution, state: JSON, changes: Changes, actor: str) -> Resolution:
        """``done`` with what the action did since :meth:`_watch`, and whom it hurt."""
        if hurt := targets.hurt(state, changes, done):
            done = replace(done, details={**done.details, targets.HURT_NOW: hurt})
        if changes.watch is None:
            return done
        fights = [d.value for d in done.deltas if d.target == "@fight" and d.value]
        fight_now = fights[-1] if fights else state["fight"]
        self._see(changes, self.ground(changes, fight_now, panel.party_here(state, actor)))
        return replace(done, details={**done.details, acts.OWN: changes.watch.acts})

    def _blow(self, changes: Changes, who: str, target: str, strike: fight.Strike) -> None:
        """Write down an attack of a player character's."""
        how = "shot" if strike.ranged else "strike"
        if changes.watch is not None:
            changes.watch.attack(who, target, strike.hit, strike.damage, how)

    # --- moving on a fight board (D-236) ----------------------------------------------

    def ground(self, changes: Changes, fight_now: JSON | None, party: list[str]) -> Ground | None:
        """The board of a land fight and who stands where; ``None`` without one."""
        move = self.pack.movement
        if move is None or not fight_now or "board" not in fight_now or fight_now.get("sea"):
            return None  # a sea fight's board is hexes (D-123)
        party = [*party, *_allies(changes)]

        def up(eid: str) -> bool:
            if eid not in changes:
                return False
            if eid in party:
                return self._stands(changes, eid)
            return self._standing(changes, eid)

        pace = {}
        if sheet.is_night(changes.clock):
            pace = {
                e: features.night_pace(self.pack.features, changes[e])
                for e in party
                if e in changes
            }
        return Ground(move, fight_now, party, up, pace)

    def steps_left(self, changes: Changes, ground: Ground, eid: str) -> int:
        """Squares ``eid`` can still walk this round: none while a condition holds them."""
        held = fight.held(self.pack, changes[eid], changes.clock)
        return 0 if held else ground.left(eid)

    def _up_close(self, ground: Ground, weapon: Weapon | None, actor: str, target: str) -> bool:
        return (
            weapon is not None
            and weapon.close_range > 0
            and ground.in_range(actor, target, weapon.close_range)
        )

    def _get_at(
        self,
        changes: Changes,
        ground: Ground,
        actor: str,
        target: str,
        throw: Throw | None,
        touch: bool = False,
    ) -> None:
        """Walk the attacker to where the weapon in hand gets at the target, or refuse with
        the reason. A shot or a ``throw`` is taken from where they stand. To ``touch``
        someone takes the reach of a hand, whatever they hold."""
        who, whom = changes.name(actor), changes.name(target)
        limit = fight.hand_feet(self.pack, ground.move, changes[actor])
        if throw is not None:
            limit = throw.range or None
        if touch:
            limit = ground.move.square
        if ground.in_range(actor, target, limit):
            return
        weapon = None if touch else fight.weapon_in_hand(self.pack, changes[actor])
        away = ground.feet(actor, target)
        if weapon is not None and (weapon.ranged or throw is not None):
            if limit is not None and away > limit:
                raise IntentError(
                    f"{whom} is {away} {UNIT} away: the {weapon.name} reaches {limit} {UNIT}"
                )
            by = ground.sight(actor, target).by
            raise IntentError(f"{who} has no clear shot at {whom}: {by} is in the way")
        steps = self.steps_left(changes, ground, actor)
        if ground.close_in(actor, target, [limit], steps):
            changes.notes.append(f"{who} closes in on {whom}.")
            return
        if held := fight.held(self.pack, changes[actor], changes.clock):
            raise IntentError(f"{whom} is out of reach, and {who} is {held} and can't move")
        left = steps * ground.move.square
        if away - (limit or 0) <= left:
            raise IntentError(f"{who} can't get to {whom} this turn: the way is too long or barred")
        raise IntentError(
            f"{whom} is out of reach: {away} {UNIT} away, with {left} {UNIT} of movement left "
            "this turn"
        )

    def _move(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        """Walk toward someone, to a square, or away from every foe, with the movement left
        this round. It rolls nothing, and with a button the round goes on after it."""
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
        toward, to = action.params.get("toward"), action.params.get("to")
        if isinstance(to, str):
            square = parse_square(to)
            if square is None:
                raise IntentError(f"{to!r} is not a square name like D8")
            if square == ground.at[actor]:
                raise IntentError(f"{who} already stands on {square_name(square)}")
            if not ground.walk_to(actor, square, steps):
                raise IntentError(
                    f"{who} can't move to {square_name(square)}: it is taken, too far, or the "
                    "way is barred"
                )
            told = f"moves to {square_name(square)}"
        elif toward is not None:
            if toward not in ground.at or toward == actor:
                raise UnknownTargetError(str(toward))
            whom = changes.name(toward)
            if not ground.feet(actor, toward):
                raise IntentError(f"{who} is already next to {whom}")
            limit = fight.hand_feet(self.pack, ground.move, changes[actor])
            # Up to where the weapon gets at them; who is there already goes all the way.
            near = [ground.move.square if ground.in_range(actor, toward, limit) else limit]
            if not (
                ground.close_in(actor, toward, near, steps) or ground.approach(actor, toward, steps)
            ):
                raise IntentError(f"{who} has no free square to move to")
            away = ground.feet(actor, toward)
            told = f"moves closer to {whom}" + (f", now {away} {UNIT} away" if away else "")
        else:
            if not ground.back_off(actor, steps):
                raise IntentError(f"{who} has nowhere farther from the foes to go")
            told = "moves away from the foes"
        delta = StateDelta("set", "@fight", "", ground.into(state["fight"]))
        return Resolution(True, f"{who} {told}", [*changes.deltas, delta], {"moving": True})

    def _end_turn(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        """The button that ends the round for a hero who has moved and does nothing more."""
        if not state.get("fight"):
            raise StoryOnly("there is no turn to end outside a fight")
        return Resolution(True, f"{changes.name(action.actor)} ends the turn", changes.deltas)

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

    def _reload(
        self,
        action: Action,
        state: JSON,
        changes: Changes,
        dice: Dice,
        over: fight.Overrides | None = None,
    ) -> Resolution:
        """One step of reloading; with a blade on the gun, a stab at the ``target`` too."""
        done, target = self._load(action.actor, changes), action.params.get("target")
        if target is None or not done.success:
            return done
        if features.bayonet(self.pack.features, changes[action.actor]) is None:
            raise IntentError(f"{changes.name(action.actor)} has no blade on the gun")
        attack = replace(action, kind="attack", params={"target": target, "bayonet": True})
        blow = self._attack(attack, state, changes, dice, over)
        return replace(blow, summary=f"{done.summary}. {blow.summary}")

    def _load(self, actor: str, changes: Changes) -> Resolution:
        char = changes[actor]
        who = changes.name(actor)
        weapon = fight.weapon_in_hand(self.pack, char)
        if weapon is None or not weapon.gun:
            return Resolution(False, f"{who} has no gun in hand to reload")
        ready = weapon.name in (char.get("loaded") or ())
        if ready and not worn.spares(char, weapon.name)[1]:
            return Resolution(False, f"{who}'s {weapon.name} is already loaded")
        if not self.shot_left(char):
            return Resolution(False, f"{who} has no {self.pack.gear.shot} left")
        needed = features.reload_actions(self.pack.features, char) or weapon.reload
        if ready:
            done = worn.load_spare(changes, actor, weapon.name, needed)
            how = "reloads" if done >= needed else "is reloading"
            steps = "" if done >= needed else f" ({done} of {needed})"
            return Resolution(
                True, f"{who} {how} another {weapon.name}{steps}", deltas=changes.deltas
            )
        done = (char.get("reloading") or {}).get(weapon.name, 0) + 1
        if done >= needed:
            changes.set(actor, "reloading", {})
            changes.set(actor, "loaded", [*(char.get("loaded") or []), weapon.name])
            summary = f"{who} reloads the {weapon.name}"
        else:
            changes.set(actor, "reloading", {weapon.name: done})
            summary = f"{who} is reloading the {weapon.name} ({done} of {needed})"
        return Resolution(True, summary, deltas=changes.deltas)

    def shot_left(self, char: JSON) -> int:
        """The shot a character has to load with."""
        return worn.shot_left(self.pack, char)

    def loads_another(self, char: JSON, gun: str) -> bool:
        """Whether someone who fires several such guns in a turn has one in the pack to load."""
        knack = features.attacks(self.pack.features, char, gun)
        return knack is not None and worn.spares(char, gun)[1] > 0

    def _wield(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        """Take a weapon in hand, or put on a hat or armor."""
        asked = action.params.get("weapon", action.params.get("item", ""))
        if state.get("fight") and str(asked).lower() in {a.lower() for a in self.pack.gear.armor}:
            return Resolution(False, "There is no time to change armor in a fight")
        return worn.wear(self, changes, action.actor, str(asked))

    def _gear(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        return worn.move(self, action, state, changes)

    def worn_items(self, character: JSON) -> tuple[str, ...]:
        worn_now = (character.get(field) for field in worn.FIELDS.values())
        return tuple(name for name in worn_now if isinstance(name, str) and name)

    def gear_page(self, actor: str, state: JSON) -> GearPage:
        """What the character wears, holds and carries, for the Inventory page (D-250)."""
        return worn.page(self, actor, state)

    def _take_command(
        self, action: Action, state: JSON, changes: Changes, dice: Dice
    ) -> Resolution:
        who = changes.name(action.actor)
        here = ships.ship_place(state, (state.get("scene") or {}).get("location"))
        if here is None or ships.block(state["entities"][here], self.pack.ships) is None:
            return Resolution(False, f"{who} is not aboard a ship")
        if state.get("fight"):
            return Resolution(False, f"{who} can't take command mid-fight")
        near = changes[here].get(IN_SIGHT_OF)
        if near in changes:  # met at sea: it lies where the ship it was met from does
            for key in (sailing.AT, "inside"):
                if key in changes[near]:
                    changes.set(here, key, changes[near][key])
            others.forget(changes, here, IN_SIGHT_OF, SIGHTED)
        taken = changes[here].get("ship") or {}
        if taken.get("broken") and changes[action.actor].get("own_ship") != here:
            changes.set(here, "ship", {**taken, "broken": False})  # a prize has a new crew
        self._own(changes, here, self._pcs(state, action.actor), action.actor)
        name = changes.name(here)
        return Resolution(True, f"{who} takes command of {name}", deltas=changes.deltas)

    def _prize(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        way, old = action.params.get("way"), action.params.get("old", "adrift")
        if way == "cargo":
            what = action.params.get("what")
            summary, taken = prizes.plunder(changes, state, action.actor, what, self.pack)
            told = {**LOOTED, "notes": changes.notes, "slip": [["Taken", taken]]}
            return Resolution(True, summary, deltas=changes.deltas, details=told)
        pcs = self._pcs(state, action.actor)
        if way == "cabin":
            summary, found = prizes.search(changes, state, action.actor, pcs, self.pack, dice)
            slip = [["Found", ", ".join(found)]]
            told = {**LOOTED, "notes": changes.notes, "papers": True, "slip": slip}
            return Resolution(True, summary, deltas=changes.deltas, details=told)
        if way == "crew":
            summary, count = prizes.capture(changes, state, action.actor, self.pack, dice)
            slip = [["Captured", f"{count} crew"]]
            told = {**LOOTED, "notes": changes.notes, "captured": True, "slip": slip}
            return Resolution(True, summary, deltas=changes.deltas, details=told)
        summary = prizes.settle(
            changes, state, action.actor, pcs, way, old, self.pack.ships, self.pack.sea
        )
        return Resolution(True, summary, deltas=changes.deltas, details={"notes": changes.notes})

    def _captives(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        here, block = self._own_ship(action, state, changes, ashore=True)
        way, count = action.params.get("way"), action.params.get("count")
        away = convoy.away(convoy.brought(changes, block, self.pack.ships))
        summary = captives.release(changes, here, block, way, count, away)
        told: JSON = {"notes": changes.notes}
        if way == captives.JOIN:  # as a press it is settled like the rest of that panel
            joined = captives.held(block) - captives.held(changes[here]["ship"])
            slip = [["Joined", f"{joined} prisoner{'' if joined == 1 else 's'}"]]
            told |= {**(LOOTED if block.get("boarded") else SETTLED), "slip": slip}
        if way == captives.HAND_OVER and self.pack.sea is not None:
            handed = captives.held(block) - captives.held(changes[here]["ship"])
            told["pays_most"] = most = handed * self.pack.sea.ransom
            changes.notes.append(f"Whoever takes them pays the party at most {most} silver in all.")
        return Resolution(True, summary, deltas=changes.deltas, details=told)

    def pursuers(self, state: JSON) -> tuple[str, ...]:
        here = ships.ship_place(state, (state.get("scene") or {}).get("location"))
        if here is None or state.get("fight"):
            return ()
        return tuple(pursuit.hunters(self.pack, Changes(state), here))

    def let_go(self, ship: str, state: JSON) -> list[StateDelta]:
        return pursuit.let_go(state, ship)

    def ship_holds(self, state: JSON) -> tuple[ShipHold, ...]:
        return prizes.ship_holds(Changes(state), state, _heroes(state)[0], self.pack)

    def trade_goods(self) -> Mapping[str, str]:
        goods = self.pack.sea.goods if self.pack.sea is not None else {}
        most = {name: f"at most {hold.slots(row.most)}" for name, row in goods.items() if row.most}
        return {
            name: "; ".join(part for part in (row.text, most.get(name, "")) if part)
            for name, row in goods.items()
        }

    def fill_holds(self, state: JSON, rows: Sequence[object]) -> tuple[list[StateDelta], list[str]]:
        changes = Changes(state)
        refused = prizes.fill_holds(changes, state, _heroes(state)[0], rows, self.pack)
        return changes.deltas, refused

    def _own(self, changes: Changes, ship: str, pcs: list[str], captain: str) -> None:
        for pc in pcs:
            if pc in changes:
                changes.set(pc, "own_ship", ship)
                changes.set(pc, "captain", pc == captain)

    def _own_ship(
        self, action: Action, state: JSON, changes: Changes, ashore: bool = False
    ) -> tuple[str, JSON]:
        """The party's ship the actor is aboard, outside any fight, or ``IntentError``. With
        ``ashore`` it may also lie in the port the actor is in."""
        who = changes.name(action.actor)
        here = ships.ship_place(state, (state.get("scene") or {}).get("location"))
        if here is None and ashore:
            here = port.ship_here(state, action.actor)
        if here is None or changes[action.actor].get("own_ship") != here:
            raise IntentError(f"{who} is not aboard the party's ship")
        block = ships.block(changes[here], self.pack.ships) or {}
        if block.get("sunk"):
            raise IntentError(f"{changes.name(here)} lies on the sea bed")
        return here, block

    def _cant_sail(self, changes: Changes, ship: str, block: JSON) -> str:
        """Why a ship can't sail for now, or empty."""
        name = changes.name(ship)
        if block.get("boarded"):
            return f"{name} is lashed to another ship: cast off or take command first"
        if block["hp"] <= 0:
            return f"{name} is a derelict and can't sail"
        if block.get("broken"):
            return f"{name}'s crew has broken and takes no orders"
        return berths.kept(changes, ship) or pursuit.held(self.pack, changes, ship)

    def _sail(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        if self.pack.sea is None:
            raise IntentError("this game has no sea travel")
        here, block = self._own_ship(action, state, changes)
        if state.get("fight"):
            return Resolution(False, f"{changes.name(here)} can't sail on mid-fight")
        if why := self._cant_sail(changes, here, block):
            return Resolution(False, why)
        if self.pack.sea.hex and "course" in (action.route or {}):  # on a chart (D-238)
            return self._set_course(changes, here, block, (action.route or {})["course"])
        if (held := sailing.held_course(changes, here, block)) and not action.params.get("to"):
            return self._set_course(changes, here, block, held)
        sailing.leave_chart(changes, here)
        hands.back(changes, here)
        voyage.sail_day(
            *(self.pack.sea, changes, here, block, action.params, dice, action.route),
            prize=convoy.brought(changes, block, self.pack.ships),
            aboard=[eid for eid in state["scene"]["present"] if eid in changes],
            loss=self.pack.rest.starving_loss,
        )
        summary = f"{changes.name(here)} sails for a day"
        return Resolution(True, summary, deltas=changes.deltas, details={"notes": changes.notes})

    def _set_course(
        self, changes: Changes, ship: str, block: JSON, course: JSON | None
    ) -> Resolution:
        """On a map with a chart, words only set the course: the Map tab sails it (D-238)."""
        name = changes.name(ship)
        if course is None:
            raise IntentError(f"there is no way by sea for {name} to get there")
        if "chase" not in course and (why := berths.off_course(changes, ship, course["to"])):
            return Resolution(False, why)
        now = sailing.held_course(changes, ship, block)
        # The same way on from the same spot is kept, with the points the player gave it.
        if (
            not now
            or now["to"] != course["to"]
            or sailing.ahead(now)[0] != sailing.ahead(course)[0]
        ):
            changes.set(ship, "ship", {**(changes[ship].get("ship") or {}), "course": course})
        return Resolution(
            True,
            f"{name}'s course is set"
            + (f" for {changes.name(course['to'])}" if course["to"] in changes else ""),
            deltas=changes.deltas,
            details={
                "notes": [
                    "Nothing is sailed yet and no time passes: the player sails the ship on the "
                    "Map tab. Tell at most the crew making ready, not the voyage or the arrival."
                ]
            },
        )

    # --- sailing freely (D-238) ---------------------------------------------------------

    def helm(self, state: JSON) -> Helm | None:
        entities = state["entities"]
        crew = [*(state.get("party") or ()), *entities]  # a lone hero is in no party list
        ship = next((s for pc in crew if (s := (entities.get(pc) or {}).get("own_ship"))), None)
        if self.pack.sea is None or not self.pack.sea.hex or ship not in entities:
            return None
        changes = Changes(state)
        block = ships.block(changes[ship], self.pack.ships)
        if block is None or block.get("sunk"):
            return None
        port = changes[ship].get("inside")
        name, spot = changes.name(ship), changes[ship].get(sailing.AT)
        if yard.in_port(changes, ship):  # however it got there: the story may bring it in
            spot = None
        course = sailing.held_course(changes, ship, block)
        sea = market.at(self.pack.sea, changes, ship)  # a prize sells at this port's prices
        aboard = ships.ship_place(state, (state.get("scene") or {}).get("location")) == ship
        return Helm(
            ship,
            (spot["point"][0], spot["point"][1]) if spot else None,
            None if spot else port,
            course,
            sailing.ahead(course),
            (
                *berths.facts(changes, ship),
                *sailing.ship_facts(sea, self.pack.ships, block, changes),
                *notoriety.facts(self.pack.sea, changes),
            ),
            f"{name} can't sail mid-fight"
            if state.get("fight")
            else f"The party is not aboard {name}"
            if not aboard
            else self._cant_sail(changes, ship, block),
            "" if aboard else f"Go aboard {name}",
            sailing.sights(changes, ship, self.pack.ships) if spot else (),
            sailing.dying(changes),
        )

    def give_ship(self, state: JSON, ship: str) -> list[StateDelta]:
        changes = Changes(state)
        held = changes[ship].get("ship") if ship in changes else None
        if not isinstance(held, dict) or not ships.whole_ok(held, self.pack.ships):
            raise IntentError(f"{ship} is not a ship the rules pack knows")
        crew = _heroes(state)
        hired = berths.captain(changes, ship) is not None
        self._own(changes, ship, crew, "" if hired else crew[0])
        return changes.deltas

    def sign_on(
        self, state: JSON, captain: str, size: int, manned: float, ship: str | None, dice: Dice
    ) -> tuple[str, list[StateDelta]]:
        changes, here = Changes(state), [(state.get("scene") or {}).get("location")]
        while here[-1] in changes and (inside := changes[here[-1]].get("inside")) not in here:
            here.append(inside)
        chain = [p for p in here if isinstance(p, str) and p in changes]
        ship = berths.moor(self.pack, changes, captain, size, manned, ship, chain, dice)
        self._own(changes, ship, _heroes(state), "")
        return ship, changes.deltas

    def pay_off(self, state: JSON, ship: str) -> Payday | None:
        changes = Changes(state)
        return berths.pay_off(self.pack, changes, ship, [p for p in _heroes(state) if p in changes])

    def sign_off(self, state: JSON, ship: str) -> list[StateDelta]:
        changes = Changes(state)
        berths.leave(changes, ship, [p for p in _heroes(state) if p in changes])
        return changes.deltas

    def nation_means(self, nation: JSON, names: Mapping[str, str]) -> tuple[str, ...]:
        return nations.means(nation, names)

    def reckoned(self, state: JSON) -> tuple[int, float, int]:
        changes, helm = Changes(state), self.helm(state)
        name = notoriety.now(self.pack.sea, changes) if self.pack.sea is not None else 0
        block = ships.block(changes[helm.ship], self.pack.ships) if helm is not None else None
        if helm is not None and berths.captain(changes, helm.ship) is not None:
            block = None  # another captain's ship makes nobody of a hand (D-382)
        if block is None or not block["crew_max"]:
            return 0, 0.0, name
        size = ships.size_of(self.pack.ships[block["type"]])
        return size, block["crew"] / block["crew_max"], name

    def _under_sail(self, state: JSON) -> tuple[Sea, Changes, str, JSON]:
        helm = self.helm(state)
        if helm is None or helm.refusal:
            raise IntentError(helm.refusal if helm else "the party has no ship to sail")
        changes = Changes(state)
        block = ships.block(changes[helm.ship], self.pack.ships)
        assert self.pack.sea is not None and block is not None
        return self.pack.sea, changes, helm.ship, block

    def sail(
        self, state: JSON, course: JSON, chart: Terrain, seed: int, until: int | None = None
    ) -> Passage:
        return self.sail_to(state, course, chart, seed, until, None)

    def sail_to(
        self,
        state: JSON,
        course: JSON,
        chart: Terrain,
        seed: int,
        until: int | None,
        coming: Coming | None,
    ) -> Passage:
        sea, changes, ship, block = self._under_sail(state)
        if hands.back(changes, ship):
            block[hands.ASHORE] = 0
        aboard = [eid for eid in state["scene"]["present"] if eid in changes]
        held = (sea, chart, self.pack.ships, changes, ship, block, course, seed)
        return sailing.Voyage(*held, self.pack.rest.starving_loss, coming).sail(until, aboard)

    def vessel(self, state: JSON, ship: str) -> Vessel | None:
        changes = Changes(state)
        block = ships.block(changes[ship], self.pack.ships) if ship in changes else None
        if block is None:
            return None
        mine = {changes[eid].get("own_ship") for eid in changes.ids()}
        mine = {s for s in mine if berths.captain(changes, s) is None}
        prizes_of = {
            (changes[eid].get("ship") or {}).get(convoy.BRINGS) for eid in mine if eid in changes
        }
        manned = block["crew"] / block["crew_max"] if block["crew_max"] else 0.0
        if block.get("sunk"):
            return Vessel(0.0, lost="sunk")
        if ship in mine or ship in prizes_of:
            return Vessel(0.0, lost="taken")
        return Vessel(min(1.0, manned), beaten=bool(block.get("broken")))

    def forecast(
        self, state: JSON, course: JSON, chart: Terrain, seed: int
    ) -> tuple[tuple[int, int, int], ...]:
        sea, changes, ship, block = self._under_sail(state)
        held = (sea, chart, self.pack.ships, changes, ship, block, course, seed)
        return sailing.Voyage(*held, self.pack.rest.starving_loss).forecast()

    def weather(self, state: JSON, seed: int) -> str:
        sea, clock = self.pack.sea, int(state.get("clock", 0))
        on = sea is not None and sea.weather
        return weather.of_day(sea, seed, clock // sheet.DAY).words(clock) if on else ""

    def _crew_morale(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        here, block = self._own_ship(action, state, changes)
        ok = voyage.morale(self.pack.sea, changes, here, block, dice)
        summary = f"{changes.name(here)}'s crew {'holds' if ok else 'breaks'}"
        return Resolution(ok, summary, deltas=changes.deltas, details={"notes": changes.notes})

    def _provision(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        here, block = self._own_ship(action, state, changes, ashore=True)
        in_port = yard.in_port(changes, here)
        if state.get("fight") or isinstance(block.get("voyage"), dict) or not in_port:
            # In port: moored at a location (a town, a cove), not out in a sea region.
            return Resolution(False, f"{changes.name(here)} takes on stores only in port")
        if why := nations.refuses(changes, here, "sells no stores to"):
            return Resolution(False, why)
        voyage.provision(changes, here, action.params)
        crewed = convoy.everyone(changes, block, self.pack.ships)
        cost = trade.stores_cost(self.pack.sea, crewed, action.params) if self.pack.sea else 0
        purse = self._purse(action, state, changes, here)
        had = purse.silver()
        purse.pay(cost, "that much")
        if cost:
            changes.notes.append(f"The stores cost {cost} silver, paid.")
        held = changes[here]["ship"]
        left = min(held.get(store) or 0 for store in STORES)
        got = ("Stores", f"{left} day{'' if left == 1 else 's'}")
        summary = f"{changes.name(here)} takes on stores"
        return self._paid(summary, changes, purse, had, got)

    def _purse(self, action: Action, state: JSON, changes: Changes, ship: str) -> Purse:
        """What the party can pay with for its ship. ``paid`` in the params counts too."""
        pcs = self._pcs(state, action.actor)
        return purse_of(changes, ship, pcs, action.actor, action.params.get("paid"))

    def _at_rest(self, action: Action, state: JSON, changes: Changes) -> tuple[str, JSON, Sea]:
        """The party's ship, outside a fight and not lashed to another, or ``IntentError``."""
        sea = self.pack.sea
        if sea is None:
            raise IntentError("this game has no ships at sea")
        here, block = self._own_ship(action, state, changes, ashore=True)
        if state.get("fight"):
            raise IntentError(f"{changes.name(here)} is in a fight")
        if block.get("boarded"):
            raise IntentError(f"{changes.name(here)} is lashed to another ship")
        return here, block, sea

    def _done(self, here: str, what: str, changes: Changes) -> Resolution:
        summary = f"{changes.name(here)}: {what}"
        return Resolution(True, summary, deltas=changes.deltas, details={"notes": changes.notes})

    def _paid(
        self,
        what: str,
        changes: Changes,
        purse: Purse,
        had: int,
        *got: tuple[str, str],
        days: bool = False,
    ) -> Resolution:
        """What the ship got in port and what it cost, as the strip the player sees too. The
        GM tells at once what took ``days``."""
        cost = had - purse.silver()
        rows = [list(row) for row in got] + [["Paid", f"{cost:,} silver"]] * bool(cost)
        told = {**SETTLED, "settled": not days, "notes": changes.notes, "slip": rows}
        return Resolution(True, what, deltas=changes.deltas, details=told)

    def _repair_ship(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        here, block, sea = self._at_rest(action, state, changes)
        if action.params.get("by") == "shipwright":
            if why := nations.refuses(changes, here, NO_SHIPWRIGHT):
                return Resolution(False, why)
            sea = nations.prices(sea, changes, here)
        purse = self._purse(action, state, changes, here)
        had = purse.silver()
        yard.mend(sea.repair, changes, here, block, action.params, purse)
        convoy.mended(changes, here, self.pack.ships, block, had - purse.silver())
        now = ships.block(changes[here], self.pack.ships) or block
        got = {
            "hull": ("Hull", f"{now['hp']} of {now['max_hp']}"),
            "armor": ("Armor", "Mended"),
            "careen": ("Hull", "Cleaned"),
        }[action.params.get("work", "hull")]
        return self._paid(f"{changes.name(here)}: repairs", changes, purse, had, got, days=True)

    def _upgrade_ship(
        self, action: Action, state: JSON, changes: Changes, dice: Dice
    ) -> Resolution:
        here, block, sea = self._at_rest(action, state, changes)
        if why := nations.refuses(changes, here, NO_SHIPWRIGHT):
            return Resolution(False, why)
        sea = nations.prices(sea, changes, here)
        purse = self._purse(action, state, changes, here)
        had = purse.silver()
        up = yard.upgrade(sea.upgrades, changes, here, block, action.params, purse)
        got = ("Bought", up.name[:1].upper() + up.name[1:])
        return self._paid(f"{changes.name(here)}: an upgrade", changes, purse, had, got)

    def _pay_officials(
        self, action: Action, state: JSON, changes: Changes, dice: Dice
    ) -> Resolution:
        """Bribes in a port a nation holds, even one shut to the party's ship (D-258)."""
        if state.get("fight"):
            raise IntentError("no one takes a bribe mid-fight")
        if self.pack.sea is None:
            raise IntentError("this game has no ships at sea")
        who = action.actor
        place = (state.get("scene") or {}).get("location")
        paid = action.params.get("silver")
        if why := notoriety.pay(self.pack.sea, changes, who, place, paid):
            return Resolution(False, why)
        summary = f"{changes.name(who)} pays the officials"
        return Resolution(True, summary, deltas=changes.deltas, details={"notes": changes.notes})

    def _stow_cargo(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        here, block = self._own_ship(action, state, changes)  # one lashed to a prize too
        if state.get("fight"):
            raise IntentError("no one shifts cargo mid-fight")
        purse = self._purse(action, state, changes, here)
        sea = market.at(self.pack.sea or Sea(), changes, here)
        slots, what = action.params.get("slots"), str(action.params.get("what"))
        if type(slots) is int and slots > 0 and trade.price(sea, block, what):
            if why := nations.refuses(changes, here, "sells nothing to"):
                return Resolution(False, why)
        yard.stow(changes, here, block, action.params, sea, purse)
        return self._done(here, "cargo", changes)

    def _buy_cargo(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        here, block, sea = self._at_rest(action, state, changes)
        if why := nations.refuses(changes, here, "sells nothing to"):
            return Resolution(False, why)
        what, slots = action.params.get("what"), action.params.get("slots", 1)
        name = hold.find(dict.fromkeys(sea.goods, 0), str(what))
        if name is None:
            raise IntentError(f"trade goods with a price: {', '.join(sea.goods) or 'none'}")
        if type(slots) is not int or slots < 1:
            raise IntentError("slots is a whole number of 1 or more")
        purse = self._purse(action, state, changes, here)
        had, sea = purse.silver(), market.at(sea, changes, here)
        yard.stow(changes, here, block, {"what": name, "slots": slots}, sea, purse)
        got = ("Bought", f"{name}, {hold.slots(slots)}")
        return self._paid(f"{changes.name(action.actor)} buys cargo", changes, purse, had, got)

    def _freight(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        """Take goods to another port for pay, or hand them over there (D-397)."""
        here, block, _ = self._at_rest(action, state, changes)
        if not yard.in_port(changes, here):
            raise IntentError("freight is taken and delivered in port")
        if why := nations.refuses(changes, here, "has no freight for"):
            return Resolution(False, why)
        purse, to = self._purse(action, state, changes, here), action.params.get("to")
        if to is None:
            did, slip = "delivers", freight.deliver(changes, here, block, purse)
        else:
            did, slip = "takes on", freight.take(changes, here, block, to, action.route, purse)
        told = {**SETTLED, "pays_most": 0, "notes": changes.notes, "slip": slip}
        summary = f"{changes.name(action.actor)} {did} freight"
        return Resolution(True, summary, deltas=changes.deltas, details=told)

    def _sell_cargo(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        here, block, sea = self._at_rest(action, state, changes)
        if not yard.in_port(changes, here):
            raise IntentError("cargo is sold in port")
        if why := nations.refuses(changes, here, "buys nothing from"):
            return Resolution(False, why)
        purse, what = self._purse(action, state, changes, here), action.params.get("what")
        sea = market.at(sea, changes, here)
        sold = trade.sell(sea, block, what, action.params.get("slots"), purse)
        told = {**SETTLED, "pays_most": 0, "notes": changes.notes, "slip": [["Sold", sold]]}
        summary = f"{changes.name(action.actor)} sells cargo"
        return Resolution(True, summary, deltas=changes.deltas, details=told)

    def _sell_prize(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        here, block, sea = self._at_rest(action, state, changes)
        if not yard.in_port(changes, here):
            raise IntentError("a ship is sold in port")
        prize = convoy.brought(changes, block, self.pack.ships)
        why = nations.refuses(changes, here, "buys nothing from")
        if why := why or (port.refuses(changes, here, prize[0]) if prize else ""):
            return Resolution(False, why)
        purse, sea = self._purse(action, state, changes, here), market.at(sea, changes, here)
        eid, silver, back, lost = convoy.sell(sea, changes, here, self.pack.ships, purse)
        name = convoy.title(changes, eid)
        crew = f"{back} back aboard" + (f", {lost} left" if lost else "")
        slip = [["Sold", f"{name} · {silver:,} silver"], ["Crew", crew]]
        told = {**SETTLED, "pays_most": 0, "notes": changes.notes, "slip": slip}
        summary = f"{changes.name(action.actor)} sells {changes.name(eid)}"
        return Resolution(True, summary, deltas=changes.deltas, details=told)

    def _cannons(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        here, block, sea = self._at_rest(action, state, changes)
        guns.shift(changes, here, self.pack.ships[block["type"]], sea, block, action.params)
        return self._done(here, "cannons", changes)

    def _magic_here(self, state: JSON, actor: str, changes: Changes) -> tuple[set[str], list[str]]:
        fight_now = state.get("fight")
        if fight_now and not fight_now.get("sea"):
            changes.foes = self._still_up(state, changes)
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
        for target in casting.named(action.params):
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
        here, party = self._magic_here(state, action.actor, changes)
        ok, strike = casting.use_relic(
            self.pack, changes, action.actor, action.params, dice, here, party, over
        )
        who = changes.name(action.actor)
        relics = self.pack.magic.relics if self.pack.magic is not None else {}
        name = casting.find(relics, action.params.get("relic")) or "Relic"
        did = _did(who, name, changes)
        summary = _with(f"{who} uses a relic", did)
        return self._daily_result(ok, summary, changes, strike, name, did)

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
        here, party = self._magic_here(state, action.actor, changes)
        ok, strike = casting.cast(
            self.pack, changes, action.actor, action.params, dice, here, party, over
        )
        who = changes.name(action.actor)
        summary = (
            f"{who} has no rituals left today"
            if ok is None
            else f"{who} casts a ritual" + ("" if ok else ", and it fails")
        )
        rituals = self.pack.magic.rituals if self.pack.magic is not None else {}
        name = casting.find(rituals, action.params.get("ritual")) or "Ritual"
        did = _did(who, name, changes) if ok is not None else []
        return self._daily_result(ok, _with(summary, did), changes, strike, name, did)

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
        wind, fight_now = self._wind_prayer(action), state.get("fight") or {}
        at_sea = bool(fight_now.get("sea"))
        if wind is not None and at_sea and "wind" not in fight_now:
            raise IntentError("this sea fight is played without the wind rules")
        here, party = self._magic_here(state, action.actor, changes)
        ok, strike = casting.pray(
            self.pack, changes, action.actor, action.params, dice, here, party, over
        )
        who = changes.name(action.actor)
        if ok is None:
            summary = f"{who} has no prayers left today"
        else:
            unheard = casting.PRAYERS.failed in changes.notes
            summary = f"{who} prays" + (", unanswered" if unheard else "")
        name = casting.find(self.pack.magic.prayers, action.params.get("prayer")) or "Prayer"
        if ok and wind is not None and at_sea:
            self._call_wind(action, state, changes, dice, wind, strike)
        self._newcomers(state, changes)
        did = _did(who, name, changes) if ok is not None else []
        return self._daily_result(ok, _with(summary, did), changes, strike, name, did)

    def _wind_prayer(self, action: Action) -> Effect | None:
        """The prayer said, if it is one that turns the wind."""
        known = self.pack.magic.prayers if self.pack.magic is not None else {}
        name = casting.find(known, action.params.get("prayer")) if action.kind == "pray" else None
        return known[name] if name is not None and known[name].effect == "wind" else None

    def _call_wind(
        self,
        action: Action,
        state: JSON,
        changes: Changes,
        dice: Dice,
        prayer: Effect,
        strike: fight.Strike | None,
    ) -> None:
        """A sea fight's wind turns for a prayer, and a natural 20 strikes an enemy ship."""
        here, _ = self._own_ship(action, state, changes)
        sail = seafight.Sail(self.pack, self.pack.sea, changes, copy.deepcopy(state["fight"]), dice)
        seafight.call_wind(sail, here, action.params.get("side"))
        up = [f for f in sail.fight["foes"] if sail.able(f)]
        if strike is not None and strike.crit and prayer.crit is not None and up:
            (pick,) = dice.roll(1, len(up), label=f"{prayer.name}: who")
            harm = max(0, sheet.roll(dice, prayer.crit, f"{prayer.name} strikes"))
            sail.hurt(up[pick - 1], harm, f"The forces of {prayer.name}")
            self._beaten_ships(sail)
        ended = seafight.over(sail)
        changes.deltas.append(StateDelta("set", "@fight", "", None if ended else sail.fight))
        if ended:
            changes.notes.append("The sea fight is over.")

    def _beaten_ships(self, sail: seafight.Sail) -> None:
        """Nations and hunters hear of each enemy ship the party has beaten, once."""
        for foe in sail.fight["foes"]:
            if foe in sail.changes and not sail.able(foe) and not sail.spot(foe).get("gone"):
                notoriety.beaten(sail.sea, sail.changes, foe)

    def _newcomers(self, state: JSON, changes: Changes) -> None:
        """Whoever a failed prayer raised joins the fight going on, against the party. With no
        fight, one starts: the risen strike first, before the party's next turn."""
        fight_now = state.get("fight")
        up = [
            e
            for e in changes.ids()
            if e not in state["entities"] and changes[e].get(casting.RISEN_FROM)
        ]
        if up:
            fight_now = fight_now or {"first": "foes", "round": 1}
            foes = [*(fight_now.get("foes") or ()), *up]
            changes.deltas.append(StateDelta("set", "@fight", "", {**fight_now, "foes": foes}))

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
        here, party = self._magic_here(state, action.actor, changes)
        ok, strike = casting.cast_spell(
            self.pack, changes, action.actor, action.params, dice, here, party, over
        )
        who = changes.name(action.actor)
        if ok is None:
            summary = f"{who} has no spells left until the next sunset"
        else:
            fizzled = casting.SPELLS.failed in changes.notes
            summary = f"{who} casts a spell" + (", and it fizzles" if fizzled else "")
        name = name or "Spell"
        did = _did(who, name, changes) if ok is not None else []
        return self._daily_result(ok, _with(summary, did), changes, strike, name, did)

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
        here, party = self._magic_here(state, action.actor, changes)
        self._touch(action, state, changes)
        said = len(changes.notes)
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
        if ok:
            summary = _with(summary, _did(who, name, changes, said))
        return self._daily_result(ok, summary, changes, strike, name)

    def _touch(self, action: Action, state: JSON, changes: Changes) -> None:
        """On a board, walk to the one a power that needs a touch is for, if it can be used."""
        name = casting.find(
            self.pack.magic.powers if self.pack.magic else {}, action.params.get("power")
        )
        ground = self.ground(changes, state.get("fight"), panel.party_here(state, action.actor))
        if name is None or ground is None or not self.pack.magic.powers[name].close:
            return
        if casting.why_not(self.pack, changes[action.actor], name, changes.clock):
            return
        for target in casting.named(action.params):
            if target != action.actor and target in ground.at:
                self._get_at(changes, ground, action.actor, target, None, touch=True)
        self._see(changes, ground)
        changes.deltas.append(StateDelta("set", "@fight", "", ground.into(state["fight"])))

    def _daily_result(
        self,
        ok: bool | None,
        summary: str,
        changes: Changes,
        strike: fight.Strike | None,
        name: str,
        did: Sequence[str] = (),
    ) -> Resolution:
        """One use of magic: the slip names it, not the day's roll, and shows its test and
        what it ``did``, or why nothing was tried (``ok`` is ``None``)."""
        if ok is None:
            did = changes.notes[-1:]
        done = self._magic_result(bool(ok), summary, changes, strike)
        done.details["test_label"] = name
        slip = []
        if strike is not None:
            spirit = self.pack.abilities["spirit"].name
            slip.append([spirit, f"{strike.d20 + strike.modifier} against DR {strike.dr}"])
        if did:
            slip.append(["Effect", " ".join(did)])
        if slip:
            done.details["slip"] = slip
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
        for pet in growth.animals(changes, (state.get("scene") or {}).get("present") or ()):
            self._first_fight(changes, Foe(pet), dice)  # its fight numbers, if it has none yet
            slip.append([changes.name(pet), growth.animal_grows(changes, pet, dice)])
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
            sail = seafight.Sail(self.pack, sea, changes, copy.deepcopy(fight_now), dice)
        elif fight_now:
            return Resolution(False, "no one sings shanties in a fight on deck")
        pcs = [pc for pc in panel.party_here(state, action.actor) if pc in changes]
        ok = shanty.sing(sea, changes, here, block, pcs, action.params, dice, sail)
        if sail is not None:
            self._beaten_ships(sail)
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
        done = self._done(here, "the crew's spirits", changes)
        if event == "shore_leave":
            slip = [["Shore leave", f"{yard.LEAVE_DAYS} days"]]
            done.details.update(slip=slip, test_label="")
        return done

    def _hire_crew(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        here, block, sea = self._at_rest(action, state, changes)
        if not yard.in_port(changes, here):
            raise IntentError("new hands are hired in port")
        if why := nations.refuses(changes, here, "lets nobody sign on with"):
            return Resolution(False, why)
        purse = self._purse(action, state, changes, here)
        had = purse.silver()
        room = captives.berths(block, convoy.away(convoy.brought(changes, block, self.pack.ships)))
        count = trade.hire(sea, block, room, action.params.get("count"), purse)
        got = ("Hired", f"{count} hand{'' if count == 1 else 's'}")
        return self._paid(f"{changes.name(here)}: new hands", changes, purse, had, got)

    def _landing_party(
        self, action: Action, state: JSON, changes: Changes, dice: Dice
    ) -> Resolution:
        count = action.params.get("count")
        if type(count) is int and count == 0:  # they find their own way back from anywhere
            here, there = hands.with_party(changes, action.actor, self.pack)
            if state.get("fight") or not there:
                raise IntentError("none of the crew can be sent back now")
            slip, what = ["Back aboard", hands.count_of(hands.back(changes, here))], "hands back"
        else:
            here, block, _ = self._at_rest(action, state, changes)
            there = hands.land(changes, here, block, count)
            slip, what = ["Ashore", hands.count_of(there)], "hands ashore"
        told = {**SETTLED, "notes": changes.notes, "slip": [slip]}
        summary = f"{changes.name(here)}: {what}"
        return Resolution(True, summary, deltas=changes.deltas, details=told)

    def company(self, state: JSON) -> str:
        changes, heroes = Changes(state), _heroes(state)
        found = (hands.with_party(changes, pc, self.pack) for pc in heroes)
        ship, count = next((f for f in found if f[1]), ("", 0))
        if not count or state.get("fight"):  # in a fight they are among the fighters
            return ""
        return f"{count} of {changes.name(ship)}'s crew"

    def _share_plunder(
        self, action: Action, state: JSON, changes: Changes, dice: Dice
    ) -> Resolution:
        here, block, sea = self._at_rest(action, state, changes)
        pcs = [pc for pc in self._pcs(state, action.actor) if pc in changes]
        purse = self._purse(action, state, changes, here)
        crewed = convoy.everyone(changes, block, self.pack.ships)
        shared = yard.share_plunder(sea.spirits, crewed, pcs, action.params, purse)
        told = {**SETTLED, "notes": changes.notes, "slip": [["Shared", shared]]}
        summary = f"{changes.name(here)}: the plunder is divided"
        return Resolution(True, summary, deltas=changes.deltas, details=told)

    def _ship_turn(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        sea = self.pack.sea
        if sea is None or not self.pack.ships:
            raise IntentError("this game has no sea fights")
        who, params = changes.name(action.actor), action.params
        here = ships.ship_place(state, (state.get("scene") or {}).get("location"))
        if here is None or changes[action.actor].get("own_ship") != here:
            return Resolution(False, f"{who} is not aboard the party's ship")
        mine = ships.block(changes[here], self.pack.ships) or {}
        if mine.get("sunk"):
            return Resolution(False, f"{changes.name(here)} lies on the sea bed")
        fight_now = state.get("fight")
        orders = params.get("orders") if isinstance(params.get("orders"), list) else []
        cast_off = any(isinstance(o, dict) and o.get("order") == "cast_off" for o in orders)
        if mine.get("boarded") or cast_off:
            return self._lashed(here, mine.get("boarded"), cast_off, fight_now, changes)
        prize = params.get("target")
        if not fight_now and prize in changes and prize != here and _boards(params):
            theirs = ships.block(changes[prize], self.pack.ships)
            if theirs is not None and not theirs.get("sunk") and captain.given_up(theirs):
                lies = {"starboard": True, "against": False}
                seafight.lash(changes, self.pack.ships, here, prize, lies)
                changes.tick(1)
                told = {"test_label": "", "slip": [["Boarded", changes.name(prize)]]}
                if theirs.get("broken"):  # no one resists: the looting begins (D-305)
                    told = {**LOOTED, **told}
                summary = f"{who} boards {changes.name(prize)}"
                details = {"notes": changes.notes, **told}
                return Resolution(True, summary, deltas=changes.deltas, details=details)
        pcs = [pc for pc in panel.party_here(state, action.actor) if pc in changes]
        if fight_now and not fight_now.get("sea"):
            return Resolution(False, f"{who} is in a fight on deck, not at the helm")
        crew = [pc for pc in pcs if self._cannot_act(pc, changes) is None]
        seafight.check_turn(params, crew, seafight.extra_orders(sea, mine))
        started, caught, ran = not fight_now, "", None
        if started and params.get("way") == "away":
            if not pursuit.hunters(self.pack, changes, here):
                raise IntentError("no ship hunts the party here: sail on from the Map tab")
            if mine["hp"] <= 0 or mine.get("broken"):
                return Resolution(False, self._cant_sail(changes, here, mine))
            caught, ran = pursuit.flee(self.pack, changes, here, dice)
            if not caught:
                changes.tick(1)
                summary = f"{changes.name(here)} breaks away"
                details = {"notes": changes.notes, "test_label": "", "slip": [ran]}
                return Resolution(True, summary, deltas=changes.deltas, details=details)
        if not fight_now:
            target = caught or params.get("target")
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
            if enemy_block.get("broken"):
                raise IntentError(f"{changes.name(enemy)} has surrendered: there is no fight")
            name = changes.name(enemy)
            if laden := loot.lade(sea, self.pack.ships, enemy_block, dice, name):  # not met at sea
                changes.set(enemy, "ship", {**changes[enemy]["ship"], **laden})
            env = params.get("environment")
            env = env if isinstance(env, str) else None
            lies = sailing.lie(changes, here, enemy, self.pack.ships)
            fight_now = seafight.start(sea, here, [enemy], pcs, env, dice, action.waters, lies)
            others.forget(changes, enemy, SIGHTED)  # it has come alongside
            changes.set(enemy, IN_SIGHT_OF, here)
            changes.notes.append(f"A sea fight with {changes.name(enemy)} begins.")
            board = hexes.HexBoard.from_json(fight_now["board"])
            if seen := waters.around(board, fight_now["ships"]):
                changes.notes.append(seen)
        sail = seafight.Sail(self.pack, sea, changes, copy.deepcopy(fight_now), dice)
        sail.fight["aboard"] = {here: pcs}
        if started and any("terrifying" in sail.traits(f) for f in sail.fight["foes"]):
            sail.fight["terrified"] = True  # until the crew passes a morale test
        if started and params.get("black_flag") is True:
            changes.notes.append(f"{changes.name(here)} raises the black flag.")
            for foe in sail.fight["foes"]:
                sail.falter(foe, "the black flag")
        weathered = False  # the weather's harm stands whatever the party then orders
        if sea.wind and "wind" in sail.fight:
            weathered = True
            if params.get("winds") is True:
                seafight.change_winds(sail)
            elif (sail.fight.get("weather") or {}).get("effect") == "storm":
                seafight.storm(sail)
            else:
                weathered = False
        able = sorted(crew, key=lambda pc: pc != action.actor)
        # Caught running, the party has spent the round and faces her guns first (D-298).
        party_first = not caught and seafight.initiative(sail, here)
        foes = [f for f in sail.fight["foes"] if sail.afloat(f)]
        if not party_first:
            changes.notes.append("The enemy acts first.")
            for foe in foes:
                seafight.enemy_turn(sail, foe, here)
        if caught or not sail.afloat(here):
            pass
        elif party_first and not weathered:
            rolled = len(dice.log)
            try:
                seafight.party_turn(sail, action.actor, captain.orders(sail, params, able), crew)
            except IntentError as exc:
                if len(dice.log) == rolled:
                    raise  # nothing rolled yet: the player can fix the turn
                changes.notes.append(f"The crew can't carry out the orders: {exc}.")
        elif sail.derelict(here) and (weathered or not party_first):
            changes.notes.append(f"{changes.name(here)} is a derelict: the turn is lost.")
        else:
            try:  # the enemy's shots stand even when they spoil the party's plan
                seafight.party_turn(sail, action.actor, captain.orders(sail, params, able), crew)
            except IntentError as exc:
                changes.notes.append(f"The crew can't carry out the orders: {exc}.")
        if party_first:
            for foe in foes:
                seafight.enemy_turn(sail, foe, here)
        going = seafight.end_round(sail)
        convoy.rescue(changes, state, here, self._pcs(state, action.actor), self.pack.ships)
        self._beaten_ships(sail)
        changes.tick(1)
        changes.deltas.append(StateDelta("set", "@fight", "", sail.fight if going else None))
        if not going and not sail.fight.get("boarded"):
            changes.notes.append("The sea fight is over.")
        else:
            changes.notes.append(seafight.snapshot(sail))
        if sail.spot(here).get("gone"):  # nor does any other hunter follow (D-298)
            pursuit.leave(self.pack, changes, here)
        for foe in sail.fight["foes"]:  # who sailed off is no longer alongside
            if foe in changes and (sail.spot(foe).get("gone") or sail.spot(here).get("gone")):
                others.forget(changes, foe, IN_SIGHT_OF)
        summary = f"{who} commands the ship's turn"
        told_now = [*([ran] if ran else []), *(sail.told or [("Guns", "no shots fired")])]
        told = {"test_label": "", "slip": told_now}
        details = {"notes": changes.notes, **told}
        return Resolution(True, summary, deltas=changes.deltas, details=details)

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
        here = ships.ship_place(state, (state.get("scene") or {}).get("location"))
        if here is not None and (why := pursuit.held(self.pack, changes, here)):
            return Resolution(False, f"No one can rest: {why}")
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
                gained = sheet.heal(changes, pc, sheet.roll(dice, rest.short_heal, "short rest"))
                lines.append(f"{changes.name(pc)} heals {gained}")
        else:
            changes.tick(rest.long_hours * sheet.HOUR)
            for pc in resters:
                lines.append(self._night(changes, pc, dice, ships.feeds(state, here)))
        return Resolution(
            True,
            f"A {length} rest: " + "; ".join(lines),
            deltas=changes.deltas,
            details={"rest": length, "notes": changes.notes},
        )

    def _stay(self, action: Action, state: JSON, changes: Changes, dice: Dice) -> Resolution:
        heroes = weeks.living(changes, self._pcs(state, action.actor))
        place = (state.get("scene") or {}).get("location")
        ship = changes[action.actor].get("own_ship")
        count = action.params.get("weeks")
        why = weeks.cant_stay(self.pack, changes, heroes, place, ship, count)
        if state.get("fight"):
            why = "Nobody can settle down in the middle of a fight"
        if why:  # its own strip, so the page says why and shows no test
            told = {"test_label": "", "slip": [["Not possible now", why]]}
            return Resolution(False, why, details=told)
        cost = weeks.stay(self.pack, changes, heroes, ship, count, dice)
        long = weeks.long(count)
        changes.notes.append(f"{long} went by here. Board and lodging cost {cost} silver, paid.")
        slip = [["Time passed", long], ["Paid", f"{cost:,} silver"]]
        return Resolution(
            True,
            f"{long} went by",
            deltas=changes.deltas,
            details={"notes": changes.notes, "slip": slip, "test_label": ""},
        )

    def _night(self, changes: Changes, pc: str, dice: Dice, stores: bool = False) -> str:
        """A long rest for one character: food, sickness, healing and luck. A ship's ``stores``
        feed them before their own bag does. One meal lasts :data:`MEAL_LASTS`, and the hungry
        and the sick pay once in that time, however often they rest (D-343)."""
        rest = self.pack.rest
        char = changes[pc]
        name = changes.name(pc)
        food = sheet.carried_key(char, rest.food)
        unfed = char.get("unfed_days", 0)
        unfed = unfed if type(unfed) is int else 0
        sickly = {*rest.sick, *(c.name for c in self.pack.gear.conditions.values() if c.sick)}
        sick = [c for c in effects.active(char, changes.clock) if c in sickly]
        last = char.get("_meal")
        again = type(last) is int and changes.clock - last <= MEAL_LASTS
        fed = stores or food is not None or (again and not unfed)
        if not again or (fed and unfed):  # the hungry who find food eat now
            changes.set(pc, "_meal", changes.clock)
        if fed:
            if not stores and food is not None and (unfed or not again):
                sheet.use_item(changes, pc, food)
            if unfed:
                changes.set(pc, "unfed_days", 0)
        elif not again:
            unfed += 1
            changes.set(pc, "unfed_days", unfed)
        ate = "rests" if again else "eats"
        if sick and again:
            line = f"{name} is still {', '.join(sick)} and heals nothing"
        elif sick:
            loss = sheet.roll(dice, rest.sick_loss, f"{name} sickness")
            sheet.take_damage(changes, pc, loss, dice, self.pack, pc=True, spec=rest.sick_loss)
            line = f"{name} is {', '.join(sick)} and loses {loss} HP"
        elif not fed:
            line = f"{name} has nothing to eat and heals nothing"
            if unfed > rest.starving_after and not again:
                loss = sheet.roll(dice, rest.starving_loss, f"{name} starving")
                spec = rest.starving_loss
                sheet.take_damage(changes, pc, loss, dice, self.pack, pc=True, spec=spec)
                line = f"{name} is starving and loses {loss} HP"
        elif features.no_rest_heal(self.pack.features, char):
            line = f"{name} {ate} but can't heal by resting"
        else:
            gained = sheet.heal(changes, pc, sheet.roll(dice, rest.long_heal, f"{name} rest"))
            line = f"{name} {ate} and heals {gained}"
        if changes[pc].get("luck") == 0 and not sheet.is_dead(changes[pc]):
            die = changes[pc].get("luck_die")
            if type(die) is int and die > 0:
                (luck,) = dice.roll(1, die, label=f"{name} luck")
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
            gained = sheet.heal(changes, target, sheet.roll(dice, treatment.heal, "treatment"))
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
        if changes.watch is not None and changes.watch.acts:
            details[acts.BEFORE if phase == "before" else acts.AFTER] = changes.watch.acts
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
        foes = [f for f in action.foes if f.id in changes]
        if fight_now:  # one in the fight stays in it, named this turn or not (D-133, D-304)
            named = {f.id for f in foes}
            foes += [Foe(e) for e in self._still_up(state, changes) if e not in named]
        for foe in foes:
            self._first_fight(changes, foe, dice)
        started = not fight_now and bool(foes)
        if started:
            heroes = panel.party_here(state, action.actor)
            unseen = openings.surprise(self.pack, changes, heroes, action.surprise, dice)
            if unseen:  # nobody acts before whoever strikes unseen (D-357)
                ours = any(e not in {f.id for f in foes} for e in unseen)
            else:
                (side,) = dice.roll(1, 6, label="initiative")
                ours = side > 3
            fight_now = {"first": "pcs" if ours else "foes", "round": 1, "foes": []}
            if ours and unseen:
                fight_now["unseen"] = list(unseen)
                if not action.surprise:  # a skill caught the foes unaware (D-366)
                    fight_now["caught"] = True
            if action.board is not None and self.pack.movement is not None:
                fight_now = begin(fight_now, action.board, self.pack.movement, [f.id for f in foes])
            hands.join(changes, state, action.actor, self.pack, len(foes), dice)
            changes.deltas.append(StateDelta("set", "@fight", "", fight_now))
            for foe in foes:  # morale and fleeing last one fight, so a new fight starts afresh
                for flag in ("morale_tested", "fled", "surrendered"):
                    if changes[foe.id].get(flag) is True:
                        changes.set(foe.id, flag, False)
            opening = self.ground(changes, fight_now, panel.party_here(state, action.actor))
            if opening is not None:  # what the sight of the foes does is told too
                opening.place([*opening.party, *(f.id for f in foes)])
                changes.watch = acts.Watch(opening.ways, self._look(changes, opening))
            self._terrify(changes, foes, panel.party_here(state, action.actor), dice)
            self._nerve(changes, heroes, dice)
            openings.inspire(self.pack, changes, heroes, _allies(changes), dice)
            self._see(changes, opening)
            changes.notes.append(
                "The foes act first." if fight_now["first"] == "foes" else "The party acts first."
            )
            if unseen:
                names = ", ".join(changes.name(e) for e in unseen if e in changes)
                changes.notes.append(f"By surprise: {names}.")
            if ours and phase == "before":  # the party's first turn starts with the fight
                here = panel.party_here(state, action.actor)
                self._party_suffers(changes, state, here, foes, dice)
        attacks: list[JSON] = []
        here = panel.party_here(state, action.actor)
        ground = self.ground(changes, fight_now, here)
        going = False  # on a board the hero's turn goes on after a move or a refusal
        if ground is not None:
            if not started:
                self._watch(state, changes, action.actor)  # before a newcomer is placed
            roster = [f.id for f in _roster(fight_now, foes, changes)]
            ground.place([*here, *roster])
            fight_now = aims.settle(self.pack, changes, fight_now, ground, roster)
            details = base.details
            going = phase == "after" and (
                details.get("refused") is True
                or (details.get("moving") is True and details.get(TYPED) is not True)
            )
        if fight_now and foes:
            # A fight first seen after the action (no "before" call) lets the foes act now.
            foes_act = (phase == "before") == (fight_now["first"] == "foes") or (
                started and phase == "after"
            )
            if going or fight_now.get("foes_done"):
                foes_act = False
            if fight_now.get("caught") is True and fight_now.get("round") == 1:
                foes_act = False
            if phase == "after" and not going:
                fallen = _roster(fight_now, foes, changes)
                down = [f.id for f in fallen if not sheet.can_fight(changes[f.id], changes.clock)]
                ids = [f.id for f in foes]
                fight_now = targets.remember(fight_now, action, base, ids, here, down)
            if phase == "after" and not going:
                led = any(sheet.awake(changes[pc], changes.clock) for pc in here)
                changes.acted = _acted_before(state, action)
                attacks += self._allies_strike(changes, ground, [f.id for f in foes], dice, led)
                fight_now = targets.struck_back(fight_now, changes)
                fight_now = bouts.set_on(fight_now, changes.blows)
                fallen = _roster(fight_now, foes, changes)
                self._morale(changes, fallen, dice, ground, fight_now, here)
            if foes_act:
                picks = _defence_picks(base, phase)
                # The foes acting now, and after the action the party too, have had their turn.
                changes.acted = {f.id for f in foes}
                if phase == "after":  # the party's turn is over, its allies' as well
                    changes.acted |= {*here, *_allies(changes)}
                ours = [*here, *hands.aboard(changes)]
                struck, pending = self._foes_attack(
                    changes, action, foes, dice, picks, ask, ours, ground, fight_now
                )
                attacks += struck
                if pending:
                    return changes, attacks, pending
                fight_now = targets.struck_back(fight_now, changes)
                fight_now = bouts.set_on(fight_now, changes.blows)
                fight_now = targets.tried(fight_now, changes.tries)
                if phase == "before":  # now it is the party's turn
                    self._party_suffers(changes, state, here, foes, dice)
                if ground is not None:
                    fight_now = {**fight_now, "foes_done": True}
        if ground is not None:
            fight_now = ground.into(fight_now)
        if phase == "after" and fight_now:
            if not going:  # the round is over
                near = (state.get("scene") or {}).get("present") or ()
                fight.perish(self.pack, changes, near, later=1, heroes=_heroes(state))
            standing = [f for f in foes if self._standing(changes, f.id)]
            if not going and fight_now["first"] != "foes":  # their next turn
                self._party_suffers(changes, state, here, foes, dice, later=1)
            if not standing or not going:
                fought = [f.id for f in _roster(fight_now, foes, changes)]
                fight_now = prizes.losses(
                    changes, state, action.actor, self.pack, fight_now, fought
                )
            beaten = standing and not going and defeat.lost(changes, state, here, self.pack)
            if beaten:  # a foe on the run gets away and has no say in it (D-310)
                for f in standing:
                    if aims.running(fight_now, f.id):
                        changes.set(f.id, "fled", True)
                standing = [f for f in standing if self._standing(changes, f.id)]
                beaten = bool(standing)
            if not standing or beaten:
                if ground is not None:  # how the board ends, for the place to keep (D-249)
                    changes.deltas.append(StateDelta("set", "@fight", "", fight_now))
                changes.deltas.append(StateDelta("set", "@fight", "", None))
                changes.notes.append("The fight is over.")
                if beaten:
                    left = [f.id for f in standing]
                    defeat.settle(changes, state, action.actor, self.pack, here, left, dice, ground)
                else:
                    prizes.won(changes, state, action.actor, self.pack)
                if ground is not None and not beaten:
                    prizes.end_aboard(changes, state, action.actor, self.pack, ground)
                fight.end_fight_conditions(self.pack, changes, changes.ids())
                hands.leave(changes, self.pack)
                if beaten and (own := hands.with_party(changes, action.actor, self.pack))[1]:
                    hands.back(changes, own[0])
                    changes.notes.append("What is left of the landing party flees to the ship.")
            elif not going:
                changes.tick(1)
                fight_now = next_round(fight_now)
                round_ = fight_now.get("round", 1) + 1
                roster = [f.id for f in _roster(fight_now, foes, changes)]
                changes.deltas.append(
                    StateDelta("set", "@fight", "", {**fight_now, "round": round_, "foes": roster})
                )
        elif (
            phase == "before"
            and (ground is not None or changes.blows or changes.tries)
            and fight_now != state.get("fight")
        ):
            changes.deltas.append(StateDelta("set", "@fight", "", fight_now))
        self._see(changes, ground)  # what the end of the round brings is in it too
        return changes, attacks, []

    def _party_suffers(
        self,
        changes: Changes,
        state: JSON,
        here: list[str],
        foes: Sequence[Foe],
        dice: Dice,
        later: int = 0,
    ) -> None:
        """The party's turn starts for all of them at once, whoever acts in it. When that is
        the next round's (``later``), what follows, such as passing out, counts from there.
        No turn comes once either side is beaten."""
        won = not any(self._standing(changes, f.id) for f in foes)
        if won or defeat.lost(changes, state, here, self.pack):
            return
        changes.clock += later
        for eid in dict.fromkeys((*here, *_allies(changes))):
            if eid in changes:
                fight.suffer(self.pack, changes, eid, dice, pc=eid in here)
        changes.clock -= later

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
                if start is None or start.surprise:
                    continue
                if start.dice is not None:
                    openings.gamble(changes, pc, feature.name, start, dice)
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

    def _still_up(self, state: JSON, changes: Changes) -> list[str]:
        """The foes in the fight going on who can still fight and are in the scene."""
        here = (state.get("scene") or {}).get("present") or []
        fought = [f.id for f in _roster(state["fight"], [], changes)]
        return [e for e in fought if e in here and self._standing(changes, e)]

    def fight_left(self, state: JSON) -> Resolution | None:
        """The party went elsewhere and no foe came along: the fight is over, and a ship
        lashed to the party's isn't taken by it (D-304). A fight between ships goes on: its
        foes are ships."""
        changes, fight_now = Changes(state), state.get("fight")
        if not fight_now or fight_now.get("sea") or self._still_up(state, changes):
            return None
        changes.deltas.append(StateDelta("set", "@fight", "", None))
        fight.end_fight_conditions(self.pack, changes, changes.ids())
        hands.leave(changes, self.pack)
        return Resolution(True, "The party got away from the fight.", changes.deltas)

    def allies(self, state: JSON) -> list[str]:
        """Those who fight beside the party for this fight and still stand (D-279)."""
        changes = Changes(state)
        return [eid for eid in _allies(changes) if self._standing(changes, eid)]

    def _allies_strike(
        self, changes: Changes, ground: Ground | None, foes: list[str], dice: Dice, led: bool
    ) -> list[JSON]:
        """Each ally makes one attack on the first foe standing, the nearest on a board.
        Returns what the party's crew did (D-296); a note tells of any other ally. The crew
        fight only while they are ``led``: with every hero down, the fight is lost."""
        crew, blows = hands.aboard(changes), []
        for ally in _allies(changes):
            if ally in crew and not led:
                continue
            self._first_fight(changes, Foe(ally), dice)
            up = [f for f in foes if self._standing(changes, f)]
            if not up or not self._standing(changes, ally):
                continue
            if self._skipping(changes[ally], changes.clock):
                continue
            (own, *_), target = fight.foe_attacks(changes[ally], self.pack), up[0]
            if ground is not None:
                up.sort(key=lambda f: ground.feet(ally, f))
                said = len(changes.notes)
                target, able = self._foe_closes_in(changes, ground, ally, up, [own])
                if ally in crew:  # the board shows where they went
                    del changes.notes[said:]
                self._see(changes, ground)
                if not able:
                    continue
            changes.acted.add(ally)
            strike = fight.player_attack(self.pack, changes, ally, target, dice, target_is_pc=False)
            self._blow(changes, ally, target, strike)
            changes.blows.append((ally, target, strike.ranged))
            if ally in crew:  # whom the foes strike back at
                if strike.damage:
                    changes.struck_back[target] = ally
                blows.append((changes.name(target), strike.damage))
                continue
            changes.notes.append(
                f"{changes.name(ally)} strikes at {changes.name(target)}: {_struck(strike)}."
            )
        return hands.rows(blows)

    def _morale(
        self,
        changes: Changes,
        foes: list[Foe],
        dice: Dice,
        ground: Ground | None,
        fight_now: JSON,
        here: Sequence[str],
    ) -> None:
        """Foes test morale when half their group is down, their leader falls, or a lone foe
        is down to a third of its HP. A foe tests once a fight. ``foes`` is everyone who has
        fought the party in this fight, so earlier casualties still count. One with a
        breaking point from the setting flees at that point instead (D-198). On a board
        those who flee run first (:func:`aims.get_away`)."""

        told: list[str] = []

        def flee(eid: str) -> None:
            told.append(f"{changes.name(eid)} loses heart and flees.")
            if ground is None or eid not in ground.at:
                changes.set(eid, "fled", True)
            else:
                fight_now["aims"][eid] = {"aim": aims.RUN}

        down = [f for f in foes if not sheet.can_fight(changes[f.id], changes.clock)]
        standing = [f for f in foes if self._standing(changes, f.id)]
        leader_down = any(changes[f.id].get("leader") is True for f in down)
        group = len(foes) > 1 and (len(down) * 2 >= len(foes) or leader_down)
        if ground is not None:
            aims.get_away(changes, ground, fight_now)
        for foe in standing:
            char = changes[foe.id]
            if char.get(FOE_BREAKS):
                if not aims.running(fight_now, foe.id) and aims.broken(char, leader_down):
                    flee(foe.id)
                continue
            morale = char.get("morale")
            if type(morale) is not int or char.get("morale_tested") is True:
                continue
            current, most = sheet.hp(char) or 0, sheet.max_hp(char) or 1
            lone = len(standing) == 1 and current * 3 <= most
            if not (group or lone):
                continue
            changes.set(foe.id, "morale_tested", True)
            total = sum(dice.roll(2, 6, label=f"{changes.name(foe.id)} morale"))
            shaken = [
                (shift, pc)
                for pc in here
                if (shift := features.morale(self.pack.features, changes[pc]))
                and sheet.awake(changes[pc], changes.clock)
                and (ground is None or ground.in_range(pc, foe.id, ground.move.reach))
            ]
            shift, scary = min(shaken, default=(0, ""))
            if total <= morale + shift:
                continue
            if total <= morale:
                told.append(f"{changes.name(scary)} unnerves {changes.name(foe.id)}.")
            (way,) = dice.roll(1, 6, label=f"{changes.name(foe.id)} breaks")
            if way <= self.pack.flee_up_to:
                flee(foe.id)
            else:
                changes.set(foe.id, "surrendered", True)
                told.append(f"{changes.name(foe.id)} loses heart and surrenders.")
        if told:  # why the fight ends is on a card of its own, below the attacks
            changes.notes.extend(told)
            changes.cards.append(
                {"title": "Morale", "outcome": "Broken", "good": True, "notes": told}
            )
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
        """Each standing foe makes its attacks on whoever it has most reason to strike (the
        actor when nothing sets anyone apart, :mod:`targets`), who rolls to defend each; an
        area attack strikes every player character ``here``. A hit on the actor uses up
        the next defence pick; with ``ask`` a hit with none left pauses. On a board a foe
        first walks as its aim says (:meth:`_foe_moves`)."""
        actor = action.actor
        rows: list[JSON] = []
        for foe in foes:
            options = fight.foe_attacks(changes[foe.id], self.pack)
            up = self._standing(changes, foe.id)
            if up:
                fight.suffer(self.pack, changes, foe.id, dice, pc=False)
                self._see(changes, ground)
                up = self._standing(changes, foe.id)
            if up and not self._skipping(changes[foe.id], changes.clock):
                running = aims.running(fight_now, foe.id)  # no time to stop for its wounds
                if not running and self._foe_treats(changes, foe.id, dice):
                    continue
            for _ in range(fight.per_round(changes[foe.id])):
                if not self._standing(changes, foe.id) or self._skipping(
                    changes[foe.id], changes.clock
                ):
                    break
                usual = self._usual_order(changes, ground, foe.id, actor, here)
                crowd = hands.aboard(changes)  # with so many about, not everyone minds the hero
                if crowd and ground is None:
                    turn = foes.index(foe) % max(1, len(usual))
                    usual = [*usual[turn:], *usual[:turn]]
                elif crowd and ground is not None:
                    usual.sort(key=lambda one: ground.feet(foe.id, one))
                lead = "" if crowd else actor
                order = targets.ranked(changes, fight_now, ground, foe.id, lead, usual)
                face, able = order[0][0] if order else actor, options
                if ground is not None:
                    wanted = [pc for pc, _ in order]
                    face, able = self._foe_moves(
                        changes, ground, fight_now, foe.id, wanted, options
                    )
                    if not able:
                        break
                why = dict(order).get(face, "")
                if why and face != usual[0] and face not in crowd:
                    said = f"{changes.name(foe.id)} goes for {changes.name(face)}, {why}."
                    if said not in changes.notes:
                        changes.notes.append(said)
                self._see(changes, ground)
                able = targets.worth_trying(fight_now, foe.id, able)
                attack = able[0]
                if len(able) > 1:
                    (pick,) = dice.roll(1, len(able), label=f"{changes.name(foe.id)} attack")
                    attack = able[pick - 1]
                struck = [face]
                if attack.area:
                    struck += [
                        p
                        for p in here
                        if p != face
                        and p in changes
                        and (
                            ground is None
                            or ground.in_range(
                                foe.id, p, fight.attack_feet(self.pack, ground.move, attack)
                            )
                        )
                    ]
                if not any(self._stands(changes, t) for t in struck):
                    if not any(o.area for o in options):
                        break  # no one left this foe can reach
                    continue
                worked = False
                for defender in struck:
                    if not self._stands(changes, defender):
                        continue
                    spend = fight.Defence()
                    if defender == actor and (ask or picks):
                        offered = self._defence_offer(changes, defender, foe.id, dice, here)
                        if offered:
                            if picks:
                                pick = str(picks.pop(0).get("choice"))
                                spend = self._defends_with(changes, defender, pick, dice)
                            elif ask:
                                return rows, offered
                    row, strike = fight.defend(
                        self.pack,
                        changes,
                        defender,
                        foe.id,
                        attack,
                        dice,
                        spend,
                        pc=not changes[defender].get(hands.HAND_OF),
                    )
                    if defender != actor:
                        row["target"] = changes.name(defender)
                    rows.append(row)
                    if changes.watch is not None:
                        near = ground is None or not ground.feet(foe.id, defender)
                        how = "strike" if near and not attack.gun else "shot"
                        changes.watch.attack(foe.id, defender, row["hit"], row["damage"], how)
                    worked = worked or bool(row["damage"] or row.get("effect"))
                    if strike.crit:
                        bout = self._bout(changes, fight_now, here, defender, foe.id, foes)
                        self._strike_back(changes, defender, foe.id, dice, ground, bout)
                        fight_now = targets.struck_back(fight_now, changes)
                        fight_now = bouts.set_on(fight_now, changes.blows)
                    self._see(changes, ground)
                if len(options) > 1:
                    changes.tries.append((foe.id, attack.name, worked))
                    fight_now = targets.tried(fight_now, changes.tries[-1:])
        return rows, []

    def _usual_order(
        self, changes: Changes, ground: Ground | None, foe: str, actor: str, here: list[str]
    ) -> list[str]:
        """Whom a foe with no reason to choose would strike: the acting character, then on a
        board the others from the nearest on. Those knocked out are left alone."""
        others = [p for p in here if p != actor and p in changes]
        if ground is not None:
            others.sort(key=lambda p: ground.feet(foe, p))
        return [
            p
            for p in (actor, *others)
            if (ground is None or p in ground.at) and self._stands(changes, p)
        ]

    def _stands(self, changes: Changes, eid: str) -> bool:
        """Whether someone on the party's side can be struck: a hero fights on at 0 HP, one of
        the crew doesn't."""
        if changes[eid].get(hands.HAND_OF):
            return self._standing(changes, eid)
        return sheet.awake(changes[eid], changes.clock)

    def _foe_moves(
        self,
        changes: Changes,
        ground: Ground,
        fight_now: JSON,
        foe: str,
        wanted: list[str],
        options: list[FoeAttack],
    ) -> tuple[str, list[FoeAttack]]:
        """Walk a foe as its aim says (:mod:`aims`). Returns whom it faces and which of its
        attacks get there."""
        feet = [fight.attack_feet(self.pack, ground.move, o) for o in options]
        target = None
        if foe in ground.at:
            steps = self.steps_left(changes, ground, foe)
            target = aims.move(changes, ground, fight_now, foe, wanted, feet, steps)
        if target is None:
            return self._foe_closes_in(changes, ground, foe, wanted, options)
        reaches = [bool(target) and ground.in_range(foe, target, limit) for limit in feet]
        return target, [o for o, ok in zip(options, reaches, strict=True) if ok]

    def _foe_closes_in(
        self,
        changes: Changes,
        ground: Ground,
        foe: str,
        wanted: list[str],
        options: list[FoeAttack],
    ) -> tuple[str, list[FoeAttack]]:
        """Walk a foe to where it can strike the first of ``wanted`` it gets to this round.
        Returns whom it faces and which of its attacks get there; with none, it has come as
        near the first as it could."""
        steps, name = self.steps_left(changes, ground, foe), changes.name(foe)
        before = ground.at.get(foe)
        feet = [fight.attack_feet(self.pack, ground.move, o) for o in options]
        for target in wanted:
            if ground.close_in(foe, target, feet, steps):
                if ground.at.get(foe) != before:
                    away = ground.feet(foe, target)
                    changes.notes.append(
                        f"{name} moves into range of {changes.name(target)}, {away} {UNIT} away."
                        if away
                        else f"{name} closes in on {changes.name(target)}."
                    )
                able = [
                    o
                    for o, limit in zip(options, feet, strict=True)
                    if ground.in_range(foe, target, limit)
                ]
                return target, able
        if wanted and ground.approach(foe, wanted[0], steps):
            away = ground.feet(foe, wanted[0])
            changes.notes.append(
                f"{name} moves closer to {changes.name(wanted[0])}, now {away} {UNIT} away."
            )
        return wanted[0] if wanted else "", []

    def _next_defence(
        self, changes: Changes, defender: str, foe: str, dice: Dice, inspired: bool = False
    ) -> fight.Strike:
        """Peek with a copy of the dice at the next defence roll."""
        people = {defender: {**changes[defender]}, foe: changes[foe]}
        alone = Changes({"entities": people, "clock": changes.clock})
        dr = _dr_to_defend(changes[foe], self.pack)
        peek = copy.deepcopy(dice)
        over = fight.Overrides(inspired=inspired)
        return fight.test(self.pack, alone, defender, "defence", dr, peek, [], over, other=foe)

    def _defends_with(
        self, changes: Changes, defender: str, pick: str, dice: Dice
    ) -> fight.Defence:
        """What a pick at a blow that lands puts into the defence. A prayer comes after the
        d20, so that is rolled first."""
        if not pick.startswith("defend:aid:"):
            names = ("luck", "hat", INSPIRED)
            return fight.Defence(**{n: pick == f"defend:{n}" for n in names})
        (d20,) = dice.roll(1, 20, label=f"{changes.name(defender)} defence")
        given = aid.give(self.pack, changes, pick.removeprefix("defend:"), dice)
        return fight.Defence(d20=d20, helped=(given,))

    def _strike_back(
        self,
        changes: Changes,
        defender: str,
        foe: str,
        dice: Dice,
        ground: Ground | None,
        bout: Bout,
    ) -> None:
        """A natural 20 on defence: a free attack, if the weapon in hand can make one, on a
        board from where the defender stands."""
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
            self.pack, changes, defender, foe, dice, target_is_pc=False, close=close, bout=bout
        )
        self._blow(changes, defender, foe, free)
        changes.blows.append((defender, foe, free.ranged))
        if free.damage:
            changes.struck_back[foe] = defender
        changes.notes.append(
            f"{changes.name(defender)} turns the blow and strikes back: "
            + (f"hit for {free.damage}." if free.hit else "miss.")
        )

    def _defence_offer(
        self, changes: Changes, defender: str, foe: str, dice: Dice, here: list[str]
    ) -> list[Choice]:
        """What the defender may spend when a hit lands: a leader's words or a prayer if they
        can stop it, luck, or a breakable hat."""
        char = changes[defender]
        rolled = self._next_defence(changes, defender, foe, dice)
        if rolled.hit:
            return []
        offer = []
        heart = sheet.inspired(char)
        if heart and self._next_defence(changes, defender, foe, dice, inspired=True).hit:
            offer.append(_add(heart, "The hit misses.", "defend:"))
        short = 99 if rolled.fumble else rolled.dr - rolled.d20 - rolled.modifier
        prayers = []
        for one in aid.known(self.pack, changes, here, defender, ()):
            if short <= max(one.dr, 1):
                hint = "The hit misses."
            elif short <= one.die:
                hint = f"{_adds(self.pack, one)} {short} or more stops the hit."
            else:
                continue
            prayers.append(aid.choice(one, changes.name(one.by), defender, hint, "defend:"))
        offer += aid.fewest(prayers)
        luck = char.get("luck", 0)
        if type(luck) is int and luck > 0:
            offer.append(
                Choice("defend:luck", "Spend luck", f"Take d{fight.LUCK_CUT} off this hit.")
            )
        hat = fight.worn_hat(self.pack, char)
        if hat is not None and hat.breakable:
            offer.append(Choice("defend:hat", f"Break your {hat.name}", "Ignore this hit."))
        return offer if any(c.enabled for c in offer) else []

    def choices(self, action: Action, resolution: Resolution, state: JSON) -> list[Choice]:
        """Spending a point of luck, what a leader's words gave, or a prayer said for the roll,
        after the player's own test or attack."""
        test = resolution.details.get("test")
        char = state["entities"].get(action.actor) or {}
        luck = char.get("luck", 0)
        spent_so_far = list(resolution.details.get("luck_spent") or ())
        if type(luck) is int:  # the state is from before this action's spends
            luck = resolution.details.get("luck_left", luck)
        luck = max(0, luck) if type(luck) is int else 0
        heart = sheet.inspired(char) if state.get("fight") else 0
        drawn = resolution.details.get("luck_cards") or ()
        if not isinstance(test, dict) or any(c["outcome"] == "dead" for c in drawn):
            return []  # or a card drawn for the last spend took them
        spent = set(spent_so_far)
        own = resolution.player_attack
        options = []
        if "reroll" not in spent:
            options.append(("reroll", "Reroll the d20"))
        fumbled = test.get("d20") == 1 and test.get("fumbles", True)
        if not resolution.success and not fumbled and "dr" not in spent:
            options.append(("dr", f"Lower the DR by {fight.LUCK_DR}"))
        first = resolution.details.get("first")  # the luck changes the first attack only
        hit = first.get("hit") is True if isinstance(first, dict) else own and own.hit
        if hit and "max" not in spent:
            options.append(("max", "Deal the most damage"))
        if fumbled and "fumble" not in spent:
            options.append(("fumble", "Cancel the fumble"))
        offered = []
        if not resolution.success and not fumbled:
            short = test.get("dr", 0) - test.get("d20", 0) - test.get("modifier", 0)
            shift = fight.LUCK_DR if luck and "dr" not in spent else 0
            heart = heart if INSPIRED not in spent else 0
            aids = self._aids(action, resolution, state, spent)
            best = max((one.die for one, _ in aids if one.left != 0), default=0)
            if heart and (hint := _enough(heart, heart, short, shift, best)):
                offered.append(_add(heart, hint))
            prayers = []
            for one, who in aids:
                hint = _enough(1, one.die, short, shift, heart)
                if hint and short > 1:
                    hint = f"{_adds(self.pack, one)} {hint}"
                if hint:
                    prayers.append(aid.choice(one, who, action.actor, hint))
            offered += aid.fewest(prayers)
        if luck and options:
            hint = f"You have {luck} luck. Each use costs one."
            offered.append(Choice("luck", "Spend luck", hint, tuple(options)))
        return offered if any(c.enabled for c in offered) else []

    def _aids(
        self, action: Action, resolution: Resolution, state: JSON, spent: Collection[str]
    ) -> list[tuple[aid.Aid, str]]:
        """The prayers that can add to this roll, and the names of those who would say them."""
        changes = Changes(state)
        for eid, uses in _prayed(resolution).items():
            changes[eid][casting.PRAYERS.key] = uses
        here = panel.party_here(state, action.actor)
        found = aid.known(self.pack, changes, here, action.actor, spent)
        return [(a, changes.name(a.by)) for a in found if a.die]

    def choose(
        self, action: Action, resolution: Resolution, pick: Pick, state: JSON, dice: Dice
    ) -> Resolution:
        offered = {c.id: [o for o, _ in c.options] for c in self.choices(action, resolution, state)}
        if pick.choice == INSPIRED and INSPIRED in offered:
            pick = Pick(INSPIRED, INSPIRED)
        elif pick.choice.startswith("aid:") and pick.choice in offered:
            pick = Pick(pick.choice, pick.choice)
        elif pick.choice != "luck" or pick.option not in offered.get("luck", ()):
            raise IntentError(f"no choice {pick.choice!r} is offered")
        spent = [*(resolution.details.get("luck_spent") or ()), pick.option]
        test = resolution.details["test"]
        magic = action.kind in MAGIC_TESTS
        kept = resolution.details.get("rolls") if pick.option != "reroll" or magic else None
        # What the spends before this one left, apart from what the action itself does.
        purse = Changes(state)
        aided = list(resolution.details.get("aided") or ())
        prayed, key = _prayed(resolution), casting.PRAYERS.key
        for by in dict.fromkeys(one["by"] for one in aided):
            purse.set(by, key, prayed[by])
        if pick.choice.startswith("aid:"):
            by = pick.choice.split(":", 2)[1]
            purse[by][key] = prayed.get(by, purse[by].get(key))
            given = aid.give(self.pack, purse, pick.choice, dice)
            aided.append({"by": by, "gave": given, "notes": list(purse.notes)})
        helped = tuple(one["gave"] for one in aided)
        over = fight.Overrides(
            # Kept rolls give the d20s back in order (magic may test twice, a turn may
            # hold more attacks); a reroll rolls anew.
            d20=None if pick.option == "reroll" or isinstance(kept, list) else test.get("d20"),
            dr_shift=fight.LUCK_DR * spent.count("dr"),
            max_damage="max" in spent,
            no_fumble="fumble" in spent,
            inspired=INSPIRED in spent,
            helped=helped,
        )
        changes = Changes(state)
        changes.acted = _acted_before(state, action)
        handler = {
            "test": self._test,
            "reload": self._reload,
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
        self._watch(state, changes, action.actor)
        again = handler(action, state, changes, rolling, over)
        again = self._acted(again, state, changes, action.actor)
        purse[action.actor]["luck"] = resolution.details.get(
            "luck_left", purse[action.actor]["luck"]
        )
        purse.cards = list(resolution.details.get("luck_cards") or ())
        if pick.choice == "luck":
            luck.spend(self.pack, purse, action.actor, dice)
        elif "luck_left" in resolution.details:  # what the spends before this one left
            purse.set(action.actor, "luck", luck.of(purse[action.actor]))
        own = resolution.details.get("own", len(resolution.deltas))
        # Deltas before this action's own (foes who went first) stay as they were.
        kept = list(resolution.deltas[: len(resolution.deltas) - own])
        mine = [*again.deltas, *purse.deltas]
        details = {
            **{k: v for k, v in resolution.details.items() if k != targets.HURT_NOW},
            **again.details,
            "luck_spent": spent,
            "luck_left": luck.of(purse[action.actor]),
            "own": len(mine),
            "rolls": fight.rolls_since(dice, start),
            **({"aided": aided} if aided else {}),
        }
        if aided:
            said = [n for one in aided for n in one["notes"]]
            told = [n for n in details.get("notes") or () if n not in said]
            details["notes"] = [*told, *said]
        if purse.cards:  # what the spends drew goes after everything else, once
            old = resolution.details.get("luck_cards") or []
            said = [n for c in old for n in c["notes"]]
            told = [n for n in details.get("notes") or () if n not in said]
            details["notes"] = [*told, *(n for c in purse.cards for n in c["notes"])]
            rest = [c for c in details.get("cards") or () if c not in old]
            details["cards"], details["luck_cards"] = [*rest, *purse.cards], purse.cards
        if magic and isinstance(rolling, fight.KeptDice):
            # A power not rolled this time (the test failed) keeps its roll for a later spend.
            details["rolls"] = [*details["rolls"], *rolling.unused()]
        summary = again.summary
        if pick.option == INSPIRED and not again.success:
            heart = sheet.inspired(state["entities"][action.actor])
            summary += f". {changes.name(action.actor)} adds {heart}: not enough"
        elif pick.choice.startswith("aid:") and not any(aided[-1]["gave"][1:]):
            summary += f". {changes.name(aided[-1]['by'])} has no prayers left today"
        elif pick.choice.startswith("aid:") and not again.success:
            name, plus, _ = aided[-1]["gave"]
            summary += f". {name} adds {plus}: not enough"
        return Resolution(again.success, summary, [*kept, *mine], details)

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

    def board_ways(self) -> Ways | None:
        """What the names on a board do in a land fight; ``None`` in a pack without a grid."""
        return ways(self.pack.movement) if self.pack.movement is not None else None

    def lashed_ships(self, state: JSON, actor: str) -> Lashed | None:
        """The party's ship and the one it has boarded, and how they lie (D-261)."""
        changes = Changes(state)
        pair = prizes.lashed(changes, state, actor, self.pack.ships)
        return prizes.ships_of(pair, changes, state, self.pack.ships) if pair is not None else None

    def fight_board(
        self, state: JSON, actor: str | None = None
    ) -> tuple[JSON, dict[str, Square]] | None:
        """The board of a land fight and where everyone still in it stands (D-120, D-236)."""
        party = panel.party_here(state, _heroes(state)[0])
        changes = Changes(state)
        ground = self.ground(changes, state.get("fight"), party)
        if ground is None:
            return None
        board = {k: v for k, v in state["fight"]["board"].items() if k != "at"}
        board["party"] = [p for p in (*party, *_allies(changes)) if p in ground.at]
        able = [p for p in party if p in ground.at and not self._cannot_act(p, changes)]
        if actor in able:
            able = [actor]
        if len(able) == 1:  # with more, nobody's turn is known until one of them acts
            (pc,) = able
            steps = self.steps_left(changes, ground, pc)
            board["reach"] = {pc: ground.walks(pc, steps)}
            board["left"] = {pc: steps * ground.move.square}
        lying = self._look(changes, ground).lying
        board["lying"] = {eid: (ground.at[eid], how) for eid, how in lying.items()}
        return board, ground.standing()

    def hex_board(self, state: JSON) -> JSON | None:
        """A sea fight's hex board, ships and wind, for the AI and the play page (D-123)."""
        fight_now = state.get("fight")
        if not isinstance(fight_now, dict) or not fight_now.get("sea"):
            return None
        party = fight_now.get("party_ship")
        markers: dict[str, JSON] = {
            sid: {"at": spot["at"], "facing": int(spot.get("facing", 0)), "party": sid == party}
            for sid, spot in fight_now.get("ships", {}).items()
            if not spot.get("sunk") and not spot.get("gone")
        }
        for sid, marker in markers.items():
            block = ships.block(state["entities"].get(sid) or {}, self.pack.ships)
            if block is not None:
                marker["look"] = ships.look(self.pack.ships[block["type"]])
        note = ""
        if "wind" in fight_now:
            weather = (fight_now.get("weather") or {}).get("effect", "fair")
            note = f"Wind from the {hexes.FACINGS[int(fight_now['wind']) % 6]} ({weather})."
        land = waters.land_lies(hexes.HexBoard.from_json(fight_now["board"]))
        note = " ".join(filter(None, (note, land)))
        lost = [sid for sid in fight_now.get("ships", {}) if sid not in markers]
        return {"board": fight_now["board"], "markers": markers, "note": note, "lost": lost}

    def panel(self, actor: str, state: JSON) -> Panel | None:
        return panel.panel(self, actor, state)

    def turn_of(self, state: JSON) -> str | None:
        return None  # the party acts in any order

    def hit_chance(
        self, actor: str, button: str, option: str | None, state: JSON
    ) -> HitChance | None:
        """The chance of the attack roll a press makes, read from a trial of the press on
        throwaway dice, so it is the very roll it then makes (D-254)."""
        try:
            action = self.press(actor, button, option, state)
            details = self.resolve(action, state, _Ones(0)).details
        except IntentError:
            return None
        test, target = details.get("test"), action.params.get("target")
        if action.kind not in ("attack", "reload") or not test or not isinstance(target, str):
            return None
        modifier, dr = test["modifier"], test["dr"]
        rows = [
            f"{label}: {text}".replace("DR -", "DR −")
            for label, text in details["slip"]
            if text.startswith("DR")
        ]
        first = f"{test['ability']} {modifier:+d} against DR {dr}"
        odds = fight.odds(modifier, dr, test.get("fumbles", True), test.get("crit_from", 20))
        if ambush := details.get("ambush"):  # tried first; the attack itself is for a failure
            skill, bonus, beat = ambush
            sure = fight.odds(bonus, beat)
            odds = round(sure + (100 - sure) * odds / 100)
            first = f"{skill}: {sure}% sure critical, else {first}"
        return HitChance(target, odds, (first, *rows))

    def press(self, actor: str, button: str, option: str | None, state: JSON) -> Action:
        if button.startswith("gear:"):
            return worn.press(self, actor, button, option, state)
        return panel.press(self, actor, button, option, state)

    def bars(self, character: JSON) -> tuple[Bar, ...]:
        return panel.luck_bar(character)

    def tells_now(self, before: JSON, now: JSON, results: list[Resolution]) -> bool:
        """At the end of a round or at a big moment (D-253). A round at sea is a single press,
        so there it waits for the big moments (D-295)."""
        if (now.get("fight") or {}).get("sea") and (before.get("fight") or {}).get("sea"):
            return telling.big_moment(before, now) or self._hull_halved(before, now)
        return telling.round_over(before, now) or telling.big_moment(before, now)

    def _hull_halved(self, before: JSON, now: JSON) -> bool:
        """Whether a ship's hull has fallen to half, or to nothing."""

        def worn(state: JSON, sid: str) -> int:
            block = ships.block(state["entities"].get(sid) or {}, self.pack.ships)
            return 0 if block is None else (block["hp"] * 2 <= block["max_hp"]) + (not block["hp"])

        return any(worn(now, sid) > worn(before, sid) for sid in now["fight"]["ships"])

    def resolve_compelled(self, action: Action, state: JSON, dice: Dice) -> Resolution | None:
        """What a hero who is out cold does instead of what the player wrote (D-302): nothing
        while a fight goes on or someone else in the party is awake, else lie there until the
        first of them comes to."""
        changes = Changes(state)
        me, now = action.actor, changes.clock
        if me not in changes or sheet.is_dead(changes[me]) or not sheet.is_out(changes[me], now):
            return None
        fight_now = bool(state.get("fight"))
        if action.kind == "rest" or (fight_now and action.kind != "freeform"):
            return None  # a rest passes the time anyway, and `resolve` refuses the others
        here = [pc for pc in panel.party_here(state, me) if pc in changes]
        if fight_now or any(sheet.awake(changes[pc], now) for pc in here):
            return Resolution(False, f"{changes.name(me)} is out cold and does nothing")
        living = [pc for pc in here if not sheet.is_dead(changes[pc])]
        out = {pc: changes[pc]["out_until"] for pc in living if sheet.is_out(changes[pc], now)}
        first = min(out, key=lambda pc: out[pc])
        minutes = (out[first] - now) // sheet.MINUTE
        changes.tick(out[first] - now)
        while_ = f"{minutes} minutes" if minutes > 1 else "a minute" if minutes else "a few moments"
        return Resolution(
            True,
            f"{changes.name(me)} is out cold and does nothing of what was meant. After {while_} "
            f"{changes.name(first)} comes to, right where they lay, and can act from the next "
            "turn on",
            deltas=changes.deltas,
        )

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
        at dawn; a pet in someone's bag joins the scene."""
        changes = Changes(state)
        lead = next(iter(_heroes(state)), None)
        if lead is not None:
            self._watch(state, changes, lead)
        sheet.bleed_out(changes)
        fight.perish(self.pack, changes, changes.ids())
        defeat.freed(changes, state, _heroes(state))
        present = (state.get("scene") or {}).get("present") or []
        casting.dismiss(changes, _party(state), list(present))
        pets.let_out(self.pack.creation.pets, changes, _heroes(state))
        casting.dawn(self.pack, changes, _heroes(state), dice)
        fighting = bool(state.get("fight"))
        casting.return_from_death(self.pack, changes, _party(state), fighting)
        growth.rise_again(self.pack, changes, _heroes(state), dice)
        if not state.get("fight"):  # however the fight ended, its conditions end with it
            fight.end_fight_conditions(self.pack, changes, changes.ids())
            hands.leave(changes, self.pack)
            defeat.mend(changes, self.pack, _heroes(state), present, dice)
        if not changes.deltas:
            return None
        details: JSON = {"notes": changes.notes}
        if changes.watch is not None:
            self._see(changes, self.ground(changes, state["fight"], panel.party_here(state, lead)))
            if changes.watch.acts:
                details[acts.UPKEEP] = changes.watch.acts
        return Resolution(True, " ".join(changes.notes), changes.deltas, details)

    def catch_up(self, state: JSON, dice: Dice) -> Resolution | None:
        """Summoned creatures leave at dawn, luck rolled daily is rolled anew (D-341), and the
        hurt who are no heroes heal (D-343)."""
        changes = Changes(state)
        present = (state.get("scene") or {}).get("present") or []
        casting.dismiss(changes, _party(state), list(present))
        casting.dawn(self.pack, changes, _heroes(state), dice, harmless=True)
        if not state.get("fight"):
            defeat.mend(changes, self.pack, _heroes(state), present, dice)
        if not changes.deltas:
            return None
        return Resolution(True, "", changes.deltas, {"notes": changes.notes})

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
        if head == "captain" and (head != delta.path or isinstance(delta.value, dict)):
            return True  # an NPC captain's life, which the engine keeps (D-364)
        if delta.op == "create" and head in CODE_ONLY:
            return False
        if delta.op == "create" and not delta.path and isinstance(delta.value, dict):
            life = isinstance(delta.value.get("captain"), dict)
            if any(key in CODE_ONLY for key in delta.value if key != "captain" or not life):
                return False  # a new entity can't bring its own fight numbers
        ship = ships.valid(delta, state, self.pack.ships)
        if ship is not None:
            return ship
        value = delta.value
        if delta.path == "own_ship":
            return value is None or ships.ship_place(state, value) == value
        if delta.path == "captain":  # which player character the ship is under
            return type(value) is bool
        if delta.path == loot.CABINS:
            return loot.log_ok(value)
        low, high = self.pack.ability_range
        if delta.path in ABILITIES:
            return type(value) is int and low <= value <= high
        if delta.path in ("hp", "luck", "unfed_days", "_meal", "out_until", "treatment_uses"):
            return type(value) is int and value >= 0
        if delta.path == sheet.MENDED:
            return value is None or type(value) is int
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
        if delta.path in (
            "dead",
            "fled",
            "surrendered",
            "morale_tested",
            "leader",
            spoils.KEEPSAKE,
        ):
            return type(value) is bool
        return True

    # --- the player's view and the narrator's facts -----------------------------------

    def narration_brief(self, resolution: Resolution) -> str:
        lines = [resolution.summary + "."] if resolution.summary else []
        details = resolution.details
        for attack in resolution.foe_attacks:
            outcome = f"hits for {attack.damage}" if attack.hit else "is fended off"
            lines.append(f"{attack.attacker} attacks {attack.target} and {outcome}.")
        lines += [n for n in details.get("notes", []) if isinstance(n, str)]
        return " ".join(lines)

    def roll_cards(self, resolution: Resolution) -> list[RollCard]:
        details = resolution.details
        cards: list[RollCard] = []
        test = details.get("test")
        extras: tuple[list[RollCard], list[RollCard]] = ([], [])
        for extra in details.get("cards") or ():
            if isinstance(extra, dict):
                rolled = isinstance(extra.get("test"), dict)
                good = extra.get("good") is True
                title, outcome = str(extra.get("title")), str(extra.get("outcome"))
                card = _test_card(title, outcome, good, extra["test"] if rolled else {})
                card = replace(
                    card,
                    notes=tuple(str(n) for n in extra.get("notes") or ()),
                    slip=extra.get("slip") is True,
                )
                if (lost := extra.get("lost")) and not rolled:
                    card = replace(card, parts=(CardPart("HP lost", str(lost[1]), (tuple(lost),)),))
                extras[not (rolled or extra.get("opens"))].append(card)
        cards.extend(extras[0])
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
            if own and card.parts:  # what changed the difficulty and the damage, by name
                rows = [(str(a), str(b).replace("-", "−")) for a, b in details.get("slip") or ()]
                shifts = tuple((a, b) for a, b in rows if b.startswith("DR"))
                roll = replace(card.parts[0], lines=(*card.parts[0].lines, *shifts))
                adds = tuple(
                    (a, b.removesuffix(fight.DAMAGE)) for a, b in rows if b.endswith(fight.DAMAGE)
                )
                damage = (
                    (CardPart("Damage", str(own.damage), adds),)
                    if own.hit and (adds or own.damage)
                    else ()
                )
                card = replace(card, parts=(roll, *damage))
            more = [str(n) for k in ("befell", "more") for n in details.get(k) or ()]
            cards.append(replace(card, notes=tuple(more)) if more else card)
        for trap in details.get("traps") or ():  # a failed task's harm (D-183)
            if isinstance(trap, dict) and isinstance(trap.get("test"), dict):
                good = trap.get("good") is True
                title = f"{trap['test'].get('ability')} test"
                card = _test_card(title, "Success" if good else "Failure", good, trap["test"])
                cards.append(replace(card, notes=(f"{trap.get('line')}.",)))
        rows = details.get("attacks") or []
        for attack, row in zip(resolution.foe_attacks, rows, strict=False):
            defence = row.get("defence") if isinstance(row, dict) else None
            if isinstance(defence, dict):
                cards.append(_defence_card(attack, defence))
            elif attack.attacker != hands.CREW:
                cards.append(RollCard(f"{attack.attacker} → {attack.target}", "Attack"))
        return [*cards, *extras[1]]


def _did(who: str, name: str, changes: Changes, said: int = 0) -> list[str]:
    """What magic did, without the pack's words about it, the count of how often it can be
    used today and the test the slip has a row for. What a natural 1 or 20 leaves to the
    game master comes last."""
    skip = [f"{name}: ", f"{who} can cast ", "Spirit test after the relic: ", "The ritual fails."]
    for use in (casting.PRAYERS, casting.SPELLS):
        skip += [use.failed, f"{who} can {use.can}"]
    did = [n for n in changes.notes[said:] if not n.startswith(tuple(skip))]
    return sorted(did, key=lambda n: n.startswith("A natural "))


def _with(summary: str, did: Sequence[str]) -> str:
    return ". ".join([summary, *(n.removesuffix(".") for n in did)])


def _test_card(title: str, outcome: str, good: bool, test: JSON) -> RollCard:
    d20, modifier, dr = test.get("d20"), test.get("modifier"), test.get("dr")
    if not all(type(v) is int for v in (d20, modifier, dr)):
        return RollCard(title, outcome, good)
    total = d20 + modifier
    added, helped = test.get("inspired", 0), test.get("helped") or ()
    own = modifier - added - sum(plus for _, plus, _ in helped)
    lines = [("d20", str(d20)), (str(test.get("ability", "")), f"{own:+d}")]
    if added:
        lines.append(("Inspired", f"+{added}"))
    for name, plus, shift in helped:
        does = f"DR {shift:+d}".replace("-", "−") if shift else "none left today"
        lines.append((name, f"+{plus}" if plus else does))
    part = CardPart("Roll", str(total), tuple(lines))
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
    hit = "hit" if strike.harmless else f"hit for {strike.damage}"
    return (hit if strike.hit else "miss") + (
        " (critical)" if strike.crit else " (fumble)" if strike.fumble else ""
    )


def _allies(changes: Changes) -> list[str]:
    return [eid for eid in changes.ids() if changes[eid].get(ALLY) is True]


def _party(state: JSON) -> list[str]:
    return [p for p in state.get("party") or () if isinstance(p, str)]


SOLO_HERO = "player"  # the engine's id for the lone player character


def _boards(params: JSON) -> bool:
    """Whether a ship's turn is to board, by button or by order."""
    orders = params.get("orders")
    listed = [o.get("order") for o in orders if isinstance(o, dict)] if orders else []
    return params.get("way") == "board" or "board" in listed


def _heroes(state: JSON) -> list[str]:
    """The player characters: the party, or the lone hero when there is no party."""
    return _party(state) or [SOLO_HERO]


def _add(heart: int, does: str, phase: str = "") -> Choice:
    """A leader's words, added to a roll (D-366)."""
    return Choice(phase + INSPIRED, f"Add {heart} (inspired)", f"Once this fight. {does}")


class _Ones(Dice):
    """Dice for a trial that only looks: every die shows a 1, so no first test spares the
    attack roll it asks about."""

    def roll(self, count: int, sides: int, label: str = "") -> tuple[int, ...]:
        return (1,) * count


def _test_record(ability: str, strike: fight.Strike) -> JSON:
    out = {"ability": ability, "d20": strike.d20, "modifier": strike.modifier, "dr": strike.dr}
    if strike.crit_from < 20:
        out["crit_from"] = strike.crit_from
    if not strike.fumbles:
        out["fumbles"] = False
    if strike.added:
        out["inspired"] = strike.added
    if strike.helped:
        out["helped"] = list(strike.helped)
    return out


def _prayed(resolution: Resolution) -> dict[str, JSON]:
    """Who has prayed in this resolution, and their uses after it."""
    key = casting.PRAYERS.key
    return {d.target: d.value for d in resolution.deltas if d.path == key}


def _adds(pack: RulesPack, one: aid.Aid) -> str:
    assert pack.magic is not None
    return f"Adds {pack.magic.prayers[one.name].roll}."


def _enough(least: int, most: int, short: int, shift: int, more: int) -> str:
    """Whether adding ``least`` to ``most`` makes up for a roll that fell ``short``, with the
    DR that luck can still lower by ``shift`` and with ``more`` from others. Empty when it
    can't help."""
    if short <= least:
        return "The roll succeeds."
    if short <= most:
        return f"{short} or more succeeds."
    if short <= most + shift:
        return "Needs luck too."
    return "Not enough alone." if short <= most + shift + more else ""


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
