"""The party's silver, for its ship (D-292, #1004).

A ship's block keeps ``unshared``: what the ship earned, less what was spent on it, since the
plunder was last divided. It never goes below nothing: what the party then spends on the ship is
its own silver, and no debt that the crew's next share pays.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from aigm.ruleset import IntentError

if TYPE_CHECKING:
    from aigm.rulesets.d20_dr.sheet import Changes

UNSHARED = "unshared"


@dataclass(frozen=True)
class Purse:
    """The party's silver, for the ship: ``who`` pays in this order, and the first is paid.
    ``paid`` is what was handed over for the same thing on an earlier turn."""

    changes: Changes
    ship: str
    who: Sequence[str]
    paid: int = 0

    def silver(self) -> int:
        return self.paid + sum(_coins(self.changes, pc) for pc in self.who)

    def pay(self, cost: int, what: str) -> None:
        if cost > self.silver():
            raise IntentError(f"{what} costs {cost} silver; you have {self.silver()}")
        self._count(-cost)  # also what was handed over before: the ship cost it
        due = max(0, cost - self.paid)
        for pc in self.who:
            part = min(due, _coins(self.changes, pc))
            add_silver(self.changes, pc, -part)
            due -= part

    def earn(self, silver: int) -> None:
        add_silver(self.changes, self.who[0], silver)
        self._count(silver)

    def _count(self, silver: int) -> None:
        held = dict(self.changes[self.ship].get("ship") or {})
        left = max(0, held.get(UNSHARED, 0) + silver)
        if left != held.get(UNSHARED, 0):
            self.changes.set(self.ship, "ship", {**held, UNSHARED: left})


def purse(
    changes: Changes, ship: str, pcs: Sequence[str], actor: str, paid: object = None
) -> Purse:
    if paid is not None and (type(paid) is not int or paid < 0):
        raise IntentError("paid is the silver handed over before, a whole number")
    others = [pc for pc in pcs if pc != actor and pc in changes]
    return Purse(changes, ship, (actor, *others), paid if type(paid) is int else 0)


def _coins(changes: Changes, pc: str) -> int:
    return int((changes[pc].get("coins") or {}).get("silver", 0))


def add_silver(changes: Changes, pc: str, silver: int) -> None:
    """More silver for one character, or less."""
    if silver:
        coins = dict(changes[pc].get("coins") or {})
        changes.set(pc, "coins", {**coins, "silver": _coins(changes, pc) + silver})
