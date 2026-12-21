"""Food, cold and sleep on the game clock (issue #365, D-096)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm.core import GameState
from aigm.core.delta import apply_delta
from aigm.dice import Dice, Roll
from aigm.ruleset import JSON, Action, Resolution, RulesPackError
from aigm.rulesets.d20 import D20, DAY, SHIFT, STRETCH, _Changes, needs
from aigm.rulesets.d20.pack import load_rules_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RULES = D20(load_rules_pack(SAMPLE))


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


def _state(clock: int = 0, **pc: object) -> JSON:
    """Wren alone (13 HP, 9 WP, Tracking 10, leather), not yet fed."""
    sheet = {"kind": "character", **RULES.new_character({"name": "Wren"})}
    sheet.update({"slept": {"at": 99 * DAY}, **pc})  # sleep is tested on its own
    innkeeper = {"kind": "character", "name": "Innkeeper", "hp": 8}
    return GameState.from_json(
        {
            "clock": clock,
            "scene": {"present": ["pc", "inn"]},
            "entities": {"pc": sheet, "inn": innkeeper},
        }
    ).to_json()


def _apply(state: JSON, result: Resolution | None) -> JSON:
    game = GameState.from_json(state)
    for delta in result.deltas if result else []:
        game = apply_delta(game, delta)
    return game.to_json()


def _pass(state: JSON, rounds: int, *dice: int) -> tuple[JSON, list[str]]:
    changes = _Changes(state)
    details = RULES._elapse(state, changes, rounds, Scripted(*dice), "pc")
    return _apply(state, Resolution(True, "", changes.deltas)), details.get("hazard_lines", [])


def test_a_ration_is_eaten_each_new_day() -> None:
    state, lines = _pass(_state(items={"Trail ration": 2}), DAY)
    assert state["entities"]["pc"]["items"] == {"Trail ration": 1} and lines == []
    assert state["entities"]["pc"]["fed"] == DAY - 1  # eaten for the day just ended
    assert "fed" not in state["entities"]["inn"]  # only the party eats by these rules


def test_without_food_hunger_hurts_daily_and_kills_a_day_after_0_hp() -> None:
    state, lines = _pass(_state(), DAY)
    pc = state["entities"]["pc"]
    assert lines == ["Wren has no food and goes hungry"]
    assert pc["hp"] == 11 and pc["famished"] == {"since": DAY}
    state["entities"]["pc"]["hp"] = 2
    state, _ = _pass(state, DAY)
    assert state["entities"]["pc"]["famished"]["dies"] == 3 * DAY
    assert state["entities"]["pc"].get("death") is None  # no death rolls
    state, lines = _pass(state, DAY)
    assert state["entities"]["pc"]["dead"] is True and lines == ["Wren dies of hunger"]


def test_famished_heal_nothing_and_eat_food_as_soon_as_they_have_it() -> None:
    state, _ = _pass(_state(), DAY)
    rest = {"unit": "stretch", "interrupted": False, "reason": "quiet"}
    rested = RULES.resolve(Action("rest", "pc", rest), state, Dice(1))
    assert all(d.path not in ("hp", "wp") for d in rested.deltas)
    state["entities"]["pc"]["items"] = {"Trail ration": 1}
    result = RULES.upkeep(state, Dice(1))
    state = _apply(state, result)
    assert state["entities"]["pc"].get("famished") is None
    assert "Wren eats a Trail ration and is no longer famished." in RULES.narration_brief(result)


def test_a_death_partway_through_a_skip_is_timed_when_it_happened() -> None:
    # issue #802: died at day 2, not at the skip's start (day 1) or its end (day 4)
    state = _state(clock=DAY, hp=0, famished={"since": DAY, "dies": 2 * DAY})
    after, lines = _pass(state, 3 * DAY)
    pc = after["entities"]["pc"]
    assert pc["dead"] is True and pc["died_at"] == 2 * DAY
    assert lines == ["Wren dies of hunger"]  # once, and nothing after death


def test_dying_again_keeps_the_first_time_of_death() -> None:
    changes = _Changes({**_state(dead=True, died_at=5), "clock": 9})
    changes.set("pc", "dead", True)
    changes.kill("pc", 7)
    assert changes["pc"]["died_at"] == 5


def _upkeep(items: dict[str, int], *dice: int) -> tuple[JSON, str, Dice]:
    state = _state(clock=DAY, items=items, famished={"since": DAY})
    rolled = Scripted(*dice)
    result = RULES.upkeep(state, rolled)
    brief = RULES.narration_brief(result) if result else ""
    return _apply(state, result)["entities"]["pc"], brief, rolled


def test_a_famished_hero_eats_by_the_daily_meal_rules_at_once() -> None:
    # issue #803: cooked first, two raw plants make a meal, raw meat risks disease
    pc, brief, _ = _upkeep({"Raw meat": 1, "Trail ration": 1})
    assert pc["items"] == {"Raw meat": 1} and pc.get("famished") is None
    assert "Wren eats a Trail ration and is no longer famished." in brief
    pc, brief, _ = _upkeep({"Marsh greens": 1})
    assert pc["items"] == {"Marsh greens": 1} and pc["famished"] == {"since": DAY}
    pc, brief, _ = _upkeep({"Marsh greens": 2})
    assert not pc.get("items") and pc.get("famished") is None
    assert "Wren eats two Marsh greens raw" in brief and "no longer famished" in brief
    pc, brief, rolled = _upkeep({"Raw meat": 1}, 20, 1)  # loses the open roll
    assert not pc.get("items") and pc.get("famished") is None and pc["sick"]["ill"] is False
    assert "caught it" in brief and "no longer famished" in brief
    assert any("resists" in roll.label for roll in rolled.log)  # seeded and logged


def test_a_famished_hero_who_eats_at_dawn_is_no_longer_famished() -> None:
    # issue #801: the daily meal ends hunger and its death deadline, so rest heals again
    famished = {"since": DAY, "dies": 3 * DAY}
    state, lines = _pass(_state(clock=DAY, items={"Trail ration": 1}, famished=famished), DAY)
    pc = state["entities"]["pc"]
    assert "items" not in pc or pc["items"] == {}
    assert pc["fed"] == 2 * DAY - 1 and pc.get("famished") is None
    assert needs.no_healing(pc) == ()
    state["entities"]["pc"]["hp"] = 5
    rest = {"unit": "stretch", "interrupted": False, "reason": "quiet"}
    rested = RULES.resolve(Action("rest", "pc", rest), state, Dice(1))
    assert any(d.path == "hp" for d in rested.deltas)


def test_a_famished_hero_without_enough_food_stays_famished_at_dawn() -> None:
    famished = {"since": DAY}
    state, lines = _pass(_state(clock=DAY, items={"Marsh greens": 1}, famished=famished), DAY)
    pc = state["entities"]["pc"]
    assert pc["items"] == {"Marsh greens": 1} and pc["famished"] == {"since": DAY}
    assert lines == ["Wren has no food and goes hungry"]


def test_a_bought_meal_feeds_for_the_day() -> None:
    state = _state(coins={"penny": 10})
    params = {"item": "Hot stew", "trader": "inn"}
    state = _apply(state, RULES.resolve(Action("buy", "pc", params), state, Dice(1)))
    assert state["entities"]["pc"]["fed"] == 0
    state, lines = _pass(state, DAY)
    assert lines == [] and "famished" not in state["entities"]["pc"]


def _cold(state: JSON, exposed: bool, **more: object) -> JSON:
    params = {"targets": ["pc"], "exposed": exposed, "reason": "a frozen pass", **more}
    return _apply(state, RULES.resolve(Action("cold", "pc", params), state, Dice(1)))


@pytest.mark.parametrize(
    ("items", "dice", "count"),
    [
        ({}, (3, 4), 2),
        ({"Wool blanket": 1}, (3,), 1),
        ({"Wool blanket": 1, "Fur cloak": 1}, (3, 4), 2),
    ],
)
def test_cold_rolls_each_shift_with_blanket_and_fur(
    items: dict, dice: tuple[int, ...], count: int
) -> None:
    state = _cold(_state(items={"Trail ration": 9, **items}), True)
    roller = Scripted(*dice)
    changes = _Changes(state)
    RULES._elapse(state, changes, SHIFT, roller, "pc")
    assert len(roller.log[0].results) == count


def test_cold_failure_costs_hp_and_wp_stops_healing_and_warmth_ends_it() -> None:
    state = _cold(_state(items={"Trail ration": 9}), True, extreme=True)
    assert state["entities"]["pc"]["cold"]["every"] == STRETCH
    state, lines = _pass(state, STRETCH, 19, 20, 3, 2)
    pc = state["entities"]["pc"]
    assert lines == ["Wren suffers from the cold"] and (pc["hp"], pc["wp"]) == (10, 7)
    rest = {"unit": "stretch", "interrupted": False, "reason": "huddled"}
    assert "gains" not in RULES.resolve(Action("rest", "pc", rest), state, Dice(1)).summary
    state["entities"]["pc"]["hp"] = 0
    state, lines = _pass(state, STRETCH)
    assert lines == ["Wren freezes to death"]
    warm = _cold(_state(), True)
    assert _cold(warm, False)["entities"]["pc"].get("cold") is None


def test_shifts_awake_stop_healing_drain_wp_and_end_in_collapse() -> None:
    state, lines = _pass(_state(items={"Trail ration": 9}, slept={"at": 0}), 3 * SHIFT)
    assert lines == []
    state, lines = _pass(state, SHIFT, 4)
    pc = state["entities"]["pc"]
    assert lines == ["Wren is worn out from lack of sleep"] and pc["wp"] == 5
    assert pc["slept"]["tired"] is True
    state, lines = _pass(state, SHIFT, 4)
    state, lines = _pass(state, SHIFT, 4)
    assert lines == ["Wren collapses and sleeps where they fall"]
    assert state["entities"]["pc"]["asleep"]["deep"] is True
    state, lines = _pass(state, SHIFT)
    assert state["entities"]["pc"]["slept"] == {"at": 7 * SHIFT}
    assert "Wren wakes up" in lines


def test_a_shift_rest_is_sleep_only_without_armor() -> None:
    rest = {
        "unit": "shift",
        "safe": True,
        "safety_reason": "a locked room",
        "interrupted": False,
        "reason": "quiet",
    }
    state = _state(clock=SHIFT, slept={"at": 0}, items={"Trail ration": 9})
    armored = RULES.resolve(Action("rest", "pc", rest), state, Dice(1))
    assert "can't sleep in armor" in armored.summary
    assert _apply(state, armored)["entities"]["pc"]["slept"] == {"at": 0}
    state["entities"]["pc"]["armor"] = None
    slept = _apply(state, RULES.resolve(Action("rest", "pc", rest), state, Dice(1)))
    assert slept["entities"]["pc"]["slept"] == {"at": 2 * SHIFT}


def test_bad_needs_data_is_rejected(tmp_path: Path) -> None:
    text = (SAMPLE / "rules.toml").read_text()
    (tmp_path / "rules.toml").write_text(
        text.replace('food = ["Trail ration", "Marsh', 'food = ["Pie", "Marsh')
    )
    with pytest.raises(RulesPackError, match="hunger.food"):
        load_rules_pack(tmp_path)


def test_cooked_food_first_then_two_raw_plants_then_raw_meat_with_a_disease_roll() -> None:
    cooked, _ = _pass(_state(items={"Raw meat": 1, "Trail ration": 1}), DAY)
    assert cooked["entities"]["pc"]["items"] == {"Raw meat": 1}
    greens, lines = _pass(_state(items={"Marsh greens": 3, "Raw meat": 1}), DAY)
    assert greens["entities"]["pc"]["items"] == {"Marsh greens": 1, "Raw meat": 1}
    assert "Wren eats two Marsh greens raw" in lines
    one, lines = _pass(_state(items={"Marsh greens": 1}), DAY)
    assert "goes hungry" in " ".join(lines)
    meat, lines = _pass(_state(items={"Raw meat": 1}), DAY, 20, 1)  # loses the open roll
    assert meat["entities"]["pc"]["fed"] == DAY - 1
    assert any("caught it" in line for line in lines)
