"""The game clock: core keeps a count, the ruleset names the units and moves it (D-039)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import CLOCK_TARGET, DeltaError, GameState, apply_delta
from aigm.core.clock import (
    check_units,
    clock_label,
    clock_part,
    clock_reading,
    is_dark,
    span,
    time_brief,
)
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPrompts, replay
from aigm.ruleset import Action, ClockUnit, Foe, StateDelta
from aigm.rulesets.d20 import CLOCK_UNITS
from aigm.rulesets.d20 import DAY as DAY_D20
from aigm.session import CampaignSession

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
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


def test_d20_rounds_roll_over_into_stretches_shifts_and_days() -> None:
    check_units(CLOCK_UNITS)
    state = _tick(GameState(), 89)
    assert clock_reading(state.clock, CLOCK_UNITS)[-2:] == (("stretch", 1), ("round", 90))
    state = _tick(state, 1)
    assert clock_reading(state.clock, CLOCK_UNITS)[-2:] == (("stretch", 2), ("round", 1))
    assert clock_label(_tick(state, 90 * 24 - 90).clock, CLOCK_UNITS) == "Day 1, afternoon"
    assert clock_label(90 * 24 * 4, CLOCK_UNITS) == "Day 2, morning"


def test_named_parts_of_the_day_show_by_name_with_their_place_in_the_day() -> None:
    """D-204: a unit with names shows the name, and the page gets its count and how many."""
    named = (ClockUnit("tick", 1), ClockUnit("bell", 6, ("dawn", "noon", "dusk", "dark")))
    named += (ClockUnit("day", 24),)
    check_units(named)
    assert clock_label(24 * 2 + 13, named) == "Day 3, dusk"
    assert clock_part(24 * 2 + 13, named) == (3, 4)
    assert clock_part(5, UNITS) is None and clock_part(5, ()) is None
    assert clock_part(DAY_D20 * 4 + 90 * 24 * 3, CLOCK_UNITS) == (4, 4)
    assert clock_label(DAY_D20 * 4 + 90 * 24 * 3, CLOCK_UNITS) == "Day 5, night"
    with pytest.raises(ValueError, match="one name for each"):
        check_units((ClockUnit("tick", 1), ClockUnit("bell", 6, ("a", "b")), ClockUnit("day", 24)))
    with pytest.raises(ValueError, match="no names"):
        check_units((ClockUnit("tick", 1), ClockUnit("day", 6, tuple("abcdef"))))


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


def test_d20_adds_one_round_per_fighting_turn_only() -> None:
    rs = registry.load("d20", SAMPLE)
    pc = {"kind": "character", **rs.new_character({"name": "Wren"})}
    state = {
        "scene": {"location": None, "present": ["pc", "foe", "door"], "summary": ""},
        "entities": {
            "pc": pc,
            "foe": {"kind": "character", "name": "Brute"},
            "door": {"kind": "item", "name": "Door"},
        },
    }
    rounds = StateDelta("add", CLOCK_TARGET, "", 1)
    fight = rs.resolve_attacks(Action("freeform", "pc", foes=(Foe("foe"),)), None, state, Dice(1))
    assert fight.deltas.count(rounds) == 1
    door = rs.resolve_attacks(Action("freeform", "pc", foes=(Foe("door"),)), None, state, Dice(1))
    assert rounds not in door.deltas
    plain = rs.resolve(Action("test", "pc", {"skill": "Sneaking"}), state, Dice(1))
    assert rounds not in plain.deltas


def _providers(text: str) -> Providers:
    usage = Usage(0, 0, 0)
    brute = {"kind": "character", "label": "brute"}
    create = {"op": "create", "target": "brute", "path": "", "value": brute}
    scene = {"came_along": [], "arrived": ["brute"]}
    intent = '{"kind":"freeform","foes":[{"id":"brute"}]}' if text == "fight" else "{}"
    extracted = {"deltas": [create], "scene": scene} if text == "look" else {"deltas": []}
    return Providers(
        FakeProvider([Completion(intent, usage)]),
        FakeProvider([Completion("The brute swings.", usage)]),
        FakeProvider([Completion(json.dumps(extracted), usage)]),
    )


def test_time_survives_save_reopen_and_replay(tmp_path: Path) -> None:
    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "rules" / "sample")
    path = tmp_path / "c.sqlite3"
    session = CampaignSession.create(
        path, "d20", "Wren", 4, providers_factory=_providers, rules_pack="sample", data_dir=data
    )
    assert session.scene_snapshot().clock == "Day 1, morning"
    for text in ("look", "fight", "fight", "wait"):
        session.play_turn(text)

    reopened = CampaignSession.open(path, providers_factory=_providers, data_dir=data)
    assert reopened.scene_snapshot() == session.scene_snapshot()
    with MemoryStore(path) as store:
        _, _, player_id, state = store.load_campaign()
        events = list(store.iter_events())
    with MemoryStore(":memory:") as scratch:
        for event in events:
            again = replay(
                event,
                state,
                ruleset=reopened.ruleset,
                memory=scratch,
                prompts=TurnPrompts.load(),
                player_id=player_id,
            )
            assert again.event == event
            state = again.state
    assert state.clock == 3  # "wait" is a third round: the brute is still up (D-133)


NIGHTS = (
    ClockUnit("hour", 1),
    ClockUnit("part", 6, ("dawn", "noon", "dusk", "dark"), ("dusk", "dark")),
    ClockUnit("day", 24),
)


def test_a_clock_knows_its_dark_hours() -> None:
    assert [is_dark(hour, NIGHTS) for hour in (0, 11, 12, 23, 24)] == [False, False, True, True, 0]
    assert is_dark(12, UNITS) is None and is_dark(12, ()) is None
    assert time_brief(12, NIGHTS).endswith("Day 1, dusk. It is dark outdoors.")
    assert "dark outdoors" not in time_brief(6, NIGHTS) and time_brief(6, UNITS) == ""
    with pytest.raises(ValueError, match="among its names"):
        check_units((ClockUnit("tick", 1), ClockUnit("bell", 2, ("a",), ("b",))))


def test_a_length_of_time_reads_in_hours_or_days() -> None:
    assert [span(n, NIGHTS) for n in (1, 5, 72)] == ["1 hour", "5 hours", "about 3 days"]
