"""How many cannons a ship fights with (D-266).

A ship type's ``cannons`` in the pack is a full set: with it, and with at least the type's
least crew to serve it, a broadside does what the type says. With fewer cannons, or too few
hands, it does less damage in proportion. A ship's block keeps only how many it lacks
(``unarmed``), and the spare ones of an opened slot that still stand on deck
(``deck_guns``), so a new ship has its full set. The paid upgrade that adds a broadside also
adds the cannons that fire it. Spare cannons in the hold are cargo.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from aigm.ruleset import JSON, IntentError
from aigm.rulesets.d20_dr import hold, yard
from aigm.rulesets.d20_dr.sea import Sea, Upgrade
from aigm.rulesets.d20_dr.sheet import Changes
from aigm.rulesets.d20_dr.ships import ShipType

BROADSIDES = "broadsides"
WAYS = ("mount", "stow", "lose")
_NAME = re.compile(r"\bcannons?\b(?![ -]?(ball|shot))", re.IGNORECASE)


def most(kind: ShipType, upgrades: Mapping[str, Upgrade], block: JSON) -> int:
    """The most cannons the ship can fight with; 0 when its type counts none."""
    battery = kind.cannons // kind.attacks_now(BROADSIDES, kind.hp, kind.hp)
    return kind.cannons + battery * yard.extra_attacks(upgrades, block, BROADSIDES)


def mounted(kind: ShipType, upgrades: Mapping[str, Upgrade], block: JSON) -> int:
    return max(0, most(kind, upgrades, block) - block.get("unarmed", 0))


def fired(kind: ShipType, upgrades: Mapping[str, Upgrade], block: JSON) -> int:
    """How many of them the crew can serve, the last perhaps only in part: all of them with
    the least crew aboard."""
    hands, least = _hands(block)
    return -(-mounted(kind, upgrades, block) * hands // least)


def weaken(damage: int, kind: ShipType, upgrades: Mapping[str, Upgrade], block: JSON) -> int:
    """A broadside's damage in proportion to the cannons and the hands, rounded up once."""
    hands, least = _hands(block)
    return -(
        -damage * mounted(kind, upgrades, block) * hands // (most(kind, upgrades, block) * least)
    )


def _hands(block: JSON) -> tuple[int, int]:
    least = max(1, block["crew_min"])
    return (min(block["crew"], least) if block["crew_min"] else 1), least


def facts(kind: ShipType, upgrades: Mapping[str, Upgrade], block: JSON) -> list[tuple[str, str]]:
    """The crew and the cannons, each with its most, for the player."""
    full, ready = most(kind, upgrades, block), mounted(kind, upgrades, block)
    manned, crew = fired(kind, upgrades, block), f"{block['crew']} of {block['crew_max']}"
    if ashore := block.get("ashore"):
        crew += f" · {ashore} ashore"
    if block["crew"] < block["crew_min"]:
        crew += f" · needs {block['crew_min']}" + (" to fire all cannons" if full else "")
    rows = [("Crew", crew)] if block["crew_max"] else []
    if full:
        state = "no broadsides" if not ready else ""
        state = state or (f"crew to fire {manned}" if manned < ready else "")
        state = state or ("weaker broadsides" if ready < full else "")
        rows.append(("Cannons", f"{ready} of {full}" + (f" · {state}" if state else "")))
    return rows


def shift(changes: Changes, ship: str, kind: ShipType, sea: Sea, block: JSON, params: JSON) -> None:
    """Mount cannons from the hold, take them down into it, or lose them for good."""
    way, count = params.get("way"), params.get("count")
    name, full = changes.name(ship), most(kind, sea.upgrades, block)
    ready, held = mounted(kind, sea.upgrades, block), hold.goods(block)
    if way not in WAYS or type(count) is not int or count < 1:
        raise IntentError(f"way is one of {', '.join(WAYS)}, and count 1 or more")
    if not full:
        raise IntentError(f"{name} can't fight with cannons")
    own = dict(changes[ship].get("ship") or {})
    if way == "mount":
        spare = [what for what in held if _NAME.search(what)]
        there = sum(held[what] for what in spare)
        deck = block.get("deck_guns", 0)
        slots = -(-max(0, count - deck) // sea.cannon_slot)
        if ready + count > full:
            raise IntentError(f"{name} can fight with at most {full} cannons, and has {ready}")
        if there < slots:
            there = there * sea.cannon_slot + deck
            raise IntentError(f"there are {there} spare cannons aboard")
        for _ in range(slots):
            hold.take(held, next(what for what in spare if what in held), 1)
        ready += count
        deck += slots * sea.cannon_slot - count  # what is left of the slot last opened
        own["deck_guns"] = deck
    else:
        if count > ready:
            raise IntentError(f"{name} has {ready} cannons mounted")
        if way == "stow":
            if count % sea.cannon_slot:
                raise IntentError(f"cannons are stowed by the slot, {sea.cannon_slot} in each")
            slots = count // sea.cannon_slot
            if slots > hold.free(block):
                raise IntentError(f"the hold has room for {hold.free(block)} more slots")
            hold.add(held, next((w for w in held if _NAME.search(w)), "cannons"), slots)
        ready -= count
    changes.set(ship, "ship", {**own, **hold.filled(held), "unarmed": full - ready})
    changes.notes.append(f"{name} now has {ready} of {full} cannons mounted.")
    if left := own.get("deck_guns"):
        changes.notes.append(f"Spare cannons left on deck, to mount later: {left}.")
