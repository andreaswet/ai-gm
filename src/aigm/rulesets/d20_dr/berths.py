"""A berth on somebody else's ship (D-382, issue #1226).

The heroes sail and fight in it as in their own, but it is under a captain: the ship's place
keeps ``under``, who that is and where the captain lets it sail. What the ship trades, takes
and spends is the captain's business, and in port the heroes get their share of it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from aigm.core.state import IN_SIGHT_OF
from aigm.dice import Dice
from aigm.ruleset import (
    UNDER,
    Action,
    IntentError,
)
from aigm.rulesets.d20_dr import market, nations, sailing, sheet, ships, trade, yard
from aigm.rulesets.d20_dr.offers import (
    Payday,
)
from aigm.rulesets.d20_dr.others import SIGHTED, forget
from aigm.rulesets.d20_dr.pack import RulesPack
from aigm.rulesets.d20_dr.pets import free_id
from aigm.rulesets.d20_dr.purse import UNSHARED, Purse, add_silver
from aigm.rulesets.d20_dr.sea import STORES
from aigm.rulesets.d20_dr.sheet import Changes
from aigm.rulesets.d20_dr.ships import ShipType

STORE_DAYS = 20
"""The days of each store a captain takes on in port."""
CAPTAINS = (
    *("take_command", "provision", "repair_ship", "upgrade_ship", "sell_cargo", "buy_cargo"),
    *("sell_prize", "freight", "hire_crew", "share_plunder", "crew_specialist"),
)
"""The actions that are the captain's to decide."""
PRIZE_WAYS = ("command", "bring")
"""And what may not be done with a beaten ship without them."""


def captain(changes: Changes, ship: object) -> str | None:
    """Who the party's ship is under, when that is none of the party."""
    under = changes[ship].get(UNDER) if isinstance(ship, str) and ship in changes else None
    return under["captain"] if isinstance(under, dict) else None


def facts(changes: Changes, ship: str) -> tuple[tuple[str, str], ...]:
    who = captain(changes, ship)
    if who is None or who not in changes:
        return ()
    names = ", ".join(changes.name(p) for p in _ports(changes, ship))
    return (("Captain", changes.name(who)), ("May sail to", names or "nowhere until an order"))


def _ports(changes: Changes, ship: str) -> list[str]:
    """Where the captain lets the ship sail to from where it lies."""
    lies = changes[ship].get("inside") if yard.in_port(changes, ship) else None
    return [p for p in changes[ship][UNDER]["to"] if p in changes and p != lies]


def kept(changes: Changes, ship: str) -> str:
    """Why the ship stays in port, or empty."""
    who = captain(changes, ship)
    if who is None or _ports(changes, ship):
        return ""
    return f"{changes.name(who)} has given no order, so the ship stays in port"


def refuses(changes: Changes, action: Action) -> str:
    """Why a hand on the ship can't do this, or empty."""
    who = captain(changes, changes[action.actor].get("own_ship"))
    if who is None:
        return ""
    prize = action.kind == "prize" and (
        action.params.get("way") in PRIZE_WAYS or action.params.get("old") == "bring"
    )
    return decides(changes, who) if action.kind in CAPTAINS or prize else ""


def decides(changes: Changes, who: str) -> str:
    name = changes.name(who)
    if sheet.is_dead(changes[who]):
        return f"{name} is dead, and the crew only wants to reach a port"
    return f"That is for {name} to decide, who is captain"


def off_course(changes: Changes, ship: str, to: object) -> str:
    """Why the captain won't have the ship sail to ``to``, or empty."""
    who = captain(changes, ship)
    if who is None or to in changes[ship][UNDER]["to"]:
        return ""
    return f"{changes.name(who)} is captain and won't sail there"


def moor(
    pack: RulesPack, changes: Changes, who: str, size: int, manned: float, had: str | None,
    here: Sequence[str], dice: Dice,
) -> str:  # fmt: skip
    """The captain's ship in the port among ``here``: the one they ``had``, mended, or a new one
    of their size. Returns its place ID."""
    port = next((p for p in here if changes[p].get("scale") == "location"), None)
    if port is None or pack.sea is None:
        raise IntentError("no ship lies here")
    types: Mapping[str, ShipType] = pack.ships
    old = ships.block(changes[had], types) if had in changes else None
    if had is not None and old is not None and not old.get("sunk"):
        ship = had
        block = {**changes[ship]["ship"], "hp": old["max_hp"], "broken": False}
        forget(changes, ship, IN_SIGHT_OF, SIGHTED, sailing.AT)
        changes.set(ship, "inside", port)
    else:
        fit = ships.of_size(types, size)
        if not fit:
            raise IntentError("the rules have no such ship")
        kind = types[fit[dice.roll(1, len(fit), label="the captain's ship")[0] - 1]]
        ship, block = free_id(changes, kind.id), {"type": kind.id}
        label = f"{changes.name(who)}'s {kind.name.lower()}"
        changes.create(ship, {"kind": "place", "scale": "area", "label": label, "inside": port,
                              "ship": {"type": kind.id}})  # fmt: skip
    most = {**ships.new_block(types[block["type"]]), **block}["crew_max"]
    held = {**block, "crew": max(1, round(manned * most)), UNSHARED: 0, "course": None}
    changes.set(ship, "ship", {**held, **dict.fromkeys(STORES, STORE_DAYS)})
    return ship


def pay_off(pack: RulesPack, changes: Changes, ship: str, pcs: Sequence[str]) -> Payday | None:
    """In port the captain sells what was taken, sees to the ship and shares out what she
    earned: a share for everyone aboard and two for the captain."""
    block = ships.block(changes[ship], pack.ships)
    if pack.sea is None or block is None or block.get("sunk") or not yard.in_port(changes, ship):
        return None
    money = Purse(changes, ship, pcs)
    sea = market.at(pack.sea, changes, ship)
    if not nations.refuses(changes, ship) and trade.for_sale(sea, block):
        trade.sell(sea, block, None, None, money)
    held = dict(changes[ship]["ship"])
    earned = min(held.get(UNSHARED, 0), money.silver())
    # The captain is none of the heroes: two shares more, not one more for one of them.
    share = trade.split(earned, block, len(pcs), False, 3).hand
    if earned:
        money.pay(earned, "the plunder")
        for pc in pcs:
            add_silver(changes, pc, share)
        yard.shared(pack.sea.spirits, changes, ship, block, len(pcs), earned, share)
    now = dict(changes[ship]["ship"])
    kept = {**now, "hp": block["max_hp"], "armor": block["armor_max"], "broken": False, UNSHARED: 0}
    kept |= {s: max(STORE_DAYS, now.get(s) or 0) for s in STORES}
    if kept != {**now, UNSHARED: now.get(UNSHARED, 0)}:
        changes.set(ship, "ship", kept)
    if not changes.deltas:
        return None
    captains = earned - share * (len(pcs) + block["crew"]) if earned else 0
    return Payday(earned, share, captains, changes.deltas)


def leave(changes: Changes, ship: str, pcs: Sequence[str]) -> None:
    """The heroes are hands on it no more, and it sails without them."""
    for pc in pcs:
        if changes[pc].get("own_ship") == ship:
            changes.set(pc, "own_ship", None)
    if ship in changes:
        forget(changes, ship, UNDER)
        if yard.in_port(changes, ship):
            forget(changes, ship, "inside")
