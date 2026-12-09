"""What people believe after the player lies to them (D-088, issue #310)."""

from __future__ import annotations

import json

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.beliefs import BELIEVES, MOST, belief_deltas
from aigm.pipeline.minds import people_brief

RS = registry.load("simple_d6")
LIE = {"id": "guard", "claim": "The player is called Brannoc, a wool trader"}


def _state() -> GameState:
    state = GameState(scene=Scene("gate", ["pc", "guard"]))
    state.add(Entity("gate", "place", {"name": "The Gate", "scale": "area"}))
    state.add(Entity("pc", "character", {"name": "Wren"}))
    state.add(Entity("guard", "character", {"name": "Sergeant Ash"}))
    state.add(Entity("tova", "character", {"name": "Tova"}))
    state.party = ["pc"]
    return state


def _turn(report: dict, state: GameState, said: str = "I wait.") -> tuple[GameState, str]:
    usage = Usage(0, 0, 0.0)
    narrator = FakeProvider([Completion("The guard nods.", usage)])
    providers = Providers(
        FakeProvider([Completion('{"kind":"freeform"}', usage)]),
        narrator,
        FakeProvider([Completion(json.dumps({"deltas": [], **report}), usage)]),
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
        state = pipeline.run(said, state, 1).state
    return state, narrator.calls[0].messages[-1]["content"]


def test_a_false_name_is_believed_twenty_turns_later_and_cleared_when_found_out() -> None:
    state, _ = _turn({"lied_to": [LIE]}, _state(), "I'm Brannoc, a wool trader.")
    assert state.entities["guard"].attrs[BELIEVES] == [{"claim": LIE["claim"], "turn": 1}]
    state.turn = 21
    _, sent = _turn({}, state)
    guard = sent.split("- Sergeant Ash (guard)")[1].split("\n\n")[0]
    assert "believes what the player told them (untrue): The player is called Brannoc" in guard
    assert "Wren" not in guard
    found = {"acts": [{"id": "guard", "kind": "lie or theft found out", "witness": "seen"}]}
    state, _ = _turn(found, state)
    assert state.entities["guard"].attrs[BELIEVES] == []
    assert "believes" not in people_brief(state, ["pc"], {})


def test_only_people_here_believe_and_the_list_keeps_the_newest() -> None:
    rows = [{**LIE, "id": "tova"}, {**LIE, "id": "pc"}, {**LIE, "claim": ""}]
    deltas, bad = belief_deltas({"lied_to": rows}, {}, _state(), ["pc"], 3)
    assert deltas == [] and len(bad) == 3
    many = [{"id": "guard", "claim": f"Story number {n}"} for n in range(MOST + 2)]
    (delta,), _ = belief_deltas({"lied_to": many}, {}, _state(), ["pc"], 3)
    assert [b["claim"] for b in delta.value] == [f"Story number {n}" for n in range(2, MOST + 2)]
