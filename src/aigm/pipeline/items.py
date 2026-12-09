"""Items kept by code (D-055, issue #271).

A character's ``items`` is a map of item name to count. Only code writes it: the extractor
reports what changed hands in its ``items`` list, and code checks each row before it moves
anything (golden rule 7). Weapons at hand, armor, helmet and shield stay the ruleset's own
fields (D-053).
"""

from __future__ import annotations

from collections.abc import Collection

from aigm.core import GameState
from aigm.ruleset import JSON, StateDelta

ITEMS = "items"
CHANGES = ("gained", "used", "dropped", "given")
NAME_LIMIT = 6
"""Most words in an item's name."""
MOST = 99
"""The most of one item a row may move."""

ITEMS_SCHEMA: JSON = {
    "type": "array",
    "description": "Items a character gained, used up, dropped or gave away this turn.",
    "items": {
        "type": "object",
        "required": ["id", "item", "change"],
        "properties": {
            "id": {"type": "string"},
            "item": {"type": "string"},
            "change": {"enum": list(CHANGES)},
            "count": {"type": "integer", "minimum": 1},
            "to": {"type": "string"},
        },
    },
}


def carried(attrs: JSON) -> dict[str, int]:
    """The items a character carries, as code keeps them."""
    held = attrs.get(ITEMS)
    if not isinstance(held, dict):
        return {}
    return {k: v for k, v in held.items() if isinstance(k, str) and type(v) is int and v > 0}


def _key(held: dict[str, int], name: str) -> str:
    """The carried item ``name`` refers to, matched without case; else ``name`` itself."""
    return next((k for k in held if k.lower() == name.lower()), name)


def item_deltas(
    report: object, state: GameState, pcs: Collection[str]
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """Code's changes from the extractor's ``items`` report, and the rejected rows with why.

    A character must be present (or in the party) to gain, use, drop or give. Using,
    dropping or giving needs the character to carry enough; giving needs someone present
    to receive it."""
    rows = report.get(ITEMS) if isinstance(report, dict) else None
    if rows is None:
        return [], []
    if not isinstance(rows, list):
        return [], [(rows, "items must be a list")]
    here = {*state.scene.present, *pcs}
    holdings: dict[str, dict[str, int]] = {}
    bad: list[tuple[object, str]] = []

    def held(eid: str) -> dict[str, int]:
        return holdings.setdefault(eid, carried(state.entities[eid].attrs))

    def person(eid: object) -> bool:
        entity = state.entities.get(eid) if isinstance(eid, str) else None
        return entity is not None and entity.kind == "character" and eid in here

    for row in rows:
        data = row if isinstance(row, dict) else {}
        eid, name, change = data.get("id"), data.get("item"), data.get("change")
        count = data.get("count", 1)
        name = " ".join(name.split()) if isinstance(name, str) else ""
        if not person(eid):
            bad.append((row, "only a character present can hold items"))
        elif not name or len(name.split()) > NAME_LIMIT:
            bad.append((row, f"an item needs a name of up to {NAME_LIMIT} words"))
        elif change not in CHANGES:
            bad.append((row, f"change must be one of {', '.join(CHANGES)}"))
        elif type(count) is not int or not 1 <= count <= MOST:
            bad.append((row, f"count must be a whole number from 1 to {MOST}"))
        elif change == "given" and (not person(data.get("to")) or data.get("to") == eid):
            bad.append((row, "an item is given to someone else who is present"))
        else:
            mine = held(eid)
            key = _key(mine, name)
            if change == "gained":
                mine[key] = mine.get(key, 0) + count
                continue
            if mine.get(key, 0) < count:
                bad.append((row, f"{eid} doesn't carry {count} {name}"))
                continue
            mine[key] -= count
            if not mine[key]:
                del mine[key]
            if change == "given":
                theirs = held(data["to"])
                other = _key(theirs, key)
                theirs[other] = theirs.get(other, 0) + count
    deltas = [
        StateDelta("set", eid, ITEMS, dict(items))
        for eid, items in holdings.items()
        if items != carried(state.entities[eid].attrs)
    ]
    return deltas, bad
