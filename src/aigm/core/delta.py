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
    ``value`` has ``"kind"``; a changed kind must be allowed). Otherwise set the
    attribute, making intermediate dicts.
``add``
    Numbers are incremented by ``value``; lists get ``value`` appended; a
    missing attribute is created with ``value``. Not valid on ``""``.
``remove``
    ``path == ""``: remove the entity (and drop it from the scene). On a list
    with a non-``None`` ``value``: remove that element. Otherwise delete the
    attribute.

A value may nest lists and dicts at most :data:`MAX_VALUE_DEPTH` deep. A new
entity's ID must match :data:`ENTITY_ID`, and text in an entity delta is at most
:data:`MAX_TEXT` characters (D-050). Recorded deltas and saved state are not
rechecked, so older campaigns still load.

Scene deltas target the reserved ID :data:`SCENE_TARGET` (``"@scene"``); entity
IDs may not start with ``@``. See D-019.

``set`` ``location``
    Move the scene to place ``value`` (which must exist), or to nowhere with
    ``None``.
``add`` ``present``
    Character or item ``value`` (which must exist and not be present yet) joins
    the scene.
``remove`` ``present``
    Entity ``value`` (which must be present) leaves the scene. Its record stays.

The fight has the reserved ID :data:`FIGHT_TARGET` (``"@fight"``). Its only delta is
``set`` with path ``""`` and a dict (the ruleset's own shape) or ``None`` for no fight.

The game clock has the reserved ID :data:`CLOCK_TARGET` (``"@clock"``). Its only
delta is ``add`` with path ``""`` and a positive whole ``value``, counted in the
ruleset's smallest clock unit. Only a ruleset moves the clock (D-039).

A prepared campaign's record has the reserved ID :data:`CAMPAIGN_TARGET` (``"@campaign"``).
Its only delta is ``set`` with path ``""`` and a dict or ``None``. Only code writes it (D-127).

The party has the reserved ID :data:`PARTY_TARGET` (``"@party"``). Its only delta is ``set``
with path ``""`` and a non-empty list of existing character IDs. Only the session writes it,
when the player plays on after their characters die (D-055, issue #406).
"""

from __future__ import annotations

import copy
import re
from typing import Any

from aigm.core.state import ENTITY_KINDS, KIND_KEY, PLACE_SCALES, Entity, GameState
from aigm.ruleset import JSON, StateDelta

OPS = ("set", "add", "remove", "create")
SCENE_TARGET = "@scene"
"""Reserved delta target for the scene's location and who is present."""
CLOCK_TARGET = "@clock"
"""Reserved delta target for the game clock (D-039)."""
FIGHT_TARGET = "@fight"
"""Reserved delta target for the fight in progress (D-035). Only a ruleset writes it."""
PARTY_TARGET = "@party"
"""Reserved delta target for the player characters (issue #406). Only the session writes it."""
CAMPAIGN_TARGET = "@campaign"
"""Reserved delta target for a prepared campaign's record (D-127). Only code writes it."""
RESERVED_PREFIX = "@"
MAX_VALUE_DEPTH = 20
"""How deeply a delta's value may nest lists and dicts. Deeper values crash copying."""
ENTITY_ID = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}")
"""A new entity's ID: short, lowercase, no spaces or line breaks (D-050)."""
MAX_TEXT = 2000
"""The longest text an entity value or attribute name may hold, in characters (D-050)."""


class DeltaError(ValueError):
    """A delta that cannot be applied to the given state."""


class PlaceLinkError(DeltaError):
    """An invalid `inside` link that extraction may omit and retry."""


def check_value_depth(value: Any) -> None:
    """Reject a value nested deeper than :data:`MAX_VALUE_DEPTH`, without recursing."""
    stack = [(value, 1)]
    while stack:
        node, depth = stack.pop()
        if isinstance(node, dict | list):
            if depth > MAX_VALUE_DEPTH:
                raise DeltaError(f"value is nested deeper than {MAX_VALUE_DEPTH} levels")
            children = node.values() if isinstance(node, dict) else node
            stack.extend((child, depth + 1) for child in children)


def _check_text(delta: StateDelta) -> None:
    """Reject over-long text anywhere in an entity delta's path or value (D-050)."""
    stack: list[Any] = [delta.path, delta.value]
    while stack:
        node = stack.pop()
        if isinstance(node, str) and len(node) > MAX_TEXT:
            raise DeltaError(f"text longer than {MAX_TEXT} characters")
        if isinstance(node, dict):
            stack.extend(node.keys())
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)


NOT_PRESENT_KINDS = ("place", "faction", "job", "appointment")
"""Kinds that are never present in a scene: only people and things are (#320)."""


def _check_scene_kind(state: GameState, delta: StateDelta) -> None:
    """A new location must be a place, a new arrival a character or item (#320).

    Recorded deltas skip this, so older saves still load.
    """
    entity = state.entities.get(delta.value) if isinstance(delta.value, str) else None
    if entity is None:
        return  # the scene delta itself reports a missing or malformed ID
    if (delta.op, delta.path) == ("set", "location") and entity.kind != "place":
        raise DeltaError(f"the location must be a place, {delta.value!r} is a {entity.kind}")
    if (delta.op, delta.path) == ("add", "present") and entity.kind in NOT_PRESENT_KINDS:
        raise DeltaError(
            f"only a character or item can be present, {delta.value!r} is a {entity.kind}"
        )


def apply_delta(state: GameState, delta: StateDelta) -> GameState:
    check_value_depth(delta.value)
    if delta.target == SCENE_TARGET:
        _check_scene_kind(state, delta)
    if delta.target in (SCENE_TARGET, CLOCK_TARGET, FIGHT_TARGET, PARTY_TARGET, CAMPAIGN_TARGET):
        return apply_recorded_delta(state, delta)
    _check_text(delta)
    if (delta.op, delta.path) == ("create", "") and delta.target not in state.entities:
        if not delta.target.startswith(RESERVED_PREFIX) and not ENTITY_ID.fullmatch(delta.target):
            raise DeltaError(
                f"entity ID {delta.target[:80]!r} must be 1-64 lowercase letters, digits, _ or -"
            )
    new = apply_recorded_delta(state, delta)

    entity = new.entities.get(delta.target)
    before = state.entities.get(delta.target)
    if new.has_map and entity is not None and entity.scale == "region" and not beyond(entity):
        if before is None or before.scale != "region":
            raise DeltaError("a mapped setting cannot add a region, except beyond the map")
    if delta.op == "create" and not delta.path:
        assert entity is not None
        if entity.kind not in ENTITY_KINDS:
            raise DeltaError(f"entity kind {entity.kind!r} is not allowed")
        if entity.kind == "place":
            _fill_place(new, entity)
            validate_place(new, entity)
            description = entity.place_description
            if description is None:
                entity.attrs.pop("description", None)
            else:
                words = description.split()
                entity.attrs["description"] = (
                    " ".join(words[:60]) if len(words) > 60 else description
                )
    else:
        assert before is not None
        if entity is not None and entity.kind != before.kind and entity.kind not in ENTITY_KINDS:
            raise DeltaError(f"entity kind {entity.kind!r} is not allowed")
        if entity is not None and entity.kind == before.kind == "place":
            description = entity.attrs.get("description")
            if description != before.attrs.get("description"):
                # Rewritten only after a lasting change, within its limit (D-086).
                if not isinstance(description, str) or not 0 < len(description.split()) <= 60:
                    raise DeltaError("a place's description is a text of at most 60 words")
        if _place_fields(before) != _place_fields(entity):
            if entity is not None and entity.kind == "place":
                validate_place(new, entity)
            for child in new.places_inside(delta.target):
                validate_place(new, child)
    return new


def apply_recorded_delta(state: GameState, delta: StateDelta) -> GameState:
    """Apply a committed delta as recorded, without the checks it passed when it was made."""
    new = state.copy()
    apply_recorded_in_place(new, delta)
    return new


def apply_recorded_in_place(new: GameState, delta: StateDelta) -> None:
    """:func:`apply_recorded_delta` on ``new`` itself, for a replay that owns its copy
    (issue #322). A failed delta may leave ``new`` half changed."""
    if delta.op not in OPS:
        raise DeltaError(f"unknown op {delta.op!r}")
    if delta.target == SCENE_TARGET:
        _apply_scene(new, delta)
    elif delta.target == FIGHT_TARGET:
        if (delta.op, delta.path) != ("set", "") or not (
            delta.value is None or isinstance(delta.value, dict)
        ):
            raise DeltaError("the fight is set whole, to a dict or to nothing")
        new.fight = copy.deepcopy(delta.value) or None
    elif delta.target == CAMPAIGN_TARGET:
        if (delta.op, delta.path) != ("set", "") or not (
            delta.value is None or isinstance(delta.value, dict)
        ):
            raise DeltaError("the campaign record is set whole, to a dict or to nothing")
        new.campaign = copy.deepcopy(delta.value) or None
    elif delta.target == CLOCK_TARGET:
        if (delta.op, delta.path) != ("add", "") or type(delta.value) is not int or delta.value < 1:
            raise DeltaError("the clock only moves forward by a whole number")
        new.clock += delta.value
    elif delta.target == PARTY_TARGET:
        party = delta.value
        if (
            (delta.op, delta.path) != ("set", "")
            or not isinstance(party, list)
            or not party
            or len(set(party)) != len(party)
            or any(
                not isinstance(p, str)
                or p not in new.entities
                or new.entities[p].kind != "character"
                for p in party
            )
        ):
            raise DeltaError("the party is set whole, to a list of different characters")
        new.party = list(party)
    elif delta.path == "":
        _apply_whole(new, delta)
    else:
        if delta.target not in new.entities:
            raise DeltaError(f"no entity {delta.target!r}")
        parts = _split(delta.path)
        _apply_attr(new.entities[delta.target].attrs, parts, delta)


def _place_fields(entity: Entity | None) -> JSON | None:
    if entity is None or entity.kind != "place":
        return None
    return {key: entity.attrs[key] for key in ("scale", "inside", "beyond") if key in entity.attrs}


def beyond(place: Entity) -> bool:
    """Whether a place lies beyond the setting's map (D-141)."""
    return place.attrs.get("beyond") is True


def _fill_place(state: GameState, place: Entity) -> None:
    attrs = place.attrs
    if "inside" not in attrs:
        # Without a scale, use the nearest place that can supply one.
        scale = place.scale if "scale" in attrs else "area"
        larger = PLACE_SCALES[: PLACE_SCALES.index(scale)] if scale is not None else ()
        for previous in state.place_chain(state.scene.location):
            if beyond(place) and not beyond(previous):
                break  # never linked into the lands on the map (D-141)
            if previous.id != place.id and previous.scale in larger:
                attrs["inside"] = previous.id
                break
    inside = attrs.get("inside")
    parent = state.entities.get(inside) if isinstance(inside, str) else None
    if parent is not None and beyond(parent):
        attrs["beyond"] = True  # a place inside one beyond the map is beyond it too
    elif parent is None and "beyond" not in attrs and state.beyond_map():
        attrs["beyond"] = True  # made beyond the map, unless said to be back on it
    if "scale" not in attrs:
        parent_scale = parent.scale if parent is not None else None
        if parent_scale == "area":
            raise DeltaError("an area cannot contain new places")
        attrs["scale"] = (
            PLACE_SCALES[PLACE_SCALES.index(parent_scale) + 1]
            if parent_scale is not None
            else "location"
        )


def validate_place(state: GameState, place: Entity) -> None:
    """Validate a place's scale and parent against the available places."""
    scale = place.scale
    if scale is None:
        raise DeltaError(f"invalid place scale {place.attrs.get('scale')!r}")
    if not isinstance(place.attrs.get("beyond", False), bool):
        raise DeltaError("beyond is true or false")
    if "inside" not in place.attrs:
        return
    inside = place.attrs["inside"]
    parent = state.entities.get(inside) if isinstance(inside, str) else None
    if parent is None or parent.kind != "place":
        raise PlaceLinkError(f"inside must reference an existing place, got {inside!r}")
    if beyond(place) != beyond(parent):
        raise PlaceLinkError("a place beyond the map and one on it can't be inside each other")
    if place.id in {ancestor.id for ancestor in state.place_chain(parent.id)}:
        raise PlaceLinkError(f"inside would form a loop for {place.id!r}")
    if parent.scale == scale == "area":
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
        if value is not None and not isinstance(value, str):
            raise DeltaError("the location must be an entity ID or None")
        if value is not None and value not in state.entities:
            raise DeltaError(f"no entity {value!r} for the location")
        if scene.location is not None and value is not None and value != scene.location:
            scene.came_from = scene.location  # the way back (D-192)
        scene.location = value
    elif (op, path) in (("add", "present"), ("remove", "present")) and not isinstance(value, str):
        raise DeltaError(f"{op} present needs an entity ID")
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
