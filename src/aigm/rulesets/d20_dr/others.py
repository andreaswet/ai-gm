"""Ships in sight on the chart: where they are, what they want and how they move (D-248).

A ship met at sea keeps ``sighted`` on its place: ``mind`` (see ``DOES``), ``heading`` in
degrees, ``way`` (the points it sails until the next full hour of the clock), ``since`` (when
it set out on it) and ``unit`` (see :class:`aigm.ruleset.Sails`). It chooses its way at every
full hour from where both ships are then, so a voyage stopped in between changes nothing.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from itertools import pairwise

from aigm.core.standing import FLAG
from aigm.core.state import HUNTING, IN_SIGHT_OF, SIGHTED
from aigm.core.terrain import Point, Terrain, along, bearing, distance
from aigm.ruleset import JSON, StateDelta
from aigm.rulesets.d20_dr import nations, ships, yard
from aigm.rulesets.d20_dr.sea import HEADINGS, Sea
from aigm.rulesets.d20_dr.sheet import DAY, HOUR, Changes
from aigm.rulesets.d20_dr.ships import ShipType
from aigm.rulesets.d20_dr.weather import Weather

SIGHT, REACH = 15, 1
"""How far off a ship is lost from sight, and from where it has come up, in the map's unit."""
DOES = {
    "hunts": "steers for {}",
    "hails": "steers for {}",
    "runs": "runs from {}",
    "holds": "holds her course",
}
"""What each mind looks like from the party's ship. One that hails comes up to talk (D-374)."""
CLOSES = ("hunts", "hails")
_TURNS = (0, 45, -45, 90, -90, 135, -135, 180)
"""The headings a ship tries when land lies ahead, as degrees off the one it wants."""


@dataclass
class Other:
    """One ship in sight."""

    id: str
    name: str
    mind: str
    heading: int
    way: list[Point]
    since: int
    unit: tuple[str, float]
    speed: int
    """Hexes a day."""
    sails: bool = True
    """Whether it needs the wind."""
    block: JSON = field(default_factory=dict)
    marks: list[tuple[int, int, int]] = field(default_factory=list)
    """(clock, x, y) at each turn of its way, for the player to see it move."""

    @classmethod
    def read(cls, changes: Changes, eid: str, types: Mapping[str, ShipType]) -> Other | None:
        """The ship as its place keeps it, or ``None`` when it has no spot on the chart."""
        held, block = changes[eid].get(SIGHTED), ships.block(changes[eid], types)
        if not isinstance(held, dict) or block is None:
            return None
        way = [(x, y) for x, y in held["way"]]
        unit = (held["unit"][0], held["unit"][1])
        speed = 0 if block.get("sunk") or block.get("broken") else block["speed"]
        mind, flag = held["mind"], changes[eid].get(FLAG)
        if mind == "hunts" and flag in changes and nations.lets_be(changes[flag]):
            mind = "holds"  # its nation has become a friend since (D-256)
        ship = (eid, changes.name(eid), mind, held["heading"], way, held["since"])
        return cls(*ship, unit, speed, types[block["type"]].wind != "none", block)

    def to_json(self, clock: int, here: Point) -> JSON:
        return {
            "mind": self.mind,
            "heading": self.heading,
            "way": [list(p) for p in self.way],
            "since": self.since,
            "unit": list(self.unit),
            "seen": f"{self.off(clock, here)}, {DOES[self.mind].format("the party's ship")}",
        }

    @property
    def due(self) -> int:
        """When it next chooses its way: the full hour after it set out."""
        return (self.since // HOUR + 1) * HOUR

    def spot(self, clock: int) -> Point:
        full = sum(distance(a, b) for a, b in pairwise(self.way))
        return along(
            self.way, full * (min(clock, self.due) - self.since) // (self.due - self.since)
        )

    def far(self, clock: int, here: Point) -> float:
        """How far it is from ``here``, in the map's unit."""
        return distance(self.spot(clock), here) / self.unit[1]

    def off(self, clock: int, here: Point) -> str:
        """Where it is seen from ``here``, such as "6 miles north-east"."""
        far = max(1.0, self.far(clock, here))
        return f"{miles(far, self.unit[0])} {compass(here, self.spot(clock))}"

    def lie(self, clock: int, here: Point) -> tuple[int, int]:
        """Where it is seen from ``here`` and its heading, both in compass degrees."""
        spot = self.spot(clock)
        heading = bearing(spot, here) if self.mind in CLOSES else self.heading
        return round(bearing(here, spot)) % 360, round(heading) % 360

    def steer(
        self, sea: Sea, chart: Terrain, sky: Weather, clock: int, here: Point, ahead: Point
    ) -> None:
        """Choose the way until the next full hour. The party's ship is at ``here``, and will
        be at ``ahead`` by then."""
        start, self.since = self.spot(clock), clock
        self.way = [start]

        def run(heading: str) -> int:
            slow = sea.slow if heading in sea.slow_headings else 0
            speed = self.speed + yard.boon(self.block, "speed", clock)
            hexes = max(1, speed - slow) if self.speed else 0
            hexes = sky.hexes(hexes) if hexes and self.sails else hexes
            return round(hexes * sea.hex * self.unit[1] * (self.due - clock) / DAY)

        if self.mind in CLOSES:
            way = by_water(chart, start, ahead)
            if len(way) > 1:
                self.way = _first(way, run(compass(*way[:2])))
            return
        if self.mind == "runs" and start != here:
            self.heading = round(bearing(here, start)) % 360
        for turn in _TURNS:
            course = (self.heading + turn) % 360
            end = _spot(start, course, run(_word(course)))
            if chart.open(start, end):
                self.way, self.heading = [start, end], course
                return

    def mark(self, clock: int) -> None:
        """Note its way from ``clock`` on for the player."""
        gone, full = 0, sum(distance(a, b) for a, b in pairwise(self.way))
        self.marks.append((clock, *self.spot(clock)))
        for a, b in pairwise(self.way):
            gone += distance(a, b)
            when = self.since + (self.due - self.since) * gone // max(1, full)
            if clock < when < self.due:
                self.marks.append((when, *b))

    def track(self, clock: int) -> tuple[tuple[int, int, int], ...]:
        return (*(m for m in self.marks if m[0] < clock), (clock, *self.spot(clock)))


def in_sight(changes: Changes, ship: str, types: Mapping[str, ShipType]) -> list[Other]:
    """The ships with a spot on the chart that are in sight of ``ship``."""
    near = [eid for eid in changes.ids() if changes[eid].get(IN_SIGHT_OF) == ship]
    return [other for eid in near if (other := Other.read(changes, eid, types)) is not None]


def forget(changes: Changes, eid: str, *keys: str) -> None:
    """Take ``keys`` off a place. A ship out of sight hunts no more (D-298)."""
    for key in (*keys, *([HUNTING] if IN_SIGHT_OF in keys else [])):
        if changes[eid].pop(key, None) is not None:
            changes.deltas.append(StateDelta("remove", eid, key))


def place(chart: Terrain, here: Point, miles: int, unit: float, degrees: int) -> Point | None:
    """A spot on open water ``miles`` from ``here``, as near to that bearing as land allows."""
    spots = (_spot(here, degrees + turn, round(miles * unit)) for turn in range(0, 360, 15))
    return next((spot for spot in spots if chart.open(here, spot)), None)


def by_water(chart: Terrain, start: Point, end: Point) -> list[Point]:
    """The way from ``start`` to ``end`` round land, or only ``start`` when there is none."""
    if start == end or chart.open(start, end):
        return [start, end]
    # A ship stopped a hair off a line along the shore starts from the water beside it.
    ends = [chart.berth(p, 2 * chart.cell) for p in (start, end)]
    way = chart.path(ends[0], ends[1]) if ends[0] and ends[1] else None
    return [start, *way] if way else [start]


def miles(far: float, word: str) -> str:
    """A length in the map's unit, such as "6 miles" or "1 mile"."""
    count = round(far)
    return f"{count} {word.removesuffix('s') if count == 1 else word}"


def compass(a: Point, b: Point) -> str:
    return _word(bearing(a, b))


def _word(degrees: float) -> str:
    return HEADINGS[round(degrees / 45) % 8]


def _spot(p: Point, degrees: int, far: int) -> Point:
    turn = math.radians(degrees)
    return p[0] + round(far * math.sin(turn)), p[1] - round(far * math.cos(turn))


def _first(way: list[Point], far: int) -> list[Point]:
    """The first ``far`` decimetres of ``way``."""
    out, gone = [way[0]], 0
    for a, b in pairwise(way):
        leg = distance(a, b)
        if gone + leg >= far:
            return [*out, along((a, b), far - gone)]
        gone += leg
        out.append(b)
    return out
