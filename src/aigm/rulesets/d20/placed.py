"""The fields this game adds to a setting pack's places and table rows.

A place may say ``treasure = N``, cards drawn on the first visit (D-134), and ``specials``,
named treasures laid by hand (D-138, issue #623). A row of a table the GM asks for may say
``treasure = N`` too (D-186). A place may weight the ``kin`` of the people met there (D-068).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

from aigm.ruleset import JSON

SPECIAL_KEYS = ("name", "history", "category", "item", "effect", "spell", "skill", "points_to")
CARD = "card"
"""A hand-placed treasure given only as a rules-pack card's ID (issue #623)."""


def _cards(value: object) -> tuple[object, list[str]]:
    if type(value) is int and 1 <= value <= 10:
        return value, []
    return None, ["treasure needs a whole number of cards from 1 to 10"]


def _row_cards(value: object) -> tuple[object, list[str]]:
    if type(value) is int and 0 <= value <= 6:
        return value or None, []
    return None, ["treasure must be 0 to 6 cards"]


def _specials(value: object) -> tuple[object, list[str]]:
    """Each a name, a one-line history and a category, with the item, effect and what they
    need. The rules check them when they are laid."""
    if not isinstance(value, list) or not 1 <= len(value) <= 10:
        return None, ["specials needs a list of 1 to 10 treasures"]
    rows, errors = [], []
    for i, row in enumerate(value):
        treasure, why = _special(row)
        if why:
            errors.append(f"specials[{i}]: {why}")
        else:
            rows.append(treasure)
    return rows or None, errors


def _special(row: object) -> tuple[dict[str, str], str | None]:
    if not isinstance(row, dict) or set(row) - {CARD, *SPECIAL_KEYS}:
        return {}, f"a treasure has only {', '.join(SPECIAL_KEYS)}, or a card"
    if CARD in row and set(row) != {CARD}:
        return {}, "a card treasure names only its card"
    if bad := [k for k, v in row.items() if not isinstance(v, str) or not v.strip()]:
        return {}, f"{', '.join(bad)} must be non-empty text"
    if CARD in row:  # a card from the rules pack, by its ID
        return {CARD: row[CARD].strip()}, None
    if not all(k in row for k in ("name", "history", "category", "item", "effect")):
        return {}, "needs name, history, category, item and effect"
    if len(row["name"].split()) > 6 or len(row["history"].split()) > 30:
        return {}, "a name of up to 6 words and a history of up to 30"
    return {k: " ".join(v.split()) for k, v in row.items()}, None


def _weights(value: object) -> dict[str, int]:
    """The whole-number weights of 0 or more in ``value``, by kin name."""
    if not isinstance(value, dict):
        return {}
    return {k: w for k, w in value.items() if isinstance(k, str) and type(w) is int and w >= 0}


def _kin(value: object) -> tuple[object, list[str]]:
    weights = _weights(value)
    if not weights or weights != value:
        return None, ["kin needs whole-number weights of 0 or more by kin name"]
    return weights, []


def local_kin(places: Sequence[JSON]) -> dict[str, int]:
    """The kin weights of the nearest of ``places`` with any, whoever wrote the place."""
    return next((w for place in places if (w := _weights(place.get("kin")))), {})


PACK_FIELDS: Mapping[str, Mapping[str, Callable[[object], tuple[object, list[str]]]]] = {
    "place": {"treasure": _cards, "specials": _specials, "kin": _kin},
    "row": {"treasure": _row_cards},
}
"""See :func:`aigm.registry.pack_fields`."""
