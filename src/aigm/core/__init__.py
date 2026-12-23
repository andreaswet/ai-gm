"""core — ruleset-agnostic game state. See docs/design/01-architecture.md."""

from aigm.core.delta import (
    CAMPAIGN_TARGET,
    CLOCK_TARGET,
    FIGHT_TARGET,
    PARTY_TARGET,
    SCENE_TARGET,
    DeltaError,
    apply_delta,
    apply_deltas,
)
from aigm.core.events import Event, Leg, LLMCall, NarratorInput, estimate_tokens
from aigm.core.names import (
    LABEL_KEY,
    NAME_KEY,
    display_name,
    entity_label,
    entity_name,
    entity_title,
    initial,
)
from aigm.core.state import Entity, GameState, Scene

__all__ = [
    "CAMPAIGN_TARGET",
    "CLOCK_TARGET",
    "FIGHT_TARGET",
    "PARTY_TARGET",
    "SCENE_TARGET",
    "DeltaError",
    "Entity",
    "Event",
    "LABEL_KEY",
    "GameState",
    "LLMCall",
    "Leg",
    "NAME_KEY",
    "NarratorInput",
    "Scene",
    "apply_delta",
    "apply_deltas",
    "display_name",
    "entity_label",
    "entity_name",
    "entity_title",
    "estimate_tokens",
    "initial",
]
