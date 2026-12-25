"""Relics, rituals and mishaps for d20_dr (D-122, issue #486)."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest

from aigm.dice import Dice
from aigm.dice import Roll as DiceRoll
from aigm.ruleset import Action, IntentError, Pick, StateDelta
from aigm.rulesets.d20_dr import D20DR, with_rules_pack
from aigm.rulesets.d20_dr.sheet import DAY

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


def _state(rs: D20DR, **ann: object) -> dict:
    sheet = {"kind": "character", **rs.new_character({"name": "Ann"}), "spirit": 1, **ann}
    foe = {"kind": "character", "name": "Rat", "hp": 10, "max_hp": 10}
    return {
        "entities": {"ann": sheet, "rat": foe},
        "party": ["ann"],
        "scene": {"location": "deck", "present": ["ann", "rat"]},
        "clock": 0,
    }


def _do(rs, state, kind, dice, **params):
    return rs.resolve(Action(kind, "ann", params), state, dice)


def _apply(state: dict, result) -> dict:
    out = copy.deepcopy(state)
    for d in result.deltas:
        if d.target == "@clock":
            out["clock"] += d.value
        elif d.op == "set" and "." not in d.path:
            out["entities"][d.target][d.path] = d.value
        elif d.op == "remove" and d.path.startswith("items."):
            out["entities"][d.target]["items"].pop(d.path.split(".", 1)[1], None)
    return out


def test_a_relic_works_then_a_spirit_test(rs):
    state = _state(rs, items={"Bone whistle": 1})
    done = _do(rs, state, "use_relic", Script(3, 15), relic="bone whistle", targets=["rat"])
    after = _apply(state, done)
    assert done.success and after["entities"]["rat"]["hp"] == 6  # d6 3 + Spirit 1
    bad = _apply(
        after, _do(rs, after, "use_relic", Script(3, 5), relic="Bone whistle", targets=["rat"])
    )
    assert bad["entities"]["ann"]["relics_asleep"] == {"Bone whistle": DAY}
    assert "stunned" in bad["entities"]["ann"]["effects"]
    bad["clock"] = 5  # the stun is over; the relic still sleeps
    with pytest.raises(IntentError, match="sleeps"):
        _do(rs, bad, "use_relic", Dice(1), relic="Bone whistle", targets=["rat"])


def test_a_fumbled_relic_is_destroyed_and_hurts(rs):
    state = _state(rs, items={"Salt cup": 1}, hp=5, max_hp=8)
    after = _apply(
        state, _do(rs, state, "use_relic", Script(2, 1, 2), relic="Salt cup", targets=["ann"])
    )
    ann = after["entities"]["ann"]
    assert "Salt cup" not in ann["items"] and ann["hp"] == 6  # healed 3, then lost 2


def test_magic_fails_in_heavy_armor_or_near_metal(rs):
    state = _state(rs, items={"Salt cup": 1}, armor=2)
    with pytest.raises(IntentError, match="armor"):
        _do(rs, state, "use_relic", Dice(1), relic="Salt cup", targets=["ann"])
    state = _state(rs, items={"Salt cup": 1}, weapon="Spear")
    with pytest.raises(IntentError, match="metal"):
        _do(rs, state, "use_relic", Dice(1), relic="Salt cup", targets=["ann"])
    state = _state(rs, items={"Salt cup": 1}, armor=2, **{"class": "diver"})
    assert _do(rs, state, "use_relic", Script(2, 15), relic="Salt cup", targets=["ann"]).success


def test_rituals_use_daily_casts_and_their_modifiers(rs):
    state = _state(rs, rituals=["Drowning curse"])
    done = _do(
        rs,
        state,
        "cast_ritual",
        Script(1, 9, 5, 20),
        ritual="Drowning curse",
        targets=["rat"],
        time="hour",
    )
    after = _apply(state, done)  # casts d4 1 + Spirit 1 = 2; 9 + 1 vs DR 8; d6 5; save 20
    assert done.success and after["entities"]["ann"]["casts"] == {"day": 0, "left": 1}
    assert after["clock"] == 600 and "entangled" not in (
        after["entities"]["rat"].get("effects") or {}
    )
    second = _apply(
        after,
        _do(rs, after, "cast_ritual", Script(12, 4, 2), ritual="Drowning curse", targets=["rat"]),
    )
    assert second["entities"]["rat"]["effects"]["entangled"] == 600 + 4
    spent = _do(rs, second, "cast_ritual", Dice(1), ritual="Drowning curse", targets=["rat"])
    assert not spent.success and spent.summary == "Ann has no rituals left today"


def test_a_day_with_no_casts_is_kept(rs):
    state = _state(rs, rituals=["Sea legs"], spirit=-2)
    none = _do(rs, state, "cast_ritual", Script(1), ritual="Sea legs")
    after = _apply(state, none)
    assert not none.success and after["entities"]["ann"]["casts"] == {"day": 0, "left": 0}
    assert not _do(rs, after, "cast_ritual", Script(4), ritual="Sea legs").success


def test_self_effects_land_on_the_caster(rs):
    from aigm.rulesets.d20_dr import casting
    from aigm.rulesets.d20_dr.magic import Effect
    from aigm.rulesets.d20_dr.sheet import Changes

    state = _state(rs, hp=2, max_hp=8)
    changes = Changes(state)
    heal = Effect("Mend", "heal", target="self", amount=0, roll=None, spirit=True)
    casting.apply(heal, rs.pack, changes, "ann", ["ann"], Dice(1), ["ann"])
    assert changes["ann"]["hp"] == 3


def test_a_relic_stun_takes_the_next_turn(rs):
    state = _state(rs, items={"Bone whistle": 1})
    bad = _apply(
        state, _do(rs, state, "use_relic", Script(3, 5), relic="Bone whistle", targets=["rat"])
    )
    assert bad["entities"]["ann"]["effects"]["stunned"] == 2


def test_a_failed_ritual_locks_it_and_brings_a_mishap(rs):
    state = _state(rs, rituals=["Cold fire", "Sea legs"])
    done = _do(rs, state, "cast_ritual", Script(4, 2, 2), ritual="Cold fire", targets=["rat"])
    after = _apply(state, done)  # 2 + 1 < 12; mishap 2: forget
    ann = after["entities"]["ann"]
    assert not done.success and ann["rituals"] == ["Sea legs"] and ann["mishaps"] == [2]
    assert ann["rituals_locked"] == {"Cold fire": DAY}
    again = _apply(after, _do(rs, after, "cast_ritual", Script(2, 2), ritual="Sea legs"))
    assert again["entities"]["ann"]["dead"] is True  # the same mishap twice


def test_blood_lowers_the_dr_and_brawlers_cast_nothing(rs):
    state = _state(rs, rituals=["Sea legs"], hp=8, max_hp=8)
    done = _do(rs, state, "cast_ritual", Script(1, 7, 3), ritual="Sea legs", blood=3)
    after = _apply(state, done)  # DR 12 - 3 = 9: 7 + 1 = 8 fails; blood costs 3 HP
    assert after["entities"]["ann"]["hp"] == 5 and not done.success
    with pytest.raises(IntentError, match="at most 7"):
        _do(rs, state, "cast_ritual", Dice(1), ritual="Sea legs", blood=8)
    state = _state(rs, rituals=["Sea legs"], **{"class": "brawler"})
    with pytest.raises(IntentError, match="can't use rituals"):
        _do(rs, state, "cast_ritual", Dice(1), ritual="Sea legs")


def test_learning_and_mishap_effects(rs):
    state = _state(rs)
    learned = _apply(state, _do(rs, state, "learn_ritual", Dice(1), ritual="sea legs"))
    assert learned["entities"]["ann"]["rituals"] == ["Sea legs"]
    assert not rs.validate_delta(StateDelta("set", "ann", "rituals", ["Made up"]), state)
    raised = _apply(learned, _do(rs, learned, "cast_ritual", Script(1, 2, 4), ritual="Sea legs"))
    assert raised["entities"]["ann"]["spirit"] == 2


def test_a_target_is_named_once(rs):
    state = _state(rs, rituals=["Cold fire"])
    with pytest.raises(IntentError, match="once"):
        _do(rs, state, "cast_ritual", Dice(1), ritual="Cold fire", targets=["rat", "rat"])


def test_only_those_present_are_targets_and_fights_take_an_action(rs):
    state = _state(rs, items={"Salt cup": 1}, rituals=["Sea legs"])
    state["entities"]["bob"] = {"kind": "character", "name": "Bob", "hp": 3, "max_hp": 8}
    state["party"] = ["ann", "bob"]
    with pytest.raises(IntentError):
        _do(rs, state, "use_relic", Dice(1), relic="Salt cup", targets=["bob"])
    state["fight"] = {"foes": ["rat"]}
    with pytest.raises(IntentError, match="takes an action"):
        _do(rs, state, "cast_ritual", Dice(1), ritual="Sea legs", time="hour")


def test_luck_rerolls_only_the_spirit_test(rs):
    state = _state(rs, rituals=["Cold fire"], luck=1)
    action = Action("cast_ritual", "ann", {"ritual": "Cold fire", "targets": ["rat"]})
    failed = rs.resolve(action, state, Script(4, 2, 2))
    assert not failed.success and failed.details["test"]["d20"] == 2
    (offer,) = rs.choices(action, failed, state)
    assert "reroll" in {o for o, _ in offer.options}
    again = rs.choose(action, failed, Pick("luck", "reroll"), state, Script(15, 3))
    after = _apply(state, again)
    ann = after["entities"]["ann"]
    assert again.success and ann["casts"] == {"day": 0, "left": 4} and ann["luck"] == 0
    assert after["entities"]["rat"]["hp"] == 7 and "rituals_locked" not in ann


def test_a_helper_must_be_a_caster_here(rs):
    state = _state(rs, rituals=["Cold fire"])
    with pytest.raises(IntentError, match="another caster here"):
        _do(rs, state, "cast_ritual", Dice(1), ritual="Cold fire", targets=["rat"], helper="bob")
    with pytest.raises(IntentError, match="can't cast"):
        _do(rs, state, "cast_ritual", Dice(1), ritual="Cold fire", targets=["rat"], helper="rat")
    bob = {**state["entities"]["ann"], "name": "Bob", "casts": {"day": 0, "left": 2}}
    state["entities"]["bob"] = bob
    state["scene"]["present"].append("bob")
    done = _do(
        rs,
        state,
        "cast_ritual",
        Script(4, 2, 15, 3),
        ritual="Cold fire",
        targets=["rat"],
        helper="bob",
    )
    assert done.success  # Ann rolls 2, Bob's 15 carries it


def test_a_helper_needs_the_ritual_free_and_luck_lowers_their_dr(rs):
    state = _state(rs, rituals=["Cold fire"], luck=1)
    bob = {**state["entities"]["ann"], "name": "Bob", "casts": {"day": 0, "left": 2}}
    state["entities"]["bob"] = {**bob, "rituals_locked": {"Cold fire": DAY}}
    state["scene"]["present"].append("bob")
    with pytest.raises(IntentError, match="again today"):
        _do(rs, state, "cast_ritual", Dice(1), ritual="Cold fire", targets=["rat"], helper="bob")
    state["entities"]["bob"] = {**bob, "effects": {"stunned": 1}}
    with pytest.raises(IntentError, match="can't cast"):
        _do(rs, state, "cast_ritual", Dice(1), ritual="Cold fire", targets=["rat"], helper="bob")
    state["entities"]["bob"] = bob
    action = Action(
        "cast_ritual", "ann", {"ritual": "Cold fire", "targets": ["rat"], "helper": "bob"}
    )
    failed = rs.resolve(action, state, Script(4, 2, 9, 2))
    assert not failed.success  # 9 + 1 < 12
    again = rs.choose(action, failed, Pick("luck", "dr"), state, Script(3))
    assert again.success  # 9 + 1 meets DR 8


def test_a_luck_reroll_redraws_the_helper_test_too(rs):
    state = _state(rs, rituals=["Cold fire"], luck=1)
    state["entities"]["bob"] = {
        **state["entities"]["ann"],
        "name": "Bob",
        "casts": {"day": 0, "left": 2},
    }
    state["scene"]["present"].append("bob")
    action = Action(
        "cast_ritual", "ann", {"ritual": "Cold fire", "targets": ["rat"], "helper": "bob"}
    )
    failed = rs.resolve(action, state, Script(4, 2, 9, 2))
    again = rs.choose(action, failed, Pick("luck", "reroll"), state, Script(2, 15, 3))
    assert again.success and again.details["test"]["d20"] == 15


@pytest.mark.parametrize(("own", "saved"), [(2, False), (9, True)])
def test_a_leaders_words_are_weighed_against_the_casters_own_roll(rs, own, saved):
    state = _state(rs, rituals=["Cold fire"], inspired=3)
    state["fight"] = {"first": "pcs", "foes": ["rat"]}
    bob = {**state["entities"]["ann"], "name": "Bob", "casts": {"day": 0, "left": 2}}
    state["entities"]["bob"] = {**bob, "inspired": 3}
    state["scene"]["present"].append("bob")
    action = Action(
        "cast_ritual", "ann", {"ritual": "Cold fire", "targets": ["rat"], "helper": "bob"}
    )
    helped = 10 if not saved else 3  # Bob falls just short in the first, where Ann can't make it
    failed = rs.resolve(action, state, Script(4, own, helped, 2))
    assert not failed.success and failed.details["test"]["d20"] == own
    offered = {c.id: c.hint for c in rs.choices(action, failed, state)}
    assert ("inspired" in offered) is saved
    if saved:
        done = rs.choose(action, failed, Pick("inspired"), state, Script(3))
        after = _apply(state, done)["entities"]
        assert done.success and (after["ann"]["inspired"], after["bob"]["inspired"]) == (0, 3)


def test_a_round_condition_on_a_foe_that_went_first_lasts_its_next_turn(rs):
    state = _state(rs, rituals=["Drowning curse"])
    state["fight"] = {"first": "foes", "foes": ["rat"]}
    done = _do(
        rs, state, "cast_ritual", Script(4, 15, 2, 1), ritual="Drowning curse", targets=["rat"]
    )
    assert done.success
    assert _apply(state, done)["entities"]["rat"]["effects"]["entangled"] == 3  # 2 + 1


def test_a_helper_who_carries_the_ritual_spends_a_cast(rs):
    state = _state(rs, rituals=["Cold fire"])
    bob = {**state["entities"]["ann"], "name": "Bob", "casts": {"day": 0, "left": 1}}
    state["entities"]["bob"] = bob
    state["scene"]["present"].append("bob")
    done = _do(
        rs,
        state,
        "cast_ritual",
        Script(4, 2, 15, 3),
        ritual="Cold fire",
        targets=["rat"],
        helper="bob",
    )
    after = _apply(state, done)
    assert done.success and after["entities"]["bob"]["casts"] == {"day": 0, "left": 0}
    with pytest.raises(IntentError, match="again today"):
        _do(rs, after, "cast_ritual", Dice(1), ritual="Cold fire", targets=["rat"], helper="bob")


def test_a_helper_with_no_casts_today_leaves_the_caster_alone(rs):
    state = _state(rs, rituals=["Cold fire"])
    bob = {**state["entities"]["ann"], "name": "Bob", "spirit": -3}
    state["entities"]["bob"] = bob
    state["scene"]["present"].append("bob")
    done = _do(
        rs,
        state,
        "cast_ritual",
        Script(4, 1, 2, 2),
        ritual="Cold fire",
        targets=["rat"],
        helper="bob",
    )
    after = _apply(state, done)
    assert not done.success and after["entities"]["bob"]["casts"] == {"day": 0, "left": 0}
    assert after["entities"]["ann"]["rituals_locked"] == {"Cold fire": DAY}


def test_a_helpers_new_day_is_kept_and_a_solo_caster_is_a_pc(rs):
    state = _state(rs, rituals=["Cold fire"])
    state["entities"]["bob"] = {**state["entities"]["ann"], "name": "Bob"}
    state["scene"]["present"].append("bob")
    done = _do(
        rs,
        state,
        "cast_ritual",
        Script(4, 2, 15, 3),
        ritual="Cold fire",
        targets=["rat"],
        helper="bob",
    )
    assert _apply(state, done)["entities"]["bob"]["casts"] == {"day": 0, "left": 3}
    from aigm.rulesets.d20_dr.sheet import Changes

    here, pcs = rs._magic_here({**state, "party": []}, "ann", Changes(state))
    assert pcs == ["ann"]


def test_a_power_roll_survives_a_failed_reroll(rs):
    state = _state(rs, rituals=["Cold fire"], luck=2)
    action = Action("cast_ritual", "ann", {"ritual": "Cold fire", "targets": ["rat"]})
    hit = rs.resolve(action, state, Script(4, 15, 3))
    missed = rs.choose(action, hit, Pick("luck", "reroll"), state, Script(9, 2))
    assert not missed.success
    again = rs.choose(action, missed, Pick("luck", "dr"), state, Script())
    assert again.success and _apply(state, again)["entities"]["rat"]["hp"] == 7  # still 3


def test_a_pc_save_against_magic_keeps_its_penalties(rs):
    from aigm.rulesets.d20_dr import casting
    from aigm.rulesets.d20_dr.magic import Effect
    from aigm.rulesets.d20_dr.sheet import Changes

    state = _state(rs, agility=0, effects={"entangled": 5})
    changes = Changes(state)
    grip = Effect("Grip", "harm", save=12, save_ability="agility")
    casting.apply(grip, rs.pack, changes, "rat", ["ann"], Script(12), ["ann"])
    assert not any("resists" in n for n in changes.notes)  # 12 misses DR 14


def test_a_long_cast_that_ends_after_dawn_locks_until_the_next(rs):
    state = _state(rs, rituals=["Sea legs"])
    state["clock"] = DAY - 5
    done = _do(rs, state, "cast_ritual", Script(1, 2, 2), ritual="Sea legs", time="minute")
    after = _apply(state, done)
    assert not done.success and after["entities"]["ann"]["rituals_locked"]["Sea legs"] == 2 * DAY


def test_a_round_condition_on_the_caster_lasts_their_next_turn(rs):
    state = _state(rs, rituals=["Drowning curse"])
    done = _do(
        rs, state, "cast_ritual", Script(4, 15, 2, 1), ritual="Drowning curse", targets=["ann"]
    )
    assert _apply(state, done)["entities"]["ann"]["effects"]["entangled"] == 3  # 2 + 1


def test_harmful_magic_gives_an_untouched_npc_hp_first(rs):
    state = _state(rs, rituals=["Cold fire"])
    state["entities"]["gull"] = {"kind": "character", "name": "Gull"}
    state["scene"]["present"].append("gull")
    done = _do(rs, state, "cast_ritual", Dice(1), ritual="Cold fire", targets=["gull"])
    gull = _apply(state, done)["entities"]["gull"]
    assert done.success and gull["max_hp"] == 4 and gull["hp"] == 0  # rolled, then hit
