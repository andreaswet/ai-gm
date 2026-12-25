"""Light and ground where a fight is (issue #411): the GM names them once and code keeps
them; dim light, darkness, cramped and rough ground, leaps, and sight in the dark."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from test_d20_foe_moves import Scripted, _rook
from test_d20_sneak_attacks import RS

from aigm.dice import Dice
from aigm.ruleset import Action, IntentError, Resolution
from aigm.rulesets.d20 import surroundings
from aigm.rulesets.d20.pack import FoeSheet


def _state(weapon: str = "Sword", apart: int = 0, **fight: object) -> dict:
    wren = {"kind": "character", **RS.new_character({"name": "Wren"}), "weapon": weapon}
    wren["skills"] = {**wren.get("skills", {}), "Blades": 12, "Slings": 12, "Noticing": 12}
    rook = _rook("Rook", hp=30, max_hp=30, skills={"Blades": 11, "Noticing": 1})
    return {
        "entities": {"p": wren, "rook": rook},
        "scene": {"location": None, "present": ["p", "rook"], "summary": ""},
        "party": ["p"],
        "fight": {
            "round": 1,
            "pcs": ["p"],
            "fighters": ["p", "rook"],
            "joining": [],
            "cards": {"p": 1, "rook": 2},
            "distance": {"rook": apart},
            **fight,
        },
    }


def _act(state: dict, kind: str, dice: Dice, **params: object) -> Resolution:
    return RS.resolve(Action(kind, "p", params), state, dice)


def _fight(result: Resolution) -> dict:
    return [d.value for d in result.deltas if d.target == "@fight"][-1]


def test_the_gm_names_the_light_once_and_code_keeps_it() -> None:
    state = _state("Sling", apart=10)
    result = _act(state, "attack", Dice(1), target="rook", light="dim", light_reason="dusk")
    assert "dusk" in result.details["banes"]
    assert _fight(result)["light"] == {"is": "dim", "reason": "dusk"}
    state["fight"] = _fight(result)
    again = _act(state, "attack", Dice(2), target="rook")
    assert "dusk" in again.details["banes"]
    cleared = _act(state, "attack", Dice(3), target="rook", light="good")
    assert "light" not in _fight(cleared) and "dusk" not in cleared.details["banes"]


def test_darkness_stops_shots_and_dashes_and_calls_for_a_look_before_a_blow() -> None:
    dark = {"light": {"is": "dark", "reason": "no light"}}
    with pytest.raises(IntentError, match="darkness"):
        _act(_state("Sling", apart=10, **dark), "attack", Dice(1), target="rook")
    with pytest.raises(IntentError, match="dash in the dark"):
        _act(_state(apart=20, **dark), "move", Dice(1), dash=True)
    missed = _act(_state(**dark), "attack", Scripted(20), target="rook")
    assert missed.details["blind"] is True and "in the dark" in missed.summary
    dice = Scripted(1)
    _act(_state(**dark), "attack", dice, target="rook")
    assert dice.log[0].label == "Wren Noticing in the dark"


def test_monsters_see_in_the_dark_unless_their_sheet_says_not() -> None:
    fight = {"light": {"is": "dark"}}
    beast = {"creature": "monster"}
    assert not surroundings.in_dark(fight, beast, None)
    assert surroundings.in_dark(fight, beast, FoeSheet("monster", 10, dark_blind=True))
    assert surroundings.in_dark(fight, {"creature": "humanoid"}, None)


def test_a_monster_that_sees_in_the_dark_can_shoot_in_it() -> None:
    state = _state(apart=10, light={"is": "dark", "reason": "no light"})
    state["entities"]["rook"].update(creature="monster", weapon="Sling")
    del state["entities"]["rook"]["foe_kind"]
    action = RS.press("p", "hold", None, state)
    result = RS.resolve_attacks(action, Resolution(True, "", [], {}), state, Scripted(5))
    assert "groping" not in result.details
    assert [a["name"] for a in result.details["attacks"]] == ["Rook"]


def test_a_foe_in_the_dark_must_find_its_target_first() -> None:
    state = _state(light={"is": "dark", "reason": "no light"})
    action = RS.press("p", "hold", None, state)
    result = RS.resolve_attacks(action, Resolution(True, "", [], {}), state, Scripted(20))
    assert result.details["groping"] == ["Rook"]
    assert "Rook can't find anyone" in RS.narration_brief(result)


def test_cramped_ground_hinders_all_but_piercing_and_subtle_weapons() -> None:
    cramped = {"ground": {"is": "cramped", "reason": "a low tunnel"}}
    sword = _act(_state(**cramped), "attack", Dice(1), target="rook")
    assert "a low tunnel" in sword.details["banes"]
    dirk = _act(_state("Dirk", **cramped), "attack", Dice(1), target="rook")
    assert "a low tunnel" not in dirk.details["banes"]
    assert surroundings.cramped(cramped, SimpleNamespace(piercing=True, subtle=False)) == []


def test_a_fall_on_rough_ground_ends_the_move() -> None:
    state = _state(apart=8, ground={"is": "rough", "reason": "scree"})
    fell = _act(state, "move", Scripted(20, 20), toward="rook")
    assert not fell.success and fell.details["fell"] == ["the rough ground"]
    assert fell.details["stuck"] == 10 and "p" in _fight(fell).get("prone", [])
    kept = _act(state, "move", Scripted(1), toward="rook")
    assert kept.success and kept.details["moved"] == 8


def test_a_short_leap_needs_no_roll_and_a_long_one_is_capped() -> None:
    state = _state(apart=8)
    dice = Dice(1)
    _act(state, "move", dice, toward="rook", leap=2)
    assert not dice.log
    with pytest.raises(IntentError, match="at most 5 m"):
        _act(state, "move", Dice(1), toward="rook", leap=6)
    fell = _act(state, "move", Scripted(20, 20), toward="rook", leap=4)
    assert fell.details["fell"] == ["a 4 m leap"]
