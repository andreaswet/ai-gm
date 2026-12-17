"""A mission's waypoints taken in order (D-184).

A setting place may say ``path = { after = "<place>", unknown = N }``: the party reaches it
only after it has stood at ``after`` and then at ``N`` places the pack doesn't describe (the
waypoints the patron can't see, made in play). Code keeps each place the party has stood
at, in the order it first got there, in the campaign record's ``trail``, refuses a move that
skips a waypoint, and tells the intent model and narrator what comes next on the path.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from string import Template

from aigm.core import CAMPAIGN_TARGET, GameState, entity_title
from aigm.ruleset import StateDelta

TRAIL = "trail"
"""The campaign record's places the party has stood at, in the order first reached."""


@dataclass(frozen=True)
class Waypoint:
    after: str
    """The waypoint the party must have reached first."""
    unknown: int = 0
    """Places the pack doesn't describe the party must reach after it."""


def trail(state: GameState) -> list[str]:
    """The places reached so far, the party's place (and those around it) too even before
    code saved it."""
    kept = (state.campaign or {}).get(TRAIL)
    kept = [p for p in kept if isinstance(p, str)] if isinstance(kept, list) else []
    return _walk(state, kept, state.scene.location)


def _walk(state: GameState, kept: list[str], *places: str | None) -> list[str]:
    """``kept`` with each of ``places`` added the first time, each after the places around
    it: standing in an area is standing in the place it is inside, too."""
    walked = list(kept)
    for place in places:
        for outer in reversed(state.place_chain(place)):
            if outer.id not in walked:
                walked.append(outer.id)
        if place and place not in walked:
            walked.append(place)
    return walked


def trail_deltas(state: GameState, *passed: str | None) -> list[StateDelta]:
    """The places the party stood at this turn added to the trail, each the first time:
    those it ``passed`` (where the turn began, then where the rules moved it), in order,
    then where it stands now."""
    saved = (state.campaign or {}).get(TRAIL)
    kept = [p for p in saved if isinstance(p, str)] if isinstance(saved, list) else []
    walked = _walk(state, kept, *passed, state.scene.location)
    if walked == kept:
        return []
    return [StateDelta("set", CAMPAIGN_TARGET, "", {**(state.campaign or {}), TRAIL: walked})]


def _found(state: GameState, point: Waypoint, known: Collection[str]) -> int | None:
    """Unknown places reached since ``point.after``, or ``None`` if it isn't reached yet."""
    kept = trail(state)
    if point.after not in kept:
        return None
    since = kept[kept.index(point.after) + 1 :]
    return len({p for p in since if p not in known and p in state.entities})


def path_refusal(
    state: GameState, waypoints: Mapping[str, Waypoint], known: Collection[str], to: str
) -> str | None:
    """Why the party can't move to ``to``: it would skip a waypoint before it (D-184).
    ``known`` holds the pack's place IDs. ``None`` when the way is open."""
    here = {p.id for p in state.place_chain(state.scene.location)}
    for place in state.place_chain(to):
        point = waypoints.get(place.id)
        if point is None or place.id in here or place.id in trail(state):
            continue
        name = entity_title(place.attrs) or place.id
        found = _found(state, point, known)
        if found is None:
            before = state.entities.get(point.after)
            first = entity_title(before.attrs) if before else point.after
            return f"the way to {name} lies past {first} first"
        if found < point.unknown:
            return f"the way to {name} lies through {point.unknown - found} more unknown places"
    return None


def path_brief(
    state: GameState,
    waypoints: Mapping[str, Waypoint],
    known: Collection[str],
    unknown_text: str,
) -> str:
    """For the intent model and the narrator: the next waypoint on a path the party is
    on, if any. ``unknown_text`` is the prompt fragment for unknown waypoints still to come,
    with ``$left`` and ``$place``."""
    lines = []
    kept = trail(state)
    for pid, point in waypoints.items():
        place = state.entities.get(pid)
        if place is None or pid in kept or point.after not in kept:
            continue
        found = _found(state, point, known) or 0
        if point.after not in {p.id for p in state.place_chain(state.scene.location)} and not (
            found and state.scene.location not in known
        ):
            continue  # the party isn't on this stretch of the path now
        name = entity_title(place.attrs) or pid
        if found < point.unknown:
            left = point.unknown - found
            count = f"{left} unknown waypoint{'s' if left > 1 else ''}"
            lines.append(Template(unknown_text).safe_substitute(left=count, place=name))
        else:
            lines.append(f"Mission path: the next waypoint is {name}.")
    return "".join("\n" + line for line in lines)
