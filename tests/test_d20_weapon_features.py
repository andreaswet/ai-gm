"""Weapon features, damage-roll boons and banes, and weapon materials (D-140, issue #596)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from aigm.dice import Dice, Roll
from aigm.ruleset import Action, Foe, IntentError, StateDelta
from aigm.rulesets.d20 import D20, _damage_roll, equipment, gear, lasting
from aigm.rulesets.d20 import fight as fights
from aigm.rulesets.d20.pack import load_rules_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
EXTRA = """
[weapons.Pick]
skill = "Blades"
damage = 8
types = ["pierce", "blunt"]
penetrating = ["pierce"]

[weapons.Kris]
skill = "Blades"
damage = 8
type = "slash"
wounding = true

[weapons.Maul]
skill = "Blades"
damage = 8
type = "blunt"
heavy = "FIN"

[weapons.Lash]
skill = "Blades"
damage = 6
type = "slash"
articulated = true
no_parry = true

[weapons.Net]
skill = "Blades"
harmless = true
entangling = true

[weapons.Rapier]
skill = "Blades"
damage = 8
type = "pierce"
bonus_from = ["FIN"]

[weapons.Roundel]
skill = "Brawling"
damage = 4
type = "blunt"
parry_dragon = 2
no_shot_parry = true

[weapons.Dusters]
skill = "Brawling"
damage = 6
type = "blunt"
unarmed = true
small = true

[weapons.Arbalest]
skill = "Slings"
damage = 8
type = "pierce"
range = 30
reload = true

[weapons.Rusty]
skill = "Blades"
damage = 8
type = "slash"
inferior = true
durability = 5

[weapon_materials.Stone]
weapons = ["Sword", "Rusty"]
price = 0.75
requires = 2
durability = -2
armor_plus = 1
supply = "rare"

[weapon_materials.Wooden]
weapons = ["Rusty"]
price = 0.5
half_durability = true
armor_times = 2
metal = false

[weapon_materials.Trollish]
weapons = ["Sword"]
price = 100
damage_boon = 1
supply = "unique"

[items.Rusty]
price = 100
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


def _state(rules: D20, weapon: str, **orc: object) -> dict:
    fight = fights.join(None, ["pc", "orc"], ["pc"], Dice(1))
    foe = {"kind": "character", "name": "Orc", "hp": 12, "max_hp": 12, "attack": 20, "damage": 4}
    pc = {"kind": "character", **rules.new_character({"name": "Wren"}), "weapon": weapon}
    return {
        "scene": {"location": None, "present": ["pc", "orc"], "summary": ""},
        "party": ["pc"],
        "fight": {**fight, "cards": {"pc": 1, "orc": 2}},
        "entities": {"pc": pc, "orc": {**foe, **orc}},
    }


def _apply(state: dict, deltas: list[StateDelta]) -> dict:
    for d in deltas:
        if d.target == "@fight":
            state["fight"] = d.value
        else:
            state["entities"][d.target][d.path] = d.value
    return state


def test_a_boon_on_damage_drops_the_lowest_die_and_a_bane_the_highest() -> None:
    assert _damage_roll((2, 8), 1, Scripted(2, 5, 8), "d") == 13
    assert _damage_roll((2, 8), -1, Scripted(2, 5, 8), "d") == 7
    assert _damage_roll((2, 8), 0, Scripted(2, 5), "d") == 7


def test_penetrating_halves_armor_for_its_type_and_has_a_bane_on_damage(rules: D20) -> None:
    pick, foe = rules.pack.weapons["Pick"], {"armor": "Plate"}  # Plate: 3
    assert rules._armor_against(foe, "pierce", pick, 0, 1) == 1
    assert rules._armor_against(foe, "blunt", pick, 0, 1) == 3
    dice = Dice(1)
    rules._weapon_damage({}, pick, dice, "Wren", False, False, "pierce")
    assert len(dice.log[0].results) == 2  # one d8 and the bane's extra die
    dice = Dice(1)
    rules._weapon_damage({}, pick, dice, "Wren", False, False, "blunt")
    assert len(dice.log[0].results) == 1


def test_materials_change_numbers_price_and_armor(rules: D20) -> None:
    pack = rules.pack
    sword, stone = pack.weapons["Sword"], pack.weapons["Stone Sword"]
    assert stone.requires == sword.requires + 2 and stone.armor_plus == 1
    assert pack.weapons["Stone Rusty"].durability == 3
    wooden = pack.weapons["Wooden Rusty"]
    assert (wooden.durability, wooden.armor_times, wooden.metal) == (3, 2, False)
    assert pack.weapons["Trollish Sword"].damage_boon == 1
    assert pack.items["Stone Rusty"].price == 75 and pack.items["Stone Rusty"].supply == "rare"
    assert pack.items["Wooden Rusty"].price == 50
    assert "Mastercrafted Stone Sword" in pack.weapons
    assert rules._armor_against({"armor": "Plate"}, "slash", stone, 0, 1) == 4
    assert rules._armor_against({}, "slash", stone, 0, 1) == 0  # no armor, nothing to add
    assert rules._armor_against({"armor": "Plate"}, "slash", wooden, 0, 1) == 6


def test_a_wounding_hit_bleeds_until_the_rounds_run_out_or_it_is_tended(rules: D20) -> None:
    state = _state(rules, "Kris")  # Blades 12: rolls 5, the d8 gives 8, d4 bonus 1
    result = rules.resolve(Action("attack", "pc", {"target": "orc"}), state, Scripted(5, 8, 1, 2))
    assert any(d.path == equipment.BLEEDING and d.value == 2 for d in result.deltas)
    state = _apply(state, result.deltas)
    hp = state["entities"]["orc"]["hp"]
    upkeep = rules.upkeep(state, Dice(1))
    assert upkeep is not None and "Orc bleeds for 1 damage" in upkeep.details["hazard_lines"]
    state = _apply(state, upkeep.deltas)
    assert state["entities"]["orc"]["hp"] == hp - 1 and state["entities"]["orc"]["bleeding"] == 1
    tend = rules.resolve(Action("save_life", "pc", {"target": "orc"}), state, Scripted(1, 1))
    assert tend.success and "tends the bleeding wound of Orc" in tend.summary
    assert StateDelta("set", "orc", equipment.BLEEDING, None) in tend.deltas


def test_armor_counts_double_against_a_wounding_weapon(rules: D20) -> None:
    assert rules._armor_against({"armor": "Plate"}, "slash", rules.pack.weapons["Kris"], 0, 1) == 6


def test_a_heavy_weapon_may_knock_down_and_slows_initiative(rules: D20) -> None:
    state = _state(rules, "Maul")  # hit 5, d8 6, d4 1; the orc rolls 20 to keep its feet
    result = rules.resolve(Action("attack", "pc", {"target": "orc"}), state, Scripted(5, 6, 1, 20))
    assert any(d.target == "@fight" and "orc" in d.value.get("prone", []) for d in result.deltas)
    assert rules._slow(state["entities"]["pc"])


def test_an_entangling_net_holds_without_harm(rules: D20) -> None:
    state = _state(rules, "Net")
    result = rules.resolve(Action("attack", "pc", {"target": "orc"}), state, Scripted(5, 1))
    assert result.details["attack"]["damage"] == 0
    (held,) = [d.value for d in result.deltas if d.path == lasting.LASTING]
    assert held[0]["effect"] == "hold" and held[0]["skill"] == "Evading"
    monster = _state(rules, "Net", creature="monster")
    hit = rules.resolve(Action("attack", "pc", {"target": "orc"}), monster, Scripted(5, 1))
    assert not any(d.path == lasting.LASTING for d in hit.deltas)


def test_a_parry_against_an_articulated_weapon_has_a_bane(rules: D20) -> None:
    lash = rules.pack.weapons["Lash"]
    assert rules._parry_banes("parry", lash) == ["articulated weapon"]
    assert rules._parry_banes("dodge", lash) == []


def test_a_buckler_has_a_wider_dragon_and_cannot_parry_shots(rules: D20) -> None:
    char = {**rules.new_character({"name": "Wren"}), "weapon": None, "shield": "Roundel"}
    roll = rules._defend("parry", char, "Wren", Scripted(2), rules.pack.weapons["Roundel"])
    assert roll is not None and roll.natural == 1  # a 2 counts as a dragon
    assert rules._ability_parries(char, {"shot": True}, []) == {}
    assert "Roundel" in rules._ability_parries(char, {}, [])


def test_bonus_from_another_attribute(rules: D20) -> None:
    char = rules.new_character({"name": "Wren"})  # MIG 11 gives d4, FIN 14 gives d4
    dice = Dice(1)
    rules._bonus(char, rules.pack.weapons["Rapier"], dice, "Wren")
    assert [r.sides for r in dice.log] == [4]
    both = replace(rules.pack.weapons["Rapier"], bonus_from=("MIG", "FIN"))
    dice = Dice(1)
    rules._bonus(char, both, dice, "Wren")
    assert len(dice.log) == 2


def test_a_reload_weapon_spends_the_next_action_reloading(rules: D20) -> None:
    state = _state(rules, "Arbalest")
    state["entities"]["pc"]["items"] = {"Quiver": 1}
    shot = rules.resolve(Action("attack", "pc", {"target": "orc"}), state, Dice(3))
    assert StateDelta("set", "pc", equipment.UNLOADED, ["Arbalest"]) in shot.deltas
    state["entities"]["pc"][equipment.UNLOADED] = ["Arbalest"]
    again = rules.resolve(Action("attack", "pc", {"target": "orc"}), state, Dice(3))
    assert "reloads the Arbalest" in again.summary
    assert again.deltas == [StateDelta("set", "pc", equipment.UNLOADED, None)]
    state["entities"]["pc"][equipment.UNLOADED] = None  # reloaded: shoots again
    third = rules.resolve(Action("attack", "pc", {"target": "orc"}), state, Dice(3))
    assert StateDelta("set", "pc", equipment.UNLOADED, ["Arbalest"]) in third.deltas


def test_a_foe_with_a_reload_weapon_reloads_between_shots(rules: D20) -> None:
    state = _state(rules, "Sword", skills={"Slings": 18})
    orc = state["entities"]["orc"]
    del orc["damage"], orc["attack"]
    orc.update(weapon="Arbalest", items={"Quiver": 1}, foe_kind="orc")
    state["fight"]["cards"] = {"orc": 1, "pc": 2}
    state["fight"] = fights.with_distance(state["fight"], "orc", 10)
    act = Action("test", "pc", {"skill": "Climbing"}, foes=(Foe("orc"),))
    shot = rules.resolve_attacks(act, None, state, Dice(2), phase="before")
    assert StateDelta("set", "orc", equipment.UNLOADED, ["Arbalest"]) in shot.deltas
    orc[equipment.UNLOADED] = ["Arbalest"]
    again = rules.resolve_attacks(act, None, state, Dice(2), phase="before")
    assert StateDelta("set", "orc", equipment.UNLOADED, None) in again.deltas
    assert not again.details.get("attacks")


def test_small_weapons_share_a_place_at_hand(rules: D20) -> None:
    char = {"weapon": None, "at_hand": ["Dusters", "Dusters"]}
    assert gear.count(rules, char) == 1
    assert gear.count(rules, {**char, "at_hand": ["Dusters", "Dusters", "Dusters"]}) == 2
    assert gear.count(rules, {**char, "at_hand": ["Sword", "Dusters"]}) == 2
    assert gear.count(rules, {"weapon": "Dusters", "at_hand": ["Dusters"]}) == 1


def test_an_inferior_weapon_sells_for_a_tenth(rules: D20) -> None:
    state = _state(rules, "Sword")
    state["fight"] = None
    state["entities"]["pc"]["items"] = {"Rusty": 1}
    state["entities"]["ash"] = {"kind": "character", "name": "Ash"}
    state["scene"]["present"].append("ash")
    sold = rules.resolve(Action("sell", "pc", {"item": "Rusty", "trader": "ash"}), state, Dice(1))
    assert sold.summary.endswith("for 1 mark")  # a tenth of 100, not half


@pytest.mark.parametrize(
    "bad",
    [
        '[weapons.Odd]\nskill = "Blades"\ndamage = 6\ntype = "slash"\npenetrating = ["pierce"]',
        '[weapons.Odd]\nskill = "Blades"\ndamage = 6\nheavy = "Blades"',
        '[weapons.Odd]\nskill = "Blades"\ndamage = 6\nbonus_from = ["WIT"]',
        '[weapons.Odd]\nskill = "Blades"\ndamage = 6\ndamage_boon = 2',
        '[weapon_materials.Odd]\nweapons = ["Nothing"]\nprice = 1',
        '[weapon_materials.Odd]\nweapons = ["Sword"]\nprice = 0',
    ],
)
def test_malformed_features_are_rejected(tmp_path: Path, bad: str) -> None:
    (tmp_path / "rules.toml").write_text((SAMPLE / "rules.toml").read_text() + "\n" + bad + "\n")
    with pytest.raises(ValueError):
        load_rules_pack(tmp_path)


def test_a_foes_wounding_weapon_makes_a_player_character_bleed(rules: D20) -> None:
    state = _state(rules, "Sword", skills={"Blades": 18})
    del state["entities"]["orc"]["damage"]
    state["entities"]["orc"]["weapon"] = "Kris"
    state["fight"]["cards"] = {"orc": 1, "pc": 2}
    act = Action("test", "pc", {"skill": "Climbing"}, foes=(Foe("orc"),))
    result = rules.resolve_attacks(act, None, state, Scripted(1, 8, 3), phase="before")
    assert any(d.target == "pc" and d.path == equipment.BLEEDING for d in result.deltas)


def test_a_critical_hit_counted_once_that_no_longer_harms_does_not_bleed(rules: D20) -> None:
    state = _state(rules, "Kris")
    state["entities"]["orc"]["armor"] = "Plate"
    act = Action("attack", "pc", {"target": "orc"})
    result = rules.resolve(act, state, Scripted(1, 4, 4, 1, 3))
    assert any(d.path == equipment.BLEEDING for d in result.deltas)
    single = rules._single(rules.pack.weapons["Kris"], result, state)
    assert single.details["attack"]["damage"] == 0
    assert not any(d.path == equipment.BLEEDING for d in single.deltas)


def test_bleeding_at_zero_hp_counts_before_the_death_roll(rules: D20) -> None:
    state = _state(rules, "Sword")
    state["fight"] = None
    state["entities"]["orc"]["dead"] = True
    pc = state["entities"]["pc"]
    pc.update(hp=0, bleeding=2, death={"ok": 0, "fail": 1, "fresh": False})
    upkeep = rules.upkeep(state, Scripted(1))
    assert upkeep is not None
    deaths = [d.value for d in upkeep.deltas if d.target == "pc" and d.path == "death"]
    assert deaths[-1]["fail"] == 2


def test_a_two_shot_ability_refuses_a_weapon_that_reloads(rules: D20) -> None:
    state = _state(rules, "Arbalest", skills={"Slings": 14})
    pc = state["entities"]["pc"]
    pc.update(items={"Quiver": 1}, abilities=["Two stones"], wp=10)
    act = Action("attack", "pc", {"target": "orc", "abilities": ["Two stones"]})
    with pytest.raises(IntentError, match="reloading"):
        rules.resolve(act, state, Dice(1))


def test_a_second_small_weapon_fits_when_it_shares_a_place(rules: D20) -> None:
    char = {"weapon": None, "at_hand": ["Dusters", "Sword", "Sword"]}
    assert gear._hands_free(rules, char, "Dusters")
    assert not gear._hands_free(rules, char, "Rapier")
    full = {"weapon": None, "at_hand": ["Sword", "Sword", "Sword"]}
    assert not gear._hands_free(rules, full, "Sword")  # a pickup adds one, it isn't a draw


def test_saving_a_downed_life_also_stanches_the_bleeding(rules: D20) -> None:
    state = _state(rules, "Sword")
    state["fight"] = None
    state["entities"]["orc"]["dead"] = True
    state["entities"]["ash"] = {
        **state["entities"]["pc"],
        "name": "Ash",
        "hp": 0,
        "bleeding": 3,
        "death": {"ok": 0, "fail": 0, "fresh": False},
    }
    state["party"].append("ash")
    state["scene"]["present"].append("ash")
    tend = rules.resolve(Action("save_life", "pc", {"target": "ash"}), state, Scripted(1, 1, 1))
    assert tend.success
    assert StateDelta("set", "ash", equipment.BLEEDING, None) in tend.deltas


def test_a_counterattack_follows_the_weapons_damage_rules(rules: D20) -> None:
    net = rules.pack.weapons["Net"]
    assert rules._counter({"name": "Wren"}, {"name": "Orc"}, Dice(1), "Wren", net) == 0
    pick = rules.pack.weapons["Pick"]  # penetrating against pierce: a bane on damage
    dice = Scripted(6, 2, 1)
    rules._counter({"name": "Wren"}, {"name": "Orc"}, dice, "Wren", pick)
    assert dice.log[0].label == "Wren counterattack" and len(dice.log[0].results) == 2


def test_ignoring_armor_on_a_critical_hit_can_open_a_wound(rules: D20) -> None:
    from aigm.ruleset import Pick as Picked

    piercing_kris = replace(rules.pack.weapons["Kris"], piercing=True)
    rules.pack.weapons["Kris"], old = piercing_kris, rules.pack.weapons["Kris"]
    try:
        state = _state(rules, "Kris")
        state["entities"]["orc"]["armor"] = "Plate"
        act = Action("attack", "pc", {"target": "orc"})
        hit = rules.resolve(act, state, Scripted(1, 2, 2, 1))
        assert not any(d.path == equipment.BLEEDING for d in hit.deltas)
        done = rules._crit(act, hit, Picked("crit_armor", None), state, Scripted(3))
        assert done.details["attack"]["damage"] > 0
        assert any(d.path == equipment.BLEEDING for d in done.deltas)
    finally:
        rules.pack.weapons["Kris"] = old


def test_a_free_blow_with_a_wounding_weapon_bleeds(rules: D20) -> None:
    from aigm.rulesets.d20 import _Changes

    state = _state(rules, "Sword")
    orc = state["entities"]["orc"]
    del orc["damage"]
    orc.update(weapon="Kris", foe_kind="orc")
    changes = _Changes(state)
    rules._free_blow(changes, state, state["fight"], "orc", "pc", Scripted(1, 8, 3), [], {})
    assert any(d.target == "pc" and d.path == equipment.BLEEDING for d in changes.deltas)


def test_the_panel_offers_to_stanch_a_bleeding_friend(rules: D20) -> None:
    state = _state(rules, "Sword")
    state["entities"]["pc"]["bleeding"] = 2
    buttons = {b.id: b for b in rules._death_buttons("pc", state)}
    assert buttons["save_life"].enabled and ("pc", "Wren") in buttons["save_life"].options


def test_a_monster_weapon_row_follows_the_weapons_rules(rules: D20) -> None:
    from aigm.rulesets.d20 import monsters
    from aigm.rulesets.d20.pack import MonsterAttack

    row = MonsterAttack("It swings its sword.", weapon=True)
    stone = {"weapon": "Stone Sword"}
    damage, _ = monsters.blow(rules, row, stone, {"armor": "Plate"}, Scripted(5), "Ogre", False)
    assert damage == 1  # 5 less plate 3 and the stone's 1
    dice = Scripted(2, 6)
    monsters.blow(rules, row, {"weapon": "Trollish Sword"}, {}, dice, "Ogre", False)
    assert len(dice.log[0].results) == 2  # a boon: one more die, the lowest dropped


def test_a_foes_parry_counter_with_a_wounding_weapon_bleeds(rules: D20) -> None:
    from aigm.rulesets.d20 import _Changes

    state = _state(rules, "Sword")
    changes = _Changes(state)
    kris = rules.pack.weapons["Kris"]
    rules._counter_effects(changes, state["fight"], "orc", "pc", kris, 4, Scripted(2), [])
    assert any(d.target == "pc" and d.path == equipment.BLEEDING for d in changes.deltas)


def test_a_rage_with_an_unloaded_reload_weapon_spends_it_reloading(rules: D20) -> None:
    from aigm.rulesets.d20 import fear

    state = _state(rules, "Arbalest")
    state["entities"]["pc"].update(items={"Quiver": 1}, unloaded=["Arbalest"])
    result = fear._rage(rules, state, "pc", "orc", Dice(1), npc=False, defer_damage=False)
    assert result.success and "reloads the Arbalest in a rage" in result.summary
    assert StateDelta("set", "pc", equipment.UNLOADED, None) in result.deltas


def test_a_fall_or_a_miss_in_the_dark_spends_the_rage(rules: D20) -> None:
    from aigm.rulesets.d20 import fear

    state = _state(rules, "Sword")
    state["fight"].update(ground={"is": "rough", "reason": "scree"}, distance={"orc": 8})
    fell = fear._rage(rules, state, "pc", "orc", Scripted(19), npc=False, defer_damage=False)
    assert not fell.success and "falls on the rough ground" in fell.summary
    fight = next(d.value for d in fell.deltas if d.target == "@fight")
    assert fight["prone"] == ["pc"] and fight["pcs"] == ["pc"]
    assert not any(d.target == "orc" for d in fell.deltas)

    state = _state(rules, "Sword")
    state["entities"]["pc"]["blind_until"] = 99
    missed = fear._rage(rules, state, "pc", "orc", Scripted(19), npc=False, defer_damage=False)
    assert not missed.success and "swings at nothing" in missed.summary and not missed.deltas


def test_an_armed_monster_row_carries_its_weapons_hit_effects(rules: D20) -> None:
    state = _state(rules, "Sword", skills={"Blades": 18})
    state["entities"]["pc"].update(hp=30, max_hp=30)
    state["entities"]["orc"] = {
        "kind": "character", "name": "Ogre", "foe_kind": "thorn-ogre", "creature": "monster",
        "weapon": "Kris", "hp": 24, "max_hp": 24,
    }  # fmt: skip
    state["fight"]["cards"] = {"orc": 1, "pc": 2}
    act = Action("test", "pc", {"skill": "Climbing"}, foes=(Foe("orc"),))
    result = rules.resolve_attacks(act, None, state, Dice(1), phase="before")
    assert "axe down" in result.details["attacks"][0]["move"]  # the weapon row
    assert any(d.target == "pc" and d.path == equipment.BLEEDING for d in result.deltas)


def test_an_armed_monster_rows_free_blow_carries_its_weapons_hit_effects(rules: D20) -> None:
    from aigm.rulesets.d20 import _Changes

    state = _state(rules, "Sword")
    state["entities"]["pc"].update(hp=30, max_hp=30)
    state["entities"]["orc"] = {
        "kind": "character", "name": "Ogre", "foe_kind": "thorn-ogre", "creature": "monster",
        "weapon": "Kris", "hp": 24, "max_hp": 24,
    }  # fmt: skip
    changes, details = _Changes(state), {}
    rules._free_blow(changes, state, state["fight"], "orc", "pc", Scripted(2), [], details)
    assert any(d.target == "pc" and d.path == equipment.BLEEDING for d in changes.deltas)
