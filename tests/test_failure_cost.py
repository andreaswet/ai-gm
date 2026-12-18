"""A failed roll outside a fight costs something code applies (D-197)."""

from __future__ import annotations

import json
from pathlib import Path

from aigm import registry
from aigm.core import Entity, GameState
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.threats import Threat
from aigm.ruleset import FailureCosts
from aigm.rulesets.simple_d6 import SimpleD6

RULES = Path(__file__).resolve().parents[1] / "playtests/rules/sample"


def _state(rules: object) -> GameState:
    state = GameState()
    state.add(Entity("pc", "character", rules.new_character({"name": "Wren"})))  # type: ignore[attr-defined]
    state.add(Entity("keep", "place", {"name": "The Keep", "scale": "location"}))
    state.scene.present = ["pc"]
    state.scene.location = "keep"
    return state


def _turn(rules: object, state: GameState, seed: int, threats: dict | None = None) -> tuple:
    usage = Usage(0, 0, 0.0)
    intent = {"kind": "test", "actor": "pc", "params": {"skill": "Noticing"}}
    narrator = FakeProvider([Completion("You look about.", usage)])
    providers = Providers(
        FakeProvider([Completion(json.dumps(intent), usage)]),
        narrator,
        FakeProvider([Completion('{"deltas": []}', usage)]),
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(rules, providers, memory, TurnPrompts.load(), "pc")  # type: ignore[arg-type]
        pipeline.threats = threats or {}
        result = pipeline.run("I look for tracks.", state, seed)
    return result, narrator.calls[0].messages[-1]["content"]


def test_only_a_ruleset_that_names_a_cost_is_asked() -> None:
    assert isinstance(registry.load("d20", RULES), FailureCosts)
    assert not isinstance(SimpleD6(), FailureCosts)


def test_a_failed_roll_costs_a_stretch_and_a_passed_one_nothing() -> None:
    rules = registry.load("d20", RULES)
    seen = set()
    for seed in range(40):
        result, brief = _turn(rules, _state(rules), seed)
        failed = result.event.resolution.details.get("setback") in (1, 2)
        seen.add(failed)
        assert result.state.clock == (90 if failed else 0)
        assert ("The failed attempt cost a stretch of time." in brief) is failed
    assert seen == {True, False}


def test_where_a_threat_takes_the_failure_up_no_time_is_charged() -> None:
    rules = registry.load("d20", RULES)
    threats = {"keep": Threat("Guards walk the halls.", "A patrol finds the party.")}
    for seed in range(40):
        result, brief = _turn(rules, _state(rules), seed, threats)
        if result.event.resolution.details.get("setback") in (1, 2):
            assert result.state.clock == 0 and "cost a stretch" not in brief
            return
    raise AssertionError("no failed roll in 40 seeds")


def test_no_cost_in_a_fight() -> None:
    rules = registry.load("d20", RULES)
    state = _state(rules).to_json()
    state["fight"] = {"round": 1}
    assert rules.failure_cost("pc", state, Dice(1)) is None
