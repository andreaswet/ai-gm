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
from aigm.pipeline.plan import Move, Plan
from aigm.pipeline.tasks import TASKS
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


def _turn(
    rules: object,
    state: GameState,
    seed: int,
    threats: dict | None = None,
    plan: Plan | None = None,
    task: str | None = None,
) -> tuple:
    usage = Usage(0, 0, 0.0)
    intent: dict = {"kind": "test", "actor": "pc", "params": {"skill": "Noticing"}}
    if task:
        intent = {"kind": "freeform", "task": task}
    narrator = FakeProvider([Completion("You look about.", usage)])
    providers = Providers(
        FakeProvider([Completion(json.dumps(intent), usage)]),
        narrator,
        FakeProvider([Completion('{"deltas": []}', usage)]),
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(rules, providers, memory, TurnPrompts.load(), "pc")  # type: ignore[arg-type]
        pipeline.threats = threats or {}
        pipeline.hidden_plan = plan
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


def test_a_day_the_cost_crosses_is_acted_on_the_same_turn() -> None:
    rules = registry.load("d20", RULES)
    plan = Plan("A rival wants the keep.", (Move("m1", 2, "keep", "The gate falls.", "Ash."),))
    for seed in range(40):
        state = _state(rules)
        state.clock = 8640 - 90  # one stretch before Day 2
        result, _ = _turn(rules, state, seed, plan=plan)
        if result.event.resolution.details.get("setback") in (1, 2):
            assert result.state.clock == 8640
            assert "m1" in json.dumps(result.state.campaign)
            return
    raise AssertionError("no failed roll in 40 seeds")


def test_a_task_with_no_price_of_its_own_takes_the_cost_and_a_priced_one_does_not() -> None:
    rules = registry.load("d20", RULES)
    free = {"id": "tracks", "name": "Read the tracks", "roll": "Noticing", "successes": 3}
    timed = {**free, "time": {"amount": 1, "unit": "stretch"}}
    for task, clock in ((free, 90), (timed, 90)):
        for seed in range(40):
            state = _state(rules)
            state.entities["keep"].attrs[TASKS] = [dict(task)]
            result, brief = _turn(rules, state, seed, task="tracks")
            if result.event.resolution.details.get("setback") in (1, 2):
                assert result.state.clock == clock  # one stretch, never two
                assert ("cost a stretch" in brief) is (task is free)
                break
        else:
            raise AssertionError("no failed roll in 40 seeds")


def test_a_move_a_failed_roll_pulls_onto_today_happens_that_turn() -> None:
    from aigm.pipeline.plan import PLANS

    rules = registry.load("d20", RULES)
    plan = Plan("A rival wants the keep.", (Move("p1-1", 2, "keep", "The gate falls.", "Ash."),))
    plan = Plan(plan.who, plan.moves, id="p1")
    for seed in range(40):
        state = _state(rules)
        state.campaign = {PLANS: [plan.to_json()]}
        result, brief = _turn(rules, state, seed)
        if result.event.resolution.details.get("setback") in (1, 2):
            assert "p1-1" in result.state.campaign["plan"]["done"]
            assert "The gate falls." in brief
            return
    raise AssertionError("no failed roll in 40 seeds")
