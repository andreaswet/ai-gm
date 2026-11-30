"""Records persisted and retrieved by campaign memory."""

from collections.abc import Collection
from dataclasses import dataclass
from typing import Protocol

from aigm.ruleset import JSON


class Scene(Protocol):
    @property
    def entity_ids(self) -> Collection[str]:
        """Identifiers of entities present in the scene."""
        ...


@dataclass(frozen=True)
class EventRecord:
    turn: int
    player_input: str
    action: JSON | None
    resolution: JSON | None
    narration: str
    seed: int
    tokens: int = 0
    cost: float = 0.0


@dataclass(frozen=True)
class EntityRecord:
    id: str
    kind: str
    name: str
    description: str
    attributes: JSON
    last_seen_turn: int


@dataclass(frozen=True)
class ThreadRecord:
    id: str
    description: str
    status: str = "open"


@dataclass(frozen=True)
class RetrievedMemory:
    scene_entities: tuple[EntityRecord, ...]
    hits: tuple[EventRecord | EntityRecord, ...]
    open_threads: tuple[ThreadRecord, ...]
