"""Rituals that reach past one body (D-373, #1208), on the sample pack's made-up ones."""

from __future__ import annotations

import shutil

import pytest
from test_d20_dr_magic import SAMPLE, Script, _apply, _do, _state

from aigm.core.state import IN_SIGHT_OF
from aigm.dice import Dice
from aigm.ruleset import IntentError, RulesPackError
from aigm.rulesets.d20_dr import D20DR, with_rules_pack, yard
from aigm.rulesets.d20_dr.fight import _fight_shifts
from aigm.rulesets.d20_dr.sheet import DAY, HOUR, Changes


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _cast(rs, state, ritual, *rolls, **params):
    """Cast with 2 rituals a day (a d4 of 1, +1 Spirit) and the test at 15."""
    dice = Script(1, 15, *rolls)
    done = _do(rs, state, "cast_ritual", dice, ritual=ritual, **params)
    assert not dice.values, "a roll the test expected never came"
    return done


def _notes(done) -> list[str]:
    return done.details["notes"]


def test_a_reaction_rises_a_level_and_past_the_top_is_love(rs):
    state = _state(rs, rituals=["Soft word"])
    state["entities"]["rat"]["reaction"] = "wary"
    done = _cast(rs, state, "Soft word", targets=["rat"])
    assert "Rat is now indifferent." in _notes(done)
    assert _apply(state, done)["entities"]["rat"]["reaction"] == "indifferent"
    state["entities"]["rat"]["reaction"] = "eager to help"
    done = _cast(rs, state, "Soft word", 2, targets=["rat"])  # d4 2 + Spirit 1
    assert "Rat is smitten for 3 days." in _notes(done)
    assert _apply(state, done)["entities"]["rat"]["effects"] == {"smitten": 3 * DAY}


def test_someone_with_no_reaction_yet_is_rolled_first(rs):
    state = _state(rs, rituals=["Soft word"])
    done = _cast(rs, state, "Soft word", 2, 3, targets=["rat"])  # wary, then one up
    assert "Rat is now indifferent." in _notes(done)


def test_a_few_roll_anew_and_the_rest_are_spared(rs):
    state = _state(rs, rituals=["Muddled heads"])
    for name in ("Bo", "Cy"):
        state["entities"][name.lower()] = {**state["entities"]["rat"], "name": name}
        state["scene"]["present"].append(name.lower())
    who = ["rat", "bo", "cy"]
    done = _cast(rs, state, "Muddled heads", 1, 1, 1, 6, 5, targets=who)  # d4 1 + Spirit 1
    after = _apply(state, done)["entities"]
    assert (after["rat"]["reaction"], after["bo"]["reaction"]) == ("hostile", "eager to help")
    assert "reaction" not in after["cy"]
    assert "It reaches 2 and spares Cy." in _notes(done)


def test_a_foe_who_comes_to_mean_well_stands_down(rs):
    state = _state(rs, rituals=["Soft word"])
    state["entities"]["rat"]["reaction"] = "indifferent"
    state["fight"] = {"first": "pcs", "round": 1, "foes": ["rat"]}
    done = _cast(rs, state, "Soft word", targets=["rat"])
    assert "Rat is now warm and gives up the fight." in _notes(done)
    assert _apply(state, done)["entities"]["rat"]["surrendered"] is True


def test_heroes_feel_what_their_player_says(rs):
    state = _state(rs, rituals=["Soft word"])
    with pytest.raises(IntentError):
        _cast(rs, state, "Soft word", targets=["ann"])


def test_a_light_falls_on_every_attack_where_it_is_once(rs):
    state = _state(rs, rituals=["Lamp of noon"])
    done = _cast(rs, state, "Lamp of noon", 3, 4)
    state = _apply(state, done)
    assert state["entities"]["ann"]["effects"] == {"in a glare": 7 * HOUR}
    state["entities"]["bo"] = {"kind": "character", "name": "Bo"}
    state["scene"]["present"].append("bo")
    state["entities"]["rat"]["effects"] = {"in a glare": DAY}  # a second lamp adds nothing
    changes = Changes(state)
    for own, other in (("ann", "rat"), ("rat", "ann"), ("bo", "rat")):
        assert _fight_shifts(rs.pack, changes, own, other, True) == [("in a glare", -4)]
        assert _fight_shifts(rs.pack, changes, own, other, False) == [("in a glare", 4)]
    state["scene"]["present"] = ["bo", "cat"]  # those with a lamp are elsewhere
    state["entities"]["cat"] = {"kind": "character", "name": "Cat"}
    assert _fight_shifts(rs.pack, Changes(state), "bo", "cat", True) == []


def test_a_name_far_away_tests_or_dies_in_time(rs):
    state = _state(rs, rituals=["Inked name"])
    state["scene"]["present"] = ["ann"]
    with pytest.raises(IntentError, match="met"):  # a person the setting has, not met yet
        _cast(rs, state, "Inked name", targets=["rat"])
    state["entities"]["rat"]["last_place"] = "deck"
    saved = _cast(rs, state, "Inked name", 2, 12, targets=["rat"])
    assert "Rat resists (12 against DR 12)." in _notes(saved)
    done = _cast(rs, state, "Inked name", 2, 11, targets=["rat"])
    state = _apply(state, done)
    assert "Rat is mortally marked for 2 days: dead when the time is up." in _notes(done)
    state["clock"] = 2 * DAY - 1
    early = _apply(state, _do(rs, state, "test", Dice(1), ability="spirit", dr=12))
    assert not early["entities"]["rat"].get("dead")
    state["clock"] = 2 * DAY
    late = _apply(state, _do(rs, state, "test", Dice(1), ability="spirit", dr=12))
    assert late["entities"]["rat"]["dead"] is True
    with pytest.raises(IntentError, match="met"):
        _cast(rs, state, "Inked name", targets=["nobody"])


def _aboard(rs, *rituals: str) -> dict:
    state = _state(rs, rituals=list(rituals), own_ship="gull")
    state["entities"]["gull"] = {"kind": "place", "label": "Gull", "ship": {"type": "cog"}}
    state["entities"]["tern"] = {
        "kind": "place", "label": "Tern", IN_SIGHT_OF: "gull", "ship": {"type": "cog"},
    }  # fmt: skip
    return state


@pytest.mark.parametrize(("wind", "shift"), [(None, 1), ("stronger", 1), ("weaker", -1)])
def test_the_wind_shifts_every_ship_there_for_some_hours(rs, wind, shift):
    state = _aboard(rs, "Sky's leash")
    asked = {"wind": wind} if wind else {}
    done = _cast(rs, state, "Sky's leash", 3, **asked)
    after = _apply(state, done)["entities"]
    assert "The weather obeys Ann for 3 hours." in _notes(done)
    grows = "weaker: every ship here has Speed −1." if shift < 0 else "stronger"
    assert any(n.startswith(f"The wind grows {grows}") for n in _notes(done))
    for ship in ("gull", "tern"):
        assert yard.boon(after[ship]["ship"], "speed", 3 * HOUR - 1) == shift
        assert yard.boon(after[ship]["ship"], "speed", 3 * HOUR) == 0


def test_the_weather_obeys_ashore_too(rs):
    done = _cast(rs, _state(rs, rituals=["Sky's leash"]), "Sky's leash", 1)
    assert "The weather obeys Ann for 1 hour." in _notes(done)


def test_a_beast_rises_near_the_ship_and_can_be_fought(rs):
    state = _aboard(rs, "Deep call")
    done = _cast(rs, state, "Deep call")
    (made,) = [d for d in done.deltas if d.op == "create"]
    assert made.value[IN_SIGHT_OF] == "gull" and made.value["ship"] == {"type": "sea_beast"}
    assert "Sea beast rises near Gull." in _notes(done)
    ashore = _cast(rs, _state(rs, rituals=["Deep call"]), "Deep call")
    assert not [d for d in ashore.deltas if d.op == "create"]
    assert "Sea beast rises in the nearest water." in _notes(ashore)


def test_a_failed_toll_is_paid_by_the_caster_with_no_mishap(rs):
    state = _state(rs, rituals=["Toll"], hp=20, max_hp=20)
    dice = Script(1, 2, 1, 2, 3)
    done = _do(rs, state, "cast_ritual", dice, ritual="Toll", targets=["rat"])
    after = _apply(state, done)["entities"]
    assert not done.success and after["ann"]["hp"] == 14 and after["rat"]["hp"] == 10
    assert "mishaps" not in after["ann"] and after["ann"]["rituals_locked"] == {"Toll": DAY}


@pytest.mark.parametrize(("clock", "until"), [(0, DAY // 2), (DAY // 2, DAY + DAY // 2)])
def test_a_hound_leaves_at_sunset(rs, clock, until):
    state = {**_state(rs, rituals=["Pale hound"]), "clock": clock}
    done = _do(rs, state, "cast_ritual", Script(1, 15), ritual="Pale hound")
    assert any(d.path == "_summoned" and d.value["until"] == until for d in done.deltas)
    assert any(n.endswith("side until sunset.") for n in _notes(done))


@pytest.mark.parametrize(
    ("row", "why"),
    [
        ('effect = "call"\nfoe = "teapot"', "ships"),
        ('effect = "sway"\ncondition = "teapot"', "condition"),
        ('effect = "heal"\nroll = "d4"\nrebound = true', "rebound"),
        ('effect = "heal"\nroll = "d4"\ncount = "d4"', "count"),
        ('effect = "weather"', "how long"),
    ],
)
def test_a_pack_that_makes_no_sense_is_refused(tmp_path, row, why):
    pack = shutil.copytree(SAMPLE, tmp_path / "pack")
    with (pack / "rules.toml").open("a") as file:
        file.write(f"\n[rituals.Odd]\n{row}\n")
    with pytest.raises(RulesPackError, match=why):
        with_rules_pack(pack)


def test_the_slip_names_the_ritual_and_says_what_it_did(rs):
    state = _state(rs, rituals=["Soft word", "Sea legs"])
    state["entities"]["rat"]["reaction"] = "wary"
    done = _do(rs, state, "cast_ritual", Script(1, 20), ritual="Soft word", targets=["rat"])
    assert done.details["test_label"] == "Soft word"
    assert done.details["slip"] == [
        ["Spirit", "21 against DR 12"],
        ["Effect", "Rat is now indifferent. A natural 20: the GM decides what more comes of it."],
    ]
    done = _cast(rs, state, "Sea legs", 3)
    assert done.details["slip"][1] == ["Effect", "It lasts 4 hours."]
    done = _do(rs, state, "cast_ritual", Script(1, 2, 1, 2), ritual="Sea legs")
    assert done.details["slip"][1] == ["Effect", "Mishap 1: The sea bites back."]


def test_a_day_with_no_rituals_left_says_so(rs):
    state = _state(rs, rituals=["Sea legs"], casts={"day": 0, "left": 0})
    done = _do(rs, state, "cast_ritual", Script(), ritual="Sea legs")
    assert done.details["slip"] == [["Effect", "Ann has cast all the rituals they can today."]]


def test_the_slip_names_the_relic(rs):
    state = _state(rs, items={"Salt cup": 1}, hp=5, max_hp=8)
    done = _do(rs, state, "use_relic", Script(1, 2), relic="Salt cup", targets=["ann"])
    assert done.details["test_label"] == "Salt cup"
    assert done.details["slip"][0] == ["Spirit", "3 against DR 12"]
    assert done.details["slip"][1][1].startswith("Ann regains 2 HP.")
