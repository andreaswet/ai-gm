"""Buying, selling and haggling (issue #326, D-092)."""

from __future__ import annotations

from pathlib import Path

import pytest
from aigm_d20 import D20, trade

from aigm import registry
from aigm.dice import Dice, Roll
from aigm.ruleset import Action, IntentError

SAMPLE = Path(__file__).resolve().parents[3] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)


class Scripted(Dice):
    def __init__(self, *results: int) -> None:
        super().__init__(0)
        self._results = list(results)

    def roll(
        self, count: int, sides: int, label: str = "", by: str | None = None
    ) -> tuple[int, ...]:
        if not self._results:
            return super().roll(count, sides, label)
        rolled = tuple(self._results.pop(0) for _ in range(count))
        self.log.append(Roll(label, sides, rolled))
        return rolled


def _state(**pc: object) -> dict:
    wren = {"kind": "character", **RS.new_character({"name": "Wren"}), "coins": {"crown": 1}}
    return {
        "scene": {"location": None, "present": ["pc", "osk"], "summary": ""},
        "clock": 0,
        "entities": {"pc": {**wren, **pc}, "osk": {"kind": "character", "name": "Osk"}},
    }


def _deal(state: dict, kind: str = "buy", **params: object):
    return RS.resolve(Action(kind, "pc", {"trader": "osk", **params}), state, Dice(1))


def _set(result) -> dict:
    return {(d.target, d.path): d.value for d in result.deltas}


def test_buying_a_common_item_moves_coins_and_the_item() -> None:
    bought = _set(_deal(_state(), item="lantern", count=2))
    assert bought[("pc", "coins")] == {"mark": 4}  # 100 - 60
    assert bought[("osk", "coins")] == {"mark": 6}
    assert bought[("pc", "items")]["Lantern"] == 2


def test_supply_and_coins_are_checked() -> None:
    with pytest.raises(IntentError, match="unique"):
        _deal(_state(), item="Moon pearl")
    with pytest.raises(IntentError, match="ordered specially"):
        _deal(_state(), item="Glass eye")
    with pytest.raises(IntentError, match="costs"):
        _deal(_state(), item="Glass eye", special_order=True)
    with pytest.raises(IntentError, match="reason"):
        _deal(_state(), item="Lantern", price_percent=200)


def test_haggling_moves_the_price_and_a_demon_ends_the_deal() -> None:
    state = _state()
    test = Action("test", "pc", {"skill": "Pleading", "trader": "osk"})
    won = RS.resolve(test, state, Scripted(2))
    state["entities"]["pc"][trade.BARGAIN] = _set(won)[("pc", trade.BARGAIN)]
    assert state["entities"]["pc"][trade.BARGAIN] == {"with": "osk", "result": "good"}
    bought = _deal(state, item="Lantern")
    assert _set(bought)[("pc", "coins")] == {"mark": 7, "penny": 6}  # 24 off 100
    assert "after haggling" in bought.summary and _set(bought)[("pc", trade.BARGAIN)] is None
    off = RS.resolve(test, _state(), Scripted(20))
    state["entities"]["pc"][trade.BARGAIN] = _set(off)[("pc", trade.BARGAIN)]
    with pytest.raises(IntentError, match="won't deal"):
        _deal(state, item="Lantern")


def test_selling_pays_the_packs_share() -> None:
    sold = _set(_deal(_state(items={"Lantern": 1}), "sell", item="Lantern"))
    assert sold[("pc", "items")] == {} and sold[("pc", "coins")] == {
        "crown": 1,
        "mark": 1,
        "penny": 5,
    }


def test_a_paid_healer_succeeds_and_too_much_cider_muddles() -> None:
    state = _state(hp=3)
    paid = _set(_deal(state, item="Healer's care"))
    assert paid[("pc", trade.PAID_CARE)] == "osk"
    state["entities"]["pc"][trade.PAID_CARE] = "osk"
    rest = Action("rest", "pc", {"unit": "stretch", "carer": "osk", "interrupted": False,
                                 "reason": "quiet inn"})  # fmt: skip
    rested = RS.resolve(rest, state, Dice(3))
    assert "osk".capitalize() in rested.summary and "succeeds" in rested.summary
    cider = _set(_deal(_state(), item="Mug of cider", count=3))
    assert cider[("pc", "conditions")] == ["muddled"]
    assert cider[("pc", trade.DRINKS)] == {"shift": 0, "count": 3}


def test_the_drinker_picks_the_condition_from_the_packs_list() -> None:  # issue #459
    from dataclasses import replace

    rs = D20(replace(RS.pack, trade=replace(RS.pack.trade, drunk=("muddled", "clumsy"))))

    def drink(**params: object):
        action = Action("buy", "pc", {"trader": "osk", "item": "Mug of cider", **params})
        return rs.resolve(action, _state(), Dice(1))

    assert _set(drink(count=3, condition="clumsy"))[("pc", "conditions")] == ["clumsy"]
    assert _set(drink(count=3))[("pc", "conditions")] == ["muddled"]
    with pytest.raises(IntentError, match="one of: muddled, clumsy"):
        drink(count=3, condition="worn")
    buy = next(a for a in rs.action_schema()["oneOf"] if a["properties"]["kind"]["const"] == "buy")
    assert buy["properties"]["params"]["properties"]["condition"]["enum"] == ["muddled", "clumsy"]
