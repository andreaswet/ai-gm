"""Beating many nations' ships brings hunters, and officials can be paid (D-258, issue #960)."""

from __future__ import annotations

import shutil

import pytest
from test_d20_dr_seafight import SAMPLE, Script, _alongside, _turn
from test_d20_dr_seafight import _state as _at_sea
from test_nations import _after, _in_port, _met, _world
from test_sailing import pack, rules  # noqa: F401

from aigm.core import Entity, GameState, Scene
from aigm.dice import Dice
from aigm.pipeline.items import item_deltas
from aigm.ruleset import Action, IntentError, RulesPackError, StateDelta
from aigm.rulesets.d20_dr import D20DR, with_rules_pack


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _wreck(rs: D20DR, state: dict):
    state["fight"] = _alongside(rs, state)
    orders = [{"order": "drop_anchor"}, {"order": "broadsides"}]
    result = _turn(rs, state, Script(6, 1, 20, 6, 6, 1), moves=[], orders=orders)
    return _after(rs, state, result), " ".join(result.details["notes"])


def test_beating_a_nations_ship_makes_the_party_notorious(rs):
    after, notes = _wreck(rs, _world(_at_sea(rs, theirs={"hp": 1})))
    assert after["entities"]["ann"]["notoriety"] == 10
    assert "Your notoriety rises to 10 of 100. Officials in any" in notes
    state = _world(_at_sea(rs, theirs={"hp": 1}))
    state["entities"]["ann"]["notoriety"] = 95
    after, notes = _wreck(rs, state)
    assert after["entities"]["ann"]["notoriety"] == 100 and "Officials" not in notes


def test_a_ship_without_a_flag_adds_nothing(rs):
    after, notes = _wreck(rs, _at_sea(rs, theirs={"hp": 1}))
    assert "notoriety" not in after["entities"]["ann"] and "notoriety" not in notes


def test_a_friendly_nation_stands_behind_the_party_against_its_rivals(rs):
    state = _world(_at_sea(rs, theirs={"hp": 1}))
    state["entities"]["south"] |= {"standing": {"score": 40}, "rivals": ["north"]}
    after, notes = _wreck(rs, state)
    assert "notoriety" not in after["entities"]["ann"]
    assert "The South stands behind you" in notes
    assert after["entities"]["north"]["standing"]["score"] == -20


def _bribe(rs: D20DR, fame: int, purse: int, score: int = 0, **params) -> tuple:
    state = _in_port(rs, score)
    state["scene"]["location"] = "gullhaven"
    state["entities"]["ann"] |= {"coins": {"silver": purse}, "notoriety": fame}
    result = rs.resolve(Action("pay_officials", "ann", params), state, Dice(1))
    ann = _after(rs, state, result)["entities"]["ann"]
    return result, ann["notoriety"], ann["coins"]["silver"]


def test_officials_take_silver_to_forget_even_in_a_shut_port(rs):
    assert _bribe(rs, 30, 1000)[1:] == (0, 400)
    assert _bribe(rs, 30, 1000, -90, silver=250)[1:] == (18, 760)
    assert _bribe(rs, 3, 1000, silver=900)[1:] == (0, 940)


def test_officials_refuse(rs):
    result, *left = _bribe(rs, 10, 120)
    assert not result.success and left == [10, 120]
    assert result.summary == "The officials want 200 silver; you have 120"
    result, *left = _bribe(rs, 10, 120, silver=19)  # never more than was offered
    assert result.summary == "The officials want at least 20 silver" and left == [10, 120]
    assert _bribe(rs, 0, 120)[0].summary == "You have no notoriety to pay off"
    state = _world(_at_sea(rs))
    state["entities"]["ann"]["notoriety"] = 10
    result = rs.resolve(Action("pay_officials", "ann", {}), state, Dice(1))
    assert not result.success and "only in a nation's port" in result.summary
    for silver in (0, -5, True, "all"):
        with pytest.raises(IntentError):
            _bribe(rs, 10, 120, silver=silver)


def _hunted(pack, rules, score: int, fame: int):  # noqa: F811
    """The label, flag and mind of each ship met by a party that notorious."""
    for after, done in _met(pack, rules, score, fame):
        assert any(r.label == "notoriety" for r in done.rolls) == (fame >= 10)
        assert after.entities["gull"].attrs["ship"]["met"] == ["patrol"]
        for ship in after.places_in_sight(after.place_chain("gull")):
            yield ship.attrs["label"], ship.attrs.get("nation_flag"), ship.attrs["sighted"]["mind"]


def test_hunters_come_for_a_notorious_party(pack, rules):  # noqa: F811
    met = list(_hunted(pack, rules, 0, 100))
    assert met and {mind for *_, mind in met} == {"hunts"}
    assert {flag for _, flag, _ in met} == {None, "north"}  # a captain alone, or the coldest's
    assert ("Northern cog 2", "north", "hunts") in met
    assert not any(label == "Cog" for label, *_ in _hunted(pack, rules, 0, 9))
    # Nobody sends ships after a party that every nation likes.
    assert {flag for _, flag, _ in _hunted(pack, rules, 40, 100)} == {None}


def test_the_ships_panel_shows_it(rs):
    state = _in_port(rs, 0)
    assert "Notoriety" not in dict(rs.helm(state).facts)
    state["entities"]["ann"]["notoriety"] = 9
    assert dict(rs.helm(state).facts)["Notoriety"] == "9 of 100"
    state["entities"]["ann"]["notoriety"] = 34
    assert dict(rs.helm(state).facts)["Notoriety"] == "34 of 100 · draws hunters"


def test_only_code_sets_it(rs):
    state = _in_port(rs, 0)
    assert not rs.validate_delta(StateDelta("create", "ann", "notoriety", 5), state)
    assert not rs.validate_delta(StateDelta("set", "ann", "notoriety", 101), state)


def test_a_pack_without_the_table_has_no_such_action(rs, tmp_path):
    def kinds(ruleset: D20DR) -> str:
        return str(ruleset.action_schema())

    assert "pay_officials" in kinds(rs) and "20 silver takes one point" in kinds(rs)
    shutil.copytree(SAMPLE, tmp_path / "sea")
    file = tmp_path / "sea" / "rules.toml"
    text = file.read_text()
    file.write_text(text.replace("[sea.notoriety]\nbeaten = 10\nbribe = 20\n", ""))
    plain = with_rules_pack(tmp_path / "sea")
    assert "pay_officials" not in kinds(plain)
    after, _ = _wreck(plain, _world(_at_sea(plain, theirs={"hp": 1})))
    assert "notoriety" not in after["entities"]["ann"]
    file.write_text(text.replace("bribe = 20", "bribe = 0"))
    with pytest.raises(RulesPackError, match="bribe 1 or more"):
        with_rules_pack(tmp_path / "sea")
    file.write_text(text.replace("from = 40", "from = 0"))
    with pytest.raises(RulesPackError, match="hunters.crown.from"):
        with_rules_pack(tmp_path / "sea")


def test_the_story_does_not_take_the_bribe_again():
    state = GameState(scene=Scene(None, ["ann", "clerk"]))
    state.add(Entity("ann", "character", {"name": "Ann", "coins": {"silver": 100}}))
    state.add(Entity("clerk", "character", {"name": "Clerk"}))
    row = {"id": "ann", "item": "silver coins", "count": 60}
    for change in ({"change": "used"}, {"change": "given", "to": "clerk"}):
        report = {"items": [{**row, **change}]}
        deltas, bad = item_deltas(report, state, ["ann"], {"silver": 1}, {"ann": {"silver": 60}})
        assert not deltas and bad[0][1] == "the rules already used it up"
