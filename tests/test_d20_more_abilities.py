"""Abilities for camp, cooking, water, far shots, instruments and new schools (issue #414,
D-093). The sample pack's abilities and instruments are made up."""

from __future__ import annotations

import pytest
from test_d20_camp import _wild
from test_d20_fight_abilities import RS, _sets
from test_d20_fight_abilities import _state as _fight
from test_d20_food import _do
from test_d20_food import _state as _outdoors
from test_d20_perils import RULES, Scripted, _apply, _call
from test_d20_perils import _state as _swimmer
from test_d20_ranged import _banes, _shoot
from test_d20_ranged import _state as _range
from test_d20_study import _act
from test_d20_study import _state as _mage

from aigm.core import FIGHT_TARGET
from aigm.dice import Dice
from aigm.ruleset import Action, IntentError
from aigm.rulesets.d20 import abilities, camp, experience, perils

SAFE = {"safe": True, "safety_reason": "nothing hunts here"}


def _shift(state: dict, dice: Dice, **params: object):
    action = Action(
        "rest",
        "pc",
        {"unit": "shift", "where": "wild", "interrupted": False, "reason": "quiet", **SAFE}
        | params,
    )
    return RS.resolve(action, state, dice)


def _camper(*names: str, **sheet: object) -> dict:
    state = _wild(**sheet)
    state["entities"]["pc"]["abilities"] = list(names)
    return state


def test_a_free_camp_ability_skips_the_roll_and_keeps_its_tent_to_itself() -> None:
    state = _camper("Lone sleeper", items={"Lean-to": 1})
    shared: dict = {"start": 0}
    sleeper = abilities.camp_use(RS.pack.abilities, state["entities"]["pc"], [], npc=False)
    slip: list = []
    assert camp.sleep(RS, "pc", state, "wild", shared, Scripted(20, 20), slip, sleeper) is None
    assert "tent" not in shared and ["Wren", "Lone sleeper: makes camp without a roll"] in slip
    rested = _shift(state, Scripted(20, 20))
    assert rested.success and "abilities" not in rested.details  # nothing to pay


def test_a_paid_camp_ability_is_named_paid_and_pitches_the_tent_for_others() -> None:
    state = _camper("Camp-wise", items={"Lean-to": 1}, wp=4)
    assert not _shift(state, Scripted(20, 20)).success  # not named: rolls and fails
    rested = _shift(state, Scripted(20, 20), abilities=["Camp-wise"])
    assert rested.success and rested.details["abilities"][0]["name"] == "Camp-wise"
    assert rested.details["rest_interval"]["tent"]["room"] == 1
    with pytest.raises(IntentError, match="needs 1 WP"):
        _shift(_camper("Camp-wise", wp=0), Dice(1), abilities=["Camp-wise"])
    with pytest.raises(IntentError, match="doesn't have Camp-wise"):
        _shift(_camper(), Dice(1), abilities=["Camp-wise"])


def test_a_cook_ability_cooks_without_a_roll_and_costs_its_wp() -> None:
    state = _outdoors(items={"Raw meat": 3}, abilities=["Pot-master"])
    cooked = _do(state, Scripted(20), how="cook", abilities=["Pot-master"])
    assert cooked.success and "Pot-master" in str(cooked.details["slip"])
    wp = [d.value for d in cooked.deltas if d.target == "p" and d.path == "wp"]
    assert wp == [state["entities"]["p"]["wp"] - 1]
    with pytest.raises(IntentError, match="cooking only"):
        _do(state, Dice(1), how="gather", abilities=["Pot-master"])
    with pytest.raises(IntentError, match="doesn't have"):
        _do(_outdoors(items={"Raw meat": 1}), Dice(1), how="cook", abilities=["Pot-master"])
    assert "abilities" in str(RS.action_schema())


def test_a_water_ability_keeps_its_user_safe_for_one_round() -> None:
    state, _ = _call(
        _swimmer(fight=True, armor="Plate", abilities=["Water-legs"]), "water", where="in"
    )
    with pytest.raises(IntentError, match="in the water"):
        RULES.resolve(
            Action("ability", "pc", {"name": "Water-legs"}),
            _swimmer(abilities=["Water-legs"]),
            Dice(1),
        )
    used = RULES.resolve(Action("ability", "pc", {"name": "Water-legs"}), state, Dice(1))
    assert (
        used.details["free_ability"]
        and RULES.cannot_act(Action("ability", "pc", {"name": "Water-legs"}), state) is None
    )
    state = _apply(state, used)
    pc = state["entities"]["pc"]
    assert pc["water_safe"] and not perils.melee_banes(pc)
    dice = Scripted()
    state = _apply(state, RULES.upkeep(state, dice))
    assert not dice.log and state["entities"]["pc"]["water_safe"] is False  # no roll, then over
    assert perils.melee_banes(state["entities"]["pc"]) == ["fighting in water"]


def test_a_far_shot_takes_away_the_range_bane_and_is_paid() -> None:
    far = _range(meters=25, abilities=["Far sight"], wp=5)
    shot = _shoot(far, Scripted(3, 3, 4, 2), abilities=["Far sight"])
    assert _banes(shot) == [] and ("pc", "wp") in {(d.target, d.path) for d in shot.deltas}
    with pytest.raises(IntentError, match="beyond the weapon's range"):
        _shoot(_range(meters=15, abilities=["Far sight"], wp=5), Dice(1), abilities=["Far sight"])
    seen = RS.resolve(Action("ability", "pc", {"name": "Far sight"}), far, Dice(1))
    assert seen.details["gm_tells"]


def test_an_instrument_lowers_a_songs_cost_or_widens_its_reach() -> None:
    state = _fight("Rally song")
    state["entities"]["pc"]["items"] = {"Reed pipe": 1, "War drum": 1}
    state["fight"] = {**state["fight"], "distance": {"orc": 20}}
    piped = RS.resolve(
        Action("ability", "pc", {"name": "Rally song", "target": "foes"}), state, Dice(1)
    )
    assert _sets(piped)[("pc", "wp")] == state["entities"]["pc"]["wp"] - 1
    assert ["Instrument", "Reed pipe"] in piped.details["slip"]
    song = [d.value for d in piped.deltas if d.target == FIGHT_TARGET][-1]["song"]
    assert RS._song({"fight": {**state["fight"], "song": song}}, "orc", True) == []  # 20 m off
    drummed = RS.resolve(
        Action("ability", "pc", {"name": "Rally song", "target": "foes", "item": "War drum"}),
        state,
        Dice(1),
    )
    assert _sets(drummed)[("pc", "wp")] == state["entities"]["pc"]["wp"] - 3
    song = [d.value for d in drummed.deltas if d.target == FIGHT_TARGET][-1]["song"]
    assert RS._song({"fight": {**state["fight"], "song": song}}, "orc", True) == ["Rally song"]
    with pytest.raises(IntentError, match="carries no Harp"):
        RS.resolve(Action("ability", "pc", {"name": "Rally song", "item": "Harp"}), state, Dice(1))


def test_each_school_ability_allows_one_more_school() -> None:
    state = _mage(abilities=["Spark of the gift"], talent_schools=["Emberlore"])
    with pytest.raises(IntentError, match="once for each school"):
        _act(state, "learn_school", Scripted(3), school="Emberlore", teacher="mags")
    fresh = _mage(abilities=["Spark of the gift"])
    learned = _act(fresh, "learn_school", Scripted(3), school="Emberlore", teacher="mags")
    assert [d.value for d in learned.deltas if d.path == "talent_schools"] == [["Emberlore"]]
    char = fresh["entities"]["pc"]
    assert "Spark of the gift" in experience.eligible(RS, char)  # may be taken again
    twice = abilities.grant(RS.pack.abilities, char, ["Spark of the gift"])
    assert twice["abilities"].count("Spark of the gift") == 2
