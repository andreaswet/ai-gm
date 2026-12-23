"""Things set for a later time on the game clock (D-084, issue #307)."""

from __future__ import annotations

import json

from aigm import registry
from aigm.core import Entity, GameState, Scene, apply_delta
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.appointments import (
    appointment_deltas,
    appointments,
    appointments_brief,
    clock_text,
    missed_deltas,
)
from aigm.pipeline.extraction import check_extracted
from aigm.ruleset import ClockUnit, StateDelta

UNITS = (ClockUnit("shift", 1), ClockUnit("day", 4))
NARRATION = 'Hob grins. "The fair opens in three days, on the green."'
FAIR = {
    "what": "The spring fair opens",
    "where": "green",
    "who": ["hob"],
    "when": {"amount": 3, "unit": "day"},
    "quote": "The fair opens in three days",
}


def _state() -> GameState:
    state = GameState(scene=Scene("green", ["pc", "hob"]))
    state.add(Entity("green", "place", {"name": "The Green", "scale": "area"}))
    state.add(Entity("pc", "character", {"name": "Wren"}))
    state.add(Entity("hob", "character", {"name": "Hob"}))
    return state


def _apply(state: GameState, deltas: list[StateDelta]) -> GameState:
    for delta in deltas:
        state = apply_delta(state, delta)
    return state


def test_the_fair_is_coming_up_then_missed() -> None:
    deltas, bad = appointment_deltas({"appointments": [FAIR]}, _state(), UNITS, NARRATION)
    assert bad == []
    state = _apply(_state(), deltas)
    fair = state.entities["appointment_1"].attrs
    assert fair["at"] == 12 and fair["status"] == "open" and fair["who"] == ["hob"]
    assert appointments_brief(state, UNITS) == ""  # three days off
    state.clock = 8  # two days later
    brief = appointments_brief(state, UNITS)
    assert "Coming up (now Day 3, shift 1)" in brief
    assert (
        "- appointment_1: The spring fair opens, at The Green, with Hob (Day 4, shift 1)" in brief
    )
    assert missed_deltas(state) == []
    state.clock = 16  # four days later
    brief = appointments_brief(state, UNITS)
    assert "Their time has passed" in brief and "appointment_1" in brief
    state = _apply(state, missed_deltas(state))
    assert state.entities["appointment_1"].attrs["status"] == "missed"
    assert appointments_brief(state, UNITS) == ""  # listed once


def test_rows_without_a_usable_time_or_quote_are_dropped() -> None:
    rows = [
        {**FAIR, "when": {"amount": 3, "unit": "fortnight"}},
        {**FAIR, "when": {"amount": 0, "unit": "day"}},
        {**FAIR, "when": "soon"},
        {**FAIR, "quote": "I say the fair is in three days"},
        {**FAIR, "where": "hob"},
        {**FAIR, "who": ["ghost"]},
    ]
    deltas, bad = appointment_deltas({"appointments": rows}, _state(), UNITS, NARRATION)
    assert deltas == [] and len(bad) == 6
    assert "clock unit" in bad[0][1] and "narration" in bad[3][1]
    # A game with no clock keeps none.
    assert (
        "no clock" in appointment_deltas({"appointments": [FAIR]}, _state(), (), NARRATION)[1][0][1]
    )


def test_an_appointment_can_be_closed_once() -> None:
    state = _apply(
        _state(), appointment_deltas({"appointments": [FAIR]}, _state(), UNITS, NARRATION)[0]
    )
    done = {"appointment": "appointment_1", "status": "done", "reason": "Wren went to the fair"}
    report = {"appointments_closed": [done, done]}
    deltas, bad = appointment_deltas(report, state, UNITS, NARRATION)
    assert len(bad) == 1
    state = _apply(state, deltas)
    assert appointments(state) == {} and state.entities["appointment_1"].attrs["status"] == "done"
    # The same thing again is a new appointment, but not while it is still open.
    again = appointment_deltas({"appointments": [FAIR, FAIR]}, _state(), UNITS, NARRATION)
    assert len(again[0]) == 1 and "already" in again[1][0][1]


def test_the_extractor_cannot_write_an_appointment() -> None:
    made = StateDelta("create", "appointment_9", "", {"kind": "appointment", "what": "x"})
    assert "kept by code" in (check_extracted(made, _state(), ["pc"]) or "")


def test_a_turn_without_a_clock_drops_the_row_with_a_reason() -> None:
    usage = Usage(0, 0, 0.0)
    providers = Providers(
        FakeProvider([Completion('{"kind":"freeform"}', usage)]),
        FakeProvider([Completion(NARRATION, usage)]),
        FakeProvider([Completion(json.dumps({"deltas": [], "appointments": [FAIR]}), usage)]),
    )
    state = _state()
    state.party = ["pc"]
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(
            registry.load("simple_d6"), providers, memory, TurnPrompts.load(), "pc"
        )
        result = pipeline.run("When is the fair?", state, 1)
    assert not appointments(result.state)
    assert any("no clock" in d.reason for d in result.dropped)


def test_the_extractor_gets_the_time_now_and_the_unit_sizes() -> None:
    assert (
        clock_text(5, UNITS) == "Now: Day 2, shift 2. Units: shift (the smallest); 1 day = 4 shift."
    )
    assert clock_text(0, ()) == "(none)"
    named = (ClockUnit("shift", 1, ("morning", "afternoon", "evening", "night")),) + UNITS[1:]
    assert clock_text(5, named) == (
        "Now: Day 2, afternoon. Units: shift (the smallest); "
        "1 day = 4 shift (morning, afternoon, evening, night)."
    )
