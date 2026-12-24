"""Makes a land fight map from the file that describes a kind of place (D-236, D-245).

A kind of place is one TOML file in a setting pack. It holds:

- ``name``, and ``fits``: where the game master may pick it. Each entry is a place's ID (what
  lies inside it counts too), a place's type (``village``), a land type of the world map or
  ``coast``. Without ``fits`` it is offered everywhere.
- ``tags`` and ``counts_as``, as on a board (:mod:`aigm.core.board`), for the whole file.
- ``[[layouts]]``: hand-drawn grounds, written like a board without start squares, each with
  ``slots``: ``{ at = "B2:F5", takes = ["house", "hut", "nothing"] }``. With ``turned = true``
  a piece stands upside down there, so houses on both sides of a street can face it.
- ``[pieces.<name>]``: what goes in the slots, written like a small board. ``?`` keeps the
  layout's ground. A piece with heights, floors or edges stands on levelled ground, and its
  heights count from there. ``feature = true`` lets the game master ask for it.
- ``[scatter.<ground>]``: objects strewn over a ground, in percent of its squares.

Code picks a layout and the pieces, strews the rest, finds where the sides start and checks
the result. A map that fails is made again. All of it comes from one logged roll.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from itertools import permutations
from typing import Any

from aigm.core.board import (
    GAP,
    MAP_FIELDS,
    Board,
    BoardError,
    Floor,
    Link,
    Square,
    Thing,
    Ways,
    at_floor,
    can_stand,
    floor_of,
    parse_board,
    parse_square,
    reach,
    steps,
)
from aigm.core.sight import look
from aigm.dice import Dice

log = logging.getLogger(__name__)

KEEP = "?"
"""In a piece's grid: the layout's own ground stays."""
NOTHING = "nothing"
"""In a slot's list: the slot may stay empty."""
COAST = "coast"
MEETING = "meeting"
STARTS: dict[str, tuple[int, int]] = {
    MEETING: (8, 14),
    "party_ambush": (3, 7),
    "foes_ambush": (3, 7),
    "party_hold": (8, 14),
    "foes_hold": (8, 14),
}
"""How a fight may start, and the fewest and most squares between the two sides then. The
side named hides or holds a spot, so it starts with something in front of it."""
NOBODY = "nobody"
HIGH = ("party", "foes", NOBODY)
MAX_FEATURES = 2
TRIES, SPOTS = 40, 8
"""How many maps are made at most, and how many pairs of start spots are tried on each."""
FILLED = (0.04, 0.4)
"""The least and most of the map that is blocked or has an object on it."""
CUT_OFF = 0.02
"""The most of the map that may be out of everyone's reach."""
SHELTER = 4
"""Steps from where a side starts within which it must find something to hide behind."""
SMALLEST = 16
"""A layout's longest side at least, so the sides fit a fair distance apart."""


@dataclass(frozen=True)
class Slot:
    x: int
    y: int
    width: int
    height: int
    takes: tuple[str, ...]
    turned: bool = False
    """Whether a piece stands the other way up here, its bottom side towards the top."""


@dataclass(frozen=True)
class Layout:
    board: Board
    slots: tuple[Slot, ...]

    @property
    def hilly(self) -> bool:
        return len({level for row in self.board.heights for level in row}) > 1


@dataclass(frozen=True)
class Kind:
    """A kind of place, read from its file."""

    id: str
    name: str
    fits: frozenset[str]
    layouts: tuple[Layout, ...]
    pieces: dict[str, Board] = field(default_factory=dict)
    features: tuple[str, ...] = ()
    scatter: dict[str, dict[str, int]] = field(default_factory=dict)


@dataclass(frozen=True)
class Ask:
    """What the game master asked of the map, checked by :func:`read_ask`."""

    start: str = MEETING
    high: str = NOBODY
    features: tuple[str, ...] = ()


# -- Reading a kind of place ---------------------------------------------------------------


def parse_kind(kind_id: str, data: Mapping[str, Any]) -> Kind:
    """A checked kind of place; :class:`BoardError` says what is wrong with the file."""

    def fail(why: str) -> BoardError:
        return BoardError(f"place kind {kind_id!r}: {why}")

    known = {"name", "fits", "tags", "counts_as", "layouts", "pieces", "scatter"}
    if unknown := data.keys() - known:
        raise fail(f"unknown fields {', '.join(sorted(unknown))}")
    if not re.fullmatch(r"[a-z][a-z_]*", kind_id):
        raise fail("the file's name must be lowercase letters and _")
    name, fits = data.get("name"), data.get("fits", [])
    if not isinstance(name, str) or not name.strip():
        raise fail("name must be text")
    if not isinstance(fits, list) or not all(isinstance(f, str) for f in fits):
        raise fail("fits must be a list of names")
    tags, scatter = data.get("tags", {}), data.get("scatter", {})
    if not isinstance(tags, dict) or KEEP in tags:
        raise fail(f"tags must be a table without {KEEP!r}")
    rows, parts = data.get("layouts"), data.get("pieces", {})
    if not isinstance(rows, list) or not rows or not isinstance(parts, dict):
        raise fail("it needs [[layouts]], and pieces as tables")

    def part(label: str, row: object, tags: dict[str, str], extra: str) -> Board:
        if not isinstance(row, dict) or not isinstance(row.get("grid"), str):
            raise fail(f"{label} must be a table with a grid")
        fields = set(MAP_FIELDS) - {"starts", "changes", "counts_as"}
        if unknown := row.keys() - fields - {"grid", extra}:
            raise fail(f"{label} has unknown fields {', '.join(sorted(unknown))}")
        more = {key: row[key] for key in fields if key in row}
        counts_as = data.get("counts_as")
        return parse_board(label, name, row["grid"], tags, counts_as=counts_as, part=True, **more)

    pieces = {
        key: part(f"piece {key}", row, {**tags, KEEP: "keep"}, "feature")
        for key, row in parts.items()
    }
    layouts = []
    for number, row in enumerate(rows, 1):
        board = part(f"layout {number}", row, tags, "slots")
        if max(board.width, board.height) < SMALLEST:
            raise fail(f"layout {number} must be at least {SMALLEST} squares long or wide")
        slots = [_slot(board, slot, pieces) for slot in row.get("slots", [])]
        taken = [sq for s in slots for sq in _rect(s.x, s.y, s.width, s.height)]
        if len(set(taken)) != len(taken):
            raise fail(f"layout {number} has slots on top of each other")
        layouts.append(Layout(board, tuple(slots)))
    grounds = set(tags.values())
    for ground, things in scatter.items() if isinstance(scatter, dict) else [("", None)]:
        if (
            ground not in grounds
            or not isinstance(things, dict)
            or not all(type(n) is int and 0 < n < 100 for n in things.values())
        ):
            raise fail(f"scatter {ground!r} must give a ground of tags percents by object")
    features = tuple(key for key, row in parts.items() if row.get("feature") is True)
    kind = Kind(kind_id, name.strip(), frozenset(fits), tuple(layouts), pieces, features, scatter)
    if homeless := [f for f in features if not _choices(kind, Ask(features=(f,)))]:
        raise fail(f"no slot takes {', '.join(homeless)}")
    return kind


def _slot(board: Board, row: object, pieces: Mapping[str, Board]) -> Slot:
    data = row if isinstance(row, dict) else {}
    at, takes = data.get("at"), data.get("takes")
    ends = [parse_square(end) for end in str(at).split(":")]
    if len(ends) != 2 or not all(end and len(end) == 2 and board.inside(end) for end in ends):
        raise BoardError(f"{board.id}: slot {at!r} must be like B2:F5, on the map")
    (x, y), (right, low) = ends  # type: ignore[misc]
    if x > right or y > low or not isinstance(takes, list) or not takes:
        raise BoardError(f"{board.id}: slot {at} needs its top left first, and takes")
    width, height = right - x + 1, low - y + 1
    for name in takes:
        piece = pieces.get(name)
        if name != NOTHING and piece is None:
            raise BoardError(f"{board.id}: slot {at} takes {name!r}, which is no piece")
        if piece is not None and (piece.width > width or piece.height > height):
            raise BoardError(f"{board.id}: {name} is too large for slot {at}")
    return Slot(x, y, width, height, tuple(takes), data.get("turned") is True)


# -- What the game master asks for ---------------------------------------------------------


def ask_schema(kinds: Sequence[Kind]) -> dict[str, Any]:
    """The fields the game master fills about the map, beside its kind."""
    lists = "; ".join(f"{k.id}: {', '.join(k.features)}" for k in kinds if k.features)
    features = sorted({f for kind in kinds for f in kind.features})
    out: dict[str, Any] = {
        "start": {
            "enum": list(STARTS),
            "description": "How the fight starts: the sides meet, one side ambushes the "
            "other, or one side holds a spot.",
        },
        "high_ground": {"enum": list(HIGH), "description": "Who stands higher, if anyone."},
    }
    if features:
        out["features"] = {
            "type": "array",
            "maxItems": MAX_FEATURES,
            "items": {"enum": features},
            "description": "Things the story put here. Only what belongs to the kind of "
            f"ground. {lists}.",
        }
    return out


def read_ask(kind: Kind, data: Mapping[str, Any], turn: int = 0) -> Ask:
    """The game master's fields as far as they are on the lists and a layout of this kind
    can give them; the rest is refused, and logged."""
    ask = Ask()
    named = data.get("features")
    wishes: list[tuple[str, object]] = [("start", data.get("start"))]
    wishes += [("high", data.get("high_ground"))]
    wishes += [("features", f) for f in (named if isinstance(named, list) else [])]
    for what, value in wishes:
        if value is None:
            continue
        if what == "features":
            fine = value in kind.features and value not in ask.features
            fine = fine and len(ask.features) < MAX_FEATURES
            wish = replace(ask, features=(*ask.features, value)) if fine else ask
        else:
            fine = value in (list(STARTS) if what == "start" else HIGH)
            wish = replace(ask, **{what: value}) if fine else ask
        if fine and _choices(kind, wish):
            ask = wish
        else:
            log.warning("turn %d: refused %s %r for a %s map", turn, what, value, kind.id)
    return ask


def _choices(kind: Kind, ask: Ask) -> list[tuple[Layout, list[tuple[int, ...]]]]:
    """The layouts that can give what was asked, each with the slots its features may go in."""
    found = []
    for layout in kind.layouts:
        if ask.high != NOBODY and not layout.hilly:
            continue
        ways = [
            slots
            for slots in permutations(range(len(layout.slots)), len(ask.features))
            if all(f in layout.slots[n].takes for f, n in zip(ask.features, slots, strict=True))
        ]
        if ways:
            found.append((layout, ways))
    return found


# -- Making a map --------------------------------------------------------------------------


def make_map(kind: Kind, ask: Ask, sides: tuple[int, int], ways: Ways, dice: Dice) -> Board | None:
    """A fight map that passes every check, or ``None`` when the tries run out. ``sides``
    are how many start in the party and among the foes. One roll of ``dice`` decides it all,
    so the log holds the seed instead of hundreds of rolls."""
    (seed,) = dice.roll(1, 1_000_000, f"{kind.id} map")
    own = Dice(seed)
    why: set[str] = set()
    for _ in range(TRIES):
        board, built = _build(kind, ask, own)
        problems = _check_ground(board, ways)
        for party, foes in [] if problems else _spots(board, ask, sides, ways, built, own):
            placed = replace(board, first={"party": party, "foes": foes})
            problems = _check_sides(placed, ask, sides, ways)
            if not problems:
                return Board.from_json(_trimmed(placed, f"{kind.id}_{seed}"))
            why.update(problems)
        why.update(problems)
    log.warning("no %s map for %s: %s", kind.id, ask, sorted(why))
    return None


def start_again(
    board: Board, start: object, high: object, sides: tuple[int, int], ways: Ways, dice: Dice
) -> Board:
    """A map made earlier, with the sides on new start squares for another fight there. Who
    stands higher gives way when the ground can't have it; the old squares are the last
    resort."""
    (seed,) = dice.roll(1, 1_000_000, "start squares")
    own = Dice(seed)
    begins = start if isinstance(start, str) and start in STARTS else MEETING
    for level in sorted(HIGH, key=lambda name: name != high):
        ask = Ask(begins, level)
        for _ in range(TRIES // SPOTS):
            for party, foes in _spots(board, ask, sides, ways, (), own):
                placed = replace(board, first={"party": party, "foes": foes})
                if not _check_sides(placed, ask, sides, ways):
                    return placed
    return board


def _trimmed(board: Board, board_id: str) -> dict[str, Any]:
    """The finished map for saving, without the names of its kind that it doesn't use."""
    data: dict[str, Any] = board.to_json()
    chars = {char for floor in (Floor(board.rows), *board.floors) for r in floor.rows for char in r}
    tags = {char: tag for char, tag in board.tags.items() if char in chars}
    used = {*tags.values(), *board.edges.values(), *(k.name for k in board.links)}
    used |= {thing.name for thing in board.objects.values()}
    counts_as = {name: kind for name, kind in board.counts_as.items() if name in used}
    return {**data, "id": board_id, "tags": tags, "counts_as": counts_as}


def _pick[T](dice: Dice, items: Sequence[T]) -> T:
    return items[dice.roll(1, len(items))[0] - 1]


def _build(kind: Kind, ask: Ask, dice: Dice) -> tuple[Board, set[Square]]:
    """A layout with its slots filled and things strewn about, and the squares its pieces
    stand on."""
    layout, ways = _pick(dice, _choices(kind, ask))
    asked = dict(zip(_pick(dice, ways), ask.features, strict=True))
    flip = _pick(dice, (False, True))
    board = replace(layout.board, name=kind.name, environment=kind.id)
    board = _mirror(board) if flip else board
    built: set[Square] = set()
    for number, slot in enumerate(layout.slots):
        name = asked.get(number) or _pick(dice, slot.takes)
        if name == NOTHING:
            continue
        piece = kind.pieces[name]
        piece = _mirror(piece) if _pick(dice, (False, True)) else piece
        piece = _turned(piece) if slot.turned else piece
        left = board.width - slot.x - slot.width if flip else slot.x
        x = left + dice.roll(1, slot.width - piece.width + 1)[0] - 1
        y = slot.y + dice.roll(1, slot.height - piece.height + 1)[0] - 1
        board = _stamp(board, piece, x, y)
        room = 1 if piece.edges else 0  # so nothing is strewn in front of a door
        built.update(_rect(x - room, y - room, piece.width + 2 * room, piece.height + 2 * room))
    ends = {end for link in board.links for end in (link.a, link.b)}
    objects = dict(board.objects)
    for sq in _squares(board):
        strewn = kind.scatter.get(board.tag(sq) or "")
        if not strewn or floor_of(sq) or sq in built or sq in objects or sq in ends:
            continue
        for name, percent in strewn.items():
            if dice.roll(1, 100)[0] <= percent:
                objects[sq] = Thing(name)
                break
    return replace(board, objects=objects), built


def _rect(x: int, y: int, width: int, height: int) -> list[Square]:
    return [(a, b) for b in range(y, y + height) for a in range(x, x + width)]


def _squares(board: Board) -> list[Square]:
    return [
        at_floor(x, y, n)
        for n in range(board.top_floor + 1)
        for y in range(board.height)
        for x in range(board.width)
    ]


def _mirror(board: Board) -> Board:
    """The same board with left and right swapped."""
    last = board.width - 1

    def over(sq: Square) -> Square:
        return at_floor(last - sq[0], sq[1], floor_of(sq))

    # A west side becomes an east one: the west side of the square after it.
    edges = {
        (at_floor(last - sq[0] + (side == "w"), sq[1], floor_of(sq)), side): name
        for (sq, side), name in board.edges.items()
    }
    return replace(_moved(board, over, lambda row: row[::-1]), edges=edges)


def _turned(board: Board) -> Board:
    """The same board with top and bottom swapped, so a door faces the other way."""
    last = board.height - 1

    def over(sq: Square) -> Square:
        return at_floor(sq[0], last - sq[1], floor_of(sq))

    edges = {
        (at_floor(sq[0], last - sq[1] + (side == "n"), floor_of(sq)), side): name
        for (sq, side), name in board.edges.items()
    }
    return replace(_moved(board, over, None), edges=edges)


def _moved(
    board: Board, over: Callable[[Square], Square], row: Callable[[str], str] | None
) -> Board:
    """The board with its squares swapped: the text of each ``row`` by that, or else the order
    of the rows. ``over`` gives a square's new spot. The edges are left to the caller."""

    def grid(rows: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(map(row, rows)) if row is not None else rows[::-1]

    return replace(
        board,
        rows=grid(board.rows),
        heights=grid(board.heights),
        floors=tuple(Floor(grid(f.rows), grid(f.heights)) for f in board.floors),
        links=tuple(Link(k.name, over(k.a), over(k.b)) for k in board.links),
        objects={over(sq): thing for sq, thing in board.objects.items()},
    )


def _stamp(board: Board, piece: Board, x: int, y: int) -> Board:
    """The board with a piece set down with its top left corner on ``(x, y)``."""

    def onto(sq: Square) -> Square:
        return at_floor(sq[0] + x, sq[1] + y, floor_of(sq))

    area = _rect(x, y, piece.width, piece.height)
    level = bool(piece.heights or piece.floors or piece.edges)
    base = max(board.level(sq) for sq in area)
    floors = []
    for n in range(max(board.top_floor, piece.top_floor) + 1):
        there = n <= board.top_floor
        rows, heights = [], []
        for b in range(board.height):
            row, high = "", ""
            for a in range(board.width):
                here, own = at_floor(a, b, n), at_floor(a - x, b - y, n)
                char = (board.char(here) or GAP) if there else GAP
                up = board.level(here) if there else 0
                put = piece.char(own)
                if put is not None:
                    char = char if put == KEEP else put
                    up = base + piece.level(own) if level else up
                row, high = row + char, high + _DIGITS[min(up, len(_DIGITS) - 1)]
            rows.append(row)
            heights.append(high)
        floors.append(Floor(tuple(rows), tuple(heights)))
    ground, *above = floors
    flat = not above and not any(c != "0" for row in ground.heights for c in row)
    return replace(
        board,
        rows=ground.rows,
        heights=() if flat else ground.heights,
        floors=tuple(above),
        edges=board.edges | {(onto(sq), side): name for (sq, side), name in piece.edges.items()},
        links=(*board.links, *(Link(k.name, onto(k.a), onto(k.b)) for k in piece.links)),
        objects=board.objects | {onto(sq): thing for sq, thing in piece.objects.items()},
    )


_DIGITS = "0123456789abcdefghijklmnopqrstuvwxyz"


def _spots(
    board: Board,
    ask: Ask,
    sides: tuple[int, int],
    ways: Ways,
    built: Collection[Square],
    dice: Dice,
) -> list[tuple[tuple[Square, ...], tuple[Square, ...]]]:
    """Some pairs of places for the two sides to start: open ground, the right distance
    apart, on the height that was asked for."""
    ground = {
        sq
        for sq in _squares(board)
        if not floor_of(sq)
        and sq not in built
        and sq not in board.objects
        and can_stand(board, sq, ways)
        and ways.cost.get(board.kind(board.tag(sq)) or "", 1) == 1
    }
    if not ground:
        return []
    near, far = STARTS[ask.start]
    spots, found = sorted(ground), []

    def group(middle: Square, size: int, away: Sequence[Square] = ()) -> tuple[Square, ...]:
        """The nearest squares for one side to start on, ``middle`` first."""
        fit = [
            sq
            for sq in reach(board, middle, SHELTER, (), ways)
            if sq in ground
            and (ask.high == NOBODY or board.level(sq) == board.level(middle))
            and all(steps(sq, other) >= near for other in away)
        ]
        return tuple(fit[:size])

    for _ in range(SPOTS):
        a = _pick(dice, spots)
        party = group(a, sides[0])
        there = [
            sq
            for sq in spots
            if near <= min(steps(p, sq) for p in party) <= far
            and _high(board.level(a) - board.level(sq)) == ask.high
        ]
        if there:
            found.append((party, group(_pick(dice, there), sides[1], party)))
    return found


def _high(difference: float) -> str:
    """Who stands higher, by how many levels the party is above the foes."""
    return NOBODY if abs(difference) < 1 else "party" if difference > 0 else "foes"


# -- Checking a map ------------------------------------------------------------------------


def check_map(board: Board, ask: Ask, sides: tuple[int, int], ways: Ways) -> list[str]:
    """What is wrong with a made map, in words; empty when it is fair to fight on."""
    return _check_ground(board, ways) or _check_sides(board, ask, sides, ways)


def _check_ground(board: Board, ways: Ways) -> list[str]:
    """What is wrong with the map itself, whoever starts where."""
    squares = [sq for sq in _squares(board) if board.char(sq) is not None]
    full = sum(1 for sq in squares if not board.is_open(sq) or sq in board.objects) / len(squares)
    if not FILLED[0] <= full <= FILLED[1]:
        return ["the map is too bare or too cramped"]
    every = [sq for sq in squares if can_stand(board, sq, ways)]
    walked = _walked(board, every[len(every) // 2], ways)
    if len(every) - len(walked) > CUT_OFF * len(every):
        return ["part of the map can't be reached"]
    return []


def _walked(board: Board, start: Square, ways: Ways) -> Collection[Square]:
    """Every square that can be walked to from ``start``."""
    dearest = max([*ways.cost.values(), *ways.climb])
    return reach(board, start, len(_squares(board)) * dearest, (), ways).keys()


def _check_sides(board: Board, ask: Ask, sides: tuple[int, int], ways: Ways) -> list[str]:
    """What is wrong with where the two sides start."""
    party, foes = board.starts(foes=False), board.starts(foes=True)
    if len(party) < sides[0] or len(foes) < sides[1]:
        return ["no room to start"]
    problems = []
    near, far = STARTS[ask.start]
    if not near <= min(steps(a, b) for a in party for b in foes) <= far:
        problems.append("the sides are too near or too far apart")
    if _high(_level(board, party) - _level(board, foes)) != ask.high:
        problems.append("the high ground is not where it was asked for")
    if not {*party, *foes} <= _walked(board, party[0], ways):
        problems.append("the sides can't reach each other")

    def open_to(others: Sequence[Square]) -> Callable[[Square], bool]:
        """Whether any of ``others`` sees all of whoever stands on a square."""
        return lambda sq: any(look(board, o, sq, ways).state == "clear" for o in others)

    for name, own, other in (("party", party, foes), ("foes", foes, party)):
        hides = [
            sq
            for sq in reach(board, own[0], SHELTER, (), ways)
            if look(board, other[0], sq, ways).state != "clear"
        ]
        if len(hides) < min(len(own), 3):
            problems.append(f"nothing for the {name} to hide behind")
        elif ask.start.startswith(name) and 2 * sum(map(open_to(other), own)) > len(own):
            problems.append(f"the {name} stand in the open")
    return problems


def _level(board: Board, squares: Sequence[Square]) -> float:
    return sum(board.level(sq) for sq in squares) / len(squares)
