"""Voyages by the day and the crew's skill and morale (D-123, issue #485).

A voyage is kept on the party ship's block (``voyage``: where to, its length in map hexes,
the hexes sailed, the heading). Each ``sail`` action plays one day: the ship's speed in
hexes (less on the pack's slow headings), a day of food, water and rum, and the pack's
encounter die. The stores are kept in days (``food``, ``water``, ``rum``); a store that has
run out lowers the crew's skill, as does a battered hull or too small a crew.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field

from aigm.core import entity_title
from aigm.core.state import PLACE_SCALES
from aigm.dice import Dice
from aigm.ruleset import JSON, IntentError
from aigm.rulesets.d20_dr import sheet, yard
from aigm.rulesets.d20_dr.rolls import Roll
from aigm.rulesets.d20_dr.sea import HEADINGS, STORES, Sea
from aigm.rulesets.d20_dr.sheet import DAY, Changes

VOYAGE, DRY = "voyage", "dry"
WITHOUT = {"water": (2, 5), "food": (7, 10)}
"""The stores a crew can't live without (D-299): how many days it lasts with none, and of how
many one then dies each day."""


def shape(sea: Sea | None, block: JSON, clock: int = 0) -> list[tuple[str, str, int]]:
    """What raises or lowers the crew's skill now: in the game master's words, in a few words
    for the player, and by how much."""
    if sea is None:
        return []
    rows = [("a song", "a song", yard.boon(block, "skill", clock))]
    rows.append(("low spirits", "low spirits", yard.spirits_now(sea.spirits, block, clock)))
    for store, change in sea.out_of:
        held = block.get(store)
        if type(held) is int and held <= 0:
            rows.append((f"out of {store}", f"no {store}", change))
    for share, change in sea.damaged:  # lowest share first: the worst that applies
        if block["hp"] * 100 <= block["max_hp"] * share and change:
            rows.append((f"hull at {share}% or less", "hull damaged", change))
            break
    if block["crew"] < block["crew_min"]:
        rows.append(("short-handed", "short-handed", sea.short_handed))
    return [row for row in rows if row[2]]


def skill_now(sea: Sea | None, block: JSON, clock: int = 0) -> tuple[int, list[str]]:
    """The crew's skill now, and why it differs from the ship's own number."""
    rows = shape(sea, block, clock)
    total = int(block["skill"]) + sum(change for *_, change in rows)
    return total, [f"{why} {change:+d}" for why, _, change in rows]


def worse(sea: Sea | None, block: JSON, clock: int) -> str:
    """Why the crew fights worse than it could, the worst first, for the player."""
    rows = sorted(shape(sea, block, clock), key=lambda row: row[2])
    return ", ".join(few for _, few, change in rows if change < 0)


def destination(changes: Changes, ship: str, to: str) -> str | None:
    """The known place a voyage is bound for, by id or name (not the ship or within it)."""
    wanted = to.strip().casefold()
    for pid in changes.ids():
        place = changes[pid]
        if place.get("kind") != "place" or pid == ship:
            continue
        if place.get("scale") not in PLACE_SCALES or place.get("scale") == "area":
            continue  # a ship is an area; only a larger place can hold it
        if pid.casefold() == wanted or (entity_title(place) or "").casefold() == wanted:
            seen, at = set(), place.get("inside")
            while isinstance(at, str) and at not in seen and at != ship:
                seen.add(at)
                at = changes[at].get("inside") if at in changes else None
            if at != ship:
                return pid
    return None


def plan(changes: Changes, ship: str, block: JSON, params: JSON, route: JSON | None = None) -> JSON:
    """The voyage this ``sail`` continues or begins, checked. With a ``route`` worked out
    from the setting's map (D-217), its length and heading by water replace the model's."""
    held = block.get(VOYAGE)
    to = params.get("to")
    if isinstance(held, dict) and (
        to is None or (isinstance(to, str) and destination(changes, ship, to) == held.get("to"))
    ):
        return dict(held)
    if not isinstance(to, str) or not to.strip():
        raise IntentError("name where the ship is bound (to), how far and the heading")
    hexes, heading = params.get("hexes"), params.get("heading")
    water = (route or {}).get("water")
    if isinstance(water, dict) and water.get("hexes"):
        hexes, heading = water["hexes"], water.get("heading") or heading
        if destination(changes, ship, to) is None and route["to"] in changes:  # type: ignore[index]
            to = route["to"]  # type: ignore[index]
    if type(hexes) is not int or hexes < 1:
        raise IntentError("give the voyage's length in map hexes (hexes, 1 or more)")
    if heading not in HEADINGS:
        raise IntentError(f"heading is one of {', '.join(HEADINGS)}")
    place = destination(changes, ship, to)
    if place is None:
        raise IntentError(f"no known place called {to!r}: name a place the party knows of")
    return {"to": place, "hexes": hexes, "done": 0, "heading": heading}


def speed_on(sea: Sea, held: JSON, block: JSON, heading: str, clock: int) -> tuple[int, int]:
    """The ship's speed in hexes a day on a heading, and what a foul hull takes of it."""
    speed = block["speed"]
    foul = yard.fouled(sea.repair, held, clock)
    if foul:
        speed = max(1, speed + foul)
    speed += yard.boon(block, "speed", clock)
    if heading in sea.slow_headings and sea.slow:
        speed = max(1, speed - sea.slow)
    return speed, foul


def stores_left(block: JSON) -> tuple[tuple[str, str], ...]:
    """The days of each store, for the player, and when the crew dies for want of one."""
    out = []
    for store in STORES:
        days = block.get(store, 0)
        if type(days) is not int:
            continue
        words = _days(days)
        if not days and store in WITHOUT:
            due = _due(block, store)
            words = f"none, deaths in {_days(due)}" if due > 0 else "none, the crew is dying"
            words = words if block["crew"] else "none"
        out.append((store.capitalize(), words))
    return tuple(out)


def _days(count: int) -> str:
    return f"{count} day{'' if count == 1 else 's'}"


def _due(held: JSON, store: str) -> int:
    """In how many days the first of the crew dies without ``store``."""
    return WITHOUT[store][0] + 1 - (held.get(DRY) or {}).get(store, 0)


def use_stores(held: JSON) -> list[str]:
    """Take a day of each store from a ship's block, and count the days without; returns what
    to say of the ones that just ran out."""
    notes, dry = [], dict(held.get(DRY) or {})
    for store in STORES:
        left = held.get(store, 0)
        left = left if type(left) is int else 0
        held[store] = max(0, left - 1)
        if store in WITHOUT:
            dry[store] = 0 if left else dry.get(store, 0) + 1
        if left == 1:
            dies = f" The crew starts to die in {_days(_due({}, store))}." if store in dry else ""
            notes.append(f"The {store} has run out.{dies}")
    held[DRY] = {store: days for store, days in dry.items() if days} or None
    return notes


@dataclass
class Toll:
    """What thirst and hunger cost on one stretch of a voyage (D-299), told in one line each."""

    dead: Counter[str] = field(default_factory=Counter)
    """Of the crew, by the cause."""
    lost: Counter[tuple[str, str]] = field(default_factory=Counter)
    """The HP of each character, by the cause."""

    def day(
        self, changes: Changes, held: JSON, crew: int, prize: tuple[str, JSON] | None,
        aboard: Sequence[str], loss: Roll, dice: Dice,
    ) -> bool:  # fmt: skip
        """A day too long without water or food costs lives in the ``crew`` and among its hands
        on the ``prize``, and HP of the characters ``aboard``, who live. Returns whether it is
        the first such day."""
        lacks = {store: _due(held, store) for store in WITHOUT if _due(held, store) <= 0}
        if not lacks:
            return False
        away = prize[1]["crew"] if prize else 0
        dead = max(-(-(crew + away) // WITHOUT[store][1]) for store in lacks)
        if prize:  # she loses her share of them
            there = dead * away // max(1, crew + away)
            block = {**(changes[prize[0]].get("ship") or {}), "crew": away - there}
            changes.set(prize[0], "ship", block)
            held["crew"] = crew - (dead - there)
        else:
            held["crew"] = crew - dead
        cause = "thirst" if "water" in lacks else "hunger"
        self.dead[cause] += dead
        for eid in aboard:
            hp = sheet.hp(changes[eid]) or 0
            if hp > 1:
                lost = min(hp - 1, sheet.roll(dice, loss, f"{changes.name(eid)} {cause}"))
                changes.set(eid, "hp", hp - lost)
                self.lost[eid, cause] += lost
        return 0 in lacks.values()

    def words(self, changes: Changes) -> list[str]:
        died = [
            f"{dead} of the crew {'dies' if dead == 1 else 'die'} of {cause}."
            for cause, dead in self.dead.items()
            if dead
        ]
        hurt = [
            f"{changes.name(eid)} loses {lost} HP to {cause}."
            for (eid, cause), lost in self.lost.items()
        ]
        return died + hurt


def sail_day(
    sea: Sea,
    changes: Changes,
    ship: str,
    block: JSON,
    params: JSON,
    dice: Dice,
    route: JSON | None = None,
    prize: tuple[str, JSON] | None = None,
    aboard: Sequence[str] = (),
    loss: Roll | None = None,
) -> bool:
    """One day at sea; returns whether the ship arrived. With a ``prize``, her ID and
    block, it keeps company, so the slower of the two sets the pace."""
    trip = plan(changes, ship, block, params, route)
    notes, name = changes.notes, changes.name(ship)
    yard.stamp(changes, ship)
    hull = changes[ship].get("ship") or {}
    speed, foul = speed_on(sea, hull, block, trip["heading"], changes.clock)
    if prize is not None:
        hers = speed_on(sea, prize[1], prize[1], trip["heading"], changes.clock)[0]
        speed = min(speed, hers)
    if foul:
        notes.append(f"A foul hull: speed {foul:+d} until careened.")
    trip["done"] = min(trip["hexes"], trip["done"] + speed)
    held = dict(changes[ship].get("ship") or {})
    notes += use_stores(held)
    if loss is not None:
        toll = Toll()
        toll.day(changes, held, block["crew"], prize, aboard, loss, dice)
        notes += toll.words(changes)
    arrived = trip["done"] >= trip["hexes"]
    held[VOYAGE] = None if arrived else trip
    if arrived and trip["to"] in changes and changes[trip["to"]].get("scale") == "location":
        held[DRY] = None  # there is water ashore, not in a region of sea
    changes.set(ship, "ship", held)
    port = changes.name(trip["to"]) if trip["to"] in changes else trip["to"]
    if arrived:
        if trip["to"] in changes:
            changes.set(ship, "inside", trip["to"])  # the people aboard stay in the ship
        notes.append(f"{name} reaches {port}.")
    else:
        put_to_sea(changes, ship)
        left = trip["hexes"] - trip["done"]
        notes.append(
            f"{name} sails {speed} hex(es) {trip['heading']} toward {port}; {left} hex(es) to go."
        )
    if sea.encounter:
        (rolled,) = dice.roll(1, sea.encounter, label="sea encounter")
        if rolled == 1:
            notes.append("Something is met at sea today: the GM brings it in (D-119).")
    changes.tick(DAY)
    return arrived


def put_to_sea(changes: Changes, ship: str) -> None:
    """Leaving port: the ship moves from its harbour out into the region around it."""
    port = changes[ship].get("inside")
    if not isinstance(port, str) or port not in changes:
        return
    if changes[port].get("scale") != "location":
        return  # already out at sea
    sea = changes[port].get("inside")
    if isinstance(sea, str) and sea in changes and changes[sea].get("scale") == "region":
        changes.set(ship, "inside", sea)  # the people aboard stay in the ship


def morale(sea: Sea | None, changes: Changes, ship: str, block: JSON, dice: Dice) -> bool:
    """The crew's morale test: 2d6 + crew skill; under the pack's number fails."""
    skill, why = skill_now(sea, block, changes.clock)
    bonus = sum(s.morale for s in sea.aboard(block)) if sea is not None else 0
    bonus += yard.boon(block, "morale", changes.clock)
    if bonus:
        why.append(f"specialists {bonus:+d}")
    total = sum(dice.roll(2, 6, label="crew morale")) + skill + bonus
    least = sea.morale if sea is not None else 4
    ok = total >= least
    held = dict(changes[ship].get("ship") or {})
    if bool(held.get("broken")) != (not ok):
        changes.set(ship, "ship", {**held, "broken": not ok})
    reasons = f" ({', '.join(why)})" if why else ""
    changes.notes.append(
        f"Crew morale {total} with crew skill {skill:+d}{reasons}: "
        + (
            "they hold."
            if ok
            else (
                "they surrender (a song keeps them from mutiny today)"
                if yard.boon(block, "loyal", changes.clock)
                else "they surrender or mutiny (the GM says which)"
            )
            + ". The crew takes no orders until a later morale test holds."
        )
    )
    return ok


def provision(changes: Changes, ship: str, params: JSON) -> None:
    """Take on stores in port, in days for the whole crew; the caller has them paid for."""
    held = dict(changes[ship].get("ship") or {})
    added = []
    for store in STORES:
        days = params.get(store)
        if days is None:
            continue
        if type(days) is not int or days < 0:
            raise IntentError(f"{store} is a whole number of days")
        now = held.get(store, 0)
        held[store] = (now if type(now) is int else 0) + days
        added.append(f"{days} day(s) of {store}")
    if not added:
        raise IntentError("say how many days of food, water or rum to take on")
    changes.set(ship, "ship", held)
    changes.notes.append(f"Stores taken on: {', '.join(added)}.")
