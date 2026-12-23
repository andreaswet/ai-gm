"""World maps from a setting pack, and the geography code works out on them (D-217).

A world map is a grid of flat-topped hexes, laid out as :mod:`aigm.core.hexes` lays out
boards: ``(column, row)`` from the top left, counted from 0, odd columns half a hex lower.
Each character of ``rows`` names a land type from ``lands``; a land type says whether it is
water and what a step into it costs. Named features (islands, reefs, channels) cover hexes,
and the pack's places stand on hexes. One setting may hold several maps, joined by links
the pack names.

Core knows only this format and the geometry; what a land type is called and how fast a
ship or a walker goes is the pack's and the ruleset's. The AI never reads the map picture:
code hands it distances, headings and what lies along the way.
"""

from __future__ import annotations

import heapq
import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from aigm.core.hexes import Hex, bearing, distance, nearest, neighbours
from aigm.core.terrain import DM, Point, Terrain

MAX_SIDE = 400
"""At most 400 hexes a side, so a route search stays quick."""
MAX_COST = 9
MAX_CELLS = 16_000_000
"""The most cells a map's chart may have, so it fits the server's memory."""
NO_LAND = 255
"""In a chart's cost table: a character that names no land type."""
HEADINGS = (
    "north",
    "north-east",
    "east",
    "south-east",
    "south",
    "south-west",
    "west",
    "north-west",
)


@dataclass(frozen=True)
class Land:
    type: str
    """The pack's word for it: ``sea``, ``shallows``, ``reef``, ``forest``."""
    water: bool = False
    """Ships sail it; walkers can't."""
    cost: int = 1
    """What a step into it costs a route, from 1 to ``MAX_COST``: a reef costs more, so
    routes go round it when they can."""


@dataclass(frozen=True)
class Feature:
    name: str
    kind: str
    """The pack's word: ``island``, ``reef``, ``channel``, ``bay``."""
    hexes: frozenset[Hex]


@dataclass(frozen=True)
class Link:
    """A way from a hex at one map's edge to a hex on another map, of a set length."""

    to_map: str
    at: Hex
    to: Hex
    length: float
    """In the maps' shared unit."""


@dataclass(frozen=True)
class Route:
    hexes: tuple[Hex, ...]
    """Every hex from start to end, both included."""
    length: float
    """In the map's unit, counting each step as one hex across."""
    passes: tuple[str, ...]
    """Named features along the way, in order, not counting where it starts and ends."""


@dataclass(frozen=True)
class WorldMap:
    id: str
    name: str
    rows: tuple[str, ...]
    lands: Mapping[str, Land]
    hex_size: float
    """How far it is across one hex, in ``unit``."""
    unit: str
    features: tuple[Feature, ...] = ()
    places: Mapping[str, Hex] = field(default_factory=dict)
    """The pack's places on this map, by place ID."""
    links: tuple[Link, ...] = ()
    terrain: Terrain | None = None
    """The fine chart the party's ship sails on, from exact point to exact point (D-238)."""

    @property
    def width(self) -> int:
        return len(self.rows[0])

    @property
    def height(self) -> int:
        return len(self.rows)

    def inside(self, h: Hex) -> bool:
        return 0 <= h[0] < self.width and 0 <= h[1] < self.height

    def percent(self, h: Hex) -> tuple[float, float]:
        """Where a hex's centre lies on a picture that shows exactly this grid, as
        percentages across and down, as pack places give their position."""
        col, row = h
        across = 1.5 * self.width + 0.5
        down = math.sqrt(3) * (self.height + 0.5)
        x = 1.5 * col + 1
        y = math.sqrt(3) * (row + 0.5 * (col & 1) + 0.5)
        return round(100 * x / across, 2), round(100 * y / down, 2)

    @property
    def _radius(self) -> float:
        """From a hex's middle to a corner, in the chart's decimetres."""
        assert self.terrain is not None
        return self.hex_size * self.terrain.unit / math.sqrt(3)

    def point(self, h: Hex) -> Point:
        """The middle of a hex on the chart."""
        col, row = h
        down = math.sqrt(3) * (row + 0.5 * (col & 1))
        return round(1.5 * col * self._radius), round(down * self._radius)

    def hex_at(self, p: Point) -> Hex:
        """The hex a point of the chart lies in, the nearest one at the map's edge."""
        x, y = p[0] / self._radius, p[1] / self._radius
        h = nearest(2 / 3 * x, math.sqrt(3) / 3 * y - x / 3)
        return min(max(h[0], 0), self.width - 1), min(max(h[1], 0), self.height - 1)

    def point_percent(self, p: Point) -> tuple[float, float]:
        """Where a point of the chart lies on the picture, as :meth:`percent` gives a hex."""
        across = (1.5 * self.width + 0.5) * self._radius
        down = math.sqrt(3) * (self.height + 0.5) * self._radius
        x, y = p[0] + self._radius, p[1] + math.sqrt(3) / 2 * self._radius
        return round(100 * x / across, 3), round(100 * y / down, 3)

    def percent_point(self, x: float, y: float) -> Point:
        """The point of the chart at a spot on the picture, given in percent."""
        across = (1.5 * self.width + 0.5) * self._radius
        down = math.sqrt(3) * (self.height + 0.5) * self._radius
        return (
            round(x / 100 * across - self._radius),
            round(y / 100 * down - math.sqrt(3) / 2 * self._radius),
        )

    def land(self, h: Hex) -> Land | None:
        return self.lands[self.rows[h[1]][h[0]]] if self.inside(h) else None

    def is_water(self, h: Hex) -> bool:
        land = self.land(h)
        return land is not None and land.water

    def is_coast(self, h: Hex) -> bool:
        """A land hex with water next to it."""
        land = self.land(h)
        return land is not None and not land.water and any(map(self.is_water, neighbours(h)))

    def features_at(self, h: Hex) -> tuple[Feature, ...]:
        return tuple(f for f in self.features if h in f.hexes)

    def feature(self, name: str) -> Feature | None:
        key = name.casefold()
        return next((f for f in self.features if f.name.casefold() == key), None)

    def places_near(self, h: Hex, hexes: int) -> list[tuple[str, int]]:
        """Places within ``hexes`` of ``h`` as the crow flies, nearest first."""
        near = [(pid, distance(h, at)) for pid, at in self.places.items()]
        return sorted(((p, d) for p, d in near if d <= hexes), key=lambda pd: (pd[1], pd[0]))

    def route(self, start: Hex, end: Hex, *, by_water: bool) -> Route | None:
        """The cheapest way from ``start`` to ``end``, by water (a ship) or by land (on
        foot), or ``None`` when there is none. Either end may be of the other kind, so a
        ship leaves from a port on the coast, but the way between goes through the right
        kind: two ports side by side are not a voyage across the land between them."""
        if not (self.inside(start) and self.inside(end)):
            return None
        best = {start: 0}
        came: dict[Hex, Hex] = {}
        queue = [(0, start)]
        while queue:
            cost, here = heapq.heappop(queue)
            if here == end:
                break
            if cost > best[here]:
                continue
            for step in neighbours(here):
                land = self.land(step)
                if land is None:
                    continue
                if land.water != by_water and (step != end or self.is_water(here) != by_water):
                    continue  # the other kind only as the last step, out of the right kind
                total = cost + land.cost
                if total < best.get(step, total + 1):
                    best[step], came[step] = total, here
                    heapq.heappush(queue, (total, step))
        if end not in best:
            return None
        path = [end]
        while path[-1] != start:
            path.append(came[path[-1]])
        path.reverse()
        ends = {f.name for h in (start, end) for f in self.features_at(h)}
        passed: list[str] = []
        for h in path[1:-1]:
            for f in self.features_at(h):
                if f.name not in ends and f.name not in passed:
                    passed.append(f.name)
        return Route(tuple(path), (len(path) - 1) * self.hex_size, tuple(passed))


def heading(start: Hex, end: Hex) -> str | None:
    """The compass heading from ``start`` to ``end`` in eight words; ``None`` if the same."""
    if start == end:
        return None
    return HEADINGS[round(bearing(start, end) / 45) % 8]


@dataclass(frozen=True)
class Atlas:
    """A setting's maps, by map ID."""

    maps: Mapping[str, WorldMap]

    def where(self, place_id: str) -> tuple[WorldMap, Hex] | None:
        for world in self.maps.values():
            if place_id in world.places:
                return world, world.places[place_id]
        return None

    def travel(self, start: str, end: str, *, by_water: bool) -> float | None:
        """How far it is from one place to another along the way, in the maps' unit: on one
        map by its route, between two maps through one link the pack names. ``None`` when
        either place is on no map or no way is known."""
        a, b = self.where(start), self.where(end)
        if a is None or b is None:
            return None
        return self.travel_between(a, b, by_water=by_water)

    def travel_between(
        self, a: tuple[WorldMap, Hex], b: tuple[WorldMap, Hex], *, by_water: bool
    ) -> float | None:
        """:meth:`travel` between two spots, each a map and a hex."""
        (map_a, at_a), (map_b, at_b) = a, b
        if map_a.id == map_b.id:
            route = map_a.route(at_a, at_b, by_water=by_water)
            return route.length if route else None
        lengths = []
        for link in map_a.links:
            if link.to_map != map_b.id:
                continue
            there = map_a.route(at_a, link.at, by_water=by_water)
            onward = map_b.route(link.to, at_b, by_water=by_water)
            if there and onward:
                lengths.append(there.length + link.length + onward.length)
        return min(lengths, default=None)


def parse_world_map(map_id: str, data: Mapping[str, object], errors: list[str]) -> WorldMap | None:
    """A checked world map from a pack's map file, or ``None`` with ``errors`` added."""
    label = f"map {map_id}"
    before = len(errors)
    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        errors.append(f"{label}: name is required")
    hex_size, unit = data.get("hex_size"), data.get("unit")
    if not _number(hex_size) or hex_size <= 0:  # type: ignore[operator]
        errors.append(f"{label}: hex_size must be a number above 0")
    if not isinstance(unit, str) or not unit.strip():
        errors.append(f"{label}: unit is required, such as miles")
    lands = _lands(data.get("lands"), label, errors)
    rows = data.get("rows")
    if (
        not isinstance(rows, list)
        or not rows
        or not all(isinstance(r, str) and r for r in rows)
        or len({len(r) for r in rows}) != 1
    ):
        errors.append(f"{label}: rows must be text rows of equal length")
        return None
    if len(rows) > MAX_SIDE or len(rows[0]) > MAX_SIDE:
        errors.append(f"{label}: a map is at most {MAX_SIDE} hexes a side")
    if unknown := sorted({c for r in rows for c in r} - set(lands)):
        errors.append(f"{label}: rows use characters with no land type: {unknown}")
    size = (len(rows[0]), len(rows))
    features = [
        f
        for i, row in enumerate(_tables(data, "features", label, errors), 1)
        if (f := _feature(row, f"{label} feature {i}", size, errors)) is not None
    ]
    places: dict[str, Hex] = {}
    raw_places = data.get("places", {})
    if not isinstance(raw_places, dict):
        errors.append(f"{label}: places must give each place ID its hex")
    else:
        for pid, at in raw_places.items():
            if (h := _hex(at, f"{label} place {pid}", size, errors)) is not None:
                places[str(pid)] = h
    links = [
        link
        for i, row in enumerate(_tables(data, "links", label, errors), 1)
        if (link := _link(row, f"{label} link {i}", size, errors)) is not None
    ]
    if len(errors) > before:
        return None
    assert isinstance(name, str) and isinstance(unit, str)
    return WorldMap(
        map_id,
        name.strip(),
        tuple(rows),
        lands,
        float(hex_size),  # type: ignore[arg-type]
        unit.strip(),
        tuple(features),
        places,
        tuple(links),
    )


def parse_terrain(
    data: object, lands: Mapping[str, Land], label: str, errors: list[str]
) -> tuple[str, dict[str, object]] | None:
    """A map file's checked ``[terrain]`` table (D-238): the chart's file name, and what a
    :class:`Terrain` needs besides its cells. ``None`` with ``errors`` added when it's wrong."""
    table = data if isinstance(data, dict) else {}
    file, unit = table.get("file"), table.get("unit_metres")
    sizes = [table.get(k) for k in ("width", "height", "cell_metres")]
    if not isinstance(file, str) or not file:
        errors.append(f"{label}: terrain needs the name of its file")
    elif any(type(n) is not int or n < 1 for n in sizes) or not _number(unit) or unit <= 0:  # type: ignore[operator]
        errors.append(
            f"{label}: terrain needs width, height and cell_metres as whole numbers above 0, "
            "and unit_metres, the length of the map's unit"
        )
    elif sizes[0] * sizes[1] > MAX_CELLS:  # type: ignore[operator]
        errors.append(f"{label}: terrain has at most {MAX_CELLS} cells")
    elif any(ord(char) > 127 for char in lands):
        errors.append(f"{label}: a map with terrain uses plain ASCII land characters")
    else:
        costs = bytearray([NO_LAND]) * 256
        for char, land in lands.items():
            costs[ord(char)] = land.cost if land.water else 0
        width, height, cell = sizes
        return file, {
            "width": width,
            "height": height,
            "cell": cell * DM,  # type: ignore[operator]
            "unit": unit * DM,  # type: ignore[operator]
            "costs": bytes(costs),
        }
    return None


def check_atlas(atlas: Atlas, place_ids: Iterable[str], errors: list[str]) -> None:
    """Every map's places are the pack's, none stands on two maps, links reach real maps
    and their hexes, and maps that link share a unit."""
    known = set(place_ids)
    seen: dict[str, str] = {}
    for world in atlas.maps.values():
        for pid in world.places:
            if pid not in known:
                errors.append(f"map {world.id}: places names no place {pid!r}")
            elif pid in seen:
                errors.append(f"place {pid} is on two maps, {seen[pid]} and {world.id}")
            seen.setdefault(pid, world.id)
        for link in world.links:
            other = atlas.maps.get(link.to_map)
            if other is None:
                errors.append(f"map {world.id}: a link names no map {link.to_map!r}")
            elif not other.inside(link.to):
                errors.append(f"map {world.id}: a link's to hex is off map {other.id}")
            elif other.unit != world.unit:
                errors.append(f"maps {world.id} and {other.id} link but use different units")


def _number(value: object) -> bool:
    """A finite number, not a flag: TOML allows ``nan`` and ``inf``."""
    return not isinstance(value, bool) and isinstance(value, int | float) and math.isfinite(value)


def _tables(data: Mapping[str, object], key: str, label: str, errors: list[str]) -> list[dict]:
    rows = data.get(key, [])
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        errors.append(f"{label}: {key} must be a list of tables")
        return []
    return rows


def _lands(raw: object, label: str, errors: list[str]) -> dict[str, Land]:
    if not isinstance(raw, dict) or not raw:
        errors.append(f"{label}: lands must give each map character its land type")
        return {}
    lands: dict[str, Land] = {}
    for char, row in raw.items():
        if len(char) != 1 or char.isspace():
            errors.append(f"{label}: land key {char!r} must be one character")
            continue
        if not isinstance(row, dict) or not isinstance(row.get("type"), str):
            errors.append(f"{label}: land {char!r} needs a type")
            continue
        water, cost = row.get("water", False), row.get("cost", 1)
        if not isinstance(water, bool):
            errors.append(f"{label}: land {char!r} water must be true or false")
        elif type(cost) is not int or not 1 <= cost <= MAX_COST:
            errors.append(f"{label}: land {char!r} cost must be a whole number 1 to {MAX_COST}")
        else:
            lands[char] = Land(row["type"].strip(), water, cost)
    return lands


def _hex(raw: object, label: str, size: tuple[int, int], errors: list[str]) -> Hex | None:
    if (
        isinstance(raw, list)
        and len(raw) == 2
        and all(type(n) is int for n in raw)
        and 0 <= raw[0] < size[0]
        and 0 <= raw[1] < size[1]
    ):
        return raw[0], raw[1]
    errors.append(f"{label}: a hex is [column, row] on the map, counted from 0")
    return None


def _feature(row: dict, label: str, size: tuple[int, int], errors: list[str]) -> Feature | None:
    name, kind, raw = row.get("name"), row.get("kind"), row.get("hexes")
    if not isinstance(name, str) or not name.strip() or not isinstance(kind, str):
        errors.append(f"{label}: needs a name and a kind")
        return None
    if not isinstance(raw, list) or not raw:
        errors.append(f"{label}: needs the hexes it covers")
        return None
    hexes = [_hex(h, f"{label} ({name})", size, errors) for h in raw]
    if any(h is None for h in hexes):
        return None
    return Feature(name.strip(), kind.strip(), frozenset(h for h in hexes if h is not None))


def _link(row: dict, label: str, size: tuple[int, int], errors: list[str]) -> Link | None:
    to_map, length = row.get("to_map"), row.get("length")
    at = _hex(row.get("at"), label, size, errors)
    to = row.get("to")
    if not isinstance(to_map, str) or not to_map:
        errors.append(f"{label}: to_map must name a map")
        return None
    if not _number(length) or length < 0:  # type: ignore[operator]
        errors.append(f"{label}: length must be a number of 0 or more")
        return None
    if not (isinstance(to, list) and len(to) == 2 and all(type(n) is int for n in to)):
        errors.append(f"{label}: to is [column, row] on the other map")
        return None
    if at is None:
        return None
    return Link(to_map, at, (to[0], to[1]), float(length))
