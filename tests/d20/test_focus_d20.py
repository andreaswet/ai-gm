"""The parts of ``tests/test_focus.py`` that play with the d20 rules."""

from __future__ import annotations

import json
from pathlib import Path

from test_focus import TALK, _state

from aigm import registry
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.focus import FOCUS

SAMPLE = Path(__file__).resolve().parents[2] / "playtests" / "rules" / "sample"


def test_a_turn_records_the_cut_in_and_the_next_brief_sends_them_back() -> None:
    rs = registry.load("d20", SAMPLE)
    usage = Usage(0, 0, 0.0)
    cut = json.dumps({"deltas": [], FOCUS: {"cut_in": [{"who": "bram", "quote": "my goats"}]}})
    intent = FakeProvider([Completion('{"kind":"freeform"}', usage)] * 3)
    narrator = FakeProvider([Completion(TALK, usage)] * 3)
    extractor = FakeProvider([Completion(cut, usage)] * 3)
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(
            rs, Providers(intent, narrator, extractor), memory, TurnPrompts.load(), "pc"
        )
        state = _state()
        for turn in (1, 2, 3):
            state = pipeline.run("I ask Tilda about rooms.", state, turn).state
    assert "focus" in json.dumps(extractor.calls[0].json_schema)
    briefs = [c.messages[-1]["content"] for c in narrator.calls]
    assert "Old Bram goes back" not in briefs[1]
    assert "Old Bram goes back" in briefs[2]
