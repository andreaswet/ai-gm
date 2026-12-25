"""Falling and water run by code (issue #364, D-095)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from aigm.core import GameState
from aigm.core.delta import apply_delta
from aigm.dice import Dice, Roll
from aigm.ruleset import JSON, Action, IntentError, Resolution, RulesPackError
from aigm.rulesets.d20 import D20, STRETCH, _Changes
from aigm.rulesets.d20 import fight as fights
from aigm.rulesets.d20.pack import load_rules_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
PACK = load_rules_pack(SAMPLE)
RULES = D20(PACK)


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


def _state(fight: bool = False, **pc: object) -> JSON:
    """Wren (Evading 8, Swimming 8, GRT 13, 13 HP, leather) and a foe."""
    entities = {
        "pc": {"kind": "character", **RULES.new_character({"name": "Wren"}), **pc},
        "foe": {
            "kind": "character",
            "name": "Cutpurse",
            "hp": 7,
            "max_hp": 7,
            "foe_kind": "cutpurse",
            "skills": {"Blades": 11},
            "weapon": "Club",
        },
    }
    state = {"scene": {"present": list(entities)}, "party": ["pc"], "entities": entities}
    if fight:
        state["fight"] = fights.join(None, ["pc", "foe"], ["pc"], Dice(1))
    return GameState.from_json(state).to_json()


def _apply(state: JSON, result: Resolution | None) -> JSON:
    game = GameState.from_json(state)
    for delta in result.deltas if result else []:
        game = apply_delta(game, delta)
    return game.to_json()


def _call(state: JSON, kind: str, *dice: int, **params: object) -> tuple[JSON, Resolution]:
    params = {"targets": ["pc"], "reason": "the ledge gives way", **params}
    result = RULES.resolve(Action(kind, "pc", params), state, Scripted(*dice))
    return _apply(state, result), result


def test_a_short_fall_does_nothing() -> None:
    state, result = _call(_state(), "fall", meters=2)
    assert state["entities"]["pc"]["hp"] == 13 and "Wren lands unhurt" in result.summary


@pytest.mark.parametrize(("skill", "dice", "hp"), [(20, (4, 5, 6), 13 - 15), (3, (4, 5), 13 - 9)])
def test_fall_dice_per_step_halved_on_a_success_and_armor_ignored(
    skill: int, dice: tuple[int, ...], hp: int
) -> None:
    state, result = _call(_state(), "fall", skill, *dice, meters=10)  # 3 dice, or 2 halved
    assert state["entities"]["pc"]["hp"] == max(0, hp)
    if hp <= 0:
        assert state["entities"]["pc"]["death"] is not None
        assert "drops to 0 HP" in RULES.narration_brief(result)


def test_water_halves_movement_bars_shots_and_gives_melee_a_bane() -> None:
    state, _ = _call(_state(fight=True), "water", where="in")
    assert RULES._movement(state["entities"]["pc"]) == PACK.movement // 2
    attack = Action("attack", "pc", {"target": "foe"})
    dice = Scripted(5, 6)
    result = RULES.resolve(attack, state, dice)
    assert ["Bane", "fighting in water"] in result.details["slip"]
    state["entities"]["pc"]["weapon"] = "Sling"
    with pytest.raises(IntentError, match="in the water"):
        RULES.resolve(attack, state, Dice(1))
    state, _ = _call(state, "water", where="out")
    assert state["entities"]["pc"].get("in_water") is None


def test_heavy_armor_rolls_each_turn_with_a_bane_and_breath_then_drowning() -> None:
    state, _ = _call(_state(armor="Plate"), "water", where="in")
    state = _apply(state, RULES.upkeep(state, Scripted()))  # not the turn they went in
    dice = Scripted(3, 12)
    state = _apply(state, RULES.upkeep(state, dice))
    assert len(dice.log[0].results) == 2  # a bane from the plate
    assert state["entities"]["pc"]["in_water"]["under"] is True
    state = _apply(state, RULES.upkeep(state, Scripted(5)))  # holds their breath
    assert state["entities"]["pc"]["hp"] == 13
    result = RULES.upkeep(state, Scripted(18, 3))
    state = _apply(state, result)
    assert state["entities"]["pc"]["hp"] == 10
    assert "Wren is drowning." in RULES.narration_brief(result)
    state = _apply(state, RULES.upkeep(state, Scripted(4)))  # no new breath roll
    assert state["entities"]["pc"]["hp"] == 6


def test_someone_who_never_fought_can_drown() -> None:
    state = _state()
    wet = {"under": True, "drowning": True, "fresh": False}
    state["entities"]["maid"] = {"kind": "character", "name": "Elsa", "in_water": wet}
    state = _apply(state, RULES.upkeep(state, Scripted(3)))
    maid = state["entities"]["maid"]
    assert (maid["hp"], maid["max_hp"]) == (6, 9)  # the sample pack's ordinary attribute


def test_at_0_hp_while_drowning_only_failed_death_rolls_count() -> None:
    wet = {"under": True, "drowning": True, "fresh": False}
    state = _state(hp=0, death={"ok": 0, "fail": 0, "fresh": False}, in_water=wet)
    state = _apply(state, RULES.upkeep(state, Scripted(2, 1)))  # drowning first, then a success
    assert state["entities"]["pc"]["death"]["ok"] == 0
    state = _apply(state, RULES.upkeep(state, Scripted(2, 19)))
    assert state["entities"]["pc"]["death"]["fail"] >= 2


def test_a_swim_roll_each_stretch_afloat() -> None:
    state, _ = _call(_state(), "water", where="in")
    changes = _Changes(state)
    details = RULES._elapse(state, changes, 2 * STRETCH, Scripted(3, 19), "pc")
    assert details["hazard_lines"] == ["Wren tires and goes under"]
    assert changes["pc"]["in_water"]["under"] is True


def test_bad_water_data_is_rejected(tmp_path: Path) -> None:
    text = (SAMPLE / "rules.toml").read_text()
    (tmp_path / "rules.toml").write_text(text.replace('heavy = ["Plate"]', 'heavy = ["Tin"]'))
    with pytest.raises(RulesPackError, match="heavy"):
        load_rules_pack(tmp_path)


def test_no_fall_or_water_action_without_the_tables() -> None:
    bare = D20(replace(PACK, falling=None, water=None))
    kinds = {s["properties"]["kind"]["const"] for s in bare.action_schema()["oneOf"]}
    assert not {"fall", "water"} & kinds


def test_a_fall_ability_spends_wp_to_take_dice_off() -> None:
    state = _state(abilities=["Soft landing"])
    state, result = _call(state, "fall", 20, 4, meters=7)  # 2 dice, 2 WP
    pc = state["entities"]["pc"]
    assert (pc["hp"], pc["wp"]) == (13, 7)
    assert ["Wren", "Soft landing: 2 WP, 2 fewer dice"] in result.details["slip"]


def test_a_water_ability_keeps_full_speed_and_a_boon_afloat() -> None:
    state, _ = _call(_state(abilities=["Reed swimmer"], armor="Plate"), "water", where="in")
    assert RULES._movement(state["entities"]["pc"]) == PACK.movement
    state = _apply(state, RULES.upkeep(state, Scripted()))
    dice = Scripted(3, 12)
    RULES.upkeep(state, dice)
    assert len(dice.log[0].results) == 1  # the boon cancels the plate's bane
