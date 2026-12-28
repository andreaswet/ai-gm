"""The d20_dr fight panel, its buttons and the luck bar (D-035, issue #481)."""

from __future__ import annotations

from pathlib import Path

import pytest
from aigm_d20_dr import D20DR, with_rules_pack

from aigm.dice import Dice
from aigm.ruleset import Bar, ExtraBars, IntentError

SAMPLE = Path(__file__).resolve().parents[3] / "playtests" / "rules" / "d20_dr-sample"
FOE = {"kind": "character", "name": "Brute", "hp": 8, "max_hp": 8, "armor": 0}


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _fight(rs: D20DR, **pc: object) -> dict:
    hero = {"kind": "character", **rs.new_character({"name": "Hero"}), **pc}
    return {
        "entities": {"pc": hero, "foe": dict(FOE), "gone": {**FOE, "name": "Coward", "fled": True}},
        "party": ["pc"],
        "fight": {"first": "pcs", "round": 2, "foes": ["foe", "gone"]},
        "turn": 1,
    }


def _buttons(rs, state) -> dict:
    shown = rs.panel("pc", state)
    assert shown is not None
    return {b.id: b for b in shown.buttons}


def test_the_luck_bar(rs):
    assert isinstance(rs, ExtraBars)
    assert rs.bars({"luck": 1, "luck_die": 4}) == (Bar("Luck", 1, 4),)
    assert rs.bars({"name": "a rock"}) == ()


def test_the_fight_panel_lists_everyone_and_offers_standing_foes(rs):
    state = _fight(rs, weapon="Club")
    shown = rs.panel("pc", state)
    assert shown.heading == "Round 2"
    assert [(r.id, r.detail) for r in shown.rows] == [
        ("pc", "standing"),
        ("foe", "standing"),
        ("gone", "fled"),
    ]
    attack = _buttons(rs, state)["attack"]
    assert attack.enabled and attack.options == (("foe", "Brute"),)
    action = rs.press("pc", "attack", "foe", state)
    assert action.kind == "attack" and action.params == {"target": "foe", "close": False}
    assert [f.id for f in action.foes] == ["foe"]
    with pytest.raises(IntentError):
        rs.press("pc", "attack", "gone", state)


def test_an_empty_gun_must_be_reloaded(rs):
    state = _fight(rs, weapon="Hand cannon", items={"shot": 2})
    shown = _buttons(rs, state)
    assert not shown["attack"].enabled and "not loaded" in shown["attack"].reason
    assert shown["reload"].enabled
    with pytest.raises(IntentError):
        rs.press("pc", "attack", "foe", state)
    action = rs.press("pc", "reload", None, state)
    assert action.kind == "reload"
    state["entities"]["pc"]["items"] = {}
    assert not _buttons(rs, state)["reload"].enabled


def test_a_loaded_close_range_gun_can_fire_up_close(rs):
    state = _fight(rs, weapon="Scattergun", loaded=["Scattergun"])
    shown = _buttons(rs, state)
    assert "reload" not in shown and shown["attack"].enabled
    action = rs.press("pc", "attack_close", "foe", state)
    assert action.params == {"target": "foe", "close": True}


def test_a_held_character_can_try_to_break_free(rs):
    state = _fight(rs, conditions=["entangled"])
    assert rs.press("pc", "escape", None, state).kind == "escape"


def test_treating_wounds_needs_a_kit_and_someone_hurt(rs):
    state = _fight(rs)
    assert "treat" not in _buttons(rs, state)
    state["entities"]["pc"]["hp"] = 1
    assert not _buttons(rs, state)["treat"].enabled
    state["entities"]["pc"]["items"] = {"bandages": 1}
    action = rs.press("pc", "treat", "pc", state)
    assert action.kind == "treat" and action.params == {"target": "pc"}


def test_out_of_a_fight_the_panel_shows_only_when_someone_is_hurt(rs):
    state = _fight(rs)
    del state["fight"]
    assert rs.panel("pc", state) is None
    state["entities"]["pc"]["hp"] = 1
    shown = rs.panel("pc", state)
    assert shown.heading == "Wounds" and [b.id for b in shown.buttons] == [
        "treat",
        "rest_short",
        "rest_long",
    ]
    action = rs.press("pc", "rest_long", None, state)
    assert action.kind == "rest" and action.params == {"length": "long"}
    result = rs.resolve(action, state, Dice(1))
    assert result.success


def test_there_is_no_turn_order(rs):
    assert rs.turn_of(_fight(rs)) is None


def test_the_dead_cannot_press_a_button(rs):
    state = _fight(rs, dead=True)
    assert _buttons(rs, state)["attack"].enabled  # alone: a relic may still wake them
    mate = {"kind": "character", **rs.new_character({"name": "Mate"})}
    state["entities"]["mate"], state["party"] = mate, ["pc", "mate"]
    state["scene"] = {"present": ["pc", "mate"]}
    assert [(b.enabled, b.reason) for b in _buttons(rs, state).values()] == [
        (False, "Hero is dead")
    ]
    with pytest.raises(IntentError, match="Hero is dead"):
        rs.press("pc", "attack", "foe", state)


def test_someone_out_cold_keeps_a_button_so_the_round_can_go_on(rs):
    assert _buttons(rs, _fight(rs, out_until=99))["attack"].enabled
