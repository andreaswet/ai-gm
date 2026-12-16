"""Gear as a slot list in the Items drawer, with Take in hand and Put away (issue #582)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm import registry
from aigm.dice import Dice
from aigm.ruleset import GearSlots, IntentError
from aigm.rulesets.d20 import D20
from aigm.rulesets.d20 import fight as fights

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)


def _state(fight: bool = False, **pc: object) -> dict:
    wren = {"kind": "character", **RS.new_character({"name": "Wren"}), **pc}
    orc = {"kind": "character", "name": "Orc", "hp": 6, "max_hp": 6, "attack": 20, "damage": 2}
    state = {
        "scene": {"location": None, "present": ["pc", "orc"], "summary": ""},
        "entities": {"pc": wren, "orc": orc},
    }
    if fight:
        state["fight"] = fights.with_distance(
            fights.join(None, ["pc", "orc"], ["pc"], Dice(1)), "orc", 20
        )
    return state


def _slots(state: dict) -> dict[str, list[tuple[str, int, str, str]]]:
    view = RS.gear_view("pc", state)
    return {
        title: [(r.name, r.count, r.state, r.move.label if r.move else "") for r in rows]
        for title, rows in view.slots
    }


def _apply(state: dict, button: str) -> dict:
    action = RS.press("pc", button, None, state)
    result = RS.resolve(action, state, Dice(1))
    assert result.success
    for delta in result.deltas:
        state["entities"][delta.target][delta.path] = delta.value
    return state["entities"]["pc"]


def test_gear_shows_by_slot_with_the_load_first() -> None:
    assert isinstance(RS, GearSlots)
    state = _state(
        at_hand=["Spear", "Spear"],
        items={"Rope": 1, "Torch": 3, "Greataxe": 1},
        lit={"item": "Torch", "at": 0},
    )
    view = RS.gear_view("pc", state)
    assert view.load is not None and view.load.label == "Load"
    slots = _slots(state)
    assert list(slots)[:1] == ["Worn"] and ("Leather", 1, "", "") in slots["Worn"]
    assert slots["In hand"] == [("Sword", 1, "", "Put away"), ("Torch", 1, "lit", "")]
    assert slots["At hand"] == [("Spear", 2, "", "Take in hand")]  # one line, the count once
    # The lit torch is in hand, two stay in the pack; a full hand offers no Greataxe button.
    assert slots["Pack"] == [("Rope", 1, "", ""), ("Torch", 2, "", ""), ("Greataxe", 1, "", "")]
    assert list(slots) == ["Worn", "In hand", "At hand", "Pack"]


def test_take_in_hand_and_put_away_change_the_state_in_code() -> None:
    state = _state(at_hand=["Spear"], items={"Greataxe": 1})
    pc = _apply(state, "gear:draw:Spear")
    assert pc["weapon"] == "Spear" and pc["at_hand"] == ["Sword"]
    pc = _apply(state, "gear:stow:")
    assert pc["weapon"] is None and pc["at_hand"] == ["Sword", "Spear"]
    assert ("Greataxe", 1, "", "Take in hand") in _slots(state)["Pack"]
    pc = _apply(state, "gear:take:Greataxe")
    assert pc["weapon"] == "Greataxe" and "Greataxe" not in pc["items"]


def test_a_button_the_drawer_does_not_offer_is_refused() -> None:
    state = _state(items={"Greataxe": 1})
    with pytest.raises(IntentError):
        RS.press("pc", "gear:take:Greataxe", None, state)  # the hand holds the sword
    with pytest.raises(IntentError):
        RS.press("pc", "gear:draw:Club", None, state)


def test_in_a_fight_a_button_shows_only_while_the_panel_allows_it() -> None:
    state = _state(fight=True, weapon=None, at_hand=["Spear"], items={"Greataxe": 1})
    slots = _slots(state)
    assert ("Greataxe", 1, "", "Take in hand") in slots["Pack"]
    assert slots["At hand"] == [("Spear", 1, "", "Take in hand")]
    # The action is used: taking from the pack waits, drawing stays free.
    state["fight"]["turn"] = {"pc": "pc", "moved": 0, "action": True, "dash": False, "free": []}
    slots = _slots(state)
    assert ("Greataxe", 1, "", "") in slots["Pack"]
    assert slots["At hand"] == [("Spear", 1, "", "Take in hand")]
    with pytest.raises(IntentError):
        RS.press("pc", "gear:take:Greataxe", None, state)
