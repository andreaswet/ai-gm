"""The fine chart under a world map: exact points and ways across open water (D-238).

A chart is a grid of small square cells laid over a :class:`~aigm.core.worldmap.WorldMap`.
Each cell holds the map's own character for the land there. The chart's north-west corner is
the middle of hex ``(0, 0)``. A point is ``(x, y)`` in whole decimetres from that corner, x to
the east and y to the south, so positions are exact and replay the same.
"""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass
from functools import cached_property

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
        across = self._rough[1]
        ends = [c[1] // _BLOCK * across + c[0] // _BLOCK for c in (a, b)]
        blocks = _search(self._rough, ends[0], ends[1], None)
        if blocks is None:
            return None  # any water in a block opens it, so there is no fine way either
        grid = (self.costs, self.width, self.height)
        first, last = a[1] * self.width + a[0], b[1] * self.width + b[0]
        cells = None
        for reach in (*_REACHES, None):
            near = None if reach is None else self._near(blocks, reach)
            if (cells := _search(grid, first, last, near)) is not None:
                break
        if cells is None:
            return None
        turns = self._straighten([(i % self.width, i // self.width) for i in cells])
        # The first and last cells' middles stay in the way: a straight line from anywhere
        # else in those cells to the next turn might clip land beside them.
        way = [start, *map(self.middle, turns), end]
        return tuple(p for i, p in enumerate(way) if i == 0 or p != way[i - 1])

    @cached_property
    def _rough(self) -> tuple[bytes | bytearray, int, int]:
        """The grid of blocks: the cost of the cheapest water in each, or 0 with none."""
        across, down = -(-self.width // _BLOCK), -(-self.height // _BLOCK)
        # A bit per cost (8 stands for 8 and up), so a block's bits join with ``|``.
        water = self.costs.translate(bytes([0] + [1 << min(c, 8) - 1 for c in range(1, 256)]))
        cheapest = bytes([0] + [(bits & -bits).bit_length() for bits in range(1, 256)])
        out = bytearray()
        for top in range(down):
            row = 0
            for y in range(top * _BLOCK, min((top + 1) * _BLOCK, self.height)):
                line = water[y * self.width : (y + 1) * self.width]
                row |= int.from_bytes(line.ljust(across * _BLOCK, b"\0"), "little")
            row |= row >> 16
            row |= row >> 8
            out += row.to_bytes(across * _BLOCK, "little")[::_BLOCK]
        return out.translate(cheapest), across, down

    def _near(self, blocks: list[int], reach: int) -> bytearray:
        """A flag per block: whether it lies within ``reach`` blocks of the rough way."""
        _, across, down = self._rough
        near = bytearray(across * down)
        for i in blocks:
            x, y = i % across, i // across
            left, right = max(0, x - reach), min(across, x + reach + 1)
            for row in range(max(0, y - reach), min(down, y + reach + 1)):
                near[row * across + left : row * across + right] = b"\1" * (right - left)
        return near

    def _straighten(self, cells: list[Cell]) -> list[Cell]:
        """The way with every turn left out that a straight line can do without."""
        out, i, last = [cells[0]], 0, len(cells) - 1
        while i < last:
            low, step = i + 1, 1
            while low + step <= last and self._clear(cells[i], cells[low + step]):
                low, step = low + step, step * 2
            high = min(low + step, last)
            while low < high:
                mid = (low + high + 1) // 2
                low, high = (mid, high) if self._clear(cells[i], cells[mid]) else (low, mid - 1)
            out.append(cells[low])
            i = low
        return out

    def _clear(self, a: Cell, b: Cell) -> bool:
        """Whether a ship can sail straight from the middle of ``a`` to the middle of ``b``:
        no land touches the line, not even at a corner, and no water costlier than the ends."""
        costs, width = self.costs, self.width
        (x, y), dx, dy = a, abs(b[0] - a[0]), abs(b[1] - a[1])
        sx, sy = (1 if b[0] > a[0] else -1), (1 if b[1] > a[1] else -1)
        most = max(costs[y * width + x], costs[b[1] * width + b[0]])
        side = dx - dy
        while True:
            if not 0 < costs[y * width + x] <= most:
                return False
            if (x, y) == b:
                return True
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


def _search(
    grid: tuple[bytes | bytearray, int, int], start: int, end: int, near: bytearray | None
) -> list[int] | None:
    """The cheapest way over a grid of costs (A*), as cell numbers. A slanting step needs
    both cells beside it open. ``near`` limits the search to flagged blocks."""
    costs, width, height = grid
    across = -(-width // _BLOCK)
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
        x, y, so_far = here % width, here // width, best[here]
        for dx, dy, step in _STEPS:
            nx, ny = x + dx, y + dy
            if not (0 <= nx < width and 0 <= ny < height):
                continue
            there = ny * width + nx
            cost = costs[there]
            if not cost or (near is not None and not near[ny // _BLOCK * across + nx // _BLOCK]):
                continue
            if step == 14 and not (costs[y * width + nx] and costs[ny * width + x]):
                continue
            total = so_far + step * cost
            if there not in best or total < best[there]:
                best[there], came[there] = total, here
                ax, ay = abs(nx - tx), abs(ny - ty)
                left = 10 * max(ax, ay) + 4 * min(ax, ay)
                heapq.heappush(queue, (total + left, there))
    else:
        return None
    way = [end]
    while way[-1] != start:
        way.append(came[way[-1]])
    return way[::-1]
