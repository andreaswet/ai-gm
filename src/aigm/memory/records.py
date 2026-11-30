"""Campaign memory records and their storage metadata."""

from dataclasses import dataclass

from aigm.core import Entity, Event


@dataclass(frozen=True)
class EventRecord:
    event: Event
    tokens: int = 0
    cost: float = 0.0


@dataclass(frozen=True)
class EntityRecord:
    entity: Entity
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
