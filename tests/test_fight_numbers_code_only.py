"""Only the rules write fight numbers: a model's ``create`` of a sheet entry is refused, on an
existing character and inside a new one (issue #315, golden rules 1, 4 and 7)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm import registry
from aigm.core import DeltaError, GameState
from aigm.dice import Dice
from aigm.pipeline.apply import _apply_checked
from aigm.ruleset import Action, Foe, StateDelta
from aigm.rulesets.d20 import D20

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
D6 = registry.load("simple_d6")
assert isinstance(RS, D20)

D20_ENTRIES = {
    "hp": 1,
    "max_hp": 1,
    "wp": 1,
    "max_wp": 1,
    "attack": 1,
    "damage": 1,
    "damage_bonus": 12,
    "weapon": "Sword",
    "armor": "Plate",
    "helmet": "Visor",
    "shield": "Club",
    "danger": "weak",
    "creature": "monster",
    "MIG": 18,
    "skills": {"Blades": 16},
    "skills.Blades": 16,
    "conditions": ["worn"],
    "knocked_out": True,
}


def _world() -> GameState:
    player = {"kind": "character", "name": "Wren"}  # a bare sheet: nothing to overwrite
    return GameState.from_json(
        {
            "scene": {"location": None, "present": ["player", "olla"], "summary": ""},
            "entities": {"player": player, "olla": {"kind": "character", "name": "Olla"}},
        }
    )


@pytest.mark.parametrize("path", sorted(D20_ENTRIES))
def test_d20_refuses_a_create_of_a_fight_number_on_an_existing_character(path: str) -> None:
    delta = StateDelta("create", "player", path, D20_ENTRIES[path])
    with pytest.raises(DeltaError):
        _apply_checked(RS, _world(), delta)


@pytest.mark.parametrize("path", sorted(p for p in D20_ENTRIES if "." not in p))
def test_d20_refuses_a_new_character_that_brings_a_fight_number(path: str) -> None:
    value = {"kind": "character", "name": "Brann", path: D20_ENTRIES[path]}
    with pytest.raises(DeltaError, match=path):
        _apply_checked(RS, _world(), StateDelta("create", "brann", "", value))


def test_the_rules_still_set_fight_numbers() -> None:
    world = _apply_checked(RS, _world(), StateDelta("set", "olla", "hp", 4))
    assert world.entities["olla"].attrs["hp"] == 4
    world = _apply_checked(RS, world, StateDelta("set", "olla", "knocked_out", True))
    assert world.entities["olla"].attrs["knocked_out"] is True


def test_a_person_the_extractor_made_gets_the_foe_sheet_for_their_kind() -> None:
    world = _apply_checked(
        RS, _world(), StateDelta("create", "brann", "", {"kind": "character", "name": "Brann"})
    )
    state = world.to_json()
    state["scene"]["present"].append("brann")
    state["entities"]["player"].update(RS.new_character({"name": "Wren"}))
    result = RS.resolve_attacks(
        Action("freeform", "player", foes=(Foe("brann", kind="cutpurse"),)), None, state, Dice(1)
    )
    sheet = {d.path: d.value for d in result.deltas if d.target == "brann" and d.op == "set"}
    assert sheet["foe_kind"] == "cutpurse" and sheet["max_hp"] == 7


@pytest.mark.parametrize("path", ["hp", "max_hp", "attack", "danger", "body"])
def test_simple_d6_refuses_a_create_of_a_fight_number(path: str) -> None:
    value = "weak" if path == "danger" else 1
    with pytest.raises(DeltaError):
        _apply_checked(D6, _world(), StateDelta("create", "player", path, value))
    new = {"kind": "character", "name": "Brann", path: value}
    with pytest.raises(DeltaError):
        _apply_checked(D6, _world(), StateDelta("create", "brann", "", new))
