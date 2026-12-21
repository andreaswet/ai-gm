"""Validate and apply one state delta, the only way a turn changes state (golden rule 4)."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from aigm.core import DeltaError, GameState, apply_delta
from aigm.core.delta import PlaceLinkError, check_value_depth
from aigm.core.state import KIND_KEY
from aigm.ruleset import Ruleset, StateDelta


def _apply_checked(ruleset: Ruleset, state: GameState, delta: StateDelta) -> GameState:
    """Validate then apply. Returns the new state or raises DeltaError.

    A whole-entity ``create``/``set`` is validated as a whole and then once
    per attribute in its value (nested ones by dotted path), each as its own
    delta with the same op, so rulesets that check attributes by path also see the
    ones inside a new or replaced entity.
    """
    check_value_depth(delta.value)  # before the ruleset or the attribute split recurse into it
    current = state.view()  # validation only reads; no copy per delta (issue #806)
    if not ruleset.validate_delta(delta, current):
        raise DeltaError("rejected by ruleset.validate_delta")
    for part in _attribute_deltas(delta):
        if not ruleset.validate_delta(part, current):
            raise DeltaError(f"attribute {part.path!r} rejected by ruleset.validate_delta")
    try:
        return apply_delta(state, delta)
    except PlaceLinkError:
        raise
    except DeltaError as exc:
        raise DeltaError(f"cannot apply: {exc}") from exc


def _attribute_deltas(delta: StateDelta) -> list[StateDelta]:
    """Split a whole-entity create/set into one delta per attribute path."""
    if delta.path != "" or delta.op not in ("create", "set") or not isinstance(delta.value, dict):
        return []
    parts: list[StateDelta] = []

    def walk(prefix: str, node: dict[Any, Any]) -> None:
        for key, value in node.items():
            path = f"{prefix}{key}"
            parts.append(StateDelta(delta.op, delta.target, path, value))
            if isinstance(value, dict):
                walk(f"{path}.", value)

    walk("", {k: v for k, v in delta.value.items() if k != KIND_KEY})
    return parts


def _committed_delta(state: GameState, delta: StateDelta) -> StateDelta:
    """Record the place as accepted by core so the log replays as written."""
    if _is_place_create(delta):
        return replace(delta, value=state.entities[delta.target].to_json())
    return delta


def _is_place_create(delta: StateDelta) -> bool:
    return (
        delta.op == "create"
        and not delta.path
        and isinstance(delta.value, dict)
        and delta.value.get(KIND_KEY) == "place"
    )
