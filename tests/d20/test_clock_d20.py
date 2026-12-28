"""The parts of ``tests/test_clock.py`` that play with the d20 rules."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from test_clock import UNITS, _tick

from aigm import registry
from aigm.core import CLOCK_TARGET, GameState
from aigm.core.clock import check_units, clock_label, clock_part, clock_reading
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPrompts, replay
from aigm.ruleset import Action, ClockUnit, Foe, StateDelta
from aigm.rulesets.d20 import CLOCK_UNITS
from aigm.rulesets.d20 import DAY as DAY_D20
from aigm.session import CampaignSession

SAMPLE = Path(__file__).resolve().parents[2] / "playtests" / "rules" / "sample"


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
