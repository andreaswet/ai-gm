"""Ships' deck plans, and two of them lashed together for a fight across both (D-236, D-261).

A setting pack may name one TOML file of deck plans. It holds:

- ``tags`` and ``counts_as``, as on a board (:mod:`aigm.core.board`), for the whole file. The
  tag ``"="`` names the planks between the ships; code lays them, so no plan may draw one.
- ``title``: what the joined map is called, with ``{ours}`` and ``{theirs}`` for the ships.
- ``sea``: the character of the water round the ships, and ``sea_level``: how many levels it
  lies above the hold's floor.
- ``debris``: objects strewn about a ship by how much of its hull is lost.
- ``[plans.<type>]``: one ship, written like a board without start squares, its bow to the
  left. ``fits`` lists other ship types that use the same plan. ``?`` is water. The lowest
  floor is the hold, with the decks above it.

Code lays the two plans side by side as the ships lie, with a strip of water between, and puts
planks across where both have an open side at about the same height. All of it comes from one
logged roll. Which ships are lashed, and how, is for the ruleset to say, as :class:`Lashed`.
"""

from __future__ import annotations

import logging
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Any

from aigm.core.board import (
    MAP_FIELDS,
    MAX_SIDE,
    Board,
    BoardError,
    Floor,
    Square,
    Thing,
    Ways,
    at_floor,
    can_stand,
    column,
    floor_of,
    parse_board,
    reach,
    steps,
)
from aigm.core.mapmaker import (
    CUT_OFF,
    DIGITS,
    KEEP,
    mirrored,
    pick,
    squares,
    stamp,
    trimmed,
    turned,
    walked,
)
from aigm.dice import Dice

log = logging.getLogger(__name__)

PLANK = "="
"""The character of a crossing between the ships. The pack says what it is called."""
PLANKS, APART = 3, 3
"""The most planks between two ships, and the fewest squares from one to the next. There are at
least two, so nobody can hold the only way over, unless the ships are too small for it."""
TRIES = 20
STAND_OFF = 3
"""About how many steps from the planks each side starts."""
WRECKED = 12
"""Percent of a ship's squares with debris on them when its whole hull is lost."""


@dataclass(frozen=True)
class Decks:
    """A pack's deck plans, by every ship type that has one."""

    plans: dict[str, Board]
    sea: str
    title: str
    plank: str
    sea_level: int = 0
    debris: tuple[str, ...] = ()

    def plan(self, ship: Ship) -> Board | None:
        """The plan of a ship's type, or of the likest type that has one (D-331)."""
        return next((self.plans[t] for t in (ship.type, *ship.like) if t in self.plans), None)


@dataclass(frozen=True)
class Ship:
    """One of two ships lashed together."""

    place: str
    type: str
    name: str
    worn: int = 0
    """How much of its hull is lost, in percent."""
    like: tuple[str, ...] = ()
    """Other types whose decks may stand in for its own, the likest first."""


@dataclass(frozen=True)
class Lashed:
    """The party's ship and the one lashed to it, as the ruleset gives them."""

    ours: Ship
    theirs: Ship
    starboard: bool = True
    """Whether the other ship lies off the starboard side of the party's, else off port."""
    against: bool = False
    """Whether the bows point opposite ways."""
    aboard: bool = False
    """Whether the party is on the other ship already."""

    @property
    def map_id(self) -> str:
        side, bows = (
            "starboard" if self.starboard else "port",
            "against" if self.against else "along",
        )
        return f"{self.ours.place}_{side}_{bows}"


# -- Reading the plans ---------------------------------------------------------------------


def parse_decks(data: Mapping[str, Any]) -> Decks:
    """The checked deck plans; :class:`BoardError` says what is wrong with the file."""
    known = {"title", "tags", "counts_as", "sea", "sea_level", "debris", "plans"}
    if unknown := data.keys() - known:
        raise BoardError(f"deck plans: unknown fields {', '.join(sorted(unknown))}")
    tags, sea, level = data.get("tags"), data.get("sea"), data.get("sea_level", 0)
    debris, plans = data.get("debris", []), data.get("plans")
    title = data.get("title")
    if not isinstance(tags, dict) or KEEP in tags or not {sea, PLANK} <= tags.keys():
        raise BoardError(f"deck plans: tags must name the sea and {PLANK!r}, and not {KEEP!r}")
    if not isinstance(title, str) or "{ours}" not in title or "{theirs}" not in title:
        raise BoardError("deck plans: title must hold {ours} and {theirs}")
    drawn = {**{char: tag for char, tag in tags.items() if char != PLANK}, KEEP: "keep"}
    if type(level) is not int or not 0 <= level <= 9:
        raise BoardError("deck plans: sea_level must be 0 to 9")
    if not isinstance(debris, list) or not all(isinstance(name, str) for name in debris):
        raise BoardError("deck plans: debris must be a list of names")
    if not isinstance(plans, dict) or not plans:
        raise BoardError("deck plans: it needs [plans.<ship type>]")
    fields = set(MAP_FIELDS) - {"starts", "changes", "counts_as"}
    found: dict[str, Board] = {}
    for name, row in plans.items():
        label = f"deck plan {name}"
        if not isinstance(row, dict) or not isinstance(row.get("grid"), str):
            raise BoardError(f"{label} must be a table with a grid")
        if unknown := row.keys() - fields - {"grid", "fits"}:
            raise BoardError(f"{label} has unknown fields {', '.join(sorted(unknown))}")
        more = {key: row[key] for key in fields if key in row}
        kinds = data.get("counts_as")
        board = parse_board(label, label, row["grid"], drawn, counts_as=kinds, part=True, **more)
        if board.width > MAX_SIDE - 2 or 2 * board.height > MAX_SIDE - 3:
            raise BoardError(f"{label} is too large to lie beside another ship")
        fits = row.get("fits", [])
        if not isinstance(fits, list) or not all(isinstance(f, str) for f in fits):
            raise BoardError(f"{label}: fits must be a list of ship types")
        for kind in (name, *fits):
            if kind in found:
                raise BoardError(f"deck plans: two plans for {kind}")
            found[kind] = board
    return Decks(found, str(sea), title, str(tags[PLANK]), level, tuple(debris))


@lru_cache(maxsize=8)
def _read(text: str) -> Decks:
    return parse_decks(tomllib.loads(text))


def read_decks(text: str) -> tuple[Decks | None, str | None]:
    """A setting pack's ``decks`` file, and why it can't be used. Plans are kept between page
    loads: a pack is read afresh for each."""
    try:
        return _read(text), None
    except ValueError as exc:
        return None, str(exc)


# -- Two ships side by side ----------------------------------------------------------------


def lash(
    decks: Decks, pair: Lashed, sides: tuple[int, int], ways: Ways, dice: Dice
) -> Board | None:
    """The map of a fight across both ships, or ``None`` when no try works out. ``sides`` are
    how many start in the party and among the foes."""
    (seed,) = dice.roll(1, 1_000_000, "boarding map")
    own = Dice(seed)
    for n in range(TRIES):
        board = _lay(decks, pair, ways, own, 2 if n < TRIES // 2 else 1)
        manned = man(board, pair, sides, ways) if board is not None else None
        if manned is not None and _whole(manned, decks.sea, ways):
            return Board.from_json(trimmed(manned, pair.map_id))
    log.warning("no map for a boarding of a %s from a %s", pair.theirs.type, pair.ours.type)
    return None


def _lay(decks: Decks, pair: Lashed, ways: Ways, dice: Dice, fewest: int) -> Board | None:
    """Both plans on the water, with planks and debris; ``None`` with too few planks."""
    ours, theirs = decks.plan(pair.ours), decks.plan(pair.theirs)
    if ours is None or theirs is None:
        return None
    if pair.against:
        theirs = turned(mirrored(theirs))
    # The party's bow points left, so what lies to starboard is at the top of the map.
    upper, lower = (theirs, ours) if pair.starboard else (ours, theirs)
    width, gap = max(ours.width, theirs.width) + 2, 1 + upper.height
    tags = {char: tag for char, tag in ours.tags.items() if char != KEEP}
    board = Board(
        pair.map_id,
        decks.title.replace("{ours}", pair.ours.name).replace("{theirs}", pair.theirs.name),
        (decks.sea * width,) * (gap + lower.height + 2),
        {**tags, PLANK: decks.plank},
        place=pair.theirs.place,
        counts_as=dict(ours.counts_as),
    )
    for plan, y in ((upper, 1), (lower, gap + 1)):
        x = dice.roll(1, width - 1 - plan.width, "ship")[0]
        board = stamp(board, plan, x, y)
    board = _flood(board, decks)
    open_sides = [x for x in range(width) if _level_across(board, x, gap, decks.sea, ways)]
    planks: list[int] = []
    while open_sides and len(planks) < PLANKS:
        planks.append(pick(dice, open_sides))
        open_sides = [x for x in open_sides if abs(x - planks[-1]) >= APART]
    if len(planks) < fewest:
        return None
    for x in planks:
        board = _bridge(board, x, gap)
    for ship in (pair.ours, pair.theirs):
        board = _wreck(board, decks, ship.worn, (ship is pair.theirs) == pair.starboard, gap, dice)
    return board


def _flood(board: Board, decks: Decks) -> Board:
    """The board with the water at its own height."""
    level = str(decks.sea_level)
    heights = board.heights or tuple("0" * board.width for _ in board.rows)
    return replace(
        board,
        heights=tuple(
            "".join(level if c == decks.sea else h for c, h in zip(row, high, strict=True))
            for row, high in zip(board.rows, heights, strict=True)
        ),
    )


def _rims(board: Board, x: int, gap: int) -> tuple[Square, Square]:
    """The highest squares of the two ships on either side of the water between them."""
    return column(board, x, gap - 1)[-1], column(board, x, gap + 1)[-1]


def _level_across(board: Board, x: int, gap: int, sea: str, ways: Ways) -> bool:
    """Whether a plank can lie here: both ships have an open side, at about one height."""
    ends = above, below = _rims(board, x, gap)
    floor = floor_of(above)
    lines = [board.edges.get((at_floor(x, y, floor), "n")) for y in (gap, gap + 1)]
    return (
        floor == floor_of(below)
        and abs(board.level(above) - board.level(below)) <= 2
        and all(board.char(sq) != sea and can_stand(board, sq, ways) for sq in ends)
        and not any(board.kind(name) in ways.walls for name in lines)
    )


def _bridge(board: Board, x: int, gap: int) -> Board:
    """The board with a plank across the water, and the rails there gone."""
    above, below = _rims(board, x, gap)
    floor = floor_of(above)
    level = DIGITS[(board.level(above) + board.level(below)) // 2]

    def put(old: Floor) -> Floor:
        rows, heights = list(old.rows), list(old.heights)
        rows[gap] = rows[gap][:x] + PLANK + rows[gap][x + 1 :]
        heights[gap] = heights[gap][:x] + level + heights[gap][x + 1 :]
        return Floor(tuple(rows), tuple(heights))

    gone = {(at_floor(x, y, floor), "n") for y in (gap, gap + 1)}
    board = replace(board, edges={at: n for at, n in board.edges.items() if at not in gone})
    if not floor:
        ground = put(Floor(board.rows, board.heights))
        return replace(board, rows=ground.rows, heights=ground.heights)
    floors = [put(f) if n == floor else f for n, f in enumerate(board.floors, 1)]
    return replace(board, floors=tuple(floors))


def _wreck(board: Board, decks: Decks, worn: int, upper: bool, gap: int, dice: Dice) -> Board:
    """The board with debris about one of the ships, as much as its hull has suffered."""
    percent = WRECKED * worn // 100
    if not percent or not decks.debris:
        return board
    keep = {end for link in board.links for end in (link.a, link.b)}
    planks = _planks(board)
    objects = dict(board.objects)
    for sq in squares(board):
        if (sq[1] < gap) != upper or not board.is_open(sq) or board.char(sq) == decks.sea:
            continue
        if sq in objects or sq in keep or any(steps(sq, plank) <= 1 for plank in planks):
            continue
        if dice.roll(1, 100)[0] <= percent:
            objects[sq] = Thing(pick(dice, decks.debris))
    return replace(board, objects=objects)


def _planks(board: Board) -> list[Square]:
    return [sq for sq in squares(board) if board.char(sq) == PLANK]


def _whole(board: Board, sea: str, ways: Ways) -> bool:
    """Whether every deck and both holds can be walked to from where the party starts, and the
    water can't."""
    decks = [sq for sq in squares(board) if can_stand(board, sq, ways) and board.char(sq) != sea]
    found = walked(board, board.starts(foes=False)[0], ways)
    if any(board.char(sq) == sea for sq in found):
        return False
    return sum(sq not in found for sq in decks) <= CUT_OFF * len(decks)


# -- Who is where --------------------------------------------------------------------------


def on_theirs(board: Board, square: Square, pair: Lashed) -> bool | None:
    """Whether a square is on the other ship, not the party's; ``None`` between them."""
    planks = _planks(board)
    if not planks or square[1] == planks[0][1]:
        return None
    return (square[1] < planks[0][1]) == pair.starboard


def man(board: Board, pair: Lashed, sides: tuple[int, int], ways: Ways) -> Board | None:
    """The map with each side on its own ship near the planks, or with the party already over
    on the other ship; ``None`` when there is no room."""
    planks = _planks(board)
    ends = {end for link in board.links for end in (link.a, link.b)}
    near = {
        sq: n
        for sq, n in reach(board, planks[len(planks) // 2], MAX_SIDE, (), ways).items()
        if floor_of(sq) == floor_of(planks[0])
        and sq not in ends
        and sq not in board.objects
        and ways.cost.get(board.kind(board.tag(sq)) or "", 1) == 1
    }

    def group(theirs: bool, size: int, off: int) -> list[Square]:
        own = [sq for sq in near if on_theirs(board, sq, pair) is theirs]
        return sorted(own, key=lambda sq: (abs(near[sq] - off), sq))[:size]

    party = group(pair.aboard, sides[0], 1 if pair.aboard else STAND_OFF)
    if pair.aboard:
        near = {sq: n for sq, n in near.items() if all(steps(sq, p) > STAND_OFF for p in party)}
    foes = group(True, sides[1], STAND_OFF)
    if not party or not foes:
        return None
    return replace(board, first={"party": tuple(party), "foes": tuple(foes)})
