"""Square-grid fight boards from a setting pack, and the paths on them (D-040, D-120, D-236).

A board is a text grid, one character per square. Squares are ``(column, row)`` from the top
left, counted from 0, and are named like ``D8`` (column letters, row number from 1) for the
AI and the player. A board may also hold, all of it optional:

- ``heights``: a second grid of the same size, one digit (then ``a`` to ``z``) per square:
  how many levels up the ground is. A level is half a square's side.
- ``floors``: grids above the ground one, each with its own heights, counted from the same
  zero. ``_`` is a gap: no floor there. A square up there is ``(column, row, floor)``, ``D8/1``.
- ``edges``: names on the lines between squares: ``{"wall": ["D8n", "D8/1e"]}``.
- ``links``: ways between two squares, such as stairs: ``{"ladder": [["D8", "D8/1"]]}``.
- ``objects``: one a square: ``{"at": "D8", "name": "crate", "hp": 10}``, ``hp`` optional.
- ``counts_as``: what a name counts as for the rules: ``{"crate": "half_wall"}``.
- ``changes``: what fights here have left behind (D-249), such as a door that was opened or
  a body: ``{"what": "fallen", "at": "D8", "who": "orc", "name": "Orc"}``. The rest of the
  map already shows them; the list says what happened where.
- ``starts``: ``{"party": ["B2"], "foes": ["K9"]}``, in place of ``P`` and ``F`` in the grid,
  so the ground there keeps its name.

Everything is a name, never a look. Core knows only what the fixed characters mean; what a
name does to movement and sight comes from the ruleset, as :class:`Ways`.
Sight is in :mod:`aigm.core.sight`.
"""

from __future__ import annotations

import marshal
import re
import textwrap
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cached_property, lru_cache
from heapq import heappop, heappush
from typing import NamedTuple

from aigm.dice import Dice

Square = tuple[int, int] | tuple[int, int, int]
"""``(column, row)`` on the ground floor, ``(column, row, floor)`` above it."""
Edge = tuple[Square, str]
"""The line on the north (``n``) or west (``w``) side of a square."""

OPEN, BLOCKED, DOOR, ASCENT, PARTY, FOES = ".", "#", "+", "^", "P", "F"
FIXED = {OPEN: None, BLOCKED: None, DOOR: "door", ASCENT: "ascent", PARTY: None, FOES: None}
"""Each fixed character and the tag it shows (doors and ascents are open squares)."""
GAP = "_"
"""On a floor above the ground: no floor here."""
MAX_SIDE = 40
"""At most 40 columns (A to Z, then AA to AN) and 40 rows."""
MAX_FLOORS = 9
"""At most nine floors above the ground one: a square's name has one digit for its floor."""
_TAG = re.compile(r"[a-z][a-z_]*")
_SQUARE = re.compile(r"([A-Za-z]{1,2})([0-9]{1,2})(?:/([0-9]))?")
_LEVELS = re.compile(r"[0-9a-z]+")
_STEPS = ((0, -1), (1, 0), (0, 1), (-1, 0), (1, -1), (1, 1), (-1, 1), (-1, -1))


class BoardError(ValueError):
    """A board whose grid or tags can't be used."""


@dataclass(frozen=True)
class Ways:
    """What a ruleset says the names on a board do. Core only looks them up."""

    walls: frozenset[str] = frozenset()
    """What no one can walk through on the line between two squares."""
    solid: frozenset[str] = frozenset()
    """Objects no one can stand on or walk through."""
    tall: Mapping[str, int] = field(default_factory=dict)
    """How many levels up an object or an edge hides what is behind it."""
    thin: frozenset[str] = frozenset()
    """Tall things that never hide anyone completely, such as a tree."""
    cost: Mapping[str, int] = field(default_factory=dict)
    """Steps it takes to enter a ground or an object's square, to cross an edge or to use a
    link, where that is more than one."""
    opens: Mapping[str, str] = field(default_factory=dict)
    """What walking through opens for good, and what it counts as from then on."""
    climb: tuple[int, ...] = (1,)
    """Steps it takes to go up or down 1 level, 2 levels and so on. More can't be walked."""


class Walk(NamedTuple):
    """The way to a square someone can walk to."""

    steps: int
    way: tuple[Square, ...]
    """The squares walked over, the start and the end included."""


PLAIN = Ways()
OPENED, FALLEN = "opened", "fallen"
CHANGES = (OPENED, FALLEN, "broken", "burnt", "dropped")
"""What a lasting change may be."""


@dataclass(frozen=True)
class Floor:
    rows: tuple[str, ...]
    heights: tuple[str, ...] = ()


@dataclass(frozen=True)
class Link:
    name: str
    a: Square
    b: Square


@dataclass(frozen=True)
class Thing:
    """An object on a square."""

    name: str
    hp: int | None = None


@dataclass(frozen=True)
class Change:
    """Something a fight left behind."""

    what: str
    at: str
    """A square (``D8``) or a line between two (``D8n``)."""
    who: str = ""
    """The ID of who fell, if anyone."""
    name: str = ""
    place: str = ""
    """The ID of the place where they fell, which may lie inside the board's own place."""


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

    heights: tuple[str, ...] = ()
    floors: tuple[Floor, ...] = ()
    """The floors above the ground one, from the lowest up."""
    counts_as: dict[str, str] = field(default_factory=dict)
    edges: dict[Edge, str] = field(default_factory=dict)
    links: tuple[Link, ...] = ()
    objects: dict[Square, Thing] = field(default_factory=dict)
    first: dict[str, tuple[Square, ...]] = field(default_factory=dict)
    """The start squares by side (``party``, ``foes``), when the grid doesn't mark them."""
    changes: tuple[Change, ...] = ()

    @property
    def width(self) -> int:
        return len(self.rows[0])

    @property
    def height(self) -> int:
        return len(self.rows)

    def _floor(self, number: int) -> Floor:
        return self.floors[number - 1] if number else Floor(self.rows, self.heights)

    def inside(self, square: Square) -> bool:
        x, y = square[:2]
        return (
            0 <= x < self.width and 0 <= y < self.height and 0 <= floor_of(square) <= self.top_floor
        )

    @property
    def top_floor(self) -> int:
        return len(self.floors)

    def char(self, square: Square) -> str | None:
        """The square's grid character; ``None`` outside the board and in a floor's gap."""
        found = self._cells.get(square)
        return found[0] if found else None

    def level(self, square: Square) -> int:
        """How many levels up the square's ground is."""
        return self._cells[square][1]

    @cached_property
    def _cells(self) -> dict[Square, tuple[str | None, int]]:
        """Every square's character, ``None`` in a gap, and level: finding a way over a
        large map looks at them many thousands of times."""
        return {
            at_floor(x, y, n): (
                None if n and char == GAP else char,
                int(floor.heights[y][x], 36) if floor.heights else 0,
            )
            for n, floor in enumerate((Floor(self.rows, self.heights), *self.floors))
            for y, row in enumerate(floor.rows)
            for x, char in enumerate(row)
        }

    def is_open(self, square: Square) -> bool:
        """Whether there is open ground here, whatever stands on it."""
        return self.char(square) not in (None, BLOCKED)

    def tag(self, square: Square) -> str | None:
        """The square's tag: a door, an ascent or the name of its ground, else ``None``."""
        char = self.char(square)
        if char is None:
            return None
        return FIXED[char] if char in FIXED else self.tags[char]

    def kind(self, name: str | None) -> str | None:
        """What a name counts as for the rules: itself, unless the board says otherwise."""
        return self.counts_as.get(name, name) if name is not None else None

    def edge(self, a: Square, b: Square) -> str | None:
        """The name on the line between two squares side by side on one floor."""
        return self.edges.get(_edge(a, b))

    def starts(self, foes: bool) -> list[Square]:
        """The start squares of the party, or of the foes: as listed, else row by row."""
        if self.first:
            return list(self.first["foes" if foes else "party"])
        mark = FOES if foes else PARTY
        return [
            at_floor(x, y, n)
            for n in range(self.top_floor + 1)
            for y, row in enumerate(self._floor(n).rows)
            for x, char in enumerate(row)
            if char == mark
        ]

    def to_json(self) -> dict[str, object]:
        edges: dict[str, list[str]] = {}
        for (square, side), name in self.edges.items():
            if self.char(square) is None:  # past the rim or over a gap: name it from this side
                dx, dy = _SIDES[side]
                square, side = _shift(square, dx, dy), {"n": "s", "w": "e"}[side]
            edges.setdefault(name, []).append(square_name(square) + side)
        links: dict[str, list[list[str]]] = {}
        for link in self.links:
            links.setdefault(link.name, []).append([square_name(link.a), square_name(link.b)])
        objects = [
            {
                "at": square_name(at),
                "name": thing.name,
                **({"hp": thing.hp} if thing.hp is not None else {}),
            }
            for at, thing in self.objects.items()
        ]
        floors = [{"rows": list(f.rows), "heights": list(f.heights)} for f in self.floors]
        extra = {
            "place": self.place,
            "environment": self.environment,
            "picture": self.picture,
            "heights": list(self.heights),
            "floors": floors,
            "counts_as": dict(self.counts_as),
            "edges": edges,
            "links": links,
            "objects": objects,
            "changes": [
                {key: value for key, value in vars(change).items() if value}
                for change in self.changes
            ],
            "starts": {side: [square_name(sq) for sq in at] for side, at in self.first.items()},
        }
        return {
            "id": self.id,
            "name": self.name,
            "rows": list(self.rows),
            "tags": dict(self.tags),
            **{key: value for key, value in extra.items() if value},
        }

    @classmethod
    def from_json(cls, data: Mapping[str, object]) -> Board:
        """The saved board. A fight asks for it hundreds of times a turn, so the last few
        are kept, by their content; nothing may change a board once it is read."""
        first = [data["id"], data["name"], data["rows"]]
        first += [data.get(key) for key in ("tags", "place", "environment", "picture")]
        return _read_board(marshal.dumps((first, [data.get(key) for key in MAP_FIELDS]), 2))


@lru_cache(maxsize=16)
def _read_board(saved: bytes) -> Board:
    first, more = marshal.loads(saved)
    return parse_board(*first, **dict(zip(MAP_FIELDS, more, strict=True)))


MAP_FIELDS = ("heights", "floors", "counts_as", "edges", "links", "objects", "starts", "changes")
"""The optional parts of a board, spelled the same in a pack and in a saved fight."""


def parse_board(
    board_id: str,
    name: str,
    grid: str | Sequence[str],
    tags: dict[str, str] | None = None,
    place: str | None = None,
    environment: str | None = None,
    picture: str | None = None,
    *,
    heights: object = None,
    floors: object = None,
    counts_as: object = None,
    edges: object = None,
    links: object = None,
    objects: object = None,
    starts: object = None,
    changes: object = None,
    part: bool = False,
) -> Board:
    """A checked board: rectangular, known characters only, start squares for both sides,
    and either a place or an environment. The optional parts are described at the top.
    ``part`` is for what a map is made from, which needs no start squares and no place."""
    if (place is None) == (environment is None) and not part:
        raise BoardError(f"board {board_id!r} needs either a place or an environment")
    if environment is not None and _TAG.fullmatch(environment) is None:
        raise BoardError(f"board {board_id!r}: environment must be a lowercase name")
    tags = dict(tags or {})
    for char, tag in tags.items():
        if len(char) != 1 or char in FIXED or char.isspace() or (floors and char == GAP):
            raise BoardError(f"board {board_id!r}: tag key {char!r} must be one new character")
        _named(board_id, "tag", tag)
    rows = _rows(grid)
    if not rows:
        raise BoardError(f"board {board_id!r} has an empty grid")
    if len({len(row) for row in rows}) != 1:
        raise BoardError(f"board {board_id!r}: every grid row must have the same length")
    if len(rows) > MAX_SIDE or len(rows[0]) > MAX_SIDE:
        raise BoardError(f"board {board_id!r} is larger than {MAX_SIDE} by {MAX_SIDE} squares")
    _known(board_id, rows, {*FIXED, *tags})
    kinds = _table(board_id, "counts_as", counts_as)
    for thing, kind in kinds.items():
        _named(board_id, "counts_as", thing)
        _named(board_id, "counts_as", kind)
    ground = _levels(board_id, heights, rows) if heights else ()
    above = _list(board_id, "floors", floors)
    if len(above) > MAX_FLOORS:
        raise BoardError(f"board {board_id!r} has more than {MAX_FLOORS} floors above the ground")
    upper = tuple(
        _upper_floor(board_id, n, row, rows, {*FIXED, *tags, GAP}) for n, row in enumerate(above, 1)
    )
    board = Board(
        board_id, name, rows, tags, place, environment, picture, ground, upper, dict(kinds)
    )
    if upper:
        _check_stacked(board)
    _read_edges(board, edges)
    _read_objects(board, objects)
    board = replace(
        board,
        links=tuple(_read_links(board, links)),
        first=_read_starts(board, starts),
        changes=tuple(_read_changes(board, changes)),
    )
    if part:
        return board
    if not board.starts(foes=False) or not board.starts(foes=True):
        raise BoardError(f"board {board_id!r} needs at least one P and one F square")
    return board


def _rows(grid: object) -> tuple[str, ...]:
    if isinstance(grid, str):
        lines = textwrap.dedent(grid).splitlines()
        return tuple(line.strip() for line in lines if line.strip())
    return tuple(str(line) for line in grid)  # type: ignore[attr-defined]


def _known(board_id: str, rows: Sequence[str], known: Collection[str]) -> None:
    unknown = sorted({c for row in rows for c in row} - set(known))
    if unknown:
        raise BoardError(f"board {board_id!r} uses unknown characters: {''.join(unknown)!r}")


def _named(board_id: str, what: str, name: object) -> None:
    if not isinstance(name, str) or _TAG.fullmatch(name) is None:
        raise BoardError(f"board {board_id!r}: {what} {name!r} must be a lowercase name")


def _table(board_id: str, what: str, value: object) -> dict[str, object]:
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise BoardError(f"board {board_id!r}: {what} must be a table")
    return value


def _list(board_id: str, what: str, value: object) -> list[object]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise BoardError(f"board {board_id!r}: {what} must be a list")
    return value


def _levels(board_id: str, heights: object, rows: Sequence[str]) -> tuple[str, ...]:
    if not isinstance(heights, str | list):
        raise BoardError(f"board {board_id!r}: heights must be a grid")
    found = _rows(heights)
    if [len(row) for row in found] != [len(row) for row in rows]:
        raise BoardError(f"board {board_id!r}: heights must be a grid the size of the floor")
    if not all(_LEVELS.fullmatch(row) for row in found):
        raise BoardError(f"board {board_id!r}: heights must be digits, or a to z above 9")
    return found


def _upper_floor(
    board_id: str, number: int, row: object, ground: Sequence[str], known: Collection[str]
) -> Floor:
    data = _table(board_id, f"floor {number}", row)
    grid = data.get("rows", data.get("grid"))
    if data.keys() - {"rows", "grid", "heights"} or not isinstance(grid, str | list):
        raise BoardError(f"board {board_id!r}: floor {number} needs a grid and heights only")
    rows = _rows(grid)
    if [len(r) for r in rows] != [len(r) for r in ground]:
        raise BoardError(f"board {board_id!r}: floor {number} must be the size of the ground floor")
    _known(board_id, rows, known)
    return Floor(rows, _levels(board_id, data.get("heights"), rows))


def _check_stacked(board: Board) -> None:
    for y in range(board.height):
        for x in range(board.width):
            levels = [board.level(sq) for sq in column(board, x, y)]
            if levels != sorted(set(levels)):
                name = square_name((x, y))
                raise BoardError(f"board {board.id!r}: at {name} a floor is not above the last")


def _place(board: Board, name: object, what: str) -> Square:
    square = parse_square(name) if isinstance(name, str) else None
    if square is None or not board.is_open(square):
        raise BoardError(f"board {board.id!r}: {what} at {name!r}, which is not an open square")
    return square


def _read_edges(board: Board, edges: object) -> None:
    for name, places in _table(board.id, "edges", edges).items():
        _named(board.id, "edge", name)
        for place in _list(board.id, f"edge {name}", places):
            text = str(place)
            square, side = parse_square(text[:-1]), text[-1:]
            if square is None or side not in _SIDES or board.char(square) is None:
                raise BoardError(f"board {board.id!r}: edge {text!r} must be like D8n, on the map")
            dx, dy = _SIDES[side]
            key = _edge(square, _shift(square, dx, dy))
            if key in board.edges:
                raise BoardError(f"board {board.id!r}: two edges on {text}")
            board.edges[key] = name


def _read_objects(board: Board, objects: object) -> None:
    for row in _list(board.id, "objects", objects):
        data = _table(board.id, "object", row)
        name, hp = data.get("name"), data.get("hp")
        _named(board.id, "object", name)
        square = _place(board, data.get("at"), f"object {name}")
        if data.keys() - {"at", "name", "hp"}:
            raise BoardError(f"board {board.id!r}: an object has only at, name and hp")
        if hp is not None and (type(hp) is not int or hp < 0):
            raise BoardError(f"board {board.id!r}: hp of {name} must be a whole number")
        if square in board.objects:
            raise BoardError(f"board {board.id!r}: two objects on {square_name(square)}")
        board.objects[square] = Thing(str(name), hp)


def _read_links(board: Board, links: object) -> Iterator[Link]:
    for name, pairs in _table(board.id, "links", links).items():
        _named(board.id, "link", name)
        for pair in _list(board.id, f"link {name}", pairs):
            if not isinstance(pair, list) or len(pair) != 2 or pair[0] == pair[1]:
                raise BoardError(f"board {board.id!r}: link {name} needs pairs of two squares")
            a, b = (_place(board, end, f"link {name}") for end in pair)
            yield Link(name, a, b)


def _read_changes(board: Board, changes: object) -> Iterator[Change]:
    for row in _list(board.id, "changes", changes):
        data = _table(board.id, "change", row)
        texts = all(isinstance(value, str) for value in data.values())
        if data.keys() - {"what", "at", "who", "name", "place"} or not texts:
            raise BoardError(f"board {board.id!r}: a change has only what, at, who, name, place")
        square = parse_square(data.get("at", "").rstrip("nesw"))
        if data.get("what") not in CHANGES or square is None or not board.inside(square):
            raise BoardError(f"board {board.id!r}: change {data!r} needs what, and at on the map")
        yield Change(**data)


def _read_starts(board: Board, starts: object) -> dict[str, tuple[Square, ...]]:
    sides = _table(board.id, "starts", starts)
    if sides and set(sides) != {"party", "foes"}:
        raise BoardError(f"board {board.id!r}: starts must list squares for party and foes")
    return {
        side: tuple(_place(board, at, f"{side} start") for at in _list(board.id, "starts", squares))
        for side, squares in sides.items()
    }


_SIDES = {"n": (0, -1), "e": (1, 0), "s": (0, 1), "w": (-1, 0)}


def floor_of(square: Square) -> int:
    return square[2] if len(square) > 2 else 0


def at_floor(x: int, y: int, floor: int) -> Square:
    return (x, y, floor) if floor else (x, y)


def _shift(square: Square, dx: int, dy: int) -> Square:
    return at_floor(square[0] + dx, square[1] + dy, floor_of(square))


def _edge(a: Square, b: Square) -> Edge:
    """The one name for the line between two squares side by side."""
    return max(a, b), "n" if a[0] == b[0] else "w"


def column(board: Board, x: int, y: int) -> list[Square]:
    """The squares above each other here, from the ground up, without the gaps."""
    found = (at_floor(x, y, n) for n in range(board.top_floor + 1))
    return [square for square in found if board.char(square) is not None]


def column_name(x: int) -> str:
    """0 is ``A``, 25 is ``Z``, 26 is ``AA``."""
    first = chr(ord("A") + x // 26 - 1) if x >= 26 else ""
    return first + chr(ord("A") + x % 26)


def square_name(square: Square) -> str:
    """``(3, 7)`` is ``D8``; ``(3, 7, 1)``, on the floor above, is ``D8/1``."""
    floor = floor_of(square)
    return f"{column_name(square[0])}{square[1] + 1}" + (f"/{floor}" if floor else "")


def parse_square(name: str) -> Square | None:
    """``D8`` is ``(3, 7)``; ``None`` for anything that isn't a square name."""
    match = _SQUARE.fullmatch(name.strip())
    if match is None or int(match[2]) < 1:
        return None
    x = 0
    for letter in match[1].upper():
        x = x * 26 + ord(letter) - ord("A") + 1
    return at_floor(x - 1, int(match[2]) - 1, int(match[3] or 0))


def steps(a: Square, b: Square) -> int:
    """Steps between two squares as the crow flies; a diagonal step counts as one."""
    return max(abs(a[0] - b[0]), abs(a[1] - b[1]))


def apart(board: Board, a: Square, b: Square) -> int:
    """Squares between two squares, counting height too: two levels are one square's side,
    and a part of one counts as whole."""
    return max(steps(a, b), (abs(board.level(a) - board.level(b)) + 1) // 2)


def can_stand(board: Board, square: Square, ways: Ways = PLAIN) -> bool:
    """Whether a creature can stand on or move through this square."""
    if not board.is_open(square):
        return False
    thing = board.objects.get(square)
    return thing is None or board.kind(thing.name) not in ways.solid


def beside(board: Board, square: Square, ways: Ways = PLAIN) -> list[Square]:
    """The squares next to this one, on any floor, where a creature can stand."""
    x, y = square[:2]
    found = [sq for dx, dy in _STEPS for sq in column(board, x + dx, y + dy)]
    return [sq for sq in found if apart(board, sq, square) <= 1 and can_stand(board, sq, ways)]


def _price(board: Board, ways: Ways, *names: str | None) -> int:
    """Steps for a move past all of these: the hardest one counts, they don't add up."""
    return max(ways.cost.get(board.kind(name) or "", 1) for name in names)


def _rise(board: Board, a: Square, b: Square, ways: Ways) -> int | None:
    """Steps to go up or down between two squares side by side; ``None`` when it's too much."""
    levels = abs(board.level(a) - board.level(b))
    if levels == 0:
        return 1
    return ways.climb[levels - 1] if levels <= len(ways.climb) else None


def _cross(board: Board, way: Sequence[Square], ways: Ways) -> int | None:
    """Steps to cross the lines between squares side by side; ``None`` through a wall."""
    if not board.edges:
        return 1
    names = [board.edge(a, b) for a, b in zip(way, way[1:], strict=False)]
    if any(board.kind(name) in ways.walls for name in names):
        return None
    return _price(board, ways, *names)


def _ground(board: Board, to: Square, ways: Ways) -> int:
    """Steps to move onto a square for what lies on it."""
    thing = board.objects.get(to)
    return _price(board, ways, board.tag(to), thing.name if thing else None)


def _corners(board: Board, a: Square, b: Square, ways: Ways) -> dict[Square, int]:
    """The corners a diagonal step can go round, with the steps to cross the lines there."""
    lowest = min(board.level(a), board.level(b))
    crossed = {
        corner: _cross(board, (a, corner, b), ways)
        for corner in (_shift(a, b[0] - a[0], 0), _shift(a, 0, b[1] - a[1]))
        if can_stand(board, corner, ways) and board.level(corner) - lowest <= len(ways.climb)
    }
    return {corner: cost for corner, cost in crossed.items() if cost is not None}


def _next(
    board: Board, square: Square, taken: Collection[Square], ways: Ways
) -> Iterator[tuple[Square, int]]:
    """The squares one move away and the steps each takes."""
    for dx, dy in _STEPS:
        to = _shift(square, dx, dy)
        if to in taken or not can_stand(board, to, ways):
            continue
        rise = _rise(board, square, to, ways)
        if rise is None:
            continue
        if dx and dy:  # past one of the two corners, not squeezing between two blocked ones
            cross = min(_corners(board, square, to, ways).values(), default=None)
        else:
            cross = _cross(board, (square, to), ways)
        if cross is None:
            continue
        yield to, max(rise, cross, _ground(board, to, ways))
    for link in board.links:
        if square not in (link.a, link.b):
            continue
        to = link.b if square == link.a else link.a
        if to not in taken and can_stand(board, to, ways):
            thing = board.objects.get(to)
            yield to, _price(board, ways, link.name, board.tag(to), thing.name if thing else None)


def _spread(
    board: Board,
    start: Square,
    taken: Collection[Square],
    ways: Ways,
    came: dict[Square, Square],
) -> Iterator[tuple[Square, int]]:
    """Every square a creature at ``start`` can walk to, nearest first, with the steps it
    takes. ``came`` is filled with the square each was reached from."""
    best = {start: 0}
    queue = [(0, 0, start)]
    order = 0  # squares equally far come in the order they were found
    while queue:
        cost, _, here = heappop(queue)
        if cost > best[here]:
            continue
        yield here, cost
        for to, more in _next(board, here, taken, ways):
            if to not in best or cost + more < best[to]:
                best[to], came[to] = cost + more, here
                order += 1
                heappush(queue, (cost + more, order, to))


def reach(
    board: Board,
    start: Square,
    limit: int,
    taken: Collection[Square] = (),
    ways: Ways = PLAIN,
) -> dict[Square, int]:
    """Every square a creature at ``start`` can walk to in ``limit`` steps or fewer, with
    the steps it takes. ``taken`` are squares it can't pass (a standing foe)."""
    found: dict[Square, int] = {}
    for square, cost in _spread(board, start, taken, ways, {}):
        if cost > limit:
            break
        found[square] = cost
    return found


def walks(
    board: Board,
    start: Square,
    limit: int,
    taken: Collection[Square] = (),
    ways: Ways = PLAIN,
) -> dict[Square, Walk]:
    """:func:`reach` with the way to each square, the same one :func:`path` finds."""
    found: dict[Square, Walk] = {}
    came: dict[Square, Square] = {}
    for square, cost in _spread(board, start, taken, ways, came):
        if cost > limit:
            break
        way = (*found[came[square]].way, square) if square != start else (start,)
        found[square] = Walk(cost, way)
    return found


def free_start(
    board: Board, foes: bool, occupied: Collection[Square], ways: Ways = PLAIN
) -> Square | None:
    """Where the next one of a side starts: its first free start square, else the free square
    nearest to one that can be walked to from there."""
    starts = board.starts(foes)

    def free(squares: Iterable[Square]) -> list[Square]:
        return [sq for sq in squares if sq not in occupied and can_stand(board, sq, ways)]

    return min(
        free(starts) or free(reach(board, starts[0], board.width * board.height, (), ways)),
        key=lambda sq: (min(apart(board, sq, s) for s in starts), sq[1], sq[0], sq[2:]),
        default=None,
    )


def path(
    board: Board,
    start: Square,
    goals: Collection[Square],
    taken: Collection[Square] = (),
    ways: Ways = PLAIN,
) -> list[Square] | None:
    """The shortest walk from ``start`` to the first goal square it meets, without ``start``;
    ``[]`` when ``start`` is a goal, ``None`` when no goal can be reached."""
    came: dict[Square, Square] = {}
    for square, _ in _spread(board, start, taken, ways, came):
        if square in goals:
            walk = []
            while square != start:
                walk.append(square)
                square = came[square]
            return walk[::-1]
    return None


def open_doors(
    board: Board, start: Square, end: Square, taken: Collection[Square] = (), ways: Ways = PLAIN
) -> Board:
    """The board after someone walked from ``start`` to ``end``: the doors on the way are
    open, and stay so. ``taken`` are the squares they couldn't pass."""
    shut = {line for line, name in board.edges.items() if board.kind(name) in ways.opens}
    way = path(board, start, {end}, taken, ways) if shut else None
    lines = {
        n
        for a, b in zip([start, *(way or [])], way or [], strict=False)
        for n in _lines(board, a, b, shut, ways)
    }
    if not lines & shut:
        return board
    edges, counts_as, changes = dict(board.edges), dict(board.counts_as), list(board.changes)
    for square, side in sorted(lines & shut):
        name = edges[square, side]
        kind = ways.opens[board.kind(name) or ""]
        edges[square, side] = f"open_{name}"
        if f"open_{name}" != kind:
            counts_as[f"open_{name}"] = kind
        changes.append(Change(OPENED, square_name(square) + side))
    return replace(board, edges=edges, counts_as=counts_as, changes=tuple(changes))


def _lines(board: Board, a: Square, b: Square, shut: Collection[Edge], ways: Ways) -> set[Edge]:
    """The lines one step crosses. A diagonal step goes round the corner that takes fewest
    steps, then the one with fewer doors."""
    if floor_of(a) != floor_of(b) or steps(a, b) > 1:
        return set()  # by a ladder or stairs
    if a[0] == b[0] or a[1] == b[1]:
        return {_edge(a, b)}
    least = max(_rise(board, a, b, ways) or 1, _ground(board, b, ways))
    rounds = [
        (max(least, cost), {_edge(a, corner), _edge(corner, b)})
        for corner, cost in _corners(board, a, b, ways).items()
    ]
    best = min(rounds, key=lambda way: (way[0], len(way[1] & set(shut))), default=(0, set()))
    return best[1]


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
    board: Board,
    positions: Mapping[str, Square],
    names: Mapping[str, str],
    size: int,
    unit: str = "m",
) -> str:
    """The board as text for the AI: its grid with each creature as a number, and a key."""
    grids = [[list(row) for row in f.rows] for f in (Floor(board.rows), *board.floors)]
    key: list[str] = []
    order = sorted(positions.items(), key=lambda p: (floor_of(p[1]), p[1][1], p[1][0]))
    for n, (eid, square) in enumerate(order, 1):
        mark = str(n) if n < 10 else chr(ord("a") + n - 10)
        if board.inside(square):
            grids[floor_of(square)][square[1]][square[0]] = mark
        tag = board.tag(square)
        key.append(
            f"{mark} {names.get(eid, eid)} at {square_name(square)}" + (f" ({tag})" if tag else "")
        )
    legend = ", ".join(f"{char} {tag}" for char, tag in sorted(board.tags.items()))
    last = column_name(board.width - 1)
    return "\n".join(
        [
            f"{board.name}: {board.width} by {board.height} squares of {size} {unit}, columns "
            f"A-{last} left to right, rows 1-{board.height} top to bottom.",
            "Grid: . open, # wall, + door, ^ ascent, P and F start squares"
            + (f", {legend}" if legend else "")
            + "; numbers are creatures.",
            *("".join(row) for row in grids[0]),
            *_describe_more(board, grids),
            "; ".join(key) + ".",
        ]
    )


def _describe_more(board: Board, grids: list[list[list[str]]]) -> list[str]:
    """The lines for what only some boards have: heights, floors, edges, links and objects."""
    out: list[str] = []
    if board.heights:
        out += ["Height of each square, in levels of half a square:", *board.heights]
    for n, floor in enumerate(board.floors, 1):
        out += [f"Floor {n}, squares named like A1/{n}; _ is a gap:"]
        out += ["".join(row) for row in grids[n]]
        out += [f"Heights on floor {n}:", *floor.heights]
    data = board.to_json()
    edges: dict[str, list[str]] = data.get("edges", {})  # type: ignore[assignment]
    if edges:
        named = "; ".join(f"{name} {' '.join(places)}" for name, places in edges.items())
        out.append(f"On the lines between squares (D8n is D8's north side, w its west): {named}.")
    if board.links:
        ways = (f"{k.name} {square_name(k.a)} to {square_name(k.b)}" for k in board.links)
        out.append(f"Ways up and down: {'; '.join(ways)}.")
    if board.objects:
        things = (f"{thing.name} {square_name(at)}" for at, thing in board.objects.items())
        out.append(f"Objects: {'; '.join(things)}.")
    if bodies := [f"{c.name or c.who} {c.at}" for c in board.changes if c.what == FALLEN]:
        out.append(f"Bodies from an earlier fight here: {'; '.join(bodies)}.")
    return out
