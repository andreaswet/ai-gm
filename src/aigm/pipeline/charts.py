"""What the setting's map tells the game master, worked out by code (D-217).

Code finds the party on the setting's world maps through the place it stands in, and
hands the narrator a few lines: where the party is, the places near it with the heading and
the way there, and any place on the map the player named this turn. An action bound
``to`` a place on the map carries the way there as :attr:`Action.route`, so a ruleset
takes a voyage's or journey's length from code instead of the model (golden rule 7).
"""

from __future__ import annotations

import re
from dataclasses import replace
from string import Template

from aigm.core import GameState, entity_title
from aigm.core.hexes import Hex, distance
from aigm.core.mapmaker import COAST
from aigm.core.worldmap import Atlas, WorldMap, heading
from aigm.ruleset import JSON, Action

AT = "at"
"""A made place's spot on a world map: ``{"map": map ID, "hex": [column, row]}`` (D-217).
A ship at sea on a map with a chart has a ``point`` on it instead of a hex (D-238)."""
LEAD, VAGUE, EXACT = "lead", "vague", "exact"
"""A made place's lead: a vague rumor names only an area, an exact lead the place (D-217)."""
AREA = "lead_area"
"""A vague lead's soft circle: ``{"hex": [column, row], "radius": hexes}``, its centre off
the true spot, so the circle never gives the spot away."""
NEAR_NAME = "lead_near"
"""The area a vague lead names, as the teller put it."""
UNHEARD = "unheard"
"""Set by code on a place the prep step made, until the party hears of it (D-303)."""
NEAR = 8
"""How many hexes away a place still counts as near."""
MAX_LINES = 8
"""The most places the brief lists."""


def vague(state: GameState, place_id: str) -> bool:
    """Whether the party knows only the area a place lies in (D-217)."""
    entity = state.entities.get(place_id)
    return entity is not None and entity.attrs.get(LEAD) == VAGUE


def unheard(state: GameState, place_id: str) -> bool:
    """Whether the party has yet to hear of a place prepared for them (D-303, D-345)."""
    entity = state.entities.get(place_id)
    return entity is not None and entity.attrs.get(UNHEARD) is True


def locate(
    state: GameState, atlas: Atlas, place_id: str, *, known: bool = False
) -> tuple[WorldMap, Hex] | None:
    """Where a place stands: on a pack map, or where code put a place made in play. With
    ``known``, as far as the party knows: a vague lead's area centre, not its spot."""
    if (found := atlas.where(place_id)) is not None:
        return found
    entity = state.entities.get(place_id)
    at = entity.attrs.get(AT) if entity is not None else None
    if known and entity is not None and vague(state, place_id):
        area = entity.attrs.get(AREA)
        at = {**at, "hex": area.get("hex")} if isinstance(area, dict) and at else None
    if isinstance(at, dict) and (world := atlas.maps.get(str(at.get("map")))) is not None:
        if at.get("point") and world.terrain is not None:
            port = state.entities.get(str(entity.attrs.get("inside"))) if entity else None
            if port is not None and port.scale == "location":
                return None  # the story brought the ship into port: it lies there now
            return world, world.hex_at((at["point"][0], at["point"][1]))
        spot = at.get("hex")
        whole = isinstance(spot, list) and len(spot) == 2
        if whole and all(type(n) is int for n in spot) and world.inside((spot[0], spot[1])):
            return world, (spot[0], spot[1])
    return None


def places_on(
    state: GameState, atlas: Atlas, world: WorldMap, *, known: bool = False
) -> dict[str, Hex]:
    """The game's places on one map: the pack's and those made in play (with ``known``, as
    far as the party knows, see :func:`locate`)."""
    out = {pid: h for pid, h in world.places.items() if pid in state.entities}
    for entity in state.entities.values():
        if entity.kind == "place" and entity.id not in out:
            found = locate(state, atlas, entity.id, known=known)
            if found is not None and found[0].id == world.id:
                out[entity.id] = found[1]
    return out


def here_on_map(state: GameState, atlas: Atlas) -> tuple[WorldMap, Hex, str] | None:
    """The map, hex and place the party is at: the most specific place of the scene's
    chain that stands on a map. A region's hex only marks where its name goes, so a party
    out in a region, such as a ship at sea on a voyage, has no known spot."""
    for place in state.place_chain(state.scene.location):
        if place.scale == "region":
            return None
        if (found := locate(state, atlas, place.id)) is not None:
            return found[0], found[1], place.id
    return None


def spot_names(state: GameState, atlas: Atlas | None) -> set[str]:
    """What the party's spot is called where a kind of fight map may fit (D-245): the IDs and
    types of the places it is in, the land there, and ``coast``."""
    chain = state.place_chain(state.scene.location)
    names = {p.id for p in chain} | {str(p.attrs["type"]) for p in chain if p.attrs.get("type")}
    here = here_on_map(state, atlas) if atlas is not None else None
    if here is not None and "point" not in (state.entities[here[2]].attrs.get(AT) or {}):
        world, at, _ = here
        land = world.land(at)
        names |= {land.type} if land else set()
        names |= {COAST} if world.is_coast(at) else set()
    return names


def _leg(world: WorldMap, start: Hex, end: Hex, *, by_water: bool) -> JSON | None:
    route = world.route(start, end, by_water=by_water)
    if route is None:
        return None
    return {
        "hexes": len(route.hexes) - 1,
        "length": route.length,
        "heading": heading(start, end),
        "passes": list(route.passes),
    }


def route_to(state: GameState, atlas: Atlas, place_id: str) -> JSON | None:
    """The way from the party to a place on the map, by water and by land, or ``None``
    when the party or the place is on no map. Between two maps only lengths are known.
    A vague lead's way goes to the nearest point of its circle that can be reached,
    starting from the middle."""
    here, there = here_on_map(state, atlas), locate(state, atlas, place_id, known=True)
    if here is None or there is None or here[2] == place_id:
        return None
    (world, start, _), (other, middle) = here, there
    ends = [middle]
    area = state.entities[place_id].attrs.get(AREA) if vague(state, place_id) else None
    if isinstance(area, dict) and type(area.get("radius")) is int:
        r = area["radius"]
        ends = sorted(
            (
                (c, w)
                for c in range(middle[0] - r, middle[0] + r + 1)
                for w in range(middle[1] - r, middle[1] + r + 1)
                if other.inside((c, w)) and distance(middle, (c, w)) < r
            ),
            key=lambda h: (distance(middle, h), h),
        )
    for end in ends:
        out: JSON = {"to": place_id, "unit": world.unit, "hex_size": world.hex_size}
        for mode, by_water in (("water", True), ("land", False)):
            if world.id == other.id:
                out[mode] = _leg(world, start, end, by_water=by_water)
            elif length := atlas.travel_between(here[:2], (other, end), by_water=by_water):
                hexes = round(length / world.hex_size)
                out[mode] = {"hexes": hexes, "length": length, "heading": None, "passes": []}
            else:
                out[mode] = None
        if out["water"] or out["land"]:
            return out
    return None


def named_place(state: GameState, name: str) -> str | None:
    """The place with this ID or name, if the game holds one."""
    key = name.strip().casefold()
    for entity in state.entities.values():
        if entity.kind == "place" and key in (
            entity.id.casefold(),
            _title(state, entity.id).casefold(),
        ):
            return entity.id
    return None


def with_route(action: Action, state: GameState, atlas: Atlas | None) -> Action | None:
    """``action`` with the way to the place its ``to`` names, when both ends are on a map;
    ``None`` when it heads for a vague lead from the place nearest it, where the spot is
    found by searching in the story, not by a trip (D-217)."""
    to = action.params.get("to")
    if action.route is not None:
        return action  # a pressed or replayed action keeps the way it was given
    if atlas is None or not isinstance(to, str) or (place := named_place(state, to)) is None:
        return action
    route = route_to(state, atlas, place)
    if vague(state, place):  # only the area is known: the party goes there, not to the spot
        here = {p.id for p in state.place_chain(state.scene.location)}
        modes = [m for m in ("water", "land") if route and route.get(m)]
        for landing in _landings(state, atlas, place):
            if landing in here:
                return None  # already there: finding the spot is a search in the story
            way = route_to(state, atlas, landing)
            if way and modes and all(way.get(m) for m in modes):  # reached as the area is
                return replace(action, params={**action.params, "to": landing}, route=way)
        return action
    return replace(action, route=route) if route is not None else action


LANDING = 4
"""How far from a vague lead's middle a known place may be to put in at, in hexes."""


def _landings(state: GameState, atlas: Atlas, place_id: str) -> list[str]:
    """Where the party may go for a vague lead, nearest first: the known places on the map
    near the middle of its circle, so the party keeps a spot on the map and the true spot
    stays unfound."""
    found = locate(state, atlas, place_id, known=True)
    if found is None:
        return []
    world, middle = found
    near = sorted(
        (distance(middle, h), pid)
        for pid, h in places_on(state, atlas, world, known=True).items()
        if pid != place_id
        and not vague(state, pid)
        and not unheard(state, pid)
        and (e := state.entities.get(pid)) is not None
        and e.scale != "region"
        and distance(middle, h) <= LANDING
    )
    return [pid for _, pid in near]


def _title(state: GameState, place_id: str) -> str:
    entity = state.entities.get(place_id)
    return (entity_title(entity.attrs) if entity else None) or place_id


def _way(state: GameState, route: JSON, unit: str) -> str | None:
    parts = []
    for mode, words in (("water", "by sea"), ("land", "overland")):
        leg = route.get(mode)
        if not leg:
            continue
        text = f"{leg['length']:g} {unit} {words} ({leg['hexes']} hexes)"
        if leg["passes"]:
            text += ", passing " + ", ".join(leg["passes"])
        parts.append(text)
    if not parts:
        return None
    leg = route.get("water") or route.get("land")
    toward = f"{leg['heading']}, " if leg and leg.get("heading") else ""
    pid = route["to"]
    if vague(state, pid):  # only the area is known: the way goes to its middle
        near = state.entities[pid].attrs.get(NEAR_NAME) or "its area"
        toward = f"somewhere around {near}, {toward}"
    return f"- {_title(state, pid)}: {toward}" + "; or ".join(parts) + "."


def map_brief(state: GameState, atlas: Atlas | None, guide: str, said: str = "") -> str:
    """The narrator's map lines after ``guide``, the map prompt, or nothing when the party
    is on no map (D-217)."""
    if atlas is None or (here := here_on_map(state, atlas)) is None:
        return ""
    world, at, place_id = here
    chain = {p.id for p in state.place_chain(state.scene.location)}
    land = world.land(at)
    if "point" in (state.entities[place_id].attrs.get(AT) or {}):
        where = ["at sea" if world.is_water(at) else "at sea, close to land"]
    else:
        where = [land.type] if land else []
    if "at sea" not in where[:1] and world.is_coast(at):
        where.append("on the coast")
    where += [f.name for f in world.features_at(at)]
    text = Template(guide.strip()).safe_substitute(
        place=_title(state, place_id),
        map=world.name,
        where=f" ({', '.join(where)})" if where else "",
    )
    lines = [text]
    spots = places_on(state, atlas, world, known=True)
    near = [
        pid
        for pid, _ in sorted(
            ((p, distance(at, h)) for p, h in spots.items() if distance(at, h) <= NEAR),
            key=lambda pd: (pd[1], pd[0]),
        )
        if pid not in chain
    ]
    asked = _asked_about(state, atlas, said, chain)  # first, so the limit never drops them
    listed = 0
    for pid in dict.fromkeys([*asked, *near]):
        if pid not in state.entities or listed >= MAX_LINES:
            continue
        route = route_to(state, atlas, pid)
        if route is not None and (line := _way(state, route, world.unit)) is not None:
            lines.append(line)
            listed += 1
    return "\n\n" + "\n".join(lines)


def _asked_about(state: GameState, atlas: Atlas, said: str, skip: set[str]) -> list[str]:
    """Places on a map the player named this turn, beyond those listed anyway."""
    text = said.casefold()
    found = []
    for world in atlas.maps.values():
        for pid in places_on(state, atlas, world, known=True):
            name = _title(state, pid).casefold()
            if pid not in skip and re.search(rf"\b{re.escape(name)}\b", text):
                found.append(pid)
    return found
