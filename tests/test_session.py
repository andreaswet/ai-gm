import threading
from collections.abc import Iterator, Sequence
from pathlib import Path

import pytest

from aigm.core import Event
from aigm.llm import Completion, FakeProvider, Message, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers
from aigm.ruleset import JSON
from aigm.session import (
    INTENT_ERROR_MESSAGE,
    CampaignSession,
    config_path,
    fake_providers,
    live_providers,
)

ATTACK = '{"kind":"attack","params":{"target":"player"}}'


def new_session(tmp_path: Path, seed: int = 2) -> CampaignSession:
    return CampaignSession.create(
        tmp_path / "campaign.sqlite3",
        "simple_d6",
        "Ash",
        seed,
        providers_factory=fake_providers,
    )


def test_create_opens_a_fresh_campaign(tmp_path: Path) -> None:
    session = new_session(tmp_path)

    summary = session.summary()
    assert summary.ruleset_id == "simple_d6"
    assert summary.ruleset_name == "Simple d6"
    assert summary.turn == 0
    assert summary.scene == "Your adventure begins. What do you do?"
    assert summary.player_name == "Ash"
    assert summary.sheet["hp"] == 10
    assert session.latest() is None
    assert session.latest_rolls() is None
    assert session.history() == []


def test_create_never_overwrites(tmp_path: Path) -> None:
    new_session(tmp_path)
    with pytest.raises(FileExistsError):
        new_session(tmp_path)


def test_play_turn_returns_a_plain_view(tmp_path: Path) -> None:
    session = new_session(tmp_path)

    view = session.play_turn(ATTACK)

    assert view.turn == 1
    assert view.player_input == ATTACK
    assert view.narration == "You make your move."
    assert view.outcome is not None
    assert view.intent_error is None
    assert view.cost_usd == 0.0
    assert [(r.label, r.sides, r.results) for r in view.rolls] == [("reflex test", 6, (2, 5))]
    assert session.summary().turn == 1
    assert session.summary().sheet["hp"] == 9
    rolls = session.latest_rolls()
    assert rolls is not None and rolls.turn == 1 and rolls.rolls == view.rolls


def test_freeform_turn_has_no_outcome_or_rolls(tmp_path: Path) -> None:
    view = new_session(tmp_path).play_turn("look around")

    assert view.narration == "You act: look around"
    assert view.outcome is None
    assert view.rolls == ()


def test_intent_error_is_player_facing(tmp_path: Path) -> None:
    session = new_session(tmp_path)

    view = session.play_turn('{"kind":"attack","params":{"target":"missing"}}')

    assert view.intent_error == INTENT_ERROR_MESSAGE
    assert view.rolls == ()
    rolls = session.latest_rolls()
    assert rolls is not None and rolls.rolls == ()


def test_history_is_oldest_first_and_limited(tmp_path: Path) -> None:
    session = new_session(tmp_path)
    for text in ("one", "two", "three"):
        session.play_turn(text)

    assert [v.player_input for v in session.history()] == ["one", "two", "three"]
    assert [v.player_input for v in session.history(2)] == ["two", "three"]
    assert session.history(0) == []


def test_reopen_and_continue(tmp_path: Path) -> None:
    session = new_session(tmp_path)
    first = session.play_turn(ATTACK)

    reopened = CampaignSession.open(session.path, providers_factory=fake_providers)

    assert reopened.summary() == session.summary()
    assert reopened.latest() == first
    second = reopened.play_turn(ATTACK)
    assert second.turn == 2
    assert reopened.summary().sheet["hp"] == 8
    with MemoryStore(session.path) as store:
        assert [event.turn for event in store.iter_events()] == [1, 2]


def test_stale_session_catches_up_before_playing(tmp_path: Path) -> None:
    first = new_session(tmp_path)
    second = CampaignSession.open(first.path, providers_factory=fake_providers)

    first.play_turn(ATTACK)
    view = second.play_turn(ATTACK)

    assert view.turn == 2
    assert second.summary().sheet["hp"] == 8
    assert first.summary().turn == 2
    assert first.latest() == view


def test_open_requires_an_initialized_campaign(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="Campaign not found"):
        CampaignSession.open(tmp_path / "missing.sqlite3", providers_factory=fake_providers)
    assert list(tmp_path.iterdir()) == []
    empty = tmp_path / "empty.sqlite3"
    empty.touch()
    with pytest.raises(ValueError, match="initialized aigm campaign"):
        CampaignSession.open(empty, providers_factory=fake_providers)


def test_concurrent_turns_are_serialized(tmp_path: Path) -> None:
    path = new_session(tmp_path).path
    active = 0
    overlapped = False
    counter = threading.Lock()
    entered = threading.Event()

    class SlowNarrator(FakeProvider):
        def complete(
            self, messages: Sequence[Message], *, json_schema: JSON | None = None
        ) -> Completion:
            nonlocal active, overlapped
            with counter:
                active += 1
                overlapped = overlapped or active > 1
            entered.set()
            # Give the other thread time to enter if nothing stops it.
            threading.Event().wait(0.2)
            with counter:
                active -= 1
            return super().complete(messages, json_schema=json_schema)

    def slow_providers(line: str) -> Providers:
        usage = Usage(0, 0, 0.0)
        return Providers(
            FakeProvider([Completion(line, usage)]),
            SlowNarrator([Completion("Slowly.", usage)]),
            FakeProvider([Completion('{"deltas":[]}', usage)]),
        )

    sessions = [CampaignSession.open(path, providers_factory=slow_providers) for _ in range(2)]
    views = []
    errors: list[BaseException] = []

    def play(session: CampaignSession) -> None:
        try:
            views.append(session.play_turn(ATTACK))
        except BaseException as exc:  # noqa: BLE001 - reported below
            errors.append(exc)

    threads = [threading.Thread(target=play, args=(s,)) for s in sessions]
    threads[0].start()
    entered.wait(5)
    threads[1].start()
    for thread in threads:
        thread.join(10)

    assert errors == []
    assert not overlapped
    assert sorted(v.turn for v in views) == [1, 2]
    with MemoryStore(path) as store:
        assert [event.turn for event in store.iter_events()] == [1, 2]


def test_config_path_comes_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AIGM_CONFIG", raising=False)
    assert config_path() == Path("aigm.toml")
    monkeypatch.setenv("AIGM_CONFIG", "/etc/aigm/models.toml")
    assert config_path() == Path("/etc/aigm/models.toml")


def test_live_providers_use_aigm_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = tmp_path / "models.toml"
    config.write_text("[models]\n")
    monkeypatch.setenv("AIGM_CONFIG", str(config))

    with pytest.raises(ValueError, match=str(config)):
        live_providers()


def test_catch_up_reads_only_unseen_turns(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    session = new_session(tmp_path)
    for _ in range(3):
        session.play_turn(ATTACK)
    other = CampaignSession.open(session.path, providers_factory=fake_providers)
    other.play_turn(ATTACK)

    read: list[int] = []
    original = MemoryStore.iter_events

    def spy(self: MemoryStore, after_turn: int = 0) -> Iterator[Event]:
        for event in original(self, after_turn):
            read.append(event.turn)
            yield event

    monkeypatch.setattr(MemoryStore, "iter_events", spy)

    assert session.summary().turn == 4
    assert read == [4]
    read.clear()
    assert session.latest_rolls() is not None
    assert read == []
