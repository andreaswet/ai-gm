"""The game clock: core keeps a count, the ruleset names the units and moves it (D-039)."""

from __future__ import annotations

import pytest

from aigm.core import CLOCK_TARGET, DeltaError, GameState, apply_delta
from aigm.core.clock import check_units, clock_label, clock_reading
from aigm.ruleset import ClockUnit, StateDelta

UNITS = (ClockUnit("tick", 1), ClockUnit("bell", 6), ClockUnit("day", 24))


def _tick(state: GameState, n: int) -> GameState:
    return apply_delta(state, StateDelta("add", CLOCK_TARGET, "", n))


def test_adding_rolls_over_into_larger_units() -> None:
    assert clock_reading(0, UNITS) == (("day", 1), ("bell", 1), ("tick", 1))
    assert clock_reading(5, UNITS) == (("day", 1), ("bell", 1), ("tick", 6))
    assert clock_reading(6, UNITS) == (("day", 1), ("bell", 2), ("tick", 1))
    assert clock_reading(24 * 3 + 13, UNITS) == (("day", 4), ("bell", 3), ("tick", 2))
    assert clock_label(24 + 6, UNITS) == "Day 2, bell 2"
    assert clock_label(5, ()) is None


def test_clock_deltas_only_move_forward() -> None:
    state = _tick(GameState(), 3)
    assert state.clock == 3 and GameState.from_json(state.to_json()).clock == 3
    assert "clock" not in GameState().to_json()
    for bad in (
        StateDelta("add", CLOCK_TARGET, "", 0),
        StateDelta("add", CLOCK_TARGET, "", -1),
        StateDelta("add", CLOCK_TARGET, "", True),
        StateDelta("add", CLOCK_TARGET, "", 1.5),
        StateDelta("set", CLOCK_TARGET, "", 9),
        StateDelta("create", CLOCK_TARGET, "", {"kind": "thing"}),  # the extractor's only op
        StateDelta("add", CLOCK_TARGET, "rounds", 1),
    ):
        with pytest.raises(DeltaError):
            apply_delta(state, bad)


def test_bad_units_are_refused() -> None:
    for bad in (
        (ClockUnit("tick", 2),),
        (ClockUnit("tick", 1), ClockUnit("bell", 1)),
        (ClockUnit("tick", 1), ClockUnit("bell", 4), ClockUnit("day", 6)),
    ):
        with pytest.raises(ValueError):
            check_units(bad)
