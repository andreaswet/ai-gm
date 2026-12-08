"""The extract step: checking the extractor's proposals and scene report, and applying them."""

from __future__ import annotations

import json
import logging
from collections.abc import Collection, Iterator
from dataclasses import dataclass, replace
from typing import Any

from aigm.core import SCENE_TARGET, DeltaError, GameState, Scene
from aigm.core.delta import PlaceLinkError
from aigm.core.events import delta_to_json
from aigm.pipeline.apply import _apply_checked, _is_place_create
from aigm.ruleset import JSON, Ruleset, StateDelta

log = logging.getLogger("aigm.pipeline.turn")  # one logger for the whole turn, as before

# Extractor output: proposed new facts only. See D-008 for why only "create".
# Scene changes come separately, as a "scene" report the pipeline turns into
# validated scene deltas. See D-019 and D-021: ``came_along`` is required so
# the model decides who comes along on every turn.
EXTRACTOR_OPS = ("create",)
EXTRACTOR_SCHEMA: JSON = {
    "type": "object",
    "required": ["deltas", "scene"],
    "properties": {
        "scene": {
            "type": "object",
            "required": ["came_along"],
            "properties": {
                "location": {"type": "string"},
                "came_along": {"type": "array", "items": {"type": "string"}},
                "arrived": {"type": "array", "items": {"type": "string"}},
                "left": {"type": "array", "items": {"type": "string"}},
            },
        },
        "deltas": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["op", "target", "path", "value"],
                "properties": {
                    "op": {"enum": list(EXTRACTOR_OPS)},
                    "target": {"type": "string"},
                    "path": {"type": "string"},
                    "value": {},
                },
            },
        },
    },
}


@dataclass(frozen=True)
class DroppedDelta:
    """An extractor proposal that was not applied, and why."""

    proposal: Any
    reason: str


_NOT_JSON = object()


def _extractor_output(text: str, dropped: list[DroppedDelta]) -> Any:
    try:
        return json.loads(text)
    except (json.JSONDecodeError, RecursionError):  # too deeply nested to parse
        log.warning("extractor output is not JSON; no facts extracted: %r", text)
        dropped.append(DroppedDelta(text, "extractor output is not JSON"))
        return _NOT_JSON


def _proposals(data: Any, dropped: list[DroppedDelta]) -> list[Any]:
    if data is _NOT_JSON:
        return []  # already reported
    if not isinstance(data, dict) or not isinstance(data.get("deltas"), list):
        log.warning("extractor output has no deltas list: %r", data)
        dropped.append(DroppedDelta(data, "extractor output has no deltas list"))
        return []
    return data["deltas"]


def _parse_delta(proposal: Any) -> tuple[StateDelta | None, str | None]:
    if not isinstance(proposal, dict):
        return None, "not an object"
    op, target, path = proposal.get("op"), proposal.get("target"), proposal.get("path", "")
    if op not in EXTRACTOR_OPS:
        return None, f"op {op!r} not allowed for the extractor"
    if not isinstance(target, str) or not target or not isinstance(path, str):
        return None, "target and path must be strings"
    return StateDelta(op, target, path, proposal.get("value")), None


def _parents_first(
    parsed: list[tuple[Any, StateDelta | None, str | None]], state: GameState
) -> Iterator[tuple[Any, StateDelta | None, str | None]]:
    """Pull proposed parents ahead of their children and preserve other proposal order."""
    creates: dict[str, int] = {}
    for index, (_, delta, _) in enumerate(parsed):
        if delta is not None and _is_place_create(delta) and delta.target not in state.entities:
            creates.setdefault(delta.target, index)
    remaining = set(range(len(parsed)))
    for start in range(len(parsed)):
        chain = []
        seen = set()
        index = start
        while index in remaining and index not in seen:
            chain.append(index)
            seen.add(index)
            _, delta, _ = parsed[index]
            parent = (
                delta.value.get("inside") if delta is not None and _is_place_create(delta) else None
            )
            if not isinstance(parent, str) or parent not in creates:
                break
            index = creates[parent]
        # A cycle leaves a link to a parent that hasn't been created. Core rejects
        # that link, so extraction can retry the place with the normal defaults.
        for index in reversed(chain):
            remaining.remove(index)
            yield parsed[index]


MISSING_CAME_ALONG = "scene 'came_along' missing or invalid on a move"


@dataclass(frozen=True)
class SceneReport:
    """The extractor's checked ``scene`` object. See D-019 and D-021."""

    raw: Any
    location: str | None
    arrived: list[str]
    left: list[str]
    came_along: list[str] | None
    """Present characters who move with the player; ``None`` if missing or invalid."""


def _scene_report(report: Any, dropped: list[DroppedDelta]) -> SceneReport | None:
    """Check the shape of the extractor's ``scene`` object. See D-019 and D-021.

    A missing or invalid ``came_along`` becomes ``None``; the caller reports it
    only when the player moved, since it changes nothing otherwise.
    """
    if report is None:
        return None
    if not isinstance(report, dict):
        dropped.append(DroppedDelta(report, "scene report is not an object"))
        return None
    location = report.get("location") or None
    if location is not None and not isinstance(location, str):
        dropped.append(DroppedDelta(report, "scene 'location' is not an ID"))
        location = None
    lists: list[list[str]] = []
    for key in ("arrived", "left"):
        value = report.get(key) or []
        if not _is_id_list(value):
            dropped.append(DroppedDelta(report, f"scene {key!r} is not a list of IDs"))
            value = []
        lists.append(list(dict.fromkeys(v for v in value if v)))
    came_along = report.get("came_along")
    came = list(dict.fromkeys(v for v in came_along if v)) if _is_id_list(came_along) else None
    return SceneReport(report, location, lists[0], lists[1], came)


def _is_id_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def _presence_deltas(
    before: Scene, now: Scene, report: SceneReport, pcs: Collection[str]
) -> list[StateDelta]:
    """Who joins and leaves the scene, given the scene ``now`` (after any move).

    People stay until they leave (``left``) or the location changes. A move
    keeps the player, those in ``came_along`` and anyone present who is also
    listed in ``arrived``; everyone else is left behind. If ``came_along`` is
    missing or invalid, only ``arrived`` counts, as in D-019. The player never
    arrives or leaves, and neither does any other player character. IDs that aren't
    entities are rejected when the delta is applied. See D-019 and D-021.
    """
    arrived, left = report.arrived, report.left
    moved = now.location != before.location
    coming = set(arrived) | set(report.came_along or [])
    present = list(now.present)
    deltas: list[StateDelta] = []
    for eid in now.present:
        if eid in pcs:
            continue
        if eid in left or (moved and eid not in coming):
            deltas.append(StateDelta("remove", SCENE_TARGET, "present", eid))
            present.remove(eid)
    for eid in arrived:
        if eid not in present and eid not in left and eid != now.location and eid not in pcs:
            deltas.append(StateDelta("add", SCENE_TARGET, "present", eid))
            present.append(eid)
    return deltas


def _apply_extracted(
    ruleset: Ruleset, state: GameState, delta: StateDelta, dropped: list[DroppedDelta]
) -> tuple[GameState, StateDelta]:
    try:
        return _apply_checked(ruleset, state, delta), delta
    except PlaceLinkError as exc:
        if not _is_place_create(delta) or "inside" not in delta.value:
            raise
        # Keep the new place and apply the usual defaults without the bad link.
        value = dict(delta.value)
        link = StateDelta("create", delta.target, "inside", value.pop("inside"))
        log.warning("turn %d: dropped extracted place link %r: %s", state.turn, link, exc)
        dropped.append(DroppedDelta(delta_to_json(link), str(exc)))
        repaired = replace(delta, value=value)
        return _apply_checked(ruleset, state, repaired), repaired


def _apply_scene(
    ruleset: Ruleset,
    state: GameState,
    deltas: list[StateDelta],
    turn: int,
    extracted: list[StateDelta],
    dropped: list[DroppedDelta],
) -> GameState:
    """Apply scene deltas one by one; keep those that pass, drop and log the rest."""
    for delta in deltas:
        try:
            state = _apply_checked(ruleset, state, delta)
        except DeltaError as exc:
            log.warning("turn %d: dropped scene change %r: %s", turn, delta, exc)
            dropped.append(DroppedDelta(delta_to_json(delta), str(exc)))
        else:
            extracted.append(delta)
    return state
