"""The campaign's record of what changed, kept by code (D-195, issue #764)."""

from __future__ import annotations

import copy
import json
from pathlib import Path

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts, replay
from aigm.pipeline.changes import KEPT, change_deltas, changes, changes_text, return_brief
from aigm.pipeline.plan import PLAN, Move, Plan

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
DAY = RS.clock_units()[-1].size
USAGE = Usage(0, 0, 0.0)
PLAN_ = Plan(
    "A rival wants the mill.",
    (
        Move("fire", 2, "mill", "Smoke rises.", "The mill is burned."),
        Move("end", 4, "mill", "The rival comes.", "The deed is gone.", True),
    ),
)


def _state(where: str = "mill") -> GameState:
    state = GameState(scene=Scene(where, ["pc", "miller"]))
    for pid in ("mill", "inn"):
        state.add(Entity(pid, "place", {"name": pid.title(), "scale": "location"}))
    state.add(Entity("pc", "character", {"name": "Wren"}))
    state.add(Entity("miller", "character", {"name": "Hob"}))
    state.party = ["pc"]
    return state


def _set(state: GameState, deltas: list) -> GameState:
    for delta in deltas:
        state.campaign = delta.value
    return state


def test_a_death_and_a_plan_move_get_lines_at_their_place_and_threat() -> None:
    before = _state()
    after = copy.deepcopy(before)
    after.entities["miller"].attrs["dead"] = True
    after.scene = Scene("inn", ["pc"])
    after.campaign = {PLAN: {"done": ["fire"]}}
    after = _set(after, change_deltas(before, after, (PLAN_,), 2))
    record = changes(after)
    assert record["mill"] == ["Day 2: Hob died", "Day 2: The mill is burned."]
    assert record["pack"] == ["Day 2: at Mill: Smoke rises."]
    assert "Mill (mill):\n- Day 2: Hob died" in changes_text(after)


def test_a_move_still_to_play_out_gets_its_line_once_it_is_over() -> None:
    before = _state("inn")
    waits = copy.deepcopy(before)
    waits.campaign = {PLAN: {"done": ["fire", "end"], "live": ["end"]}}
    waits = _set(waits, change_deltas(before, waits, (PLAN_,), 4))
    waits.scene.location = "mill"
    assert "The deed is gone." not in return_brief(waits, "GUIDE")[0]
    over = copy.deepcopy(waits)
    over.campaign[PLAN] = {**over.campaign[PLAN], "shown": ["end"]}
    over = _set(over, change_deltas(waits, over, (PLAN_,), 5))
    assert changes(over)["mill"] == ["Day 4: The mill is burned.", "Day 5: The deed is gone."]


def test_a_cleared_task_gets_a_line() -> None:
    before = _state()
    before.entities["mill"].attrs["tasks"] = [{"id": "gate", "name": "the gate", "status": "open"}]
    after = copy.deepcopy(before)
    after.entities["mill"].attrs["tasks"][0]["status"] = "done"
    after = _set(after, change_deltas(before, after, (), 3))
    assert changes(after)["mill"] == ["Day 3: cleared: the gate"]


def test_returning_tells_the_place_s_new_lines_once() -> None:
    before = _state("inn")
    after = copy.deepcopy(before)
    after.campaign = {PLAN: {"done": ["fire"]}}
    after = _set(after, change_deltas(before, after, (PLAN_,), 2))
    assert return_brief(after, "GUIDE") == ("", [])  # the party is at the inn
    after.scene = Scene("mill", ["pc"])
    text, told = return_brief(after, "GUIDE")
    assert text == "\nGUIDE\n- Day 2: The mill is burned."
    after = _set(after, told)
    assert return_brief(after, "GUIDE") == ("", [])  # told once


def test_lines_written_while_the_party_is_there_count_as_told() -> None:
    before = _state()
    after = copy.deepcopy(before)
    after.entities["miller"].attrs["dead"] = True
    after = _set(after, change_deltas(before, after, (), 2))
    assert return_brief(after, "GUIDE") == ("", [])


def test_a_place_keeps_a_capped_list_with_the_oldest_folded() -> None:
    state = _state("inn")
    for n in range(KEPT + 5):
        before = copy.deepcopy(state)
        state.entities[f"p{n}"] = Entity(f"p{n}", "character", {"name": f"P{n}", "home": "mill"})
        before.entities[f"p{n}"] = copy.deepcopy(state.entities[f"p{n}"])
        state.entities[f"p{n}"].attrs["dead"] = True
        state = _set(state, change_deltas(before, state, (), n + 1))
    lines = changes(state)["mill"]
    assert len(lines) == KEPT and lines[0] == "(6 earlier changes)"
    assert lines[-1] == f"Day {KEPT + 5}: P{KEPT + 4} died"


def test_a_turn_keeps_the_record_and_replay_gives_the_same() -> None:
    providers = Providers(
        FakeProvider([Completion('{"kind":"freeform"}', USAGE)]),
        FakeProvider([Completion("Hob falls.", USAGE)]),
        FakeProvider(
            [
                Completion(
                    json.dumps({"deltas": [], "deaths": [{"id": "miller", "cause": "a fall"}]}),
                    USAGE,
                )
            ]
        ),
    )
    state = _state("inn")
    state.scene = Scene("inn", ["pc", "miller"])
    state.clock = DAY
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
        result = pipeline.run("I wait.", state, 1)
    record = changes(result.state)
    assert record == {"inn": ["Day 2: Hob died"]}
    with MemoryStore(":memory:") as scratch:
        again = replay(
            result.event,
            state,
            ruleset=RS,
            memory=scratch,
            prompts=TurnPrompts.load(),
            player_id="pc",
        )
    assert changes(again.state) == record


def test_a_failed_task_is_recorded_as_failed_not_cleared() -> None:
    before = _state()
    before.entities["mill"].attrs["tasks"] = [{"id": "rite", "name": "the rite", "status": "open"}]
    after = copy.deepcopy(before)
    after.entities["mill"].attrs["tasks"][0]["status"] = "failed"
    after = _set(after, change_deltas(before, after, (), 3))
    assert changes(after)["mill"] == ["Day 3: failed: the rite"]


def test_someone_who_arrives_and_dies_in_one_turn_is_recorded_where_they_died() -> None:
    providers = Providers(
        FakeProvider(
            [Completion(json.dumps({"kind": "freeform", "arrivals": [{"id": "miller"}]}), USAGE)]
        ),
        FakeProvider([Completion("Hob staggers in and falls.", USAGE)]),
        FakeProvider(
            [
                Completion(
                    json.dumps({"deltas": [], "deaths": [{"id": "miller", "cause": "a wound"}]}),
                    USAGE,
                )
            ]
        ),
    )
    state = _state("inn")
    state.scene = Scene("inn", ["pc"])
    state.clock = DAY
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
        result = pipeline.run("I wait.", state, 1)
    assert result.state.entities["miller"].attrs["dead"] is True
    assert changes(result.state) == {"inn": ["Day 2: Hob died"]}


def test_a_new_event_on_arrival_keeps_the_older_unread_lines() -> None:
    before = _state("inn")
    before.campaign = {"changes": {"mill": ["Day 1: The bridge fell."]}}
    after = copy.deepcopy(before)
    after.scene = Scene("mill", ["pc"])
    after.entities["miller"].attrs["dead"] = True
    after.entities["miller"].attrs["last_place"] = "mill"
    after = _set(after, change_deltas(before, after, (), 2))
    text, _ = return_brief(after, "GUIDE")
    assert "The bridge fell." in text and "Hob died" in text


def test_someone_made_and_killed_in_one_turn_is_recorded() -> None:
    before = _state("inn")
    after = copy.deepcopy(before)
    after.add(Entity("traveler", "character", {"label": "a traveler", "dead": True}))
    after.entities["traveler"].attrs["last_place"] = "inn"
    after = _set(after, change_deltas(before, after, (), 2))
    assert changes(after) == {"inn": ["Day 2: a traveler died"]}


def test_two_alike_lines_are_two_events_to_tell() -> None:
    state = _state("mill")
    for n in (1, 2):
        before = copy.deepcopy(state)
        state.add(Entity(f"guard{n}", "character", {"label": "a guard", "home": "mill"}))
        before.add(copy.deepcopy(state.entities[f"guard{n}"]))
        state.entities[f"guard{n}"].attrs["dead"] = True
        state.scene = Scene("inn" if n == 2 else "mill", ["pc"])
        state = _set(state, change_deltas(before, state, (), 2))
        if n == 1:
            state.scene = Scene("inn", ["pc"])
    state.scene = Scene("mill", ["pc"])
    text, _ = return_brief(state, "GUIDE")
    assert text == "\nGUIDE\n- Day 2: a guard died"  # only the second, unheard one
