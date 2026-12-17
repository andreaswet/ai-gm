"""Everyone the narration shows is put in the scene by code (issue #725, D-182)."""

from __future__ import annotations

import json
from pathlib import Path

from aigm.core import Entity, GameState, apply_delta
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline.extraction import shown_deltas
from aigm.pipeline.turn import Providers, TurnPipeline, TurnPrompts, TurnResult
from aigm.rulesets.simple_d6 import SimpleD6

USAGE = Usage(0, 0, 0.0)


def _state() -> GameState:
    state = GameState()
    state.add(Entity("pc", "character", {"name": "Richard"}))
    state.add(Entity("altar", "place", {"name": "Altar", "scale": "area"}))
    state.add(Entity("gorum", "character", {"name": "Gorum", "label": "a chained orc"}))
    state.add(Entity("ghost", "character", {"label": "a ghost", "dead": True}))
    state.scene.present = ["pc"]
    state.scene.location = "altar"
    state.party = ["pc"]
    return state


def _apply(state: GameState, rows: list[dict]) -> tuple[GameState, list]:
    deltas, bad = shown_deltas({"shown": rows}, state, ["pc"])
    for delta in deltas:
        state = apply_delta(state, delta)
    return state, bad


def test_a_group_of_unnamed_beings_becomes_that_many_characters() -> None:
    state, bad = _apply(_state(), [{"id": "robed_figure", "label": "a robed figure", "count": 4}])
    assert bad == []
    ids = ["robed_figure", "robed_figure_2", "robed_figure_3", "robed_figure_4"]
    assert state.scene.present == ["pc", *ids]
    assert {state.entities[e].attrs["label"] for e in ids} == {"a robed figure"}


def test_a_known_character_shown_joins_the_scene_once() -> None:
    rows = [{"id": "gorum", "label": "", "count": 1}] * 2
    state, bad = _apply(_state(), rows)
    assert state.scene.present == ["pc", "gorum"] and bad == []


def test_the_dead_the_player_and_bad_rows_stay_out() -> None:
    rows = [
        {"id": "ghost", "label": "a ghost", "count": 1},
        {"id": "pc", "label": "me", "count": 1},
        {"id": "altar", "label": "the altar", "count": 1},
        {"id": "Bad ID", "label": "x", "count": 1},
        {"id": "nameless", "label": "", "count": 1},
    ]
    state, bad = _apply(_state(), rows)
    assert state.scene.present == ["pc"]
    assert len(bad) == 3


def test_robed_figures_the_narration_shows_can_be_attacked_next_turn(tmp_path: Path) -> None:
    report = {
        "deltas": [],
        "scene": {
            "came_along": [],
            "shown": [{"id": "robed_figure", "label": "a robed figure", "count": 4}],
        },
    }
    attack = {
        "kind": "attack",
        "actor": "pc",
        "params": {"target": "robed_figure_3"},
        "foes": [{"id": "robed_figure_3", "danger": "weak"}],
    }
    providers = Providers(
        FakeProvider(
            [Completion('{"kind":"freeform"}', USAGE), Completion(json.dumps(attack), USAGE)]
            + [Completion('{"target":"pc"}', USAGE)] * 10
        ),
        FakeProvider([Completion("Four robed figures chant at the altar.", USAGE)] * 4),
        FakeProvider([Completion(json.dumps(report), USAGE), Completion('{"deltas":[]}', USAGE)]),
    )
    with MemoryStore(tmp_path / "t.sqlite") as store:
        pipeline = TurnPipeline(SimpleD6(), providers, store, TurnPrompts.load(), "pc")
        first = pipeline.start("I look at the altar", _state(), 1)
        assert isinstance(first, TurnResult)
        assert "robed_figure_4" in first.state.scene.present
        second = pipeline.start("I attack the third figure", first.state, 2)
    assert isinstance(second, TurnResult)
    assert second.intent_error is None
    assert second.event.rolls


def test_someone_the_report_says_left_is_not_put_back() -> None:
    state = _state()
    deltas, _ = shown_deltas(
        {"left": ["gorum"], "shown": [{"id": "gorum", "label": "", "count": 1}]}, state, ["pc"]
    )
    assert deltas == []


def test_a_group_already_made_is_never_made_bigger() -> None:
    state, _ = _apply(_state(), [{"id": "figure", "label": "a figure", "count": 4}])
    state.entities["figure"].attrs["dead"] = True
    state.scene.present = ["pc"]
    state, _ = _apply(state, [{"id": "figure_2", "label": "a figure", "count": 3}])
    assert state.scene.present == ["pc", "figure_2"]
    assert "figure_2_2" not in state.entities


def test_a_group_member_who_left_stays_out() -> None:
    state, _ = _apply(_state(), [{"id": "figure", "label": "a figure", "count": 4}])
    state.scene.present.remove("figure_3")  # the presence step took them out
    deltas, _ = shown_deltas(
        {"left": ["figure_3"], "shown": [{"id": "figure", "label": "", "count": 4}]},
        state,
        ["pc"],
        ["figure"],
    )
    assert not any(d.value == "figure_3" for d in deltas)


def test_a_new_group_never_takes_in_someone_elses_id() -> None:
    state = _state()
    state.add(Entity("guard_2", "character", {"name": "Old Bert"}))
    state, _ = _apply(state, [{"id": "guard", "label": "a gate guard", "count": 2}])
    assert state.scene.present == ["pc", "guard", "guard_3"]
    assert state.entities["guard_3"].attrs["label"] == "a gate guard"


def test_a_repeated_group_entry_is_made_once() -> None:
    row = {"id": "figure", "label": "a figure", "count": 4}
    state, _ = _apply(_state(), [row, row])
    assert len(state.scene.present) == 5


def test_a_long_group_id_still_makes_every_member() -> None:
    long = "a" * 64
    state, _ = _apply(_state(), [{"id": long, "label": "a figure", "count": 3}])
    assert len(state.scene.present) == 4
    assert all(len(e) <= 64 for e in state.scene.present)


def test_a_group_never_takes_an_id_the_report_names() -> None:
    rows = [
        {"id": "guard", "label": "a gate guard", "count": 2},
        {"id": "guard_2", "label": "a prison guard", "count": 1},
    ]
    state, _ = _apply(_state(), rows)
    labels = sorted(state.entities[e].attrs["label"] for e in state.scene.present[1:])
    assert labels == ["a gate guard", "a gate guard", "a prison guard"]
