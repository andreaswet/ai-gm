"""The prices nations put on the party's head for the ships it beats, and who comes for them
(D-258, D-376, issues #960 and #1218).

Each nation keeps its own price, in silver, with ``aigm.core.standing``. All of them together
are the party's notoriety, from 0 to 100. The rules pack turns it on with ``[sea.notoriety]``:

- ``beaten``: how much notoriety beating a ship under a nation's flag adds.
- ``bribe``: the silver one point of it is worth: on the party's head, and to officials.

``[sea.hunters.<id>]`` are the ships that come: written like a meeting, with ``from``, the least
notoriety that brings them. With ``flag = true`` they sail for the nation that pays most.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from aigm.core import standing
from aigm.dice import Dice
from aigm.ruleset import IntentError
from aigm.rulesets.d20_dr import nations

if TYPE_CHECKING:
    from aigm.rulesets.d20_dr.sea import Meeting, Sea
    from aigm.rulesets.d20_dr.sheet import Changes

MOST = 100


@dataclass(frozen=True)
class Notoriety:
    beaten: int = 10
    bribe: int = 20

    def __post_init__(self) -> None:
        if self.beaten < 0 or self.bribe < 1:
            raise ValueError("sea.notoriety: beaten is 0 or more and bribe 1 or more")


def prices(changes: Changes) -> dict[str, int]:
    """The nations that want the party, and what each pays."""
    held = standing.nations({eid: changes[eid] for eid in changes.ids()})
    return {nid: silver for nid, nation in held.items() if (silver := standing.price(nation))}


def now(sea: Sea, changes: Changes) -> int:
    """The party's notoriety."""
    total = sum(prices(changes).values())
    return 0 if sea.notoriety is None else min(MOST, -(-total // sea.notoriety.bribe))


def _set(changes: Changes, nid: str, silver: int) -> None:
    wanted = {**standing.kept(changes[nid], standing.WANTED)}
    wanted[standing.HEROES] = {**wanted.get(standing.HEROES, {}), "silver": silver}
    if not silver:
        del wanted[standing.HEROES]
    changes.set(nid, standing.WANTED, wanted)


def beaten(sea: Sea, changes: Changes, ship: str) -> None:
    """The party has beaten ``ship``: what its nation, its rivals and the hunters make of it."""
    if not nations.beaten(sea.nations, changes, ship) or sea.notoriety is None:
        return
    nid, before = changes[ship][standing.FLAG], prices(changes)
    was, name = before.get(nid, 0), changes.name(nid)
    silver = min(MOST * sea.notoriety.bribe, was + sea.notoriety.beaten * sea.notoriety.bribe)
    if silver > was:
        _set(changes, nid, silver)
        cure = "" if before else " Officials in its ports can be paid to drop it."
        does = "raises the price on your head to" if was else "puts a price on your head:"
        changes.notes.append(f"{name} {does} {silver:,} silver.{cure}")


def _hunters(sea: Sea, points: int) -> tuple[Meeting, ...]:
    return tuple(h for h in sea.hunters if points >= h.least) if points else ()


def hunters(sea: Sea, changes: Changes, dice: Dice) -> tuple[Meeting, ...]:
    """Who may have come for the party when something is met at sea, or nobody."""
    points = now(sea, changes)
    rows = _hunters(sea, points)
    return rows if rows and dice.roll(1, MOST, label="notoriety")[0] <= points else ()


def facts(sea: Sea, changes: Changes) -> tuple[tuple[str, str], ...]:
    """For the ship's panel; nothing while no nation wants the party."""
    total = sum(prices(changes).values())
    if sea.notoriety is None or not total:
        return ()
    hunted = " · hunted" if _hunters(sea, now(sea, changes)) else ""
    return (("Price on your head", f"{total:,} silver{hunted}"),)


def pay(sea: Sea, changes: Changes, actor: str, place: object, silver: object) -> str:
    """Officials take silver to forget what their nation wants the party for. Returns why they
    won't, or empty when it is done. Without ``silver`` it pays off everything there."""
    if sea.notoriety is None:
        raise IntentError("in this game no nation puts a price on a head")
    if silver is not None and (type(silver) is not int or silver < 1):
        raise IntentError("silver must be a whole number, 1 or more")
    nid = standing.holder({eid: changes[eid] for eid in changes.ids()}, place)
    if nid is None:
        return "Officials take payment only in a nation's port"
    price, name = prices(changes).get(nid, 0), changes.name(nid)
    if not price:
        return f"{name} has put no price on your head"
    off = price if silver is None else min(price, silver)
    coins = dict(changes[actor].get("coins") or {})
    have = coins.get("silver", 0)
    if off > have:
        return f"The officials want {off:,} silver; you have {have:,}"
    coins["silver"] = have - off
    changes.set(actor, "coins", coins)
    _set(changes, nid, price - off)
    left = f"The price on your head falls to {price - off:,}." if price > off else ""
    changes.notes.append(
        f"The officials take {off:,} silver. {left or f'{name} no longer wants you.'}"
    )
    return ""
