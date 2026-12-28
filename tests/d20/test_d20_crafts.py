"""Striking objects and the crafting abilities (issue #416, D-110). Sample data, made up."""

from __future__ import annotations

import pytest
from test_d20_fight_abilities import RS, Scripted

from aigm.dice import Dice
from aigm.ruleset import Action, IntentError, Resolution
from aigm.rulesets.d20 import crafts


def _state(**pc: object) -> dict:
    sheet = {"kind": "character", **RS.new_character({"name": "Wren"}), "wp": 9, **pc}
    hound = {
        "kind": "character",
        "name": "Hound",
        "creature": "animal",
        "natural_armor": 4,
        "dead": True,
        "hp": 0,
    }
    return {
        "scene": {"location": "hut", "present": ["pc", "hound"], "summary": ""},
        "entities": {"pc": sheet, "hound": hound, "hut": {"kind": "place", "name": "Hut"}},
        "party": ["pc"],
        "fight": None,
        "clock": 0,
    }


def _do(state: dict, action: str, dice: Dice, **params: object) -> Resolution:
    return RS.resolve(Action(action, "pc", params), state, dice)


def _sets(result: Resolution) -> dict:
    return {(d.target, d.path): d.value for d in result.deltas if d.op == "set"}


def test_a_blow_hits_an_object_without_a_roll_and_its_damage_is_kept() -> None:
    state = _state(weapon="Sword")
    first = _do(state, "strike_object", Scripted(8, 1), object="the door", kind="plank-door")
    assert not first.success
    kept = _sets(first)[("hut", "objects")]["the door"]
    assert kept == first.details["damage"] and kept > 0
    state["entities"]["hut"]["objects"] = {"the door": 9}
    broke = _do(state, "strike_object", Scripted(8, 1), object="the door", kind="plank-door")
    assert broke.success and "breaks" in broke.summary


def test_a_tool_deals_its_own_dice_and_gm_numbers_need_a_reason() -> None:
    state = _state(items={"Pry-bar": 1})
    pried = _do(
        state, "strike_object", Scripted(6, 6), object="lid", kind="iron-box", tool="Pry-bar"
    )
    assert pried.details["damage"] == 12 - 5
    with pytest.raises(IntentError, match="reason"):
        _do(state, "strike_object", Dice(1), object="lid", armor=1, hp=3)
    with pytest.raises(IntentError, match="no Hammer"):
        _do(state, "strike_object", Dice(1), object="lid", kind="iron-box", tool="Hammer")


def test_smashing_pays_wp_for_dice_that_ignore_armor() -> None:
    state = _state(abilities=["Wood-breaker"])
    smashed = _do(
        state,
        "strike_object",
        Scripted(7, 5),
        object="lid",
        kind="iron-box",
        abilities=["Wood-breaker"],
        wp=2,
    )
    assert smashed.details["damage"] == 12 and _sets(smashed)[("pc", "wp")] == 7


def test_making_metal_gear_costs_its_price_in_wp_over_shifts() -> None:
    state = _state(abilities=["Forge-hand"], items={"Smithing kit": 1, "Pig iron": 1}, wp=2)
    started = _do(state, "craft", Dice(1), how="make", ability="Forge-hand", item="Plate")
    sets = _sets(started)
    assert sets[("pc", crafts.WORK)] == {"item": "Plate", "ability": "Forge-hand", "left": 1}
    assert sets[("pc", "items")] == {"Smithing kit": 1} and sets[("pc", "wp")] == 0
    state["entities"]["pc"].update(
        wp=5, items=sets[("pc", "items")], crafting=sets[("pc", "crafting")]
    )
    done = _do(state, "craft", Dice(1), how="make", ability="Forge-hand")
    assert _sets(done)[("pc", "items")] == {"Smithing kit": 1, "Plate": 1}
    assert _sets(done)[("pc", "wp")] == 4 and "finishes Plate" in done.summary
    with pytest.raises(IntentError, match="GM names its WP cost"):
        _do(
            _state(abilities=["Forge-hand"], items={"Smithing kit": 1, "Pig iron": 1}),
            "craft",
            Dice(1),
            how="make",
            ability="Forge-hand",
            item="Sword",
        )
    with pytest.raises(IntentError, match="needs Smithing kit"):
        _do(
            _state(abilities=["Forge-hand"]),
            "craft",
            Dice(1),
            how="make",
            ability="Forge-hand",
            item="Plate",
        )


def test_a_sharpened_blade_cuts_armor_until_a_fight_it_was_used_in() -> None:
    state = _state(abilities=["Forge-hand"], items={"Smithing kit": 1}, weapon="Sword")
    sharp = _do(state, "craft", Dice(1), how="sharpen", ability="Forge-hand")
    assert _sets(sharp)[("pc", crafts.SHARP)] == {"weapon": "Sword", "by": 1, "used": False}
    assert crafts.sharp_cut({crafts.SHARP: {"weapon": "Sword", "by": 1}}, "Sword") == 1
    assert crafts.sharp_cut({crafts.SHARP: {"weapon": "Sword", "by": 1}}, "Club") == 0
    with pytest.raises(IntentError, match="slash"):
        _do(
            _state(abilities=["Forge-hand"], items={"Smithing kit": 1}, weapon="Club"),
            "craft",
            Dice(1),
            how="sharpen",
            ability="Forge-hand",
        )


def test_a_hide_becomes_armor_at_half_its_rating_once() -> None:
    state = _state(abilities=["Hide-worker"])
    tanned = _do(state, "craft", Dice(1), how="tan", ability="Hide-worker", beast="hound")
    sets = _sets(tanned)
    assert sets[("pc", "items")] == {"Leather": 1} and sets[("pc", "wp")] == 7
    assert sets[("hound", "tanned")] is True
    state["entities"]["hound"]["tanned"] = True
    with pytest.raises(IntentError, match="already used"):
        _do(state, "craft", Dice(1), how="tan", ability="Hide-worker", beast="hound")


def test_a_sharpened_blade_in_an_attack_counts_armor_lower_and_is_marked_used() -> None:
    from test_d20_fight_abilities import _attack
    from test_d20_fight_abilities import _state as _fight

    state = _fight()
    state["entities"]["orc"]["natural_armor"] = 2
    pc = state["entities"]["pc"]
    pc.update(weapon="Sword", **{crafts.SHARP: {"weapon": "Sword", "by": 1, "used": False}})
    hit = _attack(state, Scripted(1, 5))
    assert hit.details["armor"] == 1
    assert _sets(hit)[("pc", crafts.SHARP)]["used"] is True
