"""Noise puts a place on guard (D-220)."""

from __future__ import annotations

from aigm.core import Entity, GameState, Scene, apply_delta
from aigm.pipeline.alert import ALERT, alert_deltas, guarded_surprise, level
from aigm.ruleset import ClockUnit

DAY = 100
UNITS = (ClockUnit("round", 1), ClockUnit("day", DAY))


def _state(alert: dict | None = None, clock: int = 0) -> GameState:
    state = GameState(scene=Scene("yard", ["pc", "guard"]), clock=clock)
    attrs = {"name": "Yard", "scale": "area", **({ALERT: alert} if alert else {})}
    state.add(Entity("yard", "place", attrs))
    state.add(Entity("pc", "character", {"name": "Wren"}))
    state.add(Entity("guard", "character", {"name": "Guard"}))
    return state


def test_a_failed_sneak_and_a_fight_raise_the_alert_to_the_top() -> None:
    state = _state()
    deltas, line = alert_deltas(state, state, UNITS, 1)
    for delta in deltas:
        state = apply_delta(state, delta)
    assert level(state, UNITS) == 1 and "uneasy" in line
    fighting = state.copy()
    fighting.fight = {"round": 1}
    deltas, line = alert_deltas(state, fighting, UNITS, 2)
    for delta in deltas:
        fighting = apply_delta(fighting, delta)
    assert level(fighting, UNITS) == 3 and "strike first" in line


def test_quiet_days_lower_it_and_a_quiet_turn_changes_nothing() -> None:
    state = _state({"level": 3, "day": 0}, clock=2 * DAY)
    assert level(state, UNITS) == 1
    assert alert_deltas(state, state, UNITS, None)[0] == []
    assert alert_deltas(_state(), _state(), UNITS, None) == ([], "")


def test_on_guard_no_one_is_surprised_and_at_the_top_foes_strike_first() -> None:
    guarded = _state({"level": 2, "day": 0})
    assert guarded_surprise(guarded, UNITS, ("pc",), ["guard"], ["pc"]) == ()
    assert guarded_surprise(_state(), UNITS, ("pc",), ["guard"], ["pc"]) == ("pc",)
    full = _state({"level": 3, "day": 0})
    assert guarded_surprise(full, UNITS, (), ["guard"], ["pc"]) == ("guard",)
    assert guarded_surprise(full, UNITS, ("pc",), ["guard"], ["pc"]) == ("guard",)
    full.fight = {"round": 2}  # a fight already on: no surprise changes
    assert guarded_surprise(full, UNITS, (), ["guard"], ["pc"]) == ()
