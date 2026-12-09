"""Weapon use, parrying equipment, and repairs."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from aigm.core.names import entity_title
from aigm.ruleset import JSON, Action, IntentError, Resolution, StateDelta

if TYPE_CHECKING:
    from aigm.dice import Dice
    from aigm.rulesets.d20 import D20
    from aigm.rulesets.d20.pack import Weapon


def unusable(char: JSON, weapon: Weapon, name: str | None) -> str:
    if name in char.get("broken_weapons", []):
        return f"The {name} is broken."
    if weapon.grip == 2 and char.get("shield"):
        return f"The {name} needs both hands. The shield occupies one hand."
    return ""


def parries(rules: D20, char: JSON) -> dict[str, Weapon]:
    return {
        name: weapon
        for name in (char.get("weapon"), char.get("shield"))
        if name != rules.pack.unarmed
        and (weapon := rules.pack.weapons.get(name)) is not None
        and not weapon.no_parry
        and not unusable(char, weapon, name)
        and not rules._too_weak(char, weapon)
    }


def break_parry(eid: str, char: JSON, name: str, weapon: Weapon, force: int) -> StateDelta | None:
    if weapon.durability is None or force <= weapon.durability:
        return None
    return StateDelta("set", eid, "broken_weapons", [*char.get("broken_weapons", []), name])


def repair(rules: D20, action: Action, state: JSON, dice: Dice) -> Resolution:
    rules._outside_fight(action, state)
    chars = state["entities"]
    char = chars[action.actor]
    name = entity_title(char) or action.actor
    item = action.params.get("item")
    if not isinstance(item, str) or item not in (char.get("weapon"), char.get("shield")):
        raise IntentError("choose a weapon or shield in hand to repair")
    broken = char.get("broken_weapons", [])
    if item in broken:
        skill = rules.pack.crafting_skill
        if not skill or char.get("crafting_tools") is not True:
            raise IntentError("repairing a broken item requires Crafting and tools")
        result = rules.resolve(
            Action(
                "test",
                action.actor,
                {"skill": skill, "time": {"unit": "shift", "reason": f"repairing the {item}"}},
            ),
            state,
            dice,
        )
        if not result.success:
            return result
        delta = StateDelta("set", action.actor, "broken_weapons", [w for w in broken if w != item])
        return replace(
            result,
            summary=f"{name} repairs the {item} over a shift",
            deltas=[*result.deltas, delta],
        )
    if item == char.get("weapon") and char.get("weapon_damaged"):
        artisan = rules._present(state, action.params.get("artisan"), "artisan", (action.actor,))
        if chars[artisan].get("artisan") is not True or chars[artisan].get("dead"):
            raise IntentError("a working artisan must repair mishap damage")
        who = entity_title(chars[artisan]) or artisan
        return Resolution(
            True,
            f"{who} repairs {name}'s {item}",
            [StateDelta("set", action.actor, "weapon_damaged", False)],
        )
    raise IntentError(f"the {item} does not need repair")
