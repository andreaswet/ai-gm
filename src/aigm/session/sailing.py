"""The Map tab's side of sailing freely: a course, a voyage to play back, what to save (D-238).

The browser sends an *order* (where to, by way of which points) and shows what the server
worked out. It never says where the ship is: only when the player stopped it.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field, replace
from itertools import pairwise

from aigm.core import SCENE_TARGET, GameState, Leg, entity_title
from aigm.core.clock import clock_label, span
from aigm.core.terrain import Point, Terrain, distance
from aigm.core.worldmap import Atlas, WorldMap
from aigm.pipeline.captains import captain_lines
from aigm.pipeline.charts import places_on, unheard, vague
from aigm.pipeline.companions import stays_at, travelling_companions
from aigm.pipeline.deaths import dead
from aigm.pipeline.extraction import LAST_PLACE
from aigm.pipeline.meetings import met_deltas, waiting
from aigm.pipeline.passages import berth, chase, course, helm_of, ship_spot
from aigm.pipeline.plan import plan_day
from aigm.ruleset import (
    JSON,
    STAYS,
    UNDER,
    CaptainShips,
    Helm,
    IntentError,
    Passage,
    Resolution,
    Ruleset,
    Sails,
    StateDelta,
)
from aigm.session.legs import as_leg

Spot = tuple[float, float]
"""Percent across and down the map picture."""
AT_SEA = "(At sea) "
"""Starts the words of a turn that a voyage began, not the player (D-242)."""
MOST_POINTS = 20
"""The most points a player may put on the way."""


@dataclass(frozen=True)
class Order:
    """What the player asks of the ship. With neither ``to`` nor ``via``, it holds the course
    it has."""

    to: str | None = None
    """A place ID, or ``None`` for the last point of ``via``."""
    via: tuple[Spot, ...] = ()
    along: tuple[str, ...] = ()
    """The IDs of :attr:`SeaView.others` who sail along. The rest stay behind."""
    chase: str | None = None
    """The ID of a ship in sight to close in on (D-248), instead of ``to`` and ``via``."""


@dataclass(frozen=True)
class SeaView:
    """The party's ship as the Map tab shows it."""

    id: str
    """The ship's place ID."""
    ship: str
    """Its name."""
    clock: int
    """The game's clock, which the browser sends back so a stale page can't sail."""
    time: str
    at: Spot
    port: str | None
    """The place it lies at, by name, or ``None`` at sea."""
    facts: tuple[tuple[str, str], ...]
    refusal: str
    ports: tuple[str, ...]
    """The IDs of the places on this map it can sail to."""
    held: CourseView | None = None
    """The course it holds, if any."""
    remedy: str = ""
    """What the party can do when it isn't aboard (:attr:`aigm.ruleset.Helm.remedy`)."""
    stop: str = ""
    """Why the ship last stopped, or empty when a turn has been played since."""
    lines: tuple[str, ...] = ()
    """What happened on the way to that stop, in plain sentences."""
    hour: int = 1
    """The clock ticks in an hour, for the browser's speeds."""
    others: tuple[tuple[str, str], ...] = ()
    """``(ID, name)`` of the people in the story's scene who don't travel with the party. The
    player says who sails along when the ship first leaves after a turn."""
    tell: str = ""
    """The words of the turn in which the GM tells why the ship stopped, or empty when it only
    stopped as the player asked (D-242)."""
    sights: tuple[SightView, ...] = ()
    """The ships in sight, nearest first. Empty until the GM has told of what is just met."""
    warnings: tuple[str, ...] = ()
    """What the player must know before sailing on (:attr:`aigm.ruleset.Helm.warnings`)."""
    under: bool = False
    """Whether somebody else is captain and says where the ship may sail (D-382)."""


@dataclass(frozen=True)
class SightView:
    """Another ship in sight (:class:`aigm.ruleset.Sight`)."""

    id: str
    name: str
    at: Spot
    off: str
    does: str


@dataclass(frozen=True)
class CourseView:
    line: tuple[Spot, ...]
    """From the ship to the end of the course."""
    bound: str | None
    """The place at its end, by name."""
    length: int
    unit: str
    arrival: str
    """The game time it gets there, if nothing stops it."""
    takes: str
    """How long that is, such as "about 2 days"."""
    chase: str | None = None
    """The ID of the ship it closes in on, by the name in ``bound``."""


@dataclass(frozen=True)
class VoyageView:
    """A voyage up to its first event, for the browser to play back."""

    course: CourseView
    track: tuple[tuple[int, float, float, str], ...]
    """(clock, x, y, game time) at each mark of the way."""
    stop: str
    """Why it ended (:attr:`aigm.ruleset.Passage.stop`)."""
    lines: tuple[str, ...]
    """What happened, in plain sentences."""
    facts: tuple[tuple[int, tuple[tuple[str, str], ...]], ...] = ()
    """(clock, :attr:`SeaView.facts`) each time they changed on the way."""
    others: tuple[tuple[str, tuple[tuple[int, float, float], ...]], ...] = ()
    """The other ships in sight, each as its ID and its own (clock, x, y) marks."""
    arrivals: tuple[tuple[int, str], ...] = ()
    """(clock, :attr:`CourseView.arrival`) each time the weather changed it on the way."""


@dataclass(frozen=True)
class Sea:
    """The party's ship on its chart, ready to take an order."""

    ruleset: Ruleset
    state: GameState
    atlas: Atlas
    helm: Helm
    world: WorldMap
    here: Point
    json: JSON = field(repr=False)
    last: Leg | None = None
    """The last stretch sailed since the latest turn."""
    others: tuple[str, ...] = ()
    """See :attr:`SeaView.others`."""
    seed: int = 0
    """The campaign's, for the weather and what is met."""

    @classmethod
    def of(
        cls,
        ruleset: Ruleset,
        state: GameState,
        atlas: Atlas | None,
        pcs: Collection[str],
        last: Leg | None = None,
        refusal: str = "",
        seed: int = 0,
    ) -> Sea | None:
        """The ship as it lies, or ``None`` when the party has none on a chart. ``refusal``
        is a reason of the session's own why it can't sail now."""
        helm = helm_of(ruleset, state, atlas)
        spot = ship_spot(state, atlas, helm) if helm and atlas else None
        if atlas is None or helm is None or spot is None or len(atlas.maps) != 1:
            return None  # the picture lines up with one map only
        if helm.ahead[:1] != (spot[1],):  # none, or the story has moved the ship off it
            helm = replace(helm, course=None, ahead=())
        if last is not None and last.resolution.details.get("stop") == "met":
            refusal = refusal or "Something is met at sea, and the story goes on there"
        helm = replace(helm, refusal=refusal or helm.refusal)
        friends = {*pcs, *travelling_companions(ruleset, state, None)}
        friends |= {under["captain"]} if (under := _under(state, helm.ship)) else set()
        others = tuple(
            eid
            for eid in state.scene.present
            if eid not in friends
            and state.entities[eid].kind == "character"
            and not dead(state, eid)
        )
        # Whoever is still there after a first stretch has sailed along.
        others = () if last is not None else others
        return cls(ruleset, state, atlas, helm, *spot, state.to_json(), last, others, seed)

    @property
    def under(self) -> JSON | None:
        """Who commands the ship and where they let it sail, when that is none of the party."""
        return _under(self.state, self.helm.ship)

    def _name(self, place: str | None) -> str | None:
        entity = self.state.entities.get(place or "")
        return (entity_title(entity.attrs) or entity.id) if entity else None

    @property
    def _chart(self) -> Terrain:
        assert self.world.terrain is not None  # see `of`
        return self.world.terrain

    @property
    def _hour(self) -> int:
        return next((u.size for u in self.ruleset.clock_units() if u.name == "hour"), 1)

    def _time(self, clock: int) -> str:
        return clock_label(clock, self.ruleset.clock_units()) or ""

    def view(self) -> SeaView:
        """The ship as it lies, with the places it can be ordered to."""
        held = None
        if self.helm.course and not self.helm.refusal:
            try:
                held = self.course_view(self.helm.course, self.helm.ahead)
            except IntentError:
                pass  # the ship it was closing in on can't be caught any more
        assert isinstance(self.ruleset, Sails)
        sky = self.ruleset.weather(self.json, self.seed)
        met = self.last is not None and self.last.resolution.details.get("stop") == "met"
        return SeaView(
            self.helm.ship,
            self._name(self.helm.ship) or self.helm.ship,
            self.state.clock,
            self._time(self.state.clock),
            self.world.point_percent(self.here),
            self._name(self.helm.port),
            (*self.helm.facts, *((("Weather", sky),) if sky else ())),
            self.helm.refusal,
            tuple(
                p
                for p in places_on(self.state, self.atlas, self.world, known=True)
                if p not in (self.helm.ship, self.helm.port)
                and (self.under is None or p in self.under["to"])
                and self.state.entities[p].scale == "location"
                and not vague(self.state, p)
                and not unheard(self.state, p)
                and berth(self.state, self.atlas, p) is not None
            ),
            held,
            self.helm.remedy,
            self.last.resolution.details.get("stop", "") if self.last else "",
            self._lines(),
            self._hour,
            tuple((eid, self._name(eid) or eid) for eid in self.others),
            self._tell(),
            ()
            if met
            else tuple(
                SightView(s.id, s.name, self.world.point_percent(s.point), s.off, s.does)
                for s in self.helm.sights
            ),
            self.helm.warnings,
            self.under is not None,
        )

    def _lines(self) -> tuple[str, ...]:
        if self.last is None:
            return ()
        advice = self.last.resolution.details.get("advice")  # for the player at this stop only
        return (*passage_text(self.last.resolution), *([advice] if advice else ()))

    def _tell(self) -> str:
        stop = self.last.resolution.details.get("stop") if self.last else None
        port = self._name(self.helm.port)
        why = {
            "arrived": f"The ship has reached {port or 'the spot it was bound for'}.",
            "met": "Something is met on the way.",
            "event": "Something happens on the way.",
        }.get(stop or "")
        return f"{AT_SEA}{why} The party has done nothing here yet." if why else ""

    def course(self, order: Order) -> JSON:
        """The course an order means. Raises :class:`IntentError` when there is none."""
        if self.helm.refusal:
            raise IntentError(self.helm.refusal)
        if self.under is not None and order.chase is None:  # her captain has a say (D-382)
            held = self.helm.course or {} if order.to is None and not order.via else {}
            to = held.get("to") or order.to
            if "chase" not in held and to not in self.under["to"]:
                name = self._name(self.under["captain"])
                raise IntentError(f"{name} is captain and won't sail there")
        if order.chase is not None:
            if (hunt := chase(self.state, self.atlas, self.helm, order.chase)) is None:
                raise IntentError("that ship is no longer in sight")
            return hunt
        if order.to is None and not order.via:
            if self.helm.course is None:
                raise IntentError("the ship has no course to hold")
            return self.helm.course
        if len(order.via) > MOST_POINTS:
            raise IntentError(f"a course has at most {MOST_POINTS} points")
        if order.to is not None and order.to not in self.state.entities:
            raise IntentError("no such place")
        points = [self.world.percent_point(x, y) for x, y in order.via]
        found = course(self.state, self.atlas, self.helm, order.to, points)
        if found is None:
            raise IntentError("there is no way by sea to there")
        return found

    def course_view(self, held: JSON, ahead: Sequence[Point]) -> CourseView:
        assert isinstance(self.ruleset, Sails)
        track = self.ruleset.forecast(self.json, held, self._chart, self.seed)
        arrival, quarry = track[-1][0], held.get("chase")
        if quarry:  # its way bends as the other ship does, so show the whole of it
            ahead = [(x, y) for _, x, y in track]
        word, unit = held["unit"]
        return CourseView(
            tuple(map(self.world.point_percent, ahead)),
            self._name(quarry or held["to"]),
            round(sum(distance(a, b) for a, b in pairwise(ahead)) / unit),
            word,
            self._time(arrival),
            self._takes(arrival - self.state.clock),
            quarry,
        )

    def _takes(self, ticks: int) -> str:
        return span(ticks, self.ruleset.clock_units())

    def plot(self, order: Order) -> CourseView:
        """The course an order means, with nothing sailed."""
        held = self.course(order)
        return self.course_view(held, self._ahead(held))

    def _ahead(self, held: JSON) -> Sequence[Point]:
        return self.helm.ahead if held is self.helm.course else [(x, y) for x, y in held["way"]]

    def passage(self, order: Order, until: int | None = None) -> tuple[Passage, JSON]:
        """Sail an order to its first event, or to ``until``, which must not lie past it."""
        assert isinstance(self.ruleset, Sails)
        held = self.course(order)
        if until is not None and until <= self.state.clock:
            raise IntentError("no time has passed")
        behind = [eid for eid in self.others if eid not in order.along]
        leaving, notes = self._leaving(behind)
        scene = self.json["scene"]
        present = [eid for eid in scene["present"] if eid not in behind]
        captain = self.under["captain"] if self.under is not None else None
        if captain is not None and captain not in present and not dead(self.state, captain):
            leaving.append(StateDelta("add", SCENE_TARGET, "present", captain))
        before = {**self.json, "scene": {**scene, "present": present}}
        units = self.ruleset.clock_units()
        size, today = units[-1].size, plan_day(self.state, units)
        found = waiting(self.state, self.state.party, today, size, captain_lines())
        if found is not None and isinstance(self.ruleset, CaptainShips):
            args = (before, held, self._chart, self.seed, until, found[1])
            sailed = self.ruleset.sail_to(*args)
        else:
            sailed = self.ruleset.sail(before, held, self._chart, self.seed, until)
        if until is not None and sailed.clock < until:
            raise IntentError("the ship stopped before that")
        resolution = sailed.resolution
        came: list[StateDelta] = []
        if found is not None and (ship := resolution.details.get("came")):
            day = plan_day(replace(self.state, clock=sailed.clock), units)
            came = met_deltas(self.state, found[0], ship, day, size, sailed.clock)
        details = {**resolution.details, "notes": [*notes, *resolution.details.get("notes", [])]}
        resolution = replace(
            resolution, deltas=[*leaving, *resolution.deltas, *came], details=details
        )
        return replace(sailed, resolution=resolution), held

    def _leaving(self, behind: Collection[str]) -> tuple[list[StateDelta], list[str]]:
        """Who the ship leaves behind as it sails, and the words for it and for who comes."""
        port, deltas, notes = self.helm.port, [], []
        for eid in self.others:
            name = self._name(eid) or eid
            name = name[:1].upper() + name[1:]
            if eid not in behind:
                notes.append(f"{name} sailed along.")
                if stays_at(self.state, eid) is not None:  # asked aboard after all (D-282)
                    deltas.append(StateDelta("set", eid, STAYS, None))
                continue
            deltas.append(StateDelta("remove", SCENE_TARGET, "present", eid))
            if port is not None:  # the ship was their last place, and it is gone (D-032)
                deltas.append(StateDelta("set", eid, LAST_PLACE, port))
            elif self.state.entities[eid].attrs.get(LAST_PLACE) is not None:
                deltas.append(StateDelta("remove", eid, LAST_PLACE))
            if stays_at(self.state, eid) not in (None, port):  # told to wait aboard (D-282)
                deltas.append(StateDelta("set", eid, STAYS, port))
            notes.append(f"{name} was left behind at {self._name(port) if port else 'sea'}.")
        return deltas, notes

    def voyage(self, order: Order) -> VoyageView:
        """An order played to its first event, for the browser to show. Nothing is saved."""
        sailed, held = self.passage(order)
        return VoyageView(
            self.course_view(held, self._ahead(held)),
            tuple(
                (clock, *self.world.point_percent((x, y)), self._time(clock))
                for clock, x, y in sailed.track
            ),
            sailed.stop,
            passage_text(sailed.resolution),
            sailed.facts,
            tuple(
                (eid, tuple((t, *self.world.point_percent((x, y))) for t, x, y in track))
                for eid, track in sailed.others
            ),
            tuple((clock, self._time(there)) for clock, there in sailed.arrivals),
        )

    def sailed(self, passage: Passage) -> tuple[GameState, Leg, list[str]]:
        """The state after a passage, the record to keep, and the entities it changed."""
        return as_leg(self.ruleset, self.state, passage.resolution, passage.rolls)


def _under(state: GameState, ship: str) -> JSON | None:
    entity = state.entities.get(ship)
    under = entity.attrs.get(UNDER) if entity is not None else None
    return under if isinstance(under, dict) else None


def passage_text(resolution: Resolution) -> tuple[str, ...]:
    """What happened on a passage, a plain sentence each."""
    return (f"{resolution.summary}.", *resolution.details.get("notes", []))
