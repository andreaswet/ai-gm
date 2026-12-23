"""Gear as a slot list in the Items drawer, with Take in hand and Put away (issue #582)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm import registry
from aigm.dice import Dice
from aigm.ruleset import Action, GearSlots, IntentError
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


def test_a_special_weapon_in_the_pack_needs_a_free_hand_too() -> None:
    blade = {"category": "weapon", "item": "Spear", "effect": "damage_bonus", "card": "a"}
    state = _state(items={"Old Spear": 1})
    state["campaign"] = {"finds": {"Old Spear": blade}}
    assert ("Old Spear", 1, "", "") in _slots(state)["Pack"]  # the sword fills the hand
    with pytest.raises(IntentError):
        RS.press("pc", "gear:take:Old Spear", None, state)
    state["entities"]["pc"]["weapon"] = None
    assert ("Old Spear", 1, "", "Take in hand") in _slots(state)["Pack"]
    pc = _apply(state, "gear:take:Old Spear")
    assert pc["weapon"] == "Spear" and "Old Spear" not in pc["items"]


def test_pack_rows_fold_their_button_and_moves_share_the_panel_names() -> None:
    state = _state(weapon=None, at_hand=["Spear"], items={"Greataxe": 1})
    view = dict(RS.gear_view("pc", state).slots)
    assert all(r.folded for r in view["Pack"]) and not any(r.folded for r in view["At hand"])
    labels = {b.id: b.label for b in RS.panel("pc", _state(fight=True)).buttons}
    assert labels["draw"] == "Take in hand" and labels["stow"] == "Put away"


def test_in_a_fight_a_button_shows_only_while_the_panel_allows_it() -> None:
    state = _state(fight=True, weapon=None, at_hand=["Spear"], items={"Greataxe": 1})
    slots = _slots(state)
    assert ("Greataxe", 1, "", "") in slots["Pack"]  # the panel's Pick up does it
    assert slots["At hand"] == [("Spear", 1, "", "Take in hand")]
    with pytest.raises(IntentError):
        RS.press("pc", "gear:take:Greataxe", None, state)
    # The action is used: drawing stays free.
    state["fight"]["turn"] = {"pc": "pc", "moved": 0, "action": True, "dash": False, "free": []}
    assert _slots(state)["At hand"] == [("Spear", 1, "", "Take in hand")]


def test_put_away_with_no_room_at_hand_goes_to_the_pack() -> None:
    state = _state(weapon="Spear", at_hand=["Dirk", "Sword"], items={})
    action = RS.press("pc", "gear:stow:", None, state)
    result = RS.resolve(action, state, Dice(1))
    assert result.success
    assert all(RS.validate_delta(d, state) for d in result.deltas)
    for delta in result.deltas:
        state["entities"][delta.target][delta.path] = delta.value
    pc = state["entities"]["pc"]
    assert pc["weapon"] is None and pc["at_hand"] == ["Dirk", "Sword"]
    assert pc["items"]["Spear"] == 1


def test_a_shield_goes_in_hand_beside_a_one_handed_weapon() -> None:
    """A sword and a shield both in hand: a shield takes the other hand (issue #582 bug)."""
    state = _state(at_hand=["Buckler"], items={})
    assert _slots(state)["At hand"] == [("Buckler", 1, "", "Take in hand")]
    pc = _apply(state, "gear:draw:Buckler")
    assert pc["weapon"] == "Sword" and pc["shield"] == "Buckler" and pc["at_hand"] == []
    assert _slots(state)["In hand"] == [
        ("Sword", 1, "", "Put away"),
        ("Buckler", 1, "", "Put away"),
    ]
    pc = _apply(state, "gear:stow:Buckler")
    assert pc["weapon"] == "Sword" and pc["shield"] is None and pc["at_hand"] == ["Buckler"]


def test_a_shield_from_the_pack_goes_in_the_shield_hand() -> None:
    state = _state(items={"Buckler": 1})
    assert ("Buckler", 1, "", "Take in hand") in _slots(state)["Pack"]
    pc = _apply(state, "gear:take:Buckler")
    assert pc["weapon"] == "Sword" and pc["shield"] == "Buckler" and "Buckler" not in pc["items"]


def test_a_shield_puts_a_two_handed_weapon_away() -> None:
    state = _state(weapon="Hookblade", at_hand=["Buckler"], items={})
    pc = _apply(state, "gear:draw:Buckler")
    assert pc["weapon"] is None and pc["shield"] == "Buckler" and pc["at_hand"] == ["Hookblade"]
    with pytest.raises(IntentError, match="both hands"):  # nor joins a shield
        RS.resolve(Action("draw", "pc", {"item": "Hookblade"}), state, Dice(1))


def test_a_starting_kit_shield_starts_in_the_shield_hand() -> None:
    from dataclasses import replace

    from aigm.rulesets.d20 import creation

    draft = RS.roll_rest({"name": "Hedda"}, Dice(7))
    pack, key = RS.pack, draft["profession"]
    assert pack.creation is not None
    job = pack.creation.professions[key]
    n = int(draft["kit"].removeprefix("kit")) - 1
    kit = replace(job.kits[n], weapons=(("Buckler",), ("Sword",), ("Spear",)))
    kits = (*job.kits[:n], kit, *job.kits[n + 1 :])
    jobs = {**pack.creation.professions, key: replace(job, kits=kits)}
    pack = replace(pack, creation=replace(pack.creation, professions=jobs))
    sheet = creation.finish(pack, draft)
    assert sheet["shield"] == "Buckler" and sheet["weapon"] == "Sword"
    assert sheet["at_hand"] == ["Spear"]

    one = replace(pack, at_hand=1)  # one ready place: no shield hand
    sheet = creation.finish(one, draft)
    assert sheet["weapon"] == "Buckler" and "shield" not in sheet


def test_put_away_a_shield_with_no_room_at_hand_goes_to_the_pack() -> None:
    state = _state(weapon=None, shield="Buckler", at_hand=["Sword", "Spear"], items={})
    action = RS.press("pc", "gear:stow:Buckler", None, state)
    result = RS.resolve(action, state, Dice(1))
    assert result.success and all(RS.validate_delta(d, state) for d in result.deltas)
    for delta in result.deltas:
        state["entities"][delta.target][delta.path] = delta.value
    pc = state["entities"]["pc"]
    assert pc["shield"] is None and pc["at_hand"] == ["Sword", "Spear"]
    assert pc["items"]["Buckler"] == 1
