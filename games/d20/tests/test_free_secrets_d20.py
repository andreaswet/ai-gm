"""The parts of ``tests/test_free_secrets.py`` that play with the d20 rules."""

from __future__ import annotations

import json
from pathlib import Path

from test_free_secrets import PACK, _state

from aigm import registry
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.free_secrets import (
    found,
)

SAMPLE = Path(__file__).resolve().parents[3] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
USAGE = Usage(0, 0, 0.0)


def test_a_turn_offers_a_fitting_secret_and_keeps_it_found() -> None:
    report = {"deltas": [], "secrets_found": ["deed"]}
    narrator = FakeProvider([Completion("Hob mutters about his sister.", USAGE)])
    extractor = FakeProvider([Completion(json.dumps(report), USAGE)])
    providers = Providers(
        FakeProvider([Completion('{"kind":"freeform"}', USAGE)]), narrator, extractor
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
        pipeline.secrets = PACK
        after = pipeline.run("I ask Hob about the deed.", _state(), 1).state
    assert "(deed) The mill deed" in narrator.calls[0].messages[-1]["content"]
    assert "## Secrets" in extractor.calls[0].messages[-1]["content"]
    assert found(after) == {"deed"}
