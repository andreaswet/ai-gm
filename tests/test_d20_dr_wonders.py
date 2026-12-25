"""Prayers and spells with rules of their own (D-368, #1193)."""

from __future__ import annotations

import shutil
from dataclasses import replace

import pytest
from test_d20_dr_seafight import SAMPLE, Script, _alongside
from test_d20_dr_seafight import _state as _at_sea
from test_nations import _after, _world

from aigm.core.standing import price
from aigm.dice import Dice
from aigm.ruleset import Action, Foe, IntentError, Pick, RulesPackError
from aigm.rulesets.d20_dr import D20DR, casting, with_rules_pack
from aigm.rulesets.d20_dr.sheet import HOUR, MINUTE, Changes

ROWS = """
[conditions.ridden]
hard_to_hit = 2
attack_dr = -2
fight_only = true
fumble_ends = "stunned"
[conditions."badly ridden"]
hard_to_hit = -2
attack_dr = 2
fight_only = true
fumble_ends = "stunned"
[conditions.dazzled]
does = "easy to fend off"
attack_dr = 2
[prayers.Spite]
effect = "harm"
roll = "d8"
dr = 10
dr_hurt = 8
[prayers."Get up"]
effect = "revive"
dr = 10
whole = true
rises_as = "bone-walker"
within = 600
[prayers."Fair wind"]
effect = "wind"
dr = 10
crit = "d12"
backlash = "d6"
[prayers.Glare]
effect = "condition"
condition = "dazzled"
target = "foes"
roll = "d6"
unit = "ten minutes"
[spells."Biting lamp"]
ranks = [{ effect = "harm", roll = "2d4", dr = 12, tries = 10, backlash = "2d4" }]
[spells.Passenger]
ranks = [
  { effect = "condition", condition = "ridden", foe_condition = "badly ridden", roll = "d2", target = "random" },
  { effect = "condition", condition = "ridden", foe_condition = "badly ridden", target = "random" },
]
[spells.Doze]
ranks = [{ effect = "condition", condition = "stunned", roll = "d2", dr = 12, living = true }]
[spells.Cloak]
ranks = [{ effect = "condition", condition = "shielded", roll = 1, unit = "hours", target = "many", most = 2 }]
[spells.Whispers]
ranks = [{ effect = "note", target = "self", dr = 12, text = "They answer.", passed = "It is true.", failed = "It may be a lie." }]
"""  # noqa: E501
KNOWN = {n: 1 for n in ("Biting lamp", "Passenger", "Doze", "Cloak", "Whispers")}


@pytest.fixture
def rs(tmp_path) -> D20DR:
    shutil.copytree(SAMPLE, tmp_path / "pack")
    rules = tmp_path / "pack" / "rules.toml"
    rules.write_text(rules.read_text().replace("wind = false", "wind = true") + ROWS)
    return with_rules_pack(tmp_path / "pack")


def _state(rs: D20DR, fighting: bool = True, **ann) -> dict:
    hero = {**rs.new_character({"name": "Ann"}), "kind": "character", "spirit": 0}
    hero.update({"hp": 20, "max_hp": 20, "prayers": ["Spite", "Get up", "Fair wind", "Glare"]})
    hero.update({"_spells": KNOWN, "_prayed": {"day": 0, "left": 5}})
    hero.update({"_spelled": {"day": -1, "left": 5}, **ann})
    rat = {"kind": "character", "name": "Rat", "hp": 10, "max_hp": 10, "armor": 0}
    bo = {**hero, "name": "Bo", "_spells": {}, "prayers": []}
    state = {
        "entities": {"ann": hero, "bo": bo, "rat": rat},
        "party": ["ann", "bo"],
        "scene": {"location": "deck", "present": ["ann", "bo", "rat"]},
        "clock": 0,
        "fight": {"first": "pcs", "round": 1, "foes": ["rat"]} if fighting else None,
    }
    return state


def _do(rs: D20DR, state: dict, word: str, *rolls: int, **params):
    kind = "cast_spell" if word in KNOWN else "pray"
    params["spell" if word in KNOWN else "prayer"] = word
    done = rs.resolve(Action(kind, "ann", params), state, Script(*rolls))
    for d in done.deltas:
        if d.target == "@fight":
            state["fight"] = d.value
        elif d.op == "create":
            state["entities"][d.target] = dict(d.value)
        elif d.target == "@scene":
            here = state["scene"]["present"]
            here.append(d.value) if d.op == "add" else here.remove(d.value)
        elif d.op == "set" and d.target in state["entities"]:
            state["entities"][d.target][d.path] = d.value
    return done


def test_the_hurt_are_easier_to_harm(rs):
    state = _state(rs)
    assert not _do(rs, state, "Spite", 9, targets=["rat"]).success
    state["entities"]["rat"]["hp"] = 9
    done = _do(rs, state, "Spite", 9, 3, targets=["rat"])
    assert done.success and done.details["test"]["dr"] == 8


def test_what_misses_stays_for_a_minute_and_a_one_turns_it_on_the_caster(rs):
    state = _state(rs)
    ann = state["entities"]["ann"]
    done = _do(rs, state, "Biting lamp", 5, targets=["rat"])
    assert not done.success and ann["_spelled"]["left"] == 4 and ann["_lingers"]
    assert "It misses but stays 1 minute: trying again is free" in done.summary
    state["clock"] = 4
    _do(rs, state, "Biting lamp", 5, targets=["rat"])
    done = _do(rs, state, "Biting lamp", 15, 2, 3, targets=["rat"])
    assert done.success and ann["_spelled"]["left"] == 4 and ann["_lingers"] is None
    assert state["entities"]["rat"]["hp"] == 5
    done = _do(rs, state, "Biting lamp", 1, 2, 3, targets=["rat"])
    assert ann["hp"] == 15 and "It turns on Ann for 5 damage" in done.summary
    assert ann["_spelled"]["left"] == 3 and not ann["_lingers"]
    _do(rs, state, "Biting lamp", 5, targets=["rat"])
    state["clock"] = 4 + MINUTE  # it is gone, so the next one costs a cast
    _do(rs, state, "Biting lamp", 5, targets=["rat"])
    assert ann["_spelled"]["left"] == 1


def test_a_spirit_enters_someone_at_random_until_a_fumble(rs):
    state = _state(rs)
    done = _do(rs, state, "Passenger", 2, 2)  # bo, rat: the second; two rounds
    assert "Rat is badly ridden for 2 rounds." in done.details["notes"]
    strike = Action("attack", "bo", {"target": "rat"}, foes=(Foe("rat"),))
    assert rs.resolve(strike, state, Script(15, 1)).details["test"]["dr"] == 10
    fell = rs.resolve(strike, state, Script(1))
    assert "Rat is no longer badly ridden." in fell.details["notes"]
    assert any("stunned" in str(d.value) for d in fell.deltas if d.target == "rat")
    state["entities"]["ann"]["_spells"] = {"Passenger": 2}
    _do(rs, state, "Passenger", 1)
    assert state["entities"]["bo"]["conditions"] == ["ridden"]
    assert rs.resolve(strike, state, Script(15, 1)).details["test"]["dr"] == 8  # both ridden
    slip = rs.resolve(strike, state, Script(1))  # their own 1 costs them their next turn
    timed = [d.value for d in slip.deltas if (d.target, d.path) == ("bo", "effects")]
    assert timed[-1]["stunned"] == state["clock"] + 2


def test_a_light_makes_every_foe_easier_to_defend_against(rs):
    with pytest.raises(IntentError, match="for a fight"):
        _do(rs, _state(rs, fighting=False), "Glare")
    state = _state(rs)
    done = _do(rs, state, "Glare", 3)
    assert "Rat is dazzled for 30 minutes: easy to fend off." in done.details["notes"]
    assert state["entities"]["rat"]["effects"] == {"dazzled": 3 * 10 * MINUTE}
    more = _state(rs)
    for n in ("cat", "dog"):
        more["entities"][n] = {**more["entities"]["rat"], "name": n.title()}
        more["scene"]["present"].append(n)
    more["fight"]["foes"] = ["rat", "cat"]
    assert "Rat and Cat are dazzled for 1 hour" in _do(rs, more, "Glare", 6).summary
    more["fight"]["foes"] = ["rat", "cat", "dog"]
    assert "All 3 foes are dazzled for 20 minutes" in _do(rs, more, "Glare", 2).summary
    action = Action("other", "ann", {}, foes=(Foe("rat"),))
    foes = rs.resolve_attacks(action, None, state, Dice(3), "after")
    assert foes.details["attacks"][0]["defence"]["dr"] == 10


def test_some_magic_reaches_only_so_many_and_only_the_living(rs):
    state = _state(rs)
    with pytest.raises(IntentError, match="reaches 2 at most"):
        _do(rs, state, "Cloak", targets=["ann", "bo", "rat"])
    assert _do(rs, state, "Cloak", targets=["ann", "bo"]).success
    state["entities"]["rat"]["name"] = "Skeleton"
    with pytest.raises(IntentError, match="only on the living"):
        _do(rs, state, "Doze", targets=["rat"])


def test_an_answer_comes_even_when_the_test_fails(rs):
    done = _do(rs, _state(rs), "Whispers", 5)
    assert not done.success and "fizzles" not in done.summary
    assert "It may be a lie." in done.details["notes"]
    assert "Biting lamp" not in done.summary and "Whispers: They answer." in done.details["notes"]
    done = _do(rs, _state(rs), "Whispers", 15)
    assert done.details["slip"][1:] == [["Effect", "It is true."]]


def test_the_dead_come_back_whole_or_as_a_foe(rs):
    state = _state(rs)
    bo = state["entities"]["bo"]
    bo.update(dead=True, hp=0, died_at=0)
    _do(rs, state, "Get up", 20, targets=["bo"])
    assert not bo["dead"] and bo["hp"] == 20
    bo.update(dead=True, hp=0, died_at=0)
    _do(rs, state, "Get up", 12, targets=["bo"])
    assert not bo["dead"] and bo["hp"] == 1
    bo.update(dead=True, hp=0, died_at=0)
    done = _do(rs, state, "Get up", 1, targets=["bo"])
    (up,) = set(state["entities"]) - {"ann", "bo", "rat"}
    risen = state["entities"][up]
    assert risen["name"] == "The risen Bo" and risen["hp"] > 0 and bo["dead"]
    assert state["fight"]["foes"] == ["rat", up] and up in state["scene"]["present"]
    assert "Bo gets up as a foe and attacks" in done.summary
    with pytest.raises(IntentError, match="walks"):
        _do(rs, state, "Get up", targets=["bo"])
    risen["hp"] = 0  # struck down, so the dead can be called back again
    _do(rs, state, "Get up", 12, targets=["bo"])
    assert not bo["dead"]


def test_the_risen_start_a_fight_when_there_is_none(rs):
    state = _state(rs, fighting=False)
    state["entities"]["bo"].update(dead=True, hp=0, died_at=0)
    _do(rs, state, "Get up", 1, targets=["bo"])
    (up,) = set(state["entities"]) - {"ann", "bo", "rat"}
    assert state["fight"]["foes"] == [up]
    wait = Action("freeform", "ann", {})
    after = rs.resolve_attacks(wait, None, state, Dice(1), "after")
    assert not after.foe_attacks  # the prayer was the party's turn
    state["fight"] = next(d.value for d in after.deltas if d.target == "@fight")
    (blow,) = rs.resolve_attacks(wait, None, state, Dice(1), "before").foe_attacks
    assert (blow.attacker, blow.target) == ("The risen Bo", "Ann")


@pytest.mark.parametrize("target", ["random", "foes"])
def test_magic_for_the_living_passes_over_the_undead(rs, target):
    doze = replace(rs.pack.magic.spells["Doze"][0], target=target)
    changes = Changes(_state(rs))
    changes["rat"]["name"] = "Skeleton"
    changes.foes = ["rat"]
    here = {"ann", "bo", "rat"}
    if target == "random":
        assert casting._targets(doze, "ann", {}, changes, here) == ["bo"]
        here.remove("bo")
    with pytest.raises(IntentError, match="only on the living"):
        casting._targets(doze, "ann", {}, changes, here)


def test_the_long_dead_stay_dead(rs):
    state = _state(rs)
    state["entities"]["bo"].update(dead=True, hp=0, died_at=0)
    state["clock"] = HOUR + 1
    with pytest.raises(IntentError, match="too long ago"):
        _do(rs, state, "Get up", targets=["bo"])
    assert state["entities"]["ann"]["_prayed"]["left"] == 5


def test_a_storm_strikes_a_foe_or_the_one_who_called_it(rs):
    state = _state(rs)
    assert "It strikes Rat for 7 damage" in _do(rs, state, "Fair wind", 20, 7).summary
    assert state["entities"]["rat"]["hp"] == 3
    assert "It turns on Ann for 4 damage" in _do(rs, state, "Fair wind", 1, 4).summary


def test_luck_can_undo_a_backlash(rs):
    state = _state(rs, luck=1)
    action = Action("pray", "ann", {"prayer": "Fair wind"})
    first = rs.resolve(action, state, Script(1, 4))
    again = rs.choose(action, first, Pick("luck", "reroll"), state, Script(15))
    assert again.success and not any(d.path == "hp" for d in again.deltas)


def test_a_prayer_turns_the_wind_in_a_sea_fight(rs):
    state = _at_sea(rs)
    state["entities"]["ann"].update(
        prayers=["Fair wind", "Spite"], _prayed={"day": 0, "left": 5}, spirit=0
    )
    state["fight"] = {**_alongside(rs, state), "wind": 0, "weather": {"effect": "fair"}}

    def pray(*rolls, **params):
        action = Action("pray", "ann", {"prayer": "Fair wind", **params})
        return rs.resolve(action, state, Script(*rolls))

    def wind(done):
        return next(d.value for d in done.deltas if d.target == "@fight")["wind"]

    assert wind(pray(12)) == 3  # from right behind
    assert wind(pray(12, side="north-east")) == 1
    done = pray(20, 1, 9)
    assert "The forces of Fair wind deal 9 to The Raven" in done.summary
    assert not any(d.target == "@fight" for d in pray(5).deltas)
    other = rs.resolve(
        Action("pray", "ann", {"prayer": "Spite", "targets": ["bo"]}), state, Dice(1)
    )
    assert not other.success and "give the ship's turn" in other.summary
    del state["fight"]["wind"]
    with pytest.raises(IntentError, match="without the wind rules"):
        pray(12)


def test_nations_hear_of_a_ship_a_prayer_beats(rs):
    state = _world(_at_sea(rs, theirs={"hp": 1}))
    state["entities"]["ann"].update(prayers=["Fair wind"], _prayed={"day": 0, "left": 5}, spirit=0)
    state["fight"] = {**_alongside(rs, state), "wind": 0, "weather": {"effect": "fair"}}
    done = rs.resolve(Action("pray", "ann", {"prayer": "Fair wind"}), state, Script(20, 1, 9))
    after = _after(rs, state, done)
    assert after.get("fight") is None and price(after["entities"]["north"]) == 200
    assert "puts a price on your head: 200 silver" in done.summary


def test_harm_never_strikes_at_random(tmp_path):
    shutil.copytree(SAMPLE, tmp_path / "pack")
    rules = tmp_path / "pack" / "rules.toml"
    odd = '\n[prayers.Odd]\neffect = "harm"\nroll = "d4"\ntarget = "random"\n'
    rules.write_text(rules.read_text() + odd)
    with pytest.raises(RulesPackError, match="names"):
        with_rules_pack(tmp_path / "pack")


@pytest.mark.parametrize("row", ['rises_as = "nobody"', 'foe_condition = "nothing"', 'most = "x"'])
def test_rows_name_what_the_pack_has(tmp_path, row):
    shutil.copytree(SAMPLE, tmp_path / "pack")
    rules = tmp_path / "pack" / "rules.toml"
    rules.write_text(rules.read_text() + f'\n[prayers.Odd]\neffect = "revive"\n{row}\n')
    with pytest.raises(RulesPackError, match="Odd"):
        with_rules_pack(tmp_path / "pack")
