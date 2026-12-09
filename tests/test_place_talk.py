"""What each place says about the player (D-090, issue #311)."""

from __future__ import annotations

import json

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.crimes import CRIMES
from aigm.pipeline.talk import TALK, talk_brief, talk_deltas

RS = registry.load("simple_d6")
SLAIN = {
    "place": "village",
    "line": "The stranger who slew the marsh wyrm; folk buy them ale and ask for the tale.",
    "deed": "Slew the wyrm that took the village's sheep",
}


def _state() -> GameState:
    state = GameState(scene=Scene("marsh", ["pc"]))
    state.add(Entity("village", "place", {"name": "Reedham", "scale": "location"}))
    inn = {"name": "The Eel", "scale": "area", "inside": "village"}
    state.add(Entity("inn", "place", inn))
    state.add(Entity("marsh", "place", {"name": "The Marsh", "scale": "location"}))
    state.add(Entity("pc", "character", {"name": "Wren"}))
    state.party = ["pc"]
    return state


def _turn(report: dict, state: GameState) -> tuple[GameState, str]:
    usage = Usage(0, 0, 0.0)
    narrator = FakeProvider([Completion("The wyrm lies still in the reeds.", usage)])
    providers = Providers(
        FakeProvider([Completion('{"kind":"freeform"}', usage)]),
        narrator,
        FakeProvider([Completion(json.dumps({"deltas": [], **report}), usage)]),
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
        state = pipeline.run("I strike.", state, 1).state
    return state, narrator.calls[0].messages[-1]["content"]


def test_slaying_a_beast_gives_the_village_a_line_shown_on_arrival() -> None:
    state, sent = _turn({"place_talk": [SLAIN]}, _state())
    assert state.entities["village"].attrs[TALK] == SLAIN["line"]
    assert "What people here say" not in sent  # still in the marsh
    state.scene = Scene("inn", ["pc"])  # later, inside the village
    _, sent = _turn({}, state)
    assert "What people here say about the player" in sent
    assert f"- In Reedham: {SLAIN['line']}" in sent


def test_bad_lines_are_refused_with_a_reason() -> None:
    state = _state()
    state.entities["village"].attrs[CRIMES] = [{"n": 1, "what": "Stole a boat", "status": "wanted"}]
    rows = [
        {**SLAIN, "line": " ".join(["word"] * 26)},
        {**SLAIN, "place": "pc"},
        {"place": "village", "line": "A thief."},
        {"place": "village", "line": "A thief.", "crime": 2},
    ]
    deltas, bad = talk_deltas({"place_talk": rows}, state)
    assert deltas == [] and len(bad) == 4
    assert "at most 25 words" in bad[0][1]
    (delta,), _ = talk_deltas(
        {"place_talk": [{"place": "village", "line": "A boat thief.", "crime": 1}]}, state
    )
    assert delta.value == "A boat thief."
    assert talk_brief(state) == ""
