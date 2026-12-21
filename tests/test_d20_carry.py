"""Coins and carrying capacity (issue #323)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.dice import Dice, Roll
from aigm.pipeline.items import COINS, item_deltas
from aigm.ruleset import Action, IntentError, StateDelta
from aigm.rulesets.d20 import D20, carry
from aigm.rulesets.d20 import fight as fights

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)
UNITS = RS.coin_units()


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


def _coins(held: dict, rows: list) -> tuple[dict, list]:
    state = GameState(scene=Scene("inn", ["pc", "osk"]))
    state.add(Entity("pc", "character", {"name": "Wren", COINS: held}))
    state.add(Entity("osk", "character", {"name": "Osk"}))
    deltas, bad = item_deltas({"items": rows}, state, ["pc"], UNITS)
    return {d.target: d.value for d in deltas}, bad


def test_paying_makes_change_and_too_much_is_refused() -> None:
    pay = {"id": "pc", "item": "marks", "change": "given", "count": 5, "to": "osk"}
    paid, bad = _coins({"crown": 1}, [pay])
    assert bad == [] and paid == {"pc": {"mark": 5}, "osk": {"mark": 5}}
    find = {"id": "pc", "item": "Penny coins", "change": "gained", "count": 20, "from": "osk"}
    found, _ = _coins({"penny": 3}, [find])
    assert found == {"pc": {"penny": 23}}
    short, bad = _coins({"mark": 2}, [{"id": "pc", "item": "crown", "change": "used"}])
    assert short == {} and "doesn't carry 1 crown" in bad[0][1]


def _pc(**extra: object) -> dict:
    return {"kind": "character", **RS.new_character({"name": "Wren"}), **extra}


def test_load_counts_weight_tiny_items_rations_one_backpack_and_coins() -> None:
    pc = _pc(items={"Trail ration": 5, "Rope": 1, "Silver ring": 3, "Iron anvil": 1})
    assert carry.load(RS.pack, pc) == 2 + 1 + 0 + 3
    assert carry.capacity(RS.pack, pc) == 6  # MIG 11, halved and rounded up
    pc["items"] |= {"Rucksack": 2}  # the first is free and adds 2 rows; the second counts
    assert carry.load(RS.pack, pc) == 7 and carry.capacity(RS.pack, pc) == 8
    pc["coins"] = {"penny": 150, "crown": 60}  # 210 coins: two rows
    assert carry.load(RS.pack, pc) == 9 and carry.over(RS.pack, pc)
    assert RS.bars(pc)[-1].label == "Load" and RS.bars(pc)[-1].current == 9


def _fight(pc: dict) -> dict:
    fight = fights.join(None, ["pc", "orc"], ["pc"], Dice(1))
    fight = fights.with_distance(fight, "orc", 20)
    orc = {"kind": "character", "name": "Orc", "hp": 6, "max_hp": 6, "attack": 20, "damage": 2}
    return {
        "scene": {"location": None, "present": ["pc", "orc", "kerri"], "summary": ""},
        "fight": fight,
        "entities": {"pc": pc, "orc": orc, "kerri": {"kind": "character", "name": "Kerri"}},
    }


def test_an_over_encumbered_move_rolls_and_a_failure_uses_up_the_movement() -> None:
    laden = _pc(items={"Iron anvil": 3})
    move = Action("move", "pc", {"toward": "orc"})
    stuck = RS.resolve(move, _fight(laden), Scripted(20))
    assert not stuck.success and stuck.deltas == [] and "carrying too much" in stuck.summary
    assert stuck.details["stuck"] == 10
    used = RS._turn_after(_fight(laden)["fight"], move, stuck, None)
    assert used is not None and used["stuck"] and not used["action"]
    later = _fight(laden)
    later["fight"] = {**later["fight"], "turn": used}
    with pytest.raises(IntentError, match="no movement left"):  # nor a dash
        RS.resolve(Action("move", "pc", {"toward": "orc", "dash": True}), later, Dice(1))
    went = RS.resolve(move, _fight(laden), Scripted(1))
    assert went.success and went.details["moved"] == 10
    light = Dice(1)
    RS.resolve(move, _fight(_pc()), light)
    assert not any("carry" in r.label for r in light.log)


def test_walking_a_shift_laden_can_fail() -> None:
    state = _fight(_pc(items={"Iron anvil": 3}))
    del state["fight"]
    walk = Action("pass_time", "pc", {"unit": "shift", "reason": "the road", "travel": True})
    stuck = RS.resolve(walk, state, Scripted(20))
    assert not stuck.success and stuck.deltas == []


def test_carrying_a_person_blocks_fighting_and_counts_as_over_encumbered() -> None:
    state = _fight(_pc())
    lifted = RS.resolve(Action("carry", "pc", {"target": "kerri"}), state, Dice(1))
    assert lifted.deltas == [StateDelta("set", "pc", carry.CARRYING, "kerri")]
    state["entities"]["pc"][carry.CARRYING] = "kerri"
    assert carry.over(RS.pack, state["entities"]["pc"])
    attack = Action("attack", "pc", {"target": "orc"})
    assert RS.cannot_act(attack, state) == "Wren is carrying someone and can't fight"
    down = RS.resolve(Action("put_down", "pc", {}), state, Dice(1))
    assert down.deltas == [StateDelta("set", "pc", carry.CARRYING, None)]
    with pytest.raises(IntentError):
        RS.resolve(Action("carry", "pc", {"target": "nobody"}), _fight(_pc()), Dice(1))


def test_coins_are_kept_by_code() -> None:
    state = {"entities": {"pc": _pc()}}
    assert RS.validate_delta(StateDelta("set", "pc", "coins", {"mark": 3}), state)
    assert not RS.validate_delta(StateDelta("set", "pc", "coins", {"ducat": 3}), state)
    assert not RS.validate_delta(StateDelta("create", "pc", "coins", {"mark": 3}), state)


def test_closing_in_to_attack_laden_rolls_too() -> None:
    state = _fight(_pc(items={"Iron anvil": 3}))
    fights_state = state["fight"]
    state["fight"] = fights.with_distance(fights_state, "orc", 8)
    stuck = RS.resolve(Action("attack", "pc", {"target": "orc"}), state, Scripted(20))
    assert not stuck.success and stuck.details["stuck"] == 10
    used = RS._turn_after(state["fight"], Action("attack", "pc", {}), stuck, None)
    assert used is not None and not used["action"] and used["moved"] == 10


def test_a_hundred_coins_and_more_move_in_one_row() -> None:
    row = {"id": "pc", "item": "penny", "change": "gained", "count": 250, "from": "osk"}
    found, bad = _coins({}, [row])
    assert bad == [] and found == {"pc": {"penny": 250}}
