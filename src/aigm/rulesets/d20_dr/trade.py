"""Silver in port: selling cargo and paying for what the ship needs (D-292, #1004).

Prices come from the rules pack, and a port may have its own for goods (see ``market``):
``[sea.goods]`` for a slot of cargo, ``[sea.repair]`` and ``[sea.upgrades]`` for the shipwright,
and ``[sea.stores]`` (silver a day for every ten of the crew, by store). A specialist with
``cargo`` makes goods sell for that much more, in percent. Code takes and pays the silver, so the
GM never sets a price for these.
``ransom`` in ``[sea]`` is no price: it is the most silver the GM may let anyone pay for each
prisoner handed over.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from aigm.ruleset import JSON, IntentError
from aigm.rulesets.d20_dr import hold
from aigm.rulesets.d20_dr.purse import Purse
from aigm.rulesets.d20_dr.sea import STORES, Sea
from aigm.rulesets.d20_dr.sheet import Changes

# --- cargo ---


def price(sea: Sea, block: JSON, what: str) -> int:
    """What a slot of these goods usually brings, or 0 when the rules pack doesn't say."""
    name = hold.find(dict.fromkeys(sea.goods, 0), what)
    if name is None:
        return 0
    more = sum(one.cargo for one in sea.aboard(block))
    return sea.goods[name].price * (100 + more) // 100


def worth(sea: Sea, block: JSON, what: str, slots: int, *, buying: bool = False) -> int:
    """What so many slots of these goods sell for here, or cost."""
    name = hold.find(dict.fromkeys(sea.goods, 0), what) or what
    return sea.market.cost(price(sea, block, what), name, slots, buying=buying)


def traded(sea: Sea, changes: Changes, what: str, slots: int, *, buying: bool = False) -> None:
    """Count goods that changed hands against what the port trades at its own price."""
    name = hold.find(dict.fromkeys(sea.goods, 0), what) or what
    sea.market.trade(changes, name, slots, buying=buying)


def for_sale(sea: Sea, block: JSON) -> dict[str, int]:
    """The slots of each goods aboard that has a price, the dearest first."""
    held = {what: n for what, n in hold.goods(block).items() if price(sea, block, what)}
    return dict(sorted(held.items(), key=lambda row: -worth(sea, block, row[0], 1)))


def sell(sea: Sea, block: JSON, what: object, slots: object, purse: Purse) -> str:
    """Sell one of the goods, or all that has a price: what was sold, in a few words."""
    stock = for_sale(sea, block)
    if what not in (None, ""):
        aboard = hold.goods(block)
        if (name := hold.find(aboard, str(what))) is None:
            raise IntentError(f"the hold has: {hold.words(aboard) or 'nothing'}")
        if name not in stock:
            raise IntentError(f"the rules give no price for {name}; the GM says who wants it")
        stock = {name: stock[name]}
    if not stock:
        raise IntentError("the hold has nothing to sell")
    if slots is not None:
        if type(slots) is not int or not 1 <= slots <= sum(stock.values()) or len(stock) > 1:
            raise IntentError(f"name one of the goods and at most its slots: {hold.words(stock)}")
        stock = dict.fromkeys(stock, slots)
    silver = sum(worth(sea, block, name, n) for name, n in stock.items())
    changes, ship, left = purse.changes, purse.ship, hold.goods(block)
    for name, n in stock.items():
        hold.take(left, name, n)
        traded(sea, changes, name, n)
    changes.set(ship, "ship", {**changes[ship]["ship"], **hold.filled(left)})
    purse.earn(silver)
    changes.notes.append(
        f"Sold: {hold.words(stock)} (slots) for {silver} silver. The buyer has paid in full."
    )
    sold = f"{hold.slots(sum(stock.values()))} · {silver:,} silver"
    return f"{next(iter(stock))}, {sold}" if len(stock) == 1 else sold


def on_sale(sea: Sea, block: JSON) -> dict[str, tuple[int, bool]]:
    """What a slot of each goods costs that this port has on open sale, and whether it still has
    it cheap: the cheapest for their kind first. What it pays well for it doesn't sell."""
    have = {what: percent for what, percent in sea.market.percent.items() if percent <= 100}
    found = {
        what: (
            worth(sea, block, what, 1, buying=True),
            percent < 100 and sea.market.left.get(what, 0) > 0,
        )
        for what, percent in have.items()
    }
    return dict(sorted(found.items(), key=lambda row: row[1][0]))


def buy(sea: Sea, block: JSON, what: str, slots: int, purse: Purse, port: bool) -> None:
    """Goods with a price come aboard only against silver, never for less than they would sell
    for here."""
    if not price(sea, block, what):
        return
    if not port:
        raise IntentError(
            f"{what} is bought in port. Goods carried for someone else are called freight"
        )
    purse.pay(cost := worth(sea, block, what, slots, buying=True), f"{hold.slots(slots)} of {what}")
    traded(sea, purse.changes, what, slots, buying=True)
    purse.changes.notes.append(f"Bought for {cost} silver, paid in full.")


# --- stores ---


def stores_cost(sea: Sea, block: JSON, days: Mapping[str, Any]) -> int:
    tenths = sum(sea.stores.get(store, 0) * (days.get(store) or 0) for store in STORES)
    return -(-tenths * max(1, block["crew"]) // 10)


# --- new hands ---


def hands(sea: Sea, room: int, silver: int) -> int:
    """How many the party can hire: as many as there is room and silver for."""
    return min(room, silver // sea.hire) if sea.hire else 0


def hire(sea: Sea, block: JSON, room: int, count: object, purse: Purse) -> int:
    """Hire ``count`` hands, or as many as the party can. Returns how many."""
    name = purse.changes.name(purse.ship)
    if not sea.hire:
        raise IntentError("nobody can be hired by these rules; the GM says who joins")
    if not room:
        raise IntentError(f"{name} has no room for more crew")
    count = max(1, hands(sea, room, purse.silver())) if count is None else count
    if type(count) is not int or not 1 <= count <= room:
        raise IntentError(f"count is a whole number from 1 to {room}")
    purse.pay(cost := count * sea.hire, "hiring them" if count > 1 else "a hand")
    held = purse.changes[purse.ship]["ship"]
    purse.changes.set(purse.ship, "ship", {**held, "crew": (now := block["crew"] + count)})
    purse.changes.notes.append(
        f"{count} new hand{'' if count == 1 else 's'} for {cost} silver, paid. "
        f"The crew of {name} is now {now} of {block['crew_max']}."
    )
    return count


# --- the plunder ---


@dataclass(frozen=True)
class Split:
    """How plunder is divided: silver for each of the crew, and what the party keeps."""

    hand: int
    crew: int
    party: int


def split(silver: int, block: JSON, pcs: int, half: bool, captain: int = 1) -> Split:
    """The crew's half, or equal shares for everyone with ``captain`` of them for the captain."""
    crew = block["crew"]
    hand = silver // 2 // crew if half and crew else silver // (crew + pcs + captain - 1)
    return Split(hand, hand * crew, silver - hand * crew)


def fair(silver: int, block: JSON, pcs: int, least: int) -> int:
    """The least silver for each of the crew that lifts its spirits when ``silver`` is what
    the ship earned: the smaller of its half and equal shares."""
    ways = [split(silver, block, pcs, half).hand for half in (True, False)]
    return max(least, min(ways))
