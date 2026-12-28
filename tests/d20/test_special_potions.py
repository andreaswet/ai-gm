"""Potions, clues and treasure placed by hand (D-138, issue #589)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import Entity, GameState, Scene, apply_delta
from aigm.dice import Dice
from aigm.ruleset import Action, IntentError, StateDelta
from aigm.rulesets.d20 import D20
from aigm.rulesets.d20 import treasure as deck
from aigm.rulesets.d20.finds import FINDS
from aigm.rulesets.d20.hoard import POINTS_TO, clues_brief, draw_deltas, finds
from aigm.session.loot import carried_finds
from aigm.session.settings import SettingPackError, load_setting_pack

SAMPLE = Path(__file__).resolve().parents[2] / "playtests" / "rules" / "sample"
SETTING = Path(__file__).parents[2] / "playtests" / "settings" / "brackenreach"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)
HEAL = {"category": "potion", "item": "Healing draught", "effect": "heal"}
CURE = {"category": "potion", "item": "Vial", "effect": "cure"}
SPELL = {"category": "potion", "item": "Vial", "effect": "spell_once", "spell": "Read the tide"}


def _state(**found: dict) -> dict:
    wren = {"kind": "character", **RS.new_character({"name": "Wren"}), "wp": 10}
    wren.update(items={k: 1 for k in found}, hp=2, conditions=["worn", "glum"])
    return {
        "scene": {"location": None, "present": ["pc"], "summary": ""},
        "party": ["pc"],
        "entities": {"pc": wren},
        "campaign": {FINDS: {k: {**v, "name": k, "history": "Old."} for k, v in found.items()}},
    }


def _use(state: dict, item: str, **params: object):
    return RS.resolve(Action("use_item", "pc", {"item": item, **params}), state, Dice(2))


def _sets(result) -> dict:
    return {(d.target, d.path): d.value for d in result.deltas}


def test_a_healing_potion_heals_as_its_base_item_and_is_gone() -> None:
    sets = _sets(_use(_state(**{"Red phial": HEAL}), "red phial"))
    assert 3 <= sets[("pc", "hp")] <= 8 and sets[("pc", "items")] == {}


def test_a_healing_potion_must_heal_as_an_item_the_rules_heal_with() -> None:
    known = deck.Known((), (), (), (), {"Healing draught"})
    assert "heals as an item" in deck.check({**HEAL, "item": "Vial"}, known)
    assert deck.check(HEAL, known) is None


def test_a_curing_potion_ends_a_poison_or_else_the_condition_named() -> None:
    state = _state(**{"Clear vial": CURE})
    state["entities"]["pc"]["poisoned"] = {"potency": 9}
    assert _sets(_use(state, "Clear vial"))[("pc", "poisoned")] is None
    del state["entities"]["pc"]["poisoned"]
    sets = _sets(_use(state, "Clear vial", condition="glum"))
    assert sets[("pc", "conditions")] == ["worn"] and sets[("pc", "items")] == {}


def test_a_spell_potion_casts_its_spell_once_after_it_is_identified() -> None:
    state = _state(**{"Blue vial": SPELL})
    with pytest.raises(IntentError, match="identified first"):
        _use(state, "Blue vial")
    state["campaign"][FINDS]["Blue vial"][deck.IDENTIFIED] = True
    drunk = _use(state, "Blue vial")
    assert drunk.success and _sets(drunk)[("pc", "items")] == {}


def test_a_lasting_find_is_not_drunk() -> None:
    ring = {"category": "worn", "item": "Ring", "effect": "store_wp"}
    with pytest.raises(IntentError, match="works while held"):
        _use(_state(**{"Ring": ring}), "Ring")


def _place_state(**attrs: object) -> GameState:
    state = GameState(scene=Scene("vault", ["pc"]))
    state.add(Entity("vault", "place", {"name": "Vault", "scale": "location", **attrs}))
    state.add(Entity("mill", "place", {"name": "Old Mill", "scale": "location"}))
    state.add(Entity("pc", "character", {"name": "Wren"}))
    return state


def _apply(state: GameState, deltas: list[StateDelta]) -> GameState:
    for delta in deltas:
        state = apply_delta(state, delta)
    return state


def test_hand_placed_treasure_is_laid_once_by_its_name_and_a_bad_one_is_left_out() -> None:
    key = {"name": "Mill key", "history": "Cut for the miller.", "category": "clue"}
    key.update(item="Key", effect="clue", points_to="mill")
    bad = {"name": "Odd ring", "history": "Odd.", "category": "worn", "item": "Ring"}
    bad["effect"] = "damage_bonus"
    state = _place_state(specials=[key, bad])
    state = _apply(state, draw_deltas(state, RS, Dice(1)))
    assert state.entities["vault"].attrs["items"] == {"Mill key": 1}
    assert finds(state)["Mill key"]["history"] == "Cut for the miller."
    assert draw_deltas(state, RS, Dice(1)) == []
    state.entities["pc"].attrs["items"] = {"Mill key": 1}
    brief = clues_brief(state, ["pc"], 'Holds "$item", to $place.')
    assert "Mill key" in brief and "Old Mill" in brief
    view = carried_finds(state, RS, ["pc"])["Mill key"]
    assert view.effect == "Points the way to Old Mill"


def test_a_drawn_clue_leads_to_a_place_code_picks(monkeypatch: pytest.MonkeyPatch) -> None:
    clue = deck.Card("map", item="Map", category="clue", effect="clue")
    monkeypatch.setattr(RS, "pack", RS.pack.__class__(**{**RS.pack.__dict__, "treasures": (clue,)}))
    state = _place_state(treasure=1)
    state = _apply(state, draw_deltas(state, RS, Dice(3)))
    (found,) = finds(state).values()
    assert found[POINTS_TO] == "mill"  # the only location the party is not in


def test_a_setting_place_may_list_hand_placed_treasure(tmp_path: Path) -> None:
    pack = shutil.copytree(SETTING, tmp_path / "brackenreach")
    manifest = pack / "setting.toml"
    anchor = "x = 30, y = 45 }"
    row = '\nspecials = [{ name = "Thorn", history = "Old.", category = "weapon", '
    row += 'item = "Sword", effect = "damage_bonus" }]'
    manifest.write_text(manifest.read_text().replace(anchor, anchor + row, 1))
    places = {p.id: p for p in load_setting_pack(pack).places}
    assert places["alderbank"].attrs["specials"][0]["name"] == "Thorn"
    manifest.write_text(manifest.read_text().replace('history = "Old.", ', "", 1))
    with pytest.raises(SettingPackError, match="needs name, history"):
        load_setting_pack(pack)


def test_a_coin_name_is_not_a_hand_placed_treasure() -> None:
    units = RS.coin_units()
    coin = {"name": next(iter(units)), "history": "Old.", "category": "clue"}
    coin.update(item="Key", effect="clue", points_to="mill")
    state = _place_state(specials=[coin])
    state = _apply(state, draw_deltas(state, RS, Dice(1)))
    assert not state.entities["vault"].attrs.get("items")


def test_a_spell_potion_given_to_someone_works_on_them() -> None:
    mend = {**SPELL, "spell": "Mend tide", deck.IDENTIFIED: True}
    state = _state(**{"Green vial": mend})
    ally = {"kind": "character", **RS.new_character({"name": "Bram"}), "hp": 1}
    state["entities"]["ally"] = ally
    state["scene"]["present"].append("ally")
    state["party"].append("ally")
    given = _use(state, "Green vial", targets=["ally"])
    assert given.success and given.details["spell_target"] == "Bram"


def test_a_spell_potion_can_be_paid_from_a_find_that_stores_wp() -> None:
    stone = {"category": "worn", "item": "Ring", "effect": "store_wp"}
    state = _state(**{"Blue vial": {**SPELL, deck.IDENTIFIED: True}, "Moonring": stone})
    state["entities"]["pc"]["wp"] = 0
    drunk = _use(state, "Blue vial", wp_from="Moonring")
    assert drunk.success and ("pc", "wp") in _sets(drunk)


def test_a_spell_potion_keeps_the_spell_own_arguments() -> None:
    share = {**SPELL, "spell": "Share strength", deck.IDENTIFIED: True}
    state = _state(**{"Red vial": share})
    ally = {"kind": "character", **RS.new_character({"name": "Bram"}), "wp": 8}
    state["entities"]["ally"] = ally
    state["scene"]["present"].append("ally")
    state["party"].append("ally")
    drunk = _use(state, "Red vial", targets=["ally"], direction="take")
    assert _sets(drunk)[("ally", "wp")] < 8


def test_a_spell_potion_is_a_cast_for_foe_reactions() -> None:
    dart = {**SPELL, "spell": "Brine dart", deck.IDENTIFIED: True}
    state = _state(**{"Grey vial": dart})
    action = Action("use_item", "pc", {"item": "Grey vial", "target": "foe", "power": 1})
    cast = RS._potion_cast(action, state)
    assert cast.kind == "cast" and cast.params["from_item"] == "Grey vial"
    assert cast.params["spell"] == "Brine dart" and cast.params["target"] == "foe"
    other = Action("use_item", "pc", {"item": "Healing potion"})
    assert RS._potion_cast(other, state) is other


def test_a_spent_spell_potion_still_counts_as_a_cast_after_the_turn() -> None:
    state = _state(**{"Grey vial": {**SPELL, deck.IDENTIFIED: True}})
    state["entities"]["pc"]["items"] = {}  # drunk this turn
    action = Action("use_item", "pc", {"item": "grey vial"})
    assert RS._potion_cast(action, state).kind == "cast"


def test_a_spent_potion_cannot_be_used_again_even_by_a_caster_who_knows_it() -> None:
    state = _state(**{"Grey vial": {**SPELL, deck.IDENTIFIED: True}})
    wren = state["entities"]["pc"]
    wren.update(items={}, spells=["Read the tide"], skills={**wren["skills"], "Tidecraft": 15})
    with pytest.raises(IntentError):
        _use(state, "Grey vial")


def test_a_bound_prisoner_cannot_drink_a_spell_potion() -> None:
    state = _state(**{"Grey vial": {**SPELL, deck.IDENTIFIED: True}})
    state["entities"]["pc"]["prisoner_of"] = "foe"
    action = Action("use_item", "pc", {"item": "Grey vial"})
    assert RS.cannot_act(action, state)


def test_a_spent_potion_is_refused_on_the_followup_path_too() -> None:
    state = _state(**{"Grey vial": {**SPELL, deck.IDENTIFIED: True}})
    wren = state["entities"]["pc"]
    wren.update(items={}, spells=["Read the tide"], skills={**wren["skills"], "Tidecraft": 15})
    with pytest.raises(IntentError):
        RS.resolve_followup(Action("use_item", "pc", {"item": "Grey vial"}), state, Dice(2), [])


def test_a_healing_potion_heals_one_person() -> None:
    state = _state(**{"Red draught": HEAL})
    state["entities"]["ally"] = {"kind": "character", **RS.new_character({"name": "Bram"})}
    state["scene"]["present"].append("ally")
    with pytest.raises(IntentError, match="one person"):
        _use(state, "Red draught", targets=["pc", "ally"])
    assert RS.check_find({"category": "potion", "item": "", "effect": "heal"}) is not None
