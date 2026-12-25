"""What the captains do offstage: the game master decides, code keeps the facts (D-372)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import Entity, GameState, Scene, apply_delta
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts, replay
from aigm.pipeline.arrivals import arrival_deltas
from aigm.pipeline.captains import (
    CAPTAIN,
    CAPTAINS,
    ROSTER,
    captain_lines,
    captains,
    captains_brief,
    in_port_deltas,
    light,
    new_captain,
    risen_deltas,
)
from aigm.pipeline.deeds import REMEMBERS
from aigm.pipeline.developments import (
    CYCLE,
    FACES,
    MOST,
    RETRY_TURNS,
    TURNS,
    days_due,
    development_deltas,
    development_slots,
    entrance_deltas,
    faces,
    most,
)
from aigm.pipeline.errands import ERRAND
from aigm.pipeline.extraction import _apply_scene, usual_here
from aigm.pipeline.pace import FULL, GENTLE, OFF, PLOT
from aigm.pipeline.relations import step
from aigm.pipeline.works import WORKS, works_lines

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
DAY = RS.clock_units()[-1].size
LINES = captain_lines()
USAGE = Usage(0, 0, 0.0)
BURNED = {"what": "You burned my boat.", "good": False, "at": 0, "turn": 1}
NOW = 100


def _captain(**more: object) -> dict:
    record, why = new_captain({"ship": 1, "temper": "bold", "ambition": "first", **more})
    assert why is None
    return record


def _state() -> GameState:
    """Ann and Bob are people, Cat and Dee are light, and the cook remembers a hero. The last
    call was three days ago."""
    state = GameState(scene=Scene("beach", ["pc"]))
    for pid in ("beach", "hills"):
        state.add(Entity(pid, "place", {"name": pid.title(), "scale": "location"}))
    state.add(Entity("pc", "character", {"name": "Wren"}))
    state.add(Entity("pc2", "character", {"name": "Moss"}))
    met = {"knows_player": {"how": "met"}, REMEMBERS: [{**BURNED, "hero": "pc2"}]}
    state.add(Entity("cook", "character", {"name": "Hob", "home": "hills", **met}))
    for eid in ("ann", "bob"):
        row = {"name": eid.title(), "home": "beach", CAPTAIN: _captain(silver=500)}
        state.add(Entity(eid, "character", row))
    sea = {c: {"name": c.title(), "home": "hills", **_captain(silver=500)} for c in ("cat", "dee")}
    state.add(Entity(ROSTER, CAPTAINS, sea))
    state.party = ["pc", "pc2"]
    state.clock = NOW * DAY
    # One call has been answered, so that most of the next must touch the heroes.
    state.campaign = {CAPTAINS: {"day": NOW - 3, "news": [], "asked": NOW, "count": 1}}
    return state


def _row(**more: object) -> dict:
    return {
        "who": "ann",
        "others": ["cat"],
        "what": "Ann took Cat's anchor and sank it off the point.",
        "why": "Cat laughed at her.",
        "days_ago": 1,
        "toward": "bad",
        "secret": False,
        **more,
    }


def _apply(state: GameState, deltas: list) -> GameState:
    for delta in deltas:
        state = apply_delta(state, delta)
    return state


def _told(
    state: GameState, *rows: dict, day: int = NOW, tells: tuple = ()
) -> tuple[GameState, list[str]]:
    text = json.dumps({"developments": [*rows], "tells": [*tells]})
    days = days_due(state, day)
    deltas, bad = development_deltas(text, state, day, days, state.party)
    return _apply(state, deltas), [why for _, why in bad]


def _record(state: GameState) -> dict:
    return state.campaign[CAPTAINS]


def test_a_call_is_due_every_few_days_and_a_long_time_is_one_call() -> None:
    state = _state()
    assert days_due(state, NOW - 1) is None and days_due(state, NOW) == CYCLE
    assert days_due(state, NOW + 200) == 200 + CYCLE
    assert most(CYCLE) == 3 and most(900) == MOST
    state.campaign = {}
    assert days_due(state, NOW) is None


def test_an_evening_within_one_day_has_calls_too() -> None:
    state, _ = _told(_state())
    assert _record(state)["day"] == NOW
    state.turn = TURNS[FULL]
    assert days_due(state, NOW) == 0  # the same day, and only hours went by
    state.campaign[PLOT] = {"pace": GENTLE}
    assert days_due(state, NOW) is None
    state.turn = TURNS[GENTLE]
    assert days_due(state, NOW) == 0
    state.campaign[PLOT] = {"pace": OFF}
    state.turn = 900
    assert days_due(state, NOW) is None
    state.campaign[PLOT] = {"pace": FULL}
    slots = development_slots(state, NOW, 0, state.party, 0, DAY, "", "")
    assert slots["days"] == "0, only some hours" and slots["most"] == "2"
    after, bad = _told(state, _row(days_ago=0))
    assert not bad and _record(after)["turn"] == 900 and days_due(after, NOW) is None
    assert "days_ago is 0 to 0" in _told(state, _row(days_ago=1))[1][0]


def test_a_failed_call_is_tried_again_the_same_day_after_some_turns() -> None:
    state = _state()
    deltas, _ = development_deltas("", state, NOW, 3, state.party)
    state = _apply(state, deltas)
    state.turn += RETRY_TURNS - 1
    assert days_due(state, NOW) is None
    state.turn += 1
    assert days_due(state, NOW) == CYCLE


def test_an_answer_nobody_can_read_changes_nothing_and_is_asked_again_tomorrow() -> None:
    state = _state()
    for text in ("", "not json", "[]", '{"developments": 3}'):
        deltas, bad = development_deltas(text, state, NOW, 3, state.party)
        after = _apply(state, deltas)
        assert bad and after.entities == state.entities
        assert days_due(after, NOW) is None and days_due(after, NOW + 1) == CYCLE + 1


def test_a_quiet_answer_is_fine_and_the_days_are_lived() -> None:
    state, bad = _told(_state())
    assert not bad and days_due(state, NOW + 1) is None
    assert state.entities == _state().entities


def test_a_development_is_kept_as_a_deed_a_memory_and_a_life() -> None:
    changes = [{"id": "ann", "silver": 200, "aim": "sell the rest"}, {"id": "cat", "silver": -200}]
    feels = [{"id": "cat", "toward": "ann", "by": -500}]
    state, bad = _told(_state(), _row(changes=changes, feels=feels))
    assert not bad
    ann, cat = captains(state)["ann"], light(state)["cat"]
    assert (ann["silver"], cat["silver"], ann["aim"]) == (700, 300, "sell the rest")
    assert cat["feels"] == {"ann": -60}  # never all at once
    (memory,) = cat["remembers"]
    assert memory["by"] == "ann" and memory["deed"] == "d2" and not memory["good"]
    assert "laughed" in ann["life"][0]["text"] and "laughed" not in cat["life"][0]["text"]
    assert _record(state)["deeds"][0]["day"] == NOW - 1
    assert _record(state)["news"] == []  # never told as news


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"who": "nobody"}, "no living captain"),
        ({"who": "cook"}, "no living captain"),
        ({"others": ["pc"]}, "no living captain"),
        ({"others": "cat"}, "lists IDs"),
        ({"what": "word " * 60}, "at most"),
        ({"why": ""}, "needs a why"),
        ({"days_ago": 4}, "days_ago"),
        ({"toward": "odd"}, "toward"),
        ({"because": ["d9"]}, "no deed"),
        ({"because": ["p1"]}, "doesn't remember"),
        ({"settles": ["d1"]}, "grows out of"),
        ({"changes": [{"id": "bob", "silver": 5}]}, "only those in"),
        ({"changes": [{"id": "cat", "silver": -900}]}, "that much silver"),
        ({"changes": [{"id": "ann", "silver": 9000}]}, "no source"),
        ({"changes": [{"id": "ann", "ship": 3}]}, "one size"),
        ({"changes": [{"id": "ann", "ship": "3"}]}, "ship is"),
        ({"changes": [{"id": "ann"}, {"id": "ann"}]}, "one change"),
        ({"changes": [{"id": "ann", "fate": "king"}]}, "fate"),
        ({"feels": [{"id": "bob", "toward": "ann", "by": 9}]}, "know of a development"),
        ({"feels": [{"id": "ann", "toward": "pc", "by": 9}]}, "no living captain"),
        ({"pays": {"work": "quay", "silver": 5}}, "is being built"),
        ({"feels": [{"id": "ann", "toward": "player", "by": 9}] * 2}, "each pair"),
        ({"touches": "atlantis"}, "nothing in the heroes' world"),
        ({"touches": "cook"}, "leaves or brings"),
        ({"leaves": {"place": "atlantis", "sign": "Smoke."}}, "listed place"),
        ({"leaves": {"place": "beach", "sign": "Cat is gone."}}, "must not name"),
        ({"secret": True, "public": "Ann did it."}, "who did it"),
        ({"rises": {"temper": "bold", "ambition": "first", "ship": 1}}, "old face"),
        ({"comes": {"id": "bob", "place": "beach", "why": "Rum."}}, "one of those"),
    ],
)
def test_code_refuses_the_impossible_whole(change: dict, why: str) -> None:
    before = _state()
    state, bad = _told(before, _row(**change))
    assert len(bad) == 1 and why in bad[0]
    assert state.entities == before.entities and not _record(state)["deeds"]


def test_a_captain_with_the_party_or_on_an_errand_takes_no_part() -> None:
    state = _state()
    state.scene.present = ["pc", "ann"]
    assert "busy" in _told(state, _row())[1][0]
    state = _state()
    state.entities["ann"].attrs[ERRAND] = {"held": True}
    assert "busy" in _told(state, _row())[1][0]


def test_a_deed_reaches_everybody_in_time_unless_it_is_a_secret() -> None:
    revenge = _row(who="dee", others=["ann"], because=["d2"], days_ago=0)
    state, _ = _told(_state(), _row())
    assert "can't know" in _told(state, revenge, day=NOW + 3)[1][0]
    assert not _told(state, revenge, day=NOW + 9)[1]
    secret = _row(secret=True, public="Somebody cut Cat's cable.")
    state, bad = _told(_state(), secret)
    assert not bad and "remembers" not in light(state)["cat"]
    assert light(state)["cat"]["life"][0]["text"] == "Somebody cut Cat's cable."
    assert "can't know" in _told(state, revenge, day=NOW + 90)[1][0]
    # Somebody who knows can tell, and then the one it was done to remembers it.
    tell = {"deed": "d2", "by": "ann", "to": ["cat"]}
    assert "can't know" in _told(state, tells=({**tell, "by": "dee"},), day=NOW + 9)[1][0]
    state, bad = _told(state, tells=(tell,), day=NOW + 9)
    assert not bad and light(state)["cat"]["remembers"][0]["deed"] == "d2"


def test_an_old_wrong_is_settled_once_and_known_even_when_the_deed_is_long_gone() -> None:
    state, _ = _told(_state(), _row())
    _record(state)["deeds"].clear()
    back = _row(who="cat", others=["ann"], because=["d2"], settles=["d2"], days_ago=0)
    state, bad = _told(state, back, day=NOW + 3)
    assert not bad and light(state)["cat"]["remembers"][0]["repaid"] is True
    again, bad = _told(state, back, day=NOW + 6)
    assert "settled already" in bad[0]
    assert light(again) == light(state) and captains(again) == captains(state)
    # A friend may act on it, but the score isn't theirs to settle.
    friend = {**back, "who": "dee"}
    known = _told(_state(), _row())[0]
    assert "was not done to dee" in _told(known, friend, day=NOW + 9)[1][0]
    assert not _told(known, {**friend, "settles": []}, day=NOW + 9)[1]


def test_one_death_in_a_few_days_and_the_dead_do_nothing_more() -> None:
    def fell(who: str, ago: int) -> dict:
        return _row(who=who, others=[], days_ago=ago, changes=[{"id": who, "fate": "dead"}])

    before = _state()
    _record(before)["count"] = 0
    state, bad = _told(before, fell("ann", 2), fell("cat", 1), _row(days_ago=0))
    assert len(bad) == 2 and "nobody more dies" in bad[0] and "dead or gone" in bad[1]
    assert state.entities["ann"].attrs["dead"] is True and "ann" not in captains(state)
    state, bad = _told(state, fell("cat", 0), day=NOW + 3)
    assert not bad and "cat" not in light(state) and "dee" in light(state)


def test_a_captain_who_leaves_is_met_no_more() -> None:
    state = _state()
    state.entities["ann"].attrs["knows_player"] = {"how": "met"}
    state.add(Entity("job", "job", {"title": "Oars", "giver": "ann", "status": "accepted"}))
    row = {"arrivals": [{"label": "Ann", "id": "ann"}]}
    assert "ann" in usual_here(state, ["pc"]) and arrival_deltas(row, state, ["pc"])[0]
    state, bad = _told(state, _row(changes=[{"id": "ann", "fate": "left"}]))
    assert not bad and state.entities["job"].attrs["status"] == "failed"
    assert "ann" not in usual_here(state, ["pc"]) and not arrival_deltas(row, state, ["pc"])[0]


def test_most_developments_touch_the_heroes_except_in_the_time_before_them() -> None:
    rows = [_row(who=w, others=[]) for w in ("ann", "bob", "cat")]
    _, bad = _told(_state(), *rows)
    assert len(bad) == 2 and all("to do with the heroes" in why for why in bad)
    first = _state()
    _record(first)["count"] = 0
    assert not _told(first, *rows)[1]
    assert "room for" in _told(first, *rows, _row(who="dee", others=[]))[1][0]


def test_a_sign_is_run_into_in_its_place_and_names_nobody() -> None:
    sign = {"place": "beach", "sign": "A longboat lies burnt above the tide line."}
    state, bad = _told(_state(), _row(touches="cook", leaves=sign, secret=True))
    assert not bad
    text, deltas = captains_brief(state, ["cook"], NOW, LINES)
    shown, truth = text.split("the truth behind it")
    assert sign["sign"] in shown and "Ann" not in shown and "Ann" in truth and "secret" in truth
    state = _apply(state, deltas)
    assert sign["sign"] in captains_brief(state, [], NOW + 1, LINES)[0]  # at hand for a while
    assert captains_brief(state, [], NOW + 3, LINES) == ("", [])
    state = _told(_state(), _row(touches="cook", leaves={**sign, "place": "hills"}))[0]
    assert sign["sign"] not in captains_brief(state, [], NOW, LINES)[0]
    state.scene.location = "hills"
    assert sign["sign"] in captains_brief(state, [], NOW, LINES)[0]
    assert "cat" in _apply(state, in_port_deltas(state)).entities  # who had a part in it


def _enters(state: GameState, day: int = NOW) -> tuple[GameState, str]:
    deltas, text = entrance_deltas(state, state.party, day, DAY, LINES["enters"])
    return _apply(state, deltas), text


def test_a_captain_nobody_has_met_comes_in_person_once_the_heroes_are_there() -> None:
    comes = {"id": "cat", "place": "hills", "why": "She needs a crew that owes nobody."}
    state, bad = _told(_state(), _row(who="cat", others=[], comes=comes))
    assert not bad and _enters(state) == (state, "")
    state.scene.location = "hills"
    after, text = _enters(state)
    assert "Cat comes here now" in text and "owes nobody" in text and "$" not in text
    assert "cat" in after.scene.present and "cat" not in light(after)
    assert _record(after)["entrances"] == [] and _record(after)["entered"] == NOW
    assert _enters(after) == (after, "")
    state.fight = {"foes": []}
    assert _enters(state) == (state, "")


def test_someone_minor_can_rise_and_come_back_for_what_a_hero_did_long_ago() -> None:
    state = _state()
    assert faces(state, state.party) == ["cook"]
    row = _row(who="cook", others=[], what="Hob won a sloop at dice.", because=["p1"], touches="p1")
    row |= {"rises": {"temper": "sly", "ambition": "free", "ship": 1}}
    row |= {"comes": {"id": "cook", "place": "beach", "why": "He wants the price of a boat."}}
    state, bad = _told(state, row)
    assert not bad and captains(state)["cook"]["temper"] == "sly"
    assert not faces(state, state.party)
    after, text = _enters(state)
    assert "Moss once did them a wrong, 100 days ago" in text and BURNED["what"] in text
    assert after.entities["cook"].attrs[REMEMBERS][0]["repaid"] is True
    dead = _state()
    dead.entities["cook"].attrs["dead"] = True
    assert "old face" in _told(dead, row)[1][0]


def test_a_captain_who_died_on_the_way_never_comes() -> None:
    comes = {"id": "ann", "place": "beach", "why": "She is curious."}
    state, bad = _told(_state(), _row(comes=comes))
    assert not bad
    state.entities["ann"].attrs["dead"] = True
    after, text = _enters(state)
    assert not text and _record(after)["entrances"] == []


def test_everybody_who_remembers_a_hero_gets_a_turn() -> None:
    state = _state()
    for n in range(30):
        row = {"name": f"Face {n}", REMEMBERS: [BURNED]}
        state.add(Entity(f"face{n}", "character", row))
    seen = set()
    for _ in range(3):  # each call, however much or little time lies between them
        found = faces(state, state.party)
        assert len(found) == FACES
        seen |= {*found}
        state, _bad = _told(state)
        state.turn += TURNS[GENTLE]
    assert len(seen) == 31


def test_a_captain_pays_by_themselves_for_what_is_begun_at_home() -> None:
    state = _state()
    quay = {"id": "quay", "name": "a quay", "price": 300, "gave": {"player": 100}, "news": "Built."}
    state.entities["beach"].attrs[WORKS] = [{**quay, "done": "A stone quay.", "suits": []}]
    pays = {"work": "quay", "silver": 200}
    leaves = {"place": "beach", "sign": "Masons sing on the new wall."}
    row = _row(others=[], pays=pays, touches="quay", leaves=leaves)
    assert "no quay is being built in hills" in _told(state, {**row, "who": "cat"})[1][0]
    # Two ports may each have works called the same.
    state.entities["hills"].attrs[WORKS] = [{**state.entities["beach"].attrs[WORKS][0]}]
    state, bad = _told(state, row)
    assert not bad and captains(state)["ann"]["silver"] == 300
    assert state.entities["beach"].attrs["description"] == "A stone quay."


def test_what_they_think_of_the_player_moves_and_waits_for_the_day_they_meet() -> None:
    feels = [{"id": "cat", "toward": "player", "by": -90}]
    state, bad = _told(_state(), _row(feels=feels))
    held = light(state)["cat"]["relationship"]
    assert not bad and held["score"] < 0
    slots = development_slots(state, NOW + 3, 3, state.party, 20, DAY, "", "")
    assert f"- cat is {step(held['score'])} toward them and takes them for" in slots["player"]
    state.scene.location = "hills"
    person = _apply(state, in_port_deltas(state)).entities["cat"].attrs
    assert person["relationship"] == held and "relationship" not in person[CAPTAIN]


def test_a_stranger_who_paid_is_not_named_and_breaks_nothing() -> None:
    state = _state()
    state.scene.location = "hills"
    quay = {"id": "quay", "name": "a quay", "price": 300, "gave": {"player": 100}, "news": "Built."}
    state.entities["hills"].attrs[WORKS] = [{**quay, "done": "A stone quay.", "suits": []}]
    leaves = {"place": "hills", "sign": "Masons sing on the new wall."}
    pays = {"work": "quay", "silver": 50}
    row = _row(who="cat", others=[], pays=pays, touches="quay", leaves=leaves)
    state, bad = _told(state, row)
    assert not bad and "cat" in light(state)
    assert "another captain 50" in works_lines(state)
    del light(state)["cat"]
    assert "another captain 50" in works_lines(state)


def test_an_old_face_who_rises_keeps_what_they_thought_of_the_player() -> None:
    state = _state()
    old = {"score": -55, "lost": 7, "last_help": None, "defining": True}
    state.entities["cook"].attrs["relationship"] = old
    row = _row(who="cook", others=[], because=["p1"])
    row |= {"rises": {"temper": "sly", "ambition": "free", "ship": 1}}
    state, bad = _told(state, {**row, "feels": [{"id": "cook", "toward": "player", "by": -10}]})
    assert not bad and state.entities["cook"].attrs["relationship"] == {**old, "score": -65}


def test_the_model_gets_what_each_knows_and_how_the_heroes_are_doing() -> None:
    state, _ = _told(_state(), _row(secret=True, changes=[{"id": "ann", "aim": "buy a cannon"}]))
    state.entities["bob"].attrs |= {"dead": True, "knows_player": {"how": "met"}}
    slots = development_slots(state, NOW + 3, 3, state.party, 20, DAY, "They came by sea.", "")
    assert "secret, known only to ann" in slots["deeds"] and "buy a cannon" in slots["captains"]
    assert "cat: Cat, of hills" in slots["captains"] and "- bob:" not in slots["captains"]
    assert "p1: cook remembers Moss for a wrong, 100 days ago" in slots["player"]
    assert "Bob" in slots["mood"] and "in person yet" in slots["mood"]
    assert "cook: Hob, whom they know, usually in hills" in slots["near"]
    text = json.dumps(TurnPrompts.load().developments.render(**slots))
    assert "$" not in text and "buy a cannon" in text


@pytest.mark.parametrize(
    ("rules", "pack"), [("d20", "sample"), ("d20_dr", "d20_dr-sample"), ("simple_d6", None)]
)
def test_every_ruleset_lets_code_keep_the_captains(rules: str, pack: str | None) -> None:
    ruleset = registry.load(rules, SAMPLE.parent / pack if pack else None)
    dropped: list = []

    def lay(state: GameState, deltas: list) -> GameState:
        return _apply_scene(ruleset, state, deltas, 1, [], dropped)

    state = _state()
    row = {"name": "Tamsin", "home": "beach", "temper": "bold", "ambition": "cause", "ship": 1}
    state = lay(state, risen_deltas(json.dumps({CAPTAINS: [row]}), state, NOW, Dice(1))[0])
    leaves = {"place": "beach", "sign": "Smoke over the point."}
    rise = {"temper": "sly", "ambition": "free", "ship": 1}
    feels = [{"id": "ann", "toward": "player", "by": 5}, {"id": "ann", "toward": "cat", "by": 5}]
    rows = [
        _row(touches="cook", leaves=leaves, feels=feels, changes=[{"id": "ann", "silver": 5}]),
        _row(who="cook", others=[], touches="cook", leaves=leaves, rises=rise),
        _row(who="cat", others=[], comes={"id": "cat", "place": "beach", "why": "She is bored."}),
    ]
    deltas, bad = development_deltas(
        json.dumps({"developments": rows}), state, NOW + 57, 60, state.party
    )
    assert not bad
    state = lay(state, deltas)
    state = lay(state, entrance_deltas(state, state.party, NOW, DAY, LINES["enters"])[0])
    for eid in ("ann", "bob", "cat"):
        state.entities[eid].attrs["knows_player"] = {"how": "met"}
    state = lay(state, in_port_deltas(state))
    assert not dropped
    assert {"ann", "bob", "cat", "cook", "tamsin"} <= set(captains(state))
    assert "cat" in state.scene.present and captains(state)["ann"]["silver"] == 505


def _turn(state: GameState, prep: list[str], intent: str) -> tuple[GameState, list, str]:
    before = GameState.from_json(json.loads(json.dumps(state.to_json())))
    narrator = FakeProvider([Completion("The fire crackles.", USAGE)])
    with MemoryStore(":memory:") as memory:
        providers = Providers(
            FakeProvider([Completion(intent, USAGE)]),
            narrator,
            FakeProvider([Completion('{"deltas":[]}', USAGE)]),
            prep=FakeProvider([Completion(t, USAGE) for t in ("{}", *prep)]),
        )
        pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
        result = pipeline.run("I listen.", state, 1)
    with MemoryStore(":memory:") as scratch:
        again = replay(
            result.event, before, ruleset=RS, memory=scratch, prompts=TurnPrompts.load(),
            player_id="pc",
        )  # fmt: skip
    assert again.state.to_json() == result.state.to_json()
    return result.state, result.event.llm_calls, json.dumps(narrator.calls, default=str)


def test_a_turn_asks_for_captains_then_for_what_they_did_and_replays() -> None:
    state = _state()
    state.campaign = {}
    for eid in ("ann", "bob"):  # the setting's own, who don't hold up others
        state.entities[eid].attrs[CAPTAIN]["vision"] = "a market"
    row = {"name": "Tamsin Oake", "home": "beach", "temper": "bold", "ambition": "cause", "ship": 1}
    names = json.dumps({CAPTAINS: [row]})
    state, calls, _ = _turn(state, [names], '{"kind":"freeform"}')
    assert [c.text for c in calls if c.role == CAPTAINS] == [names]
    # The party is in the port of the newcomer, who can be met now.
    assert "tamsin_oake" in captains(state)


def test_a_turn_lives_the_days_and_brings_in_who_was_on_the_way() -> None:
    comes = {"id": "cat", "place": "beach", "why": "She needs a pilot."}
    answer = json.dumps({"developments": [_row(who="cat", others=[], comes=comes)]})
    before = _state()
    _record(before)["asked"] = NOW + 1  # the clock's first day is 1
    state, calls, told = _turn(before, [answer], '{"kind":"freeform","quiet":false}')
    assert [c.text for c in calls if c.role == CAPTAINS] == [answer]
    assert "cat" in state.scene.present and "Cat comes here now" in told
    failed, calls, _ = _turn(before, [], '{"kind":"freeform"}')
    assert _record(failed)["tried"] == NOW + 1
