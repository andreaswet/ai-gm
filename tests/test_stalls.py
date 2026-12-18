"""A stalled scene gets one move from real game state (D-193)."""

from __future__ import annotations

import json
from pathlib import Path

from aigm.core import Entity, GameState
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline.stalls import (
    STALL,
    STALL_AT,
    counted,
    stall_deltas,
    stalls,
    talking,
    want_lines,
)
from aigm.pipeline.turn import Providers, TurnPipeline, TurnPrompts, TurnResult
from aigm.rulesets.simple_d6 import SimpleD6


def _state() -> GameState:
    state = GameState()
    state.add(Entity("pc", "character", {"name": "Richard"}))
    wants = {"wants": "to sell the mill before winter"}
    state.add(Entity("olla", "character", {"name": "Olla", "sheet": wants}))
    state.add(Entity("mill", "place", {"name": "Mill", "scale": "area"}))
    state.add(Entity("yard", "place", {"name": "Yard", "scale": "area"}))
    state.scene.present = ["pc", "olla"]
    state.scene.location = "mill"
    state.party = ["pc"]
    return state


def test_calm_turns_count_and_the_third_asks_for_a_move() -> None:
    state = _state()
    assert counted(state, True) == (1, False)
    state.campaign = {STALL: STALL_AT - 1}
    assert counted(state, True) == (0, True)
    assert counted(state, False) == (0, False)  # a roll, a fight or a quiet turn


def test_the_count_is_saved_and_a_move_sets_it_back() -> None:
    before = _state()
    assert stall_deltas(before, before, 0) == []
    (delta,) = stall_deltas(before, before, 1)
    assert delta.value == {STALL: 1}
    moved = before.copy()
    moved.campaign = {STALL: 2}
    moved.scene.location = "yard"
    assert stall_deltas(before, moved, 2)[0].value == {STALL: 0}
    assert stalls(moved) == 2


def test_a_person_present_with_a_want_is_a_move() -> None:
    state = _state()
    assert want_lines(state, ["pc"]) == [
        "- Olla acts on what they want: to sell the mill before winter"
    ]
    state.entities["olla"].attrs["dead"] = True
    assert want_lines(state, ["pc"]) == []


def _play(tmp_path: Path, state: GameState, intents: list[dict], scenes: list[dict]) -> list:
    usage = Usage(0, 0, 0.0)
    briefs = []
    for n, (intent, scene) in enumerate(zip(intents, scenes, strict=True)):
        narrator = FakeProvider([Completion("You talk on.", usage)])
        providers = Providers(
            FakeProvider([Completion(json.dumps(intent), usage)]),
            narrator,
            FakeProvider([Completion(json.dumps({"deltas": [], "scene": scene}), usage)]),
        )
        with MemoryStore(tmp_path / f"{n}.sqlite") as store:
            pipeline = TurnPipeline(SimpleD6(), providers, store, TurnPrompts.load(), "pc")
            result = pipeline.start("I ask about the weather", state, n + 1)
        assert isinstance(result, TurnResult)
        state = result.state
        briefs.append(narrator.calls[0].messages[-1]["content"])
        required = providers.intent.calls[0].json_schema["required"]
        assert "quiet" in required and "talking" in required
    return [state, *briefs]


CALM = {"kind": "freeform", "foes": [], "surprise": [], "quiet": False, "talking": False}
TALK = {**CALM, "talking": True}
QUIET = {**CALM, "quiet": True}
STAY = {"came_along": [], "shown": []}


def test_the_third_stalled_turn_gets_a_move_from_state(tmp_path: Path) -> None:
    state, one, two, three, four = _play(tmp_path, _state(), [CALM] * 4, [STAY] * 4)
    assert "The scene has stalled" not in one + two + four
    assert "The scene has stalled" in three
    assert "- Olla acts on what they want: to sell the mill before winter" in three
    assert "- An opportunity with a price" in three
    assert stalls(state) == 1  # the count began again


def test_a_quiet_turn_or_a_move_starts_the_count_again(tmp_path: Path) -> None:
    state, *briefs = _play(tmp_path, _state(), [CALM, CALM, QUIET, CALM], [STAY] * 4)
    assert not any("The scene has stalled" in b for b in briefs)
    assert stalls(state) == 1
    go = {**STAY, "location": "yard", "came_along": ["olla"]}
    state, *briefs = _play(tmp_path, _state(), [CALM, CALM, CALM], [STAY, go, STAY])
    assert not any("The scene has stalled" in b for b in briefs)


def test_an_action_that_rolls_no_dice_does_not_start_the_count_again(tmp_path: Path) -> None:
    rest = {**CALM, "kind": "rest", "actor": "pc", "params": {}}
    _, *briefs = _play(tmp_path, _state(), [CALM, rest, rest], [STAY] * 3)
    assert "The scene has stalled" in briefs[2]


def test_a_conversation_is_never_a_stalled_scene(tmp_path: Path) -> None:
    state, *briefs = _play(tmp_path, _state(), [TALK] * 4, [STAY] * 4)
    assert not any("The scene has stalled" in b for b in briefs)
    assert stalls(state) == 0


def test_talk_counts_only_with_someone_to_hear_it_and_quotes_count_too() -> None:
    state = _state()
    assert talking({"talking": True}, "", state, ["pc"])
    assert talking({}, 'I say "good day" to Olla.', state, ["pc"])
    assert not talking({}, "I wait by the door.", state, ["pc"])
    state.entities["olla"].attrs["dead"] = True
    assert not talking({"talking": True}, '"Hello?"', state, ["pc"])  # nobody to hear it
