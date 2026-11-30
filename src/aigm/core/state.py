"""Ruleset-agnostic game state: entities, the current scene and the turn counter.

The JSON form produced by :meth:`GameState.to_json` is also the ``state`` value
handed to ``Ruleset.resolve``. Each entity serialises as a flat dict of its
attributes plus a reserved ``"kind"`` key, keyed by entity id, so a ruleset reads
``state["entities"][id]["hp"]`` directly.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field

from aigm.ruleset import JSON

KIND_KEY = "kind"
DEFAULT_KIND = "thing"


@dataclass
class Entity:
    """Anything in the world: a character, NPC, place, item or faction.

    ``attrs`` is free-form and owned by the ruleset (character sheet) or by the
    world (descriptions). Core never interprets it.
    """

    id: str
    kind: str = DEFAULT_KIND
    attrs: JSON = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.id:
            raise ValueError("entity id must be non-empty")
        if not isinstance(self.kind, str) or not self.kind:
            raise ValueError(f"entity kind must be a non-empty string, got {self.kind!r}")
        if KIND_KEY in self.attrs:
            raise ValueError(f"attribute name {KIND_KEY!r} is reserved")

    def to_json(self) -> JSON:
        return {KIND_KEY: self.kind, **copy.deepcopy(self.attrs)}

    @classmethod
    def from_json(cls, entity_id: str, data: JSON) -> Entity:
        attrs = copy.deepcopy(dict(data))
        kind = attrs.pop(KIND_KEY, DEFAULT_KIND)
        return cls(id=entity_id, kind=kind, attrs=attrs)


@dataclass
class Scene:
    """Where the action is and who is present."""

    location: str | None = None
    present: list[str] = field(default_factory=list)
    summary: str = ""

    def to_json(self) -> JSON:
        return {"location": self.location, "present": list(self.present), "summary": self.summary}

    @classmethod
    def from_json(cls, data: JSON) -> Scene:
        return cls(
            location=data.get("location"),
            present=list(data.get("present", [])),
            summary=data.get("summary", ""),
        )


@dataclass
class GameState:
    entities: dict[str, Entity] = field(default_factory=dict)
    scene: Scene = field(default_factory=Scene)
    turn: int = 0

    def __post_init__(self) -> None:
        for key, ent in self.entities.items():
            if key != ent.id:
                raise ValueError(f"entity stored under {key!r} has id {ent.id!r}")
        if self.turn < 0:
            raise ValueError("turn must be >= 0")

    def add(self, entity: Entity) -> None:
        if entity.id in self.entities:
            raise ValueError(f"entity {entity.id!r} already exists")
        self.entities[entity.id] = entity

    def to_json(self) -> JSON:
        return {
            "turn": self.turn,
            "scene": self.scene.to_json(),
            "entities": {eid: e.to_json() for eid, e in self.entities.items()},
        }

    @classmethod
    def from_json(cls, data: JSON) -> GameState:
        return cls(
            entities={
                eid: Entity.from_json(eid, ent) for eid, ent in data.get("entities", {}).items()
            },
            scene=Scene.from_json(data.get("scene", {})),
            turn=int(data.get("turn", 0)),
        )

    def copy(self) -> GameState:
        return copy.deepcopy(self)
