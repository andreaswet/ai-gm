"""How hard the hidden plot pushes: full, gentle or off (D-277, #995)."""

from __future__ import annotations

from pathlib import Path

import pytest
from test_plan import DAY, GUIDE, PLAN_, UNITS
from test_plan import _state as _start

from aigm.core import GameState
from aigm.pipeline.pace import FULL, GENTLE, OFF, PLOT, held_days, pace, pace_upkeep, set_pace
from aigm.pipeline.plan import (
    PLANS,
    Offer,
    done_moves,
    hasten_deltas,
    plan_brief,
    plan_day,
    plan_upkeep,
    today,
)
from aigm.pipeline.prep import prep_due
from aigm.pipeline.stalls import STALL, STALL_AT, counted
from aigm.session import CampaignSession, fake_providers


def _on(state: GameState, day: int) -> GameState:
    """The clock at ``day``, and what code does then."""
    state.clock = (day - 1) * DAY
    for upkeep in (
        lambda: pace_upkeep(state, today(state, UNITS)),
        lambda: plan_upkeep(state, (PLAN_,), UNITS),
    ):
        for delta in upkeep():
            state.campaign = delta.value
    return state


def _set(state: GameState, chosen: str) -> GameState:
    for delta in set_pace(state, chosen, today(state, UNITS)):
        state.campaign = delta.value
    return state


def test_full_is_the_default_and_keeps_no_record() -> None:
    state = _on(_start(), 3)
    assert pace(state) == FULL and PLOT not in state.campaign
    assert done_moves(state) == {"fire", "ford"} and prep_due(state, None, 1)
    assert set_pace(state, FULL, 3) == []
    with pytest.raises(ValueError, match="full, gentle or off"):
        set_pace(state, "loud", 3)


def test_gentle_runs_the_plan_at_half_the_speed() -> None:
    state = _set(_start(), GENTLE)
    first = {}
    for day in range(1, 12):
        for move in done_moves(_on(state, day)):
            first.setdefault(move, day)
    assert first == {"fire": 2, "ford": 4, "end": 8}  # two days and four become one and two...
    assert prep_due(state, None, 1)


def test_off_stops_the_plan_and_it_goes_on_from_where_it_stood() -> None:
    state = _set(_start("ford"), OFF)
    assert not done_moves(_on(state, 40)) and not prep_due(state, None, 1)
    plan = state.campaign.get("plan")
    _set(state, FULL)
    assert state.campaign.get("plan") == plan and held_days(state) == 39
    assert plan_day(state, UNITS) == 1
    assert done_moves(_on(state, 41)) == {"fire"}
    assert done_moves(_on(state, 42)) == {"fire", "ford"}


def test_a_move_about_to_play_out_waits_while_the_plot_is_off() -> None:
    state = _on(_start(), 2)
    told, offer = plan_brief(state, (PLAN_,), [], GUIDE)
    assert "Smoke rises" in told and offer.live == ("fire",)
    _set(state, OFF)
    told, offer = plan_brief(state, (PLAN_,), [], GUIDE)
    assert "Smoke rises" not in told and "burned" not in told and offer == Offer()
    assert "A clue here" in told
    _set(state, FULL)
    assert plan_brief(state, (PLAN_,), [], GUIDE)[1].live == ("fire",)


def test_walking_away_does_not_finish_a_move_that_waits() -> None:
    state = _set(_on(_start(), 2), OFF)
    home = state.scene.location
    for place in ("ford", home):
        state.scene.location = place
        told, offer = plan_brief(_on(state, 3), (PLAN_,), ["mara"], GUIDE)
        assert "burned" not in told and offer == Offer()
    _set(state, FULL)
    assert plan_brief(_on(state, 3), (PLAN_,), [], GUIDE)[1].live == ("fire",)


def test_a_failed_roll_hurries_the_plan_only_at_full() -> None:
    state = _start()
    state.campaign = {PLANS: [{**PLAN_.to_json(), "id": "p1"}]}
    assert hasten_deltas(state, 1, UNITS)
    for chosen in (GENTLE, OFF):
        assert not hasten_deltas(_set(state, chosen), 1, UNITS)


def test_a_stalled_scene_gets_its_move_later_or_never() -> None:
    state = _start()
    state.campaign = {STALL: STALL_AT - 1}
    assert counted(state, True) == (0, True)
    _set(state, GENTLE)
    assert counted(state, True) == (STALL_AT, False)
    state.campaign[STALL] = 2 * STALL_AT - 1
    assert counted(state, True) == (0, True)
    assert counted(_set(state, OFF), True) == (0, False)


def test_a_change_in_play_is_saved_and_can_be_undone(tmp_path: Path) -> None:
    path = tmp_path / "game.sqlite3"
    CampaignSession.create(path, "simple_d6", "Wren", 5,
                           providers_factory=fake_providers).set_plot(GENTLE)  # fmt: skip
    session = CampaignSession.open(path, providers_factory=fake_providers)
    assert session.plot_pace() == GENTLE and session.summary().turn == 0
    session.start_turn("I look around.")
    session.set_plot(OFF)
    session.set_plot(OFF)  # nothing to change, so nothing saved
    assert session.summary().turn == 2
    session = CampaignSession.open(path, providers_factory=fake_providers)
    assert session.plot_pace() == OFF
    session.undo_turn()
    assert session.plot_pace() == GENTLE
