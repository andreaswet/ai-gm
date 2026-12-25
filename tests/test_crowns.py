"""Prices on heads, letters of marque, war and peace between nations (D-376, issue #1218)."""

from __future__ import annotations

import json

import pytest
from test_developments import DAY, NOW, _apply, _record, _row, _state, _told
from test_works import RS

from aigm.core import Entity, GameState
from aigm.core.standing import HEROES, LETTERS, WANTED, WARS, kept, price
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts, replay
from aigm.pipeline.extraction import check_extracted
from aigm.ruleset import StateDelta
from aigm.rulesets.d20_dr.world.captains import (
    HAND_TURNS,
    captain_lines,
    captains,
    captains_brief,
    light,
)
from aigm.rulesets.d20_dr.world.crowns import (
    COLD,
    LETTER_DAYS,
    NOTICE_DAYS,
    WAR_DAYS,
    crown_brief,
    crown_deltas,
    crown_lines,
    crown_schema,
    crown_upkeep,
)
from aigm.rulesets.d20_dr.world.developments import development_deltas, development_slots

LINES = crown_lines()
USAGE = Usage(0, 0, 0.0)
UNITS = {"silver": 1}


def _world(*, war: bool = False, **north: object) -> GameState:
    """The developments' world, where the North holds the beach the party is on."""
    state = _state()
    for nid, ports in (("north", ["beach"]), ("south", ["hills"])):
        row = {"name": f"The {nid.title()}", "adjective": nid, "ports": ports, "rivals": []}
        state.add(Entity(nid, "faction", {**row, "members": []}))
    state.entities["north"].attrs.update(north)
    if war:
        for a, b in (("north", "south"), ("south", "north")):
            state.entities[a].attrs[WARS] = {b: {"since": NOW - 30, "why": "Sugar."}}
    return state


def _nation(state: GameState, nid: str = "north") -> dict:
    return state.entities[nid].attrs


def _far(**more: object) -> dict:
    """A development that needs nothing of the heroes' world."""
    return _row(**more)


def _settle(state: GameState, does: str, ship: bool = True, helpless=(), actor="pc", **more):
    said = {"crown": {"does": does, **more}}
    deltas, text = crown_deltas(
        said, state, actor, state.party, UNITS, NOW, ship, helpless, LINES
    )  # fmt: skip
    return _apply(state, deltas), text


def _brief(state: GameState, day: int = NOW, here=(), ship: bool = True, helpless=()):
    text, deltas = crown_brief(state, day, here, ship, helpless, LINES)
    return _apply(state, deltas), text


def _wanted(silver: int = 300, **more: object) -> dict:
    return {"silver": silver, "why": "Burned a mill.", "day": NOW - 9, **more}


# ---- What the game master decides offstage


def test_a_nation_answers_a_known_deed_with_a_price_that_grows() -> None:
    crown = {"nation": "north", "does": "price", "silver": 400}
    state = _world(war=True, **{LETTERS: {"ann": {"against": "south", "until": NOW + 9}}})
    state, bad = _told(state, _far(crown=crown))
    row = _nation(state)[WANTED]["ann"]
    assert not bad and row["silver"] == 400 and "sank it off the point" in row["why"]
    assert not kept(_nation(state), LETTERS)  # nobody is wanted and in its service
    state, bad = _told(state, _far(crown=crown), day=NOW + 3)
    assert not bad and price(_nation(state), "ann") == 800


@pytest.mark.parametrize(
    ("row", "why"),
    [
        ({"crown": {"nation": "west", "does": "price", "silver": 99}}, "no nation"),
        ({"crown": {"nation": "north", "does": "price", "silver": 9000}}, "50 to 1500"),
        ({"crown": {"nation": "north", "does": "price"}}, "50 to 1500"),
        (
            {"secret": True, "crown": {"nation": "north", "does": "price", "silver": 99}},
            "nobody knows of",
        ),
        ({"crown": {"nation": "north", "does": "letter", "against": "south"}}, "at war with"),
        ({"crown": {"nation": "north", "does": "collects"}}, "one it wants who dies"),
        ({"crown": {"nation": "north", "does": "sings"}}, "a nation does"),
    ],
)
def test_code_refuses_what_a_nation_cannot_do(row: dict, why: str) -> None:
    state, bad = _told(_world(), _far(**row))
    assert why in bad[0] and WANTED not in _nation(state)
    assert not _record(state).get("deeds")


def test_a_captain_gets_a_letter_in_a_war_but_not_while_wanted() -> None:
    crown = {"nation": "north", "does": "letter", "against": "south"}
    state, bad = _told(_world(war=True), _far(crown=crown))
    held = _nation(state)[LETTERS]["ann"]
    assert not bad and held == {"against": "south", "until": NOW - 1 + LETTER_DAYS + 1}
    _, bad = _told(_world(war=True, **{WANTED: {"ann": _wanted()}}), _far(crown=crown))
    assert "wants ann" in bad[0]


def test_a_captain_goes_after_a_price_and_collects_it() -> None:
    state = _world(**{WANTED: {"cat": _wanted(), HEROES: {"silver": 500}}})
    fate = [{"id": "cat", "fate": "dead"}]
    crown = {"nation": "north", "does": "collects"}
    row = _far(because=["price:north:cat"], changes=fate, crown=crown)
    after, bad = _told(state, row)
    assert not bad and captains(after)["ann"]["silver"] == 800
    assert "cat" not in light(after) and [*_nation(after)[WANTED]] == [HEROES]
    gone, bad = _told(state, {**row, "changes": [{"id": "cat", "fate": "left"}]})
    assert "one it wants who dies" in bad[0] and captains(gone)["ann"]["silver"] == 500
    # The heroes' price is a reason too, and nobody goes after their own.
    comes = {"id": "ann", "place": "beach", "why": "The silver."}
    _, bad = _told(state, _far(others=[], because=["price:north:heroes"], comes=comes))
    assert not bad
    _, bad = _told(state, _far(who="cat", others=[], because=["price:north:cat"]))
    assert "their own head" in bad[0]


def test_one_who_dies_offstage_is_wanted_no_more() -> None:
    state = _world(**{WANTED: {"cat": _wanted()}})
    after, bad = _told(state, _far(changes=[{"id": "cat", "fate": "dead"}]))
    assert not bad and not _nation(after)[WANTED]


def _realm(state: GameState, day: int, *rows: dict) -> tuple[GameState, list[str]]:
    text = json.dumps({"developments": [], "nations": [*rows]})
    deltas, bad = development_deltas(text, state, day, 3, state.party)
    return _apply(state, deltas), [why for _, why in bad]


def test_nations_go_to_war_and_make_peace_and_every_port_hears() -> None:
    war = {"does": "war", "nations": ["north", "south"], "why": "A burned mill."}
    peace = {**war, "does": "peace"}
    state, bad = _realm(_world(), NOW, war)
    assert not bad and _nation(state, "south")[WARS] == {
        "north": {"since": NOW, "why": "A burned mill."}
    }
    news = _record(state)["news"]
    assert [n["text"] for n in news] == ["The North and The South are at war: A burned mill."]
    assert "at war already" in _realm(state, NOW + 3, war)[1][0]
    assert f"{WAR_DAYS} days at least" in _realm(state, NOW + 3, peace)[1][0]
    crown = {"nation": "north", "does": "letter", "against": "south"}
    state, _ = _told(state, _far(crown=crown), day=NOW + 3)
    state, bad = _realm(state, NOW + WAR_DAYS, peace)
    assert not bad and not _nation(state)[WARS]
    assert _record(state)["news"][-1]["text"] == "The North and The South have made peace"
    state = _apply(state, crown_upkeep(state, NOW + WAR_DAYS))
    assert not _nation(state)[LETTERS]
    assert "not at war" in _realm(state, NOW + 30, peace)[1][0]


@pytest.mark.parametrize(
    ("more", "why"),
    [
        ({"nations": ["north", "north"]}, "between two"),
        ({"nations": ["north", "west"]}, "listed nations"),
        ({"why": ""}, "25 words"),
        ({"why": "Cat burned a mill."}, "must not name"),
        ({"does": "truce"}, "war or peace"),
    ],
)
def test_code_refuses_a_war_that_cannot_be(more: dict, why: str) -> None:
    row = {"does": "war", "nations": ["north", "south"], "why": "Sugar.", **more}
    state, bad = _realm(_world(), NOW, row)
    assert why in bad[0] and WARS not in _nation(state)


def test_the_game_master_is_told_of_wars_prices_and_letters() -> None:
    held = {"against": "south", "until": NOW + 5}
    papers = {WANTED: {"cat": _wanted(), HEROES: {"silver": 500}}, LETTERS: {"ann": held}}
    state = _world(war=True, **papers)
    text = development_slots(state, NOW, 3, state.party, 0, DAY, "", "")["crowns"]
    assert "north and south are at war: Sugar." in text and text.count("at war") == 1
    assert "price:north:cat: north pays 300 silver for cat, for Burned a mill." in text
    assert "price:north:heroes: north pays 500 silver for the heroes" in text
    assert "ann holds a letter of marque from north against south" in text


# ---- What the party meets and settles


def test_a_letter_is_offered_only_to_a_party_the_nation_can_use() -> None:
    def offers(state: GameState, ship: bool = True) -> bool:
        return "take_letter" in str(crown_schema(state, ship, ()))

    assert offers(_world(war=True))
    assert not offers(_world()) and not offers(_world(war=True), ship=False)
    assert not offers(_world(war=True, standing={"score": -20}))
    assert not offers(_world(war=True, **{WANTED: {HEROES: {"silver": 100}}}))
    elsewhere = _world(war=True)
    held = {HEROES: {"against": "north", "until": 200, "owed": 0}}
    elsewhere.entities["south"].attrs[LETTERS] = held
    assert not offers(elsewhere)
    fight = _world(war=True)
    fight.fight = {"round": 1}
    assert crown_schema(fight, True, ()) == {}


def test_taking_a_letter_cools_captains_who_sail_for_nobody() -> None:
    state = _world(war=True)
    for eid in ("ann", "bob"):
        state.entities[eid].attrs["knows_player"] = {"how": "met"}
        state.entities[eid].attrs["home"] = "hills"
    _nation(state)[LETTERS] = {"bob": {"against": "south", "until": NOW + 5}}
    after, text = _settle(state, "take_letter", against="south")
    held = _nation(after)[LETTERS]
    assert held[HEROES] == {"against": "south", "until": NOW + LETTER_DAYS, "owed": 0}
    assert "letter of marque from The North against The South" in text
    ann, bob = (after.entities[c].attrs.get("relationship") for c in ("ann", "bob"))
    assert bob is None and ann["lost"] == -COLD
    back, text = _settle(after, "give_up_letter")
    assert [*_nation(back)[LETTERS]] == ["bob"] and "given the letter" in text
    assert _settle(back, "give_up_letter") == (back, "")


def test_the_party_collects_for_ships_and_heads_whichever_hero_asks() -> None:
    held = {"against": "south", "until": NOW + 5, "owed": 200}
    state = _world(war=True, **{LETTERS: {HEROES: held}, WANTED: {"bob": _wanted()}})
    state.entities["bob"].attrs["dead"] = True
    state = _apply(state, crown_upkeep(state, NOW))
    assert _nation(state)[WANTED]["bob"]["taken"]
    assert "owe the player 500 silver" in _brief(state)[1]
    after, text = _settle(state, "collect", actor="pc2")
    assert after.entities["pc2"].attrs["coins"] == {"silver": 500} and "500 silver" in text
    nation = _nation(after)
    assert nation[LETTERS][HEROES]["owed"] == 0 and not nation[WANTED]
    assert nation["standing"]["score"] == 8
    assert _settle(after, "collect") == (after, "")


def test_only_a_wanted_captain_who_cannot_resist_is_handed_over() -> None:
    state = _world(**{WANTED: {"ann": _wanted()}})
    state.scene.present.append("ann")
    assert _settle(state, "hand_over", who="ann") == (state, "")
    after, text = _settle(state, "hand_over", helpless=["ann"], who="ann")
    assert "ann" not in after.scene.present and "ann" not in captains(after)
    assert after.entities["pc"].attrs["coins"] == {"silver": 300} and "Ann" in text
    assert "would" not in text and "pays 300 silver if" not in _brief(after)[1]


def test_a_notice_makes_a_stranger_somebody_to_look_for() -> None:
    rows = {"cat": _wanted(300), "dee": _wanted(200)}
    state, text = _brief(_world(**{WANTED: rows}))
    assert "300 silver for Cat (cat)" in text and "Dee" not in text and "Hills" in text
    assert "cat" in captains(state) and "cat" not in light(state)
    again, text = _brief(state, NOW + 1)
    assert "Cat" in text and again.entities == state.entities
    same_day = GameState.from_json(json.loads(json.dumps(state.to_json())))
    same_day.turn += HAND_TURNS
    assert "Dee" in _brief(same_day)[1]
    state, text = _brief(state, NOW + NOTICE_DAYS)
    assert "Dee" in text and "Cat" not in text
    assert _brief(state, NOW + 2 * NOTICE_DAYS)[1] == ""
    state.scene.location = "hills"  # the other nation's port has no such notice
    assert _brief(state)[1] == ""


def test_a_letter_ends_with_its_day_or_its_war_and_owes_what_it_owes() -> None:
    held = {"against": "south", "until": NOW + 5, "owed": 100}
    state = _world(war=True, **{LETTERS: {HEROES: held}})
    assert not crown_upkeep(state, NOW + 4)
    state = _apply(state, crown_upkeep(state, NOW + 5))
    names = {"north": "The North", "south": "The South"}
    assert RS.nation_means(_nation(state), names)[0] == "Owes you 100 silver, paid in its ports"
    state, text = _brief(state)
    assert "has run out" in text and "give_up_letter" not in str(crown_schema(state, True, ()))
    state, text = _brief(state)
    assert "has run out" not in text and "100 silver" in text
    state, _ = _settle(state, "collect")
    state, _ = _brief(state)
    assert HEROES not in _nation(state)[LETTERS]


def test_the_player_reads_what_a_nation_has_settled() -> None:
    held = {"against": "south", "until": NOW + 5, "owed": 1200}
    state = _world(war=True, **{LETTERS: {HEROES: held}, WANTED: {HEROES: {"silver": 1240}}})
    assert RS.nation_means(_nation(state), {"south": "The South"}) == (
        "Price on your head: 1,240 silver",
        "Letter of marque against The South",
        "Owes you 1,200 silver, paid in its ports",
        "At war with: The South",
    )
    liked = {**_nation(state), "standing": {"score": 60}}
    assert RS.nation_means(liked, {"south": "The South"})[0] == "Its shipwrights charge you less."


def test_a_captain_who_is_here_knows_their_own_papers() -> None:
    held = {"against": "south", "until": NOW + 5}
    state = _world(war=True, **{LETTERS: {"ann": held}, WANTED: {"bob": _wanted()}})
    text, _ = captains_brief(state, ["ann", "bob"], NOW, captain_lines())
    assert "sails under a letter of marque from The North against The South" in text
    assert "The North pays 300 silver for their head (Burned a mill.)" in text


def test_only_code_writes_them() -> None:
    state = _world()
    for key in (WANTED, LETTERS, WARS):
        assert check_extracted(StateDelta("set", "north", key, {}), state, ["pc"]) is not None


def test_a_whole_turn_collects_and_replays() -> None:
    state = _world(**{WANTED: {"bob": _wanted(taken=True)}})
    state.entities["bob"].attrs["dead"] = True
    state.entities["pc"].attrs.update(hp=5, max_hp=5, coins={"silver": 10})
    state.campaign = {}
    # The extractor sees the same silver change hands; it isn't paid twice.
    gain = {"id": "pc", "item": "silver", "change": "gained", "count": 300, "from": "ann"}
    told = json.dumps({"deltas": [], "items": [gain]})
    state.scene.present.append("ann")
    intent = json.dumps({"kind": "freeform", "crown": {"does": "collect"}})
    before = GameState.from_json(json.loads(json.dumps(state.to_json())))
    narrator = FakeProvider([Completion("Coins clink.", USAGE)])
    asked = FakeProvider([Completion(intent, USAGE)])
    providers = Providers(asked, narrator, FakeProvider([Completion(told, USAGE)]))
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
        result = pipeline.run("I ask the clerk for my silver.", state, 1)
    with MemoryStore(":memory:") as scratch:
        again = replay(
            result.event, before, ruleset=RS, memory=scratch, prompts=TurnPrompts.load(),
            player_id="pc",
        )  # fmt: skip
    assert again.state.to_json() == result.state.to_json()
    assert result.state.entities["pc"].attrs["coins"]["silver"] == 310
    assert "With the officials" in str(asked.calls)
    assert "have paid the player 300 silver" in str(narrator.calls)
    assert not _nation(result.state)[WANTED]
