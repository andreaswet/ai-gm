"""Square-grid fight boards from a setting pack, and the geometry on them (D-040, D-120).

A board is a text grid, one character per square. Core knows only what the fixed
characters mean for movement and sight; what a square's terrain tag does is the ruleset's.
Squares are ``(column, row)`` from the top left, counted from 0, and are named like ``D8``
(column letter, row number from 1) for the AI and the player.
"""

from __future__ import annotations

import re
import textwrap
from collections import deque
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from aigm.dice import Dice

Square = tuple[int, int]

OPEN, BLOCKED, DOOR, ASCENT, PARTY, FOES = ".", "#", "+", "^", "P", "F"
FIXED = {OPEN: None, BLOCKED: None, DOOR: "door", ASCENT: "ascent", PARTY: None, FOES: None}
"""Each fixed character and the tag it shows (doors and ascents are open squares)."""
MAX_SIDE = 26
"""At most A to Z columns and 26 rows, so every square has a short name."""
_TAG = re.compile(r"[a-z][a-z_]*")
_SQUARE = re.compile(r"([A-Za-z])([0-9]{1,2})")
_STEPS = ((0, -1), (1, 0), (0, 1), (-1, 0), (1, -1), (1, 1), (-1, 1), (-1, -1))


class BoardError(ValueError):
    """A board whose grid or tags can't be used."""


@dataclass(frozen=True)
class Board:
    id: str
    name: str
    rows: tuple[str, ...]
    tags: dict[str, str] = field(default_factory=dict)
    """Extra grid characters and the terrain tag each one names."""
    place: str | None = None
    """The place this board belongs to; ``None`` for a generic board."""
    environment: str | None = None
    """What kind of ground a generic board shows (``woods``, ``hall``); ``None`` on a place's."""
    picture: str | None = None
    """Artwork made from the grid, a file in the pack; only shown, never read (D-120)."""

    @property
    def width(self) -> int:
        return len(self.rows[0])

    @property
    def height(self) -> int:
        return len(self.rows)

    def inside(self, square: Square) -> bool:
        x, y = square
        return 0 <= x < self.width and 0 <= y < self.height

    def is_open(self, square: Square) -> bool:
        """Whether a creature can stand on or move through this square."""
        return self.inside(square) and self.rows[square[1]][square[0]] != BLOCKED

    def tag(self, square: Square) -> str | None:
        """The square's tag: a door, an ascent or a terrain tag, else ``None``."""
        if not self.inside(square):
            return None
        char = self.rows[square[1]][square[0]]
        return FIXED[char] if char in FIXED else self.tags[char]

    def starts(self, foes: bool) -> list[Square]:
        """The start squares of the party, or of the foes, row by row."""
        mark = FOES if foes else PARTY
        return [
            (x, y) for y, row in enumerate(self.rows) for x, char in enumerate(row) if char == mark
        ]

    def to_json(self) -> dict[str, object]:
        return {
            "id": self.id,
            "name": self.name,
            "rows": list(self.rows),
            "tags": dict(self.tags),
            **({"place": self.place} if self.place else {}),
            **({"environment": self.environment} if self.environment else {}),
            **({"picture": self.picture} if self.picture else {}),
        }

    @classmethod
    def from_json(cls, data: dict[str, object]) -> Board:
        return parse_board(
            str(data["id"]),
            str(data["name"]),
            list(data["rows"]),  # type: ignore[call-overload]
            dict(data.get("tags") or {}),  # type: ignore[call-overload]
            data.get("place"),  # type: ignore[arg-type]
            data.get("environment"),  # type: ignore[arg-type]
            data.get("picture"),  # type: ignore[arg-type]
        )


def parse_board(
    board_id: str,
    name: str,
    grid: str | Sequence[str],
    tags: dict[str, str] | None = None,
    place: str | None = None,
    environment: str | None = None,
    picture: str | None = None,
) -> Board:
    """A checked board: rectangular, known characters only, start squares for both sides,
    and either a place or an environment."""
    if (place is None) == (environment is None):
        raise BoardError(f"board {board_id!r} needs either a place or an environment")
    if environment is not None and _TAG.fullmatch(environment) is None:
        raise BoardError(f"board {board_id!r}: environment must be a lowercase name")
    tags = dict(tags or {})
    for char, tag in tags.items():
        if len(char) != 1 or char in FIXED or char.isspace():
            raise BoardError(f"board {board_id!r}: tag key {char!r} must be one new character")
        if not isinstance(tag, str) or _TAG.fullmatch(tag) is None:
            raise BoardError(f"board {board_id!r}: tag {tag!r} must be a lowercase name")
    if isinstance(grid, str):
        rows = [line.strip() for line in textwrap.dedent(grid).splitlines() if line.strip()]
    else:
        rows = [str(line) for line in grid]
    if not rows:
        raise BoardError(f"board {board_id!r} has an empty grid")
    if len({len(row) for row in rows}) != 1:
        raise BoardError(f"board {board_id!r}: every grid row must have the same length")
    if len(rows) > MAX_SIDE or len(rows[0]) > MAX_SIDE:
        raise BoardError(f"board {board_id!r} is larger than {MAX_SIDE} by {MAX_SIDE} squares")
    unknown = sorted({c for row in rows for c in row if c not in FIXED and c not in tags})
    if unknown:
        raise BoardError(f"board {board_id!r} uses unknown characters: {''.join(unknown)!r}")
    board = Board(board_id, name, tuple(rows), tags, place, environment, picture)
    if not board.starts(foes=False) or not board.starts(foes=True):
        raise BoardError(f"board {board_id!r} needs at least one P and one F square")
    return board


def square_name(square: Square) -> str:
    """``(3, 7)`` is ``D8``."""
    return f"{chr(ord('A') + square[0])}{square[1] + 1}"


def parse_square(name: str) -> Square | None:
    """``D8`` is ``(3, 7)``; ``None`` for anything that isn't a square name."""
    match = _SQUARE.fullmatch(name.strip())
    if match is None or int(match[2]) < 1:
        return None
    return ord(match[1].upper()) - ord("A"), int(match[2]) - 1


def steps(a: Square, b: Square) -> int:
    """Steps between two squares as the crow flies; a diagonal step counts as one."""
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]))


def _next(board: Board, square: Square, taken: Collection[Square]) -> Iterable[Square]:
    x, y = square
    for dx, dy in _STEPS:
        to = (x + dx, y + dy)
        if not board.is_open(to) or to in taken:
            continue
        if dx and dy and not (board.is_open((x + dx, y)) or board.is_open((x, y + dy))):
            continue  # no squeezing diagonally between two blocked squares
        yield to


def reach(
    board: Board, start: Square, limit: int, taken: Collection[Square] = ()
) -> dict[Square, int]:
    """Every square a creature at ``start`` can walk to in ``limit`` steps or fewer, with
    the steps it takes. ``taken`` are squares it can't pass (a standing foe)."""
    found = {start: 0}
    queue = deque([start])
    while queue:
        here = queue.popleft()
        if found[here] >= limit:
            continue
        for to in _next(board, here, taken):
            if to not in found:
                found[to] = found[here] + 1
                queue.append(to)
    return found


def path(
    board: Board, start: Square, goals: Collection[Square], taken: Collection[Square] = ()
) -> list[Square] | None:
    """The shortest walk from ``start`` to the first goal square it meets, without ``start``;
    ``[]`` when ``start`` is a goal, ``None`` when no goal can be reached."""
    if start in goals:
        return []
    came: dict[Square, Square] = {start: start}
    queue = deque([start])
    while queue:
        here = queue.popleft()
        for to in _next(board, here, taken):
            if to in came:
                continue
            came[to] = here
            if to in goals:
                walk = [to]
                while came[walk[-1]] != start:
                    walk.append(came[walk[-1]])
                return walk[::-1]
            queue.append(to)
    return None


def line(a: Square, b: Square) -> list[Square]:
    """The squares the straight line between the centres of ``a`` and ``b`` passes through,
    in order, without the two ends. A line that only touches a square's corner doesn't count
    it. Exact: it steps from one grid line crossing to the next (no sampling)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    sx, sy = (dx > 0) - (dx < 0), (dy > 0) - (dy < 0)
    nx, ny = abs(dx), abs(dy)
    x, y = a
    found: list[Square] = []
    ix = iy = 0  # vertical and horizontal grid lines crossed so far
    while ix < nx or iy < ny:
        # The next crossings are at t = (2 * ix + 1) / (2 * nx) and (2 * iy + 1) / (2 * ny);
        # compare them without fractions.
        across = (2 * ix + 1) * ny - (2 * iy + 1) * nx
        if ix < nx and (iy >= ny or across < 0):
            x, ix = x + sx, ix + 1
        elif iy < ny and (ix >= nx or across > 0):
            y, iy = y + sy, iy + 1
        else:  # through a corner exactly: straight to the diagonal square
            x, y, ix, iy = x + sx, y + sy, ix + 1, iy + 1
        if (x, y) != b:
            found.append((x, y))
    return found


def board_for_place(boards: Iterable[Board], chain: Sequence[str]) -> Board | None:
    """The board of the first place in ``chain`` (most specific first) that has one."""
    by_place: dict[str, Board] = {}
    for board in boards:
        if board.place is not None:
            by_place.setdefault(board.place, board)
    for place in chain:
        if place in by_place:
            return by_place[place]
    return None


def generic_board(boards: Iterable[Board], environment: str | None, dice: Dice) -> Board | None:
    """One of the generic boards of ``environment``, picked with the dice; any generic board
    when that environment has none; ``None`` when the pack has no generic boards."""
    generic = [board for board in boards if board.place is None]
    fitting = [board for board in generic if board.environment == environment] or generic
    if not fitting:
        return None
    return fitting[dice.roll(1, len(fitting), "board")[0] - 1]


def describe(
    board: Board, positions: Mapping[str, Square], names: Mapping[str, str], size: int
) -> str:
    """The board as text for the AI: its grid with each creature as a number, and a key."""
    rows = [list(row) for row in board.rows]
    key: list[str] = []
    for n, (eid, (x, y)) in enumerate(sorted(positions.items(), key=lambda p: p[1][::-1]), 1):
        mark = str(n) if n < 10 else chr(ord("a") + n - 10)
        if board.inside((x, y)):
            rows[y][x] = mark
        tag = board.tag((x, y))
        key.append(
            f"{mark} {names.get(eid, eid)} at {square_name((x, y))}" + (f" ({tag})" if tag else "")
        )
    legend = ", ".join(f"{char} {tag}" for char, tag in sorted(board.tags.items()))
    last = chr(ord("A") + board.width - 1)
    return "\n".join(
        [
            f"{board.name}: {board.width} by {board.height} squares of {size} m, columns "
            f"A-{last} left to right, rows 1-{board.height} top to bottom.",
            "Grid: . open, # wall, + door, ^ ascent, P and F start squares"
            + (f", {legend}" if legend else "")
            + "; numbers are creatures.",
            *("".join(row) for row in rows),
            "; ".join(key) + ".",
        ]
    )
