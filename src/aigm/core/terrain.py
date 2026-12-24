"""The fine chart under a world map: exact points and ways across open water (D-238).

A chart is a grid of small square cells laid over a :class:`~aigm.core.worldmap.WorldMap`.
Each cell holds the map's own character for the land there. The chart's north-west corner is
the middle of hex ``(0, 0)``. A point is ``(x, y)`` in whole decimetres from that corner, x to
the east and y to the south, so positions are exact and replay the same.
"""

from __future__ import annotations

import heapq
import math
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from functools import cached_property, partial
from itertools import pairwise

Point = tuple[int, int]
Cell = tuple[int, int]

DM = 10
"""Decimetres in a metre."""
_BLOCK = 4
"""Cells a side of the blocks the first, rough search goes over."""
_REACHES = (2, 8)
"""How many blocks around the rough way the fine search looks in, before it looks everywhere."""
_STEPS = tuple(
    (dx, dy, 14 if dx and dy else 10) for dx in (-1, 0, 1) for dy in (-1, 0, 1) if dx or dy
)


def distance(a: Point, b: Point) -> int:
    """How far it is from ``a`` to ``b``, in whole decimetres."""
    return math.isqrt((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2)


def along(way: Sequence[Point], gone: int) -> Point:
    """The point ``gone`` decimetres along ``way``, or its end."""
    for a, b in pairwise(way):
        leg = distance(a, b)
        if gone < leg:
            return a[0] + (b[0] - a[0]) * gone // leg, a[1] + (b[1] - a[1]) * gone // leg
        gone -= leg
    return way[-1]


def bearing(a: Point, b: Point) -> float:
    """The compass bearing from ``a`` to ``b`` in degrees, 0 for north."""
    return math.degrees(math.atan2(b[0] - a[0], a[1] - b[1])) % 360


@dataclass(frozen=True)
class Terrain:
    width: int
    height: int
    cell: int
    """How long a cell's side is, in decimetres."""
    unit: float
    """How many decimetres make one of the map's units, such as a mile."""
    costs: bytes
    """What a step into each cell costs a ship, row by row from the north-west; 0 is land."""

    def cell_at(self, p: Point) -> Cell | None:
        x, y = p[0] // self.cell, p[1] // self.cell
        return (x, y) if 0 <= x < self.width and 0 <= y < self.height else None

    def middle(self, c: Cell) -> Point:
        return c[0] * self.cell + self.cell // 2, c[1] * self.cell + self.cell // 2

    def is_water(self, p: Point) -> bool:
        c = self.cell_at(p)
        return c is not None and self.costs[c[1] * self.width + c[0]] > 0

    def open(self, a: Point, b: Point) -> bool:
        """Whether the straight line from ``a`` to ``b`` crosses only cells of water."""
        (ax, ay), (bx, by) = sorted((a, b))
        side, dx, dy = self.cell, bx - ax, by - ay
        for column in range(ax // side, bx // side + 1):
            edges = (max(ax, column * side), min(bx, (column + 1) * side)) if dx else (ax, ax)
            rows = [(ay * dx + (x - ax) * dy) // (dx * side) for x in edges] if dx else []
            top, bottom = sorted(rows or (ay // side, by // side))
            for row in range(top, bottom + 1):
                if not (0 <= column < self.width and 0 <= row < self.height):
                    return False
                if not self.costs[row * self.width + column]:
                    return False
        return True

    def around(self, p: Point, reach: int) -> dict[str, object]:
        """The cells up to ``reach`` cells from the one ``p`` is in: ``rows`` of what a step
        into each costs, north row first (0 is land, 1 open water, more a reef; beyond the
        chart is open water), and ``at``, how far ``p`` is into them, in cells to the east
        and to the south."""
        cx, cy = p[0] // self.cell - reach, p[1] // self.cell - reach
        side = range(2 * reach + 1)

        def cost(x: int, y: int) -> int:
            on = 0 <= x < self.width and 0 <= y < self.height
            return self.costs[y * self.width + x] if on else 1

        return {
            "rows": [[cost(cx + x, cy + y) for x in side] for y in side],
            "at": [round(p[0] / self.cell - cx, 3), round(p[1] / self.cell - cy, 3)],
        }

    def berth(self, p: Point, reach: int) -> Point | None:
        """``p`` itself on water, else the middle of the water cell nearest to it, at most
        ``reach`` decimetres off, or ``None``."""
        if self.is_water(p):
            return p
        cx, cy = p[0] // self.cell, p[1] // self.cell
        best: tuple[int, Point] | None = None
        for ring in range(reach // self.cell + 2):
            if best is not None and (ring - 1) * self.cell > best[0]:
                break  # every cell further out is further away
            for y in range(cy - ring, cy + ring + 1):
                step = 1 if abs(y - cy) == ring else 2 * ring
                for x in range(cx - ring, cx + ring + 1, step or 1):
                    spot = self.middle((x, y))
                    if self.is_water(spot):
                        found = (distance(p, spot), spot)
                        best = found if best is None else min(best, found)
        return best[1] if best is not None and best[0] <= reach else None

    def path(self, start: Point, end: Point) -> tuple[Point, ...] | None:
        """A short way by water from ``start`` to ``end``: the turning points, both ends
        included. It never crosses land and keeps off costly water such as reefs where it
        can. ``None`` when an end is not on water or there is no way."""
        a, b = self.cell_at(start), self.cell_at(end)
        if a is None or b is None or not (self.is_water(start) and self.is_water(end)):
            return None
        if a == b:
            return (start, end)
        across = self._blocks.across
        ends = [c[1] // _BLOCK * across + c[0] // _BLOCK for c in (a, b)]
        rough = _search(across, ends[0], ends[1], self._blocks.steps)
        if rough is None:
            return None  # blocks let through all that cells do, so there is no way at all
        first, last = a[1] * self.width + a[0], b[1] * self.width + b[0]
        cells = None
        for reach in (*_REACHES, None):
            near = None if reach is None else self._near(rough, reach)
            steps = partial(self._steps, near)
            if (cells := _search(self.width, first, last, steps)) is not None:
                break
        if cells is None:
            return None
        turns = self._straighten([(i % self.width, i // self.width) for i in cells])
        # The first and last cells' middles stay in the way: a straight line from anywhere
        # else in those cells to the next turn might clip land beside them.
        way = [start, *map(self.middle, turns), end]
        return tuple(p for i, p in enumerate(way) if i == 0 or p != way[i - 1])

    def _steps(self, near: bytearray | None, here: int) -> Iterator[tuple[int, int]]:
        """The cells a ship can go to from one, with what each step costs. A slanting step
        needs both cells beside it open. ``near`` keeps to flagged blocks."""
        costs, width, across = self.costs, self.width, self._blocks.across
        x, y = here % width, here // width
        for dx, dy, step in _STEPS:
            nx, ny = x + dx, y + dy
            if not (0 <= nx < width and 0 <= ny < self.height):
                continue
            there = ny * width + nx
            if not costs[there] or (near and not near[ny // _BLOCK * across + nx // _BLOCK]):
                continue
            if step == 10 or (costs[there - dx] and costs[here + dx]):
                yield there, step * costs[there]

    @cached_property
    def _blocks(self) -> _Blocks:
        return _Blocks.of(self)

    def _near(self, rough: list[int], reach: int) -> bytearray:
        """A flag per block: whether it lies within ``reach`` blocks of the rough way."""
        across, down = self._blocks.across, self._blocks.down
        near = bytearray(across * down)
        for i in rough:
            x, y = i % across, i // across
            left, right = max(0, x - reach), min(across, x + reach + 1)
            for row in range(max(0, y - reach), min(down, y + reach + 1)):
                near[row * across + left : row * across + right] = b"\1" * (right - left)
        return near

    def _straighten(self, cells: list[Cell]) -> list[Cell]:
        """The way with every turn left out that a straight line can do without, on water no
        costlier than what lay between."""

        def clear(j: int) -> bool:
            between = cells[i + 1 : j]
            most = max((self.costs[y * self.width + x] for x, y in between), default=255)
            return self._clear(cells[i], cells[j], most)

        out, i, last = [cells[0]], 0, len(cells) - 1
        while i < last:
            low, step = i + 1, 1
            while low + step <= last and clear(low + step):
                low, step = low + step, step * 2
            high = min(low + step, last)
            while low < high:
                mid = (low + high + 1) // 2
                low, high = (mid, high) if clear(mid) else (low, mid - 1)
            out.append(cells[low])
            i = low
        return out

    def _clear(self, a: Cell, b: Cell, most: int) -> bool:
        """Whether a ship can sail straight from the middle of ``a`` to the middle of ``b``:
        no land touches the line, not even at a corner, and between the two no water costs
        more than ``most``."""
        costs, width = self.costs, self.width
        (x, y), dx, dy = a, abs(b[0] - a[0]), abs(b[1] - a[1])
        sx, sy = (1 if b[0] > a[0] else -1), (1 if b[1] > a[1] else -1)
        side = dx - dy
        while True:
            if (x, y) == b:
                return costs[y * width + x] > 0
            if not 0 < costs[y * width + x] <= (255 if (x, y) == a else most):
                return False
            if side == 0:  # through a corner: both cells beside it must be open
                if not 0 < costs[y * width + x + sx] <= most:
                    return False
                if not 0 < costs[(y + sy) * width + x] <= most:
                    return False
                x, y, side = x + sx, y + sy, side + 2 * (dx - dy)
            elif side > 0:
                x, side = x + sx, side - 2 * dy
            else:
                y, side = y + sy, side + 2 * dx


@dataclass(frozen=True)
class _Blocks:
    """The chart in blocks of cells, for a first, rough search."""

    across: int
    down: int
    costs: bytearray
    """The cheapest water in each block, or 0 with none."""
    east: bytearray
    """1 where water joins a block to the next one east."""
    south: bytearray

    @classmethod
    def of(cls, chart: Terrain) -> _Blocks:
        width, height, costs = chart.width, chart.height, chart.costs
        across, down = -(-width // _BLOCK), -(-height // _BLOCK)
        blocks = cls(across, down, *(bytearray(across * down) for _ in range(3)))
        for y in range(height):
            row, line = y // _BLOCK * across, costs[y * width : (y + 1) * width]
            below = costs[(y + 1) * width : (y + 2) * width] if y % _BLOCK == _BLOCK - 1 else b""
            for x in range(0, width, _BLOCK):
                part, i = line[x : x + _BLOCK], row + x // _BLOCK
                if not any(part):
                    continue
                cheap = min(filter(None, part))
                blocks.costs[i] = min(blocks.costs[i] or cheap, cheap)
                if all(line[x + _BLOCK - 1 : x + _BLOCK + 1]) and x + _BLOCK < width:
                    blocks.east[i] = 1
                if any(a and b for a, b in zip(part, below[x : x + _BLOCK], strict=False)):
                    blocks.south[i] = 1
        return blocks

    def steps(self, here: int) -> Iterator[tuple[int, int]]:
        """The blocks water joins to one, with what each step costs."""
        for dx, dy, step in _STEPS:
            there = here + dy * self.across + dx
            if step == 10:
                joined = self._joined(here, dx, dy)
            else:  # slanting: round both sides, so the rough way is no longer than the fine
                joined = (
                    self._joined(here, dx, 0)
                    and self._joined(here, 0, dy)
                    and self._joined(here + dx, 0, dy)
                    and self._joined(here + dy * self.across, dx, 0)
                )
            if joined:
                yield there, step * self.costs[there]

    def _joined(self, here: int, dx: int, dy: int) -> int:
        """Whether water joins a block to the one beside it. The map's edges join nothing."""
        i = here + min(dx, 0) + min(dy, 0) * self.across
        if dx:
            return self.east[i] if dx > 0 or here % self.across else 0
        return self.south[i] if i >= 0 else 0


def _search(
    width: int, start: int, end: int, steps: Callable[[int], Iterable[tuple[int, int]]]
) -> list[int] | None:
    """The cheapest way over a grid (A*), as cell numbers."""
    tx, ty = end % width, end // width
    best = {start: 0}
    came: dict[int, int] = {}
    done: set[int] = set()
    queue = [(0, start)]
    while queue:
        _, here = heapq.heappop(queue)
        if here == end:
            break
        if here in done:
            continue
        done.add(here)
        so_far = best[here]
        for there, cost in steps(here):
            total = so_far + cost
            if there not in best or total < best[there]:
                best[there], came[there] = total, here
                ax, ay = abs(there % width - tx), abs(there // width - ty)
                left = 10 * max(ax, ay) + 4 * min(ax, ay)
                heapq.heappush(queue, (total + left, there))
    else:
        return None
    way = [end]
    while way[-1] != start:
        way.append(came[way[-1]])
    return way[::-1]
