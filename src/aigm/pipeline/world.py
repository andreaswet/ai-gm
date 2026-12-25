"""The moments of a turn at which a game's own world acts (D-383, issue #1230).

A game with a world of its own, such as people who live their lives offstage, gives the
pipeline a :class:`World` through ``world()``. Each method is one moment of the turn, and one
that isn't written does nothing. The engine never learns what a world is made of.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from aigm.core import GameState
from aigm.core.worldmap import Atlas
from aigm.dice import Dice
from aigm.llm import PromptTemplate
from aigm.ruleset import JSON, Coming, Ruleset, StateDelta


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

    def waits_at_sea(
        self, state: GameState, pcs: Collection[str], day: int, day_size: int
    ) -> tuple[JSON, Coming] | None:
        """Who waits for the party at sea: a record for ``met_at_sea``, and what the ruleset
        needs. It leaves the engine with the rest of sailing (issue #1230)."""
        return None

    def met_at_sea(
        self, state: GameState, found: JSON, ship: str, day: int, day_size: int, clock: int
    ) -> list[StateDelta]:
        return []


@runtime_checkable
class HasWorld(Protocol):
    """Optional: the game has a world of its own."""

    def world(self) -> World: ...


def world_of(ruleset: Ruleset) -> World:
    return ruleset.world() if isinstance(ruleset, HasWorld) else World()
