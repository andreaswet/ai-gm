"""Land fights on a square-grid board for d20_dr (D-236, issue #915).

The pack's ``[movement]`` table gives the numbers, in feet: ``square`` (a square's side),
``round`` (how far anyone walks in a round), ``reach`` (how far a reach weapon strikes) and
``slow`` (how many squares one square of hard ground counts as). Without the table, or in a
setting without boards, fights have no positions.

A fight on a board keeps ``board`` (the board's JSON plus ``size``, ``unit`` and ``at``, the
square of each fighter), ``moved`` (the squares each has walked this round) and
``foes_done`` (the foes have had their part of the round, while the hero's still goes on).
There is no roll to leave a melee, no cover and no high ground: its book has none.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from typing import Any

from aigm.core.board import (
    Board,
    Square,
    Walk,
    Ways,
    apart,
    beside,
    free_start,
    open_doors,
    path,
    reach,
    walks,
)
from aigm.core.sight import Sight, look
from aigm.ruleset import JSON

UNIT = "feet"
HARD = ("rough", "water", "half_wall", "rail", "ladder")
"""Ground, edges and links that slow a walk. More than one at a time slows it no further."""


@dataclass(frozen=True)
class Movement:
    square: int
    round: int
    reach: int
    slow: int

    @property
    def steps(self) -> int:
        """Squares of open ground anyone walks in a round."""
        return self.round // self.square


def read(data: dict[str, Any]) -> Movement | None:
    row = data.get("movement")
    if row is None:
        return None
    for key in ("square", "round", "reach", "slow"):
        if type(row.get(key)) is not int or row[key] < 1:
            raise ValueError(f"movement.{key} must be a whole number >= 1")
    return Movement(row["square"], row["round"], row["reach"], row["slow"])


def ways(move: Movement) -> Ways:
    """What the names on a board do to walking and sight."""
    return Ways(
        walls=frozenset({"wall", "window"}),
        solid=frozenset({"wall", "half_wall", "tree"}),
        tall={"wall": 4, "door": 4, "window": 4, "tree": 4, "bush": 2, "half_wall": 1},
        thin=frozenset({"window", "tree", "bush"}),
        opens={"door": "open_door"},
        cost=dict.fromkeys(HARD, move.slow),
    )


def begin(fight: JSON, board: JSON, move: Movement, foes: list[str]) -> JSON:
    """A fight just begun, set on ``board`` with nobody on it yet."""
    return {**fight, "foes": foes, "board": {**board, "size": move.square, "unit": UNIT, "at": {}}}


def next_round(fight: JSON) -> JSON:
    """The fight with everyone's movement back and the foes yet to act."""
    return {k: v for k, v in fight.items() if k not in ("moved", "foes_done")}


class Ground:
    """The board of a fight and who stands where. Moves change it; :meth:`into` saves it.

    ``party`` are those on the player's side, and ``up`` says who still stands: the others
    neither bar the way nor take up a square. ``pace`` has the feet of those who walk faster
    than the rest in a round."""

    def __init__(
        self,
        move: Movement,
        fight: JSON,
        party: Collection[str],
        up: Callable[[str], bool],
        pace: dict[str, int] | None = None,
    ) -> None:
        self.move, self.party, self._up, self._pace = move, party, up, pace or {}
        self.board = Board.from_json(fight["board"])
        self.at: dict[str, Square] = {e: tuple(sq) for e, sq in fight["board"]["at"].items()}
        self.moved: dict[str, int] = dict(fight.get("moved") or {})
        self.ways = ways(move)

    def into(self, fight: JSON) -> JSON:
        at = {eid: list(square) for eid, square in self.at.items()}
        board = {**fight["board"], **self.board.to_json(), "at": at}
        return {**fight, "board": board, "moved": dict(self.moved)}

    def standing(self) -> dict[str, Square]:
        return {eid: square for eid, square in self.at.items() if self._up(eid)}

    def _others(self, eid: str) -> tuple[set[Square], set[Square]]:
        """The squares ``eid`` can't pass (its foes'), and those it can't stop on (anyone's)."""
        others = {e: sq for e, sq in self.standing().items() if e != eid}
        foes = {sq for e, sq in others.items() if (e in self.party) != (eid in self.party)}
        return foes, set(others.values())

    def place(self, ids: Collection[str]) -> None:
        """Keep only the party's side, ``ids`` and the fallen on the board, and put each who
        is not on it yet on a free start square of their side, or the nearest free square to one."""
        ids = [*self.party, *ids]
        self.at = {e: square for e, square in self.at.items() if e in ids or not self._up(e)}
        for eid in dict.fromkeys(ids):
            if eid in self.at:
                continue
            _, occupied = self._others(eid)
            spot = free_start(self.board, eid not in self.party, occupied, self.ways)
            if spot is not None:
                self.at[eid] = spot

    # -- distance and sight ---------------------------------------------------------------

    def feet(self, eid: str, other: str) -> int:
        """Feet between two fighters; 0 is next to each other with nothing between."""
        if eid not in self.at or other not in self.at:
            return 0
        near = apart(self.board, self.at[eid], self.at[other])
        if near <= 1:
            near = 2 if self.sight(eid, other).state == "blocked" else 0
        return near * self.move.square

    def sight(self, eid: str, other: str) -> Sight:
        return look(self.board, self.at[eid], self.at[other], self.ways)

    def in_range(self, eid: str, other: str, limit: int | None, spot: Square | None = None) -> bool:
        """Whether ``eid``, on ``spot`` or where it stands, can strike or shoot ``other``
        with something that goes ``limit`` feet (``None`` is any distance)."""
        if eid not in self.at or other not in self.at:
            return True
        spot, target = spot or self.at[eid], self.at[other]
        if limit is not None and apart(self.board, spot, target) * self.move.square > limit:
            return False
        return look(self.board, spot, target, self.ways).state != "blocked"

    # -- walking --------------------------------------------------------------------------

    def pace(self, eid: str) -> int:
        """Squares of open ground ``eid`` can walk in a round."""
        return max(self.move.steps, self._pace.get(eid, 0) // self.move.square)

    def left(self, eid: str) -> int:
        """Squares of open ground ``eid`` can still walk this round."""
        return max(0, self.pace(eid) - self.moved.get(eid, 0))

    def spots(self, eid: str, steps: int) -> dict[Square, int]:
        """The squares ``eid`` can stop on within ``steps``, nearest first, with the steps to
        each; its own comes first."""
        if eid not in self.at:
            return {}
        foes, occupied = self._others(eid)
        found = reach(self.board, self.at[eid], steps, foes, self.ways)
        return {sq: n for sq, n in found.items() if sq not in occupied}

    def walks(self, eid: str, steps: int) -> dict[Square, Walk]:
        """The squares ``eid`` can walk to and stop on within ``steps``, and the way there."""
        if eid not in self.at:
            return {}
        foes, occupied = self._others(eid)
        found = walks(self.board, self.at[eid], steps, foes, self.ways)
        return {sq: w for sq, w in found.items() if sq != self.at[eid] and sq not in occupied}

    def _go(self, eid: str, square: Square, steps: int) -> None:
        self.board = open_doors(self.board, self.at[eid], square, self._others(eid)[0], self.ways)
        self.at[eid] = square
        self.moved[eid] = self.moved.get(eid, 0) + steps

    def walk_to(self, eid: str, square: Square, steps: int) -> bool:
        """Walk to ``square`` when it is within ``steps``."""
        found = self.spots(eid, steps)
        if square in found:
            self._go(eid, square, found[square])
        return square in found

    def close_in(self, eid: str, other: str, limits: Sequence[int | None], steps: int) -> bool:
        """Walk the shortest way to where one of ``limits`` gets at ``other``; ``False``,
        without a step, when that is more than ``steps`` away."""
        if any(self.in_range(eid, other, limit) for limit in limits):
            return True
        for square, cost in self.spots(eid, steps).items():
            if any(self.in_range(eid, other, limit, square) for limit in limits):
                self._go(eid, square, cost)
                return True
        return False

    def approach(self, eid: str, other: str, steps: int) -> bool:
        """Walk as far as ``steps`` go on the way to ``other``; ``False`` when stuck."""
        found = self.spots(eid, steps)
        if other not in self.at or len(found) < 2:
            return False
        foes, occupied = self._others(eid)
        goals = [
            sq
            for sq in beside(self.board, self.at[other], self.ways)
            if sq not in occupied and self.in_range(eid, other, self.move.square, sq)
        ]
        way = path(self.board, self.at[eid], goals, foes, self.ways) if goals else None
        if way is not None:
            best = next((sq for sq in reversed(way) if sq in found), self.at[eid])
        else:  # no way there, or no room next to them: as near as the ground allows
            best = min(found, key=lambda sq: (apart(self.board, sq, self.at[other]), found[sq]))
        if best == self.at[eid]:
            return False
        self._go(eid, best, found[best])
        return True

    def back_off(self, eid: str, steps: int) -> bool:
        """Walk to the square within ``steps`` farthest from every foe; ``False`` when no
        square is farther than this one."""
        foes, _ = self._others(eid)
        found = self.spots(eid, steps)
        if not foes or not found:
            return False

        def away(square: Square) -> int:
            return min(apart(self.board, square, foe) for foe in foes)

        best = max(found, key=lambda sq: (away(sq), -found[sq]))
        if away(best) <= away(self.at[eid]):
            return False
        self._go(eid, best, found[best])
        return True
