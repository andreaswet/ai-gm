"""Who can see whom on a fight board: over heights, floors, edges and objects (D-236).

The line runs from two levels above one creature's ground (its head) to two levels above the
other's. Whatever reaches up to the line blocks it. Whatever reaches to one level below it,
or to the line down to the target's feet, hides part of the target. So a half wall anywhere
between two on level ground hides part of both, and from high up only one near the target
does. An object the target stands in, such as a bush, hides part of it too, never all.
Worked out in exact fractions, so a fight replays the same.
What a name on the board hides comes from the ruleset, as :class:`aigm.core.board.Ways`.
"""

from __future__ import annotations

from collections.abc import Collection
from fractions import Fraction
from typing import NamedTuple

from aigm.core.board import BLOCKED, PLAIN, Board, Square, Ways, at_floor, column, floor_of

HEAD = 2
"""Levels from the ground to a creature's head: about a square's side."""


class Sight(NamedTuple):
    """How well someone sees a target, worst last: ``clear``, ``partly`` or ``blocked``."""

    state: str = "clear"
    by: str = ""
    """What is in the way, in plain words."""


CLEAR = Sight()
_WORSE = {"clear": 0, "partly": 1, "blocked": 2}


class Crossing(NamedTuple):
    x: int
    y: int
    enters: Fraction
    leaves: Fraction


class Rays(NamedTuple):
    """How many levels up the sight passes over a square, or a line between two."""

    low: Fraction
    high: Fraction
    part: Fraction
    """What reaches up to here hides part of the target."""


def _badness(sight: Sight) -> int:
    return _WORSE[sight.state]


def crossings(a: Square, b: Square) -> list[Crossing]:
    """The squares the straight line between the centres of ``a`` and ``b`` passes through,
    ends included, each with the parts of the way (0 to 1) where the line enters and leaves
    it. A line that only touches a square's corner doesn't count it."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    sx, sy = (dx > 0) - (dx < 0), (dy > 0) - (dy < 0)
    nx, ny = abs(dx), abs(dy)
    x, y = a[:2]
    found: list[Crossing] = []
    since = Fraction(0)
    ix = iy = 0  # vertical and horizontal grid lines crossed so far
    while ix < nx or iy < ny:
        across = Fraction(2 * ix + 1, 2 * nx) if ix < nx else Fraction(2)
        down = Fraction(2 * iy + 1, 2 * ny) if iy < ny else Fraction(2)
        now = min(across, down)
        found.append(Crossing(x, y, since, now))
        if across == now:
            x, ix = x + sx, ix + 1
        if down == now:  # both at once goes through a corner, straight to the diagonal square
            y, iy = y + sy, iy + 1
        since = now
    found.append(Crossing(x, y, since, Fraction(1)))
    return found


def look(
    board: Board, a: Square, b: Square, ways: Ways = PLAIN, others: Collection[Square] = ()
) -> Sight:
    """How well a creature on ``a`` sees one on ``b``. ``others`` are squares where someone
    stands: they hide part of whoever is behind them, never all."""
    if a == b:
        return CLEAR
    start, end = board.level(a) + HEAD, board.level(b) + HEAD

    def rays(*parts: Fraction) -> Rays:
        heads = [start + (end - start) * part for part in parts]
        feet = [start + (end - HEAD - start) * part for part in parts]
        return Rays(min(heads), max(heads), min(min(heads) - 1, *feet))

    way = crossings(a, b)
    worst = CLEAR
    for n, here in enumerate(way):
        ray = rays(here.enters, here.leaves)
        if 0 < n < len(way) - 1:
            found = _in_square(board, here, ray, ways, others)
        else:
            beyond = way[1 if n == 0 else -2] if len(way) > 1 else None
            found = _through_floor(board, here, ray, a if n == 0 else b, beyond)
            thing = board.objects.get(b) if n else None  # what the target stands in
            if thing and _thing(board, thing.name, board.level(b), ray, ways) != CLEAR:
                found = max(found, Sight("partly", _named(thing.name)), key=_badness)
        worst = max(worst, found, key=_badness)
        if n + 1 < len(way):
            found = _at_lines(board, here, way[n + 1], rays(here.leaves), ways)
            worst = max(worst, found, key=_badness)
        if worst.state == "blocked":
            return worst
    return worst


def _behind(ray: Rays, base: int, top: int, by: str) -> Sight:
    """What something from level ``base`` up to ``top`` does to the sight past it."""
    if ray.high < base or ray.part > top:
        return CLEAR
    return Sight("blocked" if ray.low <= top else "partly", by)


def _named(name: str) -> str:
    return ("an " if name[0] in "aeiou" else "a ") + name.replace("_", " ")


def _thing(board: Board, name: str | None, base: int, ray: Rays, ways: Ways) -> Sight:
    kind = board.kind(name)
    if name is None or kind not in ways.tall:
        return CLEAR
    sight = _behind(ray, base, base + ways.tall[kind], _named(name))
    return Sight("partly", sight.by) if sight.state == "blocked" and kind in ways.thin else sight


def _in_square(
    board: Board,
    here: Crossing,
    ray: Rays,
    ways: Ways,
    others: Collection[Square],
) -> Sight:
    """What a square between the two does: its ground, its floors and what stands on them."""
    worst = CLEAR
    squares = column(board, here.x, here.y)
    for n, square in enumerate(squares):
        base = board.level(square)
        if board.char(square) == BLOCKED:  # solid up to the next floor, or all the way up
            above = board.level(squares[n + 1]) if n + 1 < len(squares) else None
            if (n == 0 or ray.high >= base) and (above is None or ray.low < above):
                return Sight("blocked", "a wall")
        # The ground is solid all the way down; a floor above it is thin.
        ground = _behind(ray, base if floor_of(square) else 0, base, "higher ground")
        thing = board.objects.get(square)
        found = [ground, _thing(board, thing.name if thing else None, base, ray, ways)]
        if square in others and _behind(ray, base, base + HEAD, "") != CLEAR:
            found.append(Sight("partly", "someone"))
        worst = max(worst, *found, key=_badness)
    return worst


def _through_floor(
    board: Board,
    here: Crossing,
    ray: Rays,
    square: Square,
    beyond: Crossing | None,
) -> Sight:
    """Whether a floor above the ground cuts the line where one of the two stands. Someone at
    a floor's edge can lean over it, so their own floor counts only when it goes on."""
    for floor in column(board, here.x, here.y)[1:]:
        if floor == square and beyond is not None:
            on = at_floor(beyond.x, beyond.y, floor_of(floor))
            if board.char(on) is None:
                continue
        if ray.low <= board.level(floor) <= ray.high:
            return Sight("blocked", "a floor")
    return CLEAR


def _at_lines(board: Board, a: Crossing, b: Crossing, ray: Rays, ways: Ways) -> Sight:
    """What stands on the line between two squares the sight passes.
    Through a corner, the sight takes the clearer way round it."""
    if a.x == b.x or a.y == b.y:
        return _at_line(board, (a.x, a.y), (b.x, b.y), ray, ways)
    rounds = []
    for corner in ((b.x, a.y), (a.x, b.y)):
        first = _at_line(board, (a.x, a.y), corner, ray, ways)
        second = _at_line(board, corner, (b.x, b.y), ray, ways)
        rounds.append(max(first, second, key=_badness))
    return min(rounds, key=_badness)


def _at_line(board: Board, a: tuple[int, int], b: tuple[int, int], ray: Rays, ways: Ways) -> Sight:
    worst = CLEAR
    if not board.edges:
        return worst
    for n in range(board.top_floor + 1):
        sides = (at_floor(*a, n), at_floor(*b, n))
        name = board.edge(*sides)
        if name is None:
            continue
        base = max(board.level(side) for side in sides if board.char(side) is not None)
        worst = max(worst, _thing(board, name, base, ray, ways), key=_badness)
    return worst
