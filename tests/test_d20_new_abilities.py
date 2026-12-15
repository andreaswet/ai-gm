"""Heroic abilities from the expanded weapon and armor rules, built from code-known effects
(D-140, issue #599). The names here are made up; the pack names the real ones."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm.dice import Dice, Roll
from aigm.ruleset import Action, IntentError, StateDelta
from aigm.rulesets.d20 import D20, abilities, equipment
from aigm.rulesets.d20 import fight as fights
from aigm.rulesets.d20.npc_combat import DefendedAttack
from aigm.rulesets.d20.pack import load_rules_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
EXTRA = """
[abilities."Steady aim"]
effect = "attack_boon"
when = "ranged"
skills = ["Slings"]
wp = 2

[abilities."Wolf pack"]
effect = "attack_boon"
when = "ally_near"
wp = 2

[abilities."Crusher"]
effect = "extra_damage"
when = "melee"
dice = [1, 4]
ignore_armor = true
wp = 3

[abilities."Hook"]
effect = "no_defence"
when = "melee"
wp = 3

[abilities."Fake out"]
effect = "feint"
when = "melee"
wp = 2

[abilities."Open vein"]
effect = "bleed"
when = "melee"
dice = [1, 8]
wp = 3

[abilities."Gut punch"]
effect = "daze"
when = "melee"
wp = 2

[abilities."Deadeye"]
effect = "extra_die"
when = "aimed"
wp = 3

[abilities."Old soldier"]
effect = "armor_ease"
wp = 2

[abilities."Orders"]
effect = "order"
wp = 2

[abilities."Master"]
effect = "master"
wp = 2
"""


class Scripted(Dice):
    def __init__(self, *results: int) -> None:
        super().__init__(0)
        self._results = list(results)

    def roll(self, count: int, sides: int, label: str = "") -> tuple[int, ...]:
        if not self._results:
            return super().roll(count, sides, label)
        rolled = tuple(self._results.pop(0) for _ in range(count))
        self.log.append(Roll(label, sides, rolled))
        return rolled


@pytest.fixture(scope="module")
def rules(tmp_path_factory: pytest.TempPathFactory) -> D20:
    folder = tmp_path_factory.mktemp("pack")
    (folder / "rules.toml").write_text((SAMPLE / "rules.toml").read_text() + EXTRA)
    return D20(load_rules_pack(folder))


ALL = ["Steady aim", "Wolf pack", "Crusher", "Hook", "Fake out", "Open vein", "Gut punch"]
ALL += ["Deadeye", "Old soldier", "Orders", "Master"]


def _state(rules: D20, **pc: object) -> dict:
    fight = fights.join(None, ["pc", "orc"], ["pc"], Dice(1))
    foe = {
        "kind": "character",
        "foe_kind": "orc",
        "name": "Orc",
        "hp": 30,
        "max_hp": 30,
        "attack": 20,
        "damage": 4,
    }
    hero = {
        "kind": "character",
        **rules.new_character({"name": "Wren"}),
        "armor": None,
        "wp": 20,
        "abilities": ALL,
        **pc,
    }
    return {
        "scene": {"location": None, "present": ["pc", "orc"], "summary": ""},
        "party": ["pc"],
        "fight": {**fight, "cards": {"pc": 1, "orc": 2}},
        "entities": {"pc": hero, "orc": foe},
    }


def _attack(rules: D20, state: dict, dice: Dice, *names: str, **params: object):
    act = Action("attack", "pc", {"target": "orc", "abilities": list(names), **params})
    return rules.resolve(act, state, dice)


def _wp(result) -> int | None:
    return next((d.value for d in result.deltas if d.target == "pc" and d.path == "wp"), None)


def test_a_ranged_boon_fits_only_a_shot(rules: D20) -> None:
    state = _state(rules, weapon="Sword")
    with pytest.raises(IntentError, match="Slings"):
        _attack(rules, state, Dice(1), "Steady aim")
    state = _state(rules, weapon="Sling", items={"Stones": 5})
    result = _attack(rules, state, Dice(1), "Steady aim")
    assert "Steady aim" in result.details["boons"]


def test_a_pack_boon_needs_a_friend_by_the_foe(rules: D20) -> None:
    state = _state(rules, weapon="Sword")
    with pytest.raises(IntentError, match="party next to the foe"):
        _attack(rules, state, Dice(1), "Wolf pack")


def test_extra_damage_that_ignores_armor(rules: D20) -> None:
    state = _state(rules, weapon="Sword")
    state["entities"]["orc"]["armor"] = "Plate"
    # Hit 5; sword 1 and bonus 1 (stopped by plate 3); Crusher D4 = 4 goes through.
    result = _attack(rules, state, Scripted(5, 1, 1, 4), "Crusher")
    assert result.details["attack"]["damage"] == 4


def test_an_unstoppable_blow_skips_the_foes_defence(rules: D20) -> None:
    state = _state(rules, weapon="Sword")
    act = DefendedAttack("attack", "pc", {"target": "orc", "abilities": ["Hook"]}, defence="dodge")
    result = rules.resolve(act, state, Scripted(5, 3))
    assert "reaction" not in result.details and result.details["attack"]["hit"]


def test_a_feint_gives_the_defence_a_bane_and_is_paid_only_if_they_defend(rules: D20) -> None:
    state = _state(rules, weapon="Sword")
    params = {"target": "orc", "abilities": ["Fake out"]}
    act = DefendedAttack("attack", "pc", params, defence="dodge")
    result = rules.resolve(act, state, Scripted(5, 3, 3, 3))
    assert ["Bane", "Orc: Fake out"] in result.details["slip"]
    assert _wp(result) == 18
    missed = rules.resolve(act, state, Scripted(20))
    assert _wp(missed) is None


def test_bleeding_and_dazing_blows(rules: D20) -> None:
    state = _state(rules, weapon="Sword")
    result = _attack(rules, state, Scripted(5, 6, 1, 5), "Open vein")
    assert any(d.path == equipment.BLEEDING and d.value == 5 for d in result.deltas)
    state = _state(rules, weapon=None)
    result = _attack(rules, state, Scripted(5, 3), "Gut punch")
    assert any(d.path == abilities.DAZED for d in result.deltas)
    state["entities"]["orc"][abilities.DAZED] = "Gut punch"
    assert "dazed (Gut punch)" in rules._condition_banes(state["entities"]["orc"], "MIG")


def test_an_aimed_shot_with_one_more_die(rules: D20) -> None:
    state = _state(rules, weapon="Sling", items={"Stones": 5}, **{equipment.AIMING: "orc"})
    result = _attack(rules, state, Scripted(5, 2, 3), "Deadeye")
    assert result.details["weapon_dice"] == 5
    plain = _state(rules, weapon="Sling", items={"Stones": 5})
    with pytest.raises(IntentError, match="took aim"):
        _attack(rules, plain, Dice(1), "Deadeye")


def test_an_old_soldier_shrugs_off_one_armor_bane(rules: D20) -> None:
    state = _state(rules, armor="Plate")
    act = Action("test", "pc", {"skill": "Sneaking", "abilities": ["Old soldier"]})
    result = rules.resolve(act, state, Dice(1))
    assert not result.details["banes"]
    bare = _state(rules)
    with pytest.raises(IntentError, match="no bane"):
        rules.resolve(act, bare, Dice(1))


def test_an_order_gives_an_ally_a_boon_on_their_next_attack(rules: D20) -> None:
    state = _state(rules, weapon="Sword")
    state["entities"]["ash"] = {**state["entities"]["pc"], "name": "Ash"}
    state["fight"]["pcs"] = ["pc", "ash"]
    state["scene"]["present"].append("ash")
    act = Action("ability", "pc", {"name": "Orders", "target": "ash"})
    result = rules.resolve(act, state, Dice(1))
    assert StateDelta("set", "ash", abilities.ORDERED, "Orders") in result.deltas
    state["entities"]["pc"][abilities.ORDERED] = "Orders"
    hit = _attack(rules, state, Dice(1))
    assert "Orders" in hit.details["boons"]


def test_weapon_mastery_lends_a_feature(rules: D20) -> None:
    state = _state(rules, weapon="Sword")
    result = _attack(rules, state, Scripted(5, 6, 3), "Master", feature="wounding")
    assert any(d.path == equipment.BLEEDING for d in result.deltas)
    with pytest.raises(IntentError, match="weapon-mastery"):
        _attack(rules, state, Dice(1), feature="wounding")
