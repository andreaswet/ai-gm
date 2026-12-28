"""Fights in the d20_dr ruleset (D-122, issue #482): crits, fumbles, armor, guns, foe
sheets, defence picks and luck."""

from __future__ import annotations

from pathlib import Path

import pytest
from aigm_d20_dr import D20DR, with_rules_pack

from aigm.dice import Dice, Roll
from aigm.ruleset import Action, Foe, Pick, Resolution, StateDelta

SAMPLE = Path(__file__).resolve().parents[3] / "playtests" / "rules" / "d20_dr-sample"


class Script(Dice):
    """Dice that show the given numbers in order, then fall back to seeded rolls."""

    def __init__(self, *values: int) -> None:
        super().__init__(0)
        self.values = list(values)

    def roll(
        self, count: int, sides: int, label: str = "", by: str | None = None
    ) -> tuple[int, ...]:
        if self.values:
            out = tuple(self.values.pop(0) for _ in range(count))
            assert all(1 <= v <= sides for v in out), (label, out, sides)
            self.log.append(Roll(label, sides, out))
            return out
        return super().roll(count, sides, label)


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _state(rs: D20DR, pc: dict | None = None, foe: dict | None = None) -> dict:
    hero = {"kind": "character", **rs.new_character({"name": "Hero"}), **(pc or {})}
    brute = {"kind": "character", "name": "Brute", **(foe or {})}
    return {"entities": {"pc": hero, "foe": brute}, "turn": 1}


FOE = {"hp": 20, "max_hp": 20, "armor": 2, "morale": None}


def _attack(rs, state, dice, **params):
    return rs.resolve(Action("attack", "pc", {"target": "foe", **params}), state, dice)


# --- attacks ----------------------------------------------------------------------------


def test_a_crit_doubles_damage_and_drops_the_targets_armor(rs):
    state = _state(rs, {"weapon": "Club"}, FOE)
    result = _attack(rs, state, Script(20, 3, 1))  # d20, club d4, armor d4
    assert result.player_attack.damage == 5  # 3 doubled, minus 1
    assert StateDelta("set", "foe", "armor", 1) in result.deltas


def test_a_fumble_breaks_the_weapon(rs):
    state = _state(rs, {"weapon": "Club"}, FOE)
    result = _attack(rs, state, Script(1))
    assert StateDelta("set", "pc", "weapon", None) in result.deltas
    assert StateDelta("set", "pc", "broken_weapons", ["Club"]) in result.deltas


def test_guns_need_loading_use_shot_and_ignore_armor(rs):
    state = _state(rs, {"weapon": "Hand cannon", "items": {"shot": 2}}, FOE)
    assert _attack(rs, state, Script()).summary == "Hero's Hand cannon is not loaded"
    state["entities"]["pc"]["loaded"] = ["Hand cannon"]
    result = _attack(rs, state, Script(15, 4, 4))  # d20, 2d4, no armor roll
    assert result.player_attack.damage == 8 and result.details["soak"] == 0
    assert StateDelta("set", "pc", "loaded", []) in result.deltas
    assert StateDelta("set", "pc", "items.shot", 1) in result.deltas


def test_reloading_takes_two_actions(rs):
    state = _state(rs, {"weapon": "Hand cannon", "items": {"shot": 2}})
    first = rs.resolve(Action("reload", "pc"), state, Dice(1))
    assert StateDelta("set", "pc", "reloading", {"Hand cannon": 1}) in first.deltas
    state["entities"]["pc"]["reloading"] = {"Hand cannon": 1}
    second = rs.resolve(Action("reload", "pc"), state, Dice(1))
    assert StateDelta("set", "pc", "loaded", ["Hand cannon"]) in second.deltas
    state["entities"]["pc"]["items"] = {}
    assert rs.resolve(Action("reload", "pc"), state, Dice(1)).success is False


def test_a_gun_fumble_rolls_the_misfire_table(rs):
    state = _state(rs, {"weapon": "Hand cannon", "loaded": ["Hand cannon"], "hp": 6}, FOE)
    result = _attack(rs, state, Script(1, 5, 2))  # fumble, misfire 5: backfire and jam
    assert StateDelta("set", "pc", "hp", 4) in result.deltas
    assert StateDelta("set", "pc", "weapon", None) in result.deltas


def test_a_scattergun_hits_harder_up_close(rs):
    state = _state(rs, {"weapon": "Scattergun", "loaded": ["Scattergun"]}, FOE)
    result = _attack(rs, state, Script(15, 9), close=True)
    assert result.player_attack.damage == 9


def test_the_targets_dr_to_hit_counts(rs):
    state = _state(rs, {"weapon": "Club"}, {**FOE, "dr_to_hit": 8})
    result = _attack(rs, state, Script(8, 1, 1))
    assert result.success and result.details["test"]["dr"] == 8


# --- foes -------------------------------------------------------------------------------


def test_a_foe_kind_gets_its_sheet_on_its_first_fight(rs):
    state = _state(rs)
    action = Action("freeform", "pc", foes=(Foe("foe", kind="sea-beast"),))
    result = rs.resolve_attacks(action, None, state, Dice(4))
    sets = {d.path: d.value for d in result.deltas if d.target == "foe"}
    assert sets["per_round"] == 2 and sets["dr_to_hit"] == 10 and sets["creature"] == "monster"
    assert 4 <= sets["max_hp"] <= 40
    assert len(result.details["attacks"]) == 2  # two attacks a round


def test_a_foe_with_a_gun_ignores_armor(rs):
    state = _state(rs, {"armor": 3, "agility": 0}, {"hp": 5, "max_hp": 5})
    state["entities"]["foe"]["attacks"] = [{"name": "Hand cannon", "damage": "2d4", "gun": True}]
    state["fight"] = {"first": "pcs", "round": 1}
    action = Action("freeform", "pc", foes=(Foe("foe"),))
    result = rs.resolve_attacks(action, None, state, Script(2, 3, 3))  # defence fails, 2d4
    (row,) = result.details["attacks"]
    assert row["damage"] == 6 and row["soak"] == 0


# --- defence ----------------------------------------------------------------------------


def _defend(rs, state, dice, resolution=None):
    state["fight"] = {"first": "pcs", "round": 1}
    action = Action("freeform", "pc", foes=(Foe("foe"),))
    return rs.resolve_attacks(action, resolution, state, dice)


def test_armor_makes_defence_harder_and_soaks(rs):
    state = _state(rs, {"armor_item": "Ring vest", "armor": 2, "hp": 10}, {**FOE, "damage": "d6"})
    result = _defend(rs, state, Script(13, 5, 3))  # 13 < 14: hit for 5, armor 3
    (row,) = result.details["attacks"]
    assert row["defence"]["dr"] == 14 and row["damage"] == 2


def test_a_defence_fumble_doubles_damage_and_drops_armor(rs):
    state = _state(rs, {"armor": 1, "hp": 10}, {**FOE, "damage": "d6"})
    result = _defend(rs, state, Script(1, 3, 1))
    (row,) = result.details["attacks"]
    assert row["damage"] == 5  # 6 - 1
    assert StateDelta("set", "pc", "armor", 0) in result.deltas


def test_a_defence_crit_gives_a_free_attack(rs):
    state = _state(rs, {"weapon": "Club"}, {**FOE, "armor": 0, "damage": "d6"})
    result = _defend(rs, state, Script(20, 15, 3))  # crit defence, free attack hits for 3
    assert StateDelta("set", "foe", "hp", 17) in result.deltas
    assert any("strikes back" in n for n in result.details["notes"])


def test_a_hat_soaks(rs):
    state = _state(rs, {"hat": "Iron cap", "hp": 10}, {**FOE, "damage": "d6"})
    (row,) = _defend(rs, state, Script(2, 4)).details["attacks"]
    assert row["damage"] == 3


def test_defence_choices_offer_luck_and_a_breakable_hat_only_for_a_hit(rs):
    state = _state(rs, {"hat": "Steel helm", "luck": 1, "hp": 10}, {**FOE, "damage": "d6"})
    state["fight"] = {"first": "pcs", "round": 1}
    action = Action("freeform", "pc", foes=(Foe("foe"),))
    offered = rs.defence_choices(action, Resolution(True, ""), state, Script(2))
    assert [c.id for c in offered] == ["defend:luck", "defend:hat"]
    assert rs.defence_choices(action, Resolution(True, ""), state, Script(19)) == []
    picked = Resolution(True, "", details={"picks": [{"choice": "defend:hat", "option": None}]})
    assert rs.defence_choices(action, picked, state, Script(2)) == []
    result = rs.resolve_attacks(action, picked, state, Script(2, 6))
    (row,) = result.details["attacks"]
    assert row["damage"] == 0
    assert StateDelta("set", "pc", "hat_broken", True) in result.deltas
    state["entities"]["foe"]["attacks"] = [
        {"name": "Lash", "damage": "d6", "on_hit": {"condition": "entangled"}}
    ]
    held = rs.resolve_attacks(action, picked, state, Script(2, 6))
    assert not any(d.path == "conditions" for d in held.deltas)  # the hat took it all


def test_luck_takes_d6_off_a_hit(rs):
    state = _state(rs, {"luck": 2, "hp": 10}, {**FOE, "damage": "d6"})
    picked = Resolution(True, "", details={"picks": [{"choice": "defend:luck", "option": None}]})
    result = _defend(rs, state, Script(2, 6, 4), picked)
    (row,) = result.details["attacks"]
    assert row["damage"] == 2
    assert StateDelta("set", "pc", "luck", 1) in result.deltas


# --- luck after the player's own roll ---------------------------------------------------


def test_luck_options_after_a_failed_test(rs):
    state = _state(rs, {"luck": 1})
    action = Action("test", "pc", {"ability": "agility", "difficulty": "usual"})
    result = rs.resolve(action, state, Script(9))
    (choice,) = rs.choices(action, result, state)
    assert [o for o, _ in choice.options] == ["reroll", "dr"]
    lowered = rs.choose(action, result, Pick("luck", "dr"), state, Script())
    assert lowered.success and lowered.details["test"]["d20"] == 9
    assert StateDelta("set", "pc", "luck", 0) in lowered.deltas
    assert rs.choices(action, lowered, state) == []  # the one point is spent
    state["entities"]["pc"]["luck"] = 0
    assert rs.choices(action, result, state) == []


def test_luck_rerolls_or_maxes_damage(rs):
    state = _state(rs, {"luck": 2, "weapon": "Club"}, {**FOE, "armor": 0})
    action = Action("attack", "pc", {"target": "foe"})
    hit = rs.resolve(action, state, Script(15, 1))
    options = [o for o, _ in rs.choices(action, hit, state)[0].options]
    assert options == ["reroll", "max"]
    maxed = rs.choose(action, hit, Pick("luck", "max"), state, Script())
    assert maxed.player_attack.damage == 4
    again = rs.choices(action, maxed, state)
    assert [o for o, _ in again[0].options] == ["reroll"]
    rerolled = rs.choose(action, maxed, Pick("luck", "reroll"), state, Script(3))
    assert not rerolled.success
    assert StateDelta("set", "pc", "luck", 0) in rerolled.deltas


def test_maxing_damage_keeps_the_armor_roll(rs):
    state = _state(rs, {"luck": 1, "weapon": "Club"}, {**FOE, "armor": 2})
    action = Action("attack", "pc", {"target": "foe"})
    hit = rs.resolve(action, state, Script(15, 2, 1))  # d20, club 2, armor d4 1
    assert hit.player_attack.damage == 1
    maxed = rs.choose(action, hit, Pick("luck", "max"), state, Script(4))
    assert maxed.player_attack.damage == 3  # club's 4, the same 1 off


def test_luck_keeps_what_the_foes_did_first(rs):
    state = _state(rs, {"luck": 2, "weapon": "Club"}, FOE)
    action = Action("attack", "pc", {"target": "foe"})
    mine = rs.resolve(action, state, Script(9))
    first = StateDelta("set", "pc", "hp", 3)
    combined = Resolution(
        mine.success,
        mine.summary,
        [first, *mine.deltas],
        {"attacks": [{"name": "Brute"}], **mine.details},
    )
    lowered = rs.choose(action, combined, Pick("luck", "dr"), state, Script(1))
    assert lowered.deltas[0] == first and lowered.details["attacks"] == [{"name": "Brute"}]
    again = rs.choose(action, lowered, Pick("luck", "reroll"), state, Script(2))
    assert again.deltas.count(first) == 1


def test_a_stun_given_after_the_foe_acted_still_costs_it_a_turn(rs):
    state = _state(rs, {"weapon": "Sleep darts"}, {**FOE, "armor": 0})
    state["fight"] = {"first": "foes", "round": 1, "foes": ["foe"]}
    result = _attack(rs, state, Script(15, 2, 5, 1))  # hit, d4 2, plain d20 5 fails, 1 round
    timed = next(d.value for d in result.deltas if d.path == "effects")
    assert timed == {"stunned": 2}  # the round ends at 1; it still skips round 2


def test_maxing_damage_keeps_the_on_hit_rolls(rs):
    state = _state(rs, {"luck": 1, "weapon": "Sleep darts"}, {**FOE, "armor": 0})
    action = Action("attack", "pc", {"target": "foe"})
    hit = rs.resolve(action, state, Script(15, 2, 5, 3))  # hit, d4 2, save 5 fails, 3 rounds
    maxed = rs.choose(action, hit, Pick("luck", "max"), state, Script(19, 1))
    assert next(d.value for d in maxed.deltas if d.path == "effects") == {"stunned": 3}


def test_maxing_damage_keeps_a_failed_rise(rs):
    state = _state(
        rs,
        {"luck": 1, "weapon": "Club"},
        {"hp": 2, "max_hp": 4, "armor": 0, "rise": {"chance": 2, "sides": 6, "hp": 2}},
    )
    action = Action("attack", "pc", {"target": "foe"})
    hit = rs.resolve(action, state, Script(15, 3, 6))  # hit for 3, rise roll 6: stays dead
    maxed = rs.choose(action, hit, Pick("luck", "max"), state, Script(1))
    assert StateDelta("set", "foe", "dead", True) in maxed.deltas


def test_luck_cancels_a_fumble(rs):
    state = _state(rs, {"luck": 1, "weapon": "Club"}, FOE)
    action = Action("attack", "pc", {"target": "foe"})
    fumbled = rs.resolve(action, state, Script(1))
    assert "fumble" in [o for o, _ in rs.choices(action, fumbled, state)[0].options]
    saved = rs.choose(action, fumbled, Pick("luck", "fumble"), state, Script())
    assert not any(d.path == "broken_weapons" for d in saved.deltas)


# --- conditions and special attacks -----------------------------------------------------


def test_a_dart_lets_a_creature_roll_or_be_stunned(rs):
    state = _state(rs, {"weapon": "Sleep darts"}, {**FOE, "armor": 0})
    result = _attack(rs, state, Script(15, 2, 5, 3))  # hit, d4 2, plain d20 5 fails, d6 3
    timed = next(d.value for d in result.deltas if d.path == "effects")
    assert timed == {"stunned": 3}
    state["entities"]["foe"]["effects"] = timed
    assert rs.cannot_act(Action("freeform", "foe"), state) == "Brute is stunned and can't act."
    state["fight"] = {"first": "pcs", "round": 1, "foes": ["foe"]}
    after = rs.resolve_attacks(Action("freeform", "pc", foes=(Foe("foe"),)), None, state, Dice(1))
    assert after.details.get("attacks", []) == []  # a stunned foe doesn't attack


def test_an_on_hit_test_uses_the_pcs_ability(rs):
    state = _state(rs, {"agility": 3, "hp": 9}, {"hp": 10, "max_hp": 10, "morale": None})
    state["entities"]["foe"]["attacks"] = [
        {
            "name": "Lash",
            "damage": "d4",
            "on_hit": {"ability": "agility", "dr": 12, "condition": "entangled"},
        }
    ]
    result = _defend(rs, state, Script(5, 2, 8))  # defence fails, d4 2, 8+3 < 12
    assert StateDelta("set", "pc", "conditions", ["entangled"]) in result.deltas
    state["entities"]["pc"]["conditions"] = ["entangled"]
    test = rs.resolve(Action("test", "pc", {"ability": "agility"}), state, Script(10))
    assert test.details["test"]["dr"] == 14  # entangled adds 2
    escaped = rs.resolve(Action("escape", "pc"), state, Script(12))
    assert escaped.success and StateDelta("set", "pc", "conditions", []) in escaped.deltas
    state["entities"]["pc"]["luck"] = 1
    stuck = rs.resolve(Action("escape", "pc"), state, Script(8))
    assert not stuck.success
    lowered = rs.choose(Action("escape", "pc"), stuck, Pick("luck", "dr"), state, Script())
    assert lowered.success  # 8 against DR 12 - 4


def test_an_on_hit_save_counts_the_pcs_penalties(rs):
    state = _state(rs, {"agility": 0, "hp": 9, "conditions": ["entangled"]})
    state["entities"]["foe"].update(
        hp=10,
        max_hp=10,
        morale=None,
        attacks=[{"name": "Lash", "damage": "d4", "on_hit": {"ability": "agility", "dr": 12}}],
    )
    state["entities"]["foe"]["attacks"][0]["on_hit"]["condition"] = "poisoned"
    result = _defend(rs, state, Script(2, 1, 12))  # hit, 1 damage, save 12 against DR 14
    assert not any("shrugs it off" in n for n in result.details.get("notes", []))


def test_terrifying_foes_make_the_party_test_as_the_fight_starts(rs):
    state = _state(rs)
    action = Action("freeform", "pc", foes=(Foe("foe", kind="weed-horror"),))
    result = rs.resolve_attacks(action, None, state, Script(5, 4, 2))  # HP, side, spirit 2
    assert any(d.path == "effects" and "panicked" in d.value for d in result.deltas)


def test_undead_may_rise_again(rs):
    state = _state(
        rs, {"weapon": "Club"}, {"hp": 2, "max_hp": 4, "rise": {"chance": 2, "sides": 6, "hp": 2}}
    )
    result = _attack(rs, state, Script(15, 2, 1))  # hit for 2, rise roll 1
    assert StateDelta("set", "foe", "hp", 2) in result.deltas
    assert any("rises again" in n for n in result.details["notes"])
    state["entities"]["foe"]["hp"] = 2
    overkill = _attack(rs, state, Script(15, 4, 1, 1))  # hit for 4 at 2 HP, rise roll 1
    assert not any(d.path == "dead" for d in overkill.deltas)


def test_an_area_attack_strikes_every_pc_present(rs):
    state = _state(rs, {"hp": 9})
    state["entities"]["mate"] = {"kind": "character", **rs.new_character({"name": "Mate"})}
    state["party"] = ["pc", "mate"]
    state["scene"] = {"present": ["pc", "mate", "foe"]}
    state["entities"]["foe"].update(
        hp=8, max_hp=8, attacks=[{"name": "Spray", "damage": "d4", "area": True}]
    )
    result = _defend(rs, state, Script(2, 3, 2, 3))
    rows = result.details["attacks"]
    assert len(rows) == 2 and rows[1]["target"] == "Mate"
    assert {a.target for a in result.foe_attacks} == {"Hero", "Mate"}


def test_an_area_attack_still_reaches_the_others_when_the_actor_is_down(rs):
    state = _state(rs, {"hp": 0, "out_until": 600})
    state["entities"]["mate"] = {"kind": "character", **rs.new_character({"name": "Mate"})}
    state["party"] = ["pc", "mate"]
    state["scene"] = {"present": ["pc", "mate", "foe"]}
    state["entities"]["foe"].update(
        hp=8, max_hp=8, attacks=[{"name": "Spray", "damage": "d4", "area": True}]
    )
    result = _defend(rs, state, Script(2, 3))
    assert [r["target"] for r in result.details["attacks"]] == ["Mate"]


def test_treatment_cures_a_timed_poison(rs):
    state = _state(rs, {"hp": 3, "items": {"bandages": 1}, "effects": {"poisoned": 600}})
    result = rs.resolve(Action("treat", "pc", {"target": "pc"}), state, Dice(1))
    assert StateDelta("set", "pc", "effects", {}) in result.deltas
    assert "ends poisoned" in result.summary


def test_poison_costs_hp_on_a_long_rest(rs):
    state = _state(
        rs,
        {"hp": 6, "max_hp": 8, "items": {"ration": 1}, "effects": {"poisoned": 99999}, "luck": 1},
    )
    result = rs.resolve(Action("rest", "pc", {"length": "long"}), state, Dice(1))
    assert "poisoned and loses" in result.summary
