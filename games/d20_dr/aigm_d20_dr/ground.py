"""Where people stand in a land fight, and what the place does to them (D-432, issue #1394).

A :class:`Place` holds real shapes, in feet from its lower left corner: things with a height,
and ground that slows. Nothing is snapped to squares. People stand on whole feet, so that a
fight replays the same from its save, and walk the shortest way round what is in the way.

- A thing over :data:`CHEST` high is a wall: it stops walking, blows and shots.
- One from :data:`STEP` up to chest height gives cover, can be climbed, and lifts who stands
  on it.
- A lower one, and ``slow`` ground, only slow the walk.

A setting pack gives a place its shapes in the field ``ground`` (:data:`FIELD`). A fight there
keeps ``place`` (that place's ID), ``at`` (where each fighter stands), ``moved`` (the feet each
has walked this round) and ``foes_done`` (the foes have had their part of the round, while the
hero's still goes on). Who fights beside the party is in :mod:`aigm_d20_dr.crew`. Stepping
away from a melee costs nothing.
"""

from __future__ import annotations

import heapq
import json
import math
from collections.abc import Callable, Collection, Iterator, Sequence
from dataclasses import dataclass
from functools import cached_property, lru_cache
from itertools import pairwise
from typing import Any

from aigm.ruleset import JSON

Point = tuple[int, int]
Shape = tuple[tuple[float, float], ...]

FIELD = "ground"
UNIT = "feet"
CHEST = 4.0
"""The highest thing one can shoot over and climb."""
STEP = 2.5
"""How high something must be to give cover, or high ground to who stands on it."""
BESIDE = 3.0
"""How near its cover the target of a shot must stand."""
BODY = 1
"""How near a wall the middle of a person gets."""
ROOM = 3
"""How near each other two people stand."""
SHIFT = 2
"""What cover and high ground change a DR by: our own rule, not the book's (D-432)."""
Shifts = tuple[tuple[str, int], ...]
"""Why a DR changes, and by how much."""
_WAYS = tuple(
    (dx, dy, math.sqrt(dx * dx + dy * dy))
    for dx in range(-2, 3)
    for dy in range(-2, 3)
    if math.gcd(dx, dy) == 1
)
"""The sixteen directions of a step in the search for a way."""


@dataclass(frozen=True)
class Movement:
    round: int
    """Feet anyone walks in a round."""
    melee: int
    reach: int
    slow: int
    crew: tuple[str, ...] = ()
    """The foe kinds whose sheets the crew ashore fight with, in turn."""


def read(data: dict[str, Any]) -> Movement | None:
    row = data.get("movement")
    if row is None:
        return None
    for key in ("round", "melee", "reach", "slow"):
        if type(row.get(key)) is not int or row[key] < 1:
            raise ValueError(f"movement.{key} must be a whole number >= 1")
    crew = row.get("crew") or []
    if not isinstance(crew, list) or any(kind not in (data.get("foes") or {}) for kind in crew):
        raise ValueError("movement.crew must be a list of kinds from [foes]")
    return Movement(row["round"], row["melee"], row["reach"], row["slow"], tuple(crew))


# -- shapes -----------------------------------------------------------------------------------


def _inside(x: float, y: float, shape: Shape) -> bool:
    within = False
    for (x1, y1), (x2, y2) in zip(shape, (*shape[1:], shape[0]), strict=True):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            within = not within
    return within


def _off_edge(x: float, y: float, shape: Shape) -> float:
    """How far a point is from the shape's nearest edge."""
    best = math.inf
    for (x1, y1), (x2, y2) in zip(shape, (*shape[1:], shape[0]), strict=True):
        dx, dy = x2 - x1, y2 - y1
        t = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy)))
        off_x, off_y = x1 + t * dx - x, y1 + t * dy - y
        best = min(best, off_x * off_x + off_y * off_y)
    return math.sqrt(best)


def _crossings(a: Point, b: Point, shape: Shape) -> list[float]:
    """How far along the line from ``a`` (0) to ``b`` (1) it crosses the shape's edges."""
    (ax, ay), (bx, by) = a, b
    rx, ry = bx - ax, by - ay
    out = []
    for (x1, y1), (x2, y2) in zip(shape, (*shape[1:], shape[0]), strict=True):
        sx, sy = x2 - x1, y2 - y1
        turn = rx * sy - ry * sx
        if turn == 0:
            continue
        t = ((x1 - ax) * sy - (y1 - ay) * sx) / turn
        u = ((x1 - ax) * ry - (y1 - ay) * rx) / turn
        if 0 <= t <= 1 and 0 <= u <= 1:
            out.append(t)
    return out


def apart(a: Point, b: Point) -> float:
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2)


@dataclass(frozen=True)
class Thing:
    name: str
    shape: Shape
    height: float

    @property
    def wall(self) -> bool:
        return self.height > CHEST

    @property
    def low(self) -> bool:
        """Whether it gives cover, and high ground to who climbs it."""
        return STEP <= self.height <= CHEST


@dataclass(frozen=True)
class Place:
    size: tuple[int, int]
    things: tuple[Thing, ...]
    slow: tuple[tuple[str, Shape], ...]
    party: tuple[Point, ...]
    foes: tuple[Point, ...]

    @classmethod
    def from_json(cls, data: JSON) -> Place:
        """A checked place; :class:`ValueError` says what is wrong with it."""
        try:
            place = cls(
                (int(data["size"][0]), int(data["size"][1])),
                tuple(
                    Thing(_name(t["name"]), _shape(t["shape"]), float(t["height"]))
                    for t in data.get("things") or ()
                ),
                tuple((_name(s["name"]), _shape(s["shape"])) for s in data.get("slow") or ()),
                tuple((int(x), int(y)) for x, y in data["party"]),
                tuple((int(x), int(y)) for x, y in data["foes"]),
            )
        except (KeyError, TypeError, IndexError) as error:
            raise ValueError(f"the ground is missing or misspells {error}") from error
        if not place.party or not place.foes:
            raise ValueError("both sides need somewhere to start")
        for spot in (*place.party, *place.foes):
            if not place.open(spot):
                raise ValueError(f"nobody can stand at {spot}")
        return place

    def _under(self, shape: Shape, near: float = 0) -> Iterator[Point]:
        """The whole feet in a shape, or within ``near`` of its edge."""
        xs, ys = [p[0] for p in shape], [p[1] for p in shape]
        for x in range(max(0, math.floor(min(xs) - near)), math.ceil(max(xs) + near) + 1):
            for y in range(max(0, math.floor(min(ys) - near)), math.ceil(max(ys) + near) + 1):
                if _inside(x, y, shape) or (near and _off_edge(x, y, shape) < near):
                    yield x, y

    @cached_property
    def shut(self) -> frozenset[Point]:
        return frozenset(p for t in self.things if t.wall for p in self._under(t.shape, BODY))

    @cached_property
    def heights(self) -> dict[Point, float]:
        """Where the ground is not flat underfoot: the tops of what can be climbed."""
        low = sorted((t for t in self.things if not t.wall), key=lambda t: t.height)
        return {p: t.height for t in low for p in self._under(t.shape)}

    @cached_property
    def hard(self) -> frozenset[Point]:
        """Where walking takes longer; also beside a thing too thin to stand on."""
        over = {p for t in self.things if not t.wall for p in self._under(t.shape, 0.75)}
        return frozenset(over) | {p for _, s in self.slow for p in self._under(s)}

    @cached_property
    def rough(self) -> frozenset[Point]:
        """Where a straight walk is stopped or slowed."""
        return self.shut | self.hard

    @cached_property
    def by_cover(self) -> frozenset[Point]:
        """Near enough to something low to have cover from it."""
        low = [t for t in self.things if t.low]
        return frozenset(p for t in low for p in self._under(t.shape, BESIDE + 0.1))

    def open(self, spot: Point) -> bool:
        (x, y), (wide, deep) = spot, self.size
        return 0 <= x <= wide and 0 <= y <= deep and spot not in self.shut

    def lifted(self, spot: Point) -> float:
        """How high above the ground someone stands who has climbed something. A slope of the
        ground itself never counts (D-432)."""
        return self.heights.get(spot, 0.0)

    def sees(self, a: Point, b: Point) -> bool:
        """Whether no wall is on the straight line between two people."""
        return not any(t.wall and _crossings(a, b, t.shape) for t in self.things)

    def cover(self, target: Point, shooter: Point) -> str | None:
        """What covers ``target`` from ``shooter``: something low close beside them that the
        line of the shot crosses. Who stands on something is above such cover."""
        if self.lifted(target) >= STEP:
            return None
        far = apart(target, shooter)
        for thing in self.things:
            if thing.low and not _inside(*shooter, thing.shape):
                crossed = _crossings(target, shooter, thing.shape)
                if crossed and min(crossed) * far <= BESIDE:
                    return thing.name
        return None


@lru_cache(maxsize=8)
def _place(text: str) -> Place:
    return Place.from_json(json.loads(text))


def place_of(data: JSON) -> Place:
    """The place in a pack's ``ground``; kept, since its spots take a moment to work out."""
    return _place(json.dumps(data, sort_keys=True))


def check(value: object) -> tuple[object, list[str]]:
    """The pack field ``ground`` of a place (:func:`aigm.registry.pack_fields`)."""
    if not isinstance(value, dict):
        return None, [f"{FIELD} must be a table"]
    try:
        Place.from_json(value)
    except ValueError as error:
        return None, [f"{FIELD}: {error}"]
    return value, []


def _name(value: Any) -> str:
    """As it goes after "the": texts say "behind the logs"."""
    return str(value).strip().removeprefix("The ").removeprefix("the ")


def _shape(points: Any) -> Shape:
    shape = tuple((float(x), float(y)) for x, y in points)
    if len(shape) < 3 or any(a == b for a, b in pairwise((*shape, shape[0]))):
        raise ValueError("a shape needs three corners or more, each at its own spot")
    return shape


# -- the fight ----------------------------------------------------------------------------------


def begin(fight: JSON, place: str, foes: list[str]) -> JSON:
    """A fight just begun in ``place``, with nobody standing anywhere yet."""
    return {**fight, "foes": foes, "place": place, "at": {}}


def next_round(fight: JSON) -> JSON:
    """The fight with everyone's movement back, the foes yet to act and orders free to give."""
    return {k: v for k, v in fight.items() if k not in ("moved", "foes_done", "ordered")}


class Ground:
    """The place of a fight and who stands where. Moves change it; :meth:`into` saves it.

    ``party`` are those on the player's side, and ``up`` says who still stands: the others
    neither bar the way nor take up room."""

    def __init__(
        self,
        move: Movement,
        place: Place,
        fight: JSON,
        party: Collection[str],
        up: Callable[[str], bool],
    ) -> None:
        self.move, self.place, self.party, self._up = move, place, party, up
        self.at: dict[str, Point] = {e: (p[0], p[1]) for e, p in fight["at"].items()}
        self.moved: dict[str, int] = dict(fight.get("moved") or {})
        self._walks: dict[tuple[str, int], dict[Point, int]] = {}

    def into(self, fight: JSON) -> JSON:
        at = {eid: list(spot) for eid, spot in self.at.items()}
        return {**fight, "at": at, **({"moved": dict(self.moved)} if self.moved else {})}

    def standing(self) -> dict[str, Point]:
        return {eid: spot for eid, spot in self.at.items() if self._up(eid)}

    def _others(self, eid: str) -> tuple[set[Point], set[Point]]:
        """Where ``eid`` can't walk (close by a foe), and where it can't stop (by anyone). A
        foe it is already close by, as when it gets up beside one, bars only coming nearer."""
        foes, all_ = set(), set()
        for other, (x, y) in self.standing().items():
            if other == eid:
                continue
            near = ROOM * ROOM
            if eid in self.at:
                (ex, ey) = self.at[eid]
                near = min(near, (x - ex) ** 2 + (y - ey) ** 2)
            against = (other in self.party) != (eid in self.party)
            for dx in range(1 - ROOM, ROOM):
                for dy in range(1 - ROOM, ROOM):
                    if dx * dx + dy * dy < ROOM * ROOM:
                        all_.add((x + dx, y + dy))
                        if against and dx * dx + dy * dy < near:
                            foes.add((x + dx, y + dy))
        return foes, all_

    def enter(self, ids: Collection[str]) -> None:
        """Keep only the party's side, ``ids`` and the fallen, and put each who has no spot
        yet as near a starting spot of their side as there is room."""
        self._walks.clear()
        ids = [*self.party, *ids]
        self.at = {e: spot for e, spot in self.at.items() if e in ids or not self._up(e)}
        for eid in dict.fromkeys(ids):
            if eid in self.at:
                continue
            _, taken = self._others(eid)
            starts = self.place.party if eid in self.party else self.place.foes
            start = next((s for s in starts if s not in taken), starts[0])
            free = _search(self.place, start, None, (), 1, lambda s, taken=taken: s not in taken)
            spot = next(reversed(free))
            if spot not in taken:
                self.at[eid] = spot

    # -- distance, sight, cover and height ------------------------------------------------

    def feet(self, eid: str, other: str, spot: Point | None = None) -> int:
        """Whole feet from ``eid``, at ``spot`` or where it stands, to ``other``; 0 is close
        enough to strike each other."""
        if eid not in self.at or other not in self.at:
            return 0
        a, b = spot or self.at[eid], self.at[other]
        far = math.ceil(apart(a, b))
        return 0 if far <= self.move.melee and self.place.sees(a, b) else far

    def sees(self, eid: str, other: str) -> bool:
        return self.place.sees(self.at[eid], self.at[other])

    def in_range(self, eid: str, other: str, limit: int | None, spot: Point | None = None) -> bool:
        """Whether ``eid``, at ``spot`` or where it stands, can strike or shoot ``other``
        with something that goes ``limit`` feet (``None`` is any distance)."""
        if eid not in self.at or other not in self.at:
            return True
        here, there = spot or self.at[eid], self.at[other]
        return (limit is None or apart(here, there) <= limit) and self.place.sees(here, there)

    def posture(self, eid: str, viewer: str) -> str:
        """What ``eid`` stands on, or is covered by: from ``viewer``, or for a viewer's own
        from any of the other side."""
        if (thing := self.on(self.at[eid])) is not None:
            return f"on the {thing}"
        same = eid == viewer or (eid in self.party) == (viewer in self.party)
        eyes = self.facing(eid) if same else [self.at[viewer]] if viewer in self.at else []
        here = self.at[eid]
        if any(self.place.sees(here, eye) and self.place.cover(here, eye) for eye in eyes):
            return "in cover"
        return ""

    def shifts(
        self,
        attacker: str,
        target: str,
        shot: bool,
        defending: bool = False,
        spot: Point | None = None,
    ) -> Shifts:
        """What the place does to the DR of an attack from ``spot`` or where the attacker
        stands, or with ``defending`` to that of the target's defence: cover counts against
        shots, height in close fighting (D-432)."""
        if attacker not in self.at or target not in self.at:
            return ()
        here, there = spot or self.at[attacker], self.at[target]
        if shot:
            behind = self.place.cover(there, here)
            if behind is None:
                return ()
            return ((f"Behind the {behind}", -SHIFT if defending else SHIFT),)
        above = self.place.lifted(here) - self.place.lifted(there)
        if defending:
            above = -above
        if abs(above) < STEP:
            return ()
        return (("High ground", -SHIFT),) if above > 0 else (("Lower ground", SHIFT),)

    # -- walking --------------------------------------------------------------------------

    def left(self, eid: str) -> int:
        """Feet of open ground ``eid`` can still walk this round."""
        return max(0, self.move.round - self.moved.get(eid, 0))

    def spots(self, eid: str, feet: int) -> dict[Point, int]:
        """Where ``eid`` can stop within ``feet`` of walking, nearest first, with the feet to
        each; its own spot comes first."""
        if eid not in self.at:
            return {}
        if (eid, feet) not in self._walks:
            foes, taken = self._others(eid)
            start = self.at[eid]
            found = _search(self.place, start, feet, foes, self.move.slow)
            self._walks[eid, feet] = {
                s: math.ceil(n) for s, (n, _) in found.items() if s == start or s not in taken
            }
        return self._walks[eid, feet]

    def go(self, eid: str, spot: Point, feet: int) -> bool:
        """Walk to ``spot`` when it is within ``feet``."""
        found = self.spots(eid, feet)
        if spot not in found:
            return False
        self._walks.clear()
        self.at[eid] = spot
        self.moved[eid] = self.moved.get(eid, 0) + found[spot]
        return True

    def spot_for(
        self, eid: str, other: str, limits: Sequence[int | None], feet: int
    ) -> Point | None:
        """The nearest spot within ``feet`` from where one of ``limits`` gets at ``other``."""
        return next(
            (
                spot
                for spot in self.spots(eid, feet)
                if any(self.in_range(eid, other, limit, spot) for limit in limits)
            ),
            None,
        )

    def close_in(self, eid: str, other: str, limits: Sequence[int | None], feet: int) -> bool:
        """Walk the shortest way to where one of ``limits`` gets at ``other``; ``False``,
        without a step, when that is more than ``feet`` away."""
        if eid not in self.at or other not in self.at:
            return True
        spot = self.spot_for(eid, other, limits, feet)
        return spot is not None and (spot == self.at[eid] or self.go(eid, spot, feet))

    def toward(self, eid: str, other: str, feet: int) -> Point | None:
        """As far as ``feet`` go on the way to ``other``; ``None`` when stuck."""
        if eid not in self.at or other not in self.at:
            return None
        near, there = self.spots(eid, feet), self.at[other]
        foes, taken = self._others(eid)

        def there_now(spot: Point) -> bool:
            return spot not in taken and self.in_range(eid, other, self.move.melee, spot)

        found = _search(
            self.place,
            self.at[eid],
            None,
            foes,
            self.move.slow,
            there_now,
            (there, self.move.melee),
        )
        goal = next(reversed(found))
        if there_now(goal):  # the spot in reach nearest the last corner it can get round
            for corner in reversed(_trail(found, goal)):
                best = min(near, key=lambda s: (apart(s, corner), near[s]))
                if corner in near or self.place.sees(best, corner):
                    break
        else:  # no way there, or no room next to them: as near as the ground allows
            best = min(near, key=lambda s: (apart(s, there), near[s]))
        return best if best != self.at[eid] else None

    def away(self, eid: str, feet: int) -> Point | None:
        """The spot within ``feet`` farthest from every foe; ``None`` when no spot is a foot
        farther than this one."""
        foes, near = self.facing(eid), self.spots(eid, feet)
        if not foes or not near:
            return None

        best = max(near, key=lambda s: (self.gap(s, eid, foes), -near[s]))
        farther = self.gap(best, eid, foes) - self.gap(self.at[eid], eid, foes)
        return best if farther >= 1 else None

    def gap(self, spot: Point, eid: str, foes: Sequence[Point] | None = None) -> float:
        """Feet from ``spot`` to the nearest of those against ``eid``."""
        against = self.facing(eid) if foes is None else foes
        return min((apart(spot, foe) for foe in against), default=math.inf)

    def facing(self, eid: str) -> list[Point]:
        """Where the other side stands."""
        side = eid in self.party
        return [s for e, s in self.standing().items() if (e in self.party) != side]

    def covers(self, eid: str, feet: int) -> dict[str, Point]:
        """What ``eid`` can get behind within ``feet``, by name, and the spot that has cover
        from the most foes there: the nearest of the best."""
        foes = self.facing(eid)
        best: dict[str, tuple[int, Point]] = {}
        for spot in self.spots(eid, feet):
            if spot not in self.place.by_cover:
                continue
            behind = [
                name
                for foe in foes
                if self.place.sees(spot, foe) and (name := self.place.cover(spot, foe))
            ]
            for name in set(behind):
                if behind.count(name) > best.get(name, (0, spot))[0]:
                    best[name] = behind.count(name), spot
        return {name: spot for name, (_, spot) in best.items()}

    def tops(self, eid: str, feet: int) -> dict[str, Point]:
        """What ``eid`` can climb onto within ``feet``, by name, and the nearest spot there."""
        out: dict[str, Point] = {}
        for spot in self.spots(eid, feet):
            name = self.on(spot)
            if name is not None and name != self.on(self.at[eid]):
                out.setdefault(name, spot)
        return out

    def on(self, spot: Point) -> str | None:
        """The name of what lifts someone at ``spot``, if anything does."""
        if self.place.lifted(spot) < STEP:
            return None
        return next((t.name for t in self.place.things if t.low and _inside(*spot, t.shape)), None)


Found = dict[Point, tuple[float, Point]]


def _search(
    place: Place,
    start: Point,
    limit: float | None,
    barred: Collection[Point],
    slow: int,
    goal: Callable[[Point], bool] | None = None,
    aim: tuple[Point, float] | None = None,
) -> Found:
    """The feet of walking to every spot within ``limit``, nearest first, and the corner
    before it on the way; ``goal`` ends the search at the first spot it holds for, and ``aim``,
    a spot and how near it the goal lies, makes it look that way first. A straight
    walk over open ground is measured straight; round a corner the sixteen directions come
    within 3 percent of the shortest way."""
    found: Found = {}
    queue: list[tuple[float, float, Point, Point]] = [(0.0, 0.0, start, start)]
    shut, hard, rough = place.shut, place.hard, place.rough
    wide, deep = place.size
    best = {start: 0.0}
    while queue:
        _, cost, here, came = heapq.heappop(queue)
        if here in found:
            continue
        found[here] = (cost, came)
        if goal is not None and goal(here):
            break
        x, y = here
        for dx, dy, far in _WAYS:
            to = (x + dx, y + dy)
            if to in found or not (0 <= to[0] <= wide and 0 <= to[1] <= deep):
                continue
            if to in shut or to in barred:
                continue
            if abs(dx) + abs(dy) > 1 and any(p in shut or p in barred for p in _cut(x, y, dx, dy)):
                continue
            # From the last corner when nothing is between, else one step on from here.
            last, total = here, cost + far * (slow if to in hard or here in hard else 1)
            known = best.get(to, math.inf)
            if came != here:
                straight = found[came][0] + apart(came, to)
                if straight >= known:
                    continue  # and one step on from here is no shorter
                if straight <= total and _clear(came, to, rough, barred):
                    last, total = came, straight
            if (limit is None or total <= limit) and total < known:
                best[to] = total
                ahead = max(0.0, apart(to, aim[0]) - aim[1]) if aim is not None else 0.0
                heapq.heappush(queue, (total + ahead, total, to, last))
    return found


def _cut(x: int, y: int, dx: int, dy: int) -> tuple[Point, Point]:
    """The two spots a slanting step passes between."""
    if abs(dx) == abs(dy):
        return (x + dx, y), (x, y + dy)
    if abs(dx) == 2:
        return (x + dx // 2, y), (x + dx // 2, y + dy)
    return (x, y + dy // 2), (x + dx, y + dy // 2)


@lru_cache(maxsize=20_000)
def _line(dx: int, dy: int) -> tuple[Point, ...]:
    """The whole feet a straight walk of ``dx`` and ``dy`` touches, counted from its start."""
    count = max(abs(dx), abs(dy))
    spots: dict[Point, None] = {}
    for n in range(count + 1):
        x, y = dx * n / count, dy * n / count
        spots[math.floor(x), math.floor(y)] = spots[math.ceil(x), math.ceil(y)] = None
    return tuple(spots)


def _clear(a: Point, b: Point, rough: Collection[Point], barred: Collection[Point]) -> bool:
    """Whether a straight walk from ``a`` to ``b`` crosses only open, easy ground."""
    x, y = a
    for dx, dy in _line(b[0] - x, b[1] - y):
        spot = (x + dx, y + dy)
        if spot in rough or spot in barred:
            return False
    return True


def _trail(found: Found, spot: Point) -> list[Point]:
    way = [spot]
    while found[way[-1]][1] != way[-1]:
        way.append(found[way[-1]][1])
    return way[::-1]
