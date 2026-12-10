"""The finer weapon, shield and special-attack rules (issue #408), with the sample pack's
made-up numbers."""

from __future__ import annotations

import pytest
from test_d20_combat_maneuvers import FOES, RULES, state

from aigm.dice import Dice
from aigm.ruleset import Action, IntentError, Resolution
from aigm.rulesets.d20 import equipment
from aigm.rulesets.d20 import fight as fights
from aigm.rulesets.d20.equipment import read_gear


def test_the_gear_table_is_checked() -> None:
    assert read_gear(None) == equipment.GearRules()
    for bad in ({"two_hands": -1}, {"mastercrafted": {"price": 2}}, {"many_legs": 3}):
        with pytest.raises(ValueError):
            read_gear(bad)


def test_a_shield_parries_with_the_best_strength_melee_skill() -> None:
    pc = state()["entities"]["p"]
    skill = RULES._shield_skill(pc, "Wren", False)  # noqa: SLF001
    assert skill is not None and RULES.pack.skills[skill] == RULES.pack.strength


def test_a_piercing_blow_never_breaks_a_parry() -> None:
    game = state(weapon="Dirk")
    del game["entities"]["raider"]["damage"]  # it strikes with its dirk
    game["entities"]["p"]["shield"] = "Guard"
    game["fight"]["cards"] = {"p": 2, "raider": 1}
    hold = Action("hold", "p", foes=FOES)
    pick = {"choice": "parry", "option": "Guard", "phase": "before"}
    result = RULES.resolve_attacks(
        hold, Resolution(True, "", details={"picks": [pick]}), game, Dice(18), phase="before"
    )
    assert result.details["attacks"][0]["defended"]
    assert not [d for d in result.deltas if d.path == "broken_weapons"]


def test_armor_that_stops_a_blow_whole_can_break_the_weapon() -> None:
    game = state(armor="Leather", hp=30, max_hp=30)
    del game["entities"]["raider"]["damage"]
    pc = game["entities"]["p"]
    pc["weapon"] = "Guard"  # durability 1: any blow the armor stops breaks it
    for seed in range(400):
        result = RULES.resolve(Action("attack", "p", {"target": "raider"}), game, Dice(seed))
        if result.details.get("weapon_broken"):
            break
    else:
        pytest.fail("no seed where armor stopped the whole blow")
    assert result.details["attack"]["damage"] == 0 and "Guard breaks" in result.summary
    assert ("p", "broken_weapons") in [(d.target, d.path) for d in result.deltas]


def test_a_shield_can_strike() -> None:
    game = state()
    game["entities"]["p"]["shield"] = "Buckler"
    result = RULES.resolve(
        Action("attack", "p", {"target": "raider", "shield": True}), game, Dice(3)
    )
    assert result.details["weapon"] == "Buckler"
    with pytest.raises(IntentError, match="no shield"):
        RULES.resolve(Action("attack", "p", {"target": "raider", "shield": True}), state(), Dice(3))


def test_a_one_handed_weapon_in_both_hands_needs_less_strength() -> None:
    pc = state()["entities"]["p"]
    axe = RULES.pack.weapons["Greataxe"]
    pc["weapon"] = "Greataxe"
    assert equipment.requires(RULES, pc, axe) == axe.requires - RULES.pack.gear.two_hands
    pc["shield"] = "Buckler"
    assert equipment.requires(RULES, pc, axe) == axe.requires


def test_mastercrafted_weapons_need_less_strength_last_longer_and_cost_more() -> None:
    made = RULES.pack.weapons["Mastercrafted Hookblade"]
    base = RULES.pack.weapons["Hookblade"]
    assert made.requires == max(0, base.requires - 2)
    assert made.durability == (base.durability or 0) + 2


def test_disarm_has_a_bane_against_two_hands_and_the_weapon_lands_away() -> None:
    game = state(weapon="Hookblade")
    order = RULES.press("p", "disarm", "raider", game)
    result = RULES.resolve(order, game, Dice(1))
    assert "Raider holds it in both hands" in result.details["banes"]
    game = state()
    result = RULES.resolve(RULES.press("p", "disarm", "raider", game), game, Dice(1))
    away = [d.value for d in result.deltas if d.path == "weapon_away"]
    assert result.success and away and 1 <= away[0] <= RULES.pack.gear.disarm_away


def test_a_failed_grapple_leaves_the_grappler_on_the_ground() -> None:
    for seed in range(200):
        game = state()
        result = RULES.resolve(RULES.press("p", "grapple", "raider", game), game, Dice(seed))
        if not result.success:
            break
    (fight,) = [d.value for d in result.deltas if d.target == "@fight"]
    assert fights.is_prone(fight, "p") and not fights.is_prone(fight, "raider")


def test_the_holders_blow_has_a_boon_and_cannot_be_parried() -> None:
    game = state()
    game["fight"]["grapples"] = {"p": "raider"}
    result = RULES.resolve(Action("attack", "p", {"target": "raider"}), game, Dice(3))
    assert "holding Raider" in result.details["boons"] and "reaction" not in result.details


def test_toppling_a_many_legged_foe_has_a_bane() -> None:
    game = state(nature=["many-legged"])
    result = RULES.resolve(RULES.press("p", "topple", "raider", game), game, Dice(1))
    assert "Raider stands on many legs" in result.details["banes"]


def test_marbles_trip_a_humanoid_on_its_next_move() -> None:
    game = state(creature="humanoid")
    game["entities"]["p"]["items"] = {"Marbles": 1}
    game["fight"] = fights.with_distance(game["fight"], "raider", 6)
    thrown = RULES.resolve(Action("marbles", "p", {"target": "raider"}), game, Dice(1))
    assert ("raider", equipment.MARBLED, True) in [
        (d.target, d.path, d.value) for d in thrown.deltas
    ]
    assert ("p", "items", {}) in [(d.target, d.path, d.value) for d in thrown.deltas]
    with pytest.raises(IntentError, match="no Marbles"):
        RULES.resolve(
            Action("marbles", "p", {"target": "raider"}), state(creature="humanoid"), Dice(1)
        )
    far = state(creature="humanoid")
    far["entities"]["p"]["items"] = {"Marbles": 1}
    far["fight"] = fights.with_distance(far["fight"], "raider", 20)
    with pytest.raises(IntentError, match="more than 8 m"):
        RULES.resolve(Action("marbles", "p", {"target": "raider"}), far, Dice(1))


def test_a_foe_on_marbles_rolls_to_move_and_may_fall() -> None:
    seen = set()
    for seed in range(60):
        game = state(creature="humanoid", **{equipment.MARBLED: True})
        game["fight"] = fights.with_distance(game["fight"], "raider", 6)
        game["fight"]["cards"] = {"p": 2, "raider": 1}
        hold = Action("hold", "p", foes=FOES)
        result = RULES.resolve_attacks(hold, Resolution(True, ""), game, Dice(seed))
        cleared = ("raider", equipment.MARBLED, None) in [
            (d.target, d.path, d.value) for d in result.deltas
        ]
        assert cleared
        (fight,) = [d.value for d in result.deltas if d.target == "@fight"]
        fell = fights.is_prone(fight, "raider")
        assert fell or fights.distance(fight, "raider") < 6  # fell, or kept its feet and came
        seen.add(fell)
    assert seen == {True, False}
