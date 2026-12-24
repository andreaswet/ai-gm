"""Things changing hands: the count, what the story calls them and how worn each is (D-250).

Shared by the pipeline (what the extractor reports) and rulesets (what a button moves), so
that nothing known about a thing is left behind in one of the two.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from aigm.ruleset import ITEM_NAMES, ITEM_WEAR, JSON

ITEMS = "items"
Goods = dict[str, dict[str, Any]]
"""What someone carries or a place holds: ``ITEMS``, ``ITEM_NAMES`` and ``ITEM_WEAR``."""


def carried(attrs: JSON) -> dict[str, int]:
    """The items a character carries, as code keeps them."""
    held = attrs.get(ITEMS)
    if not isinstance(held, dict):
        return {}
    return {k: v for k, v in held.items() if isinstance(k, str) and type(v) is int and v > 0}


def key_of(held: Mapping[str, int], name: str) -> str:
    """The carried item ``name`` refers to, matched without case; else ``name`` itself."""
    return next((k for k in held if k.lower() == name.lower()), name)


def goods(attrs: JSON) -> Goods:
    """A copy of an entity's things, for :func:`hand_over` to change."""
    kept = {f: attrs.get(f) for f in (ITEM_NAMES, ITEM_WEAR)}
    return {
        ITEMS: carried(attrs),
        **{f: dict(v) if isinstance(v, dict) else {} for f, v in kept.items()},
    }


def hand_over(source: Goods, target: Goods | None, name: str, count: int) -> str:
    """Moves ``count`` of a thing ``source`` holds, the worn ones first, or takes them away
    when no one gets them. Returns the name it had at ``source``."""
    mine = source[ITEMS]
    key = key_of(mine, name)
    mine[key] -= count
    called, wear = source[ITEM_NAMES].get(key), source[ITEM_WEAR].pop(key, [])
    if wear[count:]:
        source[ITEM_WEAR][key] = wear[count:]
    if not mine[key]:
        del mine[key]
        source[ITEM_NAMES].pop(key, None)
    if target is not None:
        other = key_of(target[ITEMS], key)
        target[ITEMS][other] = target[ITEMS].get(other, 0) + count
        if called is not None:
            target[ITEM_NAMES].setdefault(other, called)
        if wear[:count]:
            target[ITEM_WEAR][other] = [*target[ITEM_WEAR].get(other, ()), *wear[:count]]
    return key


def changed(attrs: JSON, now: Goods) -> dict[str, dict[str, Any]]:
    """The fields of an entity's things that are no longer as in ``attrs``."""
    return {field: kept for field, kept in now.items() if kept != goods(attrs)[field]}
