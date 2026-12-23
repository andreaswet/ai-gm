"""A place's threat grows while the party lingers (issue #686, D-160)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import Entity, GameState
from aigm.core.delta import apply_delta
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.threats import THREATS, Threat, level, threat_deltas, threat_line
from aigm.ruleset import ClockUnit
from aigm.session.settings import SettingPackError, load_setting_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "settings" / "brackenreach"

UNITS = (ClockUnit("round", 1), ClockUnit("stretch", 90), ClockUnit("shift", 2160))
THREATS_HERE = {"keep": Threat("Guards walk the halls.", "A patrol finds the party.")}


def _state(location: str = "cell") -> GameState:
    state = GameState()
    state.add(Entity("keep", "place", {"name": "The Keep", "scale": "location"}))
    state.add(Entity("cell", "place", {"name": "Cell", "scale": "area", "inside": "keep"}))
    state.add(Entity("road", "place", {"name": "Road", "scale": "location"}))
    state.scene.location = location
    return state


def _turn(state: GameState, rounds: int) -> tuple[GameState, str]:
    after = state.copy()
    after.clock += rounds
    deltas, line = threat_deltas(state, after, THREATS_HERE, UNITS)
    for delta in deltas:
        after = apply_delta(after, delta)
    return after, line


def test_the_threat_rises_with_time_spent_and_strikes_at_six() -> None:
    state, line = _turn(_state(), 0)  # inside the keep: the count starts at 1
    assert level(state, "keep") == 1 and "Level 1 of 6" in line
    state, _ = _turn(state, 10)  # a few rounds: no stretch, no rise
    assert level(state, "keep") == 1
    for expected in (2, 3, 4, 5):
        state, line = _turn(state, 90)  # a search or a rest: a stretch or more
        assert level(state, "keep") == expected
    assert threat_line(state, THREATS_HERE) == "Danger here: 5 of 6"
    state, line = _turn(state, 2160)  # a shift counts once, too
    assert "It strikes now: A patrol finds the party." in line
    assert level(state, "keep") == 1


def test_no_threat_away_from_the_place_or_without_one() -> None:
    state, line = _turn(_state("road"), 90)
    assert line == "" and THREATS not in (state.campaign or {})
    assert threat_line(state, THREATS_HERE) is None
    state, line = _turn(_state(), 90)
    assert threat_deltas(_state(), state, {}, UNITS) == ([], "")


def _threat_pack(tmp_path: Path, threat: str) -> Path:
    pack = tmp_path / "data" / "settings" / "brackenreach"
    shutil.copytree(SAMPLE, pack)
    text = (pack / "setting.toml").read_text()
    text = text.replace('id = "reedcross"\n', f'id = "reedcross"\nthreat = {threat}\n', 1)
    (pack / "setting.toml").write_text(text)
    return pack


def test_a_setting_place_may_carry_a_threat(tmp_path: Path) -> None:
    pack = load_setting_pack(
        _threat_pack(tmp_path, '{ text = "Bell thieves watch.", strikes = "They attack." }')
    )
    assert pack.threats == {"reedcross": Threat("Bell thieves watch.", "They attack.")}


def test_a_bad_threat_is_refused(tmp_path: Path) -> None:
    with pytest.raises(SettingPackError, match="reedcross threat needs text and strikes"):
        load_setting_pack(_threat_pack(tmp_path, '{ text = "Only half." }'))


def test_the_narrator_hears_the_threat_each_turn() -> None:
    usage = Usage(0, 0, 0.0)
    providers = Providers(
        FakeProvider([Completion('{"kind":"freeform"}', usage)]),
        FakeProvider([Completion("Torches gutter.", usage)]),
        FakeProvider([Completion('{"deltas": [], "scene": {}}', usage)]),
    )
    state = _state()
    state.add(Entity("pc", "character", {"name": "Ash"}))
    state.scene.present = ["pc"]
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(
            registry.load("simple_d6"), providers, memory, TurnPrompts.load(), "pc"
        )
        pipeline.threats = THREATS_HERE
        result = pipeline.run("I listen at the door.", state, 1)
    narrator = providers.narrator.calls[0].messages[-1]["content"]
    assert "Threat at The Keep: Guards walk the halls. Level 1 of 6" in narrator
    assert level(result.state, "keep") == 1


def test_a_tasks_time_raises_the_threat() -> None:
    """A task try's time cost counts, since the threat is reckoned after it."""
    import test_tasks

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


def test_a_failed_roll_or_its_worst_raises_the_threat() -> None:
    state, _ = _turn(_state(), 0)
    after = state.copy()
    deltas, _ = threat_deltas(state, after, THREATS_HERE, UNITS, 1)  # a failed roll
    for delta in deltas:
        after = apply_delta(after, delta)
    assert level(after, "keep") == 2
    worst = after.copy()
    worst.clock += 90  # a demon on a roll that took a stretch: two, not three
    deltas, _ = threat_deltas(after, worst, THREATS_HERE, UNITS, 2)
    for delta in deltas:
        worst = apply_delta(worst, delta)
    assert level(worst, "keep") == 4


def test_the_d20_ruleset_marks_a_failed_roll_as_a_setback() -> None:
    from aigm.dice import Dice
    from aigm.ruleset import Action

    rules = registry.load("d20", Path(__file__).resolve().parents[1] / "playtests/rules/sample")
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

    rules = registry.load("d20", Path(__file__).resolve().parents[1] / "playtests/rules/sample")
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

    rules = registry.load("d20", Path(__file__).resolve().parents[1] / "playtests/rules/sample")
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


def test_a_threat_never_strikes_without_a_turn_at_five_first() -> None:
    state = _state()
    state.campaign = {**(state.campaign or {}), THREATS: {"keep": 4}}
    threats = THREATS_HERE
    deltas, line = threat_deltas(
        state, state, threats, (), setback=2, sign="show a sign of it this turn"
    )
    for delta in deltas:
        state = apply_delta(state, delta)
    assert level(state, "keep") == 5
    assert "show a sign of it this turn" in line and "strikes now" not in line
    deltas, line = threat_deltas(state, state, threats, (), setback=1)
    assert "It strikes now" in line
