"""Torches, lamps and candles (issue #411): lighting one needs fire, a light takes a hand,
burns up to a shift with a die each stretch, and a torch or candle may go out in a fight."""

from __future__ import annotations

import pytest
from test_d20_foe_moves import Scripted
from test_d20_sneak_attacks import RS
from test_d20_surroundings import _state as _fight_state

from aigm.dice import Dice
from aigm.ruleset import Action, IntentError, Resolution
from aigm.rulesets.d20 import SHIFT, STRETCH, _Changes, lights


def _state(fight: bool = False, **items: int) -> dict:
    state = _fight_state()
    state["entities"]["p"]["items"] = dict(items)
    if not fight:
        del state["fight"]
    return state


def _light(state: dict, dice: Dice | None = None, **params: object) -> Resolution:
    return RS.resolve(Action("light", "p", params), state, dice or Dice(1))


def _set(result: Resolution, path: str) -> object:
    return [d.value for d in result.deltas if d.target == "p" and d.path == path][-1]


def test_a_fire_starter_or_a_fire_at_hand_lights_a_torch() -> None:
    lit = _light(_state(Torch=1, Tinderbox=1), item="Torch")
    assert lit.success and "9 m" in lit.summary and _set(lit, "lit")["item"] == "Torch"
    with pytest.raises(IntentError, match="not in a fight"):
        _light(_state(fight=True, Torch=1), item="Torch")
    near = _light(_state(fight=True, Torch=1), item="Torch", fire_near=True, fire_reason="hearth")
    assert near.success


def test_making_fire_by_hand_takes_a_stretch_and_a_roll() -> None:
    failed = _light(_state(Torch=1), Scripted(20), item="Torch")
    assert not failed.success and "lit" not in [d.path for d in failed.deltas]
    assert ("@clock", STRETCH) in [(d.target, d.value) for d in failed.deltas]
    made = _light(_state(Torch=1), Scripted(1), item="Torch")
    assert made.success and made.details["skill"] == "Tracking"


def test_a_lantern_burns_a_dose_of_oil_and_stays_when_it_goes_out() -> None:
    with pytest.raises(IntentError, match="lamp oil"):
        _light(_state(Lantern=1, Tinderbox=1), item="Lantern")
    lit = _light(_state(Lantern=1, Tinderbox=1, **{"Lamp oil": 2}), item="Lantern")
    assert _set(lit, "items")["Lamp oil"] == 1
    state = _state(Lantern=1, **{"Lamp oil": 1})
    state["entities"]["p"]["lit"] = {"item": "Lantern", "at": 0}
    changes = _Changes(state)
    lines = lights.elapse(RS, state, changes, STRETCH, Scripted(1))
    assert lines == ["Wren's lantern goes out with a gutter"]
    assert changes["p"]["lit"] is None and changes["p"]["items"]["Lantern"] == 1


def test_a_torch_is_used_up_when_it_goes_out_and_lasts_a_shift_at_most() -> None:
    state = _state(Torch=2)
    state["entities"]["p"]["lit"] = {"item": "Torch", "at": 0}
    changes = _Changes(state)
    assert lights.elapse(RS, state, changes, STRETCH, Scripted(4)) == []
    changes = _Changes(state)
    lines = lights.elapse(RS, state, changes, SHIFT, Dice(3))
    assert lines and changes["p"]["items"] == {"Torch": 1} and changes["p"]["lit"] is None


def test_a_light_takes_a_hand() -> None:
    state = _state(fight=True, Torch=1)
    state["entities"]["p"].update(weapon="Hookblade", lit={"item": "Torch", "at": 0})
    with pytest.raises(IntentError, match="lit torch"):
        RS.resolve(Action("attack", "p", {"target": "rook"}), state, Dice(1))


def test_a_torch_may_go_out_when_it_hits_and_a_candle_when_its_bearer_fights() -> None:
    state = _state(fight=True, Torch=1)
    state["entities"]["p"].update(weapon="Torch", lit={"item": "Torch", "at": 0})
    for seed in range(40):
        dice = Dice(seed)
        result = RS.resolve(Action("attack", "p", {"target": "rook"}), state, dice)
        rolled = [r.results[0] for r in dice.log if r.label == "Wren Torch"]
        assert bool(rolled) == result.details["attack"]["hit"]  # it rolls only on a hit
        assert ("torch goes out" in result.summary) == (rolled == [1])
    state = _state(fight=True, Candle=1)
    state["entities"]["p"]["lit"] = {"item": "Candle", "at": 0}
    dice = Dice(5)
    RS.resolve(Action("attack", "p", {"target": "rook"}), state, dice)
    assert "Wren Candle" in [r.label for r in dice.log]  # rolled hit or miss


def test_putting_a_light_out() -> None:
    state = _state(Torch=1)
    state["entities"]["p"]["lit"] = {"item": "Torch", "at": 0}
    out = _light(state, item="Torch", out=True)
    assert _set(out, "lit") is None


def test_using_a_torch_lights_it_or_puts_it_out() -> None:
    """The AI may ask to "use" a torch instead of lighting it: code lights it, or puts it
    out when it is already lit, instead of refusing it as an item with no effect."""
    lit = RS.resolve(
        Action("use_item", "p", {"item": "torch"}), _state(Torch=1, Tinderbox=1), Dice(1)
    )
    assert lit.success and _set(lit, "lit")["item"] == "Torch"
    state = _state(Torch=1)
    state["entities"]["p"]["lit"] = {"item": "Torch", "at": 0}
    out = RS.resolve(Action("use_item", "p", {"item": "Torch"}), state, Dice(1))
    assert _set(out, "lit") is None


def test_picking_up_a_torch_that_lies_here_is_not_refused_outside_a_fight() -> None:
    """ "Take all" may come back as a pick_up action too: what lies at the place is moved
    by the story's item report, so the rules don't refuse it as no weapon to pick up."""
    state = _state()
    state["scene"]["location"] = "chapel"
    state["entities"]["chapel"] = {"kind": "place", "items": {"Torch": 1}}
    took = RS.resolve(Action("pick_up", "p", {"item": "torch"}), state, Dice(1))
    assert took.success and "items" not in [d.path for d in took.deltas]
    del state["entities"]["chapel"]
    with pytest.raises(IntentError, match="no torch to pick up"):
        RS.resolve(Action("pick_up", "p", {"item": "torch"}), state, Dice(1))


def test_a_torch_put_out_is_spent_and_a_dropped_light_goes_out() -> None:
    """Putting out a torch uses it up, so a thrown-away stub can't be picked up again, and a
    light no longer held stops being lit (playtest: "Torch lit" after it was dropped)."""
    state = _state(Torch=2)
    state["entities"]["p"]["lit"] = {"item": "Torch", "at": 0}
    out = _light(state, item="Torch", out=True)
    assert _set(out, "items") == {"Torch": 1} and "spent" in out.summary
    dropped = _state()
    dropped["entities"]["p"]["lit"] = {"item": "Torch", "at": 0}
    assert lights.held(dropped["entities"]["p"]) is None
    changes = _Changes(dropped)
    lights.tidy(dropped, changes)
    assert changes["p"]["lit"] is None
    wielded = _state()
    wielded["entities"]["p"].update(weapon="Torch", lit={"item": "Torch", "at": 0})
    assert lights.held(wielded["entities"]["p"]) == "Torch"


def test_putting_out_a_wielded_torch_spends_that_one_not_a_spare() -> None:
    state = _state(Torch=1)
    state["entities"]["p"].update(weapon="Torch", lit={"item": "Torch", "at": 0})
    out = _light(state, item="Torch", out=True)
    assert _set(out, "weapon") is None
    assert "items" not in [d.path for d in out.deltas if d.target == "p"]
