"""Melee mishaps with real effects, foes' mishaps, and leaving one foe for another (#177)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import FIGHT_TARGET
from aigm.dice import Dice, Roll
from aigm.ruleset import Action, IntentError, RollPreview
from aigm.rulesets.d20 import D20
from aigm.rulesets.d20 import fight as fights
from aigm.rulesets.d20.pack import Mishap

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
BASE = registry.load("d20", SAMPLE)
assert isinstance(BASE, D20)


def _rules(effect: str) -> D20:
    return D20(replace(BASE.pack, mishaps=(Mishap(f"mishap {effect}", effect),)))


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


def _state(rules: D20, **orc: object) -> dict:
    fight = fights.join(None, ["pc", "orc"], ["pc"], Dice(1))
    foe = {"kind": "character", "name": "Orc", "hp": 12, "max_hp": 12, "attack": 20, "damage": 4}
    return {
        "scene": {"location": None, "present": ["pc", "orc"], "summary": ""},
        "fight": fight,
        "entities": {
            "pc": {"kind": "character", **rules.new_character({"name": "Wren"})},
            "orc": {**foe, **orc},
        },
    }


def _after(state: dict, result) -> dict:
    entities = {k: dict(v) for k, v in state["entities"].items()}
    fight = state["fight"]
    for d in result.deltas:
        if d.target.startswith("@") and d.target != FIGHT_TARGET:
            continue
        if d.target == FIGHT_TARGET:
            fight = d.value
        else:
            entities[d.target][d.path] = d.value
    return {**state, "entities": entities, "fight": fight}


def _strike(rules: D20, state: dict, dice: Dice):
    return rules.resolve(Action("attack", "pc", {"target": "orc"}), state, dice)


def test_mishap_free_attack_hits_the_attacker_without_a_defence() -> None:
    rules = _rules("free_attack")
    state = _state(rules)
    # Wren rolls 20, draws the mishap; the orc rolls 5 against 20 and does 4, less Leather 1.
    result = _strike(rules, state, Scripted(20, 1, 5, 4))
    assert result.details["mishap_blow"] == {
        "attacker": "orc",
        "name": "Orc",
        "hit": True,
        "damage": 3,
        "max": 13,
    }
    assert _after(state, result)["entities"]["pc"]["hp"] == 13 - 3
    brief = rules.narration_brief(result)
    assert "Orc gets a free attack that can't be parried or dodged: hit" in brief


def test_a_stuck_weapon_takes_a_strength_roll_to_pull_free() -> None:
    rules = _rules("stuck")
    state = _state(rules)
    after = _after(state, _strike(rules, state, Scripted(20, 1)))
    pc = after["entities"]["pc"]
    assert pc["weapon"] is None and pc["dropped_weapon"] == "Sword" and pc["weapon_stuck"]
    buttons = {b.id: b for b in rules.panel("pc", after).buttons}
    assert buttons["pick_up"].label == "Pull weapon free" and buttons["pick_up"].enabled
    assert rules.roll_preview("pc", "pick_up", None, after) == RollPreview(("MIG 11",))  # D-165
    failed = rules.resolve(Action("pick_up", "pc"), after, Scripted(18))  # MIG 11
    assert not failed.success and failed.deltas == []
    freed = rules.resolve(Action("pick_up", "pc"), after, Scripted(3))
    assert freed.success and _after(after, freed)["entities"]["pc"]["weapon"] == "Sword"
    assert _after(after, freed)["entities"]["pc"]["weapon_stuck"] is False


def test_a_tossed_weapon_lies_d3_plus_3_m_away_and_fetching_it_uses_movement() -> None:
    rules = _rules("tossed")
    state = _state(rules)
    result = _strike(rules, state, Scripted(20, 1, 2))
    after = _after(state, result)
    assert after["entities"]["pc"]["weapon_away"] == 5
    assert "The weapon lands 5 m away" in rules.narration_brief(result)
    fetched = rules.resolve(Action("pick_up", "pc"), after, Dice(1))
    assert fetched.details["closed"] == 5
    assert _after(after, fetched)["entities"]["pc"]["weapon_away"] is None
    after["fight"] = {**after["fight"], "turn": {"pc": "pc", "moved": 7, "action": False}}
    after["fight"]["turn"].update(dash=False, free=[])
    with pytest.raises(IntentError, match="5 m away"):
        rules.resolve(Action("pick_up", "pc"), after, Dice(1))
    buttons = {b.id: b for b in rules.panel("pc", after).buttons}
    assert not buttons["pick_up"].enabled and "5 m away" in buttons["pick_up"].reason


def test_hitting_yourself_does_the_weapon_dice_without_the_bonus() -> None:
    rules = _rules("self_hit")
    state = _state(rules)
    result = _strike(rules, state, Scripted(20, 1, 6))  # d8 shows 6, less Leather 1
    assert result.details["self_hit"]["damage"] == 5
    assert _after(state, result)["entities"]["pc"]["hp"] == 13 - 5
    assert "Wren hits themselves" in rules.narration_brief(result)


def test_bare_hands_never_draw_a_weapon_mishap() -> None:
    rules = D20(
        replace(BASE.pack, mishaps=(Mishap("stuck", "stuck"), Mishap("hit self", "self_hit")))
    )
    state = _state(rules)
    state["entities"]["pc"]["weapon"] = None
    result = _strike(rules, state, Scripted(20, 1, 2))
    assert result.details["mishap"] == "hit self"


def test_a_foe_draws_a_mishap_on_a_natural_20() -> None:
    rules = _rules("dropped")
    state = _state(rules)
    sheet = {"foe_kind": "reeve", "weapon": "Spear", "skills": {"Blades": 14}}
    state["entities"]["orc"] = {**state["entities"]["orc"], **sheet}
    del state["entities"]["orc"]["attack"], state["entities"]["orc"]["damage"]
    hold = rules.press("pc", "hold", None, state)
    result = rules.resolve_attacks(hold, None, state, Scripted(20, 1))
    (row,) = result.details["attacks"]
    assert row["mishap"] == "mishap dropped" and not row["hit"]
    orc = _after(state, result)["entities"]["orc"]
    assert orc["weapon"] is None and orc["dropped_weapon"] == "Spear"
    assert "Orc rolls a natural 20, a mishap: mishap dropped" in rules.narration_brief(result)


def test_moving_toward_another_foe_leaves_the_first_one_behind() -> None:
    rules = BASE
    state = _state(rules)
    state["scene"]["present"].append("imp")
    state["entities"]["imp"] = {**state["entities"]["orc"], "name": "Imp"}
    state["fight"] = fights.join(None, ["pc", "orc", "imp"], ["pc"], Dice(1))
    state["fight"] = fights.with_distance(state["fight"], "imp", 8)
    action = Action("move", "pc", {"toward": "imp"})
    won = rules.resolve(action, state, Scripted(1))
    fight = _after(state, won)["fight"]
    assert won.success and fights.distance(fight, "imp") == 0
    assert fights.distance(fight, "orc") == 8 and won.details["free"] == []
    lost = rules.resolve(action, state, Scripted(20, 5, 2))
    assert not lost.success and lost.details["free"][0]["name"] == "Orc"
    # Circling: a short step that stays within the orc's reach needs no roll.
    state["fight"] = fights.with_distance(state["fight"], "imp", 2)
    near = rules.resolve(action, state, Scripted(20))
    assert near.success and "free" in near.details and near.details["free"] == []


def test_the_same_seed_gives_the_same_mishap() -> None:
    rules = _rules("free_attack")
    first, second = (_strike(rules, _state(rules), Dice(n)) for n in (5, 5))
    assert first == second


def test_foes_only_hit_back_who_they_are_fighting() -> None:
    rules = _rules("free_attack")
    state = _state(rules)
    hold = rules.press("pc", "hold", None, state)
    sheet = {"foe_kind": "reeve", "weapon": "Spear", "skills": {"Blades": 14}}
    state["entities"]["orc"] = {**state["entities"]["orc"], **sheet}
    # The orc rolls 20: Wren gets a free strike (rolls 5 against 12, d8 4, d4 3 less 0).
    result = rules.resolve_attacks(hold, None, state, Scripted(20, 1, 5, 4, 3))
    (row,) = result.details["attacks"]
    assert row["mishap_blow"]["name"] == "Wren" and row["mishap_blow"]["hit"]
    assert _after(state, result)["entities"]["orc"]["hp"] < 12
