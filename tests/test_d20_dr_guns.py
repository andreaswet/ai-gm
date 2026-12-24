"""A ship's type sets how many crew and cannons it can have (D-266, issue #978)."""

from __future__ import annotations

import pytest
from test_d20_dr_seafight import SAMPLE, Script, _alongside, _sail
from test_d20_dr_seafight import _state as _at_sea

from aigm.dice import Dice
from aigm.ruleset import Action, IntentError
from aigm.rulesets.d20_dr import D20DR, guns, seafight, ships, with_rules_pack


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _cannons(rs: D20DR, held: dict) -> tuple[int, int, int]:
    block = ships.block({"ship": held}, rs.pack.ships)
    ship = (rs.pack.ships[held["type"]], rs.pack.sea.upgrades, block)
    return guns.most(*ship), guns.mounted(*ship), guns.fired(*ship)


def _facts(rs: D20DR, held: dict) -> dict[str, str]:
    block = ships.block({"ship": held}, rs.pack.ships)
    return dict(guns.facts(rs.pack.ships[held["type"]], rs.pack.sea.upgrades, block))


def _shift(rs: D20DR, state: dict, way: str, count: int) -> dict:
    result = rs.resolve(Action("cannons", "ann", {"way": way, "count": count}), state, Dice(1))
    assert all(rs.validate_delta(d, state) for d in result.deltas)
    ship = next(d.value for d in result.deltas if d.target == "gull")
    return {
        **state,
        "entities": {**state["entities"], "gull": {**state["entities"]["gull"], "ship": ship}},
    }


def test_a_ship_has_its_types_full_set_unless_it_lacks_some(rs):
    assert _cannons(rs, {"type": "cog"}) == (10, 10, 10)
    assert _cannons(rs, {"type": "cog", "unarmed": 4}) == (10, 6, 6)
    assert _cannons(rs, {"type": "skiff"}) == (0, 0, 0)
    assert _cannons(rs, {"type": "cog", "crew": 6}) == (10, 10, 10)  # the least crew is enough
    assert _cannons(rs, {"type": "cog", "crew": 3}) == (10, 10, 5)
    assert _cannons(rs, {"type": "cog", "crew": 3, "unarmed": 9}) == (10, 1, 1)


def test_the_upgrade_that_adds_a_broadside_adds_its_cannons(rs):
    assert _cannons(rs, {"type": "cog", "upgrades": ["more_guns"]}) == (20, 20, 20)
    assert _cannons(rs, {"type": "warship", "upgrades": ["more_guns"]}) == (32, 32, 32)
    assert _cannons(rs, {"type": "cog", "upgrades": ["more_guns"], "unarmed": 5}) == (20, 15, 15)


def test_the_player_sees_crew_and_cannons(rs):
    assert _facts(rs, {"type": "cog"}) == {"Crew": "20 of 20", "Cannons": "10 of 10"}
    assert _facts(rs, {"type": "cog", "unarmed": 4})["Cannons"] == "6 of 10 · weaker broadsides"
    assert _facts(rs, {"type": "cog", "unarmed": 10})["Cannons"] == "0 of 10 · no broadsides"
    assert _facts(rs, {"type": "cog", "crew": 3}) == {
        "Crew": "3 of 20 · needs 6 to fire all cannons",
        "Cannons": "10 of 10 · crew to fire 5",
    }
    assert _facts(rs, {"type": "skiff", "crew": 0}) == {"Crew": "0 of 4 · needs 1"}
    assert _facts(rs, {"type": "sea_beast"}) == {}


@pytest.mark.parametrize(
    ("mine", "damage"), [({}, 8), ({"unarmed": 5}, 4), ({"crew": 1}, 1), ({"crew": 3}, 4)]
)
def test_fewer_cannons_do_less_damage_in_proportion(rs, mine, damage):
    """2d6 = 9 on a hit, and the hull takes 1: 9, then 5, 2 and 5."""
    state = _at_sea(rs, mine)
    sail = _sail(rs, state, _alongside(rs, state), Script(19, 4, 5, 1))
    sail.fire("gull", "broadsides", "raven", None)
    assert sail.block("raven")["hp"] == 40 - damage
    told = any("which does less damage" in note for note in sail.changes.notes)
    assert told is bool(mine)


def test_a_ship_with_no_cannons_fires_no_broadside(rs):
    state = _at_sea(rs, {"unarmed": 10}, {"unarmed": 10})
    sail = _sail(rs, state, _alongside(rs, state), Script(19, 3, 1))
    with pytest.raises(IntentError, match="no cannons the crew can fire"):
        seafight._party_fire(sail, "gull", "broadsides", "raven", None)
    seafight.enemy_turn(sail, "raven", "gull")
    assert not any("broadsides" in note for note in sail.changes.notes)


def test_spare_cannons_are_cargo_until_they_are_mounted(rs):
    state = _at_sea(rs, {"unarmed": 6, "cargo": 3, "hold": {"rum": 1, "bronze cannons": 2}})
    armed = _shift(rs, state, "mount", 5)
    ship = armed["entities"]["gull"]["ship"]
    assert (ship["unarmed"], ship["hold"], ship["cargo"]) == (1, {"rum": 1}, 1)
    with pytest.raises(IntentError, match="at most 10 cannons, and has 9"):
        _shift(rs, armed, "mount", 2)
    assert ship["deck_guns"] == 3  # the rest of the second slot isn't lost
    last = _shift(rs, armed, "mount", 1)["entities"]["gull"]["ship"]
    assert (last["unarmed"], last["deck_guns"], last["cargo"]) == (0, 2, 1)
    with pytest.raises(IntentError, match="2 spare cannons"):
        less = {**last, "unarmed": 5}
        _shift(rs, _at_sea(rs, less), "mount", 3)
    with pytest.raises(IntentError, match="4 in each"):
        _shift(rs, armed, "stow", 3)
    stowed = _shift(rs, armed, "stow", 8)["entities"]["gull"]["ship"]
    assert (stowed["unarmed"], stowed["hold"]) == (9, {"rum": 1, "cannons": 2})
    lost = _shift(rs, armed, "lose", 9)["entities"]["gull"]["ship"]
    assert (lost["unarmed"], lost["cargo"]) == (10, 1)
    with pytest.raises(IntentError, match="has 9 cannons mounted"):
        _shift(rs, armed, "lose", 10)


def test_cannons_of_every_kind_in_the_hold_can_be_mounted(rs):
    held = {"bronze cannons": 1, "iron cannons": 1, "rum": 1}
    state = _at_sea(rs, {"unarmed": 8, "cargo": 3, "hold": held})
    ship = _shift(rs, state, "mount", 8)["entities"]["gull"]["ship"]
    assert (ship["unarmed"], ship["hold"]) == (0, {"rum": 1})


def test_cannonballs_are_no_cannons_and_a_full_hold_takes_none(rs):
    state = _at_sea(rs, {"unarmed": 6, "cargo": 8, "hold": {"cannon balls": 8}})
    with pytest.raises(IntentError, match="0 spare cannons"):
        _shift(rs, state, "mount", 1)
    with pytest.raises(IntentError, match="room for 0 more"):
        _shift(rs, state, "stow", 4)
