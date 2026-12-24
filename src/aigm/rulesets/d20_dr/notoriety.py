"""How notorious the party is at sea, from 0 to 100, and who comes for it (D-258, issue #960).

Kept by code on the party's characters. The rules pack turns it on with ``[sea.notoriety]``:

- ``beaten``: how much beating a ship under a nation's flag adds.
- ``bribe``: the silver officials in a nation's port ask to take one point off.

``[sea.hunters.<id>]`` are the ships that come: written like a meeting, with ``from``, the least
notoriety that brings them. With ``flag = true`` they sail for the nation that likes the party
least.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from typing import TYPE_CHECKING

from aigm.core import standing
from aigm.dice import Dice
from aigm.ruleset import JSON, IntentError
from aigm.rulesets.d20_dr import nations

if TYPE_CHECKING:
    from aigm.rulesets.d20_dr.sea import Meeting, Sea
    from aigm.rulesets.d20_dr.sheet import Changes

NOTORIETY = "notoriety"
MOST = 100


@dataclass(frozen=True)
class Notoriety:
    beaten: int = 10
    bribe: int = 20

    def __post_init__(self) -> None:
        if self.beaten < 0 or self.bribe < 1:
            raise ValueError("sea.notoriety: beaten is 0 or more and bribe 1 or more")


def _held(char: JSON) -> int:
    points = char.get(NOTORIETY)
    return points if type(points) is int else 0


def now(changes: Changes) -> int:
    """The party's notoriety: the most any of its characters, living or dead, has earned."""
    return max((_held(changes[eid]) for eid in changes.ids()), default=0)


def _set(changes: Changes, pcs: Collection[str], points: int) -> None:
    """Everyone in the party has the same, and so has whoever earned it before them."""
    for eid in changes.ids():
        if (eid in pcs or _held(changes[eid])) and _held(changes[eid]) != points:
            changes.set(eid, NOTORIETY, points)


def beaten(sea: Sea, changes: Changes, ship: str, pcs: Collection[str]) -> None:
    """The party has beaten ``ship``: what its nation, its rivals and the hunters make of it."""
    friend = nations.friend_against(changes, ship)
    if not nations.beaten(sea.nations, changes, ship) or sea.notoriety is None:
        return
    if friend is not None:
        name = changes.name(friend)
        changes.notes.append(f"{name} stands behind you: your notoriety does not rise.")
        return
    was = now(changes)
    points = min(MOST, was + sea.notoriety.beaten)
    if points > was:
        _set(changes, pcs, points)
        cure = "" if was else " Officials in any nation's port can be paid to lower it."
        changes.notes.append(f"Your notoriety rises to {points} of {MOST}.{cure}")


def _hunters(sea: Sea, points: int) -> tuple[Meeting, ...]:
    return tuple(h for h in sea.hunters if points >= h.least) if points else ()


def hunters(sea: Sea, changes: Changes, dice: Dice) -> tuple[Meeting, ...]:
    """Who may have come for the party when something is met at sea, or nobody."""
    points = now(changes)
    rows = _hunters(sea, points)
    return rows if rows and dice.roll(1, MOST, label="notoriety")[0] <= points else ()


def facts(sea: Sea, changes: Changes) -> tuple[tuple[str, str], ...]:
    """For the ship's panel; nothing while no one knows the party."""
    points = now(changes)
    if not points:
        return ()
    hunted = " · draws hunters" if _hunters(sea, points) else ""
    return (("Notoriety", f"{points} of {MOST}{hunted}"),)


def pay(
    sea: Sea, changes: Changes, actor: str, pcs: Collection[str], place: object, silver: object
) -> str:
    """Officials take silver to forget. Returns why they won't, or empty when it is done.
    Without ``silver`` it pays off everything."""
    if sea.notoriety is None:
        raise IntentError("this game keeps no notoriety")
    if silver is not None and (type(silver) is not int or silver < 1):
        raise IntentError("silver must be a whole number, 1 or more")
    entities = {eid: changes[eid] for eid in changes.ids()}
    if standing.holder(entities, place) is None:
        return "Officials take payment only in a nation's port"
    points, price = now(changes), sea.notoriety.bribe
    if not points:
        return "You have no notoriety to pay off"
    if silver is not None and silver < price:
        return f"The officials want at least {price} silver"
    off = points if silver is None else min(points, silver // price)
    coins = dict(changes[actor].get("coins") or {})
    have = coins.get("silver", 0)
    if off * price > have:
        return f"The officials want {off * price} silver; you have {have}"
    coins["silver"] = have - off * price
    changes.set(actor, "coins", coins)
    _set(changes, pcs, points - off)
    changes.notes.append(
        f"The officials take {off * price} silver. "
        f"Your notoriety falls to {points - off} of {MOST}."
    )
    return ""
