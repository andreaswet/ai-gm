"""Weeks ashore that pass at once, up to a whole season (D-364, #1194).

The party pays for its board and lodging; the crew looks after itself. Everything else that
runs on the clock goes on by itself.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from aigm.dice import Dice
from aigm.ruleset import IntentError
from aigm.rulesets.d20_dr import casting, effects, features, ships, yard
from aigm.rulesets.d20_dr.defeat import CAPTIVE
from aigm.rulesets.d20_dr.pack import RulesPack
from aigm.rulesets.d20_dr.purse import add_silver
from aigm.rulesets.d20_dr.sheet import DAY, Changes, heal, is_dead, max_hp

MOST = 13
"""Weeks in a season."""
KEEP = 1
"""Silver a day for one hero's board and lodging; our own number."""


def cant_stay(
    pack: RulesPack,
    changes: Changes,
    heroes: Sequence[str],
    place: object,
    ship: object,
    count: object,
) -> str:
    """Why the party can't settle down here for ``count`` weeks, or empty."""
    if type(count) is not int or not 1 <= count <= MOST:
        raise IntentError(f"weeks is a whole number from 1 to {MOST}")
    sickly = {*pack.rest.sick, *(c.name for c in pack.gear.conditions.values() if c.sick)}
    for eid in heroes:
        name, char = changes.name(eid), changes[eid]
        if char.get("bleeding"):
            return f"{name} is bleeding out and needs treatment first"
        if sick := [c for c in effects.active(char, changes.clock) if c in sickly]:
            return f"{name} is {', '.join(sick)} and needs treatment first"
        if char.get(CAPTIVE):
            return f"{name} is a prisoner"
    if isinstance(ship, str) and ship in changes:
        block = ships.block(changes[ship], pack.ships) or {}
        moored = yard.in_port(changes, ship) and not block.get("voyage")
        if not block.get("sunk") and (not moored or block.get("boarded")):
            return f"{changes.name(ship)} must lie moored in port first"
    seen: set[str] = set()
    while isinstance(place, str) and place in changes and place not in seen:
        if changes[place].get("scale") == "location":
            break
        seen.add(place)
        place = changes[place].get("inside")
    else:
        return "There is no town or camp here to stay in"
    week, silver = 7 * KEEP * len(heroes), sum(_silver(changes[eid]) for eid in heroes)
    if count * week <= silver:
        return ""
    lasts = f"enough for {long(silver // week)}" if silver >= week else "not enough for one week"
    cost = "costs" if count == 1 else "cost"
    return f"{long(count)} here {cost} {count * week} silver. You have {silver}, {lasts}"


def stay(
    pack: RulesPack,
    changes: Changes,
    heroes: Sequence[str],
    ship: object,
    count: int,
    dice: Dice,
) -> int:
    """Let ``count`` weeks pass for the living ``heroes``. Returns the silver paid."""
    days = count * 7
    due = cost = days * KEEP * len(heroes)
    for eid in heroes:
        part = min(due, _silver(changes[eid]))
        add_silver(changes, eid, -part)
        due -= part
    changes.tick(days * DAY)
    for eid in heroes:
        if not features.no_rest_heal(pack.features, changes[eid]):
            heal(changes, eid, max_hp(changes[eid]) or 0)
        for path, value in (("unfed_days", 0), ("_meal", changes.clock)):
            changes.set(eid, path, value)
        casting.looked_after(pack, changes, eid)
        die = changes[eid].get("luck_die")
        if changes[eid].get("luck") == 0 and type(die) is int and die > 0:
            (luck,) = dice.roll(1, die, label=f"{changes.name(eid)} luck")
            changes.set(eid, "luck", luck)
    if isinstance(ship, str) and ship in changes:
        # Sailors ashore don't count the days without a prize; the hull does grow foul.
        held: Mapping[str, object] = changes[ship].get("ship") or {}
        later = {
            key: at + days * DAY
            for key in ("prize_at", "shared_at")
            if type(at := held.get(key)) is int
        }
        if later:
            changes.set(ship, "ship", {**held, **later})
    return cost


def long(count: int) -> str:
    return "1 week" if count == 1 else f"{count} weeks"


def living(changes: Changes, party: Sequence[str]) -> list[str]:
    return [eid for eid in party if eid in changes and not is_dead(changes[eid])]


def _silver(char: Mapping[str, object]) -> int:
    coins = char.get("coins")
    held = coins.get("silver", 0) if isinstance(coins, dict) else 0
    return held if type(held) is int else 0
