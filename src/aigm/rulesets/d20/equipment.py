"""Weapon use, parrying equipment, and repairs."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from aigm.core.names import entity_title
from aigm.ruleset import JSON, Action, IntentError, Resolution, StateDelta

if TYPE_CHECKING:
    from aigm.dice import Dice
    from aigm.rulesets.d20 import D20
    from aigm.rulesets.d20.pack import Weapon


@dataclass(frozen=True)
class GearRules:
    """Numbers for the finer weapon rules, from the pack's optional ``[gear]`` (issue #408)."""

    two_hands: int = 0
    """How much less strength a one-handed weapon needs held in both hands."""
    disarm_away: int = 0
    """Sides of the die of meters a disarmed weapon lands away, or 0 to drop it close."""
    many_legs: str | None = None
    """A foe nature that makes toppling it harder (a bane)."""
    mastercrafted: tuple[int, int, int] | None = None
    """Price times, strength need less and durability more for a mastercrafted weapon."""
    marbles: str | None = None
    """An item thrown to make a humanoid's next move need an evade roll."""
    marbles_range: int = 0
    """Meters the marbles reach."""


def read_gear(raw: Any) -> GearRules:
    if raw is None:
        return GearRules()
    if not isinstance(raw, dict):
        raise ValueError("gear must be a table")
    numbers = [raw.get(k, 0) for k in ("two_hands", "disarm_away", "marbles_range")]
    if any(type(n) is not int or n < 0 for n in numbers):
        raise ValueError("gear.two_hands, disarm_away and marbles_range must be whole numbers")
    made = raw.get("mastercrafted")
    if made is not None:
        keys = ("price", "requires", "durability")
        if not isinstance(made, dict) or any(type(made.get(k)) is not int for k in keys):
            raise ValueError("gear.mastercrafted needs whole-number price, requires, durability")
        made = tuple(made[k] for k in keys)
    words = [raw.get("many_legs"), raw.get("marbles")]
    if any(w is not None and not (isinstance(w, str) and w.strip()) for w in words):
        raise ValueError("gear.many_legs and gear.marbles must be words")
    return GearRules(numbers[0], numbers[1], words[0], made, words[1], numbers[2])


MASTERCRAFTED = "Mastercrafted "
"""The name prefix of a weapon made with care: the pack's base weapon, improved."""


def mastercrafted(rules: GearRules, weapons: dict[str, Weapon]) -> dict[str, Weapon]:
    """A mastercrafted version of every carried weapon (issue #408)."""
    if rules.mastercrafted is None:
        return {}
    _, less, more = rules.mastercrafted
    return {
        MASTERCRAFTED + name: replace(
            w,
            requires=max(0, w.requires - less),
            durability=None if w.durability is None else w.durability + more,
        )
        for name, w in weapons.items()
        if not w.improvised and not w.brawl and not name.startswith(MASTERCRAFTED)
    }


def requires(rules: D20, char: JSON, weapon: Weapon) -> int:
    """The strength a weapon needs: less for a one-handed weapon held in both hands, when the
    other hand is free (no shield, no second weapon drawn, no injured arm)."""
    two = (
        weapon.grip == 1
        and weapon.range is None
        and weapon is rules._weapon(char)
        and not char.get("shield")
        and not rules._one_hand(char)
    )
    return max(0, weapon.requires - (rules.pack.gear.two_hands if two else 0))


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


MARBLED = "marbled"
"""A foe with marbles under its feet: its next move takes an evade roll (issue #408)."""


def marbles_spec(rules: D20) -> list[JSON]:
    from aigm.rulesets.d20 import _action_spec

    gear = rules.pack.gear
    if not gear.marbles:
        return []
    return [
        _action_spec(
            "marbles",
            f"In a fight, throw {gear.marbles} under a humanoid foe within "
            f"{gear.marbles_range} m: an action. On its next move it must keep its feet.",
            {"target": {"type": "string", "description": "The foe's exact ID."}},
            "target",
        )
    ]


def marbles(rules: D20, action: Action, state: JSON) -> Resolution:
    from aigm.rulesets.d20 import fight as fights

    gear, fight, chars = rules.pack.gear, state.get("fight"), state["entities"]
    char, target = chars[action.actor], action.params.get("target")
    name = entity_title(char) or action.actor
    if not gear.marbles or not fight:
        raise IntentError("marbles are thrown in a fight")
    if target not in rules._foes_up(state):
        raise IntentError(f"{target!r} is not a foe to throw at")
    foe_name = entity_title(chars[target]) or target
    if chars[target].get("creature") != "humanoid":
        raise IntentError(f"{gear.marbles} only trip humanoids")
    if fights.distance(fight, target, action.actor) > gear.marbles_range:
        raise IntentError(f"{foe_name} is more than {gear.marbles_range} m away")
    items = dict(char.get("items") or {})
    key = next((k for k in items if k.lower() == gear.marbles.lower() and items[k] > 0), None)
    if key is None:
        raise IntentError(f"{name} has no {gear.marbles}")
    items[key] -= 1
    if not items[key]:
        del items[key]
    return Resolution(
        True,
        f"{name} scatters {gear.marbles} under {foe_name}'s feet",
        [StateDelta("set", action.actor, "items", items), StateDelta("set", target, MARBLED, True)],
    )
