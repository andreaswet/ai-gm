"""Animal companions and disguises kept by code (issue #417, D-112).

An ``animal_companion`` ability spends a stretch making an animal (never a monster) in the
scene the user's companion, one at a time: it travels with the party (D-067) and scouts as
the GM tells. In a fight it attacks only when sent, each attack costing the user the
ability's ``amount`` in WP, not an action.

A ``disguise`` ability spends a stretch taking the looks of someone of the user's kin; the
sheet keeps whom they look like. When someone who knows that person sees them close, the GM
calls ``see_through``: that onlooker rolls the ability's ``roll`` skill and a success ends
the disguise.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from aigm.core.names import entity_title
from aigm.ruleset import JSON, Action, IntentError, Resolution, StateDelta
from aigm.rulesets.d20 import treasure
from aigm.rulesets.d20.finds import records

if TYPE_CHECKING:
    from aigm.dice import Dice
    from aigm.rulesets.d20 import D20
    from aigm.rulesets.d20.abilities import Ability

PET_OF = "pet_of"
"""Sheet entry on an animal companion: ``{"owner": id, "ability": name}``."""
DISGUISE = "disguised_as"
"""Sheet entry: ``{"as": id, "ability": name}``, whom the character looks like."""


def befriend(rules: D20, ability: Ability, actor: str, state: JSON, target: object) -> JSON:
    """The changes and summary of making a present animal the user's companion."""
    chars = state["entities"]
    present = (state.get("scene") or {}).get("present", [])
    if state.get("fight"):
        raise IntentError(f"{ability.name} takes a stretch: not in a fight")
    animal = chars.get(target) if isinstance(target, str) else None
    if animal is None or target not in present or target == actor:
        raise IntentError(f"{ability.name} needs an animal that is here")
    if animal.get("creature") != "animal" or animal.get("dead"):
        raise IntentError(f"{entity_title(animal) or target} isn't a living animal")
    if animal.get("companion") is True:
        raise IntentError(f"{entity_title(animal) or target} already travels with the party")
    for eid, sheet in chars.items():
        pet = sheet.get(PET_OF)
        if isinstance(pet, dict) and pet.get("owner") == actor and sheet.get("companion"):
            raise IntentError(f"{entity_title(sheet) or eid} is already an animal companion")
    return {
        "deltas": [
            StateDelta("set", str(target), "companion", True),
            StateDelta("set", str(target), PET_OF, {"owner": actor, "ability": ability.name}),
        ],
        "summary": f" and makes {entity_title(animal) or target} an animal companion",
    }


def command_cost(rules: D20, pet: JSON, state: JSON) -> tuple[str, int, str] | None:
    """For an animal companion's attack: its owner, the WP it costs and the ability."""
    record = pet.get(PET_OF)
    if not isinstance(record, dict) or pet.get("companion") is not True:
        return None
    ability = rules.pack.abilities.get(record.get("ability"))
    owner = record.get("owner")
    if ability is None or owner not in state["entities"]:
        return None
    return owner, ability.amount, ability.name


def pay_command(rules: D20, action: Action, state: JSON) -> list[StateDelta]:
    """An animal companion attacks only when its owner pays to send it (a free action)."""
    from aigm.rulesets.d20 import abilities

    found = command_cost(rules, state["entities"][action.actor], state)
    if found is None:
        return []
    owner, cost, name = found
    sheet = state["entities"][owner]
    if short := abilities.wp_short(sheet, cost, name):
        raise IntentError(f"sending it in: {short}")
    return abilities.pay(owner, sheet, cost)


def disguise(rules: D20, ability: Ability, actor: str, state: JSON, target: object) -> JSON:
    """The changes and summary of taking someone's looks."""
    chars = state["entities"]
    me = chars[actor]
    if state.get("fight"):
        raise IntentError(f"{ability.name} takes a stretch: not in a fight")
    model = chars.get(target) if isinstance(target, str) else None
    if model is None or target == actor or model.get("kind") != "character":
        raise IntentError(f"{ability.name} needs the person to look like")
    if model.get("creature") in ("animal", "monster"):
        raise IntentError(f"{ability.name} copies a person, not a beast")
    mine, theirs = me.get("kin"), model.get("kin")
    if mine and theirs and mine != theirs:
        raise IntentError(f"{ability.name} works only for someone of {mine} kin")
    who = entity_title(model) or str(target)
    return {
        "deltas": [StateDelta("set", actor, DISGUISE, {"as": target, "ability": ability.name})],
        "summary": f" and now looks and sounds like {who}",
    }


def see_through(rules: D20, action: Action, state: JSON, dice: Dice) -> Resolution:
    """The GM calls it when someone who knows the copied person sees the disguise close:
    the onlooker rolls the ability's skill, and a success ends the disguise."""
    from aigm.rulesets.d20 import _reason, roll_under

    chars = state["entities"]
    params = action.params
    target, onlooker = params.get("target"), params.get("onlooker")
    record = chars.get(target, {}).get(DISGUISE) if isinstance(target, str) else None
    if not isinstance(record, dict):
        raise IntentError("name a disguised character")
    if not isinstance(onlooker, str) or onlooker not in chars or onlooker == target:
        raise IntentError("name the onlooker who knows the person")
    reason = _reason(params, "reason")
    ability = rules.pack.abilities.get(record.get("ability"))
    skill = ability.roll if ability else None
    if skill is None:
        raise IntentError("this disguise has no roll to see through it")
    watcher, name = chars[onlooker], entity_title(chars[onlooker]) or onlooker
    who = entity_title(chars[target]) or target
    attribute, chance = rules._target(watcher, skill, name, npc=True)
    banes = rules._condition_banes(watcher, attribute, skill)
    boons = treasure.item_boons(watcher, skill, records(state))  # D-137
    roll = roll_under(chance, boons, banes, dice, f"{name} {skill} to see through")
    slip = [["Why", reason], *(["Bane", b] for b in banes)]
    slip.append([name, f"{skill} {roll.kept} against {chance}"])
    deltas = [StateDelta("set", target, DISGUISE, None)] if roll.success else []
    summary = (
        f"{name} sees through {who}'s disguise"
        if roll.success
        else f"{name} doesn't see through {who}'s disguise"
    )
    return Resolution(roll.success, summary, deltas, {"slip": slip})


def action_specs(rules: D20) -> list[JSON]:
    from aigm.rulesets.d20 import _action_spec

    if not any(a.effect == "disguise" for a in rules.pack.abilities.values()):
        return []
    return [
        _action_spec(
            "see_through",
            "As GM, call this when someone who knows the person a character is disguised as "
            "sees them close: code rolls whether they see through it.",
            {
                "target": {"type": "string", "description": "The disguised character's ID."},
                "onlooker": {"type": "string", "description": "The onlooker's exact ID."},
                "reason": {"type": "string"},
            },
            "target",
            "onlooker",
            "reason",
        )
    ]


def resolve(rules: D20, action: Action, state: JSON, dice: Dice) -> Resolution:
    return see_through(rules, action, state, dice)
