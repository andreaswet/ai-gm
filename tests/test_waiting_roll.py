"""The waiting roll: a turn pauses after the player's roll for their choice (D-038)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPrompts, replay
from aigm.session import (
    CampaignSession,
    IntentError,
    TurnView,
    TurnWaitingError,
    WaitingView,
    fake_providers,
)

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
CLIMB = '{"kind":"test","params":{"skill":"Climbing","banes":["wet rock"]}}'
FAILS = 10
"""A campaign seed whose first Climbing roll (16) fails with 17, and whose push rolls 16."""
REJECT = '{"accept": false, "reason": "Nothing here would scare Wren."}'
ACCEPT = '{"accept": true, "reason": "Fair enough."}'
USAGE = Usage(1, 1, 0.001)


def _providers(text: str) -> Providers:
    """The intent reply is the action, or the judge's verdict on an answer."""
    intent = CLIMB if text == "climb" else REJECT if "nothing" in text else ACCEPT
    return Providers(
        FakeProvider([Completion(intent, USAGE)]),
        FakeProvider([Completion(f"You climb. ({text})", USAGE)]),
        FakeProvider([Completion('{"deltas":[]}', USAGE)]),
    )


def _session(tmp_path: Path, ruleset: str = "d20", seed: int = FAILS) -> CampaignSession:
    data = tmp_path / "data"
    if not (data / "rules" / "sample").exists():
        shutil.copytree(SAMPLE, data / "rules" / "sample")
    pack = "sample" if ruleset == "d20" else None
    return CampaignSession.create(
        tmp_path / f"{ruleset}.sqlite3",
        ruleset,
        "Wren",
        seed,
        providers_factory=_providers,
        rules_pack=pack,
        data_dir=data,
    )


def test_a_failed_roll_waits_and_saves_nothing(tmp_path: Path) -> None:
    session = _session(tmp_path)
    waiting = session.start_turn("climb")
    assert isinstance(waiting, WaitingView)
    assert [c.id for c in waiting.choices] == ["push"]
    assert waiting.turn.turn == 1 and waiting.turn.roll_success is False
    assert waiting.turn.narration == "" and waiting.turn.slip[-1] == ("Roll", "17 against 16")
    assert session.history() == [] and session.usage().turns == 0
    assert session.waiting() == waiting
    with pytest.raises(TurnWaitingError):
        session.start_turn("climb")
    with pytest.raises(TurnWaitingError):
        session.play_turn("climb")


def test_the_judge_may_reject_then_the_push_rerolls_and_replays(tmp_path: Path) -> None:
    session = _session(tmp_path)
    session.start_turn("climb")
    with pytest.raises(IntentError):
        session.choose("push", None, "no condition picked")
    with pytest.raises(IntentError):
        session.choose("push", "fearful", "   ")

    rejected = session.choose("push", "fearful", "nothing, I just feel like it")
    assert isinstance(rejected, WaitingView)
    assert rejected.rejection == "Nothing here would scare Wren."
    assert session.history() == []

    view = session.choose("push", "worn", "I haul myself up on aching arms")
    assert isinstance(view, TurnView)
    assert [roll.label for roll in view.rolls] == ["Climbing roll", "Climbing push"]
    assert view.roll_success is True and view.narration.startswith("You climb.")
    assert view.slip[-2:] == (
        ("Pushed", "Worn: I haul myself up on aching arms"),
        ("Re-roll", "16 against 16"),
    )
    assert "pushes the roll, becoming worn" in (view.outcome or "")
    assert session.summary().sheet["conditions"] == ["worn"]
    assert session.waiting() is None

    with MemoryStore(session.path) as store:
        (event,) = store.iter_events()
        _, _, player, before = store.load_campaign()
    assert [c.role for c in event.llm_calls] == [
        "intent",
        "judge",
        "judge",
        "narrator",
        "extractor",
    ]
    assert [p["option"] for p in event.resolution.details["picks"]] == ["fearful", "worn"]
    with MemoryStore(tmp_path / "scratch.sqlite3") as scratch:
        again = replay(
            event,
            before,
            ruleset=session.ruleset,
            memory=scratch,
            prompts=TurnPrompts.load(),
            player_id=player,
        )
    assert again.event.rolls == event.rolls
    assert again.event.resolution == event.resolution
    assert again.event.narration == event.narration


def test_continue_takes_the_roll_as_it_fell(tmp_path: Path) -> None:
    session = _session(tmp_path)
    session.start_turn("climb")
    view = session.choose(None)
    assert isinstance(view, TurnView) and view.roll_success is False
    assert [roll.label for roll in view.rolls] == ["Climbing roll"]
    assert session.summary().sheet["conditions"] == []
    with pytest.raises(LookupError):
        session.choose(None)


def test_a_reopened_session_sees_the_waiting_turn(tmp_path: Path) -> None:
    session = _session(tmp_path)
    session.start_turn("climb")
    other = CampaignSession.open(
        session.path, providers_factory=_providers, data_dir=tmp_path / "data"
    )
    assert other.waiting() is not None
    assert isinstance(other.choose(None), TurnView)
    assert session.waiting() is None and len(session.history()) == 1


def test_play_turn_never_waits(tmp_path: Path) -> None:
    view = _session(tmp_path).play_turn("climb")
    assert view.turn == 1 and view.roll_success is False and view.narration


def test_simple_d6_has_no_waiting_roll(tmp_path: Path) -> None:
    session = CampaignSession.create(
        tmp_path / "d6.sqlite3", "simple_d6", "Wren", 1, providers_factory=fake_providers
    )
    action = json.dumps({"kind": "test", "params": {"attribute": "body", "odds": "harder"}})
    views = [session.start_turn(action) for _ in range(6)]
    assert all(isinstance(view, TurnView) for view in views)
    assert any(view.roll_success is False for view in views)
