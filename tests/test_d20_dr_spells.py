"""Spells with ranks, cast before sunset (#487)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm.dice import Dice
from aigm.dice import Roll as DiceRoll
from aigm.ruleset import Action, IntentError, Pick
from aigm.rulesets.d20_dr import D20DR, creation, growth, with_rules_pack
from aigm.rulesets.d20_dr.magic import read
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


def _state(rs: D20DR, ann: dict | None = None, clock: int = 0) -> dict:
    base = {**rs.new_character({"name": "Ann"}), "spirit": 1, "kind": "character"}
    base.update({"hp": 6, "max_hp": 6, "class": "hexer", "_spells": {"Bone bolt": 2}})
    rat = {"kind": "character", "name": "Rat", "hp": 20, "max_hp": 20, "armor": 0}
    return {
        "entities": {"ann": {**base, **(ann or {})}, "rat": rat},
        "party": ["ann"],
        "scene": {"location": "deck", "present": ["ann", "rat"]},
        "clock": clock,
    }


def _cast(rs, state, spell, dice, **params):
    return rs.resolve(Action("cast_spell", "ann", {"spell": spell, **params}), state, dice)


def test_a_spell_works_at_its_rank(rs):
    # Casts d2 1 + Spirit 1 = 2; Spirit test d20 11 + 1 vs DR 12; rank 2 is 2d6: 3 and 4.
    done = _cast(rs, _state(rs), "Bone bolt", Script(1, 11, 3, 4), targets=["rat"])
    assert done.success and done.details["test_label"] == "Bone bolt"
    assert any(d.path == "hp" and d.value == 13 for d in done.deltas)
    assert "Ann can cast spells 2 times before the next sunset." in done.details["notes"]
    assert next(d.value for d in done.deltas if d.path == "_spelled")["left"] == 1


def test_a_failed_test_fizzles_and_luck_can_turn_it(rs):
    state = _state(rs, {"luck": 1})
    action = Action("cast_spell", "ann", {"spell": "Bone bolt", "targets": ["rat"]})
    first = rs.resolve(action, state, Script(1, 5))
    assert not first.success and "The spell fizzles." in first.details["notes"]
    again = rs.choose(action, first, Pick("luck", "reroll"), state, Script(15, 2, 2))
    assert again.success


def test_the_casts_come_back_at_sunset_not_dawn(rs):
    spent = {"_spelled": {"day": -1, "left": 0}}  # spent on the first morning
    noon = _state(rs, spent, clock=DAY // 2 + 1)  # just after the first sunset
    assert _cast(rs, noon, "Bone bolt", Script(1, 15, 1, 1), targets=["rat"]).success
    dawn = _state(rs, {"_spelled": {"day": 0, "left": 0}}, clock=DAY + 1)  # spent last night
    done = _cast(rs, dawn, "Bone bolt", Script(), targets=["rat"])
    assert done.success is False and "no spells left until the next sunset" in done.summary


def test_only_known_spells(rs):
    with pytest.raises(IntentError, match=r"knows these spells: Bone bolt \(rank 2\)"):
        _cast(rs, _state(rs), "Hush", Dice(1), targets=["rat"])


def test_a_level_up_learns_a_new_spell_or_raises_a_known_one(rs):
    names = list(rs.pack.magic.spells)  # Bone bolt, Far look, Hush
    changes = Changes(_state(rs))
    growth.level_up(rs.pack, rs.pack.levels, changes, "ann", Script(*[2] * 6, 1))
    assert changes["ann"]["_spells"] == {"Bone bolt": 3}
    full = {"Bone bolt": 3, "Far look": 3, "Hush": 1}  # Hush has one rank only
    assert creation.next_spell(rs.pack, full, Dice(1)) == ""
    assert creation.next_spell(rs.pack, {"Bone bolt": 3}, Script(1, 2)) == names[1]
    assert creation.next_spell(rs.pack, {"Bone bolt": 1}, Script(1), new_only=True) != names[0]


def test_a_new_hexer_knows_one_spell_at_rank_1(rs):
    sheet = rs.finish(rs.roll_rest({"class": "hexer", "name": "Nell"}, Dice(5)))
    assert list(sheet["_spells"].values()) == [1]


def test_a_spell_needs_its_ranks():
    with pytest.raises(ValueError, match="one effect row per rank"):
        read({"magic": {}, "spells": {"Odd": {"ranks": []}}}, {})


def test_the_sheet_shows_spells_with_their_ranks(rs):
    hexer = {"_spells": {"Bone bolt": 2, "Hush": 1}}
    assert rs.sheet_facts(hexer) == (("Spells", "Bone bolt (rank 2), Hush (rank 1)"),)
    assert rs.sheet_facts({}) == ()
