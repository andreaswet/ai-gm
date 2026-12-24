"""Encounter, omen and new-place tables from a setting pack (D-128, D-167).

When the ruleset rolls that an encounter happens (``details["encounter"]``, D-119), code
rolls once more: about one chance in two the encounter comes from the table for the region
the party is in, otherwise the GM makes one up as before. A table marked ``always`` is
always used. A region without a table always gets a made-up one. Each book row comes up
once a campaign; a table with no rows left makes one up (D-206).

A region may have a table for new places (D-167): when the GM brings the party into a place
nobody has described yet, it asks in its intent answer and code rolls what the place is
like. A row or a table may lead on to other tables, and a table may be rolled more than once.

A region may also offer named tables the GM asks for when the story calls for one, such as
what a search turns up or what a scavenger finds (D-186); a table may be rolled only when
the action succeeded, and its rows may give treasure cards, which code draws.

The GM may ask for an omen in its intent answer, at most once a game day, until the
campaign goal is reached (D-127); code rolls which one. Tables live only in the private
pack (golden rule 5) and every roll goes through seeded dice (golden rule 3).
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from string import Template

from aigm.core import CAMPAIGN_TARGET, GameState
from aigm.dice import BACKGROUND, Dice
from aigm.pipeline.prepared import Goal, goal_reached
from aigm.ruleset import DAY_OR_NIGHT, JSON, ClockUnit, StateDelta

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


NEW_PLACE_SCHEMA: JSON = {
    "type": "object",
    "description": "Only as GM: when this turn brings the party into a new place here that "
    "nobody has described yet (not a place already listed), ask for one. Code rolls what it "
    "is like.",
    "required": ["reason"],
    "properties": {"reason": {"type": "string"}},
}


@dataclass(frozen=True)
class Row:
    """One row of a table; ``weight`` is how many faces of the book's die it covers.
    ``then`` names tables rolled after this row (D-167)."""

    text: str
    weight: int = 1
    then: tuple[str, ...] = ()
    treasure: int = 0
    """Treasure cards code draws at the party's place when this row comes up (D-186)."""
    when: str = ""
    """An encounter only by day or by night: one of ``DAY_OR_NIGHT`` (D-335)."""


@dataclass(frozen=True)
class Table:
    """A table of rows (D-167). It is rolled one to ``times`` times, and the tables named in
    ``then`` are rolled after each row. ``always``: an encounter table that is never
    swapped for a made-up encounter."""

    rows: tuple[Row, ...]
    times: int = 1
    then: tuple[str, ...] = ()
    always: bool = False


def pick(rows: Sequence[Row], dice: Dice, label: str) -> Row:
    """A row picked by weight with one logged roll."""
    (n,) = dice.roll(1, sum(r.weight for r in rows), label=BACKGROUND + label)
    for row in rows:
        n -= row.weight
        if n <= 0:
            return row
    raise AssertionError("weights cover the roll")


def roll_row(rows: Sequence[Row], dice: Dice, label: str) -> str:
    """A row's text, picked by weight with one logged roll."""
    return pick(rows, dice, label).text


def roll_table(
    table: Table,
    tables: Mapping[str, Table],
    dice: Dice,
    label: str,
    picked: list[Row] | None = None,
) -> str:
    """The text of a roll on ``table`` and every table it leads on to (D-167).

    A row's own follow-ups go in brackets after it; rows rolled more than once are joined
    with ``;``. The pack is checked for loops when it loads.
    """
    times = 1
    if table.times > 1:
        (times,) = dice.roll(1, table.times, label=BACKGROUND + label + " times")
    texts = []
    for _ in range(times):
        row = pick(table.rows, dice, label)
        if picked is not None:
            picked.append(row)
        more = [roll_table(tables[t], tables, dice, t, picked) for t in (*row.then, *table.then)]
        texts.append(row.text + (f" ({'; '.join(more)})" if more else ""))
    return "; ".join(texts)


def region_table(state: GameState, tables: Mapping[str, Table]) -> Table | None:
    """The table of the nearest region around the party that has one."""
    return next((t for _, t in _region(state, tables)), None)


def _region(state: GameState, tables: Mapping[str, Table]) -> list[tuple[str, Table]]:
    chain = state.place_chain(state.scene.location)
    return [(p.id, tables[p.id]) for p in chain if p.id in tables][:1]


MET = "met_encounters"
"""The campaign record's list of book encounters already met, by :func:`row_key` (D-206)."""


def row_key(row: Row) -> str:
    """A short key for a row's text, so a row shared by regions or repeated in two of
    them counts as one book encounter."""
    return hashlib.sha256(row.text.encode()).hexdigest()[:12]


def encounter(
    state: GameState,
    encounters: Mapping[str, Table],
    dice: Dice,
    tables: Mapping[str, Table],
    dark: bool | None = None,
) -> tuple[str, str | None, list[str]]:
    """Where a rolled encounter comes from: ``("table", row, met)`` or ``("made up", None,
    [])``. A book row comes up once a campaign; ``met`` names the rows used now, and a table
    with none left makes one up (D-206). A row for the day or the night alone comes up only
    then, as ``dark`` tells (D-335)."""
    found = _region(state, encounters)
    if not found:
        return MADE_UP, None, []
    _, table = found[0]
    used = set((state.campaign or {}).get(MET, []))
    left = tuple(r for r in table.rows if row_key(r) not in used and fits(r.when, dark))
    if not left:
        return MADE_UP, None, []
    if not table.always:
        (n,) = dice.roll(1, 2, label=BACKGROUND + "encounter source")
        if n == 2:
            return MADE_UP, None, []
    times = 1
    if table.times > 1:
        (times,) = dice.roll(1, table.times, label=BACKGROUND + "encounter table times")
    texts, met = [], []
    for _ in range(min(times, len(left))):  # no row twice, even in one roll
        picked: list[Row] = []
        one = replace(table, rows=left, times=1)
        texts.append(roll_table(one, tables, dice, "encounter table", picked))
        left = tuple(r for r in left if r is not picked[0])
        met.append(row_key(picked[0]))
    return TABLE, "; ".join(texts), met


def fits(when: str, dark: bool | None) -> bool:
    """Whether something for the day or the night alone is there now; always on a clock that
    doesn't tell them apart (D-335)."""
    return not when or dark is None or when == DAY_OR_NIGHT[dark]


def encounter_mark(state: GameState, met: Sequence[str]) -> StateDelta:
    """The record of book encounters met, set on the campaign record as it is now."""
    campaign = state.campaign or {}
    return StateDelta("set", CAMPAIGN_TARGET, "", {**campaign, MET: [*campaign.get(MET, []), *met]})


OWN_ENCOUNTER = (
    "\nThe party meets someone or something now. Make it up, fitted to the place and the hour. "
    "It is not in the scene yet: show it far off or coming closer, never within reach this turn."
)
"""The brief for an encounter code rolled on a walk, when no table row is used (D-335)."""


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


@dataclass(frozen=True)
class Asked:
    """A named table the GM may ask for in a region (D-186)."""

    table: str
    ask: str
    """When to ask for it, for the intent model."""
    on_success: bool = False
    """Rolled only when the turn's action succeeded."""


def asked_here(state: GameState, asks: Mapping[str, Sequence[Asked]]) -> list[Asked]:
    """The tables the GM may ask for where the party is: those of every region around it."""
    return [a for p in state.place_chain(state.scene.location) for a in asks.get(p.id, ())]


def asked_schema(offered: Sequence[Asked]) -> JSON | None:
    """The intent's ``table`` field while any table may be asked for here (D-186)."""
    if not offered:
        return None
    whens = "; ".join(f"{a.table}: {a.ask}" for a in offered)
    return {
        "table": {
            "enum": [a.table for a in offered],
            "description": "Only as GM: a table code rolls for this turn, when the action "
            f"calls for it ({whens}).",
        }
    }


def roll_asked(
    choice: object,
    offered: Sequence[Asked],
    tables: Mapping[str, Table],
    success: bool | None,
    dice: Dice,
) -> tuple[str, int] | None:
    """The asked table's roll and the treasure cards it gives, or ``None`` when no table
    was asked for, it isn't offered here, or it needs a success the action didn't have."""
    asked = next((a for a in offered if a.table == choice), None)
    if asked is None or (asked.on_success and success is not True):
        return None
    rows: list[Row] = []
    text = roll_table(tables[asked.table], tables, dice, asked.table, rows)
    return text, sum(r.treasure for r in rows)
