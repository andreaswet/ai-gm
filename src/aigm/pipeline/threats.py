"""A place's growing threat, kept by code (D-160, issue #686).

A setting place may carry a threat: a danger that grows while the party lingers there, such
as guards closing in on a mission site. While the party is at or inside that place, code
keeps a counter from 1 to 6. It rises by one on each turn that takes a stretch of game
time or more (a search, a rest, a roll that costs time), the ruleset's second clock unit,
or whose roll failed; by two when the roll came out at its worst (D-187): the ruleset's
``setback``. A turn's rise is the larger of the two, never both.
At 6 the threat strikes: the narrator is told so this turn, and the counter goes back to 1.
It never strikes without a turn at 5 first, where the narrator shows a sign of it (D-196).
The narrator sees the level every turn and only tells it; the player sees a short line.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from aigm.core import CAMPAIGN_TARGET, GameState
from aigm.core.names import entity_title
from aigm.ruleset import ClockUnit, StateDelta

THREATS = "threats"
"""The campaign record's counters, by place ID."""
TOP = 6


@dataclass(frozen=True)
class Threat:
    text: str
    """What the danger is, for the narrator."""
    strikes: str
    """What happens when it strikes."""


def threat_place(state: GameState, threats: Mapping[str, Threat]) -> str | None:
    """The innermost place around the party that has a threat, if any."""
    return next((p.id for p in state.place_chain(state.scene.location) if p.id in threats), None)


def level(state: GameState, place: str) -> int:
    value = ((state.campaign or {}).get(THREATS) or {}).get(place)
    return value if type(value) is int and 1 <= value <= TOP else 1


def threat_deltas(
    before: GameState,
    after: GameState,
    threats: Mapping[str, Threat],
    units: Sequence[ClockUnit],
    setback: object = None,
) -> tuple[list[StateDelta], str]:
    """This turn's change to the counter, and the narrator's line. ``setback`` is the
    resolution's (D-187): 1 for a failed roll, 2 for its worst result."""
    place = threat_place(after, threats)
    if place is None:
        return [], ""
    now = level(after, place)
    step = units[1].size if len(units) > 1 else None
    rise = 1 if step is not None and after.clock - before.clock >= step else 0
    was = now
    now += max(rise, setback if setback in (1, 2) else 0)
    if now >= TOP and was < TOP - 1:
        now = TOP - 1  # a sign before a strike (D-196): never past the last step unseen
    threat, name = threats[place], entity_title(after.entities[place].attrs) or place
    if now >= TOP:
        line = f"Threat at {name}: {threat.text} It strikes now: {threat.strikes}"
        now = 1
    else:
        line = f"Threat at {name}: {threat.text} Level {now} of {TOP}; it strikes at {TOP}."
        if now == TOP - 1:
            line += (
                " It is one step away: show a sign of it this turn, plain enough that the "
                "player can act on it. It does not strike yet."
            )
    deltas = []
    if now != level(after, place) or place not in ((after.campaign or {}).get(THREATS) or {}):
        counters = {**((after.campaign or {}).get(THREATS) or {}), place: now}
        record = {**(after.campaign or {}), THREATS: counters}
        deltas.append(StateDelta("set", CAMPAIGN_TARGET, "", record))
    return deltas, "\n" + line


def threat_line(state: GameState, threats: Mapping[str, Threat]) -> str | None:
    """The player's short line on the play screen."""
    place = threat_place(state, threats)
    if place is None:
        return None
    return f"Danger here: {level(state, place)} of {TOP}"
