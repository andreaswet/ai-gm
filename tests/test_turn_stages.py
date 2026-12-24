"""Stages taken out of ``TurnPipeline._finish`` (issue #805), checked on their own."""

from __future__ import annotations

import copy

import pytest

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.core.delta import SCENE_TARGET
from aigm.dice import Dice
from aigm.llm import FakeProvider
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.deaths import dead
from aigm.pipeline.extraction import SceneReport
from aigm.pipeline.intent import FREEFORM
from aigm.pipeline.tables import Asked, Row, Table
from aigm.pipeline.turn import DroppedDelta, TurnError, _ruled_arrivals
from aigm.ruleset import Action, Foe, Resolution, StateDelta

RS = registry.load("simple_d6")


def _state() -> GameState:
    state = GameState(scene=Scene("inn", ["pc", "mo"]), turn=3)
    state.add(Entity("inn", "place", {"name": "The Inn", "scale": "location"}))
    state.add(Entity("yard", "place", {"name": "The Yard", "scale": "location"}))
    state.add(Entity("pc", "character", {"name": "Ash", "hp": 5}))
    state.add(Entity("mo", "character", {"name": "Mo", "hp": 4}))
    return state


@pytest.fixture
def pipeline():  # type: ignore[no-untyped-def]
    with MemoryStore(":memory:") as memory:
        providers = Providers(FakeProvider([]), FakeProvider([]), FakeProvider([]))
        yield TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")


def test_apply_results_applies_the_lead_then_the_others_in_order(pipeline) -> None:  # type: ignore[no-untyped-def]
    state = _state()
    before = state.to_json()
    lead = Resolution(True, "hit", [StateDelta("set", "pc", "hp", 3)], {})
    other = Resolution(
        True,
        "moved",
        [StateDelta("set", "mo", "hp", 2), StateDelta("set", SCENE_TARGET, "location", "yard")],
        {"shut": {"location": "cellar", "reason": "locked"}, "hurt": ["rat"]},
    )
    dropped: list[DroppedDelta] = []
    new, resolution, parts = pipeline._apply_results(
        state, lead, [(Action(FREEFORM, "mo"), other)], 4, dropped
    )
    assert state.to_json() == before  # the old state is left alone
    assert new.turn == 4 and new.scene.location == "yard"
    assert new.entities["pc"].attrs["hp"] == 3 and new.entities["mo"].attrs["hp"] == 2
    assert resolution is not None
    assert resolution.deltas == [*lead.deltas, *other.deltas]  # saved in order
    (row,) = resolution.details["also"]  # the foes' part of the round reads it (D-271)
    assert (row["actor"], row["hurt"]) == ("mo", ["rat"])
    assert [p.deltas for p in parts] == [other.deltas]
    assert dropped == [DroppedDelta({"location": "cellar"}, "locked")]
    assert _ruled_arrivals((resolution, *parts)) == ["yard", "yard"]


def test_apply_results_without_a_resolution_only_moves_the_turn(pipeline) -> None:  # type: ignore[no-untyped-def]
    new, resolution, parts = pipeline._apply_results(_state(), None, [], 4, [])
    assert resolution is None and parts == []
    assert new.to_json() == {**_state().to_json(), "turn": 4}


def test_apply_results_stops_the_turn_on_a_bad_ruleset_delta(pipeline) -> None:  # type: ignore[no-untyped-def]
    bad = Resolution(False, "oops", [StateDelta("set", "pc", "hp", -1)], {})
    with pytest.raises(TurnError):
        pipeline._apply_results(_state(), bad, [], 4, [])


def test_ruled_arrivals_keeps_only_scene_moves_in_order() -> None:
    first = Resolution(True, "", [StateDelta("set", SCENE_TARGET, "location", "a")], {})
    second = Resolution(
        True,
        "",
        [
            StateDelta("set", "pc", "location", "x"),
            StateDelta("set", SCENE_TARGET, "location", "b"),
        ],
        {},
    )
    assert _ruled_arrivals((None, first, second)) == ["a", "b"]


def test_asked_rolls_an_omen_a_place_and_a_table_in_that_order(pipeline) -> None:  # type: ignore[no-untyped-def]
    pipeline.omens = [Row("a red moon")]
    pipeline.new_places = {"inn": Table((Row("a dry well"),))}
    pipeline.tables = {"cargo": Table((Row("ten casks"),))}
    pipeline.asks = {"inn": [Asked("cargo", "when a hold is opened", on_success=True)]}
    state, dice = _state(), Dice(1)
    ask = {"omen": {}, "new_place": {}, "table": "cargo"}
    deed = Action("work", "pc")

    def rolled(intent: object, resolution: Resolution | None):  # type: ignore[no-untyped-def]
        return pipeline._asked_rolls(intent, state, state, deed, resolution, 4, dice, [], [])

    new, text, omen, asked, tells = rolled(ask, Resolution(True, ""))
    assert new is state and (omen, asked, tells) == ("a red moon", True, [])
    assert text.index("red moon") < text.index("dry well") < text.index("ten casks")
    # A failed action gets the party no new place, nor a table that needs a success.
    _, text, omen, asked, _ = rolled(ask, Resolution(False, ""))
    assert omen == "a red moon" and asked is False
    assert "dry well" not in text and "ten casks" not in text
    assert rolled(None, None) == (state, "", None, False, [])


def test_scene_changes_moves_first_then_checks_who_came_along(pipeline) -> None:  # type: ignore[no-untyped-def]
    start = _state()
    start.add(Entity("bo", "character", {"name": "Bo", "dead": True}))
    raw = {"location": "yard", "arrived": ["bo"], "left": [], "came_along": ["mo"]}
    report = SceneReport(raw, "yard", ["bo"], [], ["mo"])
    unseen: list[str] = []
    extracted: list[StateDelta] = []
    dropped: list[DroppedDelta] = []
    new = pipeline._scene_changes(
        *(start, start.scene, start, report, {"scene": raw}, ["pc"]),
        *([], set(start.entities), [], unseen, 4, extracted, dropped),
    )
    assert new.scene.location == "yard" and set(new.scene.present) == {"pc", "mo"}
    assert extracted[0] == StateDelta("set", SCENE_TARGET, "location", "yard")
    assert dropped == [DroppedDelta({"arrived": "bo"}, "the dead don't arrive")]
    assert unseen == []


def test_scene_changes_keeps_a_refused_move_that_was_told(pipeline, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(pipeline, "_move_refusal", lambda *_args: "the gate is shut")
    start = _state()
    raw = {"location": "yard", "arrived": [], "left": [], "came_along": []}
    report = SceneReport(raw, "yard", [], [], [])
    for stopped, told in (([], ["the gate is shut"]), (["the gate is shut"], [])):
        unseen: list[str] = []
        dropped: list[DroppedDelta] = []
        new = pipeline._scene_changes(
            *(start, start.scene, start, report, {"scene": raw}, ["pc"]),
            *([], set(start.entities), stopped, unseen, 4, [], dropped),
        )
        assert new.scene.location == "inn" and unseen == told
        assert dropped == [DroppedDelta(raw, "the gate is shut")]


def test_deaths_and_places_keeps_who_the_dead_belonged_to(pipeline) -> None:  # type: ignore[no-untyped-def]
    state = _state()
    state.add(Entity("guild", "faction", {"name": "Guild", "standing": 0, "members": ["mo"]}))
    extracted: list[StateDelta] = []
    dropped: list[DroppedDelta] = []
    new, belonged = pipeline._deaths_and_places(
        {"deaths": [{"id": "mo", "cause": "drowned"}]}, state, ["pc", "mo"], 4, extracted, dropped
    )
    assert belonged == {"guild": ["mo"]}
    assert dead(new, "mo") and not new.entities["guild"].attrs.get("members")
    assert dropped == []


def test_record_changes_drops_a_stale_goal_day_and_leaves_a_quiet_turn_alone(pipeline) -> None:  # type: ignore[no-untyped-def]
    before = _state()
    group = {"name": "Guild", "standing": 0, "goal": "rule", "goal_day": 9}
    before.add(Entity("guild", "faction", dict(group)))
    quiet = before.copy()
    extracted: list[StateDelta] = []
    dropped: list[DroppedDelta] = []
    same = pipeline._record_changes(before, quiet, (None,), (), 4, extracted, dropped)
    assert same.to_json() == before.to_json() and extracted == [] and dropped == []

    after = before.copy()
    after.entities["guild"].attrs["goal"] = "trade"
    new = pipeline._record_changes(before, after, (None,), (), 4, extracted, dropped)
    assert "goal_day" not in new.entities["guild"].attrs
    assert extracted == [StateDelta("remove", "guild", "goal_day", None)]


def test_the_defence_preview_sees_what_the_others_did(pipeline, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    seen: list[object] = []

    def choices(action, resolution, state, dice, phase):  # type: ignore[no-untyped-def]
        seen.append([(row["actor"], row["hurt"]) for row in resolution.details["also"]])
        return []

    monkeypatch.setattr(pipeline, "ruleset", copy.copy(RS))
    monkeypatch.setattr(pipeline.ruleset, "defence_choices", choices, raising=False)
    lead, foes = Action(FREEFORM, "pc"), (Foe("mo"),)
    also = [(Action(FREEFORM, "mo"), Resolution(True, "", details={"hurt": ["rat"]}))]
    done = Resolution(True, "")
    pipeline._defence("", _state(), 1, lead, done, foes, Dice(1), [], [], also=also)
    assert seen == [[("mo", ["rat"])]]
