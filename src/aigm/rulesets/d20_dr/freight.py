"""Goods carried to another port for pay, so that a captain without silver can start again
(D-397, #1272).

Half is paid when the goods come aboard and half when they are delivered. They fill one slot of
the hold and have no price, so nobody buys them. ``freight`` on the ship's block says what they
are, where they go, what is still to be paid and when they were taken.
"""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

from aigm.core.market import MARKET
from aigm.core.standing import nations
from aigm.ruleset import JSON, IntentError
from aigm.rulesets.d20_dr import hold
from aigm.rulesets.d20_dr.market import MONTH

if TYPE_CHECKING:
    from aigm.rulesets.d20_dr.purse import Purse
    from aigm.rulesets.d20_dr.sheet import Changes

FREIGHT = "freight"
KEYS = {"what", "to", "due", "since"}
MILE = 1
"""Silver for a mile of the way there. Robbing a ship must pay better."""
UNCHARTED = 200
"""Silver for the whole way in a world without a map."""
DAY = MONTH // 30


def ok(value: object) -> bool:
    return value is None or (
        isinstance(value, dict)
        and set(value) == KEYS
        and all(isinstance(value[key], str) for key in ("what", "to"))
        and all(type(value[key]) is int and value[key] >= 0 for key in ("due", "since"))
    )


def ports(changes: Changes, ship: str) -> list[str]:
    """The ports the party knows with somebody to take the goods, by name, but not the one
    the ship lies in."""
    entities = {eid: changes[eid] for eid in changes.ids()}
    held = {pid for nation in nations(entities).values() for pid in nation["ports"]}
    here = changes[ship].get("inside")
    found = [
        pid
        for pid, place in entities.items()
        if place.get("scale") == "location"
        and pid != here
        and not place.get("unheard")  # nobody sails there yet: see `pipeline.charts`
        and place.get("lead") != "vague"
        and (pid in held or place.get("law") or MARKET in place)
    ]
    return sorted(found, key=changes.name)


def aboard(block: JSON) -> JSON | None:
    """The freight the ship carries, or ``None`` when it has none or lost it."""
    held = block.get(FREIGHT)
    return held if held and hold.find(hold.goods(block), held["what"]) else None


def refuses(changes: Changes, block: JSON) -> str:
    """Why nobody gives the ship freight now, or empty."""
    if held := aboard(block):
        return f"Carrying {held['what']}"
    if lost := block.get(FREIGHT):
        left = math.ceil((lost["since"] + MONTH - changes.clock) / DAY)
        if left > 0:
            return f"No freight for {left} more day{'' if left == 1 else 's'}"
    return "" if hold.free(block) > 0 else "Hold is full"


def _miles(route: JSON | None) -> int | None:
    """How far it is by sea, or ``None`` when no ship gets there."""
    route = route or {}
    if course := route.get("course"):
        way = course["way"]
        length = sum(math.dist(a, b) for a, b in zip(way, way[1:], strict=False))
        return round(length / course["unit"][1])
    if "course" not in route and (water := route.get("water")):
        return round(water["length"])
    return None


def take(
    changes: Changes, ship: str, block: JSON, to: object, route: JSON | None, purse: Purse
) -> list[list[str]]:
    """Load freight for the port ``to`` and get half the pay: the rows of the strip."""
    if why := refuses(changes, block):
        raise IntentError(why)
    wanted = str(to).strip().casefold()
    offers = ports(changes, ship)
    port = next((p for p in offers if wanted in (p.casefold(), changes.name(p).casefold())), None)
    if port is None:
        names = ", ".join(changes.name(p) for p in offers)
        raise IntentError(f"there is freight for: {names or 'nowhere'}")
    miles = _miles(route)
    if route is not None and not miles:
        raise IntentError(f"there is no way by sea to {changes.name(port)}")
    pay = max(2, miles * MILE) if miles else UNCHARTED
    what = f"freight for {changes.name(port)}"[: hold.NAME_MOST].rstrip()
    held = hold.goods(block)
    hold.add(held, what, 1)
    due = pay - pay // 2
    freight = {"what": what, "to": port, "due": due, "since": changes.clock}
    now = changes[ship].get("ship") or {}
    changes.set(ship, "ship", {**now, **hold.filled(held), FREIGHT: freight})
    purse.earn(pay // 2)
    changes.notes.append(
        f"One slot of {what} is loaded. {pay // 2} silver is paid now, and {due} on delivery."
    )
    far = f" · {miles:,} miles" if miles else ""
    return [
        ["Took", f"{what}{far}"],
        ["Got", f"{pay // 2:,} silver"],
        ["On delivery", f"{due:,} silver"],
    ]


def due_here(changes: Changes, ship: str, block: JSON) -> JSON | None:
    """The freight aboard that goes to the port the ship lies in."""
    held = aboard(block)
    return held if held and held["to"] == changes[ship].get("inside") else None


def deliver(changes: Changes, ship: str, block: JSON, purse: Purse) -> list[list[str]]:
    """Hand the freight over and get the rest of the pay: the rows of the strip."""
    freight = due_here(changes, ship, block)
    if freight is None:
        held = aboard(block)
        where = f"it goes to {changes.name(held['to'])}" if held else "there is none aboard"
        raise IntentError(f"no freight is delivered here: {where}")
    held = hold.goods(block)
    what = hold.find(held, freight["what"]) or freight["what"]
    hold.take(held, what, 1)
    now = changes[ship].get("ship") or {}
    changes.set(ship, "ship", {**now, **hold.filled(held), FREIGHT: None})
    purse.earn(freight["due"])
    changes.notes.append(f"The {what} is delivered, and {freight['due']} silver is paid.")
    return [["Delivered", what], ["Got", f"{freight['due']:,} silver"]]
