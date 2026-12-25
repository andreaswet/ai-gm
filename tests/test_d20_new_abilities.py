"""Heroic abilities from the expanded weapon and armor rules, built from code-known effects
(D-140, issue #599). The names here are made up; the pack names the real ones."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm.dice import Dice, Roll
from aigm.ruleset import Action, Foe, IntentError, Resolution, StateDelta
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

[abilities."Iron skin"]
effect = "defence_boon"
when = "armored"
amount = 3
wp = 2

[abilities."Elbows"]
effect = "free_unarmed"
when = "armored"
amount = 3
wp = 3

[abilities."Riposte"]
effect = "riposte"
skills = ["Blades"]
wp = 3

[abilities."Bash back"]
effect = "shield_bash"
wp = 3

[abilities."Trip"]
effect = "hook_topple"
when = "melee"
wp = 2

[abilities."Dance"]
effect = "fence_step"
when = "melee"
wp = 1

[abilities."Stone after stone"]
effect = "quick_shot"
skills = ["Slings"]
wp = 3

[abilities."Knife storm"]
effect = "multi_throw"
wp = 3

[abilities."Trample"]
effect = "ram"
dice = [2, 6]
wp = 3

[abilities."Spurs"]
effect = "spur"
wp = 2

[abilities."Hold the line"]
effect = "warden"
wp = 3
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
ALL += ["Deadeye", "Old soldier", "Orders", "Master", "Iron skin", "Elbows", "Riposte"]
ALL += ["Bash back", "Trip", "Dance", "Stone after stone", "Knife storm", "Trample", "Spurs"]
ALL += ["Hold the line"]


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


def test_heavy_armor_gives_a_parry_boon(rules: D20) -> None:
    light = _state(rules, armor="Leather")["entities"]["pc"]
    heavy = _state(rules, armor="Plate")["entities"]["pc"]

    def names(c: dict) -> list[list[str]]:
        combos = abilities.defence_combos(
            rules.pack.abilities, c, "parry", False, rules._body_armor(c)
        )
        return [[a.name for a in combo] for combo in combos]

    assert ["Iron skin"] in names(heavy) and ["Iron skin"] not in names(light)


def test_an_armored_blow_keeps_the_action_and_has_a_bane(rules: D20) -> None:
    state = _state(rules, weapon=None, armor="Plate")
    result = _attack(rules, state, Dice(1), "Elbows")
    assert "Elbows" in result.details["banes"] and result.details["free_ability"]
    with pytest.raises(IntentError, match="armor of at least"):
        _attack(rules, _state(rules, weapon=None), Dice(1), "Elbows")


def _parried(rules: D20, pick: str, dice: Dice, option: str | None = None, **pc: object):
    state = _state(rules, weapon="Sword", **pc)
    state["fight"]["cards"] = {"orc": 1, "pc": 2}
    act = Action("test", "pc", {"skill": "Climbing"}, foes=(Foe("orc"),))
    picks = {"picks": [{"choice": pick, "option": option, "phase": "before"}]}
    return rules.resolve_attacks(act, Resolution(True, "", [], picks), state, dice, phase="before")


def test_a_riposte_strikes_back_after_a_parry_that_holds(rules: D20) -> None:
    # Orc hits on 3, Wren parries on 2, ripostes on 3, sword 5 and bonus 1.
    result = _parried(rules, "parry+Riposte", Scripted(3, 2, 3, 5, 1))
    assert any(d.target == "orc" and d.path == "hp" and d.value < 30 for d in result.deltas)
    assert any(d.target == "pc" and d.path == "wp" and d.value == 17 for d in result.deltas)


def test_a_riposte_costs_nothing_when_the_parry_fails(rules: D20) -> None:
    result = _parried(rules, "parry+Riposte", Scripted(3, 20, 2))
    assert not any(d.target == "pc" and d.path == "wp" for d in result.deltas)


def test_a_shield_bash_follows_a_shield_parry(rules: D20) -> None:
    result = _parried(rules, "parry+Bash back", Scripted(3, 2, 3, 5, 1), "Sword", shield="Buckler")
    assert not any(d.target == "orc" and d.path == "hp" for d in result.deltas)
    dice = Scripted(3, 2, 3, 4, 1)
    result = _parried(rules, "parry+Bash back", dice, "Buckler", shield="Buckler")
    assert any(d.target == "orc" and d.path == "hp" and d.value < 30 for d in result.deltas)


def test_a_hooking_blow_may_topple_even_when_dodged(rules: D20) -> None:
    state = _state(rules, weapon="Sword")
    params = {"target": "orc", "abilities": ["Trip"]}
    act = DefendedAttack("attack", "pc", params, defence="dodge")
    result = rules.resolve(act, state, Scripted(5, 3, 20))
    assert result.details.get("defended")
    falls = [d for d in result.deltas if d.target == "@fight"]
    assert falls and fights.is_prone(falls[-1].value, "orc")


def test_a_fencing_hit_moves_both(rules: D20) -> None:
    state = _state(rules, weapon="Sword")
    result = _attack(rules, state, Scripted(5, 3, 1), "Dance", step=2)
    moved = [d for d in result.deltas if d.target == "@fight"]
    assert moved and fights.distance(moved[-1].value, "orc", "pc") == 2


def test_two_quick_shots_the_second_with_a_bane(rules: D20) -> None:
    state = _state(rules, weapon="Sling", items={"Stones": 5})
    result = _attack(rules, state, Dice(4), "Stone after stone")
    assert result.details["variant"] == "Stone after stone"
    assert ["Bane", "Stone after stone"] in result.details["slip"]


def test_three_quick_throws_each_with_a_bane(rules: D20) -> None:
    state = _state(rules, weapon="Javelin", at_hand=["Javelin", "Javelin"])
    result = _attack(rules, state, Dice(4), "Knife storm", throws=3)
    assert result.details["slip"].count(["Bane", "Knife storm"]) == 3
    with pytest.raises(IntentError, match="more throwing weapons"):
        _attack(rules, _state(rules, weapon="Javelin"), Dice(4), "Knife storm", throws=2)


def test_a_ram_needs_a_run_on_a_trained_mount(rules: D20) -> None:
    state = _state(rules, weapon="Sword", riding="War pony")
    with pytest.raises(IntentError, match="ride at least"):
        _attack(rules, state, Dice(1), "Trample")
    state["fight"]["turn"] = {"pc": "pc", "moved": 12, "action": False, "dash": False, "free": []}
    result = _attack(rules, state, Dice(3), "Trample")
    assert result.details["free_ability"] and result.details["variant"] == "Trample"


def test_no_attack_ability_works_outside_a_fight(rules: D20) -> None:
    for name in ("Trample", "Double cut"):
        state = {**_state(rules, weapon="Sword", riding="War pony"), "fight": None}
        state["entities"]["pc"]["abilities"] = [name]
        with pytest.raises(IntentError):
            _attack(rules, state, Dice(1), name, also="orc")
        del state["fight"]  # as a state without one is written
        with pytest.raises(IntentError):
            _attack(rules, state, Dice(1), name, also="orc")


def test_spurs_give_the_mount_another_run(rules: D20) -> None:
    state = _state(rules, riding="War pony")
    result = rules.resolve(Action("ability", "pc", {"name": "Spurs"}), state, Dice(1))
    assert result.details["spurred"] == 16


def test_a_guard_strikes_the_foe_that_comes_in(rules: D20) -> None:
    state = _state(rules, weapon="Hookblade", **{abilities.WARDING: "Hold the line"})
    state["fight"]["cards"] = {"orc": 1, "pc": 2}
    state["fight"] = fights.with_distance(state["fight"], "orc", 6)
    act = Action("test", "pc", {"skill": "Climbing"}, foes=(Foe("orc"),))
    result = rules.resolve_attacks(act, None, state, Scripted(1, 5, 5), phase="before")
    assert any(d.target == "orc" and d.path == "hp" and d.value < 30 for d in result.deltas)
    assert StateDelta("set", "pc", abilities.WARDING, None) in result.deltas


def _turns(rules: D20, state: dict, *acts: Action) -> list[str]:
    """Each action in turn, the fight's turn kept as play would; what each did."""
    from aigm.rulesets.d20 import _applied, _Changes

    out = []
    state["fight"]["turn"] = {"pc": "pc", "moved": 0, "action": False, "dash": False, "free": []}
    for act in acts:
        try:
            result = rules.resolve(act, state, Dice(7))
        except IntentError as e:
            out.append(str(e))
            continue
        state = _applied(state, result.deltas)
        turn = rules._turn_after(state["fight"], act, result, _Changes(state))
        state["fight"] = {**state["fight"], "turn": turn}
        out.append("ok")
    return out


def test_an_armored_parry_boon_works_with_a_sword(rules: D20) -> None:
    result = _parried(rules, "parry+Iron skin", Scripted(3, 2, 2, 4), "Sword", armor="Plate")
    attack = result.details["attacks"][0]
    assert attack["defence"] == "parry" and attack["defended"]


def test_free_blows_and_spurs_work_once_a_turn(rules: D20) -> None:
    spur = Action("ability", "pc", {"name": "Spurs"})
    out = _turns(rules, _state(rules, riding="War pony"), spur, spur)
    assert out[0] == "ok" and "only once a turn" in out[1]
    elbows = Action("attack", "pc", {"target": "orc", "abilities": ["Elbows"]})
    out = _turns(rules, _state(rules, weapon=None, armor="Plate"), elbows, elbows)
    assert out[0] == "ok" and "only once a turn" in out[1]


def test_later_throws_stop_when_the_foe_is_down(rules: D20) -> None:
    state = _state(rules, weapon="Javelin", at_hand=["Javelin", "Javelin"])
    state["entities"]["orc"]["hp"] = 1
    result = _attack(rules, state, Scripted(1, 6, 6, 6, 6, 6, 6, 6), "Knife storm", throws=2)
    assert result.summary.count("hits Orc") == 1
    state = _state(rules, weapon="Sling", items={"Stones": 5})
    state["entities"]["orc"]["hp"] = 1
    result = _attack(rules, state, Scripted(1, 6, 6, 6, 6, 6, 6, 6), "Stone after stone")
    assert result.summary.count("hits Orc") == 1


def test_mastery_works_with_quick_throws(rules: D20) -> None:
    state = _state(rules, weapon="Javelin", at_hand=["Javelin", "Javelin"])
    _attack(rules, state, Dice(4), "Knife storm", "Master", throws=2, feature="wounding")


def test_a_blow_that_cant_be_parried_isnt(rules: D20) -> None:
    state = _state(rules, weapon="Sword")
    state["entities"]["orc"]["weapon"] = "Sword"
    state["entities"]["orc"].pop("attack")
    params = {"target": "orc", "abilities": ["Master"], "feature": "no_parry"}
    act = DefendedAttack("attack", "pc", params, defence="parry:Sword")
    assert rules.resolve(act, state, Scripted(5, 3, 3, 3)).details.get("reaction") is None


def test_a_guard_and_an_order_end_with_the_fight(rules: D20) -> None:
    from aigm.rulesets.d20 import _Changes, _fight_marks_end

    state = _state(rules, weapon="Hookblade")
    state["entities"]["pc"][abilities.WARDING] = "Hold the line"
    state["entities"]["pc"][abilities.ORDERED] = "Orders"
    changes = _Changes(state)
    _fight_marks_end(changes, state["fight"])
    assert {(d.path, d.value) for d in changes.deltas} == {
        (abilities.WARDING, None),
        (abilities.ORDERED, None),
    }


def test_a_mastered_feature_lasts_into_the_critical_pick(rules: D20) -> None:
    state = _state(rules, weapon="Sword")
    result = _attack(rules, state, Scripted(1, 3, 3, 3, 3), "Master", feature="piercing")
    act = Action("attack", "pc", {"target": "orc", "abilities": ["Master"], "feature": "piercing"})
    pierce = [c for c in rules.choices(act, result, state) if c.id == "crit_armor"]
    assert pierce and pierce[0].enabled


def test_a_free_blow_may_follow_the_action(rules: D20) -> None:
    state = _state(rules, weapon=None, armor="Plate")
    state["fight"]["turn"] = {"pc": "pc", "moved": 0, "action": True, "dash": False, "free": []}
    elbows = Action("attack", "pc", {"target": "orc", "abilities": ["Elbows"]})
    assert rules.cannot_act(elbows, state) is None
    punch = Action("attack", "pc", {"target": "orc"})
    assert "already used" in (rules.cannot_act(punch, state) or "")


def test_a_daze_waits_for_a_roll(rules: D20) -> None:
    state = _state(rules, weapon="Sword")
    state["entities"]["pc"][abilities.DAZED] = "Gut punch"
    state["fight"] = fights.with_distance(state["fight"], "orc", 6)
    moved = rules.resolve(Action("move", "pc", {"meters": 2, "toward": "orc"}), state, Dice(1))
    assert not any(d.path == abilities.DAZED for d in moved.deltas)


def test_armor_free_damage_stays_on_a_critical_recount(rules: D20) -> None:
    state = _state(rules, weapon="Sword")
    result = _attack(rules, state, Scripted(1, 3, 3, 3, 3), "Crusher")
    through = result.details.get("through", 0)
    weapon = rules._struck_with(state["entities"]["pc"], result.details)
    single = rules._single(weapon, result, state)
    assert through and single.details["attack"]["damage"] >= through


def test_a_second_shot_at_a_downed_foe_is_refused_with_a_reason(rules: D20) -> None:
    # Issue #622: the second arrow was dropped without a word.
    state = _state(rules, weapon="Sling", items={"Stones": 5})
    state["entities"]["imp"] = {**state["entities"]["orc"], "name": "Imp", "hp": 0}
    state["scene"]["present"].append("imp")
    with pytest.raises(IntentError, match="Imp can't be the second target"):
        _attack(rules, state, Dice(4), "Stone after stone", also="imp")
