"""The ruleset plug-in contract.

Everything the engine knows about a game system goes through this module.
Core code must depend on these types only, never on a concrete ruleset.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable

from aigm.dice import Dice

JSON = dict[str, Any]

DANGER_WORDS = ("weak", "normal", "tough")
"""How dangerous a character is the first time it fights, in words (D-033)."""


class UnknownTargetError(KeyError):
    """The action names a target ID that is absent from the game state."""


@dataclass(frozen=True)
class Foe:
    """A present character fighting the actor this turn, as the intent model named it.

    ``danger`` is one of :data:`DANGER_WORDS`, or ``None`` when the model gave
    none. A ruleset uses it only on the character's first fight (D-033).
    """

    id: str
    danger: str | None = None


@dataclass(frozen=True)
class Action:
    """A mechanical action the intent parser extracted from player text."""

    kind: str
    actor: str
    params: JSON = field(default_factory=dict)
    foes: tuple[Foe, ...] = ()
    """Present characters fighting the actor this turn. Checked by the pipeline: each
    is an existing character in the scene, other than the actor."""


@dataclass(frozen=True)
class StateDelta:
    """One proposed change to game state, e.g. set entity attribute."""

    op: str  # "set" | "add" | "remove" | "create"
    target: str  # entity id
    path: str  # dotted attribute path, "" for whole entity
    value: Any = None


@dataclass
class Resolution:
    """Outcome of resolving an action. Facts only; no prose."""

    success: bool
    summary: str
    deltas: list[StateDelta] = field(default_factory=list)
    details: JSON = field(default_factory=dict)


@runtime_checkable
class Ruleset(Protocol):
    id: str
    name: str
    version: str

    def character_schema(self) -> JSON:
        """JSON schema describing a character sheet."""
        ...

    def new_character(self, spec: JSON) -> JSON:
        """Build a valid character sheet from a (possibly partial) spec."""
        ...

    def action_schema(self) -> JSON:
        """JSON schema of actions the intent parser may emit."""
        ...

    def resolve(self, action: Action, state: JSON, dice: Dice) -> Resolution:
        """Resolve an action deterministically, raising UnknownTargetError for an absent target."""
        ...

    def resolve_attacks(
        self, action: Action, resolution: Resolution | None, state: JSON, dice: Dice
    ) -> Resolution:
        """Resolve the attacks of ``action.foes`` on ``action.actor``, after the actor's action.

        ``resolution`` is the actor's own resolved action, or ``None`` when it had no
        mechanics (``action.kind`` is then ``"freeform"``); ``state`` already includes
        its deltas. Returns the whole turn's resolution: ``resolution``'s deltas first,
        unchanged, then the attacks'. Called only when ``action.foes`` is not empty.
        """
        ...

    def health(self, character: JSON) -> tuple[int, int] | None:
        """A character's current and maximum HP, or ``None`` if it has none."""
        ...

    def validate_delta(self, delta: StateDelta, state: JSON) -> bool:
        """Reject state changes the rules don't allow."""
        ...

    def narration_brief(self, resolution: Resolution) -> str:
        """Plain-language facts the narrator must respect."""
        ...
