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
