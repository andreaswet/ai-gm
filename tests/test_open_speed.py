"""Opening a long campaign stays fast and replays the same state (issue #322)."""

import time
from pathlib import Path

import pytest

from aigm.core import Event, GameState
from aigm.core.delta import CLOCK_TARGET, SCENE_TARGET, apply_recorded_delta
from aigm.memory import MemoryStore
from aigm.ruleset import StateDelta
from aigm.session import CampaignSession, fake_providers


def _turn(turn: int) -> Event:
    """A light turn: a new person comes, the last one gets hurt, an hour passes."""
    eid = f"person_{turn}"
    extracted = [
        StateDelta("create", eid, "", {"kind": "character", "name": f"Person {turn}", "hp": 5}),
        StateDelta("add", SCENE_TARGET, "present", eid),
        StateDelta("add", CLOCK_TARGET, "", 1),
    ]
    if turn > 1:
        extracted.append(StateDelta("set", f"person_{turn - 1}", "hp", 4))
        extracted.append(StateDelta("remove", SCENE_TARGET, "present", f"person_{turn - 1}"))
    return Event(turn, turn, f"I meet person {turn}.", narration="Hello.", extracted=extracted)


def _campaign(tmp_path: Path, turns: int) -> Path:
    path = tmp_path / "campaign.sqlite3"
    CampaignSession.create(path, "simple_d6", "Ash", 2, providers_factory=fake_providers)
    with MemoryStore(path) as store:
        for turn in range(1, turns + 1):
            store.save_turn(_turn(turn), [])
    return path


def _full_replay(path: Path) -> GameState:
    """The state as the old open made it: one fresh copy for every recorded delta."""
    with MemoryStore(path) as store:
        state = store.load_campaign()[3]
        for event in store.iter_events():
            for delta in event.extracted:
                state = apply_recorded_delta(state, delta)
            state.turn = event.turn
    return state


def _count_copies(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    copies = [0]
    copy = GameState.copy

    def counted(self: GameState) -> GameState:
        copies[0] += 1
        return copy(self)

    monkeypatch.setattr(GameState, "copy", counted)
    return copies


def test_a_long_campaign_opens_fast_with_the_full_replay_state(tmp_path: Path) -> None:
    path = _campaign(tmp_path, 300)
    start = time.perf_counter()
    session = CampaignSession.open(path, providers_factory=fake_providers)
    took = time.perf_counter() - start
    # Measured 0.01 s after the fix and 0.2-0.7 s before it; the bound leaves room for CI.
    assert took < 2.0
    assert session.summary().turn == 300
    assert session._state.to_json() == _full_replay(path).to_json()  # noqa: SLF001


def test_open_copies_the_state_once_not_once_per_delta(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _campaign(tmp_path, 50)
    copies = _count_copies(monkeypatch)
    CampaignSession.open(path, providers_factory=fake_providers)
    assert copies[0] == 1  # was one for each of the 248 deltas


def test_an_open_session_replays_only_the_new_turns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _campaign(tmp_path, 20)
    session = CampaignSession.open(path, providers_factory=fake_providers)
    with MemoryStore(path) as store:
        store.save_turn(_turn(21), [])
    applied: list[int] = []
    store_iter = MemoryStore.iter_events

    def spy(self: MemoryStore, after_turn: int = 0):  # type: ignore[no-untyped-def]
        for event in store_iter(self, after_turn):
            applied.append(event.turn)
            yield event

    monkeypatch.setattr(MemoryStore, "iter_events", spy)
    assert session.summary().turn == 21
    session.summary()
    assert applied == [21]
    assert session._state.to_json() == _full_replay(path).to_json()  # noqa: SLF001
