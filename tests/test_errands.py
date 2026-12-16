"""Companions sent off on errands (D-149, issue #644)."""

from __future__ import annotations

import json
from pathlib import Path

from aigm import registry
from aigm.core import SCENE_TARGET, Entity, GameState, Scene, apply_delta
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.companions import BOND, COMPANION, LADDER
from aigm.pipeline.errands import (
    ERRAND,
    errand_deltas,
    errand_fields,
    errand_upkeep,
    errands_brief,
)
from aigm.pipeline.returns import candidates
from aigm.ruleset import Errands, StateDelta

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
DR_SAMPLE = SAMPLE.parent / "d20_dr-sample"
RS = registry.load("d20", SAMPLE)
UNITS = RS.clock_units()
DAY = UNITS[-1].size
SAY = "Brin, go ask around the market about the stolen bell."
SEND = {
    "who": "brin",
    "kind": "ask",
    "what": "ask about the stolen bell",
    "where": "the market",
    "place": "market",
    "quote": "go ask around the market",
}


def _state(step: int = 0) -> GameState:
    state = GameState(scene=Scene("inn", ["pc", "brin", "ox"]))
    state.add(Entity("inn", "place", {"name": "Inn", "scale": "location"}))
    state.add(Entity("market", "place", {"name": "Market", "scale": "location"}))
    state.add(Entity("pc", "character", RS.new_character({"name": "Wren"})))
    brin = RS.new_character({"name": "Brin"})
    bond = {"agreed_by": "pc", "approves": "a", "disapproves": "b", "goal": "c", "step": step}
    brin.update({COMPANION: True, BOND: bond})
    state.add(Entity("brin", "character", brin))
    state.add(Entity("ox", "character", {"name": "Ox"}))
    state.party = ["pc"]
    return state


def _apply(state: GameState, deltas: list) -> GameState:
    for delta in deltas:
        state = apply_delta(state, delta)
    return state


def _sent(state: GameState | None = None) -> GameState:
    state = state or _state()
    deltas, bad = errand_deltas({"errands": [SEND]}, state, RS, UNITS, ["pc"], SAY, "")
    assert bad == []
    return _apply(state, deltas)


def test_rulesets_roll_errands() -> None:
    assert isinstance(RS, Errands)
    assert isinstance(registry.load("d20_dr", DR_SAMPLE), Errands)
    assert not isinstance(registry.load("simple_d6"), Errands)


def test_sending_a_companion_takes_them_away_with_a_return_day() -> None:
    assert "errands" in errand_fields(_state(), RS, ["pc"])
    state = _sent()
    assert "brin" not in state.scene.present
    assert state.entities["brin"].attrs[ERRAND]["due"] == DAY
    assert "Brin is away: ask about the stolen bell (the market)" in errands_brief(state, UNITS)


def test_only_a_willing_companion_with_the_players_words_can_go() -> None:
    cases = [
        (_state(), {**SEND, "who": "ox"}, SAY, "not a companion or a hire"),
        (_state(), SEND, "I wait.", "quote not in the player's words"),
        (_state(), {**SEND, "kind": "steal"}, SAY, "unknown kind of errand"),
        (_state(LADDER.index("refuses to take part")), SEND, SAY, "refuses to take part"),
    ]
    for state, row, said, why in cases:
        deltas, bad = errand_deltas({"errands": [row]}, state, RS, UNITS, ["pc"], said, "")
        assert deltas == [] and bad[0][1] == why


def test_the_result_is_rolled_when_the_day_comes_and_the_same_on_replay() -> None:
    state = _sent()
    early, _ = errand_upkeep(state, RS, Dice(seed=1), UNITS)
    assert early == []
    state.clock = DAY
    first = errand_upkeep(state, RS, Dice(seed=1), UNITS)
    assert first == errand_upkeep(state, RS, Dice(seed=1), UNITS)
    deltas, text = first
    assert "Brin" in text and deltas


def _held() -> GameState:
    state = _sent()
    state.clock = DAY
    for seed in range(400):
        deltas, text = errand_upkeep(state, RS, Dice(seed=seed), UNITS)
        if "held" in text:
            return _apply(state, deltas)
    raise AssertionError("no held errand in 400 seeds")


def test_a_held_companion_stays_held_until_freed_where_they_are_held() -> None:
    held = _held()
    assert held.entities["brin"].attrs[ERRAND]["held"] is True
    held.clock = 10 * DAY
    assert errand_upkeep(held, RS, Dice(seed=2), UNITS) == ([], "")
    freed = {"freed": [{"who": "brin", "how": "coin", "quote": "the jailer takes the coin"}]}
    text = "At the gate the jailer takes the coin and lets Brin go."
    assert "freed" not in errand_fields(held, RS, ["pc"])  # the party is not at the market
    deltas, bad = errand_deltas(freed, held, RS, UNITS, ["pc"], "", text)
    assert deltas == [] and bad[0][1] == "not held here"
    held.scene.location = "market"
    assert "freed" in errand_fields(held, RS, ["pc"])
    deltas, bad = errand_deltas(freed, held, RS, UNITS, ["pc"], "", text)
    after = _apply(held, deltas)
    assert bad == [] and after.entities["brin"].attrs.get(ERRAND) is None
    assert "brin" in after.scene.present


def test_a_turn_sends_brin_off_and_the_narration_cannot_keep_them() -> None:
    usage = Usage(0, 0, 0.0)
    report = {"deltas": [], "errands": [SEND], "scene": {"arrived": []}}
    intent = FakeProvider([Completion('{"kind":"freeform"}', usage)] * 2)
    narrator = FakeProvider([Completion("Brin nods and heads for the market.", usage)] * 2)
    extractor = FakeProvider([Completion(json.dumps(report), usage)] * 2)
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(
            RS, Providers(intent, narrator, extractor), memory, TurnPrompts.load(), "pc"
        )
        after = pipeline.run(SAY, _state(), 1).state
        assert "errands" in json.dumps(extractor.calls[0].json_schema)
        assert "brin" not in after.scene.present
        assert after.entities["brin"].attrs[ERRAND]["what"] == "ask about the stolen bell"
        pipeline.run("I order a drink.", after, 2)
    assert "Brin is away" in narrator.calls[1].messages[-1]["content"]


def test_without_a_place_id_they_are_held_where_they_set_out_from() -> None:
    state = _state()
    row = {k: v for k, v in SEND.items() if k != "place"}
    deltas, _ = errand_deltas({"errands": [row]}, state, RS, UNITS, ["pc"], SAY, "")
    assert _apply(state, deltas).entities["brin"].attrs[ERRAND]["place"] == "inn"


def test_someone_the_narration_already_walked_off_can_still_be_sent() -> None:
    state = _state()
    state = _apply(state, [StateDelta("remove", SCENE_TARGET, "present", "brin")])
    deltas, bad = errand_deltas(
        {"errands": [SEND]}, state, RS, UNITS, ["pc"], SAY, "", ["pc", "brin"]
    )
    assert bad == [] and [d.path for d in deltas] == [ERRAND]


def test_someone_away_does_not_come_back_as_an_old_acquaintance() -> None:
    state = _sent()
    state.entities["brin"].attrs.update({"knows_player": {"how": "met"}, "last_day": 0})
    state.clock = 30 * DAY
    assert "brin" not in candidates(state, ["pc"], UNITS)


def test_a_refusing_companion_walked_off_by_the_narration_still_refuses() -> None:
    state = _state(LADDER.index("refuses to take part"))
    state = _apply(state, [StateDelta("remove", SCENE_TARGET, "present", "brin")])
    deltas, bad = errand_deltas(
        {"errands": [SEND]}, state, RS, UNITS, ["pc"], SAY, "", ["pc", "brin"]
    )
    assert deltas == [] and bad[0][1] == "refuses to take part"


def test_someone_already_away_cannot_be_sent_again() -> None:
    held = _held()
    held = _apply(held, [StateDelta("add", SCENE_TARGET, "present", "brin")])  # a wrong report
    deltas, bad = errand_deltas({"errands": [SEND]}, held, RS, UNITS, ["pc"], SAY, "")
    assert deltas == [] and bad[0][1] == "already away on an errand"
