"""Old acquaintances come back on their own (D-147, issue #642)."""

from __future__ import annotations

import json
from pathlib import Path

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage, load_fragment
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.deeds import REMEMBERS
from aigm.pipeline.moments import SHARED
from aigm.pipeline.returns import (
    DAYS_APART,
    LAST_DAY,
    _near,
    candidates,
    parted_deltas,
    return_deltas,
)

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
DEED = load_fragment("deed_back", 1)
LINES = (DEED, load_fragment("shared_back", 1))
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
        deltas, line = return_deltas(state, ["pc"], UNITS, Dice(seed=seed), False, *LINES)
        if line:
            return deltas, line, seed
    raise AssertionError("no return in 60 seeds")


def test_someone_seen_long_ago_can_return_and_yesterday_cannot() -> None:
    assert candidates(_state(), ["pc"], UNITS) == ["hob"]
    assert candidates(_state(last=DAYS_APART - 1), ["pc"], UNITS) == []
    deltas, line, seed = _first_hit(_state())
    assert "Hob, last with the party 7 days ago at Mill" in line
    again, line_again = return_deltas(_state(), ["pc"], UNITS, Dice(seed=seed), False, *LINES)
    assert (again, line_again) == (deltas, line)  # replays


def test_at_most_one_a_day_and_none_in_a_fight_or_a_quiet_turn() -> None:
    state = _state()
    deltas, _, _ = _first_hit(state)
    state.campaign = deltas[0].value
    assert return_deltas(state, ["pc"], UNITS, Dice(seed=1), False, *LINES) == ([], "")
    fight = _state()
    fight.fight = {"round": 1}
    assert return_deltas(fight, ["pc"], UNITS, Dice(seed=1), False, *LINES) == ([], "")
    assert return_deltas(_state(), ["pc"], UNITS, Dice(seed=1), True, *LINES) == ([], "")


def test_a_hostile_person_only_returns_as_a_grudge_and_the_dead_never() -> None:
    deltas, line, _ = _first_hit(_state(score=-80))
    assert "has not forgotten" in line
    assert any(d.path == "present" and d.value == "hob" for d in deltas)
    assert candidates(_state(dead=True), ["pc"], UNITS) == []


def test_word_moves_nobody() -> None:
    for seed in range(200):
        deltas, line = return_deltas(_state(), ["pc"], UNITS, Dice(seed=seed), False, *LINES)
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


def _deed(what: str = "You burned my boat.", good: bool = False, at: int = 0) -> dict:
    return {"what": what, "good": good, "at": at * DAY, "turn": 1}


def _years_on(state: GameState, days: int = 400) -> GameState:
    state.clock = days * DAY
    return state


def _kept(deltas: list, who: str) -> list:
    return next(d.value for d in deltas if (d.target, d.path) == (who, REMEMBERS))


def test_a_wrong_comes_back_after_a_year_as_a_grudge_and_only_once() -> None:
    # Hob likes the player again, yet the boat is what brings him.
    state = _years_on(_state(score=40, **{REMEMBERS: [_deed()]}))
    deltas, line, _ = _first_hit(state)
    assert "has not forgotten" in line and "You burned my boat." in line
    assert "a wrong to them, about 13 months ago" in line
    assert _kept(deltas, "hob") == [{**_deed(), "repaid": True}]
    state.entities["hob"].attrs[REMEMBERS] = _kept(deltas, "hob")
    assert "burned" not in _first_hit(state)[1]


def test_a_good_turn_comes_back_and_the_oldest_deed_goes_first() -> None:
    kept = [_deed("You fed us.", good=True), _deed(at=100)]
    deltas, line, _ = _first_hit(_years_on(_state(**{REMEMBERS: kept}), 1100))
    assert "a good turn to them, about 3 years ago" in line and "has not forgotten" not in line
    assert [m.get("repaid") for m in _kept(deltas, "hob")] == [True, None]


def test_a_grudge_is_never_told_as_a_good_turn_and_a_fresh_deed_waits() -> None:
    state = _years_on(_state(score=-80, **{REMEMBERS: [_deed("You fed us.", good=True)]}))
    assert "fed" not in _first_hit(state)[1]
    state = _years_on(_state(**{REMEMBERS: [_deed(at=395)]}))
    assert "boat" not in _first_hit(state)[1]


def _dead_friend(**hob: object) -> GameState:
    state = _years_on(_state(**hob))
    ann = {"name": "Ann", "dead": True, "knows_player": {"how": "met"}, REMEMBERS: [_deed()]}
    state.add(Entity("ann", "character", ann))
    return state


def test_somebody_close_to_the_dead_takes_it_up() -> None:
    for ties in ({"sheet": {"link": "ann"}}, {"captain": {"feels": {"ann": 50}}}):
        deltas, line, _ = _first_hit(_dead_friend(**ties))
        assert "a wrong to Ann, who is dead and was close to them, about" in line
        assert _kept(deltas, "ann")[0]["repaid"] is True
    assert "burned" not in _first_hit(_dead_friend())[1]
    assert "burned" not in _first_hit(_dead_friend(captain={"feels": {"ann": 10}}))[1]


def test_who_has_a_deed_open_comes_sooner_than_the_others() -> None:
    state = _years_on(_state(**{REMEMBERS: [_deed()]}))
    for n in range(9):
        other = {"name": f"Other {n}", "knows_player": {"how": "met"}, LAST_DAY: 0}
        state.add(Entity(f"other{n}", "character", other))
    lines = [
        return_deltas(state, ["pc"], UNITS, Dice(seed=s), False, *LINES)[1] for s in range(300)
    ]
    told = [line for line in lines if line]
    assert 0.4 < sum("Hob" in line for line in told) / len(told) < 0.7


def test_a_turn_brings_the_deed_back_and_offers_it_once() -> None:
    usage = Usage(0, 0, 0.0)
    for seed in range(60):
        narrator = FakeProvider([Completion("Hob is at the door.", usage)])
        with MemoryStore(":memory:") as memory:
            providers = Providers(
                FakeProvider([Completion('{"kind":"freeform","quiet":false}', usage)]),
                narrator,
                FakeProvider([Completion('{"deltas": []}', usage)]),
            )
            rs = registry.load("d20", SAMPLE)
            pipeline = TurnPipeline(rs, providers, memory, TurnPrompts.load(), "pc")
            state = _years_on(_state(**{REMEMBERS: [_deed()]}))
            after = pipeline.run("I open the door.", state, seed).state
        if "Why they come" in str(narrator.calls):
            break
    else:
        raise AssertionError("no return in 60 seeds")
    assert after.entities["hob"].attrs[REMEMBERS][0]["repaid"] is True
    assert "If this moment gives them" not in str(narrator.calls)  # not offered twice


def test_what_they_went_through_together_may_come_up_but_not_in_a_grudge() -> None:
    row = {"what": "You held the bridge with Hob.", "at": 0, "turn": 1}
    assert '"You held the bridge with Hob."' in _first_hit(_state(**{SHARED: [row]}))[1]
    assert "bridge" not in _first_hit(_state(score=-80, **{SHARED: [row]}))[1]
