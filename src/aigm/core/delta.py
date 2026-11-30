"""Apply a :class:`~aigm.ruleset.StateDelta` to a :class:`GameState`.

Deltas are the only way state changes (golden rule 4). ``apply_delta`` is pure:
it returns a new state and never mutates its input. It checks structure only;
whether a change is *allowed* is the ruleset's job (``validate_delta``), which the
pipeline calls first.

Operations (``path`` is a dotted path into the entity's attributes; ``""`` means
the whole entity):

``create``
    ``path == ""``: create entity ``target`` from ``value`` (a dict; an optional
    ``"kind"`` key sets its kind). Otherwise create the attribute at ``path``,
    making intermediate dicts. Fails if it already exists.
``set``
    ``path == ""``: replace all attributes with ``value`` (kind is kept unless
    ``value`` has ``"kind"``). Otherwise set the attribute, making intermediate
    dicts.
``add``
    Numbers are incremented by ``value``; lists get ``value`` appended; a
    missing attribute is created with ``value``. Not valid on ``""``.
``remove``
    ``path == ""``: remove the entity (and drop it from the scene). On a list
    with a non-``None`` ``value``: remove that element. Otherwise delete the
    attribute.
"""

from __future__ import annotations

import copy
from typing import Any

from aigm.core.state import KIND_KEY, Entity, GameState
from aigm.ruleset import JSON, StateDelta

OPS = ("set", "add", "remove", "create")


class DeltaError(ValueError):
    """A delta that cannot be applied to the given state."""


def apply_delta(state: GameState, delta: StateDelta) -> GameState:
    if delta.op not in OPS:
        raise DeltaError(f"unknown op {delta.op!r}")
    new = state.copy()
    if delta.path == "":
        _apply_whole(new, delta)
    else:
        if delta.target not in new.entities:
            raise DeltaError(f"no entity {delta.target!r}")
        parts = _split(delta.path)
        _apply_attr(new.entities[delta.target].attrs, parts, delta)
    return new


def apply_deltas(state: GameState, deltas: list[StateDelta]) -> GameState:
    for d in deltas:
        state = apply_delta(state, d)
    return state


def _split(path: str) -> list[str]:
    parts = path.split(".")
    if any(p == "" for p in parts):
        raise DeltaError(f"malformed path {path!r}")
    if parts[0] == KIND_KEY:
        raise DeltaError(f"{KIND_KEY!r} is reserved; change it with a whole-entity set")
    return parts


def _entity_from_value(entity_id: str, value: Any, kind: str | None = None) -> Entity:
    if not isinstance(value, dict):
        raise DeltaError("whole-entity value must be a dict")
    try:
        ent = Entity.from_json(entity_id, value)
    except ValueError as exc:
        raise DeltaError(str(exc)) from exc
    if kind is not None and KIND_KEY not in value:
        ent.kind = kind
    return ent


def _apply_whole(state: GameState, delta: StateDelta) -> None:
    eid = delta.target
    exists = eid in state.entities
    if delta.op == "create":
        if exists:
            raise DeltaError(f"entity {eid!r} already exists")
        state.entities[eid] = _entity_from_value(eid, delta.value)
    elif delta.op == "set":
        if not exists:
            raise DeltaError(f"no entity {eid!r}")
        state.entities[eid] = _entity_from_value(eid, delta.value, state.entities[eid].kind)
    elif delta.op == "remove":
        if not exists:
            raise DeltaError(f"no entity {eid!r}")
        del state.entities[eid]
        state.scene.present = [p for p in state.scene.present if p != eid]
    else:
        raise DeltaError(f"op {delta.op!r} needs a path")


def _parent(attrs: JSON, parts: list[str], make: bool) -> JSON:
    node = attrs
    for part in parts[:-1]:
        if part not in node:
            if not make:
                raise DeltaError(f"missing path segment {part!r}")
            node[part] = {}
        node = node[part]
        if not isinstance(node, dict):
            raise DeltaError(f"path segment {part!r} is not an object")
    return node


def _apply_attr(attrs: JSON, parts: list[str], delta: StateDelta) -> None:
    key = parts[-1]
    op, value = delta.op, delta.value
    if op == "remove":
        parent = _parent(attrs, parts, make=False)
        if key not in parent:
            raise DeltaError(f"no attribute {delta.path!r}")
        current = parent[key]
        if isinstance(current, list) and value is not None:
            if value not in current:
                raise DeltaError(f"{value!r} not in {delta.path!r}")
            current.remove(value)
        else:
            del parent[key]
        return

    # Never share mutable data with the delta or the state it came from.
    value = copy.deepcopy(value)
    parent = _parent(attrs, parts, make=True)
    if op == "create":
        if key in parent:
            raise DeltaError(f"attribute {delta.path!r} already exists")
        parent[key] = value
    elif op == "set":
        parent[key] = value
    elif op == "add":
        if key not in parent:
            parent[key] = value
            return
        current = parent[key]
        if isinstance(current, list):
            current.append(value)
        elif _is_number(current) and _is_number(value):
            parent[key] = current + value
        else:
            raise DeltaError(f"cannot add {value!r} to {delta.path!r} ({current!r})")


def _is_number(x: Any) -> bool:
    return isinstance(x, int | float) and not isinstance(x, bool)
