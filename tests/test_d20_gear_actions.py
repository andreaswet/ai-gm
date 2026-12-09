"""Weapons at hand and gear actions in a fight (issue #324)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm import registry
from aigm.core import FIGHT_TARGET
from aigm.dice import Dice
from aigm.ruleset import Action, IntentError, StateDelta
from aigm.rulesets.d20 import ACTIONS, D20, gear
from aigm.rulesets.d20 import fight as fights

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)


def _state(**pc: object) -> dict:
    fight = fights.join(None, ["pc", "orc"], ["pc"], Dice(1))
    fight = fights.with_distance(fight, "orc", 20)
    wren = {"kind": "character", **RS.new_character({"name": "Wren"}), **pc}
    kerri = {"kind": "character", **RS.new_character({"name": "Kerri"}), "weapon": None}
    orc = {"kind": "character", "name": "Orc", "hp": 6, "max_hp": 6, "attack": 20, "damage": 2}
    return {
        "scene": {"location": None, "present": ["pc", "orc", "kerri"], "summary": ""},
        "fight": fight,
        "party": ["pc", "kerri"],
        "entities": {"pc": wren, "orc": orc, "kerri": kerri},
    }


def _do(state: dict, kind: str, actor: str = "pc", **params: object):
    return RS.resolve(Action(kind, actor, params), state, Dice(1))


def _set(result) -> dict:
    return {(d.target, d.path): d.value for d in result.deltas}


def test_swapping_is_free_and_keeps_the_action() -> None:
    state = _state(at_hand=["Spear"])
    swap = _do(state, "draw", item="Spear")
    assert _set(swap) == {("pc", "weapon"): "Spear", ("pc", "at_hand"): ["Sword"]}
    used = RS._turn_after(state["fight"], Action("draw", "pc", {}), swap, None)
    assert used is not None and not used["action"]


def test_a_fourth_weapon_at_hand_is_refused() -> None:
    full = {"at_hand": ["Spear", "Club"]}
    three = StateDelta("set", "pc", "at_hand", ["Spear", "Club", "Hookblade"])
    assert not RS.validate_delta(three, _state())
    state = _state(weapon=None, items={"Greataxe": 1}, **full)
    state["entities"]["pc"]["at_hand"] = ["Spear", "Club", "Hookblade"]  # three already
    with pytest.raises(IntentError, match="weapons at hand"):
        _do(state, "pick_up", item="Greataxe")


def test_picking_up_uses_the_action_and_a_dropped_sword_can_be_picked_up_by_another() -> None:
    state = _state()
    dropped = _do(state, "drop", item="Sword")
    changes = _set(dropped)
    assert changes[("pc", "weapon")] is None
    fight = changes[(FIGHT_TARGET, "")]
    assert fight[gear.GROUND] == ["Sword"]
    state["fight"] = fight
    state["entities"]["pc"]["weapon"] = None
    picked = _do(state, "pick_up", actor="kerri", item="Sword")
    after = _set(picked)
    assert after[("kerri", "weapon")] == "Sword" and after[(FIGHT_TARGET, "")][gear.GROUND] == []
    assert "pick_up" in ACTIONS  # it takes the action


def test_armor_off_goes_to_the_pack_and_back_on() -> None:
    state = _state()
    off = _set(_do(state, "take_off", slot="armor"))
    assert off == {("pc", "armor"): None, ("pc", "items"): {"Leather": 1}}
    state["entities"]["pc"].update(armor=None, items={"Leather": 1})
    assert RS._armor(state["entities"]["pc"], None) == 0
    on = _set(_do(state, "put_on", slot="armor", item="leather"))
    assert on == {("pc", "armor"): "Leather", ("pc", "items"): {}}


def test_the_panel_offers_gear_buttons() -> None:
    state = _state(at_hand=["Spear"])
    buttons = {b.id: b for b in RS.panel("pc", state).buttons}
    assert buttons["draw"].enabled and buttons["draw"].options == (("Spear", "Spear"),)
    assert buttons["take_off"].enabled and not buttons["pick_up_item"].enabled
    action = RS.press("pc", "draw", "Spear", state)
    assert action.kind == "draw" and action.params == {"item": "Spear"}
