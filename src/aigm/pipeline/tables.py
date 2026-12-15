"""Encounter and omen tables from a setting pack (D-128).

When the ruleset rolls that an encounter happens (``details["encounter"]``, D-119), code
rolls once more: about one chance in two the encounter comes from the table for the region
the party is in, otherwise the GM makes one up as before. A region without a table always
gets a made-up one.

The GM may ask for an omen in its intent answer, at most once a game day, until the
campaign goal is reached (D-127); code rolls which one. Tables live only in the private
pack (golden rule 5) and every roll goes through seeded dice (golden rule 3).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from string import Template

from aigm.core import CAMPAIGN_TARGET, GameState
from aigm.dice import BACKGROUND, Dice
from aigm.pipeline.prepared import Goal, goal_reached
from aigm.ruleset import JSON, ClockUnit, StateDelta

ROW_LIMIT = 150
"""Words in one table row."""
TABLE = "table"
MADE_UP = "made up"

OMEN_SCHEMA: JSON = {
    "type": "object",
    "description": "Only as GM, and rarely: when a dark omen of the campaign fits this "
    "moment, ask for one (at most once a game day). Code picks which.",
    "required": ["reason"],
    "properties": {"reason": {"type": "string"}},
}


@dataclass(frozen=True)
class Row:
    """One row of a table; ``weight`` is how many faces of the book's die it covers."""

    text: str
    weight: int = 1


def roll_row(rows: Sequence[Row], dice: Dice, label: str) -> str:
    """A row picked by weight with one logged roll."""
    (n,) = dice.roll(1, sum(r.weight for r in rows), label=BACKGROUND + label)
    for row in rows:
        n -= row.weight
        if n <= 0:
            return row.text
    raise AssertionError("weights cover the roll")


def encounter(
    state: GameState, tables: Mapping[str, Sequence[Row]], dice: Dice
) -> tuple[str, str | None]:
    """Where a rolled encounter comes from: ``("table", row)`` or ``("made up", None)``."""
    region = next((p.id for p in state.place_chain(state.scene.location) if p.id in tables), None)
    if region is None:
        return MADE_UP, None
    (n,) = dice.roll(1, 2, label=BACKGROUND + "encounter source")
    if n == 2:
        return MADE_UP, None
    return TABLE, roll_row(tables[region], dice, "encounter table")


def encounter_brief(row: str | None, guide: str) -> str:
    """Brief text for a table encounter; nothing for a made-up one (the ruleset asked)."""
    return "" if row is None else "\n" + Template(guide).safe_substitute(text=row)


def _day(state: GameState, units: Sequence[ClockUnit]) -> int:
    """Today's number: the clock in the largest unit, or 0 in a game without a clock."""
    return state.clock // units[-1].size if units else 0


def omen_open(
    state: GameState, omens: Sequence[Row], goal: Goal | None, units: Sequence[ClockUnit]
) -> bool:
    """Whether the GM may ask for an omen now: the pack has omens, the goal isn't reached
    and no omen came today."""
    if not omens or goal_reached(state, goal):
        return False
    return (state.campaign or {}).get("omen_day") != _day(state, units)


def omen_mark(state: GameState, units: Sequence[ClockUnit]) -> StateDelta:
    """The record of an omen today, set on the campaign record as it is now."""
    campaign = {**(state.campaign or {}), "omen_day": _day(state, units)}
    return StateDelta("set", CAMPAIGN_TARGET, "", campaign)
