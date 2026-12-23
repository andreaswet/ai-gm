"""Sailing freely on a map with a chart, from exact point to exact point (D-238).

The party's ship holds a ``course`` on its block (see :class:`aigm.ruleset.Sails`) and its
spot at sea in ``at``: ``{"map": map ID, "point": [x, y]}``. In port it has no ``at``.

A voyage stopped many times must end as one sailed through. So the way sailed (``done``) is a
whole number, decimetres times the clock ticks in a day, that grows by the ship's decimetres a
day each tick; the pace is read afresh at every full hour of the clock; stores go down at
midnight; and the encounter die is thrown for the calendar day, from dice seeded with it.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import accumulate, pairwise

from aigm.core.state import IN_SIGHT_OF
from aigm.core.terrain import Point, along, bearing, distance
from aigm.dice import Dice, Roll
from aigm.ruleset import JSON, Passage, Resolution, StateDelta
from aigm.rulesets.d20_dr import sheet, voyage, yard
from aigm.rulesets.d20_dr.pets import free_id
from aigm.rulesets.d20_dr.sea import HEADINGS, Sea
from aigm.rulesets.d20_dr.sheet import DAY, HOUR, Changes
from aigm.rulesets.d20_dr.ships import ShipType

COURSE = "course"
AT = "at"


@dataclass
class _Run:
    """A ship under way: where it is along its course, and the clock."""

    ends: list[int]
    """The course's length up to the end of each straight stretch, counted as ``done`` is."""
    headings: list[str]
    clock: int
    done: int
    pace: Callable[[str, int], int]
    """Decimetres a day on a heading, at a full hour."""
    marks: list[tuple[int, int]] = field(default_factory=list)
    """(clock, done) wherever the pace or the heading changed."""

    @property
    def arrived(self) -> bool:
        return self.done >= self.ends[-1]

    def hour(self, until: int | None) -> None:
        """Sail to the next full hour, to ``until`` or to the end, whichever is first."""
        stop = (self.clock // HOUR + 1) * HOUR
        stop = stop if until is None else min(stop, until)
        while self.clock < stop and not self.arrived:
            leg = next(i for i, end in enumerate(self.ends) if self.done < end)
            pace = self.pace(self.headings[leg], self.clock // HOUR * HOUR)
            ticks = min(-((self.done - self.ends[leg]) // pace), stop - self.clock)
            self.marks.append((self.clock, self.done))
            self.done += ticks * pace
            self.clock += ticks


def _run(sea: Sea, held: JSON, block: JSON, course: JSON, clock: int) -> _Run:
    way: list[Point] = [(x, y) for x, y in course["way"]]
    stretch = sea.hex * course["unit"][1]
    legs = [(a, b) for a, b in pairwise(way) if a != b]

    def pace(heading: str, now: int) -> int:
        return round(max(1, voyage.speed_on(sea, held, block, heading, now)[0]) * stretch)

    return _Run(
        list(accumulate(distance(a, b) * DAY for a, b in legs)) or [0],
        [HEADINGS[round(bearing(a, b) / 45) % 8] for a, b in legs],
        clock,
        course["done"],
        pace,
    )


def _met(sea: Sea, seed: int, ship: str, day: int) -> tuple[Dice, int | None]:
    """The dice of a calendar day with its encounter die thrown, and the clock time something
    is met, if at all."""
    text = f"{seed}:{ship}:sea:{day}"
    dice = Dice(int.from_bytes(hashlib.sha256(text.encode()).digest()[:8], "big") >> 1)
    (rolled,) = dice.roll(1, sea.encounter, label="sea encounter")
    if rolled != 1:
        return dice, None
    (hour,) = dice.roll(1, DAY // HOUR, label="hour of the encounter")
    return dice, day * DAY + hour * HOUR


def _meet(
    sea: Sea, types: Mapping[str, ShipType], changes: Changes, ship: str, held: JSON, dice: Dice
) -> str:
    """What is met (D-246): a meeting of the pack's that the party hasn't had, in words for
    the game master, or "" when none is left. Its ships become places in sight of ``ship``."""
    fleet = [changes[eid].get("ship") for eid in changes.ids()]  # any ship the party has had
    had = {m for block in fleet if isinstance(block, dict) for m in block.get("met", [])}
    rows = [m for m in sea.meetings if m.id not in had]
    seen = False
    words = ""
    if rows:
        (n,) = dice.roll(1, sum(m.weight for m in rows), label="what is met")
        reach = accumulate(m.weight for m in rows)
        row = next(m for m, top in zip(rows, reach, strict=True) if n <= top)
        held["met"] = [*held.get("met", []), row.id]
        made = []
        for kind, number in row.ships:
            count = max(1, sheet.roll(dice, number, f"number of {types[kind].name}"))
            for i in range(count):
                eid = free_id(changes, kind)
                label = types[kind].name + (f" {i + 1}" if count > 1 else "")
                place = {"kind": "place", "scale": "area", "label": label, IN_SIGHT_OF: ship}
                changes.create(eid, {**place, "ship": {"type": kind}})
                made.append(f"{label} ({eid})")
                seen = seen or "monster" not in types[kind].traits
        words = row.text + (f" Its ships: {', '.join(made)}." if made else "")
    changes.notes.append("A sail is sighted." if seen else "Something happens at sea.")
    return words


def ahead(course: JSON | None) -> tuple[Point, ...]:
    """What is left of a course: the ship's spot, the turns still to come and the end."""
    if not course:
        return ()
    way: list[Point] = [(x, y) for x, y in course["way"]]
    gone = course["done"] // DAY
    ends = accumulate(distance(a, b) for a, b in pairwise(way))
    return (along(way, gone), *(p for p, end in zip(way[1:], ends, strict=True) if end > gone))


def held_course(changes: Changes, ship: str, block: JSON) -> JSON | None:
    """The course a ship still holds: none once the story has moved it off its way."""
    course, spot = block.get(COURSE), changes[ship].get(AT)
    if not course:
        return None
    if yard.in_port(changes, ship) or not spot:
        return course if not course["done"] else None
    return course if list(ahead(course)[0]) == list(spot["point"]) else None


def leave_chart(changes: Changes, ship: str) -> None:
    """Forget the spot and the course: the ship sails by the day to a place off the chart."""
    if changes[ship].pop(AT, None) is not None:
        changes.deltas.append(StateDelta("remove", ship, AT))
    if (changes[ship].get("ship") or {}).get(COURSE):
        changes.set(ship, "ship", {**changes[ship]["ship"], COURSE: None})


def arrival(sea: Sea, held: JSON, block: JSON, course: JSON, clock: int) -> int:
    run = _run(sea, held, block, course, clock)
    while not run.arrived:
        run.hour(None)
    return run.clock


def sail(
    sea: Sea,
    changes: Changes,
    ship: str,
    block: JSON,
    course: JSON,
    seed: int,
    until: int | None = None,
    aboard: Sequence[str] = (),
    types: Mapping[str, ShipType] | None = None,
) -> Passage:
    """Sail to the first event or to ``until``; see :meth:`aigm.ruleset.Sails.sail`. When
    someone ``aboard`` bleeds to death, that is an event too."""
    start, name, notes = changes.clock, changes.name(ship), changes.notes
    yard.stamp(changes, ship)
    if changes[ship].pop("inside", None) is not None:
        changes.deltas.append(StateDelta("remove", ship, "inside"))  # out of every land's region
    for eid in changes.ids():
        if changes[eid].get(IN_SIGHT_OF) == ship:  # what was met falls behind
            changes.deltas.append(StateDelta("remove", eid, IN_SIGHT_OF))
    held = dict(changes[ship].get("ship") or {})
    run = _run(sea, held, {**block, **held}, course, start)
    rolls: list[Roll] = []
    facts = []
    stop, met = "ordered", ""
    dying = [due for eid in aboard if (due := sheet.dies_at(changes[eid])) and due > start]
    last = min(t for t in (until, *dying) if t is not None) if dying else until
    while stop == "ordered" and (last is None or run.clock < last):
        run.hour(last)
        now = run.clock
        if run.arrived:
            stop = "arrived"
        elif now in dying:
            stop = "event"
        if now % HOUR:
            continue
        dice, at = _met(sea, seed, ship, (now - 1) // DAY) if sea.encounter else (Dice(0), None)
        if now % DAY == 0:
            if out := voyage.use_stores(held):
                stop = "arrived" if run.arrived else "event"
                notes += [f"The {store} has run out." for store in out]
            facts.append((now, voyage.stores_left(held)))
        if at == now:
            stop = "met"
            met = _meet(sea, types or {}, changes, ship, held, dice)
        if at == now or (at is None and now % DAY == 0):
            rolls += dice.log  # shown once the day's die is settled, so it gives nothing away

    way: list[Point] = [(x, y) for x, y in course["way"]]
    spot = along(way, run.done // DAY)
    word, unit = course["unit"]
    miles = round((run.done - course["done"]) / DAY / unit)
    to = course["to"] if course["to"] in changes else None
    if run.arrived:
        held[COURSE] = None
        if to is not None:
            changes.set(ship, "inside", to)  # the people aboard stay in the ship
        end = "reaches " + (changes.name(to) if to else "the spot it was bound for")
        summary = f"{name} {end} after {miles} {word}"
    else:
        held[COURSE] = {**course, "done": run.done}
        toward = f" toward {changes.name(to)}" if to else ""
        summary = f"{name} sails {miles} {word}{toward}"
    changes.set(ship, "ship", held)
    if run.arrived and to is not None and changes[to].get("scale") == "location":
        leave_chart(changes, ship)
    else:
        changes.set(ship, AT, {"map": course["map"], "point": list(spot)})
    changes.tick(run.clock - start)
    sheet.bleed_out(changes, aboard)
    marks = [*run.marks, (run.clock, run.done)]
    details = {"notes": notes, "stop": stop, **({"met": met} if met else {})}
    return Passage(
        Resolution(True, summary, deltas=changes.deltas, details=details),
        tuple(rolls),
        run.clock,
        stop,
        tuple((clock, *along(way, done // DAY)) for clock, done in marks),
        tuple(facts),
    )
