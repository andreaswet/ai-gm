"""The moments at which a game's own systems act (D-399).

A game with systems of its own, such as a treasure deck, gives an :class:`OwnSystems`
through ``own_systems()``. Each method is one moment of a turn or of the play page, and one
that isn't written does nothing. The platform never learns what the systems are.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from aigm.core import GameState
from aigm.core.weather import Weather
from aigm.dice import Dice
from aigm.ruleset import JSON, StateDelta


@dataclass(frozen=True)
class ItemCard:
    """An item the play page shows on a card of its own."""

    key: str
    title: str
    history: str
    kind: str
    effect: str
    compare: tuple[str, str] | None
    take: str = ""
    """The words of a turn that takes it."""


@dataclass(frozen=True)
class BoardCell:
    """A cell that isn't plain open ground. Cells count from 0, column then row."""

    at: tuple[int, int]
    kind: str
    """``wall`` (nobody can enter), ``door``, ``ascent``, or ``ground`` named by ``name``."""
    name: str = ""


@dataclass(frozen=True)
class BoardPiece:
    """Somebody or something on the board that belongs to a side."""

    id: str
    name: str
    mark: str
    """One or two characters that tell look-alikes apart."""
    party: bool
    at: tuple[int, int]
    facing: int | None = None
    """On hexes: sixths of a turn clockwise from north. ``None`` when it has no front."""
    current: bool = False
    """It is this piece's turn."""
    states: tuple[str, ...] = ()
    """What anyone can see is the matter with it, in the game's words."""
    helper: bool = False
    """With the party, but not a player's own."""


@dataclass(frozen=True)
class BoardArea:
    """A shape on a board without cells, its corners in the board's units from the top left."""

    name: str
    kind: str
    """``wall`` (nobody can enter or shoot past), ``low`` (cover, and can be climbed),
    ``slow``, or ``reach``: a loop round where the piece whose turn it is can still go; a
    loop inside another is a hole."""
    shape: tuple[tuple[float, float], ...]


@dataclass(frozen=True)
class BoardData:
    """A board as plain data, for a screen that draws it itself (D-408)."""

    title: str
    grid: str
    """``square``, or ``hex``: flat-topped, with every other column, from the second, half
    a hex further down. ``free`` has no cells: its size, and where the pieces are, count in
    the game's own unit, and ``areas`` say what is there (D-432)."""
    width: int
    height: int
    cells: tuple[BoardCell, ...]
    pieces: tuple[BoardPiece, ...]
    cell_meters: int | None = None
    reach: tuple[tuple[int, int], ...] = ()
    """Where the piece whose turn it is can still go this turn."""
    note: str = ""
    """One line about the whole board, such as the wind."""
    picture: str | None = None
    """The ID of the board's artwork, if it has any."""
    areas: tuple[BoardArea, ...] = ()
    labels: tuple[tuple[str, tuple[float, float]], ...] = ()
    """The names of the areas, each once, and the middle of where to write it."""
    view: tuple[int, int, int] | None = None
    """The left, top and side of the square part to show first; ``None`` is all of it."""
    scale: tuple[int, str] | None = None
    """How long a scale bar is, and its words."""
    legend: tuple[tuple[str, str], ...] = ()
    """What each kind of piece and area on the board means, in the game's words."""


@dataclass(frozen=True)
class OwnBoard:
    """A board of the game's own kind, as the play page shows it."""

    title: str
    svg: str
    """Its picture, ready to put in the page: the game escapes every name in it."""
    legend: tuple[tuple[str, str], ...]
    """Each a colour key (``party``, ``foe``, ``wall``, or none) and its words."""
    data: BoardData
    """The same board without a picture, for screens that draw it themselves."""


@dataclass(frozen=True)
class Struck:
    """What befell the party this turn: the changes, the narrator's lines, and the rows for
    the turn's outcome."""

    deltas: list[StateDelta]
    text: str = ""
    rows: tuple[JSON, ...] = ()


class OwnSystems:
    fields: Mapping[str, JSON] = {}
    """The optional extractor fields of :meth:`reports`: they stand in its tool on every
    turn, so that its cached prompt holds (D-150)."""
    hidden: Collection[str] = ()
    """A character's attributes that the player never sees."""

    about: Sequence[str] = ("age", "gender", "looks", "description")
    """The texts of a player character's sheet that say who they are, in reading order."""

    def refuses(self, place: JSON) -> str | None:
        """Why a setting's place can't be played with these rules, or ``None``."""
        return None

    def asks(self, state: GameState) -> JSON:
        """Fields the intent step may answer beyond the ruleset's actions."""
        return {}

    def arrives(self, state: GameState, dice: Dice) -> list[StateDelta]:
        """What the place the party is at lays out the first time they are there."""
        return []

    def lays(
        self, state: GameState, given: Sequence[tuple[str, object]], dice: Dice
    ) -> list[StateDelta]:
        """What the rows of a table the GM asked for lay out here: the fields this game adds
        to them, with their values (D-186)."""
        return []

    def strikes(self, state: GameState, dice: Dice, pcs: Collection[str], intent: object) -> Struck:
        """What the player's action, as the intent step read it, set off here."""
        return Struck([])

    def warns(self, state: GameState, pcs: Collection[str]) -> tuple[list[StateDelta], str]:
        """What shows its sign now, before it can strike, with the narrator's lines."""
        return [], ""

    def tells(self, state: GameState, pcs: Collection[str]) -> str:
        """What the narrator hears of these systems."""
        return ""

    def reports(self, state: GameState, pcs: Collection[str]) -> tuple[str, JSON]:
        """What the extractor is asked this turn, and which of ``fields`` are open."""
        return "", {}

    def told(
        self, report: object, state: GameState, pcs: Collection[str], seen: GameState
    ) -> tuple[list[StateDelta], list[tuple[object, str]]]:
        """What follows from the extractor's report, and the rows refused, each with why.
        ``seen`` is the state before items moved."""
        return [], []

    def specials(self, state: GameState) -> Mapping[str, bool]:
        """The items that exist once, by name, and whether one use spends each."""
        return {}

    def in_slots(self, attrs: JSON) -> Mapping[str, str]:
        """The slots of a character that hold such an item, with its name."""
        return {}

    def card(self, state: GameState, key: str, hero: str) -> ItemCard | None:
        """The card of item ``key``, next to what ``hero`` has, or ``None`` without one."""
        return None

    def weather(self, state: GameState) -> Weather | None:
        """The weather the game's own rules have set where the party is, such as in a sea
        fight. It stands before the climate's (D-413)."""
        return None

    def board_text(self, state: GameState) -> str | None:
        """The game's own board of the fight in progress as text for the AI."""
        return None

    def board(self, state: GameState) -> OwnBoard | None:
        """The same board for the play page."""
        return None


NO_SYSTEMS = OwnSystems()


@runtime_checkable
class HasOwnSystems(Protocol):
    """Optional: the game has systems of its own."""

    def own_systems(self) -> OwnSystems: ...


def own_systems(ruleset: object) -> OwnSystems:
    return ruleset.own_systems() if isinstance(ruleset, HasOwnSystems) else NO_SYSTEMS
