"""Repairs, careening, shipwright upgrades, cargo and the crew's spirits (D-123, #485).

All of these are optional tables in a pack's ``[sea]``, read in ``sea``:

- ``[sea.repair]``: ``crew`` and ``shipwright`` (hull HP mended a day), ``crew_cost`` and
  ``shipwright_cost`` (silver per HP), ``armor_days`` and ``armor_cost`` (a shipwright
  restoring hull armor, silver per max HP), ``careen_crew`` and ``careen_shipwright`` (max HP
  careened a day), ``careen_cost`` (silver per max HP, shipwright), ``careen_every`` (days
  a hull stays clean), ``foul_every`` and ``foul`` (speed change for each such span later).
- ``[sea.spirits]``: ``prize_days`` and ``prize`` (crew skill change for each span without
  a prize), ``share_days`` and ``share`` (the same without dividing the plunder),
  ``shore_leave`` and ``taken`` (points of that loss won back by shore leave or a prize).
  Dividing the plunder wins it all back when each of the crew gets a fair part, and at
  least ``least`` silver (D-292).
- ``[sea.upgrades.<id>]``: ``name``, ``text``, ``cost`` (silver per max HP) and what it
  changes: ``speed``, ``agility``, ``armor`` (tiers, the most too), ``damage`` and
  ``attacks`` (by weapon, such as ``{ broadsides = 2 }``), ``ram_times`` (ram dice times
  this). A ship takes each upgrade once.

The clock times kept on a ship block are ``careened``, ``prize_at`` and ``shared_at``
(rounds); ``spirits`` holds the points already won back. A ship starts counting on its
first day at sea. The party pays for all of it (``trade``, D-292).
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping

from aigm.ruleset import JSON, IntentError
from aigm.rulesets.d20_dr import hold
from aigm.rulesets.d20_dr.purse import UNSHARED, Purse, add_silver
from aigm.rulesets.d20_dr.rolls import roll_of
from aigm.rulesets.d20_dr.sea import Repair, Sea, Spirits, Upgrade
from aigm.rulesets.d20_dr.sheet import DAY, Changes
from aigm.rulesets.d20_dr.trade import buy, fair, split

WORKS = ("hull", "armor", "careen")
BY = ("crew", "shipwright")
EVENTS = ("prize", "shore_leave")
LEAVE_DAYS = 3
"""How long shore leave takes, so that it isn't had for nothing (D-297)."""
STAMPS = ("careened", "prize_at", "shared_at")


# --- what time does to a ship ---


def boon(block: JSON, kind: str, clock: int) -> int:
    """The sum of a ship's lasting changes of ``kind`` (such as a song's) not yet run out."""
    return sum(
        int(b.get("amount", 0))
        for b in block.get("boons") or ()
        if isinstance(b, dict) and b.get("kind") == kind and int(b.get("until", 0)) > clock
    )


def add_boon(changes: Changes, ship: str, kind: str, amount: int, until: int) -> None:
    held = dict(changes[ship].get("ship") or {})
    live = [
        b
        for b in held.get("boons") or ()
        if isinstance(b, dict) and int(b.get("until", 0)) > changes.clock
    ]
    held["boons"] = [*live, {"kind": kind, "amount": amount, "until": until}]
    changes.set(ship, "ship", held)


def _days(block: JSON, key: str, clock: int) -> int | None:
    at = block.get(key)
    return None if type(at) is not int else max(0, clock - at) // DAY


def _spans(days: int | None, every: int) -> int:
    return 0 if days is None or every <= 0 else days // every


def lost_spirits(spirits: Spirits, block: JSON, clock: int) -> int:
    """The crew skill lost to time without a prize or a share, before any won back."""
    return (
        _spans(_days(block, "prize_at", clock), spirits.prize_days) * spirits.prize
        + _spans(_days(block, "shared_at", clock), spirits.share_days) * spirits.share
    )


def spirits_now(spirits: Spirits | None, block: JSON, clock: int) -> int:
    """The crew skill change from the crew's spirits now (0 or less)."""
    if spirits is None:
        return 0
    back = block.get("spirits", 0)
    return min(0, lost_spirits(spirits, block, clock) + (back if type(back) is int else 0))


def fouled(repair: Repair | None, block: JSON, clock: int) -> int:
    """The speed change from a hull long uncareened (0 or less)."""
    if repair is None or repair.careen_every <= 0:
        return 0
    days = _days(block, "careened", clock)
    if days is None:
        return 0
    return _spans(max(0, days - repair.careen_every), repair.foul_every) * repair.foul


def stamp(changes: Changes, ship: str) -> None:
    """A ship's first day at sea starts its clocks."""
    held = dict(changes[ship].get("ship") or {})
    missing = [k for k in STAMPS if type(held.get(k)) is not int]
    if missing:
        changes.set(ship, "ship", {**held, **dict.fromkeys(missing, changes.clock)})


def _set(changes: Changes, ship: str, **values: object) -> None:
    changes.set(ship, "ship", {**dict(changes[ship].get("ship") or {}), **values})


# --- crew events and the plunder ---


def crew_event(spirits: Spirits | None, changes: Changes, ship: str, event: object) -> None:
    if spirits is None:
        raise IntentError("this game doesn't track the crew's spirits")
    if event not in EVENTS:
        raise IntentError(f"event is one of {', '.join(EVENTS)}")
    held = dict(changes[ship].get("ship") or {})
    if event == "prize":
        held["prize_at"] = changes.clock
    lost = lost_spirits(spirits, held, changes.clock)
    back = held.get("spirits", 0) if type(held.get("spirits")) is int else 0
    gain = spirits.taken if event == "prize" else spirits.shore_leave
    held["spirits"] = max(0, min(back + gain, -lost))
    changes.set(ship, "ship", held)
    if event == "shore_leave":
        changes.tick(LEAVE_DAYS * DAY)
    what = "A prize is taken" if event == "prize" else f"Shore leave of {LEAVE_DAYS} days"
    changes.notes.append(f"{what}: the crew's spirits lift.")


def shared(
    spirits: Spirits | None, changes: Changes, ship: str, block: JSON, pcs: int, earned: int,
    hand: int,
) -> bool:  # fmt: skip
    """``hand`` silver for each of the crew out of ``earned``: a fair share lifts its spirits.
    Whether it was fair."""
    lifts = hand >= fair(earned, block, pcs, spirits.least if spirits else 1)
    if spirits is not None and lifts:
        _set(changes, ship, prize_at=changes.clock, shared_at=changes.clock, spirits=0)
    return lifts


def share_plunder(
    spirits: Spirits | None, block: JSON, pcs: list[str], params: JSON, purse: Purse
) -> str:
    """Divide plunder among the crew and the PCs, who hold it; the captain may take more
    shares, or the crew gets half. Without ``silver`` it is all the ship earned. Returns what
    the crew got, in a few words."""
    changes, ship = purse.changes, purse.ship
    earned = min(block.get(UNSHARED, 0), purse.silver())
    silver, most = params.get("silver", earned), params.get("captain_shares", 1)
    if type(silver) is not int or silver < 1:
        raise IntentError("there is no plunder to divide")
    if type(most) is not int or most < 1:
        raise IntentError("captain_shares is a whole number of 1 or more")
    captain = next((pc for pc in pcs if changes[pc].get("captain") is True), None)
    way = split(silver, block, len(pcs), params.get("crew") == "half", most if captain else 1)
    purse.pay(silver, "the plunder")
    for n, pc in enumerate(purse.who):
        parts = len(pcs) + (most - 1 if captain else 0)
        got = way.party // parts * (most if pc == captain else 1)
        got += way.party % parts if n == 0 else 0
        add_silver(changes, pc, got)
    lifts = shared(spirits, changes, ship, block, len(pcs), max(silver, earned), way.hand)
    changes.notes.append(
        f"The plunder, {silver} silver, is divided: {way.hand} silver to each of the "
        f"{block['crew']} crew, {way.party} to the party. It is paid."
        + ("" if lifts else " The crew expected more, and its spirits don't lift.")
    )
    return f"{way.crew:,} silver to the crew"


def stow(changes: Changes, ship: str, block: JSON, params: JSON, sea: Sea, purse: Purse) -> None:
    slots, asked = params.get("slots"), params.get("what")
    if type(slots) is not int or slots == 0:
        raise IntentError("give the cargo slots loaded (more than 0) or unloaded (less than 0)")
    held = hold.goods(block)
    if slots > hold.free(block):
        raise IntentError(f"the hold has {block['cargo']} of {block['cargo_max']} slots filled")
    if slots > 0:
        what = hold.named(asked or hold.UNNAMED)
        buy(sea, block, what, slots, purse, in_port(changes, ship))
        hold.add(held, what, slots)
    else:
        what = hold.find(held, str(asked)) if asked else next(iter(held), None)
        if what is None or held[what] < -slots or (not asked and len(held) > 1):
            raise IntentError(f"the hold has: {hold.words(held) or 'nothing'}; say which goods")
        hold.take(held, what, -slots)
    now = hold.filled(held)
    _set(changes, ship, **now)
    verb = "loaded" if slots > 0 else "unloaded"
    changes.notes.append(
        f"{abs(slots)} slot(s) of {what} {verb}; {now['cargo']} of {block['cargo_max']} slots "
        "now full."
    )


# --- repairs, careening and upgrades ---


@dataclasses.dataclass(frozen=True)
class HullWork:
    """What days of work on the hull bring, for what the party can pay."""

    hp: int
    days: int
    cost: int


def hull_work(repair: Repair, block: JSON, by: str, cap: int, days: int, silver: int) -> HullWork:
    """At most ``days`` of work up to ``cap`` HP, and no more than ``silver`` pays for."""
    rate, each = (
        (repair.crew, repair.crew_cost)
        if by == "crew"
        else (repair.shipwright, repair.shipwright_cost)
    )
    if not rate:
        raise IntentError(f"no {by} repairs in this game")
    most = min(cap - block["hp"], rate * days)
    gain = min(most, silver // each) if each else most
    if most > 0 and gain < 1:
        raise IntentError(f"mending costs {each} silver a hull point; you have {silver}")
    return HullWork(block["hp"] + gain, -(-gain // rate), gain * each)


def mend(
    repair: Repair | None, changes: Changes, ship: str, block: JSON, params: JSON, purse: Purse
) -> None:
    """Repairs or careening; ``block`` is the ship's whole block. In port is checked here."""
    if repair is None:
        raise IntentError("this game has no ship repairs")
    work, by = params.get("work", "hull"), params.get("by", "crew")
    if work not in WORKS or by not in BY:
        raise IntentError(f"work is one of {', '.join(WORKS)}; by is crew or shipwright")
    port = in_port(changes, ship)
    if by == "shipwright" and not port:
        raise IntentError("a shipwright works only in port")
    if by == "crew" and block.get("broken"):
        raise IntentError("the crew has broken and takes no orders")
    name, top = changes.name(ship), block["max_hp"]
    if work == "hull":
        days = params.get("days", 1)
        if type(days) is not int or days < 1:
            raise IntentError("days is a whole number of 1 or more")
        cap = top if port or by == "shipwright" else top // 2
        if block["hp"] >= cap:
            raise IntentError(f"{name} can't be mended further{'' if port else ' at sea'}")
        done = hull_work(repair, block, by, cap, days, purse.silver())
        purse.pay(done.cost, "the work")
        _set(changes, ship, hp=done.hp)
        changes.tick(DAY * done.days)
        changes.notes.append(
            f"{done.days} day(s) of repairs bring {name} to {done.hp} HP"
            + ("" if port else f" (at most {cap} at sea)")
            + f" for {done.cost} silver, paid."
        )
    elif work == "armor":
        if by != "shipwright" or not repair.armor_days:
            raise IntentError("only a shipwright restores hull armor")
        if block["armor"] >= block["armor_max"]:
            raise IntentError(f"{name}'s hull armor is whole")
        cost = top * repair.armor_cost
        purse.pay(cost, "restoring the armor")
        _set(changes, ship, armor=block["armor_max"])
        changes.tick(DAY * repair.armor_days)
        changes.notes.append(
            f"In {repair.armor_days} day(s) {name}'s hull armor is restored for {cost} silver, "
            "paid."
        )
    else:
        rate = repair.careen_crew if by == "crew" else repair.careen_shipwright
        if not rate:
            raise IntentError(f"no careening by {by} in this game")
        if not port:
            raise IntentError("a ship is careened in port or on a beach, not at sea")
        days = -(-top // rate)
        cost = top * repair.careen_cost if by == "shipwright" else 0
        purse.pay(cost, "careening")
        changes.tick(DAY * days)
        _set(changes, ship, careened=changes.clock)
        changes.notes.append(
            f"{name} is careened in {days} day(s)" + (f" for {cost} silver, paid." if cost else ".")
        )


def upgrade(
    upgrades: Mapping[str, Upgrade],
    changes: Changes,
    ship: str,
    block: JSON,
    params: JSON,
    purse: Purse,
) -> Upgrade:
    """A shipwright's upgrade, once each, in port; ``block`` is the ship's whole block."""
    asked = str(params.get("upgrade", "")).strip().casefold()
    up = next((u for u in upgrades.values() if asked in (u.id.casefold(), u.name.casefold())), None)
    name = changes.name(ship)
    if up is None:
        raise IntentError(f"upgrade is one of {', '.join(upgrades) or 'none in this game'}")
    if not in_port(changes, ship):
        raise IntentError("a shipwright works only in port")
    if up.id in block["upgrades"]:
        raise IntentError(f"{name} already has {up.name}")
    values: JSON = {"upgrades": [*block["upgrades"], up.id]}
    for gun, _ in (*up.damage, *up.attacks, *((("ram", 0),) if up.ram_times > 1 else ())):
        if gun not in block:
            raise IntentError(f"{name} has no {gun.replace('_', ' ')} to upgrade")
    for gun, more in up.damage:
        roll = roll_of(block[gun], gun)
        values[gun] = str(dataclasses.replace(roll, bonus=roll.bonus + more))
    if up.ram_times > 1:
        roll = roll_of(values.get("ram", block["ram"]), "ram")
        values["ram"] = str(dataclasses.replace(roll, count=roll.count * up.ram_times))
    if up.armor:
        if not 0 <= block["armor_max"] + up.armor <= 3:
            raise IntentError(f"{name}'s hull armor can't change that far")
        values["armor_max"] = block["armor_max"] + up.armor
        values["armor"] = max(0, min(values["armor_max"], block["armor"] + up.armor))
    if up.speed:
        values["speed"] = max(0, block["speed"] + up.speed)
    if up.agility:
        values["agility"] = max(-6, min(6, block["agility"] + up.agility))
    cost = block["max_hp"] * up.cost
    purse.pay(cost, up.name)
    _set(changes, ship, **values)
    changes.notes.append(f"{name} gets {up.name} for {cost} silver, paid.")
    return up


def extra_attacks(upgrades: Mapping[str, Upgrade], block: JSON, weapon: str) -> int:
    return sum(
        dict(upgrades[u].attacks).get(weapon, 0) for u in block.get("upgrades", ()) if u in upgrades
    )


def in_port(changes: Changes, ship: str) -> bool:
    """Moored at a location (a town, a cove), not out in a sea region."""
    port = changes[ship].get("inside")
    return isinstance(port, str) and port in changes and changes[port].get("scale") == "location"
