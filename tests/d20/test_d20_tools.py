"""Doors in a fight and tool times (issue #412)."""

from __future__ import annotations

from dataclasses import replace

import pytest
from test_d20_foe_moves import Scripted
from test_d20_sneak_attacks import RS
from test_d20_surroundings import _state

from aigm.dice import Dice
from aigm.ruleset import Action, IntentError
from aigm.rulesets.d20 import D20, SHIFT, STRETCH


def _move(state: dict, **params: object):  # noqa: ANN202
    return RS.resolve(Action("move", "p", {"toward": "rook", **params}), state, Dice(1))


def test_a_closed_door_costs_half_the_movement_and_a_locked_one_stops_the_move() -> None:
    plain = _move(_state(apart=20))
    assert plain.details["moved"] == 10
    door = _move(_state(apart=20), door="closed", door_reason="a stout door")
    assert door.details["moved"] == 10  # all of it: 5 m to open the door, 5 m on
    assert [d.value for d in door.deltas if d.target == "@fight"][-1]["distance"]["rook"] == 15
    with pytest.raises(IntentError, match="locked"):
        _move(_state(apart=20), door="locked", door_reason="barred")


def _outside(**items: int) -> dict:
    state = _state()
    del state["fight"]
    state["entities"]["p"]["items"] = dict(items)
    return state


def _clock(result) -> int:  # noqa: ANN001
    return sum(d.value for d in result.deltas if d.target == "@clock")


def test_a_spade_halves_digging_time() -> None:
    state = _outside(Spade=1)
    action = Action("pass_time", "p", {"unit": "shift", "reason": "digging a pit"})
    assert _clock(RS.resolve(action, state, Dice(1))) == SHIFT
    quick = RS.resolve(replace(action, params={**action.params, "tool": "Spade"}), state, Dice(1))
    assert _clock(quick) == SHIFT // 2 and "halves the digging" in quick.summary
    with pytest.raises(IntentError, match="no Spade"):
        RS.resolve(replace(action, params={**action.params, "tool": "Spade"}), _outside(), Dice(1))


def test_a_saw_cuts_through_wood_in_a_stretch_outside_a_fight() -> None:
    state = _outside(**{"Wood saw": 1})
    params = {"object": "the gate", "armor": 3, "hp": 40, "reason": "oak", "tool": "Wood saw"}
    cut = RS.resolve(Action("strike_object", "p", params), state, Dice(1))
    assert cut.success and cut.details["broken"] is True and _clock(cut) == STRETCH
    with pytest.raises(IntentError):
        RS.resolve(Action("strike_object", "p", params), _state(), Dice(1))


def test_a_needle_mends_a_torn_item() -> None:
    rules = D20(replace(RS.pack, crafting_skill="Mending"))
    state = _outside(Needle=1, Tatters=1)
    state["entities"]["p"]["skills"]["Mending"] = 12
    mended = rules.resolve(Action("mend", "p", {"item": "Tatters"}), state, Scripted(1))
    items = [d.value for d in mended.deltas if d.path == "items"][-1]
    assert mended.success and items == {"Needle": 1, "Fine coat": 1}
    failed = rules.resolve(Action("mend", "p", {"item": "Tatters"}), state, Scripted(20))
    assert not failed.success and _clock(failed) == STRETCH
    with pytest.raises(IntentError, match="nothing to mend"):
        rules.resolve(Action("mend", "p", {"item": "Tatters"}), _outside(Tatters=1), Dice(1))
