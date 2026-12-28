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
  Dividing the plunder wins it all back.
- ``[sea.upgrades.<id>]``: ``name``, ``text``, ``cost`` (silver per max HP) and what it
  changes: ``speed``, ``agility``, ``armor`` (tiers, the most too), ``damage`` and
  ``attacks`` (by weapon, such as ``{ broadsides = 2 }``), ``ram_times`` (ram dice times
  this). A ship takes each upgrade once.

The clock times kept on a ship block are ``careened``, ``prize_at`` and ``shared_at``
(rounds); ``spirits`` holds the points already won back. A ship starts counting on its
first day at sea. What anything costs is noted; who pays is the GM's call.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping

from aigm.ruleset import JSON, IntentError
from aigm_d20_dr.rolls import roll_of
from aigm_d20_dr.sea import Repair, Spirits, Upgrade
from aigm_d20_dr.sheet import DAY, Changes
from aigm_d20_dr.ships import CANVAS

WORKS = ("hull", "sails", "armor", "careen")
BY = ("crew", "shipwright")
EVENTS = ("prize", "shore_leave")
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


def under_canvas(block: JSON, speed: int) -> int:
    """The speed the sails leave a ship (D-425): torn ones cost 1, destroyed ones all but 1."""
    if "destroyed" in block["harm"]:
        return min(1, speed)
    torn = "sails" in block["harm"] or "torn_until_port" in block["harm"]
    return speed - 1 if torn and speed > 1 else speed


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
    what = "A prize is taken" if event == "prize" else "Shore leave"
    changes.notes.append(f"{what}: the crew's spirits lift.")


def share_plunder(
    spirits: Spirits | None,
    changes: Changes,
    ship: str,
    block: JSON,
    pcs: list[str],
    params: JSON,
) -> None:
    """Divide plunder in equal shares among the crew and the PCs; the captain may take more."""
    silver, most = params.get("silver"), params.get("captain_shares", 1)
    if type(silver) is not int or silver < 0:
        raise IntentError("give the plunder in silver (silver, 0 or more)")
    if type(most) is not int or most < 1:
        raise IntentError("captain_shares is a whole number of 1 or more")
    captain = next((pc for pc in pcs if changes[pc].get("captain") is True), None)
    shares = block["crew"] + len(pcs) + (most - 1 if captain else 0)
    each = silver // shares if shares else 0
    for pc in pcs:
        coins = dict(changes[pc].get("coins") or {})
        got = each * (most if pc == captain else 1)
        coins["silver"] = int(coins.get("silver", 0)) + got
        changes.set(pc, "coins", coins)
    if spirits is not None:
        _set(changes, ship, prize_at=changes.clock, shared_at=changes.clock, spirits=0)
    left = silver - each * shares
    changes.notes.append(
        f"The plunder is divided in {shares} share(s) of {each} silver"
        + (f"; the captain takes {most}" if captain and most > 1 else "")
        + (f"; {left} silver is left over" if left else "")
        + "."
    )


def stow(changes: Changes, ship: str, block: JSON, params: JSON) -> None:
    slots = params.get("slots")
    if type(slots) is not int or slots == 0:
        raise IntentError("give the cargo slots loaded (more than 0) or unloaded (less than 0)")
    now = block["cargo"] + slots
    if not 0 <= now <= block["cargo_max"]:
        raise IntentError(f"the hold has {block['cargo']} of {block['cargo_max']} slots filled")
    _set(changes, ship, cargo=now)
    what = str(params.get("what") or "cargo")
    verb = "loaded" if slots > 0 else "unloaded"
    changes.notes.append(
        f"{abs(slots)} slot(s) of {what} {verb}; {now} of {block['cargo_max']} slots now full. "
        "What it is worth is the GM's call."
    )


# --- repairs, careening and upgrades ---


def mend(repair: Repair | None, changes: Changes, ship: str, block: JSON, params: JSON) -> None:
    """Repairs or careening; ``block`` is the ship's whole block. In port is checked here."""
    work, by = params.get("work", "hull"), params.get("by", "crew")
    if repair is None and work != "sails":
        raise IntentError("this game has no ship repairs")
    if work not in WORKS or by not in BY:
        raise IntentError(f"work is one of {', '.join(WORKS)}; by is crew or shipwright")
    port = in_port(changes, ship)
    if by == "shipwright" and not port:
        raise IntentError("a shipwright works only in port")
    if by == "crew" and block.get("broken"):
        raise IntentError("the crew has broken and takes no orders")
    name, top = changes.name(ship), block["max_hp"]
    if work == "sails":
        if not port:
            raise IntentError("new canvas is found only in port")
        if not set(CANVAS) & set(block["harm"]):
            raise IntentError(f"{name}'s sails are whole")
        _set(changes, ship, harm=[h for h in block["harm"] if h not in CANVAS])
        changes.tick(DAY)
        changes.notes.append(
            f"In a day {name} gets new canvas and her sails are whole. "
            "What it costs is the GM's call."
        )
    elif work == "hull":
        rate, cost = (
            (repair.crew, repair.crew_cost)
            if by == "crew"
            else (repair.shipwright, repair.shipwright_cost)
        )
        days = params.get("days", 1)
        if not rate:
            raise IntentError(f"no {by} repairs in this game")
        if type(days) is not int or days < 1:
            raise IntentError("days is a whole number of 1 or more")
        cap = top if port or by == "shipwright" else top // 2
        if block["hp"] >= cap:
            raise IntentError(f"{name} can't be mended further{'' if port else ' at sea'}")
        days = min(days, -(-(cap - block["hp"]) // rate))
        hp = min(cap, block["hp"] + rate * days)
        _set(changes, ship, hp=hp)
        changes.tick(DAY * days)
        changes.notes.append(
            f"{days} day(s) of repairs bring {name} to {hp} HP"
            + ("" if port else f" (at most {cap} at sea)")
            + f"; the cost is {(hp - block['hp']) * cost} silver."
        )
    elif work == "armor":
        if by != "shipwright" or not repair.armor_days:
            raise IntentError("only a shipwright restores hull armor")
        if block["armor"] >= block["armor_max"]:
            raise IntentError(f"{name}'s hull armor is whole")
        _set(changes, ship, armor=block["armor_max"])
        changes.tick(DAY * repair.armor_days)
        changes.notes.append(
            f"In {repair.armor_days} day(s) {name}'s hull armor is restored; "
            f"the cost is {top * repair.armor_cost} silver."
        )
    else:
        rate = repair.careen_crew if by == "crew" else repair.careen_shipwright
        if not rate:
            raise IntentError(f"no careening by {by} in this game")
        if not port:
            raise IntentError("a ship is careened in port or on a beach, not at sea")
        days = -(-top // rate)
        changes.tick(DAY * days)
        _set(changes, ship, careened=changes.clock)
        cost = top * repair.careen_cost if by == "shipwright" else 0
        changes.notes.append(
            f"{name} is careened in {days} day(s)" + (f" for {cost} silver." if cost else ".")
        )


def upgrade(
    upgrades: Mapping[str, Upgrade], changes: Changes, ship: str, block: JSON, params: JSON
) -> None:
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
    _set(changes, ship, **values)
    changes.notes.append(f"{name} gets {up.name}; the cost is {block['max_hp'] * up.cost} silver.")


def extra_attacks(upgrades: Mapping[str, Upgrade], block: JSON, weapon: str) -> int:
    return sum(
        dict(upgrades[u].attacks).get(weapon, 0) for u in block.get("upgrades", ()) if u in upgrades
    )


def in_port(changes: Changes, ship: str) -> bool:
    """Moored at a location (a town, a cove), not out in a sea region."""
    port = changes[ship].get("inside")
    return isinstance(port, str) and port in changes and changes[port].get("scale") == "location"
