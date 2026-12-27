"""Old acquaintances come back on their own (D-147, issue #642)."""

from __future__ import annotations

import json
from pathlib import Path

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.returns import (
    DAYS_APART,
    LAST_DAY,
    _near,
    candidates,
    parted_deltas,
    return_deltas,
)

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
UNITS = registry.load("d20", SAMPLE).clock_units()
DAY = UNITS[-1].size


def _state(score: int = 0, last: int = 0, **attrs: object) -> GameState:
    state = GameState(scene=Scene("inn", ["pc"]))
    state.add(Entity("vale", "place", {"name": "Vale", "scale": "region"}))
    state.add(Entity("inn", "place", {"name": "Inn", "scale": "location", "inside": "vale"}))
    state.add(Entity("mill", "place", {"name": "Mill", "scale": "location", "inside": "vale"}))
    state.add(Entity("pc", "character", {"name": "Wren"}))
    hob = {
        "name": "Hob",
        "knows_player": {"how": "met"},
        "relationship": {"score": score, "lost": 0, "last_help": None, "defining": False},
        "last_place": "mill",
        LAST_DAY: last,
        **attrs,
    }
    state.add(Entity("hob", "character", hob))
    state.party = ["pc"]
    state.clock = DAYS_APART * DAY
    return state


def _first_hit(state: GameState) -> tuple[list, str, int]:
    for seed in range(60):
        deltas, line = return_deltas(state, ["pc"], UNITS, Dice(seed=seed), False)
        if line:
            return deltas, line, seed
    raise AssertionError("no return in 60 seeds")


def test_someone_seen_long_ago_can_return_and_yesterday_cannot() -> None:
    assert candidates(_state(), ["pc"], UNITS) == ["hob"]
    assert candidates(_state(last=DAYS_APART - 1), ["pc"], UNITS) == []
    deltas, line, seed = _first_hit(_state())
    assert "Hob, last with the party 7 days ago at Mill" in line
    again, line_again = return_deltas(_state(), ["pc"], UNITS, Dice(seed=seed), False)
    assert (again, line_again) == (deltas, line)  # replays


def test_at_most_one_a_day_and_none_in_a_fight_or_a_quiet_turn() -> None:
    state = _state()
    deltas, _, _ = _first_hit(state)
    state.campaign = deltas[0].value
    assert return_deltas(state, ["pc"], UNITS, Dice(seed=1), False) == ([], "")
    fight = _state()
    fight.fight = {"round": 1}
    assert return_deltas(fight, ["pc"], UNITS, Dice(seed=1), False) == ([], "")
    assert return_deltas(_state(), ["pc"], UNITS, Dice(seed=1), True) == ([], "")


def test_a_hostile_person_only_returns_as_a_grudge_and_the_dead_never() -> None:
    deltas, line, _ = _first_hit(_state(score=-80))
    assert "has not forgotten" in line
    assert any(d.path == "present" and d.value == "hob" for d in deltas)
    assert candidates(_state(dead=True), ["pc"], UNITS) == []


def test_word_moves_nobody() -> None:
    for seed in range(200):
        deltas, line = return_deltas(_state(), ["pc"], UNITS, Dice(seed=seed), False)
        if "sends word" in line:
            assert not any(d.path == "present" for d in deltas)
            return
    raise AssertionError("no word in 200 seeds")


def test_parting_saves_the_day() -> None:
    state = _state()
    state.clock = 3 * DAY
    (delta,) = parted_deltas(state, ["hob", "pc"], ["pc"], UNITS)
    assert (delta.target, delta.path, delta.value) == ("hob", LAST_DAY, 3)


def test_a_turn_offers_quiet_to_the_intent_and_a_quiet_turn_waits() -> None:
    usage = Usage(0, 0, 0.0)
    intent = FakeProvider([Completion('{"kind":"freeform","quiet":true}', usage)])
    narrator = FakeProvider([Completion("You rest by the fire.", usage)])
    extractor = FakeProvider([Completion(json.dumps({"deltas": []}), usage)])
    rs = registry.load("d20", SAMPLE)
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(
            rs, Providers(intent, narrator, extractor), memory, TurnPrompts.load(), "pc"
        )
        after = pipeline.run("I rest by the fire.", _state(), 1).state
    assert "quiet" in json.dumps(intent.calls[0].json_schema)
    assert "return_day" not in (after.campaign or {}) and "hob" not in after.scene.present


def test_a_meeting_needs_the_same_nearest_region_not_just_the_same_world() -> None:
    state = _state()
    state.add(Entity("world", "place", {"name": "World", "scale": "region"}))
    state.add(Entity("east", "place", {"name": "East", "scale": "region", "inside": "world"}))
    state.add(Entity("far", "place", {"name": "Far", "scale": "location", "inside": "east"}))
    state.entities["vale"].attrs["inside"] = "world"
    assert _near(state, "hob")  # the mill and the inn share the vale
    state.entities["hob"].attrs["last_place"] = "far"
    assert not _near(state, "hob")  # only the world is shared


def test_a_turn_without_an_answer_on_quiet_does_not_roll() -> None:
    usage = Usage(0, 0, 0.0)
    intent = FakeProvider([Completion('{"kind":"freeform"}', usage)])
    narrator = FakeProvider([Completion("You walk on.", usage)])
    extractor = FakeProvider([Completion(json.dumps({"deltas": []}), usage)])
    rs = registry.load("d20", SAMPLE)
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(
            rs, Providers(intent, narrator, extractor), memory, TurnPrompts.load(), "pc"
        )
        after = pipeline.run("I walk on.", _state(), 1).state
    assert "quiet" in intent.calls[0].json_schema["required"]
    assert "return_day" not in (after.campaign or {})
