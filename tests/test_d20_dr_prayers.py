"""Daily prayers (#487)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm.dice import Dice
from aigm.dice import Roll as DiceRoll
from aigm.ruleset import Action, IntentError, Pick
from aigm.rulesets.d20_dr import D20DR, creation, growth, with_rules_pack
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


def _state(rs: D20DR, ann: dict | None = None) -> dict:
    base = {**rs.new_character({"name": "Ann"}), "spirit": 1, "kind": "character"}
    base.update({"hp": 3, "max_hp": 8, "class": "chaplain", "prayers": ["Mend", "Smite"]})
    rat = {"kind": "character", "name": "Rat", "hp": 10, "max_hp": 10, "armor": 0}
    return {
        "entities": {"ann": {**base, **(ann or {})}, "rat": rat},
        "party": ["ann"],
        "scene": {"location": "deck", "present": ["ann", "rat"]},
        "clock": 0,
    }


def _pray(rs, state, prayer, dice, **params):
    return rs.resolve(Action("pray", "ann", {"prayer": prayer, **params}), state, dice)


def test_a_prayer_needs_no_roll_and_spends_one_of_the_days_uses(rs):
    done = _pray(rs, _state(rs), "Mend", Script(1, 4), targets=["ann"])  # d2 1 + Spirit 1
    assert done.success and "test" not in done.details
    assert any(d.path == "hp" and d.value == 7 for d in done.deltas)
    used = next(d.value for d in done.deltas if d.path == "_prayed")
    assert used == {"day": 0, "left": 1}
    assert "Ann can pray 2 times today." in done.details["notes"]


def test_the_uses_run_out_and_come_back_at_dawn(rs):
    state = _state(rs, {"_prayed": {"day": 0, "left": 0}})
    done = _pray(rs, state, "Mend", Script(), targets=["ann"])
    assert not done.success and "no prayers left today" in done.summary
    later = {**state, "clock": DAY}
    assert _pray(rs, later, "Mend", Script(1, 4), targets=["ann"]).success


def test_a_prayer_with_a_dr_tests_spirit_and_can_go_unanswered(rs):
    done = _pray(rs, _state(rs), "Smite", Script(1, 9, 5), targets=["rat"])
    assert done.success and done.details["test"]["dr"] == 10
    assert done.details["test_label"] == "Smite"
    assert done.details["slip"] == [["Spirit", "10 against DR 10"], ["Effect", "Rat loses 6 HP."]]
    assert any(d.path == "hp" and d.value == 4 for d in done.deltas)  # d8 5 + Spirit 1
    miss = _pray(rs, _state(rs), "Smite", Script(1, 3), targets=["rat"])
    assert not miss.success and "The prayer goes unanswered." in miss.details["notes"]
    assert any(d.path == "_prayed" and d.value["left"] == 1 for d in miss.deltas)  # spent


def test_luck_can_turn_an_unanswered_prayer(rs):
    state = _state(rs, {"luck": 1})
    action = Action("pray", "ann", {"prayer": "Smite", "targets": ["rat"]})
    first = rs.resolve(action, state, Script(1, 3))
    assert "dr" in {o for c in rs.choices(action, first, state) for o, _ in c.options}
    again = rs.choose(action, first, Pick("luck", "reroll"), state, Script(15, 2))
    assert again.success


def test_only_known_prayers(rs):
    with pytest.raises(IntentError, match="knows these prayers: Mend, Smite"):
        _pray(rs, _state(rs), "Shelter", Dice(1))


def test_a_class_starts_with_prayers_and_learns_one_each_level(rs):
    prayers = list(rs.pack.magic.prayers)
    assert creation.random_prayer(rs.pack, prayers, Dice(1)) == ""
    assert creation.random_prayer(rs.pack, [], Script(3)) == prayers[2]
    changes = Changes(_state(rs))
    parts = growth.level_up(rs.pack, rs.pack.levels, changes, "ann", Script(*[2] * 6, 1))
    assert changes["ann"]["prayers"] == ["Mend", "Smite", "Lift up"]
    assert "prayer: Lift up" in parts


def test_a_new_chaplain_knows_one_prayer(rs):
    sheet = rs.finish(rs.roll_rest({"class": "chaplain", "name": "Nell"}, Dice(5)))
    assert len(sheet["prayers"]) == 1 and sheet["prayers"][0] in rs.pack.magic.prayers
    assert "prayers" not in rs.finish(rs.roll_rest({"class": "diver", "name": "Nell"}, Dice(5)))


def test_the_days_count_is_kept_off_the_players_sheet():
    from aigm.session.campaign import _for_player

    assert _for_player({"name": "Ann", "_prayed": {"day": 0, "left": 1}}) == {"name": "Ann"}
