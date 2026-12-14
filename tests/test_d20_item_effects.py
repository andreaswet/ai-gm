"""Boons and banes from items, judged by code (issue #327)."""

from __future__ import annotations

from pathlib import Path

from aigm import registry
from aigm.dice import Dice
from aigm.ruleset import Action
from aigm.rulesets.d20 import D20

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)


def _state(**items: int) -> dict:
    pc = {"kind": "character", **RS.new_character({"name": "Wren"}), "items": items}
    return {"scene": {"location": None, "present": ["pc"], "summary": ""}, "entities": {"pc": pc}}


def _test(state: dict, skill: str, *items: str, **params: object):
    action = Action("test", "pc", {"skill": skill, "items": list(items), **params})
    return RS.resolve(action, state, Dice(2))


def _slip(result) -> list:
    return result.details.get("slip", [])


def test_lockpicks_give_a_boon_only_when_carried() -> None:
    assert ["Boon", "Lockpicks"] in _slip(_test(_state(Lockpicks=1), "Sneaking", "Lockpicks"))
    assert not any(r[0] == "Boon" for r in _slip(_test(_state(), "Sneaking", "Lockpicks")))


def test_no_blanket_gives_a_bane_and_no_tinderbox_means_no_roll() -> None:
    cold = _test(_state(), "GRT", "Wool blanket")
    assert ["Bane", "no Wool blanket"] in _slip(cold)
    dice = Dice(1)
    action = Action("test", "pc", {"skill": "Tracking", "items": ["Tinderbox"]})
    refused = RS.resolve(action, _state(), dice)
    assert not refused.success and "without Tinderbox" in refused.summary and dice.log == []


def test_a_hook_reaches_by_an_attribute() -> None:
    near = _test(_state(**{"Hook and line": 1}), "Climbing", "Hook and line", meters=8)
    assert ["Bane", "Hook and line past 11 m"] not in _slip(near)
    far = _test(_state(**{"Hook and line": 1}), "Climbing", "Hook and line", meters=15)
    assert ["Bane", "Hook and line past 11 m"] in _slip(far)
    out = _test(_state(**{"Hook and line": 1}), "Climbing", "Hook and line", meters=30)
    assert not out.success and "at most 22 m" in out.summary


def test_the_schema_lists_items_that_change_rolls() -> None:
    test = RS.action_schema()["oneOf"][0]["properties"]["params"]["properties"]
    assert "Lockpicks" in test["items"]["items"]["enum"] and "meters" in test


def test_a_better_tool_stands_in_for_a_needed_one() -> None:  # issue #459
    from dataclasses import replace

    items = dict(RS.pack.items)
    items["Fur cloak"] = replace(items["Lockpicks"], boon=(), counts_as=("Wool blanket",))
    rs = D20(replace(RS.pack, items=items))
    pc = {"kind": "character", **rs.new_character({"name": "Wren"}), "items": {"Fur cloak": 1}}
    state = {"scene": {"location": None, "present": ["pc"], "summary": ""}, "entities": {"pc": pc}}
    action = Action("test", "pc", {"skill": "GRT", "items": ["Wool blanket"]})
    assert ["Bane", "no Wool blanket"] not in _slip(rs.resolve(action, state, Dice(2)))
    items["Fine lockpicks"] = replace(items["Lockpicks"], counts_as=("Lockpicks",))
    rs = D20(replace(RS.pack, items=items))
    pc["items"] = {"Fine lockpicks": 1}
    action = Action("test", "pc", {"skill": "Sneaking", "items": ["Fine lockpicks", "Lockpicks"]})
    boons = [r for r in _slip(rs.resolve(action, state, Dice(2))) if r[0] == "Boon"]
    assert boons == [["Boon", "Fine lockpicks"]]  # the stand-in gives no second boon
