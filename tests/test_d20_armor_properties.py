"""Armor made with a property: reinforced, mastercrafted, spiky, decorated (D-140, #595)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from aigm.dice import Dice
from aigm.ruleset import JSON, Action, Foe, IntentError
from aigm.rulesets.d20 import D20, roll_under
from aigm.rulesets.d20 import fight as fights
from aigm.rulesets.d20.pack import load_rules_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
PROPERTIES = """
[armor_properties.Reinforced]
effect = "reinforced"
price = 5
armor = 1
helmets = false

[armor_properties.Mastercrafted]
effect = "remove_bane"
price = 10

[armor_properties.Spiky]
effect = "spiky"
price = 5
die = 4
helmets = false

[armor_properties.Decorated]
effect = "decorated"
price = 5
attribute = "PRE"
"""


def _rules(tmp_path: Path, extra: str = PROPERTIES) -> D20:
    (tmp_path / "rules.toml").write_text((SAMPLE / "rules.toml").read_text() + extra)
    return D20(load_rules_pack(tmp_path))


def _state(rules: D20, **gear: object) -> JSON:
    return {
        "scene": {"present": ["player", "foe"]},
        "entities": {
            "player": {
                **rules.new_character({"name": "Wren"}),
                "kind": "character",
                "weapon": None,
                **gear,
            },
            "foe": {
                "kind": "character",
                "name": "Rook",
                "creature": "monster",
                "hp": 30,
                "max_hp": 30,
                "attack": 1,
                "damage": 4,
            },
        },
    }


def test_each_property_makes_a_priced_piece(tmp_path: Path) -> None:
    pack = _rules(tmp_path).pack
    plate = pack.armor["Plate"]
    reinforced = pack.armor["Reinforced Plate"]
    assert (reinforced.value, reinforced.slow) == (plate.value + 1, True)
    assert pack.armor["Mastercrafted Plate (Sneaking)"].bane == ()
    assert pack.helmets["Mastercrafted Visor (Noticing)"].bane == ("Slings",)
    assert "Mastercrafted Leather" not in pack.armor  # no bane to remove
    assert pack.armor["Spiky Leather"].unarmed_die == 4
    assert pack.helmets["Decorated Visor"].boon == "PRE"
    assert "Reinforced Visor" not in pack.helmets and "Spiky Visor" not in pack.helmets
    assert pack.items["Reinforced Plate"].price == 5 * pack.items["Plate"].price
    assert pack.items["Mastercrafted Plate (Sneaking)"].price == 10 * pack.items["Plate"].price


def test_reinforced_armor_draws_two_cards_and_keeps_the_worse() -> None:
    fight = {"fighters": ["a", "b"], "cards": {"a": 1, "b": 2}, "groups": {}}
    for seed in range(5):
        after = fights.slow_cards(fight, ["a"], Dice(seed))
        assert after["cards"]["a"] >= 3 and after["cards"]["b"] == 2
    extra = {**fight, "cards": {"a": 1, "b": 2}, "more": {"a": [3]}}
    after = fights.slow_cards(extra, ["a"], Dice(2))
    assert after["cards"]["a"] == 3 and after["more"]["a"][0] > 3  # kept in order
    shared = {**fight, "groups": {"a": "goblins"}}
    assert fights.slow_cards(shared, ["a"], Dice(1))["cards"]["a"] == 1


def test_a_fight_deals_the_slow_card_to_a_reinforced_wearer(tmp_path: Path) -> None:
    rules = _rules(tmp_path)
    labels = []
    for armor in ("Plate", "Reinforced Plate"):
        dice = Dice(3)
        state = _state(rules, armor=armor)
        attack = Action("test", "player", {"skill": "Climbing"}, foes=(Foe("foe"),))
        rules.resolve_attacks(attack, None, state, dice, phase="before")
        labels.append([r.label for r in dice.log])
    assert "initiative bane" not in labels[0] and "initiative bane" in labels[1]


def test_spiky_armor_adds_a_die_to_unarmed_hits(tmp_path: Path) -> None:
    rules = _rules(tmp_path)
    fists = rules.pack.weapons[rules.pack.unarmed or ""]
    plain, spiky = Dice(4), Dice(4)
    rules._weapon_damage({"armor": "Leather"}, fists, plain, "Wren", False, False)
    rules._weapon_damage({"armor": "Spiky Leather"}, fists, spiky, "Wren", False, False)
    assert len(spiky.log) == len(plain.log) + 1
    assert spiky.log[-1].label == "Wren Spiky Leather"


def test_decorated_gives_a_boon_once_a_session_on_its_attribute(tmp_path: Path) -> None:
    rules = _rules(tmp_path)
    schema = rules.action_schema()
    assert "finery" in str(schema)
    state = _state(rules, helmet="Decorated Visor")
    plead = Action("test", "player", {"skill": "Pleading", "finery": True})
    result = rules.resolve(plead, state, Dice(2))
    assert "Decorated Visor" in result.details["boons"]
    (session,) = [d.value for d in result.deltas if d.path == "session"]
    assert session["finery"] is True and "finery_used" not in str(result.deltas)
    state["entities"]["player"]["session"] = session
    with pytest.raises(IntentError, match="already given its boon this session"):
        rules.resolve(plead, state, Dice(2))
    state["entities"]["player"]["session"] = {"n": session["n"] + 1, "since": 9}
    assert "Decorated Visor" in rules.resolve(plead, state, Dice(2)).details["boons"]
    climb = Action("test", "player", {"skill": "Climbing", "finery": True})
    with pytest.raises(IntentError, match="wears nothing that gives a boon on Climbing"):
        rules.resolve(climb, _state(rules, helmet="Decorated Visor"), Dice(2))


@pytest.mark.parametrize(
    "bad",
    [
        'effect = "glowing"\nprice = 2',
        'effect = "reinforced"\nprice = 2',
        'effect = "spiky"\nprice = 2\ndie = 4\narmor = 1',
        'effect = "decorated"\nprice = 2\nattribute = "Pleading"',
        'effect = "remove_bane"\nprice = 0',
    ],
)
def test_malformed_properties_are_rejected(tmp_path: Path, bad: str) -> None:
    with pytest.raises(ValueError):
        _rules(tmp_path, f"\n[armor_properties.Odd]\n{bad}\n")


def test_a_new_place_keeps_the_decorated_mark(tmp_path: Path) -> None:
    rules = _rules(tmp_path)
    state = _state(rules, helmet="Decorated Visor", visited=["old-place"])
    state["scene"]["location"] = "new-place"
    plead = Action("test", "player", {"skill": "Pleading", "finery": True})
    result = rules.resolve(plead, state, Dice(2))
    last = [d.value for d in result.deltas if d.path == "session"][-1]
    assert last["finery"] is True and last["new_place"] is True


def test_spikes_add_to_an_unarmed_blow_an_ability_changed(tmp_path: Path) -> None:
    rules = _rules(tmp_path)
    fists = rules.pack.weapons[rules.pack.unarmed or ""]
    stone = replace(fists, damage=(2, 6))
    dice = Dice(4)
    rules._weapon_damage({"armor": "Spiky Leather"}, stone, dice, "Wren", False, False, bare=True)
    assert dice.log[-1].label == "Wren Spiky Leather"


def test_spikes_add_to_an_npc_unarmed_hit(tmp_path: Path) -> None:
    rules = _rules(tmp_path)
    foe = {"name": "Brute", "armor": "Spiky Leather", "attributes": {"MIG": 10}}
    roll = roll_under(10, [], [], Dice(2), "Brute attack")
    dice = Dice(4)
    rules._foe_damage(foe, {"name": "Wren"}, roll, dice, "Brute", raw=True)
    assert dice.log[-1].label == "Brute Spiky Leather"
