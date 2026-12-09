"""Deaths outside a fight are kept in the records (issue #305)."""

from __future__ import annotations

import json

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.deaths import death_deltas
from aigm.pipeline.extraction import usual_here

RS = registry.load("simple_d6")
NARRATION = "At dawn the guards hang Osk from the old oak by the gate."


def _state() -> GameState:
    state = GameState(scene=Scene("square", ["pc", "osk"]))
    state.add(Entity("square", "place", {"name": "The Square", "scale": "area"}))
    state.add(Entity("pc", "character", {"name": "Wren"}))
    state.add(Entity("osk", "character", {"name": "Osk", "home": "square"}))
    state.add(Entity("tova", "character", {"name": "Tova", "dead": True}))
    job = {"giver": "osk", "goal": "Find my goat", "reward": "cheese", "status": "accepted"}
    job["steps"] = []
    state.add(Entity("job_1", "job", job))
    state.party = ["pc"]
    return state


def _turn(report: dict, state: GameState) -> GameState:
    usage = Usage(0, 0, 0.0)
    providers = Providers(
        FakeProvider([Completion('{"kind":"freeform"}', usage)]),
        FakeProvider([Completion(NARRATION, usage)]),
        FakeProvider([Completion(json.dumps({"deltas": [], **report}), usage)]),
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
        return pipeline.run("I watch.", state, 1).state


def test_a_hanging_marks_the_npc_dead_and_ends_their_job() -> None:
    state = _turn({"deaths": [{"id": "osk", "cause": "Hanged by the guards at dawn"}]}, _state())
    assert state.entities["osk"].attrs["dead"] is True
    assert "osk" not in state.scene.present
    job = state.entities["job_1"].attrs
    assert job["status"] == "failed" and "Hanged by the guards" in job["reason"]
    # The dead are no longer "usually here" (#231).
    assert usual_here(state, ["pc"]) == []


def test_bad_rows_are_dropped_with_a_reason() -> None:
    rows = [
        {"id": "pc", "cause": "Fell"},
        {"id": "ghost", "cause": "Fell"},
        {"id": "tova", "cause": "Fell"},
        {"id": "osk", "cause": ""},
        {"id": "osk", "cause": " ".join(["word"] * 16)},
    ]
    deltas, bad = death_deltas({"deaths": rows}, _state(), ["pc"])
    assert deltas == [] and len(bad) == 5
    assert "already dead" in bad[2][1]
    assert death_deltas({"deaths": "osk"}, _state(), ["pc"])[1]


def test_the_dead_offer_no_jobs() -> None:
    offer = {
        "giver": "osk",
        "asked": "Bury me.",
        "goal": "Bury Osk",
        "steps": [{"step": "Dig", "done_when": "dug"}],
        "reward": "nothing said",
    }
    report = {"deaths": [{"id": "osk", "cause": "Poisoned"}], "job_offers": [offer]}
    state = _state()
    del state.entities["job_1"]
    state = _turn(report, state)
    assert not [e for e in state.entities.values() if e.kind == "job"]
