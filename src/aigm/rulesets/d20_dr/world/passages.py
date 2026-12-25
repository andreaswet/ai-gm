"""Sailing between turns: the way round land, and what the narrator hears of it (D-238).

The ruleset knows how fast a ship goes and what happens on the way (:class:`aigm.ruleset.
Sails`); this module knows where things lie on the setting's charts. No model is called.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from string import Template

from aigm.core import Event, GameState
from aigm.core.hexes import distance as hexes_between
from aigm.core.terrain import Point, Terrain
from aigm.core.worldmap import Atlas, WorldMap
from aigm.pipeline.charts import locate, named_place, vague
from aigm.ruleset import (
    JSON,
    Action,
    Helm,
    Ruleset,
    Sails,
)
from aigm.rulesets.d20_dr.offers import (
    Pursuers,
)

HARBOUR = 50
"""How far from a place, in the map's unit, a ship may still lie at it: the pack's spot for a
large island is its middle."""


def helm_of(ruleset: Ruleset, state: GameState, atlas: Atlas | None) -> Helm | None:
    """The party's own ship, when the rules let it sail freely and the setting has a chart."""
    if atlas is None or not isinstance(ruleset, Sails):
        return None
    if not any(world.terrain for world in atlas.maps.values()):
        return None
    return ruleset.helm(state.to_json())


def ship_weather(ruleset: Ruleset, state: GameState, atlas: Atlas | None, seed: int) -> str:
    """The day's weather where the party has a ship on a chart, which comes before the
    land's (D-285); else empty."""
    if isinstance(ruleset, Sails) and helm_of(ruleset, state, atlas):
        return ruleset.weather(state.to_json(), seed)
    return ""


def berth(state: GameState, atlas: Atlas, place_id: str) -> tuple[WorldMap, Point] | None:
    """Where a ship lies when it is at a place: the water nearest to it on the chart. A
    place's exact spot is its pack position on the map picture, else the middle of its hex."""
    found = locate(state, atlas, place_id, known=True)
    if found is None or found[0].terrain is None:
        return None
    world, at = found
    spot = world.point(at)
    position = state.entities[place_id].attrs.get("position")
    if isinstance(position, dict) and place_id in world.places:
        exact = world.percent_point(float(position["x"]), float(position["y"]))
        if hexes_between(world.hex_at(exact), at) <= 1:  # else it lies on another picture
            spot = exact
    assert world.terrain is not None
    water = world.terrain.berth(spot, round(HARBOUR * world.terrain.unit))
    return (world, water) if water is not None else None


def ship_spot(state: GameState, atlas: Atlas, helm: Helm) -> tuple[WorldMap, Point] | None:
    """Where the ship is: its own point at sea, or the berth of the place it lies at."""
    if helm.point is None:
        for place in state.place_chain(helm.port):
            if (found := berth(state, atlas, place.id)) is not None:
                return found
        return None
    found = locate(state, atlas, helm.ship)
    return (found[0], helm.point) if found is not None and found[0].terrain else None


def course(
    state: GameState, atlas: Atlas, helm: Helm, to: str | None, points: Sequence[Point] = ()
) -> JSON | None:
    """A new course from where the ship is, by way of ``points``, to the place ``to``; or to
    the last point, when ``to`` is ``None``. ``None`` when there is no way by water."""
    start = ship_spot(state, atlas, helm)
    if start is None:
        return None
    world, here = start
    sea = world.terrain
    assert sea is not None
    stops = [water for p in points if (water := sea.berth(p, 3 * sea.cell)) is not None]
    if len(stops) != len(points):
        return None
    if to is not None:
        there = berth(state, atlas, to)
        if there is None or there[0].id != world.id:
            return None
        stops.append(there[1])
    way = _way(sea, here, stops)
    if way is None or len(way) < 2:
        return None
    unit = [world.unit, sea.unit]
    return {"map": world.id, "way": [list(p) for p in way], "to": to, "unit": unit, "done": 0}


def chase(state: GameState, atlas: Atlas, helm: Helm, ship: str) -> JSON | None:
    """The course that closes in on a ship in sight, or ``None`` when it isn't."""
    start = ship_spot(state, atlas, helm)
    if start is None or start[0].terrain is None or ship not in {s.id for s in helm.sights}:
        return None
    unit = [start[0].unit, start[0].terrain.unit]
    way = [list(start[1])]
    return {"map": start[0].id, "way": way, "to": None, "unit": unit, "done": 0, "chase": ship}


def _way(sea: Terrain, here: Point, stops: Sequence[Point]) -> list[Point] | None:
    # A ship stopped a hair off a line along the shore starts from the water beside it.
    water = sea.berth(here, 2 * sea.cell)
    if water is None:
        return None
    way = [here] if here == water else [here, water]
    for stop in stops:
        leg = sea.path(way[-1], stop)
        if leg is None:
            return None
        way += leg[1:]
    return way


def with_way(routed: Action, state: GameState, atlas: Atlas | None, ruleset: Ruleset) -> Action:
    """``routed`` (:func:`aigm.pipeline.charts.with_route`), and for the party aboard its own
    ship on a map with a chart, the course to the place as the route's ``course`` (``None``
    when no ship gets there)."""
    if atlas is None or "course" in (routed.route or {}):
        return routed
    to = routed.params.get("to")
    place = named_place(state, to) if isinstance(to, str) else None
    if place is None or vague(state, place) or berth(state, atlas, place) is None:
        return routed
    helm = helm_of(ruleset, state, atlas)
    if helm is None or helm.refusal or ship_spot(state, atlas, helm) is None:
        return routed
    route = {"to": place, **(routed.route or {}), "course": course(state, atlas, helm, place)}
    return replace(routed, route=route)


def with_waters(action: Action, state: GameState, atlas: Atlas | None, ruleset: Ruleset) -> Action:
    """``action`` with the chart round the party's own ship, when it is aimed at another place,
    such as an enemy ship, and no fight is on (D-252), or when a ship that hunts the party lies
    alongside, since running from it can end in a fight (D-298)."""
    if state.fight is not None or atlas is None:
        return action
    target = state.entities.get(str(action.params.get("target")))
    hunted = isinstance(ruleset, Pursuers) and ruleset.pursuers(state.to_json())
    if not hunted and (target is None or target.kind != "place"):
        return action
    helm = helm_of(ruleset, state, atlas)
    spot = ship_spot(state, atlas, helm) if helm is not None else None
    if spot is None:
        return action
    world, here = spot
    assert world.terrain is not None  # see `ship_spot`
    return replace(action, waters=world.terrain.around(here, 2))


def passage_lines(event: Event | None) -> list[str]:
    """What was sailed after a turn, in plain lines for the narrator, oldest first."""
    lines = []
    sailed = event.sailed if event is not None else []
    for leg in sailed:
        details = leg.resolution.details
        notes = [*details.get("notes", [])]
        if met := details.get("met"):  # the player isn't told what it is (D-246)
            notes.append(f"What is met: {met}")
        if leg is sailed[-1] and (sky := details.get("weather")):
            notes.append(f"The weather now: {sky}.")
        lines.append(" ".join([f"{leg.resolution.summary}.", *notes]))
    return lines


def passages_brief(last: Event | None, template: str) -> str:
    """The narrator's lines for what was sailed since the last turn; nothing when nothing."""
    if last is None or not last.sailed:
        return ""
    lines = "\n".join(f"- {line}" for line in passage_lines(last))
    return "\n\n" + Template(template.strip()).safe_substitute(lines=lines)
