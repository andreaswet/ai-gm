"""Captains who live their own lives (D-364, issue #1187)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import Entity, GameState, Scene, apply_delta
from aigm.dice import BACKGROUND, Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts, replay
from aigm.pipeline.arrivals import arrival_deltas
from aigm.pipeline.captains import (
    CAPTAIN,
    CAPTAINS,
    MONTH,
    MONTHS_A_TURN,
    captain_lines,
    captains,
    captains_brief,
    live,
    new_captain,
    risen_deltas,
)
from aigm.pipeline.extraction import usual_here
from aigm.pipeline.returns import LAST_DAY, candidates

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
DAY = RS.clock_units()[-1].size
LINES = captain_lines()
USAGE = Usage(0, 0, 0.0)
NEWCOMER = {
    "name": "Tamsin Oake",
    "description": "A ship's girl grown up too soon.",
    "vision": "A harbour where nobody drowns alone.",
    "arrival": "Tamsin Oake has taken over a dead captain's sloop.",
    "temper": "bold",
    "ambition": "cause",
    "ship": 1,
    "tie": {"id": "ann", "kind": "friend", "why": "Ann pulled her out of the sea."},
}


def _captain(**more: object) -> dict:
    row = {"ship": 1, "temper": "bold", "ambition": "first", "vision": "a safe harbour", **more}
    record, why = new_captain(row)
    assert why is None
    return record


def _state(**records: dict) -> GameState:
    state = GameState(scene=Scene("beach", ["pc", "cook"]))
    state.add(Entity("beach", "place", {"name": "Beach", "scale": "location"}))
    state.add(Entity("hills", "place", {"name": "Hills", "scale": "location"}))
    state.add(Entity("pc", "character", {"name": "Wren"}))
    state.add(Entity("cook", "character", {"name": "Hob"}))
    for eid, record in (records or {"ann": _captain(), "bob": _captain(ship=2)}).items():
        state.add(Entity(eid, "character", {"name": eid.title(), "home": "beach", CAPTAIN: record}))
    state.party = ["pc"]
    return state


def _apply(state: GameState, deltas: list) -> GameState:
    for delta in deltas:
        state = apply_delta(state, delta)
    return state


def _years(state: GameState, years: int, seed: int, busy: tuple[str, ...] = ()) -> GameState:
    dice = Dice(seed)
    state = _apply(state, live(state, 0, busy, dice, LINES)[0])
    for year in range(1, years + 1):
        state = _apply(state, live(state, year * 12 * MONTH, busy, dice, LINES)[0])
    return state


def test_the_first_turn_starts_the_count_and_a_month_passes_once() -> None:
    state = _state()
    deltas, _ = live(state, 100, (), Dice(1), LINES)
    state = _apply(state, deltas)
    assert state.campaign[CAPTAINS] == {"month": 3, "news": [], "rose": 20}
    assert live(state, 119, (), Dice(1), LINES) == ([], False)
    state = _apply(state, live(state, 120, (), Dice(1), LINES)[0])
    assert state.campaign[CAPTAINS]["month"] == 4
    assert live(state, 120, (), Dice(1), LINES) == ([], False)


def test_a_setting_without_captains_is_left_alone() -> None:
    state = _state()
    for eid in ("ann", "bob"):
        del state.entities[eid].attrs[CAPTAIN]
    dice = Dice(1)
    assert live(state, 900, (), dice, LINES) == ([], False)
    assert captains_brief(state, ["cook"], 900, LINES) == ("", [])
    assert not dice.log


def test_the_same_seed_gives_the_same_years_in_the_background() -> None:
    assert _years(_state(), 5, 7).to_json() == _years(_state(), 5, 7).to_json()
    assert _years(_state(), 5, 7).to_json() != _years(_state(), 5, 8).to_json()
    dice = Dice(1)
    state = _apply(_state(), live(_state(), 0, (), dice, LINES)[0])
    live(state, 360, (), dice, LINES)
    assert dice.log and all(roll.label.startswith(BACKGROUND) for roll in dice.log)


def test_a_long_time_away_is_lived_a_year_a_turn() -> None:
    state = _apply(_state(), live(_state(), 0, (), Dice(1), LINES)[0])
    state = _apply(state, live(state, 30 * MONTH, (), Dice(1), LINES)[0])
    assert state.campaign[CAPTAINS]["month"] == MONTHS_A_TURN
    state = _apply(state, live(state, 30 * MONTH, (), Dice(1), LINES)[0])
    assert state.campaign[CAPTAINS]["month"] == 2 * MONTHS_A_TURN


def test_a_captain_with_the_party_neither_acts_nor_is_acted_on() -> None:
    foes = {"ann": _captain(feels={"bob": -90}), "bob": _captain(ship=2, silver=5000)}
    for seed in range(10):
        after = _years(_state(**foes), 3, seed, busy=("bob",))
        assert after.entities["bob"].attrs == _state(**foes).entities["bob"].attrs


def test_somebody_new_can_still_come_when_every_captain_is_gone() -> None:
    state = _years(_state(ann=_captain()), 0, 1)
    state.entities["ann"].attrs[CAPTAIN]["gone"] = "left"
    wanted = False
    for year in range(1, 11):
        deltas, more = live(state, year * 12 * MONTH, (), Dice(year), LINES)
        state, wanted = _apply(state, deltas), wanted or more
    assert wanted and not captains(state)
    assert state.campaign[CAPTAINS]["month"] == 120
    risen, why = risen_deltas(json.dumps(NEWCOMER), state, 3600, Dice(1))
    assert why is None and len(captains(_apply(state, risen))) == 1


def test_the_dead_stay_dead_and_only_captains_change() -> None:
    fell = False
    for seed in range(30):
        state = _years(_state(), 10, seed)
        for eid in ("pc", "cook", "beach", "hills"):
            assert state.entities[eid].attrs == _state().entities[eid].attrs
        for eid in ("ann", "bob"):
            attrs = state.entities[eid].attrs
            record = attrs[CAPTAIN]
            assert 0 <= record["ship"] <= 3 and record["crew"] >= 0 and record["silver"] >= 0
            if attrs.get("dead"):
                fell = True
                later = _years(state, 1, seed + 1)
                assert later.entities[eid].attrs[CAPTAIN] == record
                assert eid not in captains(state)
    assert fell


def test_old_enemies_settle_it_and_it_becomes_news() -> None:
    foes = {"ann": _captain(feels={"bob": -100}), "bob": _captain(feels={"ann": -100})}
    texts = [
        n["text"]
        for seed in range(10)
        for n in _years(_state(**foes), 1, seed).campaign[CAPTAINS]["news"]
    ]
    assert any("Ann and Bob" in t or "Bob and Ann" in t for t in texts)
    assert not any("$" in t for t in texts)


def _with_news(*about: str) -> GameState:
    state = _state()
    news = [
        {"day": 5, "text": "Ann fought a duel.", "about": list(about)},
        {"day": 6, "text": "Bob is rich.", "about": ["bob"]},
    ]
    state.campaign = {CAPTAINS: {"month": 0, "news": news}}
    return state


def test_news_is_heard_once_and_one_a_day_where_people_would_know() -> None:
    state = _with_news("ann")
    text, deltas = captains_brief(state, ["cook"], 10, LINES)
    assert "Ann fought a duel." in text and "Bob is rich." not in text
    state = _apply(state, deltas)
    assert captains_brief(state, ["cook"], 10, LINES) == ("", [])
    assert "Bob is rich." in captains_brief(state, ["cook"], 11, LINES)[0]
    assert captains_brief(_with_news("ann"), [], 10, LINES) == ("", [])  # nobody to tell it
    away = _with_news("ann")
    away.scene.location = "hills"
    assert captains_brief(away, ["cook"], 10, LINES) == ("", [])
    away.entities["hills"].attrs["market"] = {}
    assert "Ann fought" in captains_brief(away, ["cook"], 10, LINES)[0]


def test_a_captain_who_is_here_is_described_without_numbers() -> None:
    state = _state(ann=_captain(feels={"bob": -80}), bob=_captain())
    text, _ = captains_brief(state, ["ann"], 1, LINES)
    assert "Ann" in text and "hates Bob" in text and "a small ship" in text
    assert not any(ch.isdigit() for ch in text)


def test_a_newcomer_becomes_a_person_with_bounds_set_by_code() -> None:
    state = _with_news("ann")
    row = {**NEWCOMER, "ship": 3, "silver": 99999, "crew": 900}
    deltas, why = risen_deltas(json.dumps(row), state, 20, Dice(3))
    assert why is None
    after = _apply(state, deltas)
    person = after.entities["tamsin_oake"]
    assert person.kind == "character" and person.attrs["home"] == "beach"
    record = person.attrs[CAPTAIN]
    assert record["ship"] == 1 and record["crew"] <= 80 and record["silver"] <= 600
    assert record["feels"] == {"ann": 50}
    assert after.entities["ann"].attrs[CAPTAIN]["feels"]["tamsin_oake"] == 50
    assert after.campaign[CAPTAINS]["news"][-1]["text"] == NEWCOMER["arrival"]


@pytest.mark.parametrize(
    "change",
    [
        {"name": "ann"},
        {"temper": "nice"},
        {"temper": ["bold"]},
        {"vision": ""},
        {"description": "word " * 41},
    ],
)
def test_a_newcomer_code_can_not_use_is_refused(change: dict) -> None:
    state = _with_news("ann")
    assert risen_deltas(json.dumps({**NEWCOMER, **change}), state, 20, Dice(3))[1]
    assert risen_deltas("not json", state, 20, Dice(3))[1]


def test_a_pack_captain_is_checked() -> None:
    good = {"temper": "sly", "ambition": "rich", "vision": "a market"}
    assert new_captain(good)[1] is None
    for bad in ({"temper": "x"}, {"ship": 4}, {"crew": 999}, {"feels": {"a": 101}}, {"luck": 1}):
        assert new_captain({**good, **bad})[1]
    assert new_captain("no")[1]


def test_a_turn_lives_the_months_invents_a_newcomer_and_replays() -> None:
    for seed in range(1, 60):
        state = _state()
        state.clock = 14 * MONTH * DAY
        state.campaign = {CAPTAINS: {"month": 2, "news": []}}
        before = GameState.from_json(json.loads(json.dumps(state.to_json())))
        with MemoryStore(":memory:") as memory:
            providers = Providers(
                FakeProvider([Completion('{"kind":"freeform"}', USAGE)]),
                FakeProvider([Completion("The fire crackles.", USAGE)]),
                FakeProvider([Completion('{"deltas":[]}', USAGE)]),
                prep=FakeProvider(
                    [Completion("{}", USAGE), Completion(json.dumps(NEWCOMER), USAGE)]
                ),
            )
            pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
            result = pipeline.run("I listen.", state, seed)
        if "tamsin_oake" in result.state.entities:
            break
    else:
        pytest.fail("no newcomer in sixty years")
    assert result.state.campaign[CAPTAINS]["month"] == 14
    with MemoryStore(":memory:") as scratch:
        again = replay(
            result.event, before, ruleset=RS, memory=scratch, prompts=TurnPrompts.load(),
            player_id="pc",
        )  # fmt: skip
    assert again.state.to_json() == result.state.to_json()


def test_a_captain_who_retires_is_met_no_more() -> None:
    state = _years(_state(ann=_captain(ambition="rich", silver=20_000)), 0, 1)
    ann = state.entities["ann"].attrs
    ann |= {"knows_player": True, LAST_DAY: 0}
    state.add(Entity("job", "job", {"title": "Oars", "giver": "ann", "status": "accepted"}))
    state.clock = 400 * DAY
    units = RS.clock_units()
    row = {"arrivals": [{"label": "Ann", "id": "ann"}]}
    assert usual_here(state, ["pc"]) == ["ann"] == candidates(state, ["pc"], units)
    assert arrival_deltas(row, state, ["pc"])[0]
    state = _apply(state, live(state, MONTH, (), Dice(1), LINES)[0])
    assert state.entities["ann"].attrs[CAPTAIN]["gone"] == "retired"
    assert usual_here(state, ["pc"]) == [] == candidates(state, ["pc"], units)
    assert not arrival_deltas(row, state, ["pc"])[0]
    assert state.entities["job"].attrs["status"] == "failed"


def test_a_captain_the_story_kills_leaves_the_sea() -> None:
    state = _apply(_state(), live(_state(), 0, (), Dice(1), LINES)[0])
    state.entities["ann"].attrs["dead"] = True
    kept = state.entities["ann"].attrs[CAPTAIN]
    assert _years(state, 3, 2).entities["ann"].attrs[CAPTAIN] == kept
