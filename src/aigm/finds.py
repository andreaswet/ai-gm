"""Special finds kept by code (D-134, D-136): the general format, shared by the pipeline and
rulesets.

The campaign record keeps every special find under :data:`FINDS`, by item name. A character
wielding or wearing one keeps an :data:`IN_USE` map: slot to ``{"find", "item", "effect"}``, where
``item`` is the ruleset's own key that the slot holds (such as "Mastercrafted Longsword"), so
every lookup of the slot keeps working. The entry counts only while the slot still holds
that key; the find's name comes back when it leaves the slot.
"""

from __future__ import annotations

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
