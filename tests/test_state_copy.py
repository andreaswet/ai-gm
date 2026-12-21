"""Checked deltas no longer copy the whole state twice with ``copy.deepcopy`` (issue #806):
copies stay full and independent, validation reads a shared view, and results are unchanged."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import DeltaError, GameState
from aigm.core.state import copy_json
from aigm.pipeline.apply import _apply_checked
from aigm.ruleset import StateDelta

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"


def _world(npcs: int = 3) -> GameState:
    entities: dict[str, object] = {
        "town": {"kind": "place", "name": "Town", "scale": "location"},
        "inn": {"kind": "place", "name": "Inn", "scale": "area", "inside": "town"},
        "player": {"kind": "character", "name": "Wren", "hp": 10, "skills": {"Blades": 12}},
    }
    for i in range(npcs):
        entities[f"npc{i}"] = {
            "kind": "character",
            "name": f"Npc {i}",
            "notes": ["met at the inn", {"deep": [1, 2.5, None, True]}],
        }
    return GameState.from_json(
        {
            "turn": 4,
            "clock": 9,
            "has_map": True,
            "party": ["player"],
            "fight": {"round": 1, "order": ["player", "npc0"]},
            "campaign": {"heard": ["rumor"]},
            "scene": {"location": "inn", "present": ["player", "npc0"], "summary": "Dusk."},
            "entities": entities,
        }
    )


def test_copy_json_matches_deepcopy_and_shares_nothing() -> None:
    value = {"a": [1, {"b": "c", "d": [None, 2.5, True]}], "e": (1, [2])}
    copied = copy_json(value)
    assert copied == copy.deepcopy(value)
    assert copied["a"] is not value["a"] and copied["a"][1] is not value["a"][1]
    assert copied["e"][1] is not value["e"][1]  # anything else still deep-copied


def test_state_copy_is_equal_and_independent() -> None:
    state = _world()
    twin = state.copy()
    assert twin == state and twin.to_json() == state.to_json()
    twin.entities["npc0"].attrs["notes"][1]["deep"].append("x")
    twin.scene.present.append("npc1")
    twin.party.append("npc1")
    assert twin.fight is not None and twin.campaign is not None
    twin.fight["order"].append("npc1")
    twin.campaign["heard"].append("more")
    assert state == _world()


def test_view_reads_like_to_json() -> None:
    state = _world()
    assert state.view() == state.to_json()
    assert state.view()["entities"]["player"]["skills"] is state.entities["player"].attrs["skills"]


@pytest.mark.parametrize("ruleset_id", ["d20", "simple_d6", "d20_dr"])
def test_checked_deltas_leave_the_old_state_alone(ruleset_id: str) -> None:
    packs = {"d20": SAMPLE, "d20_dr": SAMPLE.parent / "d20_dr-sample"}
    rs = registry.load(ruleset_id, packs.get(ruleset_id))
    state = _world()
    before = state.to_json()
    deltas = [
        StateDelta("set", "player", "hp", 7),
        StateDelta("set", "npc0", "notes", ["new"]),
        StateDelta("create", "cellar", "", {"kind": "place", "name": "Cellar", "inside": "inn"}),
    ]
    new = state
    for delta in deltas:
        try:
            new = _apply_checked(rs, new, delta)
        except DeltaError:
            continue
    assert state.to_json() == before
    assert new.entities["player"].attrs["hp"] == 7
    assert new.entities["npc0"].attrs["notes"] == ["new"]


def test_a_rejected_delta_still_raises_with_the_view() -> None:
    rs = registry.load("d20", SAMPLE)
    with pytest.raises(DeltaError):
        _apply_checked(rs, _world(), StateDelta("set", "player", "hp", -1))
