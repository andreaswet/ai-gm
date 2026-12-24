"""The rooms of a site and the ways between them (D-339).

A setting place may list ``ways``: two of its rooms (or itself, for the outside) and how they
join. Then the party gets from room to room only along them, through rooms it has found. A way
may lie ``after`` a task: until that is done, or the party has come from its far end, nobody
is told of it and it is shut. The trail (D-184) keeps which rooms were found."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from aigm.core import GameState, entity_title
from aigm.pipeline.paths import trail
from aigm.pipeline.tasks import TASKS


@dataclass(frozen=True)
class Way:
    ends: tuple[str, str]
    """Two rooms, or a room and the site itself for the outside."""
    by: str
    """How they join, such as "a double staircase"."""
    after: str | None = None
    """The task that finds or opens it from the first of its ends, at one of the site's
    places."""


Sites = Mapping[str, Sequence[Way]]
"""Each site's ways, by the site's place ID."""


def rooms(ways: Sequence[Way]) -> list[str]:
    """Every end of a site's ways once, in the pack's order."""
    return list(dict.fromkeys(end for way in ways for end in way.ends))


def known_ways(state: GameState, site: str, ways: Sequence[Way]) -> list[Way]:
    """The ways that aren't behind a task of the site still to be done. Seen from its far
    end, a way hides nothing."""
    done = {
        t.get("id")
        for place in state.entities.values()
        for t in place.attrs.get(TASKS) or ()
        if isinstance(t, dict) and t.get("status") == "done" and _within(state, place.id, site)
    }
    kept = trail(state)
    return [w for w in ways if w.after is None or w.after in done or w.ends[1] in kept]


def _within(state: GameState, place: str | None, site: str) -> bool:
    return any(p.id == site for p in state.place_chain(place))


def _room(state: GameState, site: str, ways: Sequence[Way], place: str | None) -> str:
    """The room of ``site`` that ``place`` is, or is in; the site itself outside them all."""
    named = rooms(ways)
    return next((p.id for p in state.place_chain(place) if p.id in named), site)


def leads(ways: Sequence[Way], room: str) -> list[tuple[Way, str]]:
    """The ways out of a room, each with the room at its other end."""
    return [(w, w.ends[1 - w.ends.index(room)]) for w in ways if room in w.ends]


def without_unknown_rooms(state: GameState, sites: Sites) -> GameState:
    """``state`` for the intent model and the narrator: without each room the party hasn't
    found and no way it knows leads to, and without the places in one."""
    kept, unknown = trail(state), set[str]()
    for site, ways in sites.items():
        known = {site, *(room for room in rooms(ways) if room in kept)}
        known |= {end for w in known_ways(state, site, ways) if known & {*w.ends} for end in w.ends}
        unknown |= {
            eid
            for eid, e in state.entities.items()
            if e.kind == "place" and _room(state, site, ways, eid) not in known
        }
    if not unknown:
        return state
    return replace(state, entities={k: e for k, e in state.entities.items() if k not in unknown})


def wall_refusal(before: GameState, now: GameState, sites: Sites, to: str) -> str | None:
    """Why the party can't get to ``to`` this turn: no way it knows leads there through rooms
    it has found. ``before`` is the state as the turn began; ``now`` holds the tasks done
    since, so a way found this turn is open at once."""
    if to not in now.entities or to == before.scene.location:
        return None
    told = without_unknown_rooms(now, sites).entities
    for site, ways in sites.items():
        start = _room(before, site, ways, before.scene.location)
        goal = _room(now, site, ways, to)
        if goal == site != to and _within(now, to, site):  # in the site, but in no room of it
            return "no way they have found leads there from here"
        if start == goal:
            continue
        found, open_ways = {site, start, *trail(before)}, known_ways(now, site, ways)
        reached, edge = {start}, [start]
        while edge:
            for _, room in leads(open_ways, edge.pop()):
                if room not in reached:
                    reached.add(room)
                    if room in found:
                        edge.append(room)
        if goal not in reached:
            name = entity_title(now.entities[goal].attrs) or goal
            where = f"out of {name}" if goal == site else f"to {name}" if goal in told else "there"
            return f"no way they have found leads {where} from here"
    return None


def new_room(state: GameState, sites: Sites, to: str) -> bool:
    """Whether ``to`` is, or is in, a site's room the party has never stood in."""
    return any(
        (room := _room(state, site, ways, to)) != site and room not in trail(state)
        for site, ways in sites.items()
    )


def ways_brief(state: GameState, sites: Sites, guide: str) -> str:
    """For the intent model and the narrator: the ways out of the party's room, after
    ``guide``."""
    lines = []
    found = trail(state)
    for site, ways in sites.items():
        here = _room(state, site, ways, state.scene.location)
        if here == site and not _within(state, state.scene.location, site):
            continue
        for way, room in leads(known_ways(state, site, ways), here):
            name = entity_title(state.entities[room].attrs) or room
            place = "outside" if room == site else f"{name} ({room})"
            new = "" if room in found or room == site else ", not seen yet"
            lines.append(f"- {way.by}: to {place}{new}")
    return f"\n{guide}\n" + "\n".join(lines) if lines else ""


def site_of(state: GameState, sites: Sites) -> str | None:
    """The site the party stands in a room of, if any."""
    here = state.scene.location
    return next((s for s, ways in sites.items() if _room(state, s, ways, here) != s), None)


@dataclass(frozen=True)
class Room:
    """One room of a site the party has stood in, as its plan on the Map tab shows it."""

    id: str
    name: str
    description: str
    x: float
    y: float
    here: bool
    ways: tuple[tuple[str, str | None, str], ...]
    """The ways on that are known: what each is, and the room there, if the party has stood
    in it, by ID and name. "outside" has no ID, and a room still to be entered no name."""


@dataclass(frozen=True)
class RoomPlan:
    rooms: tuple[Room, ...]
    lines: tuple[tuple[float, float, float, float], ...]
    """The ways between two of them, from ``x``, ``y`` to ``x``, ``y``."""
    stubs: tuple[tuple[float, float, float, float], ...]
    """The start of each way to a room still to be entered."""


STUB = 0.75
"""How much of a way to an unknown room the plan shows: enough to see past the room's box."""


def room_plan(state: GameState, site: str, ways: Sequence[Way]) -> RoomPlan:
    """What the player knows of a site: nothing about a room they haven't stood in but that
    a way leads on, and nothing about a way still to be found."""
    kept, known = trail(state), known_ways(state, site, ways)
    found = [room for room in rooms(ways) if room != site and room in kept]
    at = _room(state, site, ways, state.scene.location)
    spots = {r: state.entities[r].attrs["position"] for r in rooms(ways) if r != site}
    names = {r: entity_title(state.entities[r].attrs) or r for r in found}

    def way_on(way: Way, room: str) -> tuple[str, str | None, str]:
        if room == site:
            return way.by, None, "outside"
        return way.by, room if room in names else None, names.get(room, "")

    lines, stubs = [], []
    for way in known:
        a, b = way.ends if way.ends[0] in names else way.ends[::-1]
        if a not in names or b == site:
            continue
        (x, y), (to_x, to_y) = ((spots[r]["x"], spots[r]["y"]) for r in (a, b))
        if b in names:
            lines.append((x, y, to_x, to_y))
        else:
            stubs.append((x, y, x + (to_x - x) * STUB, y + (to_y - y) * STUB))
    return RoomPlan(
        tuple(
            Room(
                room,
                names[room],
                state.entities[room].place_description or "",
                spots[room]["x"],
                spots[room]["y"],
                room == at,
                tuple(way_on(way, to) for way, to in leads(known, room)),
            )
            for room in found
        ),
        tuple(lines),
        tuple(stubs),
    )
