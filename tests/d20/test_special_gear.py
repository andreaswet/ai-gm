"""Special weapons and armor wielded and worn as their base item (D-136, issue #589)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm import registry
from aigm.core import FIGHT_TARGET, Entity, GameState, Scene
from aigm.dice import Dice
from aigm.ruleset import Action, IntentError
from aigm.rulesets.d20 import D20, gear
from aigm.rulesets.d20 import fight as fights
from aigm.rulesets.d20 import treasure as deck
from aigm.rulesets.d20.finds import FINDS, IN_USE, in_use
from aigm.rulesets.d20.hoard import named_deltas
from aigm.session.campaign import _for_player

SAMPLE = Path(__file__).resolve().parents[2] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)
THORN = {"card": "a", "category": "weapon", "item": "Sword", "effect": "damage_bonus"}
FINE = {"card": "b", "category": "weapon", "item": "Sword", "effect": "mastercrafted"}
HIDE = {"card": "c", "category": "armor", "item": "Leather", "effect": "armor_bonus"}
FOUND = {"Thorn": THORN, "Fine blade": FINE, "Wolfhide": HIDE}


def _state(fight: bool = True, **pc: object) -> dict:
    wren = {"kind": "character", **RS.new_character({"name": "Wren"}), **pc}
    kerri = {"kind": "character", **RS.new_character({"name": "Kerri"}), "weapon": None}
    orc = {"kind": "character", "name": "Orc", "hp": 6, "max_hp": 6, "attack": 20, "damage": 2}
    state = {
        "scene": {"location": None, "present": ["pc", "orc", "kerri"], "summary": ""},
        "party": ["pc", "kerri"],
        "entities": {"pc": wren, "orc": orc, "kerri": kerri},
        "campaign": {FINDS: {k: {**v, "name": k, "history": "Old."} for k, v in FOUND.items()}},
    }
    if fight:
        state["fight"] = fights.with_distance(
            fights.join(None, ["pc", "orc"], ["pc"], Dice(1)), "orc", 20
        )
    return state


def _do(state: dict, kind: str, actor: str = "pc", **params: object):
    return RS.resolve(Action(kind, actor, params), state, Dice(1))


def _set(result) -> dict:
    return {(d.target, d.path): d.value for d in result.deltas}


def _after(state: dict, result, eid: str = "pc") -> dict:
    for (target, path), value in _set(result).items():
        if target == eid:
            state["entities"][eid][path] = value
        elif target == FIGHT_TARGET:
            state["fight"] = value
    return state["entities"][eid]


def test_a_named_weapon_is_wielded_as_its_base_and_adds_one_damage() -> None:
    state = _state(weapon=None, items={"Thorn": 1})
    wren = _after(state, _do(state, "pick_up", item="thorn"))
    assert wren["weapon"] == "Sword" and wren["items"] == {}
    assert in_use(wren) == {"weapon": {"find": "Thorn", "item": "Sword", "effect": "damage_bonus"}}
    sword = RS.pack.weapons["Sword"]
    plain = {**wren, IN_USE: {}}
    assert RS._weapon_damage(wren, sword, Dice(5), "Wren", False, False)[2] == (
        RS._weapon_damage(plain, sword, Dice(5), "Wren", False, False)[2] + 1
    )


def test_a_mastercrafted_find_goes_in_as_the_mastercrafted_weapon() -> None:
    state = _state(weapon=None, items={"Fine blade": 1})
    wren = _after(state, _do(state, "pick_up", item="Fine blade"))
    assert wren["weapon"] == "Mastercrafted Sword"
    assert RS._weapon(wren) is RS.pack.weapons["Mastercrafted Sword"]


def test_put_away_or_dropped_it_is_the_find_again_and_another_can_wield_it() -> None:
    state = _state(weapon=None, items={"Thorn": 1})
    _after(state, _do(state, "pick_up", item="Thorn"))
    stowed = _set(_do(state, "stow"))
    assert stowed[("pc", "items")] == {"Thorn": 1} and stowed[("pc", IN_USE)] == {}
    dropped = _do(state, "drop", item="Thorn")
    wren = _after(state, dropped)
    assert state["fight"][gear.GROUND] == ["Thorn"] and wren["weapon"] is None
    kerri = _after(state, _do(state, "pick_up", actor="kerri", item="Thorn"), "kerri")
    assert kerri["weapon"] == "Sword" and in_use(kerri)["weapon"]["find"] == "Thorn"


def test_a_disarmed_find_is_the_same_find_when_picked_up_again() -> None:
    wren = {"weapon": "Sword", IN_USE: {"weapon": {"find": "Thorn", "item": "Sword"}}}
    assert in_use({**wren, "weapon": None}) == {}
    assert in_use(wren)["weapon"]["find"] == "Thorn"


def test_named_armor_adds_one_armor_and_comes_off_by_its_name() -> None:
    state = _state(armor=None, items={"Wolfhide": 1})
    wren = _after(state, _do(state, "put_on", slot="armor", item="Wolfhide"))
    assert wren["armor"] == "Leather" and RS._armor(wren, None) == 2
    off = _set(_do(state, "take_off", slot="armor"))
    assert off[("pc", "items")] == {"Wolfhide": 1} and off[("pc", IN_USE)] == {}


def test_a_named_weapon_cannot_be_worn_as_armor() -> None:
    state = _state(armor=None, items={"Thorn": 1})
    with pytest.raises(IntentError, match="no Thorn to put on"):
        _do(state, "put_on", slot="armor", item="Thorn")


def test_the_fight_panel_offers_finds_by_name() -> None:
    state = _state(weapon=None, armor=None, items={"Thorn": 1, "Wolfhide": 1})
    buttons = {b.id: b for b in RS.panel("pc", state).buttons}
    assert ("Thorn", "Thorn") in buttons["pick_up_item"].options
    assert buttons["put_on"].options == (("Wolfhide", "Wolfhide"),)
    action = RS.press("pc", "put_on", "Wolfhide", state)
    assert action.params == {"slot": "armor", "item": "Wolfhide"}


def test_mastercrafted_is_for_weapons_and_shields_only() -> None:
    known = deck.Known(RS.pack.weapons, {"Leather", "Buckler"}, (), ())
    armor = {"category": "armor", "item": "Leather", "effect": "mastercrafted"}
    assert "weapon or a shield" in deck.check(armor, known)
    assert deck.check({**armor, "item": "Buckler"}, known) is None


def test_the_sheet_shows_the_find_by_name() -> None:
    row = {"find": "Thorn", "item": "Sword", "effect": "damage_bonus"}
    shown = _for_player({"weapon": "Sword", IN_USE: {"weapon": row}}, RS.own_systems())
    assert shown == {"weapon": "Thorn"}


def test_naming_a_wielded_find_renames_its_slot_row() -> None:
    state = GameState(scene=Scene("vault", ["pc"]))
    state.add(Entity("vault", "place", {"name": "Vault", "scale": "area"}))
    row = {"find": "unusual sword", "item": "Sword", "effect": "damage_bonus"}
    state.add(
        Entity("pc", "character", {"name": "Wren", "weapon": "Sword", IN_USE: {"weapon": row}})
    )
    state.campaign = {FINDS: {"unusual sword": {**THORN, "name": None, "history": None}}}
    report = {"named_finds": [{"item": "unusual sword", "name": "Thorn", "history": "Old."}]}
    deltas, bad = named_deltas(report, state, ["pc"], RS)
    assert not bad
    rows = {(d.target, d.path): d.value for d in deltas}
    assert rows[("pc", IN_USE)] == {"weapon": {**row, "find": "Thorn"}}


def test_the_sheet_keeps_a_wielded_finds_effect() -> None:
    from aigm.session.loot import carried_finds

    state = GameState.from_json(_state(fight=False))
    row = {"find": "Thorn", "item": "Sword", "effect": "damage_bonus"}
    state.entities["pc"].attrs.update(weapon="Sword", **{IN_USE: {"weapon": row}})
    view = carried_finds(state, RS, ["pc"])["Thorn"]
    assert view.effect == "+1 damage" and view.history == "Old."


def test_swapping_from_a_find_puts_it_in_the_pack_by_name() -> None:
    state = _state(weapon=None, items={"Thorn": 1}, at_hand=["Club"])
    _after(state, _do(state, "pick_up", item="Thorn"))
    swap = _set(_do(state, "draw", item="Club"))
    assert swap[("pc", "weapon")] == "Club" and swap[("pc", "at_hand")] == []
    assert swap[("pc", "items")] == {"Thorn": 1} and swap[("pc", IN_USE)] == {}


def test_another_sword_taken_up_after_a_disarm_is_not_the_find() -> None:
    row = {"find": "Thorn", "item": "Sword", "effect": "damage_bonus"}
    state = _state(
        weapon=None, dropped_weapon="Sword", items={"Sword": 1}, **{IN_USE: {"weapon": row}}
    )
    wren = _after(state, _do(state, "pick_up", item="Sword"))
    assert wren["weapon"] == "Sword" and in_use(wren) == {}
    assert (
        RS._weapon_damage(wren, RS.pack.weapons["Sword"], Dice(5), "W", False, False)[2]
        == (
            RS._weapon_damage(
                {**wren, IN_USE: {}}, RS.pack.weapons["Sword"], Dice(5), "W", False, False
            )[2]
        )
    )
    stowed = _set(_do(state, "stow"))
    assert ("pc", "items") not in stowed and stowed[("pc", "at_hand")] == ["Sword"]
    wren.update(weapon=None, at_hand=["Sword"])
    back = _after(state, _do(state, "pick_up"))  # the dropped weapon: Thorn again
    assert in_use(back)["weapon"]["find"] == "Thorn"


def test_a_special_shield_goes_in_the_shield_hand_and_is_dropped_by_name() -> None:
    guard = {"card": "d", "category": "armor", "item": "Buckler", "effect": "armor_bonus"}
    state = _state(items={"Wall": 1})
    state["campaign"][FINDS]["Wall"] = {**guard, "name": "Wall", "history": "Old."}
    wren = _after(state, _do(state, "pick_up", item="Wall"))
    assert wren["shield"] == "Buckler" and wren["weapon"] == "Sword"
    assert RS._armor(wren, None) == 2  # leather 1, the shield's +1
    dropped = _set(_do(state, "drop", item="Wall"))
    assert dropped[("pc", "shield")] is None and dropped[(FIGHT_TARGET, "")][gear.GROUND] == [
        "Wall"
    ]


def test_looting_a_beaten_wearer_takes_the_find_by_name() -> None:
    row = {"find": "Thorn", "item": "Sword", "effect": "damage_bonus"}
    state = _state(**{IN_USE: {"weapon": row}})
    worn = RS.worn_gear("pc", state)
    assert "Thorn" in worn and "Sword" not in worn


def test_two_named_weapons_survive_a_disarm_and_a_swap() -> None:
    row = {"find": "Thorn", "item": "Sword", "effect": "damage_bonus"}
    state = _state(weapon=None, dropped_weapon="Sword", items={"Fine blade": 1})
    state["entities"]["pc"][IN_USE] = {"weapon": row}
    wren = _after(state, _do(state, "pick_up", item="Fine blade"))
    assert in_use(wren)["weapon"]["find"] == "Fine blade" and wren[IN_USE]["dropped_weapon"] == row
    wren = _after(state, _do(state, "stow"))
    assert wren["items"] == {"Fine blade": 1} and wren[IN_USE] == {"dropped_weapon": row}
    back = _after(state, _do(state, "pick_up"))  # the dropped weapon
    assert in_use(back)["weapon"]["find"] == "Thorn"


def test_a_thrown_named_weapon_keeps_its_bonus() -> None:
    from dataclasses import replace

    row = {"find": "Thorn", "item": "Sword", "effect": "damage_bonus"}
    wren = {**_state()["entities"]["pc"], IN_USE: {"weapon": row}}
    thrown = replace(RS.pack.weapons["Sword"], thrown=1)
    with_bonus = RS._weapon_damage(wren, thrown, Dice(5), "W", False, False)[2]
    plain = RS._weapon_damage({**wren, IN_USE: {}}, thrown, Dice(5), "W", False, False)[2]
    assert with_bonus == plain + 1


def test_a_special_weapon_from_the_pack_swaps_for_the_one_in_hand() -> None:
    # Issue #622: one turn, not two, with a crossbow (two hands) in hand.
    state = _state(weapon="Crossbow", at_hand=[], items={"Thorn": 1})
    result = _do(state, "pick_up", item="Thorn")
    assert "puts the Crossbow away and takes Thorn out of the pack" in result.summary
    wren = _after(state, result)
    assert wren["weapon"] == "Sword" and wren["at_hand"] == ["Crossbow"] and wren["items"] == {}
    # A special find in hand goes back in the pack by its name.
    state["entities"]["pc"]["items"] = {"Fine blade": 1}
    wren = _after(state, _do(state, "pick_up", item="Fine blade"))
    assert wren["weapon"] == "Mastercrafted Sword" and wren["items"] == {"Thorn": 1}
    assert in_use(wren)["weapon"]["find"] == "Fine blade"
