"""Spells with ranks, cast before sunset (#487)."""

from __future__ import annotations

from pathlib import Path

import pytest
from aigm_d20_dr import D20DR, creation, growth, with_rules_pack
from aigm_d20_dr.magic import read
from aigm_d20_dr.sheet import DAY, Changes

from aigm.dice import Dice
from aigm.dice import Roll as DiceRoll
from aigm.ruleset import Action, IntentError, Pick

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
    names = list(rs.pack.magic.spells)  # Bone bolt, Far look, Hush, Grave call
    changes = Changes(_state(rs))
    growth.level_up(rs.pack, rs.pack.levels, changes, "ann", Script(*[2] * 6, 1))
    assert changes["ann"]["_spells"] == {"Bone bolt": 3}
    full = {"Bone bolt": 3, "Far look": 3, "Hush": 1, "Grave call": 3}  # Hush has one rank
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


def test_a_summoning_spell_brings_creatures_that_bite_and_leave_at_dawn(rs):
    # Casts d2 1 + Spirit 1; rank 3 calls d2+2 = 3 grave hands (HP 4 each).
    state = _state(rs, {"_spells": {"Grave call": 3}}, clock=DAY // 2 + 5)
    done = _cast(rs, state, "Grave call", Script(1, 1))
    made = [d.target for d in done.deltas if d.op == "create"]
    assert made == ["grave-hand-1", "grave-hand-2", "grave-hand-3"]
    assert (
        "Grave hand 1, Grave hand 2, Grave hand 3 come to Ann's side until dawn."
        in (done.details["notes"])
    )
    world = _applied(rs, state, done)
    hand = world["entities"]["grave-hand-2"]
    assert hand["hp"] == 4 and hand["companion"] is True
    assert hand["_summoned"] == {"by": "ann", "until": DAY}
    assert "grave-hand-3" in world["scene"]["present"]

    # A summoned creature attacks with its own bite (d4), not bare hands.
    bite = rs.resolve(Action("attack", "grave-hand-1", {"target": "rat"}), world, Script(15, 3))
    assert bite.success and ["Weapon", "Bite"] in bite.details["slip"]

    # Before dawn they stay; at dawn they leave the scene.
    assert rs.upkeep({**world, "clock": DAY - 1}, Dice(1)) is None
    gone = rs.upkeep({**world, "clock": DAY}, Dice(1))
    assert gone is not None
    assert gone.details["notes"] == [
        "Grave hand 1, Grave hand 2, Grave hand 3 are gone with the dawn."
    ]
    assert {d.target for d in gone.deltas if d.op == "remove"} == {"@scene"}
    assert len([d for d in gone.deltas if d.op == "remove"]) == 3

    # One the player took over after the party fell stays.
    kept = rs.upkeep({**world, "clock": DAY, "party": ["grave-hand-1"]}, Dice(1))
    assert len([d for d in kept.deltas if d.op == "remove"]) == 2


def test_the_summoned_creatures_number_after_any_already_here(rs):
    state = _state(rs, {"_spells": {"Grave call": 1}})
    state["entities"]["grave-hand-1"] = {"kind": "character", "name": "Grave hand 1"}
    done = _cast(rs, state, "Grave call", Script(1))
    assert [d.target for d in done.deltas if d.op == "create"] == ["grave-hand-2"]


def test_a_summon_needs_a_foe_kind_from_the_pack():
    row = {"spells": {"Call": {"ranks": [{"effect": "summon", "foe": "nobody"}]}}, "magic": {}}
    with pytest.raises(ValueError, match="summon needs a foe kind"):
        read(row, {}, ["grave-hand"])


def _applied(rs, state, resolution):
    from aigm.core import GameState
    from aigm.pipeline.apply import _apply_checked

    world = GameState.from_json(state)
    for delta in resolution.deltas:
        world = _apply_checked(rs, world, delta)
    return world.to_json()


def _summon_of(rs, foe: str) -> D20DR:
    """The sample ruleset with Grave call calling ``foe``."""
    from dataclasses import replace

    from aigm_d20_dr.magic import Effect

    rank = Effect("Grave call", "summon", target="self", foe=foe)
    magic = replace(rs.pack.magic, spells={**rs.pack.magic.spells, "Grave call": (rank,)})
    return D20DR(replace(rs.pack, magic=magic))


def test_a_foe_kind_with_spaces_makes_a_valid_id(rs):
    from dataclasses import replace

    foes = {**rs.pack.gear.foes, "Grave Hand": rs.pack.gear.foes["grave-hand"]}
    rs = D20DR(replace(rs.pack, gear=replace(rs.pack.gear, foes=foes)))
    rs = _summon_of(rs, "Grave Hand")
    state = _state(rs, {"_spells": {"Grave call": 1}})
    done = _cast(rs, state, "Grave call", Script(1))
    assert [d.target for d in done.deltas if d.op == "create"] == ["grave-hand-1"]
    _applied(rs, state, done)


def test_a_summoned_creature_already_gone_is_not_removed_again(rs):
    state = _state(rs, {"_spells": {"Grave call": 1}})
    world = _applied(rs, state, _cast(rs, state, "Grave call", Script(1)))
    world["scene"]["present"].remove("grave-hand-1")
    gone = rs.upkeep({**world, "clock": DAY}, Dice(1))
    assert not [d for d in gone.deltas if d.op == "remove"]
    assert (
        _applied(rs, {**world, "clock": DAY}, gone)["entities"]["grave-hand-1"].get("_summoned")
        is None
    )


def test_a_summoned_creatures_attack_brings_its_on_hit_effect(rs):
    rs = _summon_of(rs, "weed-horror")
    state = _state(rs, {"_spells": {"Grave call": 1}})
    world = _applied(rs, state, _cast(rs, state, "Grave call", Script(1, 5)))
    # Hit (d20 15), Lash d4 3, then the rat's agility test fails (d20 2).
    lash = rs.resolve(Action("attack", "weed-horror-1", {"target": "rat"}), world, Script(15, 3, 2))
    assert ["Weapon", "Lash"] in lash.details["slip"]
    assert any(d.target == "rat" and "entangled" in str(d.value) for d in lash.deltas)


def test_a_summoned_creatures_gun_ignores_armor(rs):
    rs = _summon_of(rs, "marksman")
    state = _state(rs, {"_spells": {"Grave call": 1}})
    world = _applied(rs, state, _cast(rs, state, "Grave call", Script(1)))
    world["entities"]["rat"]["armor"] = 2
    # Hit (d20 15), Hand cannon 2d4: 3 and 4, no armor roll.
    shot = rs.resolve(Action("attack", "marksman-1", {"target": "rat"}), world, Script(15, 3, 4))
    assert shot.details["soak"] == 0
    assert any(d.target == "rat" and d.path == "hp" and d.value == 13 for d in shot.deltas)
