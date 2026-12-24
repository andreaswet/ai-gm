"""How hard the hidden plot pushes: full, gentle or off, as the player set it (D-277, #995).

Plans run on days of their own. Those days fall behind the game clock by one in every two
while the plot is gentle, and by every one while it is off, so a changed setting goes on
from where the plan stood. Nothing is dropped or moved in the plans themselves.
"""

from __future__ import annotations

from aigm.core import CAMPAIGN_TARGET, GameState
from aigm.ruleset import JSON, StateDelta

PLOT = "plot"
"""The campaign record's key: the pace, the half days held back, and the day last counted.
Missing until the player first changes the pace."""
FULL, GENTLE, OFF = "full", "gentle", "off"
PACES = {
    FULL: ("Full", "The plot moves on and gives you a push."),
    GENTLE: ("Gentle", "Half the speed, and fewer pushes."),
    OFF: ("Off", "The plot waits until you turn it on."),
}
"""Each pace's name and what it does, for the player."""
_HELD = {FULL: 0, GENTLE: 1, OFF: 2}
"""Half days the plans lose for each day on the clock."""


def _record(state: GameState) -> JSON:
    record = (state.campaign or {}).get(PLOT)
    return record if isinstance(record, dict) else {}


def pace(state: GameState) -> str:
    kept = _record(state).get("pace")
    return kept if kept in PACES else FULL


def held_days(state: GameState) -> int:
    """How many days the plans have fallen behind the clock."""
    return _record(state).get("held", 0) // 2


def _counted(state: GameState, day: int) -> JSON:
    record = _record(state)
    passed = max(0, day - record.get("day", day))
    return {
        "pace": pace(state),
        "held": record.get("held", 0) + passed * _HELD[pace(state)],
        "day": day,
    }


def _set(state: GameState, record: JSON) -> list[StateDelta]:
    if record == _record(state):
        return []
    return [StateDelta("set", CAMPAIGN_TARGET, "", {**(state.campaign or {}), PLOT: record})]


def pace_upkeep(state: GameState, day: int) -> list[StateDelta]:
    """The days that passed on the clock, counted before the plans move."""
    return _set(state, _counted(state, day)) if _record(state) else []


def set_pace(state: GameState, chosen: str, day: int) -> list[StateDelta]:
    """The player's choice, from today on. Raises ``ValueError`` for an unknown pace."""
    if chosen not in PACES:
        raise ValueError("Choose full, gentle or off.")
    return _set(state, {**_counted(state, day), "pace": chosen}) if chosen != pace(state) else []
