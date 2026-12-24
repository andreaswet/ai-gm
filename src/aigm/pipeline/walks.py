"""Walks between the places of a region take time (D-335).

A place whose map is to scale says how many miles the picture shows (``size_miles``). Code
measures the walk between two places on that map, and the ruleset says how long it takes."""

from __future__ import annotations

import math
from string import Template

from aigm.core import CLOCK_TARGET, GameState
from aigm.core.clock import clock_label, hour_words, span
from aigm.ruleset import ClockUnit, Ruleset, StateDelta, Walks

SIZE_MILES = "size_miles"
"""How many miles a place's map shows across and down."""
BY_BOAT = "by_boat"
"""On a place nobody can walk to, such as a reef."""


def walk_miles(state: GameState, start: str | None, to: str | None) -> float | None:
    """How far it is between two places on the map of the nearest place around both, or
    ``None`` when that map isn't to scale or one of them isn't on it."""
    one, other = (list(state.place_chain(p)) for p in (start, to))
    ids = [p.id for p in other]
    common = next((p for p in one if p.id in ids), None)
    size = common.attrs.get(SIZE_MILES) if common is not None else None
    if common is None or not isinstance(size, list):
        return None
    ends = [chain[: [p.id for p in chain].index(common.id)] for chain in (one, other)]
    spots = [chain[-1].attrs.get("position") if chain else None for chain in ends]
    if not all(isinstance(s, dict) for s in spots) or ends[0][-1].id == ends[1][-1].id:
        return None
    if any(place.attrs.get(BY_BOAT) is True for chain in ends for place in chain):
        return None
    across, down = ((spots[0][k] - spots[1][k]) / 100 * n for k, n in zip("xy", size, strict=True))
    return math.hypot(across, down)


def walk_time(ruleset: Ruleset, state: GameState, start: str | None, to: str | None) -> int:
    """How long that walk takes on the clock; 0 when code can't tell."""
    if not isinstance(ruleset, Walks) or (miles := walk_miles(state, start, to)) is None:
        return 0
    return ruleset.walk_time(miles)


def on_foot(ticks: int, units: tuple[ClockUnit, ...]) -> str:
    """The walk in the player's words, such as "2 hours on foot"; empty for none."""
    return f"{span(ticks, units)} on foot" if ticks else ""


def walk_brief(guide: str, name: str, ticks: int, clock: int, units: tuple[ClockUnit, ...]) -> str:
    """For the narrator, before it tells the way to ``name``."""
    then = clock + ticks
    hour = hour_words(then, units) or clock_label(then, units)
    slots = {"place": name, "time": on_foot(ticks, units), "hour": hour}
    return "\n" + Template(guide).safe_substitute(slots)


def walk_deltas(ticks: int) -> list[StateDelta]:
    return [StateDelta("add", CLOCK_TARGET, "", ticks)] if ticks else []
