"""Sailing freely on a map with a chart, from exact point to exact point (D-238).

The party's ship holds a ``course`` on its block (see :class:`aigm.ruleset.Sails`) and its
spot at sea in ``at``: ``{"map": map ID, "point": [x, y]}``. In port it has no ``at``.

A voyage stopped many times must end as one sailed through. So the way sailed (``done``) is a
whole number, decimetres times the clock ticks in a day, that grows by the ship's decimetres a
day each tick; the pace is read afresh at every full hour of the clock; stores go down at
midnight; and the encounter die is thrown for the calendar day, from dice seeded with it.
Other ships in sight, and the party's when it chases one, choose their way at each full hour.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from itertools import accumulate, pairwise

from aigm.core.standing import FLAG
from aigm.core.state import HUNTING, IN_SIGHT_OF, SIGHTED
from aigm.core.terrain import Point, Terrain, along, bearing, distance
from aigm.dice import Dice, Roll
from aigm.ruleset import (
    JSON,
    IntentError,
    Passage,
    Resolution,
    Sight,
    StateDelta,
)
from aigm.rulesets.d20_dr import (
    captives,
    convoy,
    guns,
    hold,
    loot,
    nations,
    notoriety,
    others,
    sheet,
    ships,
    voyage,
    weather,
    yard,
)
from aigm.rulesets.d20_dr.offers import (
    Coming,
)
from aigm.rulesets.d20_dr.others import Other, in_sight
from aigm.rulesets.d20_dr.pets import free_id
from aigm.rulesets.d20_dr.rolls import Roll as Harm
from aigm.rulesets.d20_dr.sea import Meeting, Sea
from aigm.rulesets.d20_dr.sheet import DAY, HOUR, Changes
from aigm.rulesets.d20_dr.ships import ShipType
from aigm.rulesets.d20_dr.waters import Lie
from aigm.rulesets.d20_dr.weather import Weather

COURSE = "course"
AT = "at"
CHASE = 3 * DAY
"""How long a chase may be forecast to take before it counts as hopeless."""


@dataclass
class _Run:
    """A ship under way: where it is along its course, and the clock."""

    way: list[Point]
    clock: int
    done: int
    pace: Callable[[str, int], int]
    """Decimetres a day on a heading, at a full hour."""
    chases: bool = False
    gone: int = 0
    """How far it has sailed in all, counted as ``done`` is."""
    marks: list[tuple[int, int, int]] = field(default_factory=list)
    """(clock, x, y) wherever the pace or the heading changed."""

    @property
    def point(self) -> Point:
        return along(self.way, self.done // DAY)

    @property
    def heading(self) -> int:
        """In compass degrees."""
        ends, last = self.ends, len(self.way) - 1
        leg = next((i for i, end in enumerate(ends) if self.done < end), len(ends) - 1)
        return round(bearing(self.way[min(leg, last)], self.way[min(leg + 1, last)])) % 360

    @property
    def arrived(self) -> bool:
        return not self.chases and self.done >= self.ends[-1]

    @property
    def ends(self) -> list[int]:
        """The way's length up to the end of each straight stretch, counted as ``done`` is."""
        return list(accumulate(distance(a, b) * DAY for a, b in pairwise(self.way))) or [0]

    def steer(self, way: list[Point]) -> None:
        self.way, self.done = way, 0

    def ahead(self, clock: int) -> Point:
        """Where it will be at ``clock`` if it holds its course."""
        run = replace(self, marks=[])
        run.hour(clock)
        return run.point

    def hour(self, until: int | None) -> None:
        """Sail to the next full hour, to ``until`` or to the end, whichever is first."""
        stop = (self.clock // HOUR + 1) * HOUR
        stop = stop if until is None else min(stop, until)
        ends = self.ends
        while self.clock < stop and self.done < ends[-1]:
            leg = next(i for i, end in enumerate(ends) if self.done < end)
            heading = others.compass(self.way[leg], self.way[leg + 1])
            pace = self.pace(heading, self.clock // HOUR * HOUR)
            if not pace:
                self.waits(stop)
                break
            ticks = min(-((self.done - ends[leg]) // pace), stop - self.clock)
            self.marks.append((self.clock, *self.point))
            self.done += ticks * pace
            self.gone += ticks * pace
            self.clock += ticks
        if self.chases and self.clock < stop:  # for the ship it closes in on
            self.waits(stop)

    def waits(self, until: int) -> None:
        """Lie still until then."""
        self.marks.append((self.clock, *self.point))
        self.clock = until


def _lost(names: Sequence[str]) -> str:
    """One line for the ships that dropped out of sight together."""
    if len(names) == 1:
        return f"{names[0]} is lost from sight."
    return f"{names[0]} and {len(names) - 1} more are lost from sight." if names else ""


def _day_seed(seed: int, ship: str, what: str, day: int) -> int:
    """So a calendar day gives the same however often the voyage stops."""
    text = f"{seed}:{ship}:{what}:{day}"
    return int.from_bytes(hashlib.sha256(text.encode()).digest()[:8], "big") >> 1


def _met(sea: Sea, seed: int, ship: str, day: int, sure: bool) -> tuple[Dice, int | None]:
    """The dice of a calendar day with its encounter die thrown, and the clock time something
    is met, if at all. The die isn't thrown for a meeting that is ``sure``."""
    dice = Dice(_day_seed(seed, ship, "sea", day))
    if not sure and (not sea.encounter or dice.roll(1, sea.encounter, "sea encounter") != (1,)):
        return dice, None
    (hour,) = dice.roll(1, DAY // HOUR, label="hour of the encounter")
    return dice, day * DAY + hour * HOUR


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


def ship_facts(
    sea: Sea, types: Mapping[str, ShipType], block: JSON, changes: Changes
) -> tuple[tuple[str, str], ...]:
    """The ship herself, what she carries and the prize she brings, for the player."""
    people = [("Hull", f"{block['hp']} of {block['max_hp']}")]
    people += guns.facts(types[block["type"]], sea.upgrades, block)
    if worse := voyage.worse(sea, block, changes.clock):
        people.append(("Fights worse", worse))
    people += captives.facts(block)
    people += convoy.facts(changes, sea, types, block)
    return (*people, *voyage.stores_left(block), *hold.facts(block))


def dying(changes: Changes) -> tuple[str, ...]:
    """The party's own who bleed out while the ship sails, the soonest first."""
    due = {
        eid: when
        for eid in changes.ids()
        if "own_ship" in changes[eid] and (when := sheet.dies_at(changes[eid])) is not None
    }
    lines = []
    for eid in sorted(due, key=lambda e: due[e]):
        hours = max(1, -(-(due[eid] - changes.clock) // HOUR))
        lines.append(
            f"{changes.name(eid)} bleeds to death in {hours} hour{'' if hours == 1 else 's'}."
        )
    return tuple(lines)


def leave_chart(changes: Changes, ship: str) -> None:
    """Forget the spot and the course: the ship sails by the day to a place off the chart."""
    if changes[ship].pop(AT, None) is not None:
        changes.deltas.append(StateDelta("remove", ship, AT))
    if (changes[ship].get("ship") or {}).get(COURSE):
        changes.set(ship, "ship", {**changes[ship]["ship"], COURSE: None})


def lie(changes: Changes, ship: str, foe: str, types: Mapping[str, ShipType]) -> Lie:
    """How the two ships lie on the chart, for a fight that begins now (D-252)."""
    spot = changes[ship].get(AT)
    if not spot:
        return Lie()
    other = Other.read(changes, foe, types)
    here = (spot["point"][0], spot["point"][1])
    seen = other.lie(changes.clock, here) if other else (spot.get("beside") or {}).get(foe)
    return Lie(spot.get("heading"), {foe: (seen[0], seen[1])} if seen else {})


def sights(changes: Changes, ship: str, types: Mapping[str, ShipType]) -> tuple[Sight, ...]:
    """The ships in sight of the party's at sea, nearest first."""
    here, now = tuple(changes[ship][AT]["point"]), changes.clock
    near = sorted(in_sight(changes, ship, types), key=lambda o: (o.far(now, here), o.id))
    return tuple(
        Sight(o.id, o.name, o.spot(now), o.off(now, here), others.DOES[o.mind].format("you"))
        for o in near
    )


@dataclass
class Voyage:
    """The party's ship ``ship`` on a course, among the ships in sight of it."""

    sea: Sea
    chart: Terrain
    types: Mapping[str, ShipType]
    changes: Changes
    ship: str
    block: JSON
    course: JSON
    seed: int
    loss: Harm
    """What a character loses in a day of thirst or hunger."""
    coming: Coming | None = None
    """Who meets the party on the first day that has room for it (D-374)."""

    def __post_init__(self) -> None:
        self.known: int | None = None  # the last day whose weather a forecast may use
        self.skies: dict[int, Weather] = {}
        self.beside: dict[str, tuple[int, int]] = {}  # each ship that has come up, see `lie`
        self.held = dict(self.changes[self.ship].get("ship") or {})
        self.fleet = in_sight(self.changes, self.ship, self.types)
        self.quarry = next((o for o in self.fleet if o.id == self.course.get("chase")), None)
        if self.course.get("chase") and self.quarry is None:
            raise IntentError("that ship is no longer in sight")
        stretch = self.sea.hex * self.course["unit"][1]
        prize = convoy.brought(self.changes, self.held, self.types)

        def alone(held: JSON, block: JSON, heading: str, now: int) -> int:
            speed = max(1, voyage.speed_on(self.sea, held, block, heading, now)[0])
            windless = self.types[block["type"]].wind == "none"
            return speed if windless else self._sky(now).hexes(speed)

        def pace(heading: str, now: int) -> int:
            """The slower of the party's ship and the prize that sails with it."""
            ours = alone(self.held, {**self.block, **self.held}, heading, now)
            theirs = alone(prize[1], prize[1], heading, now) if prize else ours
            return round(min(ours, theirs) * stretch)

        way: list[Point] = [(x, y) for x, y in self.course["way"]]
        done, chases = self.course["done"], self.quarry is not None
        self.run = _Run(way, self.changes.clock, done, pace, chases)

    def _sky(self, clock: int) -> Weather:
        """The weather at ``clock``; fair on days that nobody can know of yet."""
        day = clock // DAY
        if self.known is not None and day > self.known:
            return weather.FAIR
        if day not in self.skies:
            self.skies[day] = weather.of_day(self.sea, self.seed, day)
        return self.skies[day]

    def _facts(self) -> tuple[tuple[str, str], ...]:
        """What the player sees of the ship now, as :attr:`aigm.ruleset.Helm.facts`, and the
        weather."""
        clock = self.run.clock
        sky = (("Weather", self._sky(clock).words(clock)),) if self.sea.weather else ()
        known = notoriety.facts(self.sea, self.changes)
        ship = ship_facts(self.sea, self.types, {**self.block, **self.held}, self.changes)
        return (*ship, *known, *sky)

    def _arrival(self) -> int:
        """When the ship gets there if only today's weather is known."""
        run, self.known = replace(self.run, marks=[]), self.run.clock // DAY
        while not run.arrived:
            run.hour(None)
        self.known = None
        return run.clock

    def _steer(self) -> None:
        """Every ship that is due chooses its way until the next full hour."""
        run, here = self.run, self.run.point
        fresh = len(run.way) < 2
        for other in self.fleet:
            if other.due <= run.clock:
                ahead = here if run.chases else run.ahead((run.clock // HOUR + 1) * HOUR)
                other.steer(self.sea, self.chart, self._sky(run.clock), run.clock, here, ahead)
                fresh = fresh or other is self.quarry
            other.mark(run.clock)
        if self.quarry is not None and fresh:
            run.steer(others.by_water(self.chart, here, self.quarry.way[-1]))

    def _sight(self) -> float:
        return others.SIGHT * self._sky(self.run.clock).clear

    def _far(self, other: Other) -> float:
        return other.far(self.run.clock, self.run.point)

    def forecast(self) -> tuple[tuple[int, int, int], ...]:
        """See :meth:`aigm.ruleset.Sails.forecast`."""
        run, quarry = self.run, self.quarry
        self.fleet, self.known = [quarry] if quarry else [], run.clock // DAY
        last = run.clock + CHASE
        while not run.arrived:
            self._steer()
            run.hour(None)
            if quarry is not None:
                far = self._far(quarry)
                if far <= others.REACH:
                    break
                if far > self._sight() or run.clock > last:
                    raise IntentError(f"{self.changes.name(self.ship)} can't catch {quarry.name}")
        return (*run.marks, (run.clock, *run.point))

    def sail(self, until: int | None = None, aboard: Sequence[str] = ()) -> Passage:
        """Sail to the first event or to ``until``; see :meth:`aigm.ruleset.Sails.sail`. When
        someone ``aboard`` bleeds to death, that is an event too."""
        sea, changes, ship, run, held = self.sea, self.changes, self.ship, self.run, self.held
        seed = self.seed
        start, name, notes = changes.clock, changes.name(ship), changes.notes
        yard.stamp(changes, ship)
        others.forget(changes, ship, "inside")  # out of every land's region
        held.update(changes[ship].get("ship") or {})
        spotted = {other.id for other in self.fleet}
        for eid in changes.ids():
            if changes[eid].get(IN_SIGHT_OF) == ship and eid not in spotted:
                others.forget(changes, eid, IN_SIGHT_OF)  # what was beside it falls behind
        gone: list[tuple[str, tuple[tuple[int, int, int], ...]]] = []
        lost: list[str] = []
        rolls: list[Roll] = []
        toll = voyage.Toll()
        facts, arrivals = [], []
        stop, met, came = "ordered", "", ""
        dying = [due for eid in aboard if (due := sheet.dies_at(changes[eid])) and due > start]
        last = min(t for t in (until, *dying) if t is not None) if dying else until
        while stop == "ordered" and (last is None or run.clock < last):
            self._steer()
            run.hour(last)
            now = run.clock
            if run.arrived:
                stop = "arrived"
            elif now in dying:
                stop = "event"
            if now % HOUR:
                continue
            for other in list(self.fleet):
                near = self._far(other) <= others.REACH and not run.arrived
                if near and (other.mind in others.CLOSES or other is self.quarry):
                    stop = "met"
                    chased = other is self.quarry
                    ends = (name, other.name) if chased else (other.name, name)
                    notes.append(f"{ends[0]} comes up with {ends[1]}.")
                    others.forget(changes, other.id, SIGHTED)
                    if other.mind == "hunts":  # it won't let the party go for free (D-298)
                        changes.set(other.id, HUNTING, True)
                    self.beside[other.id] = other.lie(now, run.point)
                elif self._far(other) > self._sight():
                    if other is self.quarry and stop == "ordered":
                        stop = "event"
                    lost = lost if notes and notes[-1] == _lost(lost) else []
                    notes[len(notes) - bool(lost) :] = [_lost(lost := [*lost, other.name])]
                    others.forget(changes, other.id, IN_SIGHT_OF, SIGHTED)
                else:
                    continue
                gone.append((other.id, other.track(now)))
                self.fleet.remove(other)
            day = (now - 1) // DAY
            dice, at = _met(sea, seed, ship, day, self.coming is not None)
            if now % DAY == 0:
                notes += (out := voyage.use_stores(held))
                crew = {**self.block, **held}["crew"]
                prize = convoy.brought(changes, held, self.types)
                own = Dice(_day_seed(seed, ship, "stores", day))
                if toll.day(changes, held, crew, prize, aboard, self.loss, own) or out:
                    stop = "event" if stop == "ordered" else stop
                rolls += own.log
            sky = self._sky(now)
            if now == sky.breaks and not run.arrived:
                notes += self._storm(sky)
                stop = "event" if stop == "ordered" else stop
            elif now % DAY == 0 and sky.breaks and stop == "ordered":
                stop = "warned"
                notes.append("Dark clouds gather: a storm will break within the day.")
            if now % DAY == 0 or now == sky.breaks:
                facts.append((now, self._facts()))
                if self.quarry is None:
                    arrivals.append((now, self._arrival()))
            if at == now:
                stop = "met"
                if self.coming is not None:
                    met, came = self._comes(dice, self.coming)
                else:
                    met = self._meet(dice)
            if at == now or (at is None and now % DAY == 0):
                rolls += dice.log  # shown once the day's die is settled, so it gives nothing away

        notes += toll.words(changes)
        for day in range(start // DAY, (run.clock - 1) // DAY + 1) if sea.weather else ():
            sky = self._sky(day * DAY)
            # The hour of a storm still to come stays hidden from a ship at sea.
            hidden = not run.arrived and sky.breaks is not None and sky.breaks > run.clock
            rolls += sky.dice.log[:-1] if hidden else sky.dice.log

        track = (*run.marks, (run.clock, *run.point))
        seen = [*gone, *((o.id, o.track(run.clock)) for o in self.fleet if o.marks)]
        if self.quarry is not None and self.quarry not in self.fleet:
            held[COURSE] = None
        summary = self._end(stop)
        changes.tick(run.clock - start)
        sheet.bleed_out(changes, aboard)
        details = {"notes": notes, "stop": stop, **({"met": met} if met else {})}
        details |= {"came": came} if came else {}
        if stop == "warned":
            details["advice"] = (
                "Choose a port to shelter in, or sail on: a storm can damage the hull."
            )
        if sea.weather:
            details["weather"] = self._sky(run.clock).words(run.clock)
        return Passage(
            Resolution(True, summary, deltas=changes.deltas, details=details),
            tuple(rolls),
            run.clock,
            stop,
            track,
            tuple(facts),
            tuple(seen),
            tuple(arrivals),
        )

    def _storm(self, sky: Weather) -> list[str]:
        """A storm breaks over the ship: the crew is tested, and a failure costs the hull the
        pack's damage. It never sinks a ship by itself (D-251)."""
        name, block = self.changes.name(self.ship), {**self.block, **self.held}
        skill, _ = voyage.skill_now(self.sea, block, self.run.clock)
        (d20,) = sky.dice.roll(1, 20, label="crew in the storm")
        notes = [f"A storm breaks over {name}."]
        if d20 == 20 or (d20 != 1 and d20 + skill >= self.sea.dr):
            return [*notes, "The crew rides it out."]
        harm = next((r.damage for r in self.sea.winds if r.effect == "storm"), None)
        hurt = sheet.roll(sky.dice, harm, "storm") if harm else 0
        hurt = min(hurt, max(0, block["hp"] - 1))
        self.held["hp"] = block["hp"] - hurt
        return [*notes, f"The hull takes {hurt} damage: {self.held['hp']} HP left."]

    def _end(self, stop: str) -> str:
        """Keep where every ship is now, and say how far the party's has come."""
        changes, ship, run, course, held = (
            self.changes, self.ship, self.run, self.course, self.held
        )  # fmt: skip
        name, (word, unit) = changes.name(ship), course["unit"]
        miles = others.miles(run.gone / DAY / unit, word)
        to = course["to"] if course["to"] in changes else None
        if run.arrived:
            held[COURSE] = None
            if to is not None:
                changes.set(ship, "inside", to)  # the people aboard stay in the ship
            end = "reaches " + (changes.name(to) if to else "the spot it was bound for")
            summary = f"{name} {end} after {miles}"
        else:
            if self.quarry is None or self.quarry in self.fleet:
                held[COURSE] = {**course, "way": [list(p) for p in run.way], "done": run.done}
            toward = f" toward {changes.name(to)}" if to else ""
            summary = f"{name} sails {miles}{toward}"
        changes.set(ship, "ship", held)
        if run.arrived and to is not None and changes[to].get("scale") == "location":
            leave_chart(changes, ship)
            changes.set(ship, "ship", {**changes[ship]["ship"], voyage.DRY: None})  # water ashore
            for other in self.fleet:
                others.forget(changes, other.id, IN_SIGHT_OF, SIGHTED)
        else:
            spot = {"map": course["map"], "point": list(run.point), "heading": run.heading}
            beside = {"beside": {k: list(v) for k, v in self.beside.items()}} if self.beside else {}
            changes.set(ship, AT, {**spot, **beside})
            for other in self.fleet:
                changes.set(other.id, SIGHTED, other.to_json(run.clock, run.point))
        return summary

    def _traders(self, dice: Dice) -> tuple[Meeting, ...]:
        """The pack's traders when the die brings one, or none."""
        rows, die = self.sea.traders, self.sea.trader_die
        return rows if rows and dice.roll(1, die, label="a trader")[0] == 1 else ()

    def _pick(self, dice: Dice, had: set[str]) -> Meeting | None:
        """The meeting the day's dice pick, or ``None`` for one the GM makes up. Each comes once a
        campaign, but ships under a nation's flag come again (D-256). With only those left,
        half of what is met is the GM's."""
        world = nations.any_here(self.changes)
        rows = [m for m in self.sea.meetings if m.id not in had or (m.flag and world)]
        if not rows:
            return None
        most = sum(m.weight for m in rows)
        if all(m.id in had for m in rows):
            most *= 2
        return self._draw(dice, rows, most)

    def _draw(self, dice: Dice, rows: Sequence[Meeting], most: int) -> Meeting | None:
        (n,) = dice.roll(1, most, label="what is met")
        reach = accumulate(m.weight for m in rows)
        return next((m for m, top in zip(rows, reach, strict=True) if n <= top), None)

    def _some_way_off(self, dice: Dice) -> tuple[Point | None, int]:
        """A spot in sight for a ship that is met, if there is water for it, and its heading."""
        miles = sum(dice.roll(2, 6, label="how far off"))
        (where,) = dice.roll(1, 360, label="where")
        (heading,) = dice.roll(1, 360, label="their heading")
        miles = max(2, round(miles * self._sky(self.run.clock).clear))
        unit = self.course["unit"][1]
        return others.place(self.chart, self.run.point, miles, unit, where), heading

    def _sighted(
        self, eid: str, label: str, mind: str, spot: Point, heading: int, speed: int
    ) -> JSON:
        since = self.run.clock - HOUR  # so it chooses its way as the party sails on
        unit = tuple(self.course["unit"])
        other = Other(eid, label, mind, heading, [spot], since, unit, speed)
        return other.to_json(self.run.clock, self.run.point)

    def _comes(self, dice: Dice, who: Coming) -> tuple[str, str]:
        """Somebody meets the party in a ship of their own (D-374): the one they had, mended
        since, or a new one of its size. Returns the words for the game master and its ID."""
        types, changes, eid = self.types, self.changes, who.ship
        old = ships.block(changes[eid], types) if eid in changes else None
        if eid is None or old is None:
            fit = ships.of_size(types, who.size)
            if not fit:
                return who.text, ""
            kind = types[fit[dice.roll(1, len(fit), label="their ship")[0] - 1]]
            eid, label = free_id(changes, kind.id), kind.name
            changes.create(eid, {"kind": "place", "scale": "area", "label": label,
                                 "ship": {"type": kind.id}})  # fmt: skip
            block: JSON = {"type": kind.id}
            if loot.PIRATE in self.sea.loot:
                block["loot"] = loot.PIRATE
            block |= loot.lade(self.sea, types, block, dice, label)
        else:
            kind, label = types[old["type"]], changes.name(eid)
            block = {**changes[eid]["ship"], "hp": old["max_hp"], "broken": False}
        most = {**ships.new_block(kind), **block}["crew_max"]
        changes.set(eid, "ship", {**block, "crew": max(1, round(who.manned * most))})
        changes.set(eid, IN_SIGHT_OF, self.ship)
        spot, heading = self._some_way_off(dice)
        mind = "hunts" if who.fights else "hails"
        if spot is not None:
            speed = ships.block(changes[eid], types)["speed"]
            changes.set(eid, SIGHTED, self._sighted(eid, label, mind, spot, heading, speed))
        elif who.fights:  # it rises right beside the party's ship
            changes.set(eid, HUNTING, True)
        changes.notes.append("A sail is sighted.")
        return f"{who.text} Their ship: {label} ({eid}).", eid

    def _meet(self, dice: Dice) -> str:
        """What is met (D-246): a meeting of the pack's that the party hasn't had, in words
        for the game master, or "" when none is left. A notorious party may meet hunters
        instead, who sail for the nation that likes it least (D-258), and anyone may meet a
        trader (D-330). Its ships become places
        in sight, some way off on the chart unless they are near at once (D-248)."""
        types, changes, held = self.types, self.changes, self.held
        fleet = [changes[eid].get("ship") for eid in changes.ids()]  # any ship the party has had
        had = {m for block in fleet if isinstance(block, dict) for m in block.get("met", [])}
        seen = False
        words = ""
        after_us = notoriety.hunters(self.sea, changes, dice)
        again = after_us or self._traders(dice)
        if again:
            row = self._draw(dice, again, sum(m.weight for m in again))
        else:
            row = self._pick(dice, had)
        if row is not None:
            if row.id not in had and not again:
                held["met"] = [*held.get("met", []), row.id]
            flag = None
            if row.flag:
                flag = nations.coldest(changes) if after_us else nations.flag(changes, dice)
            spot, mind, heading = None, row.mind, 0
            if row.ships and mind != "near":
                beast = any("monster" in types[kind].traits for kind, _ in row.ships)
                minds = [mind] if mind else ["hunts"] if beast else ["hunts", "runs", "holds"]
                mind = minds[dice.roll(1, len(minds), label="what they want")[0] - 1]
                if mind == "hunts" and flag is not None and nations.lets_be(changes[flag]):
                    mind = "holds"
                spot, heading = self._some_way_off(dice)
            made = []
            for kind, number in row.ships:
                count = max(1, sheet.roll(dice, number, f"number of {types[kind].name}"))
                called = types[kind].name
                called = nations.named(changes[flag], called) if flag is not None else called
                for i in range(count):
                    eid = free_id(changes, kind)
                    label = called + (f" {i + 1}" if count > 1 else "")
                    place = {"kind": "place", "scale": "area", "label": label}
                    ship = {"type": kind, **({"loot": row.loot} if row.loot else {})}
                    ship |= loot.lade(self.sea, types, ship, dice, label)
                    place |= {IN_SIGHT_OF: self.ship, "ship": {"type": kind}}
                    if flag is not None:
                        place[FLAG] = flag
                    if spot is not None:
                        speed = types[kind].speed
                        place[SIGHTED] = self._sighted(eid, label, mind, spot, heading, speed)
                    changes.create(eid, place)
                    changes.set(eid, "ship", ship)  # a new ship is made of its type alone
                    made.append(f"{label} ({eid})")
                    seen = seen or "monster" not in types[kind].traits
            words = row.text + (f" Its ships: {', '.join(made)}." if made else "")
        changes.notes.append("A sail is sighted." if seen else "Something happens at sea.")
        return words
