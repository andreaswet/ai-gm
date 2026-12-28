"""The parts of ``tests/test_threats.py`` that play with the d20 rules."""

from __future__ import annotations

from pathlib import Path

import test_tasks

from aigm import registry
from aigm.core import Entity, GameState
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.threats import Threat, level


def test_the_d20_ruleset_marks_a_failed_roll_as_a_setback() -> None:
    from aigm.dice import Dice
    from aigm.ruleset import Action

    rules = registry.load("d20", Path(__file__).resolve().parents[2] / "playtests/rules/sample")
    state = GameState()
    state.add(Entity("pc", "character", rules.new_character({"name": "Wren"})))
    seen = set()
    for seed in range(60):
        result = rules.resolve(
            Action("test", "pc", params={"skill": "Noticing"}), state.to_json(), Dice(seed)
        )
        if "roll" in result.details:
            setback = result.details.get("setback")
            assert setback == (
                None if result.success else 2 if result.details.get("natural") == 20 else 1
            )
            seen.add(setback)
    assert {None, 1} <= seen


def test_a_pushed_roll_sets_its_own_setback() -> None:
    from aigm.dice import Dice
    from aigm.ruleset import Action, Pick

    rules = registry.load("d20", Path(__file__).resolve().parents[2] / "playtests/rules/sample")
    state = GameState()
    state.add(Entity("pc", "character", rules.new_character({"name": "Wren"})))
    test = Action("test", "pc", params={"skill": "Noticing"})
    failed = next(
        r
        for seed in range(60)
        if (r := rules.resolve(test, state.to_json(), Dice(seed))).details.get("setback") == 1
    )
    seen = set()
    for seed in range(40):
        if not any(c.id == "push" for c in rules.choices(test, failed, state.to_json())):
            break
        pushed = rules.choose(test, failed, Pick("push", "worn"), state.to_json(), Dice(seed))
        want = None if pushed.success else 2 if pushed.details.get("natural") == 20 else 1
        assert pushed.details.get("setback") == want
        seen.add(want)
    assert None in seen and 1 in seen


def test_any_demon_among_the_rolls_makes_the_setback_two() -> None:
    from aigm.ruleset import Resolution
    from aigm.rulesets.d20 import _setback

    def setback(**details: object) -> object:
        return _setback(Resolution(False, "", [], details), {}).details.get("setback")

    assert setback(roll=20) == 2  # a roll that keeps only its die, such as carrying a load
    assert setback(roll=3, group=[{"roll": 3}, {"roll": 20}]) == 2  # a member's demon
    assert setback(rolled=[4, 20]) == 2 and setback(rolled=[4, 15]) == 1  # cooking
    assert setback(fear=[{"roll": 20, "success": False}]) == 2  # a settled fear test
    assert setback(fear=[{"success": True, "fearless": "Brave"}]) is None  # no roll
    assert setback(roll=15) == 1 and setback(slip=[]) is None  # nothing rolled
    assert _setback(Resolution(False, "", [], {"roll": 15}), {"fight": {"round": 1}}).details == {
        "roll": 15
    }


def test_a_declined_fear_push_settles_its_setback() -> None:
    from aigm.dice import Dice
    from aigm.ruleset import Action

    rules = registry.load("d20", Path(__file__).resolve().parents[2] / "playtests/rules/sample")
    state = GameState()
    state.add(Entity("pc", "character", rules.new_character({"name": "Wren"})))
    state.scene.present = ["pc"]
    state.party = ["pc"]
    fear = Action("fear", "pc", {"targets": ["pc"], "reason": "a dark figure"})
    seen = 0
    for seed in range(40):
        pending = rules.resolve(fear, state.to_json(), Dice(seed))
        if "fear_pending" not in pending.details:
            continue
        settled = rules.decline_choice(fear, pending, state.to_json(), Dice(seed))
        assert settled is not None and not settled.success
        assert settled.details.get("setback") in (1, 2)
        seen += 1
    assert seen


def test_a_tasks_time_raises_the_threat() -> None:
    """A task try's time cost counts, since the threat is reckoned after it."""
    state = test_tasks._state()
    usage = Usage(0, 0, 0.0)
    providers = Providers(
        FakeProvider(
            [Completion('{"kind":"freeform","task":"wheel","foes":[],"surprise":[]}', usage)]
        ),
        FakeProvider([Completion("You work at the wheel.", usage)]),
        FakeProvider([Completion('{"deltas": []}', usage)]),
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(test_tasks.RS, providers, memory, TurnPrompts.load(), "pc")
        pipeline.threats = {"mill": Threat("The miller's dogs.", "The dogs attack.")}
        after = pipeline.run("I work at the wheel.", state, 7).state
    assert after.clock >= test_tasks.STRETCH
    assert level(after, "mill") == 2
    assert "Level 2 of 6" in providers.narrator.calls[0].messages[-1]["content"]
