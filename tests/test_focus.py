"""Scenes stay on the player's business (D-148, issue #643)."""

from __future__ import annotations

import json
from pathlib import Path

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.focus import FOCUS, focus_brief, focus_deltas, ignored_schema

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
TALK = "Old Bram leans in: what about my goats?"


def _state(**campaign: object) -> GameState:
    state = GameState(scene=Scene("inn", ["pc", "bram", "ada", "host"]))
    state.add(Entity("inn", "place", {"name": "Inn", "scale": "location"}))
    state.add(Entity("yard", "place", {"name": "Yard", "scale": "location"}))
    state.add(Entity("pc", "character", {"name": "Wren"}))
    state.add(Entity("bram", "character", {"name": "Old Bram"}))
    state.add(Entity("host", "character", {"name": "Tilda", "home": "inn"}))
    bond = {
        "agreed_by": "pc",
        "approves": "mercy",
        "disapproves": "theft",
        "goal": "home",
        "step": 0,
    }
    state.add(Entity("ada", "character", {"name": "Ada", "companion": True, "companionship": bond}))
    state.party = ["pc"]
    state.campaign = dict(campaign)
    return state


def _after(state: GameState, report: dict, text: str = TALK, said: str = "I ask Tilda.") -> tuple:
    deltas, bad = focus_deltas({FOCUS: report}, state, state, ["pc"], said, text)
    new = state
    for d in deltas:
        new = GameState.from_json({**new.to_json(), "campaign": d.value})
    return new, bad


def test_two_cut_ins_in_a_row_send_them_back_and_one_does_not() -> None:
    cut = {"cut_in": [{"who": "bram", "quote": "what about my goats"}]}
    once, bad = _after(_state(), cut)
    assert bad == [] and focus_brief(once, once, "I ask Tilda again.", False) == ""
    twice, _ = _after(once, cut)
    line = focus_brief(twice, twice, "I ask Tilda again.", False)
    assert "Old Bram goes back to their own business" in line
    # A turn without a cut-in breaks the run; naming them ends the back-off.
    calm, _ = _after(once, {})
    assert focus_brief(calm, calm, "I ask Tilda.", False) == ""
    assert focus_brief(twice, twice, "I turn to Old Bram.", False) == ""
    named, _ = _after(twice, {}, said="I turn to Old Bram.")
    assert FOCUS not in (named.campaign or {})


def test_a_companion_who_lists_options_gets_the_line_next_turn() -> None:
    listed, _ = _after(_state(), {"listed": [{"who": "ada", "quote": "what about my goats"}]})
    assert "Ada says what they would do" in focus_brief(listed, listed, "I wait.", False)
    not_one, bad = _after(_state(), {"listed": [{"who": "bram", "quote": "Old Bram leans in"}]})
    assert bad[0][1] == "not a companion" and FOCUS not in (not_one.campaign or {})


def test_a_quote_not_in_the_narration_or_the_host_is_dropped() -> None:
    report = {
        "cut_in": [
            {"who": "bram", "quote": "something he never said"},
            {"who": "host", "quote": "Old Bram leans in"},
        ],
        "asked": {"who": "bram", "quote": "who are you"},
    }
    state, bad = _after(_state(), report)
    assert [r for _, r in bad] == [
        "quote not in the narration",
        "they run this place",
        "quote not in the narration",
    ]
    assert FOCUS not in (state.campaign or {})


def test_an_ignored_question_is_taken_as_answered_once() -> None:
    asked, _ = _after(_state(), {"asked": {"who": "bram", "quote": "what about my goats?"}})
    assert "what about my goats?" in json.dumps(ignored_schema(asked))
    assert "take it as answered" in focus_brief(asked, asked, "I leave.", True)
    assert focus_brief(asked, asked, "I tell him the goats are fine.", False) == ""
    gone, _ = _after(asked, {})
    assert ignored_schema(gone) is None


def test_the_record_is_dropped_when_the_place_changes() -> None:
    cut = {"cut_in": [{"who": "bram", "quote": "what about my goats"}]}
    once, _ = _after(_state(), cut)
    moved = GameState.from_json({**once.to_json(), "scene": {**once.to_json()["scene"]}})
    moved.scene.location = "yard"
    assert ignored_schema(moved) is None and focus_brief(moved, moved, "x", True) == ""
    deltas, _ = focus_deltas({}, once, moved, ["pc"], "x", TALK)
    assert deltas and FOCUS not in deltas[0].value


def test_a_turn_records_the_cut_in_and_the_next_brief_sends_them_back() -> None:
    rs = registry.load("d20", SAMPLE)
    usage = Usage(0, 0, 0.0)
    cut = json.dumps({"deltas": [], FOCUS: {"cut_in": [{"who": "bram", "quote": "my goats"}]}})
    intent = FakeProvider([Completion('{"kind":"freeform"}', usage)] * 3)
    narrator = FakeProvider([Completion(TALK, usage)] * 3)
    extractor = FakeProvider([Completion(cut, usage)] * 3)
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(
            rs, Providers(intent, narrator, extractor), memory, TurnPrompts.load(), "pc"
        )
        state = _state()
        for turn in (1, 2, 3):
            state = pipeline.run("I ask Tilda about rooms.", state, turn).state
    assert "focus" in json.dumps(extractor.calls[0].json_schema)
    briefs = [c.messages[-1]["content"] for c in narrator.calls]
    assert "Old Bram goes back" not in briefs[1]
    assert "Old Bram goes back" in briefs[2]


def test_a_telling_word_of_the_name_is_enough_and_a_move_drops_the_lines() -> None:
    cut = {"cut_in": [{"who": "bram", "quote": "what about my goats"}]}
    twice, _ = _after(_after(_state(), cut)[0], cut)
    assert focus_brief(twice, twice, "I turn to Bram.", False) == ""
    moved = GameState.from_json(twice.to_json())
    moved.scene.location = "yard"
    assert focus_brief(twice, moved, "I walk out.", False) == ""


def test_someone_present_without_a_record_is_refused_not_a_crash() -> None:
    state = _state()
    state.scene.present.append("ghost")
    report = {FOCUS: {"cut_in": [{"who": "ghost", "quote": "Old Bram leans in"}]}}
    _, bad = focus_deltas(report, state, state, ["pc"], "x", TALK)
    assert bad[0][1] == "not someone present"
