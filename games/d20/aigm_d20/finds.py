"""Special finds kept by code (D-134, D-136): the format this game's modules share.

The campaign record keeps every special find under :data:`FINDS`, by item name. A character
wielding or wearing one keeps an :data:`IN_USE` map: slot to ``{"find", "item", "effect"}``, where
``item`` is the ruleset's own key that the slot holds (such as "Mastercrafted Longsword"), so
every lookup of the slot keeps working. The entry counts only while the slot still holds
that key; the find's name comes back when it leaves the slot.
"""

from __future__ import annotations

from dataclasses import dataclass

from aigm.ruleset import JSON

FINDS = "finds"
"""The campaign record's special finds, by item name."""
IN_USE = "finds_in_use"
"""A character's special finds in a slot: slot to ``{"find": name, "item": key, "effect"}``.
The effect is copied once, as a find's effect never changes after it is picked."""


SLOTS = ("weapon", "shield", "armor", "helmet")
"""The slots a find may be in."""
DROPPED = "dropped_weapon"
"""The row of a find knocked from the hand once another weapon is taken up: it waits with
the dropped weapon until that is picked up again."""
HIDDEN = "hidden"
"""The campaign record's unknown contents, by item name: the true ``item``, the ``skill``
that reveals it and the card's ``table`` for the GM's secret roll (issue #593)."""
GRIMOIRES = "grimoires"
"""The campaign record's found grimoires, by item name: the spells each holds (#593)."""


def records(state: JSON) -> dict[str, JSON]:
    """Every special find on the campaign record of a plain state, by name."""
    record = (state.get("campaign") or {}).get(FINDS)
    return {k: v for k, v in record.items() if isinstance(v, dict)} if record else {}


def in_use(attrs: JSON) -> dict[str, JSON]:
    """The special finds in a character's slots that still hold them, by slot."""
    table = attrs.get(IN_USE)
    if not isinstance(table, dict):
        return {}
    return {
        slot: row
        for slot, row in table.items()
        if slot in SLOTS
        and isinstance(row, dict)
        and isinstance(row.get("find"), str)
        and attrs.get(slot) == row.get("item")
    }


@dataclass(frozen=True)
class Find:
    """One card drawn from a treasure deck (D-134): a plain item and how many, or a special
    find. ``special`` holds what code knows of it: ``card``, ``category``, the base ``item``
    and the ``effect`` (``None`` when the card leaves the pick to the AI), and the effect's
    ``spell`` or ``skill``. A special find's ``item`` is empty until the AI picks one."""

    item: str
    count: int = 1
    special: JSON | None = None
    trap: JSON | None = None
    """A catch the finder may spring (issue #593): what to roll and the harm, for
    :meth:`D20.spring_trap`. A trap with no ``item`` lays nothing."""
    hidden: JSON | None = None
    """Contents that show only once identified: ``{"name", "skill", "table"}``, with
    ``item`` the true contents (issue #593)."""
    spells: tuple[str, ...] | None = None
    """The spells a rolled grimoire holds (issue #593), maybe none; ``None`` for anything
    that is not a grimoire."""


@dataclass(frozen=True)
class FindLines:
    """A special find in the player's words (issue #569): ``kind`` ("Weapon · Sword"),
    ``effect`` in one line, and for a weapon or armor ``compare``: this find and what the
    hero has now, each "name · one number"."""

    kind: str
    effect: str
    compare: tuple[str, str] | None = None
