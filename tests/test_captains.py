"""Captains who live their own lives (D-364, issue #1187)."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest

from aigm import registry
from aigm.coins import COINS
from aigm.core import Entity, GameState, Scene, apply_delta
from aigm.dice import BACKGROUND, Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts, replay
from aigm.pipeline.arrivals import arrival_deltas
from aigm.pipeline.captain_memory import lived, open_memory, remember
from aigm.pipeline.captains import (
    AMBITIONS,
    CAPTAIN,
    CAPTAINS,
    MANY,
    ROSTER,
    ROUND,
    ROUNDS_A_TURN,
    TEMPERS,
    _Life,
    captain_lines,
    captain_slots,
    captain_weight,
    captains,
    captains_brief,
    in_port_deltas,
    light,
    live,
    new_captain,
    party_weight,
    risen_deltas,
)
from aigm.pipeline.deeds import REMEMBERS, memory_lines
from aigm.pipeline.extraction import extractor_entities, usual_here
from aigm.pipeline.returns import LAST_DAY, candidates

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


def _days(state: GameState, days: int, seed: int, busy: tuple[str, ...] = ()) -> GameState:
    dice, start = Dice(seed), state.campaign and state.campaign[CAPTAINS]["lived"] * ROUND
    state = _apply(state, live(state, start or 0, busy, dice, LINES)[0])
    for day in range((start or 0) + 30, (start or 0) + days + 1, 30):
        state = _apply(state, live(state, day, busy, dice, LINES)[0])
    return state


def _sea(seed: int = 1, count: int = MANY) -> GameState:
    """The two captains of the setting and many light ones, on day 0."""
    state = _state()
    state.entities["hills"].attrs["market"] = {}
    dice = Dice(seed)
    state = _apply(state, live(state, 0, (), dice, LINES)[0])
    return _apply(state, risen_deltas(_names(count), state, 0, dice, LINES)[0])


def _life(day: int = 0, met: tuple[str, ...] = (), **records: dict) -> _Life:
    names = {c: c.title() for c in records}
    return _Life(records, names, LINES, Dice(1), day=day, met=met)


def test_the_first_turn_starts_the_count_and_a_few_days_pass_once() -> None:
    state = _state()
    deltas, wanted = live(state, 100, (), Dice(1), LINES)
    state = _apply(state, deltas)
    assert wanted and state.campaign[CAPTAINS] == {"lived": 33, "news": [], "asked": 100}
    assert live(state, 100, (), Dice(1), LINES) == ([], False)  # asked once a day
    assert live(state, 101, (), Dice(1), LINES)[1]
    state = _apply(state, live(state, 102, (), Dice(1), LINES)[0])
    assert state.campaign[CAPTAINS]["lived"] == 34


def test_a_campaign_from_before_counts_its_days_anew() -> None:
    state = _state()
    state.campaign = {CAPTAINS: {"month": 3, "news": [], "rose": 20}}
    state = _apply(state, live(state, 100, (), Dice(1), LINES)[0])
    assert state.campaign[CAPTAINS] == {"lived": 33, "news": [], "asked": 100}
    assert state.entities["ann"].attrs[CAPTAIN] == _captain()


def test_a_setting_without_captains_is_left_alone() -> None:
    state = _state()
    for eid in ("ann", "bob"):
        del state.entities[eid].attrs[CAPTAIN]
    dice = Dice(1)
    assert live(state, 900, (), dice, LINES) == ([], False)
    assert captains_brief(state, ["cook"], 900, LINES) == ("", [])
    assert not dice.log


def test_the_same_seed_gives_the_same_years_in_the_background() -> None:
    assert _days(_sea(), 90, 7).to_json() == _days(_sea(), 90, 7).to_json()
    assert _days(_sea(), 90, 7).to_json() != _days(_sea(), 90, 8).to_json()
    dice = Dice(1)
    state = _apply(_state(), live(_state(), 0, (), dice, LINES)[0])
    live(state, 60, (), dice, LINES)
    assert len(dice.log) == 1 and all(roll.label.startswith(BACKGROUND) for roll in dice.log)


def test_a_long_time_away_is_lived_a_season_a_turn() -> None:
    state = _apply(_state(), live(_state(), 0, (), Dice(1), LINES)[0])
    for turn in (1, 2):
        state = _apply(state, live(state, 90 * ROUND, (), Dice(1), LINES)[0])
        assert state.campaign[CAPTAINS]["lived"] == turn * ROUNDS_A_TURN


def test_a_captain_with_the_party_neither_acts_nor_is_acted_on() -> None:
    foes = {"ann": _captain(feels={"bob": -90}), "bob": _captain(ship=2, silver=5000)}
    for seed in range(10):
        after = _days(_state(**foes), 90, seed, busy=("bob",))
        assert after.entities["bob"].attrs == _state(**foes).entities["bob"].attrs


def test_the_dead_stay_dead_and_only_captains_change() -> None:
    fell = False
    for seed in range(30):
        state = _days(_state(), 360, seed)
        for eid in ("pc", "cook", "beach", "hills"):
            assert state.entities[eid].attrs == _state().entities[eid].attrs
        for eid in ("ann", "bob"):
            attrs = state.entities[eid].attrs
            record = attrs[CAPTAIN]
            assert 0 <= record["ship"] <= 3 and record["crew"] >= 0 and record["silver"] >= 0
            if attrs.get("dead"):
                fell = True
                later = _days(state, 30, seed + 1)
                assert later.entities[eid].attrs[CAPTAIN] == record
                assert eid not in captains(state)
    assert fell


def test_news_is_only_about_captains_the_player_has_dealt_with() -> None:
    foes = {"ann": _captain(feels={"bob": -100}), "bob": _captain(feels={"ann": -100})}
    for met in ((), ("ann",)):
        texts = []
        for seed in range(10):
            state = _state(**foes)
            for eid in met:
                state.entities[eid].attrs["knows_player"] = {"how": "met"}
            texts += [n["text"] for n in _days(state, 60, seed).campaign[CAPTAINS]["news"]]
        assert bool(texts) == bool(met)
        assert not any("Bob" in t or "$" in t for t in texts)
    assert any("another captain" in t for t in texts)


def _with_news(*about: str) -> GameState:
    state = _state()
    news = [
        {"day": 5, "text": "Ann fought a duel.", "about": list(about)},
        {"day": 6, "text": "Bob is rich.", "about": ["bob"]},
    ]
    state.campaign = {CAPTAINS: {"lived": 0, "news": news}}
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
    deltas, bad = risen_deltas(json.dumps({CAPTAINS: [*rows]}), state, 0, Dice(3), LINES)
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
    assert risen_deltas("not json", _state(), 20, Dice(3), LINES)[1]
    state = _state()
    state.entities["hills"].attrs["market"] = {}
    deltas, bad = risen_deltas(_names(MANY), state, 0, Dice(1), LINES)
    assert len(deltas[0].value) - 1 == MANY - 2 and len(bad) == 2
    slots = captain_slots(_sea(), "")
    assert "- beach: Beach" in slots["ports"] and "Ann" in slots["living"]


def test_the_first_ones_have_a_past_and_the_settings_captains_have_none_of_it() -> None:
    state = _sea()
    assert state.entities["ann"].attrs[CAPTAIN] == _captain()
    lives = [r for r in light(state).values() if r.get("life")]
    assert len(lives) > len(light(state)) / 2
    assert state.campaign[CAPTAINS]["news"] == []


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


def test_a_wrong_is_remembered_with_its_reason_and_settled_once() -> None:
    life = _life(10, ann=_captain(), bob=_captain(ship=2, silver=1000))
    life.wrong("bob", "ann", "robbed", 90, "")
    ann = life.all["ann"]
    (memory,) = ann["remembers"]
    assert memory["by"] == "bob" and "a lot of silver" in memory["what"]
    assert open_memory(ann, ["bob"], 12, good=False) is None  # not the next day
    assert open_memory(ann, ["bob"], 20, good=False) is memory
    life.score("ann", "bob", memory)
    assert open_memory(ann, ["bob"], 20, good=False) is None
    assert ann["feels"]["bob"] >= -20


def test_word_of_a_deed_reaches_friends_and_a_secret_does_not() -> None:
    crew = {
        "ann": _captain(silver=900),
        "bob": _captain(feels={"cat": 80}),
        "cat": _captain(feels={"bob": 80}),
        "dee": _captain(feels={"ann": 60}),
        "eve": _captain(),
    }
    life = _life(1, **crew)
    life.unseen("bob", "ann", 90)
    for _ in range(20):
        life.spread()
    assert life.talk[0]["knows"] == ["bob", "cat"]
    assert not life.all["ann"].get("remembers") and "bob" not in life.all["dee"]["feels"]
    life.all["cat"]["feels"]["bob"] = -50  # a lost friend tells
    for _ in range(20):
        life.spread()
    assert life.all["ann"]["remembers"][0]["by"] == "bob"
    assert life.all["dee"]["feels"]["bob"] < 0
    assert "eve" not in life.talk[0]["knows"]  # it is nothing to them


def test_a_dead_captains_wrong_passes_to_the_closest_friend() -> None:
    life = _life(20, ann=_captain(), bob=_captain(), cat=_captain(feels={"ann": 70}))
    remember(life.all["ann"], "Bob burned Ann's ship", "bob", False, 1)
    life.lose("ann", "sunk")
    assert life.all["cat"]["remembers"][0]["what"] == "Bob burned Ann's ship"
    alone = _life(20, ann=_captain(), bob=_captain(), cat=_captain())
    remember(alone.all["ann"], "Bob burned Ann's ship", "bob", False, 1)
    alone.lose("ann", "sunk")
    assert "remembers" not in alone.all["cat"]


def _wronged(silver: int) -> GameState:
    """Ann remembers a wrong of the player's, and Bob trusts her."""
    state = _state(ann=_captain(silver=silver), bob=_captain(feels={"ann": 90}))
    state.entities["ann"].attrs |= {
        "knows_player": {"how": "met"},
        REMEMBERS: [{"what": "You burned my boat.", "good": False, "at": 0, "turn": 1}],
    }
    state.clock = 10 * DAY
    state.campaign = {CAPTAINS: {"lived": 0, "news": []}}
    return state


def test_a_captain_talks_of_what_the_player_did_and_the_others_listen() -> None:
    told = 0
    for seed in range(30):
        state = _wronged(300)
        after = _apply(state, live(state, 10, (), Dice(seed), LINES, 200, DAY)[0])
        if after.entities["ann"].attrs[REMEMBERS][0].get("repaid"):
            told += 1
            assert after.entities["bob"].attrs["relationship"]["score"] < 0
            assert any("You burned my boat." in n["text"] for n in after.campaign[CAPTAINS]["news"])
        # One who counts for more than the party keeps it for the day they meet.
        strong = _apply(state, live(state, 10, (), Dice(seed), LINES, 0, DAY)[0])
        assert strong.entities["ann"].attrs[REMEMBERS] == state.entities["ann"].attrs[REMEMBERS]
    assert told


def test_a_light_captain_keeps_what_they_heard_until_they_are_met() -> None:
    row = {**TAMSIN, "ship": 1}
    for seed in range(30):
        state = _wronged(300)
        state.entities["ann"].attrs["knows_player"] = {"how": "met"}
        risen, _ = risen_deltas(json.dumps({CAPTAINS: [row]}), state, 0, Dice(3), LINES)
        state = _apply(state, risen)
        light(state)["tamsin_oake"]["feels"]["ann"] = 90
        after = _apply(state, live(state, 10, (), Dice(seed), LINES, 200, DAY)[0])
        if after.entities["ann"].attrs[REMEMBERS][0].get("repaid"):
            break
    heard = light(after)["tamsin_oake"]["relationship"]
    assert heard["score"] < 0
    later = _apply(after, live(after, 40, (), Dice(1), LINES, 200, DAY)[0])
    assert light(later)["tamsin_oake"]["relationship"] == heard
    person = _apply(later, in_port_deltas(later)).entities["tamsin_oake"].attrs
    assert person["relationship"] == heard and "relationship" not in person[CAPTAIN]


def test_in_a_party_of_several_the_hero_who_did_it_is_named() -> None:
    state = _wronged(300)
    state.add(Entity("pc2", "character", {"name": "Moss"}))
    state.party = ["pc", "pc2"]
    state.entities["ann"].attrs[REMEMBERS][0]["hero"] = "pc2"
    texts = [
        n["text"]
        for seed in range(30)
        for d in live(state, 10, (), Dice(seed), LINES, 200, DAY)[0]
        if d.target == "@campaign"
        for n in d.value[CAPTAINS]["news"]
    ]
    assert any("against Moss" in t for t in texts)
    assert memory_lines(state, "ann")[0].startswith("remembers of Moss: ")


def test_the_narrator_gets_the_reason_the_secret_and_how_they_see_the_player() -> None:
    record = _captain(feels={"bob": -80})
    remember(record, "Bob burned Ann's ship", "bob", False, 1)
    for n in range(6):
        lived(record, "duel" if n else "prize", f"Ann did thing {'abcdef'[n]}", n)
    state = _state(ann=record, bob=_captain())
    secret = {"what": "Ann robbed a friend", "by": "ann", "to": "bob", "good": False, "day": 1}
    state.campaign = {
        CAPTAINS: {"lived": 0, "news": [], "talk": [{**secret, "knows": ["ann"], "secret": True}]}
    }
    text, _ = captains_brief(state, ["ann"], 1, LINES, party=0)
    assert "hates Bob (Bob burned Ann's ship)" in text
    assert "keeps secret that Ann robbed a friend" in text
    assert "long ago took rich prizes" in text and "Ann did thing f" in text
    assert "takes the player for nobody much" in text and "$" not in text
    assert not any(ch.isdigit() for ch in text)
    assert "secret that" not in captains_brief(state, ["bob"], 1, LINES, party=0)[0]


def test_the_party_counts_for_its_silver_and_its_ship() -> None:
    state = _state()
    assert party_weight(state, RS, ["pc"]) == 0
    state.entities["pc"].attrs[COINS] = {[*RS.coin_units()][0]: 10**6}
    assert party_weight(state, RS, ["pc"]) == 20


def test_no_temper_always_wins_and_few_die_at_anothers_hand() -> None:
    killed, top, seas = 0, Counter(), 12
    for seed in range(seas):
        state = _days(_sea(seed), 90, seed)
        everyone = {**captains(state), **light(state)}
        assert MANY * 0.6 < len(everyone) <= MANY
        top[max(everyone.values(), key=captain_weight)["temper"]] += 1
        deaths = Counter(k for r in everyone.values() for k in _kinds(r))
        killed += deaths["killed"]
    assert killed / seas < 6
    assert max(top.values()) <= seas * 2 / 3


def _kinds(record: dict) -> list[str]:
    past = [k for k, n in record.get("past", {}).items() for _ in range(n)]
    return [*past, *(event["line"] for event in record.get("life", []))]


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


def test_a_turn_lives_the_days_adds_the_captains_and_replays() -> None:
    state = _state()
    state.entities["hills"].attrs["market"] = {}
    state.clock = 140 * DAY
    state.campaign = {CAPTAINS: {"lived": 40, "news": []}}
    before = GameState.from_json(json.loads(json.dumps(state.to_json())))
    with MemoryStore(":memory:") as memory:
        providers = Providers(
            FakeProvider([Completion('{"kind":"freeform"}', USAGE)]),
            FakeProvider([Completion("The fire crackles.", USAGE)]),
            FakeProvider([Completion('{"deltas":[]}', USAGE)]),
            prep=FakeProvider([Completion("{}", USAGE), Completion(_names(38), USAGE)]),
        )
        pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
        result = pipeline.run("I listen.", state, 1)
    assert result.state.campaign[CAPTAINS]["lived"] == 47
    assert len(light(result.state)) > 30
    with MemoryStore(":memory:") as scratch:
        again = replay(
            result.event, before, ruleset=RS, memory=scratch, prompts=TurnPrompts.load(),
            player_id="pc",
        )  # fmt: skip
    assert again.state.to_json() == result.state.to_json()


def test_a_captain_who_retires_is_met_no_more() -> None:
    state = _days(_state(ann=_captain(ambition="rich", silver=20_000)), 0, 1)
    ann = state.entities["ann"].attrs
    ann |= {"knows_player": True, LAST_DAY: 0}
    state.add(Entity("job", "job", {"title": "Oars", "giver": "ann", "status": "accepted"}))
    state.clock = 400 * DAY
    units = RS.clock_units()
    row = {"arrivals": [{"label": "Ann", "id": "ann"}]}
    assert usual_here(state, ["pc"]) == ["ann"] == candidates(state, ["pc"], units)
    assert arrival_deltas(row, state, ["pc"])[0]
    state = _apply(state, live(state, ROUND, (), Dice(1), LINES)[0])
    assert state.entities["ann"].attrs[CAPTAIN]["gone"] == "retired"
    assert usual_here(state, ["pc"]) == [] == candidates(state, ["pc"], units)
    assert not arrival_deltas(row, state, ["pc"])[0]
    assert state.entities["job"].attrs["status"] == "failed"


def test_a_captain_the_story_kills_leaves_the_sea() -> None:
    state = _apply(_state(), live(_state(), 0, (), Dice(1), LINES)[0])
    state.entities["ann"].attrs["dead"] = True
    kept = state.entities["ann"].attrs[CAPTAIN]
    assert _days(state, 90, 2).entities["ann"].attrs[CAPTAIN] == kept
