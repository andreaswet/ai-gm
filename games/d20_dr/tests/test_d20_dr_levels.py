"""Getting better at a milestone the GM names (#487)."""

from __future__ import annotations

from pathlib import Path

import pytest
from aigm_d20_dr import D20DR, growth, with_rules_pack
from aigm_d20_dr.levels import read
from aigm_d20_dr.sheet import Changes

from aigm.dice import Dice
from aigm.dice import Roll as DiceRoll
from aigm.ruleset import Action, IntentError

SAMPLE = Path(__file__).resolve().parents[3] / "playtests" / "rules" / "d20_dr-sample"


class Script(Dice):
    def __init__(self, *values: int) -> None:
        super().__init__(0)
        self.values = list(values)

    def roll(
        self, count: int, sides: int, label: str = "", by: str | None = None
    ) -> tuple[int, ...]:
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
    scores = {"strength": 0, "agility": 1, "presence": 3, "toughness": -3, "spirit": 6}
    base = {**rs.new_character({"name": "Ann"}), **scores, "kind": "character"}
    base.update({"hp": 5, "max_hp": 8, "class": "brawler", "features": ["old friend"]})
    return {
        "entities": {"ann": {**base, **(ann or {})}},
        "party": ["ann"],
        "scene": {"location": "deck", "present": ["ann"]},
        "clock": 0,
    }


def test_abilities_rise_or_fall_by_the_d6(rs):
    changes = Changes(_state(rs))
    # Str 0: d6 2 (sure, up); Agi 1: d6 1 (down); Pre 3: 3 (up); Tou -3: 1 (stays at -3);
    # Spi 6: 6 (already the top). Then HP d6 4 and the feature table.
    growth.level_up(rs.pack, rs.pack.levels, changes, "ann", Script(2, 1, 3, 1, 6, 4, 1))
    ann = changes["ann"]
    assert (ann["strength"], ann["agility"], ann["presence"]) == (1, 0, 4)
    assert (ann["toughness"], ann["spirit"]) == (-3, 6)
    assert ann["max_hp"] == 12 and ann["hp"] == 5  # current HP wait for rest
    assert ann["features"] == ["old friend", "heavy blows"]
    assert "Ann gains: hits harder." in changes.notes


def test_a_feature_at_its_limit_is_rolled_again_and_one_may_be_taken_twice(rs):
    changes = Changes(_state(rs, {"features": ["heavy blows", "keen eye"]}))
    growth.level_up(rs.pack, rs.pack.levels, changes, "ann", Script(1, 1, 1, 1, 1, 1, 1, 2))
    assert changes["ann"]["features"] == ["heavy blows", "keen eye", "keen eye"]
    full = Changes(_state(rs, {"features": ["heavy blows", "keen eye", "keen eye"]}))
    script = Script(*[1] * 6)
    growth.level_up(rs.pack, rs.pack.levels, full, "ann", script)
    assert "Ann has nothing new to learn." in full.notes
    assert not any("feature" in r.label for r in script.log)  # no rolls for nothing


@pytest.mark.parametrize(
    ("rolls", "check"),
    [
        ((1,), lambda ann: "items" not in ann or not ann["items"]),
        ((3, 1), lambda ann: ann["items"]["Club"] == 1),
        ((4, 2, 3, 4), lambda ann: ann["coins"]["silver"] == 9),
        ((5, 1), lambda ann: sum(ann["items"].values()) == 1),
        ((6, 1), lambda ann: len(ann["rituals"]) == 1),
    ],
)
def test_what_turns_up_among_the_dead(rs, rolls, check):
    changes = Changes(_state(rs, {"items": {}, "coins": {}, "class": "diver"}))
    growth.find(rs.pack, rs.pack.levels, changes, "ann", Script(*rolls))
    assert check(changes["ann"])


def test_the_level_up_action_checks_the_milestone(rs):
    state = _state(rs)
    act = Action("level_up", "ann", {"milestone": "Took a prize", "reason": "the cog"})
    done = rs.resolve(act, state, Script(*[2] * 7, 1))
    assert done.success and "took a prize" in done.summary
    assert done.details["test_label"] == "Getting better"
    (row,) = done.details["slip"]
    assert row[0] == "Ann" and "max HP" in row[1]
    for params, why in (
        ({"milestone": "won a bet", "reason": "luck"}, "one of these moments"),
        ({"milestone": "took a prize", "reason": " "}, "say why"),
    ):
        with pytest.raises(IntentError, match=why):
            rs.resolve(Action("level_up", "ann", params), state, Dice(1))
    with pytest.raises(IntentError, match="middle of a fight"):
        rs.resolve(act, {**state, "fight": {"round": 1}}, Dice(1))
    kinds = [k["properties"]["kind"]["const"] for k in rs.action_schema()["oneOf"]]
    assert "level_up" in kinds


def test_the_pack_checks_its_levels(rs):
    tables = rs.pack.creation.tables
    with pytest.raises(ValueError, match="milestones"):
        read({"levels": {"milestones": []}}, tables)
    with pytest.raises(ValueError, match="find names a table"):
        read({"levels": {"milestones": ["x"], "find": "nope"}}, tables)
    assert read({}, tables) is None


def test_a_ritual_found_by_one_who_cannot_use_rituals(rs):
    changes = Changes(_state(rs))
    growth.find(rs.pack, rs.pack.levels, changes, "ann", Script(6, 1))
    assert "It is no use: Ann can't use rituals." in changes.notes


def test_a_long_run_of_taken_features_still_gives_one(rs):
    changes = Changes(_state(rs, {"features": ["heavy blows"]}))
    script = Script(*[1] * 6, *[1] * growth.TRIES, 1)  # then 1 of the 1 row left
    growth.level_up(rs.pack, rs.pack.levels, changes, "ann", script)
    assert changes["ann"]["features"] == ["heavy blows", "keen eye"]
