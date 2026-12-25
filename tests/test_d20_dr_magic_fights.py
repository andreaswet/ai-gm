"""Magic that changes fights: buffs, curses, unseen, shields, spare HP, boosts (#486)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm.dice import Dice
from aigm.dice import Roll as DiceRoll
from aigm.ruleset import Action
from aigm.rulesets.d20_dr import D20DR, fight, sheet, with_rules_pack
from aigm.rulesets.d20_dr.gear import FoeAttack
from aigm.rulesets.d20_dr.rolls import Roll
from aigm.rulesets.d20_dr.sheet import DAY, Changes

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "d20_dr-sample"


class Script(Dice):
    def __init__(self, *values: int) -> None:
        super().__init__(0)
        self.values = list(values)

    def roll(self, count: int, sides: int, label: str = "") -> tuple[int, ...]:
        if self.values:
            out = tuple(self.values.pop(0) for _ in range(count))
            assert all(1 <= v <= sides for v in out), (label, out, sides)
            self.log.append(DiceRoll(label, sides, out))
            return out
        return super().roll(count, sides, label)


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _state(rs: D20DR, ann: dict | None = None, rat: dict | None = None) -> dict:
    base = {**rs.new_character({"name": "Ann"}), "strength": 0, "agility": 0, "spirit": 1}
    base.update({"kind": "character", "hp": 8, "max_hp": 8, "armor": 0, "weapon": None})
    foe = {"kind": "character", "name": "Rat", "hp": 10, "max_hp": 10, "armor": 0}
    return {
        "entities": {"ann": {**base, **(ann or {})}, "rat": {**foe, **(rat or {})}},
        "party": ["ann"],
        "scene": {"location": "deck", "present": ["ann", "rat"]},
        "clock": 0,
    }


def test_a_blessing_eases_attacks_and_adds_damage(rs):
    changes = Changes(_state(rs, ann={"effects": {"blessed": 5}}))
    strike = fight.player_attack(rs.pack, changes, "ann", "rat", Script(11, 2), target_is_pc=False)
    assert strike.hit and strike.dr == 11 and strike.damage == 3  # d2 2 + 1
    assert changes["rat"]["hp"] == 7


def test_a_cursed_foe_is_easier_to_hit(rs):
    changes = Changes(_state(rs, rat={"effects": {"cursed": 5}}))
    strike = fight.player_attack(rs.pack, changes, "ann", "rat", Script(8, 1), target_is_pc=False)
    assert strike.hit and strike.dr == 8


def test_the_unseen_attack_at_dr_6_and_are_seen_again_after(rs):
    changes = Changes(_state(rs, ann={"effects": {"unseen": 5}}))
    strike = fight.player_attack(rs.pack, changes, "ann", "rat", Script(6, 1), target_is_pc=False)
    assert strike.hit and strike.dr == 6
    assert "unseen" not in changes["ann"]["effects"]


def test_a_shield_takes_dice_off_a_hit_and_spare_hp_go_first(rs):
    state = _state(rs, ann={"effects": {"shielded": 5}, "temp_hp": 2})
    changes = Changes(state)
    bite = FoeAttack("Bite", Roll(1, 6))
    row, _ = fight.defend(rs.pack, changes, "ann", "rat", bite, Script(2, 5, 1), None)
    assert row["damage"] == 4 and row["soak"] == 1  # 5 - d2 1
    assert changes["ann"]["temp_hp"] == 0 and changes["ann"]["hp"] == 6  # 2 spare, then 2


def test_a_shield_cannot_go_below_nothing(rs):
    changes = Changes(_state(rs, ann={"effects": {"shielded": 5}}))
    bite = FoeAttack("Bite", Roll(1, 6))
    row, _ = fight.defend(rs.pack, changes, "ann", "rat", bite, Script(2, 1, 2), None)
    assert row["damage"] == 0 and changes["ann"]["hp"] == 8


def test_relics_and_rituals_give_fight_effects(rs):
    state = _state(rs, ann={"items": {"Gilt cross": 1, "Jade knuckle": 1}, "rituals": ["Sea kiss"]})
    done = rs.resolve(
        Action("use_relic", "ann", {"relic": "Gilt cross", "targets": ["ann"]}),
        state,
        Script(4, 15),
    )
    effects = next(d.value for d in done.deltas if d.path == "effects")
    assert effects["blessed"] == 5  # d6 4, and Ann has just acted
    done = rs.resolve(Action("use_relic", "ann", {"relic": "Jade knuckle"}), state, Script(6, 15))
    assert any(d.path == "temp_hp" and d.value == 6 for d in done.deltas)
    done = rs.resolve(
        Action("cast_ritual", "ann", {"ritual": "Sea kiss", "targets": ["ann"]}),
        state,
        Script(3, 15, 2),
    )
    boosts = next(d.value for d in done.deltas if d.path == "injuries")
    ann = {**state["entities"]["ann"], "injuries": boosts}
    assert sheet.ability(ann, "strength", 0) == 1 and sheet.ability(ann, "strength", 2 * DAY) == 0


def test_a_pack_condition_needs_whole_numbers(rs):
    from aigm.rulesets.d20_dr.effects import read_conditions

    with pytest.raises(ValueError):
        read_conditions({"conditions": {"odd": {"damage": "lots"}}})
    with pytest.raises(ValueError):
        read_conditions({"conditions": {"odd": {"fixed_dr": -1}}})


def test_one_slip_row_per_condition_and_a_fixed_dr_replaces_the_rest(rs):
    changes = Changes(_state(rs, ann={"effects": {"cursed": 5}}))
    bite = FoeAttack("Bite", Roll(1, 6))
    _, strike = fight.defend(rs.pack, changes, "ann", "rat", bite, Script(19), None)
    assert strike.dr == 20 and [r for r in strike.rows if r[0] == "cursed"] == [["cursed", "DR +8"]]
    changes = Changes(_state(rs, ann={"effects": {"cursed": 5, "unseen": 5}}))
    _, strike = fight.defend(rs.pack, changes, "ann", "rat", bite, Script(19), None)
    assert strike.dr == 6 and strike.rows == [["unseen", "DR 6"]]


def test_spare_hp_say_what_they_took(rs):
    changes = Changes(_state(rs, ann={"temp_hp": 2}))
    sheet.take_damage(changes, "ann", 4, Dice(1), rs.pack, pc=True)
    assert changes["ann"]["hp"] == 6 and "Ann's extra HP take 2 of the hit." in changes.notes


@pytest.mark.parametrize(("condition", "d20"), [("cursed", 18), ("unseen", 8)])
def test_the_defence_preview_counts_conditions_like_the_real_roll(rs, condition, d20):
    changes = Changes(_state(rs, ann={"effects": {condition: 5}}))
    peek = rs._next_defence(changes, "ann", "rat", Script(d20))
    bite = FoeAttack("Bite", Roll(1, 2))
    _, strike = fight.defend(rs.pack, changes, "ann", "rat", bite, Script(d20, 1), None)
    assert (peek.hit, peek.dr) == (strike.hit, strike.dr)


def test_an_unseen_foe_is_seen_after_attacking_even_when_it_misses(rs):
    changes = Changes(_state(rs, rat={"effects": {"unseen": 5}}))
    bite = FoeAttack("Bite", Roll(1, 2))
    row, _ = fight.defend(rs.pack, changes, "ann", "rat", bite, Script(20), None)
    assert not row["hit"] and "unseen" not in changes["rat"]["effects"]


def test_any_hurt_ends_being_unseen(rs):
    changes = Changes(_state(rs, ann={"effects": {"unseen": 5}}))
    sheet.take_damage(changes, "ann", 2, Script(), rs.pack, pc=True)
    assert changes["ann"]["hp"] == 6 and "unseen" not in changes["ann"]["effects"]
    assert "Ann is no longer unseen." in changes.notes


def test_a_blessed_foe_is_harder_to_defend_against(rs):
    changes = Changes(_state(rs, rat={"effects": {"blessed": 5}}))
    bite = FoeAttack("Bite", Roll(1, 2))
    row, strike = fight.defend(rs.pack, changes, "ann", "rat", bite, Script(12, 1), None)
    assert strike.dr == 13 and row["hit"]


def test_a_round_long_boost_lasts_through_the_next_turn_of_one_who_has_acted(rs):
    from aigm.rulesets.d20_dr import casting
    from aigm.rulesets.d20_dr.sheet import ROUND

    changes = Changes(_state(rs))
    changes.acted.add("ann")
    effect = casting.Effect("Gust", "boost", abilities=("strength",), amount=1, unit="rounds")
    casting._on_target(effect, rs.pack, changes, "ann", 1, Script(), ["ann"])
    assert sheet.ability(changes["ann"], "strength", ROUND) == 1


def test_a_fragile_damage_bonus_counts_for_the_attack_that_ends_it(rs, monkeypatch):
    import dataclasses

    sneak = dataclasses.replace(rs.pack.gear.conditions["unseen"], damage=3)
    monkeypatch.setitem(rs.pack.gear.conditions, "unseen", sneak)
    changes = Changes(_state(rs, ann={"effects": {"unseen": 5}}))
    strike = fight.player_attack(rs.pack, changes, "ann", "rat", Script(6, 1), target_is_pc=False)
    assert strike.damage == 4 and "unseen" not in changes["ann"]["effects"]
    changes = Changes(_state(rs, rat={"effects": {"unseen": 5}}))
    bite = FoeAttack("Bite", Roll(1, 2))
    row, _ = fight.defend(rs.pack, changes, "ann", "rat", bite, Script(1, 1), None)
    assert row["damage"] == 8  # fumble: (1 + 3) doubled
