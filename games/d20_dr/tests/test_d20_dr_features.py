"""Class features with numbers code applies in d20_dr (D-122, issue #482)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from aigm_d20_dr import D20DR, with_rules_pack

from aigm.dice import Dice
from aigm.ruleset import Action, RulesPackError, StateDelta

SAMPLE = Path(__file__).resolve().parents[3] / "playtests" / "rules" / "d20_dr-sample"
FOE = {"kind": "character", "name": "Brute", "hp": 30, "max_hp": 30, "armor": 0}


class Script(Dice):
    """Dice that show the given numbers in order, then fall back to seeded rolls."""

    def __init__(self, *values: int) -> None:
        super().__init__(0)
        self.values = list(values)

    def roll(
        self, count: int, sides: int, label: str = "", by: str | None = None
    ) -> tuple[int, ...]:
        if self.values:
            return tuple(self.values.pop(0) for _ in range(count))
        return super().roll(count, sides, label)


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _state(rs: D20DR, **pc: object) -> dict:
    hero = {"kind": "character", **rs.new_character({"name": "Hero"}), **pc}
    return {"entities": {"pc": hero, "foe": dict(FOE)}, "turn": 1}


def _attack(rs, state, dice):
    return rs.resolve(Action("attack", "pc", {"target": "foe"}), state, dice)


def test_a_feature_lowers_the_dr_only_with_its_weapon(rs):
    state = _state(rs, weapon="Club", features=["old friend"])
    result = _attack(rs, state, Script(10, 1))  # 10 + 0 against DR 12 - 2
    assert result.success and result.details["test"]["dr"] == 10
    state["entities"]["pc"]["weapon"] = "Spear"
    assert _attack(rs, state, Script(10, 1)).details["test"]["dr"] == 12


def test_a_feature_taken_twice_stacks_up_to_its_most(rs):
    state = _state(rs, weapon="Throwing stars", features=["keen eye", "keen eye", "keen eye"])
    assert _attack(rs, state, Script(10, 1)).details["test"]["dr"] == 8


def test_a_damage_bonus_adds_to_each_hit(rs):
    state = _state(rs, weapon="Club", features=["heavy blows"])
    result = _attack(rs, state, Script(15, 3))
    assert result.player_attack.damage == 4


def test_a_kept_weapon_is_dropped_not_broken_on_a_fumble(rs):
    state = _state(rs, weapon="Club", features=["old friend"])
    result = _attack(rs, state, Script(1))
    assert not any(d.path == "broken_weapons" for d in result.deltas)
    assert "drops" in " ".join(result.details["notes"])
    assert StateDelta("set", "pc", "weapon", None) in result.deltas
    assert StateDelta("set", "pc", "items", {"Club": 1}) in result.deltas


def test_quick_hands_reload_in_one_action(rs):
    state = _state(rs, weapon="Hand cannon", items={"shot": 3}, features=["quick hands"])
    result = rs.resolve(Action("reload", "pc", {}), state, Dice(1))
    assert StateDelta("set", "pc", "loaded", ["Hand cannon"]) in result.deltas


def test_a_class_grants_its_features(rs):
    sheet = rs.finish(rs.roll_rest({"class": "brawler", "name": "B"}, Dice(1)))
    assert "old friend" in sheet["features"]


def test_unknown_features_are_refused(tmp_path):
    folder = tmp_path / "rules"
    shutil.copytree(SAMPLE, folder)
    text = (folder / "rules.toml").read_text()
    (folder / "rules.toml").write_text(text.replace('grants = ["old friend"]', 'grants = ["x"]'))
    with pytest.raises(RulesPackError):
        with_rules_pack(folder)


def test_a_feature_keeps_only_its_named_weapons(rs):
    state = _state(rs, weapon="Spear", features=["old friend"])
    result = _attack(rs, state, Script(1))
    assert any(d.path == "broken_weapons" for d in result.deltas)


def test_a_dropped_weapon_can_be_taken_in_hand_again(rs):
    state = _state(rs, weapon="Spear", items={"Club": 1}, features=["old friend"])
    result = rs.resolve(Action("wield", "pc", {"weapon": "club"}), state, Dice(1))
    assert result.success
    assert StateDelta("set", "pc", "weapon", "Club") in result.deltas
    assert StateDelta("set", "pc", "items", {"Spear": 1}) in result.deltas
    refused = rs.resolve(Action("wield", "pc", {"weapon": "Cutlass"}), state, Dice(1))
    assert not refused.success


def test_a_weapon_carried_in_other_letters_can_be_wielded(rs):
    state = _state(rs, weapon=None, items={"club": 1})
    result = rs.resolve(Action("wield", "pc", {"weapon": "Club"}), state, Dice(1))
    assert StateDelta("set", "pc", "weapon", "Club") in result.deltas
    assert StateDelta("remove", "pc", "items.club", None) in result.deltas
