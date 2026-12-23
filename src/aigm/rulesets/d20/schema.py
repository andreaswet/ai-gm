"""The d20 ruleset's action schema: the shape of an action the intent model may ask for,
built from the rules pack (issue #804). Code here only describes actions; ``D20`` checks and
resolves them."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from aigm.ruleset import JSON
from aigm.rulesets.d20 import (
    abilities,
    camp,
    casting,
    crafts,
    equipment,
    experience,
    fear,
    food,
    gear,
    hazards,
    journey,
    kit,
    knacks,
    lights,
    monsters,
    needs,
    perils,
    prisoners,
    riding,
    study,
    surroundings,
    tools,
)
from aigm.rulesets.d20.pack import RulesPack

if TYPE_CHECKING:
    from aigm.rulesets.d20 import D20

TIME_FIELDS = {
    "unit": {"enum": ["stretch", "shift"]},
    "reason": {"type": "string", "description": "Why this activity takes that long."},
}

MASTER_FEATURES = (
    "piercing",
    "toppling",
    "subtle",
    "no_parry",
    "wounding",
    "articulated",
    "entangling",
    "penetrating",
)
"""The features a weapon-mastery ability may lend a weapon for one attack (D-140)."""

FREE_ACTIONS = {"crouch": "drops prone", "stand": "gets back on their feet"}
"""Free actions a player character may take once each on their own turn (D-056)."""

REASONS = "Circumstances in the scene that {verb} the attempt, one short plain reason each \
(no numbers). Leave out conditions and help: the rules add those."


def _action_spec(kind: str, description: str, fields: JSON, *required: str) -> JSON:
    return {
        "description": description,
        "properties": {
            "kind": {"const": kind},
            "params": {"properties": fields, "required": list(required)},
        },
    }


def action_schema(rules: D20) -> JSON:
    pack = rules.pack
    improvised = [k for k, w in pack.weapons.items() if w.improvised]
    skill = {"enum": [*pack.skills, *pack.attributes]}
    costly = ""
    if pack.npc and pack.npc.persuasion:
        costly = (
            f" Someone asked with {pack.npc.persuasion} for something that costs them "
            f"dearly resists with {pack.wp_attribute}."
        )
    multi_type = {
        name: weapon.types for name, weapon in pack.weapons.items() if len(weapon.types) > 1
    }
    unarmed = pack.unarmed
    unarmed_hint = f" Use {unarmed!r} for an unarmed strike." if unarmed in multi_type else ""
    damage_type = {
        "enum": sorted({kind for kinds in multi_type.values() for kind in kinds}),
        "description": (
            "For a strike with a weapon that has multiple damage types, choose one based "
            "on how the player describes the strike. Leave this out for toppling. "
            f"Choices by weapon: {json.dumps(multi_type, sort_keys=True)}.{unarmed_hint}"
        ),
    }
    trader: JSON = (
        {
            "trader": {
                "type": "string",
                "description": f"For a {pack.trade.skill} roll before a deal: the "
                "exact ID of who the deal is with.",
            }
        }
        if pack.trade.skill and pack.money
        else {}
    )
    return {
        "oneOf": [
            {
                "description": "Roll a d20 equal to or under a skill, or under an "
                "attribute when no skill fits.",
                "properties": {
                    "kind": {"const": "test"},
                    "params": {
                        "required": ["skill"],
                        "properties": {
                            "skill": skill,
                            "time": {
                                "type": "object",
                                "description": "Outside a fight, when the attempt takes time.",
                                "properties": TIME_FIELDS,
                                "required": list(TIME_FIELDS),
                            },
                            "boons": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": REASONS.format(verb="help"),
                            },
                            **_roll_ability_fields(pack),
                            **_finery_field(pack),
                            "banes": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": REASONS.format(verb="hinder"),
                            },
                            "helper": {
                                "type": "string",
                                "description": "One character present who helps "
                                "the actor with this attempt, if any: their exact ID.",
                            },
                            **trader,
                            **_item_params(pack),
                            "passive": {
                                "type": "boolean",
                                "description": "True when the game master calls for "
                                "the roll rather than the player trying something, such "
                                "as noticing a threat in time. It can't be pushed and "
                                "nobody helps; each player character concerned rolls "
                                "on their own (the others in also).",
                            },
                            "group": {
                                "type": "array",
                                "items": {"type": "string"},
                                "description": "Outside fights: the exact IDs of the "
                                "other player characters who make the same attempt "
                                "together with the actor in one go, such as sneaking "
                                "past as a group. Each rolls; one failure fails them all.",
                            },
                            "opponent": {
                                "type": "object",
                                "required": ["id", "skill"],
                                "description": "Only when a character present "
                                "actively works against the attempt, such as a guard "
                                "searching for a sneaking thief: their exact ID and "
                                "the skill or attribute they roll. Set open to true "
                                "when neither side acts first, such as a race." + costly,
                                "properties": {
                                    "id": {"type": "string"},
                                    "skill": skill,
                                    "open": {"type": "boolean", "default": False},
                                },
                            },
                        },
                    },
                },
            },
            {
                "description": "Attack a foe in a fight, in melee or with a shot or "
                "throw. Choose topple, or select disarm, grapple or find weak spot when "
                "the player attempts it.",
                "properties": {
                    "kind": {"const": "attack"},
                    "params": {
                        "required": ["target"],
                        "properties": {
                            "target": {
                                "type": "string",
                                "description": "The exact ID of the foe.",
                            },
                            "topple": {
                                "type": "boolean",
                                "description": "True to topple instead of striking.",
                            },
                            "maneuver": {"enum": ["disarm", "grapple", "weak_spot"]},
                            **_attack_ability_field(pack),
                            **special_fields(pack),
                            **kit.attack_fields(rules),
                            "helper": {
                                "type": "string",
                                "description": "One character present, not a foe, who "
                                "helps with this attack, if any: their exact ID. It "
                                "uses up their own turn this round.",
                            },
                            "ranged": {
                                "type": "boolean",
                                "description": "True to shoot or throw the weapon in "
                                "hand instead of striking in melee.",
                            },
                            "from_above": {
                                "type": "boolean",
                                "description": "For a shot only, as game master: true "
                                "when the shooter is up high and aims at a huge foe's "
                                "weak spot on top (a bane, double damage).",
                            },
                            "obscured": {
                                "enum": ["partly", "hidden"],
                                "description": "For a shot only, as game master: "
                                "partly when a friend, foe or cover is in the way, "
                                "hidden when the target can't be seen at all. Leave out "
                                "for a clear shot.",
                            },
                            "obscured_reason": {"type": "string"},
                            **surroundings.schema(),
                            "shield": {
                                "type": "boolean",
                                "description": "True when the player strikes with their "
                                "shield instead of the weapon in hand.",
                            },
                            "armed": {
                                "type": "boolean",
                                "description": "True only when the player's words send "
                                "a companion in with weapons drawn. Otherwise companions "
                                "fight a brawl bare-handed.",
                            },
                            **({"damage_type": damage_type} if multi_type else {}),
                        },
                    },
                },
            },
            {
                "description": "Rally a character at 0 HP so they can act again (the "
                "actor, or another player character).",
                "properties": {
                    "kind": {"const": "rally"},
                    "params": {
                        "properties": {
                            "target": {"type": "string", "description": "Their exact ID."},
                            "too_far": {
                                "type": "boolean",
                                "description": "As game master: true when the actor is "
                                "out of earshot (beyond a shout across a room), with "
                                "too_far_reason.",
                            },
                            "too_far_reason": {"type": "string"},
                        }
                    },
                },
            },
            {
                "description": "Tend a character at 0 HP to save their life, or stanch "
                "a bleeding wound.",
                "properties": {
                    "kind": {"const": "save_life"},
                    "params": {
                        "required": ["target"],
                        "properties": {
                            "target": {"type": "string", "description": "Their exact ID."},
                            "too_far": {
                                "type": "boolean",
                                "description": "As game master: true when the actor is "
                                "not right beside them, with too_far_reason.",
                            },
                            "too_far_reason": {"type": "string"},
                        },
                    },
                },
            },
            *(
                [
                    {
                        "description": "Use up one item the character carries on "
                        "themselves or on someone present, such as drinking or giving "
                        "a potion, oiling worn armor or the weapon in hand, or fixing a "
                        "fitting to the weapon or shield in hand. A torch, lamp or "
                        "candle is lit or put out with the light action.",
                        "properties": {
                            "kind": {"const": "use_item"},
                            "params": {
                                "required": ["item"],
                                "properties": {
                                    "item": {
                                        "type": "string",
                                        "description": "The item's name as carried: "
                                        "one of the rules' items, or a special find.",
                                    },
                                    "condition": {
                                        "type": "string",
                                        "description": "For a potion that cures: the "
                                        "condition to end, when not poisoned.",
                                    },
                                    "wp_from": {
                                        "type": "string",
                                        "description": "For a spell potion: a carried "
                                        "find that stores WP, to pay from.",
                                    },
                                    "spell_item": {
                                        "type": "string",
                                        "description": "For a spell potion whose spell "
                                        "works on an item: that item. Any other field "
                                        "of the cast action (power, target, direction, "
                                        "keep...) is passed to the spell as is.",
                                    },
                                    "targets": {
                                        "type": "array",
                                        "items": {"type": "string"},
                                        "description": "The exact IDs of who gets "
                                        "one each, when not only the actor: one to "
                                        "Kerri and one to Ilse names both.",
                                    },
                                    **(
                                        {"fire_near": kit.FIRE_NEAR}
                                        if any(r.oil for r in pack.items.values())
                                        else {}
                                    ),
                                },
                            },
                        },
                    }
                ]
                if any(r.heal or r.oil or r.fitting for r in pack.items.values())
                or (pack.poison and pack.poison.antidote)
                or pack.treasures
                else []
            ),
            *(
                [
                    _action_spec(
                        "identify",
                        "Roll to identify the spell a special find the character holds "
                        "(a magic weapon, ring, staff, scroll, potion), needed before "
                        "casting it with cast from_item; or to tell what an unknown find "
                        "(such as an unknown bottle) holds.",
                        {"item": {"type": "string", "description": "The find's name."}},
                        "item",
                    )
                ]
                if pack.treasures
                else []
            ),
            _action_spec(
                "pick_up",
                "Pick up a weapon or item from the ground in a fight, or take a weapon "
                "out of the inventory into hand: an action. With no item, the weapon "
                "a mishap knocked away."
                + (
                    " When you judge the scene has something to hand (a stool, a bottle, "
                    f"a rock), it can be grabbed as one of: {', '.join(improvised)}."
                    if improvised
                    else ""
                ),
                {"item": {"type": "string", "description": "Its name."}},
            ),
            *gear.schema(rules),
            *equipment.marbles_spec(rules),
            *kit.specs(rules),
            _action_spec(
                "carry",
                "Lift a person to carry them, such as a fallen friend. A carrier can't "
                "fight and is over-encumbered.",
                {"target": {"type": "string", "description": "Their exact ID."}},
                "target",
            ),
            _action_spec("put_down", "Put down the person the actor carries.", {}),
            *prisoners.action_specs(),
            {
                "description": "End the character's turn in a fight (only while a fight "
                "is on): they hold back, or are done after moving or acting.",
                "properties": {"kind": {"const": "hold"}, "params": {"properties": {}}},
            },
            *(
                {
                    "description": f"In a fight, the character {words}: free, on their "
                    "own turn, once a turn.",
                    "properties": {"kind": {"const": kind}, "params": {"properties": {}}},
                }
                for kind, words in FREE_ACTIONS.items()
            ),
            {
                "description": "Move in a fight (only while a fight is on): toward one "
                "foe, or away from all of them when no foe is named, with the movement "
                "left this turn. Moving doesn't end the turn: the character can move, "
                "act and move again. Leaving melee takes a roll, which the rules call "
                "for.",
                "properties": {
                    "kind": {"const": "move"},
                    "params": {
                        "properties": {
                            "toward": {
                                "type": "string",
                                "description": "The exact ID of the foe to close in on.",
                            },
                            "to": {
                                "type": "string",
                                "description": "Only on a fight board: the square to "
                                "move to, like D8, from the board in the scene. Code "
                                "finds the way and checks the movement left.",
                            },
                            "dash": {
                                "type": "boolean",
                                "description": "True to dash: twice as far, using "
                                "the character's action.",
                            },
                            **(
                                {
                                    "retreat": {
                                        "type": "boolean",
                                        "description": "With a shield: back away from "
                                        "melee as the action, with no free attacks.",
                                    }
                                }
                                if pack.gear.special_attacks
                                else {}
                            ),
                            **tools.DOOR_FIELDS,
                            "leap": {
                                "type": "integer",
                                "description": "Meters of a leap on the way, over a "
                                "gap or an obstacle; code calls the roll.",
                            },
                            **surroundings.schema(),
                        },
                    },
                },
            },
            *_recovery_actions(rules),
            *_ability_action(pack),
            *casting.schema(rules),
            *lights.schema(rules),
            *tools.mend_schema(rules),
            *riding.schema(rules),
            *study.schema(rules),
            *_trade_actions(pack),
            _action_spec("escape", "Try to escape a grapple.", {}),
            *(
                [
                    _action_spec(
                        "break_free",
                        "Try to break free of a spell or a monster that holds the actor.",
                        {"helper": {"type": "string"}},
                    )
                ]
                if pack.spells
                or any(a.effect == "held" for f in pack.foes.values() for a in f.attacks)
                else []
            ),
            _action_spec("release", "Release the foe the actor is grappling.", {}),
            _action_spec(
                "repair",
                "Repair a weapon or shield in hand outside combat, mend dented armor, or "
                "refit carried armor made for another body. For mishap damage, provide "
                "the exact ID of a present artisan doing the work.",
                {"item": {"type": "string"}, "artisan": {"type": "string"}},
                "item",
            ),
        ],
        **_foe_kinds(pack),
    }


def _roll_ability_fields(pack: RulesPack) -> JSON:
    """Test fields for abilities that change the roll (D-093); none without abilities."""
    names = [a.name for a in pack.abilities.values() if a.effect in abilities.ON_TEST]
    if not names:
        return {}
    return {
        "abilities": {
            "type": "array",
            "items": {"enum": names},
            "description": "Only when the player says their character uses one of "
            "their own abilities on this roll (see their sheet). Code checks and pays it.",
        },
        "instead_of": {
            "type": "string",
            "description": "With an ability that lets another skill stand in: the skill "
            "the roll would normally use. As a lenient game master, allow it when the "
            "player's reason is plausible.",
        },
    }


def _attack_ability_field(pack: RulesPack) -> JSON:
    names = [
        a.name
        for a in pack.abilities.values()
        if a.effect in (*abilities.ON_ATTACK, *abilities.VARIANTS)
        or (
            a.effect == "boon"
            and pack.unarmed in pack.weapons
            and set(a.skills) & {pack.weapons[pack.unarmed].skill}
        )
    ]
    if not names:
        return {}
    master = any(a.effect == "master" for a in pack.abilities.values())
    effects = {a.effect for a in pack.abilities.values()}
    return {
        **(
            {
                "step": {
                    "type": "integer",
                    "description": "With an ability that moves both fighters after a hit: "
                    "meters from -2 (closer) to 2 (apart).",
                }
            }
            if "fence_step" in effects
            else {}
        ),
        **(
            {
                "throws": {
                    "enum": [2, 3],
                    "description": "With a quick-throwing ability: how many weapons to throw.",
                }
            }
            if "multi_throw" in effects
            else {}
        ),
        **(
            {
                "feature": {
                    "enum": list(MASTER_FEATURES),
                    "description": "With a weapon-mastery ability: the feature the "
                    "weapon gets for this attack.",
                }
            }
            if master
            else {}
        ),
        "abilities": {
            "type": "array",
            "items": {"enum": names},
            "description": "Only when the player says their character uses one of their "
            "own abilities with this attack. Code checks it fits and pays it; extra damage "
            "is paid only on a hit.",
        },
        "also": {
            "type": "string",
            "description": "With an ability that strikes a second foe, or a second arrow "
            "or weapon at another foe: that foe's exact ID.",
        },
        "off_hand": {
            "type": "string",
            "description": "With an ability for a weapon in each hand: the weapon at hand "
            "the off hand uses, if the player names one.",
        },
    }


def _ability_action(pack: RulesPack) -> list[JSON]:
    names = [a.name for a in pack.abilities.values() if a.effect in abilities.OWN_ACTION]
    if not names:
        return []
    return [
        _action_spec(
            "ability",
            "Use one of the actor's own abilities on its own, when the player says so: "
            "one the game master answers or that marks a creature. Abilities that change "
            "a roll go on the test instead.",
            {
                "name": {"enum": names},
                "target": {
                    "type": "string",
                    "description": "The exact ID of the creature it is used on, if any.",
                },
                "question": {
                    "type": "string",
                    "description": "What the player asks or wants to learn, if anything.",
                },
                "item": {
                    "type": "string",
                    "description": "An instrument the player says they play with it, if any.",
                },
            },
            "name",
        )
    ]


def _foe_kinds(pack: RulesPack) -> JSON:
    """The foe kinds the intent AI picks from on a foe's first fight (D-054)."""
    if not pack.foes:
        return {}
    return {
        "foe_kinds": {
            "description": "Give each foe's `kind` on its first fight: one of these, "
            "by what the foe is. Its creature word is shown for each.",
            "enum": list(pack.foes),
            "creatures": {kind: sheet.creature for kind, sheet in pack.foes.items()},
        }
    }


def _item_params(pack: RulesPack) -> JSON:
    """Test params naming the items that matter, when the pack gives items effects."""
    rules = pack.items.values()
    if not any(r.boon or r.bane or r.needed or r.required or r.reach for r in rules):
        return {}
    listed = [
        k for k, r in pack.items.items() if r.boon or r.bane or r.needed or r.required or r.reach
    ]
    return {
        "items": {
            "type": "array",
            "items": {"enum": listed},
            "description": "Every listed item whose having or lacking matters for this "
            "attempt, carried or not, such as lockpicks for a lock or a blanket in the "
            "cold. The rules add the boons and banes; leave them out of the reasons.",
        },
        "meters": {
            "type": "integer",
            "description": "Only when a listed item's range matters, such as a "
            "grappling hook: how far, in meters.",
        },
    }


def _trade_actions(pack: RulesPack) -> list[JSON]:
    """Buying and selling with someone present, when the pack has money (#326)."""
    if not pack.money:
        return []
    priced = [k for k, r in pack.items.items() if r.price is not None]
    fields: JSON = {
        "item": {"enum": [*priced, *pack.services]},
        "trader": {"type": "string", "description": "The exact ID of who they deal with."},
        "count": {"type": "integer", "minimum": 1},
        "price_percent": {
            "type": "integer",
            "description": "Only when local supply or demand changes the usual price: "
            "the GM's percent of it, with price_reason.",
        },
        "price_reason": {"type": "string"},
    }
    buying: JSON = {
        "called": {
            "type": "string",
            "description": "What the player calls the goods when the listed item only "
            "stands for them, such as 'a bag of hard apples' bought as rations.",
        },
        "maker": {"type": "boolean", "description": "True when the trader makes it."},
        "special_order": {
            "type": "boolean",
            "description": "True when it is ordered specially and the wait is accepted.",
        },
        "patient": {"type": "string", "description": "For a healer: who is tended."},
        **(
            {
                "condition": {
                    "enum": list(pack.trade.drunk),
                    "description": "For a drink past the limit: the condition the "
                    "drinker picks, if they said.",
                }
            }
            if len(pack.trade.drunk) > 1
            else {}
        ),
        "guard": {
            "type": "string",
            "description": "For a bodyguard: the exact ID of who is hired, if not the trader.",
        },
    }
    return [
        _action_spec(
            "buy",
            "Buy an item or a service from someone present, outside fights. Code "
            "checks the price, the supply and the coins.",
            {**fields, **buying},
            "item",
            "trader",
        ),
        _action_spec(
            "sell",
            "Sell a carried item to someone present, outside fights.",
            fields,
            "item",
            "trader",
        ),
    ]


def _recovery_actions(rules: D20) -> list[JSON]:
    pack = rules.pack
    actions = [
        _action_spec(
            "pass_time",
            "An activity outside fights takes time without a skill roll.",
            {
                **TIME_FIELDS,
                **tools.time_fields(rules),
                "travel": {
                    "type": "boolean",
                    "description": "True when the time is spent walking on.",
                },
            },
            "unit",
            "reason",
        ),
    ]
    if pack.hazards:
        actions.append(
            _action_spec(
                "hazard",
                "The actor suffers harm from the scene outside a fight.",
                {"source": {"enum": list(pack.hazards)}, "reason": {"type": "string"}},
                "source",
                "reason",
            )
        )
    if pack.rest:
        actions.append(
            _action_spec(
                "rest",
                'A requested rest. Going to sleep for the night ("we take rooms for the '
                'night", "I go to bed", "I sleep until dawn") is a shift rest. '
                "Round rests are for fights. Outside fights judge whether "
                "something interrupts the rest and explain why it completes or stops. For a "
                "shift rest also judge whether the place is safe, with a reason. Always fill "
                "interrupted, reason, safe and safety_reason; a round rest is never "
                "interrupted, and safety only counts for a shift rest.",
                {
                    "unit": {"enum": ["round", "stretch", "shift"]},
                    "safe": {"type": "boolean"},
                    **(
                        {
                            "where": {
                                "enum": list(camp.WHERE),
                                "description": "For a shift rest: out in the wild "
                                "(making camp takes a roll) or under a roof.",
                            }
                        }
                        if pack.camp
                        else {}
                    ),
                    "safety_reason": {"type": "string"},
                    "interrupted": {"type": "boolean"},
                    "reason": {"type": "string"},
                    "condition": {
                        "enum": list(pack.conditions),
                        "description": "The condition the player chooses to clear, if any.",
                    },
                    "carer": {
                        "type": "string",
                        "description": "Exact ID of a separate character present who "
                        "tends the actor during a stretch rest, if any.",
                    },
                    "memento": {
                        "type": "boolean",
                        "description": "True when the player draws comfort from their "
                        "memento during a stretch rest.",
                    },
                    **_rest_ability_field(pack),
                },
                "unit",
                "interrupted",
                "reason",
                "safe",
                "safety_reason",
            )
        )
    if pack.rest or pack.death:
        actions.append(
            _action_spec(
                "care_injury",
                "Spend a day tending one temporary injury of another character. "
                "Use the injury's exact text if the player names one.",
                {"target": {"type": "string"}, "injury": {"type": "string"}},
                "target",
            )
        )
    return [
        *actions,
        *experience.action_spec(rules),
        *experience.train_spec(rules),
        *fear.action_specs(rules),
        *hazards.action_specs(rules),
        *perils.action_specs(rules),
        *monsters.action_specs(rules),
        *journey.action_specs(rules),
        *needs.action_specs(rules),
        *food.action_specs(rules),
        *crafts.action_specs(rules),
        *knacks.action_specs(rules),
    ]


def _rest_ability_field(pack: RulesPack) -> JSON:
    names = [n for n, a in pack.abilities.items() if a.effect in ("rest_heal", "camp") and a.wp]
    if not names:
        return {}
    return {
        "abilities": {
            "type": "array",
            "items": {"enum": names},
            "description": "Abilities the player says they use on the rest, if any: "
            "healing ones on a stretch rest, camp ones on a shift rest in the wild.",
        }
    }


def _finery_field(pack: RulesPack) -> JSON:
    if not any(a.boon for a in (*pack.armor.values(), *pack.helmets.values())):
        return {}
    text = "True when the actor's decorated armor or helmet impresses here (once a session)."
    return {"finery": {"type": "boolean", "description": text}}


def special_fields(pack: RulesPack) -> JSON:
    """Attack fields for the special attacks a pack switches on (D-140, issue #598)."""
    if not pack.gear.special_attacks:
        return {}
    return {
        "aim": {
            "type": "boolean",
            "description": "True to take aim with a ranged weapon instead of shooting "
            "now: the actor swaps turns with the target and gets a boon on the first shot "
            "at it, unless they do something else first.",
        },
        "drop": {
            "type": "integer",
            "description": "Meters the actor drops onto the target from above, as game "
            "master, for a drop strike.",
        },
        "knock_out": {
            "type": "boolean",
            "description": "On a sneak attack: try to knock the target out, not harm it.",
        },
        "charge": {
            "type": "boolean",
            "description": "A mounted charge, after riding at least 10 m this turn.",
        },
    }
