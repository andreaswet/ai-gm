"""Captains who live their own lives (D-364, issue #1187)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aigm import registry
from aigm.coins import COINS
from aigm.core import Entity, GameState, Scene, apply_delta
from aigm.dice import Dice
from aigm.llm import Usage
from aigm.pipeline.extraction import extractor_entities, usual_here
from aigm.rulesets.d20_dr.world.captains import (
    AMBITIONS,
    CAPTAIN,
    CAPTAINS,
    MANY,
    ROSTER,
    TEMPERS,
    captain_lines,
    captain_slots,
    captains,
    captains_brief,
    in_port_deltas,
    light,
    new_captain,
    party_weight,
    risen_deltas,
    start_deltas,
)

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
DAY = RS.clock_units()[-1].size
LINES = captain_lines()
USAGE = Usage(0, 0, 0.0)
TAMSIN = {"name": "Tamsin Oake", "home": "beach", "temper": "bold", "ambition": "cause", "ship": 1}


def _names(count: int) -> str:
    """What the game master answers: ``count`` captains with tempers and wishes well mixed."""
    rows = [
        {
            "name": f"Cap {chr(65 + n // 26)}{chr(97 + n % 26)}",
            "home": ("beach", "hills")[n % 2],
            "temper": [*TEMPERS][n % 6],
            "ambition": [*AMBITIONS][n * 5 % 7 % 6],
            "ship": 1 + (n % 3 == 0),
        }
        for n in range(count)
    ]
    return json.dumps({CAPTAINS: rows})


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


def _sea(seed: int = 1, count: int = MANY) -> GameState:
    """The two captains of the setting and many light ones, on day 0."""
    state = _state()
    state.entities["hills"].attrs["market"] = {}
    dice = Dice(seed)
    state = _apply(state, start_deltas(state, 0)[0])
    return _apply(state, risen_deltas(_names(count), state, 0, dice)[0])


def test_a_setting_without_captains_is_left_alone() -> None:
    state = _state()
    for eid in ("ann", "bob"):
        del state.entities[eid].attrs[CAPTAIN]
    dice = Dice(1)
    assert start_deltas(state, 900) == ([], False)
    assert captains_brief(state, ["cook"], 900, LINES) == ("", [])
    assert not dice.log


def _with_news(*about: str) -> GameState:
    state = _state()
    news = [
        {"day": 5, "text": "Ann fought a duel.", "about": list(about)},
        {"day": 6, "text": "Bob is rich.", "about": ["bob"]},
    ]
    state.campaign = {CAPTAINS: {"day": 0, "news": news}}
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


def _roster(*rows: dict) -> tuple[GameState, list]:
    state = _state()
    deltas, bad = risen_deltas(json.dumps({CAPTAINS: [*rows]}), state, 0, Dice(3))
    return _apply(state, deltas), bad


def test_new_captains_stay_light_and_code_sets_the_bounds() -> None:
    state, bad = _roster({**TAMSIN, "silver": 99999, "crew": 900})
    assert not bad and "tamsin_oake" not in state.entities
    row = light(state)["tamsin_oake"]
    assert row["name"] == "Tamsin Oake" and row["home"] == "beach"
    assert row["crew"] <= 200 and row["silver"] < 5000 and "vision" not in row
    kept = extractor_entities(state, ())
    assert ROSTER not in kept and "Tamsin" not in json.dumps(kept)


@pytest.mark.parametrize(
    "change",
    [
        {"name": "ann"},
        {"name": "one two three four five six"},
        {"temper": "nice"},
        {"temper": ["bold"]},
        {"home": "atlantis"},
        {"home": ["beach"]},
        {"ship": 9},
    ],
)
def test_a_newcomer_code_can_not_use_is_refused(change: dict) -> None:
    state, bad = _roster({**TAMSIN, **change})
    assert bad and not light(state)


def test_the_answer_is_checked_and_there_are_never_too_many() -> None:
    assert risen_deltas("not json", _state(), 20, Dice(3))[1]
    state = _state()
    state.entities["hills"].attrs["market"] = {}
    deltas, bad = risen_deltas(_names(MANY), state, 0, Dice(1))
    assert len(deltas[0].value) - 1 == MANY - 2 and len(bad) == 2
    slots = captain_slots(_sea(), "")
    assert "- beach: Beach" in slots["ports"] and "Ann" in slots["living"]


def test_one_captain_at_a_time_can_be_met_in_their_port() -> None:
    state = _sea()
    friend = next(c for c, r in light(state).items() if r["home"] == "beach")
    light(state)[friend]["feels"]["ann"] = -100
    after = _apply(state, in_port_deltas(state))
    person = after.entities[friend]
    assert person.kind == "character" and person.attrs["home"] == "beach"
    assert friend in captains(after) and friend not in light(after)
    assert friend in usual_here(after, ["pc"]) and in_port_deltas(after) == []
    after.scene.location = "hills"
    assert in_port_deltas(after)


def test_the_party_counts_for_its_silver_and_its_ship() -> None:
    state = _state()
    assert party_weight(state, RS, ["pc"]) == 0
    state.entities["pc"].attrs[COINS] = {[*RS.coin_units()][0]: 10**6}
    assert party_weight(state, RS, ["pc"]) == 20


def test_a_pack_captain_is_checked() -> None:
    good = {"temper": "sly", "ambition": "rich", "vision": "a market"}
    assert new_captain(good)[1] is None
    for bad in (
        {"temper": "x"},
        {"ship": 4},
        {"crew": 999},
        {"feels": {"a": 101}},
        {"luck": 1},
        {"vision": " "},
    ):
        assert new_captain({**good, **bad})[1]
    assert new_captain("no")[1]


def test_the_count_starts_once_and_asks_for_captains_once_a_day() -> None:
    state = _state()
    state.campaign = {CAPTAINS: {"month": 3, "news": [], "rose": 20}}  # from before D-371
    deltas, wanted = start_deltas(state, 100)
    state = _apply(state, deltas)
    assert wanted and state.campaign[CAPTAINS] == {"day": 100, "news": [], "asked": 100}
    assert start_deltas(state, 100) == ([], False)
    assert start_deltas(state, 101)[1]


def test_the_narrator_gets_the_reason_the_secret_and_how_they_see_the_player() -> None:
    wrong = {"what": "Bob burned Ann's ship", "by": "bob", "good": False, "day": 1, "deed": "d1"}
    record = {**_captain(feels={"bob": -80}), "remembers": [wrong], "aim": "find Bob's cook"}
    record["life"] = [{"day": 1, "text": "Ann lost her sails"}]
    state = _state(ann=record, bob=_captain())
    secret = {"id": "d2", "what": "Ann robbed a friend", "knows": ["ann"], "secret": True}
    state.campaign = {CAPTAINS: {"day": 0, "news": [], "deeds": [secret]}}
    text, _ = captains_brief(state, ["ann"], 1, LINES, party=0)
    assert "hates Bob (Bob burned Ann's ship)" in text and "Ann lost her sails" in text
    assert "keeps this secret: Ann robbed a friend" in text and "find Bob's cook" in text
    assert "takes the player for nobody much" in text and "$" not in text
    assert not any(ch.isdigit() for ch in text)
    assert "robbed a friend" not in captains_brief(state, ["bob"], 1, LINES, party=0)[0]
