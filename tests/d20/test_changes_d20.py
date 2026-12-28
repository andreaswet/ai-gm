"""The parts of ``tests/test_changes.py`` that play with the d20 rules."""

from __future__ import annotations

import json
from pathlib import Path

from test_changes import _state

from aigm import registry
from aigm.core import Scene
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts, replay
from aigm.pipeline.changes import changes

SAMPLE = Path(__file__).resolve().parents[2] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
DAY = RS.clock_units()[-1].size
USAGE = Usage(0, 0, 0.0)


def test_a_turn_keeps_the_record_and_replay_gives_the_same() -> None:
    providers = Providers(
        FakeProvider([Completion('{"kind":"freeform"}', USAGE)]),
        FakeProvider([Completion("Hob falls.", USAGE)]),
        FakeProvider(
            [
                Completion(
                    json.dumps({"deltas": [], "deaths": [{"id": "miller", "cause": "a fall"}]}),
                    USAGE,
                )
            ]
        ),
    )
    state = _state("inn")
    state.scene = Scene("inn", ["pc", "miller"])
    state.clock = DAY
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
        result = pipeline.run("I wait.", state, 1)
    record = changes(result.state)
    assert record == {"inn": ["Day 2: Hob died"]}
    with MemoryStore(":memory:") as scratch:
        again = replay(
            result.event,
            state,
            ruleset=RS,
            memory=scratch,
            prompts=TurnPrompts.load(),
            player_id="pc",
        )
    assert changes(again.state) == record


def test_someone_who_arrives_and_dies_in_one_turn_is_recorded_where_they_died() -> None:
    providers = Providers(
        FakeProvider(
            [Completion(json.dumps({"kind": "freeform", "arrivals": [{"id": "miller"}]}), USAGE)]
        ),
        FakeProvider([Completion("Hob staggers in and falls.", USAGE)]),
        FakeProvider(
            [
                Completion(
                    json.dumps({"deltas": [], "deaths": [{"id": "miller", "cause": "a wound"}]}),
                    USAGE,
                )
            ]
        ),
    )
    state = _state("inn")
    state.scene = Scene("inn", ["pc"])
    state.clock = DAY
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
        result = pipeline.run("I wait.", state, 1)
    assert result.state.entities["miller"].attrs["dead"] is True
    assert changes(result.state) == {"inn": ["Day 2: Hob died"]}
