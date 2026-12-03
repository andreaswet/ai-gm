"""Apply a :class:`~aigm.ruleset.StateDelta` to a :class:`GameState`.

Deltas are the only way state changes (golden rule 4). ``apply_delta`` is pure:
it returns a new state and never mutates its input. It checks structure and
shared world rules. The pipeline also checks the ruleset's ``validate_delta``.

Operations (``path`` is a dotted path into the entity's attributes; ``""`` means
the whole entity):

``create``
    ``path == ""``: create entity ``target`` from ``value`` (a dict with an allowed
    ``"kind"``). Otherwise create the attribute at ``path``,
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

Scene deltas target the reserved ID :data:`SCENE_TARGET` (``"@scene"``); entity
IDs may not start with ``@``. See D-019.

``set`` ``location``
    Move the scene to entity ``value`` (which must exist), or to nowhere with
    ``None``.
``add`` ``present``
    Entity ``value`` (which must exist and not be present yet) joins the scene.
``remove`` ``present``
    Entity ``value`` (which must be present) leaves the scene. Its record stays.
"""

from __future__ import annotations

import copy
from typing import Any

from aigm.core.state import ENTITY_KINDS, KIND_KEY, PLACE_SCALES, Entity, GameState
from aigm.ruleset import JSON, StateDelta

OPS = ("set", "add", "remove", "create")
SCENE_TARGET = "@scene"
"""Reserved delta target for the scene's location and who is present."""
RESERVED_PREFIX = "@"


class DeltaError(ValueError):
    """A delta that cannot be applied to the given state."""


class PlaceLinkError(DeltaError):
    """An invalid `inside` link that extraction may omit and retry."""


def apply_delta(state: GameState, delta: StateDelta) -> GameState:
    new = apply_recorded_delta(state, delta)
    if delta.target == SCENE_TARGET:
        return new

    entity = new.entities.get(delta.target)
    if delta.op == "create" and not delta.path:
        assert entity is not None
        if entity.kind not in ENTITY_KINDS:
            raise DeltaError(f"entity kind {entity.kind!r} is not allowed")
        if entity.kind == "place":
            _fill_place(new, entity)
            _validate_place(new, entity)
            description = entity.place_description
            if description is None:
                entity.attrs.pop("description", None)
            else:
                words = description.split()
                entity.attrs["description"] = (
                    " ".join(words[:60]) if len(words) > 60 else description
                )
    else:
        before = state.entities[delta.target]
        if entity is not None and entity.kind == before.kind == "place":
            if before.attrs.get("description") != entity.attrs.get("description"):
                raise DeltaError("a place's description cannot change")
        if _place_fields(before) != _place_fields(entity):
            if entity is not None and entity.kind == "place":
                _validate_place(new, entity, previous=before)
            for child in new.places_inside(delta.target):
                _validate_place(new, child, previous=state.entities[child.id])
    return new


def apply_recorded_delta(state: GameState, delta: StateDelta) -> GameState:
    """Apply a committed delta as recorded, including deltas from older campaigns."""
    if delta.op not in OPS:
        raise DeltaError(f"unknown op {delta.op!r}")
    new = state.copy()
    if delta.target == SCENE_TARGET:
        _apply_scene(new, delta)
    elif delta.path == "":
        _apply_whole(new, delta)
    else:
        if delta.target not in new.entities:
            raise DeltaError(f"no entity {delta.target!r}")
        parts = _split(delta.path)
        _apply_attr(new.entities[delta.target].attrs, parts, delta)
    return new


def _place_fields(entity: Entity | None) -> JSON | None:
    if entity is None or entity.kind != "place":
        return None
    return {key: entity.attrs[key] for key in ("scale", "inside") if key in entity.attrs}


def _fill_place(state: GameState, place: Entity) -> None:
    attrs = place.attrs
    if "inside" not in attrs:
        # Without a scale, use the nearest place that can supply one.
        scale = place.scale if "scale" in attrs else "area"
        larger = PLACE_SCALES[: PLACE_SCALES.index(scale)] if scale is not None else ()
        for previous in state.place_chain(state.scene.location):
            if previous.id != place.id and previous.scale in larger:
                attrs["inside"] = previous.id
                break
    if "scale" not in attrs:
        inside = attrs.get("inside")
        parent = state.entities.get(inside) if isinstance(inside, str) else None
        parent_scale = parent.scale if parent is not None else None
        if parent_scale == "area":
            raise DeltaError("an area cannot contain new places")
        attrs["scale"] = (
            PLACE_SCALES[PLACE_SCALES.index(parent_scale) + 1]
            if parent_scale is not None
            else "location"
        )


def _validate_place(state: GameState, place: Entity, *, previous: Entity | None = None) -> None:
    raw_scale = place.attrs.get("scale")
    legacy_room = (
        raw_scale == "room"
        and previous is not None
        and previous.kind == "place"
        and previous.attrs.get("scale") == "room"
    )
    scale = place.scale
    if scale is None or (raw_scale == "room" and not legacy_room):
        raise DeltaError(f"invalid place scale {raw_scale!r}")
    if "inside" not in place.attrs:
        return
    inside = place.attrs["inside"]
    parent = state.entities.get(inside) if isinstance(inside, str) else None
    if parent is None or parent.kind != "place":
        raise PlaceLinkError(f"inside must reference an existing place, got {inside!r}")
    if place.id in {ancestor.id for ancestor in state.place_chain(parent.id)}:
        raise PlaceLinkError(f"inside would form a loop for {place.id!r}")
    if parent.scale == scale == "area":
        # A recorded room can keep its existing link to the area containing it.
        if (
            legacy_room
            and previous is not None
            and previous.attrs.get("inside") == inside
            and parent.attrs.get("scale") == "area"
        ):
            return
        # Reject the creation itself so extraction cannot retry without the parent.
        raise DeltaError("an area cannot contain another area")
    if parent.scale is None or PLACE_SCALES.index(parent.scale) >= PLACE_SCALES.index(scale):
        raise PlaceLinkError(
            f"inside must reference a place of strictly larger scale than {place.id!r}"
        )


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
        if eid.startswith(RESERVED_PREFIX):
            raise DeltaError(f"entity IDs starting with {RESERVED_PREFIX!r} are reserved")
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
        if state.scene.location == eid:
            state.scene.location = None
    else:
        raise DeltaError(f"op {delta.op!r} needs a path")


def _apply_scene(state: GameState, delta: StateDelta) -> None:
    scene, op, path, value = state.scene, delta.op, delta.path, delta.value
    if (op, path) == ("set", "location"):
        if value is not None and value not in state.entities:
            raise DeltaError(f"no entity {value!r} for the location")
        scene.location = value
    elif (op, path) == ("add", "present"):
        if value not in state.entities:
            raise DeltaError(f"no entity {value!r} to add to the scene")
        if value in scene.present:
            raise DeltaError(f"{value!r} is already present")
        scene.present.append(value)
    elif (op, path) == ("remove", "present"):
        if value not in scene.present:
            raise DeltaError(f"{value!r} is not present")
        scene.present.remove(value)
    else:
        raise DeltaError(f"scene delta {op!r} on {path!r} is not supported")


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
