"""The sea round a fight: shore, reefs and where the ships lie, as the chart has them (D-252).

The pipeline cuts the cells round the party's ship out of the chart
(:attr:`aigm.ruleset.Action.waters`). A cell of the chart may be far larger than a whole sea
fight, so the board shows the cells drawn closer together: what lies south on the chart lies
south on the board.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from itertools import product

from aigm.core import hexes
from aigm.core.hexes import Hex, HexBoard
from aigm.dice import Dice
from aigm.ruleset import JSON
from aigm.rulesets.d20_dr.sea import Sea

LAND, REEF = "land", "reef"
TAGS = {"L": LAND, "R": REEF}
SPAN = 0.75
"""How many cells of the chart lie between the middle of the board and its north edge."""
REEFS = 6
"""One hex in this many of reef water is a reef."""
ROOM = 4
"""How many hexes a ship starts with ahead of its bow, where the board allows it."""


@dataclass(frozen=True)
class Lie:
    """How the ships lie as the fight begins, in compass degrees."""

    heading: int | None = None
    """The party's ship's, or ``None`` when it isn't known."""
    foes: Mapping[str, tuple[int, int]] = field(default_factory=dict)
    """Where each enemy ship is seen from the party's, and its heading."""


def cut_board(sea: Sea, waters: JSON, dice: Dice) -> HexBoard:
    """The chart round the ship as a board, with a ragged shore. Open sea needs no dice."""
    rows, (east, south) = waters["rows"], waters["at"]
    grid = [["."] * sea.width for _ in range(sea.height)]
    if any(cost != 1 for row in rows for cost in row):
        (seed,) = dice.roll(1, 1_000_000, label="shore and reefs")
        rough = Dice(seed)
        middle, step = (sea.width // 2, sea.height // 2), SPAN / (sea.height / 2)

        def cell(at: float, hexes_off: float, jag: int) -> int:
            return min(len(rows) - 1, max(0, math.floor(at + (hexes_off + (jag - 4) / 4) * step)))

        for y, x in product(range(sea.height), range(sea.width)):
            across, down = hexes.offset(middle, (x, y))
            jags = rough.roll(2, 7)
            cost = rows[cell(south, down, jags[0])][cell(east, across, jags[1])]
            if not cost:
                grid[y][x] = "L"
            elif cost > 1 and rough.roll(1, REEFS) == (1,):
                grid[y][x] = "R"
    return hexes.parse_hex_board(["".join(r) for r in grid], TAGS, (LAND, REEF))


def place(
    sea: Sea, board: HexBoard, party: str, foes: Sequence[str], lie: Lie, dice: Dice
) -> tuple[HexBoard, dict[str, JSON]]:
    """Each ship's hex and facing: the first enemy where it is seen from the party's ship, and
    both on their headings, as far as those leave ``ROOM`` ahead. Land that leaves no place
    for that gives way."""
    seen = lie.foes.get(foes[0])
    where = seen[0] if seen else dice.roll(1, 360, label="where the enemy lies")[0]
    ours = _facing(where + 30 if lie.heading is None else lie.heading)
    theirs = _facing(seen[1] if seen else where + 150)
    middle = (sea.width // 2, sea.height // 2)
    inner = list(product(range(1, sea.width - 1), range(1, sea.height - 1)))

    def lanes(nearest: int, farthest: int) -> list[tuple[tuple[int, int, int, int], Hex, Hex]]:
        return [
            ((_shut(board, at, foe), sea.start - far, -ahead, hexes.distance(at, middle)), at, foe)
            for far in range(nearest, farthest + 1)
            for at in inner
            if (foe := _toward(at, where, far)) in inner and foe != at
            for ahead in [_room(board, at, ours) + _room(board, foe, theirs)]
        ]

    half = sea.start // 2 + 1
    # Closer than half the usual distance only on a board too small for more.
    (shut, *_), at, foe = min(lanes(half, sea.start) or lanes(1, half))
    if shut:
        board = _clear(board, at, foe)
    spots = {party: (at, ours), foes[0]: (foe, theirs)}
    for other in foes[1:]:
        taken = [h for h, _ in spots.values()]
        free = [h for h in inner if board.is_open(h) and h not in taken] or [foe]
        beside = min(free, key=lambda h: (hexes.distance(h, foe) < 2, hexes.distance(h, foe), h))
        spots[other] = (beside, _facing(lie.foes[other][1]) if other in lie.foes else theirs)
    return board, {
        sid: {"at": hexes.hex_name(h), "facing": _with_room(board, h, facing)}
        for sid, (h, facing) in spots.items()
    }


def land_lies(board: HexBoard) -> str:
    """On which sides of the board there is land, in a sentence, or ""."""
    w, h = board.width, board.height
    edges = {
        "north": [(x, 0) for x in range(w)],
        "east": [(w - 1, y) for y in range(h)],
        "south": [(x, h - 1) for x in range(w)],
        "west": [(0, y) for y in range(h)],
    }
    share = {
        side: sum(board.tag(at) == LAND for at in edge) / len(edge) for side, edge in edges.items()
    }
    most = max(share.values())
    if not most:
        return ""
    sides = [side for side, part in share.items() if part >= min(most, 1 / 2)]
    if len(sides) == len(edges):
        return "Land lies on every side."
    return f"Land lies to the {' and '.join(filter(None, [', '.join(sides[:-1]), sides[-1]]))}."


def around(board: HexBoard, ships: Mapping[str, JSON]) -> str:
    """What the crew sees round the ships as the fight begins, in a sentence or two, or ""."""
    said = land_lies(board)
    reefs = [h for h in board.hexes() if board.tag(h) == REEF]
    if reefs:
        spots = [hexes.parse_hex(str(s["at"])) for s in ships.values()]
        near = any(hexes.distance(at, reef) <= 3 for at in spots if at for reef in reefs)
        said += " Reefs break the water" + (" around the ships." if near else ".")
    return said.strip()


def _facing(degrees: int) -> int:
    return round(degrees / 60) % 6


def _toward(at: Hex, degrees: int, far: int) -> Hex:
    turn = math.radians(degrees)
    return hexes.reach(at, far * math.sin(turn), -far * math.cos(turn))


def _shut(board: HexBoard, a: Hex, b: Hex) -> int:
    """How many hexes keep two ships from lying there in sight of each other."""
    land = sum(board.tag(h) == LAND for h in hexes.line(a, b))
    return land + (not board.is_open(a)) + (not board.is_open(b))


def _clear(board: HexBoard, a: Hex, b: Hex) -> HexBoard:
    lane = {*hexes.line(a, b), *hexes.neighbours(a), *hexes.neighbours(b)}
    rows = [
        "".join("." if (x, y) in lane else char for x, char in enumerate(row))
        for y, row in enumerate(board.rows)
    ]
    return hexes.parse_hex_board(rows, board.tags, board.closed)


def _room(board: HexBoard, at: Hex, facing: int) -> int:
    """How many hexes lie open ahead, up to ``ROOM``."""
    for n in range(ROOM):
        at = hexes.neighbour(at, facing)
        if not board.is_open(at):
            return n
    return ROOM


def _with_room(board: HexBoard, at: Hex, facing: int) -> int:
    """``facing`` when it has ``ROOM`` ahead, else the nearest one with the most: a ship must
    not leave the board, and so the fight, on its first move (D-252)."""
    turns = (0, 1, -1, 2, -2, 3)
    best = max(turns, key=lambda t: _room(board, at, hexes.turn(facing, t)))
    return hexes.turn(facing, best)
