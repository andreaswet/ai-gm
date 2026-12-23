"""Buying, selling and haggling (issue #326, D-092)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.dice import Dice, Roll
from aigm.pipeline.items import item_deltas, items_brief
from aigm.ruleset import Action, IntentError
from aigm.rulesets.d20 import D20, trade

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)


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


def test_goods_bought_under_another_name_keep_it() -> None:
    """#923: apples priced as rations are still apples when the player looks for them."""
    result = _deal(_state(), item="Trail ration", called="a small bag of hard apples")
    assert "buys 1 Trail ration (a small bag of hard apples) from Osk" in result.summary
    bought = _set(result)
    items, names = bought[("pc", "items")], bought[("pc", "item_names")]
    assert items["Trail ration"] >= 1 and names == {"Trail ration": "a small bag of hard apples"}
    pc = Entity("pc", "character", {"name": "Wren", "items": items, "item_names": names})
    state = GameState(entities={"pc": pc}, scene=Scene(None, ["pc"], ""))
    assert "bought as a small bag of hard apples" in items_brief(state, ["pc"])
    # Another ration keeps the name; once they are all gone, upkeep drops it.
    more = _set(_deal(_state(items=items, item_names=names), item="Trail ration"))
    assert ("pc", "item_names") not in more
    eaten = RS.upkeep(_state(items={}, item_names=names), Dice(1))
    assert eaten is not None and _set(eaten)[("pc", "item_names")] == {}


def test_the_storys_name_for_goods_goes_with_them() -> None:
    """Codex on PR 925: apples given away are still apples, and the player may call them so."""
    names = {"Trail ration": "a small bag of hard apples"}
    wren = {"name": "Wren", "items": {"Trail ration": 1}, "item_names": names}
    people = {
        "pc": Entity("pc", "character", wren),
        "osk": Entity("osk", "character", {"name": "Osk"}),
    }
    state = GameState(entities=people, scene=Scene(None, ["pc", "osk"], ""))
    row = {"id": "pc", "item": "apples", "change": "given", "count": 6, "to": "osk"}
    deltas, bad = item_deltas({"items": [row]}, state, ["pc"])
    moved = {(d.target, d.path): d.value for d in deltas}
    assert not bad
    assert moved == {
        ("pc", "items"): {},
        ("osk", "items"): {"Trail ration": 1},
        ("pc", "item_names"): {},
        ("osk", "item_names"): names,
    }
    # Eaten by the rules already: telling it is not a second meal.
    ate = {"id": "pc", "item": "apples", "change": "used", "count": 2}
    gone = GameState(entities={**people, "pc": Entity("pc", "character", {**wren, "items": {}})})
    gone.scene = state.scene
    spent = {"pc": {"trail ration": 1}}
    assert item_deltas({"items": [ate]}, gone, ["pc"], spent=spent)[1][0][1] == (
        "the rules already used it up"
    )
    # The purchase told again by the extractor is not a second bag.
    told = {"id": "pc", "item": "small bag of hard apples", "change": "gained", "from": "osk"}
    got = {"pc": {"trail ration": 1}}
    again = item_deltas({"items": [told]}, state, ["pc"], got=got)
    assert again[0] == [] and again[1][0][1] == "the rules already gave it"
    # A new gift that only sounds like it stays its own item.
    gift, bad = item_deltas({"items": [told]}, state, ["pc"])
    assert not bad and gift[0].value == {"Trail ration": 1, "small bag of hard apples": 1}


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
