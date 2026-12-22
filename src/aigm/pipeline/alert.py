"""How much a place is on guard after noise, kept by code (D-220).

A failed sneaking roll (the ruleset's ``noise``: 1, or 2 at its worst) and a fight that
begins at a place raise its alert, up to :data:`TOP`. Each day without a rise lowers it by
one. On guard (2 or more), nobody there is caught by a surprise attack from the party; at
the top, foes who start a fight there strike first by surprise. The narrator sees the
level and only tells it. Kept on the place entity, so it stays when the party leaves.
"""

from __future__ import annotations

from collections.abc import Sequence

from aigm.core import GameState
from aigm.core.names import entity_title
from aigm.ruleset import ClockUnit, StateDelta

ALERT = "alert"
"""``{"level": 1 to TOP, "day": the day of its last rise}`` on a place."""
TOP = 3
GUARDED = 2
"""From this level no one at the place is caught by the party's surprise attack."""
WORDS = {1: "uneasy", 2: "on guard", 3: "on full alert"}


def _day(clock: int, units: Sequence[ClockUnit]) -> int:
    return clock // units[-1].size if units else 0


def level(state: GameState, units: Sequence[ClockUnit]) -> int:
    """The alert at the party's place today, after a day's fall for each quiet day."""
    place = state.entities.get(state.scene.location or "")
    value = place.attrs.get(ALERT) if place is not None else None
    if not isinstance(value, dict) or type(value.get("level")) is not int:
        return 0
    quiet = _day(state.clock, units) - (value.get("day") if type(value.get("day")) is int else 0)
    return max(0, min(TOP, value["level"]) - max(0, quiet))


def alert_deltas(
    after: GameState, units: Sequence[ClockUnit], noise: object, fight_began: bool
) -> tuple[list[StateDelta], str]:
    """This turn's rise at the party's place, and the narrator's line while it is above 0.
    ``noise`` is the ruleset's (1 or 2); a fight beginning here this turn adds 1, even one
    that ended the same turn."""
    place = after.scene.location
    if place not in after.entities or after.entities[place].kind != "place":
        return [], ""
    rise = (noise if noise in (1, 2) else 0) + (1 if fight_began else 0)
    now = min(TOP, level(after, units) + rise)
    deltas = []
    if rise:
        value = {"level": now, "day": _day(after.clock, units)}
        deltas.append(StateDelta("set", place, ALERT, value))
    if not now:
        return deltas, ""
    name = entity_title(after.entities[place].attrs) or place
    line = f"\nAlert at {name}: {WORDS[now]} ({now} of {TOP}) after noise here."
    if now >= GUARDED:
        line += " No one here is caught by surprise."
    if now >= TOP:
        line += " Foes here who start a fight strike first."
    return deltas, line


def guarded_surprise(
    state: GameState,
    units: Sequence[ClockUnit],
    surprise: tuple[str, ...],
    foes: Sequence[str],
    pcs: Sequence[str],
) -> tuple[str, ...]:
    """The surprise as the place's alert allows (D-220): on guard, the party catches no one
    unaware; at the top, foes who begin a fight here strike first."""
    if state.fight:
        return surprise
    now = level(state, units)
    if now >= GUARDED and any(e in pcs for e in surprise):
        surprise = ()
    if now >= TOP and not surprise and foes:
        surprise = tuple(foes)
    return surprise
