"""Items kept by code (D-055, issue #271).

A character's ``items`` is a map of item name to count. Only code writes it: the extractor
reports what changed hands in its ``items`` list, and code checks each row before it moves
anything (golden rule 7). Weapons at hand, armor, helmet and shield stay the ruleset's own
fields (D-053).

Coins (issue #323) are reported like items, with a coin's name as the item, and kept as
``coins``: coin name to count. Paying more of one coin than is carried makes change from
the others, so only the total worth must cover it.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping

from aigm.core import GameState
from aigm.ruleset import JSON, StateDelta

ITEMS = "items"
COINS = "coins"
CHANGES = ("gained", "used", "dropped", "given")
NAME_LIMIT = 6
"""Most words in an item's name."""
MOST = 99
"""The most of one item a row may move."""
COIN_MOST = 100_000
"""The most coins a row may move."""

ITEMS_SCHEMA: JSON = {
    "type": "array",
    "description": "Items a character gained, used up, dropped or gave away this turn. "
    "Coins too: the coin's name as the item and the number of coins as the count.",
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


def purse(attrs: JSON, units: Mapping[str, int]) -> dict[str, int]:
    """The coins a character carries, by coin name."""
    held = attrs.get(COINS)
    if not isinstance(held, dict):
        return {}
    return {k: n for k, n in held.items() if k in units and type(n) is int and n > 0}


def coin(name: str, units: Mapping[str, int]) -> str | None:
    """The coin ``name`` means ("silver", "silver coins", "Silvers"), or ``None``."""
    word = name.lower()
    for tail in (" coins", " coin", " pieces", " piece"):
        word = word.removesuffix(tail)
    by_lower = {k.lower(): k for k in units}
    return by_lower.get(word) or (by_lower.get(word[:-1]) if word.endswith("s") else None)


def in_coins(worth: int, units: Mapping[str, int]) -> dict[str, int]:
    """``worth`` in as few coins as possible, biggest first."""
    coins: dict[str, int] = {}
    for name, value in sorted(units.items(), key=lambda u: -u[1]):
        if worth >= value:
            coins[name], worth = divmod(worth, value)
    return coins


def _pay(held: dict[str, int], unit: str, count: int, units: Mapping[str, int]) -> bool:
    """Take ``count`` of ``unit`` from ``held``, making change; ``False`` when it falls short."""
    if held.get(unit, 0) >= count:
        held[unit] -= count
    else:
        total = sum(units[k] * n for k, n in held.items()) - units[unit] * count
        if total < 0:
            return False
        held.clear()
        held.update(in_coins(total, units))
    for k in [k for k, n in held.items() if not n]:
        del held[k]
    return True


def _key(held: dict[str, int], name: str) -> str:
    """The carried item ``name`` refers to, matched without case; else ``name`` itself."""
    return next((k for k in held if k.lower() == name.lower()), name)


def item_deltas(
    report: object,
    state: GameState,
    pcs: Collection[str],
    units: Mapping[str, int] | None = None,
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
    units = units or {}
    holdings: dict[str, dict[str, int]] = {}
    purses: dict[str, dict[str, int]] = {}
    bad: list[tuple[object, str]] = []

    def coins(eid: str) -> dict[str, int]:
        return purses.setdefault(eid, purse(state.entities[eid].attrs, units))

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
        elif type(count) is not int or not 1 <= count <= (COIN_MOST if coin(name, units) else MOST):
            bad.append((row, f"count must be a whole number from 1 to {MOST}"))
        elif change == "given" and (not person(data.get("to")) or data.get("to") == eid):
            bad.append((row, "an item is given to someone else who is present"))
        elif unit := coin(name, units):
            mine = coins(eid)
            if change == "gained":
                mine[unit] = mine.get(unit, 0) + count
            elif not _pay(mine, unit, count, units):
                bad.append((row, f"{eid} doesn't carry {count} {unit}"))
            elif change == "given":
                theirs = coins(data["to"])
                theirs[unit] = theirs.get(unit, 0) + count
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
    deltas += [
        StateDelta("set", eid, COINS, dict(held))
        for eid, held in purses.items()
        if held != purse(state.entities[eid].attrs, units)
    ]
    return deltas, bad
