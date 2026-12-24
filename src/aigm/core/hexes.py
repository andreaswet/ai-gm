"""Hex-grid geometry for boards made of hexes (D-123).

Hexes are flat-topped and laid out in columns; every odd column sits half a hex lower
("odd-q"). A hex is ``(column, row)`` from the top left, counted from 0, and is named like
a square (``D8``: column letter, row number from 1). The six facings are counted clockwise
from north: 0 north, 1 north-east, 2 south-east, 3 south, 4 south-west, 5 north-west.

Core knows only the geometry and which hexes are open. What a facing, an arc or a range
means is the ruleset's.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

from aigm.core.board import BLOCKED, OPEN, BoardError, parse_square, square_name

Hex = tuple[int, int]
Cube = tuple[int, int, int]

FACINGS = ("north", "north-east", "south-east", "south", "south-west", "north-west")
_CUBE_STEPS: tuple[Cube, ...] = (
    (0, -1, 1),
    (1, -1, 0),
    (1, 0, -1),
    (0, 1, -1),
    (-1, 1, 0),
    (-1, 0, 1),
)
MAX_SIDE = 26

hex_name = square_name
parse_hex = parse_square


def to_cube(h: Hex) -> Cube:
    col, row = h
    r = row - (col - (col & 1)) // 2
    return col, r, -col - r


def from_cube(c: Cube) -> Hex:
    q, r, _ = c
    return q, r + (q - (q & 1)) // 2


def distance(a: Hex, b: Hex) -> int:
    """Hexes between two hexes, counting each step once."""
    ca, cb = to_cube(a), to_cube(b)
    return max(abs(x - y) for x, y in zip(ca, cb, strict=True))


def neighbour(h: Hex, facing: int) -> Hex:
    """The hex next to ``h`` in the direction ``facing`` (0-5, wrapping)."""
    q, r, s = to_cube(h)
    dq, dr, ds = _CUBE_STEPS[facing % 6]
    return from_cube((q + dq, r + dr, s + ds))


def neighbours(h: Hex) -> list[Hex]:
    """The six hexes around ``h``, in facing order."""
    return [neighbour(h, f) for f in range(6)]


def turn(facing: int, faces: int) -> int:
    """The facing after turning ``faces`` hex faces clockwise (negative: anticlockwise)."""
    return (facing + faces) % 6


def _round(q: float, r: float, s: float) -> Cube:
    rq, rr, rs = round(q), round(r), round(s)
    dq, dr, ds = abs(rq - q), abs(rr - r), abs(rs - s)
    if dq > dr and dq > ds:
        rq = -rr - rs
    elif dr > ds:
        rr = -rq - rs
    else:
        rs = -rq - rr
    return int(rq), int(rr), int(rs)


def nearest(q: float, r: float) -> Hex:
    """The hex a spot lies in, given in hex steps along the column and row axes."""
    return from_cube(_round(q, r, -q - r))


def line(a: Hex, b: Hex) -> list[Hex]:
    """The hexes on the straight line from ``a`` to ``b``, both ends included."""
    n = distance(a, b)
    if n == 0:
        return [a]
    ca, cb = to_cube(a), to_cube(b)
    nudge = (1e-6, 2e-6, -3e-6)  # a line along a hex edge picks one side, always the same
    out = []
    for i in range(n + 1):
        t = i / n
        point = [x + (y - x) * t + e for x, y, e in zip(ca, cb, nudge, strict=True)]
        out.append(from_cube(_round(*point)))
    return out


def _centre(h: Hex) -> tuple[float, float]:
    col, row = h
    return 1.5 * col, math.sqrt(3) * (row + 0.5 * (col & 1))


def offset(a: Hex, b: Hex) -> tuple[float, float]:
    """How far ``b`` lies east and south of ``a``, counted in hexes from north to south."""
    (ax, ay), (bx, by) = _centre(a), _centre(b)
    return (bx - ax) / math.sqrt(3), (by - ay) / math.sqrt(3)


def reach(a: Hex, east: float, south: float) -> Hex:
    """The hex that lies so far from ``a``: what :func:`offset` gives, backwards."""
    q, r, _ = to_cube(a)
    across = east * math.sqrt(3) / 1.5
    return nearest(q + across, r + south - across / 2)


def bearing(a: Hex, b: Hex) -> float:
    """Degrees clockwise from north of ``b`` seen from ``a`` (0 when they are the same)."""
    (ax, ay), (bx, by) = _centre(a), _centre(b)
    if (ax, ay) == (bx, by):
        return 0.0
    return math.degrees(math.atan2(bx - ax, ay - by)) % 360


def describe(board: HexBoard, markers: dict[str, tuple[Hex, int]], names: dict[str, str]) -> str:
    """The hex board as text for the AI: its size, what is blocked, and each marker."""
    last = chr(ord("A") + board.width - 1)
    blocked: dict[str, list[str]] = {}
    for h in board.hexes():
        if not board.is_open(h):
            blocked.setdefault(board.tag(h) or "", []).append(hex_name(h))
    where = [
        f"{names.get(eid, eid)} at {hex_name(at)} facing {FACINGS[facing % 6]}"
        for eid, (at, facing) in markers.items()
    ]
    return "\n".join(
        [
            f"Hex board: {board.width} by {board.height} flat-topped hexes, columns A-{last} "
            f"left to right (odd columns half a hex lower), rows 1-{board.height} top to "
            "bottom; facings north, north-east, south-east, south, south-west, north-west.",
            " ".join(
                f"Blocked{f' by {name}' if name else ''}: {', '.join(at)}."
                for name, at in (blocked or {"": ["none"]}).items()
            ),
            "; ".join(where) + ".",
        ]
    )


@dataclass(frozen=True)
class HexBoard:
    """A board of hexes as a text grid, one character per hex: ``rows[y][x]`` is hex
    ``(x, y)``, drawn as if odd columns were not shifted. ``#`` is blocked, ``.`` open;
    other characters name a tag in ``tags`` (a reef, a shore). ``closed`` lists the tag names
    that block a hex as ``#`` does."""

    rows: tuple[str, ...]
    tags: dict[str, str] = field(default_factory=dict)
    closed: tuple[str, ...] = ()

    @property
    def width(self) -> int:
        return len(self.rows[0])

    @property
    def height(self) -> int:
        return len(self.rows)

    def inside(self, h: Hex) -> bool:
        return 0 <= h[0] < self.width and 0 <= h[1] < self.height

    def hexes(self) -> list[Hex]:
        """Every hex, row by row from the north-west."""
        return [(x, y) for y in range(self.height) for x in range(self.width)]

    def is_open(self, h: Hex) -> bool:
        if not self.inside(h) or self.rows[h[1]][h[0]] == BLOCKED:
            return False
        return self.tag(h) not in self.closed

    def tag(self, h: Hex) -> str | None:
        if not self.inside(h):
            return None
        return self.tags.get(self.rows[h[1]][h[0]])

    def to_json(self) -> dict[str, object]:
        closed = {"closed": list(self.closed)} if self.closed else {}
        return {"rows": list(self.rows), "tags": dict(self.tags), **closed}

    @classmethod
    def from_json(cls, data: dict[str, object]) -> HexBoard:
        rows, tags, closed = data["rows"], data.get("tags") or {}, data.get("closed") or ()
        return parse_hex_board(list(rows), dict(tags), tuple(closed))  # type: ignore[call-overload]


def parse_hex_board(
    grid: str | Sequence[str], tags: dict[str, str] | None = None, closed: Sequence[str] = ()
) -> HexBoard:
    """A checked hex board: rectangular, at most 26 by 26, known characters only."""
    rows = [r.strip() for r in (grid.splitlines() if isinstance(grid, str) else grid)]
    rows = [r for r in rows if r]
    tags = dict(tags or {})
    if not rows or len({len(r) for r in rows}) != 1:
        raise BoardError("a hex board needs equal rows")
    if len(rows) > MAX_SIDE or len(rows[0]) > MAX_SIDE:
        raise BoardError(f"a hex board is at most {MAX_SIDE} by {MAX_SIDE}")
    for char in tags:
        if len(char) != 1 or char in (OPEN, BLOCKED) or char.isspace():
            raise BoardError(f"hex board tag {char!r} must be one other character")
    known = {OPEN, BLOCKED, *tags}
    unknown = sorted({c for r in rows for c in r} - known)
    if unknown:
        raise BoardError(f"hex board has unknown characters {unknown}")
    return HexBoard(tuple(rows), tags, tuple(closed))
