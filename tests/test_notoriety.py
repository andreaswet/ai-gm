"""Nations put a price on the party's head, which brings hunters (D-258, D-376)."""

from __future__ import annotations

import shutil

import pytest
from test_d20_dr_seafight import SAMPLE, Script, _alongside, _turn
from test_d20_dr_seafight import _state as _at_sea
from test_nations import _after, _in_port, _met, _world
from test_sailing import pack, rules  # noqa: F401

from aigm.core import Entity, GameState, Scene
from aigm.core.standing import price
from aigm.dice import Dice
from aigm.pipeline.items import item_deltas
from aigm.ruleset import Action, IntentError, RulesPackError
from aigm.rulesets.d20_dr import D20DR, with_rules_pack


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _wreck(rs: D20DR, state: dict):
    state["fight"] = _alongside(rs, state)
    orders = [{"order": "drop_anchor"}, {"order": "broadsides"}]
    result = _turn(rs, state, Script(6, 1, 20, 6, 6, 1), moves=[], orders=orders)
    return _after(rs, state, result), " ".join(result.details["notes"])


def _price(state: dict, nation: str = "north") -> int:
    return price(state["entities"][nation])


def test_beating_a_nations_ship_puts_a_price_on_the_partys_head(rs):
    after, notes = _wreck(rs, _world(_at_sea(rs, theirs={"hp": 1})))
    assert _price(after) == 200 and not _price(after, "south")
    assert "The North puts a price on your head: 200 silver. Officials in its" in notes
    after, notes = _wreck(rs, _world(_at_sea(rs, theirs={"hp": 1}), price=1900))
    assert _price(after) == 2000 and "Officials" not in notes
    assert "raises the price on your head to 2,000 silver" in notes


def test_a_ship_without_a_flag_adds_nothing(rs):
    _, notes = _wreck(rs, _at_sea(rs, theirs={"hp": 1}))
    assert "price" not in notes


def _letter(state: dict, against: str, **more) -> dict:
    held = {"player": {"against": against, "until": 60, "owed": 0, **more}}
    state["entities"]["south"]["letters_of_marque"] = held
    return state


def test_a_letter_of_marque_pays_for_the_enemys_ships_and_the_enemy_wants_you(rs):
    state = _letter(_world(_at_sea(rs, theirs={"hp": 1})), "north")
    after, notes = _wreck(rs, state)
    assert after["entities"]["south"]["letters_of_marque"]["player"]["owed"] == 100
    assert "The South owes you 100 silver, paid in its ports." in notes
    assert _price(after) == 200  # a hero to one is a pirate to the other


def test_a_ship_without_a_flag_leaves_the_letter_alone(rs):
    state = _letter(_world(_at_sea(rs, theirs={"hp": 1})), "north", owed=300)
    del state["entities"]["raven"]["nation_flag"]
    after, notes = _wreck(rs, state)
    assert after["entities"]["south"]["letters_of_marque"]["player"]["owed"] == 300
    assert "letter" not in notes


def test_robbing_anybody_else_voids_the_letter(rs):
    state = _letter(_world(_at_sea(rs, theirs={"hp": 1})), "west", owed=300)
    state["entities"]["west"] = {**state["entities"]["south"], "name": "The West"}
    del state["entities"]["west"]["letters_of_marque"]
    after, notes = _wreck(rs, state)
    assert after["entities"]["south"]["letters_of_marque"] == {}
    assert "That ship was not The West's: your letter of marque from The South is void" in notes
    ended = _letter(_world(_at_sea(rs, theirs={"hp": 1})), "west", owed=300, over=True)
    after, notes = _wreck(rs, ended)  # what an ended letter still owes stays owed
    assert "letter" not in notes
    assert after["entities"]["south"]["letters_of_marque"]["player"]["owed"] == 300


def test_a_nation_at_war_is_glad_too(rs):
    state = _world(_at_sea(rs, theirs={"hp": 1}))
    state["entities"]["north"]["rivals"] = []
    state["entities"]["north"]["at_war"] = {"south": {"since": 1, "why": "sugar"}}
    after, _ = _wreck(rs, state)
    assert after["entities"]["south"]["standing"]["score"] == 8


def _bribe(rs: D20DR, wanted: int, purse: int, score: int = 0, **params) -> tuple:
    state = _in_port(rs, score, wanted)
    state["scene"]["location"] = "gullhaven"
    state["entities"]["ann"] |= {"coins": {"silver": purse}}
    result = rs.resolve(Action("pay_officials", "ann", params), state, Dice(1))
    after = _after(rs, state, result)
    return result, _price(after), after["entities"]["ann"]["coins"]["silver"]


def test_officials_take_silver_to_forget_even_in_a_shut_port(rs):
    assert _bribe(rs, 600, 1000)[1:] == (0, 400)
    assert _bribe(rs, 600, 1000, -90, silver=250)[1:] == (350, 750)
    assert _bribe(rs, 60, 1000, silver=900)[1:] == (0, 940)


def test_officials_refuse(rs):
    result, *left = _bribe(rs, 200, 120)
    assert not result.success and left == [200, 120]
    assert result.summary == "The officials want 200 silver; you have 120"
    assert _bribe(rs, 0, 120)[0].summary == "The North has put no price on your head"
    state = _world(_at_sea(rs), price=200)
    result = rs.resolve(Action("pay_officials", "ann", {}), state, Dice(1))
    assert not result.success and "only in a nation's port" in result.summary
    for silver in (0, -5, True, "all"):
        with pytest.raises(IntentError):
            _bribe(rs, 200, 120, silver=silver)


def _hunted(pack, rules, score: int, wanted: int):  # noqa: F811
    """The label, flag and mind of each ship met by a party that notorious."""
    for after, done in _met(pack, rules, score, wanted):
        assert any(r.label == "notoriety" for r in done.rolls) == (wanted >= 200)
        assert after.entities["gull"].attrs["ship"]["met"] == ["patrol"]
        for ship in after.places_in_sight(after.place_chain("gull")):
            yield ship.attrs["label"], ship.attrs.get("nation_flag"), ship.attrs["sighted"]["mind"]


def test_hunters_come_for_a_notorious_party(pack, rules):  # noqa: F811
    met = list(_hunted(pack, rules, 0, 2000))
    assert met and {mind for *_, mind in met} == {"hunts"}
    assert {flag for _, flag, _ in met} == {None, "north"}  # a captain alone, or the coldest's
    assert ("Northern cog 2", "north", "hunts") in met
    assert not any(label == "Cog" for label, *_ in _hunted(pack, rules, 0, 180))
    # Being liked doesn't help while the price stands.
    assert {flag for _, flag, _ in _hunted(pack, rules, 40, 2000)} == {None, "north"}


def test_the_ships_panel_shows_it(rs):
    def shown(wanted: int) -> str | None:
        return dict(rs.helm(_in_port(rs, 0, wanted)).facts).get("Price on your head")

    assert shown(0) is None
    assert shown(180) == "180 silver"
    assert shown(1240) == "1,240 silver · hunted"


def test_a_pack_without_the_table_has_no_such_action(rs, tmp_path):
    def kinds(ruleset: D20DR) -> str:
        return str(ruleset.action_schema())

    assert "pay_officials" in kinds(rs)
    shutil.copytree(SAMPLE, tmp_path / "sea")
    file = tmp_path / "sea" / "rules.toml"
    text = file.read_text()
    file.write_text(text.replace("[sea.notoriety]\nbeaten = 10\nbribe = 20\n", ""))
    plain = with_rules_pack(tmp_path / "sea")
    assert "pay_officials" not in kinds(plain)
    after, _ = _wreck(plain, _world(_at_sea(plain, theirs={"hp": 1})))
    assert not _price(after)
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
