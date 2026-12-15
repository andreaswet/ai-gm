"""Ruleset-agnostic game state: entities, the current scene, the turn counter and the clock.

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
ENTITY_KINDS = ("character", "place", "item", "faction", "job", "appointment")
"""Kinds a new entity may have. The pipeline admits a faction only when the player founds
one (D-059)."""
PLACE_SCALES = ("region", "location", "area")


@dataclass
class Entity:
    """Anything in the world: a character, NPC, place or item.

    ``attrs`` is free-form and owned by the ruleset (character sheet) or by the
    world (descriptions and place hierarchy).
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

    @property
    def scale(self) -> str | None:
        scale = self.attrs.get("scale")
        return scale if self.kind == "place" and scale in PLACE_SCALES else None

    @property
    def place_description(self) -> str | None:
        description = self.attrs.get("description")
        if self.kind == "place" and isinstance(description, str):
            return description.strip() or None
        return None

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
    has_map: bool = False
    clock: int = 0
    """Game time in the ruleset's smallest clock unit (D-039)."""
    fight: JSON | None = None
    """The fight in progress, or ``None``. Its shape belongs to the ruleset (D-035)."""
    party: list[str] = field(default_factory=list)
    """Ids of the player characters the player plays, in order; empty for a lone character
    (D-035). Set at the start; a new or taken-over character replaces the dead (issue #406)."""
    campaign: JSON | None = None
    """What code keeps of a prepared campaign from a setting pack, such as which rumors the
    party has heard (D-127). Hidden from the player and the narrator."""

    def __post_init__(self) -> None:
        for key, ent in self.entities.items():
            if key != ent.id:
                raise ValueError(f"entity stored under {key!r} has id {ent.id!r}")
        if self.turn < 0:
            raise ValueError("turn must be >= 0")
        if self.clock < 0:
            raise ValueError("clock must be >= 0")
        for pc in self.party:
            if pc not in self.entities:
                raise ValueError(f"party member {pc!r} is not an entity")
        if len(set(self.party)) != len(self.party):
            raise ValueError("party lists a character twice")

    def pcs(self, default: str) -> list[str]:
        """The player characters: the party, or just ``default`` when there is none."""
        return list(self.party) or [default]

    def alone(self, pc: str) -> bool:
        """Whether ``pc`` has no other player character in the scene (D-035 solo rules)."""
        return not any(o != pc and o in self.scene.present for o in self.party)

    def add(self, entity: Entity) -> None:
        if entity.id in self.entities:
            raise ValueError(f"entity {entity.id!r} already exists")
        self.entities[entity.id] = entity

    def beyond_map(self) -> bool:
        """Whether the scene is at a place beyond the setting's map, where the map does not
        help (D-141). Code marks every place inside one beyond as beyond too."""
        here = self.entities.get(self.scene.location or "")
        return here is not None and here.attrs.get("beyond") is True

    def place_chain(self, entity_id: str | None) -> tuple[Entity, ...]:
        """A place and its ancestors, from the most specific to the broadest."""
        chain: list[Entity] = []
        seen: set[str] = set()
        while isinstance(entity_id, str) and entity_id not in seen:
            entity = self.entities.get(entity_id)
            if entity is None or entity.kind != "place":
                break
            chain.append(entity)
            seen.add(entity_id)
            if entity.scale is None:
                break
            entity_id = entity.attrs.get("inside")
        return tuple(chain)

    def places_inside(self, entity_id: str) -> tuple[Entity, ...]:
        return tuple(
            entity
            for entity in self.entities.values()
            if entity.kind == "place" and entity.attrs.get("inside") == entity_id
        )

    def to_json(self) -> JSON:
        return {
            "turn": self.turn,
            **({"has_map": True} if self.has_map and not self.beyond_map() else {}),
            **({"clock": self.clock} if self.clock else {}),
            **({"party": list(self.party)} if self.party else {}),
            **({"fight": copy.deepcopy(self.fight)} if self.fight else {}),
            **({"campaign": copy.deepcopy(self.campaign)} if self.campaign else {}),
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
            has_map=data.get("has_map", False),
            clock=int(data.get("clock", 0)),
            party=list(data.get("party", [])),
            fight=copy.deepcopy(data["fight"]) if data.get("fight") else None,
            campaign=copy.deepcopy(data["campaign"]) if data.get("campaign") else None,
        )

    def copy(self) -> GameState:
        return copy.deepcopy(self)
