"""The moments of a turn at which a game's own world acts (D-383, issue #1230).

A game with a world of its own, such as people who live their lives offstage, gives the
pipeline a :class:`World` through ``world()``. Each method is one moment of the turn, and one
that isn't written does nothing. The engine never learns what a world is made of.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from aigm.core import Event, GameState, Leg
from aigm.core.board import Board, Ways
from aigm.core.worldmap import Atlas
from aigm.dice import Dice
from aigm.llm import PromptTemplate
from aigm.ruleset import JSON, Action, Ruleset, StateDelta

if TYPE_CHECKING:
    from aigm.session.sailing import Sea


BoardMaker = Callable[[tuple[int, int], Ways, Dice], Board | None]
"""``make(sides, ways, dice)``: the board for so many heroes and foes, or ``None`` when they
don't fit on it."""


@dataclass(frozen=True)
class Moment:
    """What the turn lends a world that acts in it."""

    ruleset: Ruleset
    player_id: str
    atlas: Atlas | None
    dice: Dice
    lay: Callable[..., GameState]
    """``lay(state, deltas, refused=())``: the state with checked changes, kept with the turn.
    ``refused`` are ``(row, reason)`` pairs to log."""
    ask: Callable[[str, PromptTemplate, Mapping[str, str], JSON], str] | None
    """``ask(role, prompt, slots, schema)``: the game master's answer, logged under ``role``
    and empty when the call failed. ``None`` without a model for it. The model that prepares
    the plot answers, in a replay as well."""
    story: Callable[[], str]
    """The story so far."""
    mix: Callable[[], str]
    """What the player chose lately."""


class World:
    built: Mapping[str, tuple[str, str]] = {}
    """Lists on a place whose rows close like a task's: the key, then what names a row and the
    word for one that is done."""
    fields: Mapping[str, JSON] = {}
    """The fields of :meth:`reports` that stand in the extractor's schema on every turn."""

    def asks(self, state: GameState, at: Moment) -> tuple[str, JSON]:
        """What the intent model is told and may answer beyond the ruleset's actions."""
        return "", {}

    def days_pass(self, state: GameState, at: Moment) -> GameState:
        """What happened offstage, once the turn's rules have moved the clock."""
        return state

    def comes(self, state: GameState, at: Moment) -> tuple[list[StateDelta], str]:
        """Who walks in on the party, with the narrator's line."""
        return [], ""

    def settles(
        self, state: GameState, at: Moment, intent: object, acting: str, able: bool
    ) -> tuple[GameState, str, dict[str, dict[str, int]]]:
        """What the player's own words settle here, the narrator's lines for it, and how each
        hero's coins moved. ``able`` is whether the hero can act."""
        return state, "", {}

    def tells(self, state: GameState, at: Moment, here: Collection[str]) -> tuple[GameState, str]:
        """What the narrator hears of the world, with ``here`` present."""
        return state, ""

    def shows(self, state: GameState, settled: str) -> str:
        """What stands open here, for the narrator, with the lines ``settles`` gave."""
        return settled

    def reported(self, state: GameState) -> Sequence[StateDelta]:
        """What follows from the changes the extractor reported."""
        return []

    def way(
        self, action: Action, state: GameState, ruleset: Ruleset, atlas: Atlas | None
    ) -> Action:
        """``action``, whose route over the map is laid, by the party's own means of travel."""
        return action

    def ground(
        self, action: Action, state: GameState, ruleset: Ruleset, atlas: Atlas | None
    ) -> Action:
        """``action`` with what the rules must know of the map round the party."""
        return action

    def board(
        self, state: GameState, ruleset: Ruleset, own: Mapping[str, object], player_id: str
    ) -> BoardMaker | None:
        """What a fight that begins here is fought on, when the game has a ground of its own for
        it. ``own`` is the setting's content that only this game reads."""
        return None

    def hunting(self, state: GameState, ruleset: Ruleset) -> Collection[str]:
        """The IDs of the places in sight that won't let the party go."""
        return ()

    def between(self, last: Event | None) -> tuple[Sequence[str], str]:
        """What the party did between two turns: lines for the intent, and the narrator's."""
        return (), ""

    def carries(self, state: GameState, ruleset: Ruleset, done: Sequence[JSON]) -> str:
        """What others here have on them, for the narrator. ``done`` has the details of what
        was resolved this turn."""
        return ""

    def sky(self, state: GameState, ruleset: Ruleset, atlas: Atlas | None, seed: int) -> str:
        """The weather where the party is, when the rules give it instead of the setting."""
        return ""

    def reports(self, state: GameState, ruleset: Ruleset) -> tuple[str, JSON]:
        """What the extractor is asked this turn, and the fields it may answer in."""
        return "", {}

    def told(self, state: GameState, at: Moment, output: object) -> GameState:
        """What the extractor answered to :meth:`reports`."""
        return state

    def sea(
        self,
        ruleset: Ruleset,
        state: GameState,
        atlas: Atlas | None,
        pcs: Collection[str],
        last: Leg | None,
        refusal: str,
        seed: int,
    ) -> Sea | None:
        """The party's ship, to sail between two turns, or ``None`` without one on a chart.
        ``last`` is the last stretch sailed since the latest turn, and ``refusal`` a reason of
        the session's own why it can't sail now."""
        return None


@runtime_checkable
class HasWorld(Protocol):
    """Optional: the game has a world of its own."""

    def world(self) -> World: ...


def world_of(ruleset: Ruleset) -> World:
    return ruleset.world() if isinstance(ruleset, HasWorld) else World()
