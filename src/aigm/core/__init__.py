"""core — ruleset-agnostic game state. See docs/design/01-architecture.md."""

from aigm.core.delta import DeltaError, apply_delta, apply_deltas
from aigm.core.events import Event, LLMCall, NarratorInput, estimate_tokens
from aigm.core.state import Entity, GameState, Scene

__all__ = [
    "DeltaError",
    "Entity",
    "Event",
    "GameState",
    "LLMCall",
    "NarratorInput",
    "Scene",
    "apply_delta",
    "apply_deltas",
    "estimate_tokens",
]
