"""A failed roll the story told as a success (D-272, #990)."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers
from aigm.pipeline.undone import OWN_DICE, UNDONE, roll_failed, undone_line
from aigm.ruleset import Resolution
from aigm.rulesets.simple_d6 import SimpleD6
from aigm.session import CampaignSession

TOLD = "The lock clicks, and the door swings open."


def test_only_words_from_the_narration_are_kept() -> None:
    assert undone_line({UNDONE: '"the door swings open"'}, TOLD, "$quote!") == [
        "the door swings open!"
    ]
    for answer in ({UNDONE: "the guard falls"}, {UNDONE: ""}, {UNDONE: 3}, {}, None):
        assert undone_line(answer, TOLD, "$quote") == []


def test_a_success_rerolled_into_a_failure_counts(tmp_path: Path) -> None:
    usage = Usage(0, 0, 0.0)
    roll = {"kind": "test", "params": {"attribute": "reflex", "odds": "normal"}}
    providers = Providers(
        *(
            FakeProvider([Completion(t, usage)] * 20)
            for t in (json.dumps(roll), TOLD, '{"deltas":[]}')
        )
    )
    factory = lambda _: providers  # noqa: E731
    for seed in range(20):  # the flag is there however the first roll fell
        path = tmp_path / f"{seed}.db"
        session = CampaignSession.create(path, "simple_d6", "Wren", seed, providers_factory=factory)
        session.play_turn("I pick the lock.")
        with MemoryStore(path) as store:
            (event,) = store.recent_events(1)
        if event.resolution.success:
            break
    assert event.resolution.success and event.resolution.details[OWN_DICE] is True
    assert roll_failed(replace(event.resolution, success=False))


def test_a_success_a_refusal_and_no_roll_are_not_failed_rolls() -> None:
    assert roll_failed(Resolution(False, "", details={OWN_DICE: True}))
    assert not roll_failed(Resolution(True, "", details={OWN_DICE: True}))  # pushed to a success
    assert not roll_failed(Resolution(False, "not loaded")) and not roll_failed(None)


@pytest.mark.parametrize("asked", [True, False], ids=["failed", "passed"])
def test_the_next_turn_sets_it_right_once(tmp_path: Path, monkeypatch, asked: bool) -> None:
    def rolled(*args):
        args[-1].roll(1, 6)
        return not asked, 0 if asked else 1

    monkeypatch.setattr(SimpleD6, "_test", staticmethod(rolled))
    usage = Usage(0, 0, 0.0)
    roll = json.dumps({"kind": "test", "params": {"attribute": "reflex", "odds": "normal"}})
    idle = json.dumps({"kind": "freeform"})
    narrator = FakeProvider([Completion(TOLD, usage)] * 3)
    extractor = FakeProvider(
        [Completion(json.dumps({"deltas": [], UNDONE: "the door swings open"}), usage)] * 3
    )
    intents = FakeProvider([Completion(text, usage) for text in (roll, idle, idle)])

    path = tmp_path / "c.db"
    session = CampaignSession.create(
        path,
        "simple_d6",
        "Wren",
        1,
        providers_factory=lambda _: Providers(intents, narrator, extractor),
    )
    for line in ("I pick the lock.", "I go on.", "I wait."):
        session.play_turn(line)
    message = extractor.calls[0].messages[-1]["content"]
    assert ("A roll that failed" in message) is asked
    briefs = [call.messages[-1]["content"] for call in narrator.calls]
    right = 'the story said "the door swings open", but the roll for it failed'
    assert [right in brief for brief in briefs] == [False, asked, False]
    with MemoryStore(path) as store:
        assert all(not e.refused for e in store.recent_events(2))
