"""Doors in a fight and tool times (book pp. 41 and 78, issue #412).

A closed door costs half the mover's movement to open on the way; a locked one stops
them until it is picked or broken (the GM names the door with a reason). A tool that
halves a task, such as a shovel for digging, halves an activity's time. A needle mends a
torn item back with the pack's crafting roll, over a stretch outside a fight. A saw cuts
through a wooden object in a stretch (see :func:`aigm.rulesets.d20.crafts.strike`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from aigm.core.names import entity_title
from aigm.ruleset import JSON, Action, IntentError, Resolution
from aigm.rulesets.d20 import treasure
from aigm.rulesets.d20.finds import records

if TYPE_CHECKING:
    from aigm.dice import Dice
    from aigm.rulesets.d20 import D20

DOOR_FIELDS: JSON = {
    "door": {
        "enum": ["closed", "locked"],
        "description": "As game master: a door in the way, closed or locked, with "
        "door_reason. Opening a closed door costs half the movement; a locked one must be "
        "picked or broken first.",
    },
    "door_reason": {"type": "string"},
}


def door_cost(params: JSON, full: int, name: str) -> int:
    """The meters a door on the way costs, or why the move can't be made."""
    door = params.get("door")
    if door == "locked":
        raise IntentError(f"the door is locked: {name} must pick the lock or break it first")
    return full // 2 if door == "closed" else 0


def carried(char: JSON, item: object) -> bool:
    return isinstance(item, str) and (char.get("items") or {}).get(item, 0) > 0


def halved(rules: D20, char: JSON, params: JSON, name: str) -> str | None:
    """The task a named tool halves the activity's time of, or ``None`` without a tool."""
    tool = params.get("tool")
    if tool is None:
        return None
    rule = rules.pack.items.get(tool) if isinstance(tool, str) else None
    if rule is None or rule.halves is None or not carried(char, tool):
        raise IntentError(f"{name} has no {tool} that speeds this up")
    return f"the {str(tool).lower()} halves the {rule.halves}"


def time_fields(rules: D20) -> JSON:
    tools = [k for k, r in rules.pack.items.items() if r.halves]
    if not tools:
        return {}
    return {
        "tool": {
            "enum": tools,
            "description": "A carried tool that halves the time of its task, only when it "
            "is used for that task.",
        }
    }


def mend_schema(rules: D20) -> list[JSON]:
    from aigm.rulesets.d20 import _action_spec

    torn = sorted({t for r in rules.pack.items.values() for t in r.mends})
    if not torn or rules.pack.crafting_skill is None:
        return []
    return [
        _action_spec(
            "mend",
            "Mend a torn item with a needle, outside a fight: a stretch and a roll.",
            {"item": {"enum": torn}},
            "item",
        )
    ]


def mend(rules: D20, action: Action, state: JSON, dice: Dice) -> Resolution:
    from aigm.rulesets.d20 import STRETCH, _Changes, roll_under

    rules._outside_fight(action, state)
    changes = _Changes(state)
    char = changes[action.actor]
    name = entity_title(char) or action.actor
    torn = action.params.get("item")
    if not carried(char, torn):
        raise IntentError(f"{name} carries no {torn}")
    needle = next(
        (k for k, r in rules.pack.items.items() if torn in r.mends and carried(char, k)), None
    )
    if needle is None:
        raise IntentError(f"{name} has nothing to mend the {str(torn).lower()} with")
    skill = rules.pack.crafting_skill
    if skill is None:
        raise IntentError("this rules pack has no crafting roll to mend with")
    assert isinstance(torn, str)
    attribute, chance = rules._target(char, skill, name)
    banes = rules._condition_banes(char, attribute, skill)
    boons = treasure.item_boons(char, skill, records(state))
    roll = roll_under(chance, boons, banes, dice, f"{name} {skill} to mend")
    details = rules._elapse(state, changes, STRETCH, dice, action.actor)
    details.update(skill=skill, roll=roll.kept, chance=chance)
    if not roll.success:
        return Resolution(
            False, f"{name} fails to mend the {torn.lower()}", changes.deltas, details
        )
    whole = rules.pack.items[needle].mends[torn]
    items = dict(char.get("items") or {})
    items[torn] -= 1
    if not items[torn]:
        del items[torn]
    items[whole] = items.get(whole, 0) + 1
    changes.set(action.actor, "items", items)
    return Resolution(True, f"{name} mends the {torn.lower()}", changes.deltas, details)
