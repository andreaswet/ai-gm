"""People get a new want when theirs comes true or becomes impossible (D-089, issue #314)."""

from __future__ import annotations

import json
from pathlib import Path

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.people import SHEET
from aigm.pipeline.turn import replay
from aigm.pipeline.wants import PAST_WANTS, want_deltas

RS = registry.load("simple_d6")
DONE = {
    "id": "osk",
    "outcome": "fulfilled",
    "reason": "His daughter came home safe",
    "new_want": "To keep his daughter away from the river gangs",
}


def _state() -> GameState:
    state = GameState(scene=Scene("dock", ["pc", "osk"]))
    state.add(Entity("dock", "place", {"name": "The Dock", "scale": "area"}))
    state.add(Entity("pc", "character", {"name": "Wren"}))
    sheet = {"wants": "To find his lost daughter", "past": "Lost his wife to the river."}
    state.add(Entity("osk", "character", {"name": "Osk", SHEET: sheet}))
    state.add(Entity("tova", "character", {"name": "Tova"}))
    state.party = ["pc"]
    return state


def _providers(report: dict) -> Providers:
    usage = Usage(0, 0, 0.0)
    return Providers(
        FakeProvider([Completion('{"kind":"freeform"}', usage)]),
        FakeProvider([Completion("Osk hugs his daughter.", usage)]),
        FakeProvider([Completion(json.dumps({"deltas": [], **report}), usage)]),
    )


def test_a_fulfilled_want_gets_a_new_one_and_the_old_one_is_kept(tmp_path: Path) -> None:
    path = tmp_path / "game.sqlite3"
    with MemoryStore(path) as memory:
        pipeline = TurnPipeline(
            RS, _providers({"want_resolved": [DONE]}), memory, TurnPrompts.load(), "pc"
        )
        result = pipeline.run("I bring her home.", _state(), 1)
        (event,) = list(memory.iter_events())
    attrs = result.state.entities["osk"].attrs
    assert attrs[SHEET]["wants"] == DONE["new_want"]
    assert attrs[SHEET]["past"] == "Lost his wife to the river."
    assert attrs[PAST_WANTS] == [
        {
            "want": "To find his lost daughter",
            "turn": 1,
            "outcome": "fulfilled",
            "reason": DONE["reason"],
        }
    ]
    # Replay gives the same result.
    with MemoryStore(tmp_path / "scratch.sqlite3") as scratch:
        again = replay(
            event, _state(), ruleset=RS, memory=scratch, prompts=TurnPrompts.load(), player_id="pc"
        )
    assert again.state.entities["osk"] == result.state.entities["osk"]


def test_a_resolved_want_without_a_new_one_changes_nothing() -> None:
    rows = [
        {**DONE, "new_want": ""},
        {k: v for k, v in DONE.items() if k != "new_want"},
        {**DONE, "new_want": " ".join(["word"] * 31)},
        {**DONE, "id": "tova"},  # no sheet
        {**DONE, "outcome": "forgotten"},
    ]
    deltas, bad = want_deltas({"want_resolved": rows}, _state(), ["pc"], 1)
    assert deltas == [] and len(bad) == 5
    assert "new want" in bad[0][1]
    twice = want_deltas({"want_resolved": [DONE, DONE]}, _state(), ["pc"], 1)
    assert len(twice[0]) == 2 and "already" in twice[1][0][1]
