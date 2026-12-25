"""The Map tab's side of sailing freely: a course, a voyage to play back, what to save (D-238).

The browser sends an *order* (where to, by way of which points) and shows what the server
worked out. It never says where the ship is: only when the player stopped it. The game works it
out (:meth:`aigm.pipeline.world.World.sea`); this is what the two say to each other.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from aigm.core import GameState, Leg
from aigm.ruleset import JSON, Passage, Resolution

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


class Sea(Protocol):
    """The party's ship on its chart, ready to take an order."""

    def view(self) -> SeaView:
        """The ship as it lies, with the places it can be ordered to."""
        ...

    def plot(self, order: Order) -> CourseView:
        """The course an order means, with nothing sailed. Raises :class:`IntentError` when
        there is none, as the next two do."""
        ...

    def voyage(self, order: Order) -> VoyageView:
        """An order played to its first event, for the browser to show. Nothing is saved."""
        ...

    def passage(self, order: Order, until: int | None = None) -> tuple[Passage, JSON]:
        """Sail an order to its first event, or to ``until``, which must not lie past it."""
        ...

    def sailed(self, passage: Passage) -> tuple[GameState, Leg, list[str]]:
        """The state after a passage, the record to keep, and the entities it changed."""
        ...


def passage_text(resolution: Resolution) -> tuple[str, ...]:
    """What happened on a passage, a plain sentence each."""
    return (f"{resolution.summary}.", *resolution.details.get("notes", []))
