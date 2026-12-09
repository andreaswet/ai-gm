import json
import sqlite3
import threading
from collections.abc import Iterator, Sequence
from contextlib import closing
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
    OldCampaignError,
    config_path,
    delete_campaign,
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


def test_failed_campaign_delete_move_restores_save(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = new_session(tmp_path).path
    journal = path.with_name(path.name + "-journal")
    journal.write_bytes(b"journal")
    before = path.read_bytes()
    rename = Path.rename

    def fail_journal_move(source: Path, target: Path) -> Path:
        if source == journal:
            raise PermissionError("could not move journal")
        return rename(source, target)

    monkeypatch.setattr(Path, "rename", fail_journal_move)
    with pytest.raises(PermissionError, match="could not move journal"):
        delete_campaign(path)
    assert path.read_bytes() == before and journal.read_bytes() == b"journal"
    assert set(tmp_path.iterdir()) == {path, journal}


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


@pytest.mark.parametrize(
    ("intent", "message"),
    [
        ('{"kind":"attack","params":{"target":"missing"}}', INTENT_ERROR_MESSAGE),
        (
            '{"kind":"attack"}',
            "The rules couldn't resolve that action, so it was narrated without dice.",
        ),
    ],
)
def test_action_failure_is_player_facing(tmp_path: Path, intent: str, message: str) -> None:
    session = new_session(tmp_path)

    view = session.play_turn(intent)

    assert view.intent_error == message
    assert view.outcome is None and view.narration == "You make your move."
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


def priced_providers(text: str) -> Providers:
    def completion(body: str, cost: float) -> Completion:
        return Completion(body, Usage(100, 10, cost))

    return Providers(
        FakeProvider([completion('{"kind":"freeform"}', 0.001)]),
        FakeProvider([completion(f"You act: {text}", 0.01)]),
        FakeProvider([completion('{"deltas":[]}', 0.002)]),
    )


def test_usage_and_cost_by_role(tmp_path: Path) -> None:
    session = CampaignSession.create(
        tmp_path / "c.sqlite3", "simple_d6", "Ash", 2, providers_factory=priced_providers
    )
    assert session.usage().turns == 0 and session.usage().average_cost_usd == 0.0
    assert session.narrator_input() is None

    session.play_turn("look")
    view = session.play_turn("wait")

    assert [(r.role, r.cost_usd, r.input_tokens) for r in view.cost_by_role] == [
        ("intent", 0.001, 100),
        ("narrator", 0.01, 100),
        ("extractor", 0.002, 100),
    ]
    usage = session.usage()
    assert usage.turns == 2 and usage.total_tokens == 660
    assert usage.total_cost_usd == pytest.approx(0.026)
    assert usage.average_cost_usd == pytest.approx(0.013)

    seen = session.narrator_input()
    assert seen is not None and seen.turn == 2
    assert seen.present == ("Ash (player)",) and seen.location is None
    # The previous turn is always shown as a recent turn (D-026).
    assert seen.memories == ("turn 1",)
    assert seen.total_tokens > 0 and seen.sections[0].name == "instructions"
    first = session.narrator_input(1)
    assert first is not None and first.turn == 1


def test_story_pages_are_newest_first(tmp_path: Path) -> None:
    session = new_session(tmp_path)
    empty = session.story()
    assert empty.turns == () and empty.pages == 1 and empty.total_turns == 0
    for text in ("one", "two", "three", "four", "five"):
        session.play_turn(text)

    first = session.story(1, per_page=2)
    assert [v.player_input for v in first.turns] == ["five", "four"]
    assert (first.page, first.pages, first.total_turns) == (1, 3, 5)
    assert [v.player_input for v in session.story(3, per_page=2).turns] == ["one"]
    assert session.story(4, per_page=2).turns == ()
    with pytest.raises(ValueError):
        session.story(0)


def test_foes_attacks_show_in_the_turn_and_hp_in_the_snapshot(tmp_path: Path) -> None:
    def providers(text: str) -> Providers:
        usage = Usage(0, 0, 0)
        brute = {"kind": "character", "label": "brute"}  # the rules give the numbers (#315)
        create = {"op": "create", "target": "brute", "path": "", "value": brute}
        scene = {"came_along": [], "arrived": ["brute"]}
        intent = '{"kind":"freeform","foes":[{"id":"brute"}]}' if text == "wait" else "{}"
        extracted = {"deltas": [create], "scene": scene} if text == "look" else {"deltas": []}
        return Providers(
            FakeProvider([Completion(intent, usage)]),
            FakeProvider([Completion("The brute swings.", usage)]),
            FakeProvider([Completion(json.dumps(extracted), usage)]),
        )

    session = CampaignSession.create(
        tmp_path / "c.sqlite3", "simple_d6", "Ash", 2, providers_factory=providers
    )
    session.play_turn("look")
    view = session.play_turn("wait")
    assert "brute attack" in [r.label for r in view.rolls]
    assert view.outcome is not None and view.outcome.startswith("brute attacks Ash: hit for")
    assert view.roll_success is None and view.roll_odds is None  # no player roll
    assert view.player_rolled is False

    snapshot = session.scene_snapshot()
    hp, max_hp = snapshot.player.health
    assert snapshot.player.id == "player" and hp < max_hp == 10
    brute_hp, brute_max = {e.id: e.health for e in snapshot.present}["brute"]
    assert 0 < brute_hp <= brute_max


def test_a_save_from_an_older_version_is_refused_with_a_clear_message(tmp_path: Path) -> None:
    session = new_session(tmp_path)
    session.play_turn("look")
    with closing(sqlite3.connect(session.path)) as connection, connection:
        connection.execute("PRAGMA user_version = 6")  # the last upgrade step before D-034
    with pytest.raises(OldCampaignError, match="saved by an older version of aigm"):
        CampaignSession.open(session.path, providers_factory=fake_providers)


def test_a_new_campaign_plays_saves_reopens_and_replays(tmp_path: Path) -> None:
    session = new_session(tmp_path)
    first = session.play_turn('{"kind":"test","params":{"attribute":"body"}}')
    second = session.play_turn("look around")
    reopened = CampaignSession.open(session.path, providers_factory=fake_providers)
    assert reopened.history() == [first, second]
    assert reopened.scene_snapshot() == session.scene_snapshot()


def test_a_party_campaign_keeps_its_party_across_reopening(tmp_path: Path) -> None:
    path = tmp_path / "party.sqlite3"
    session = CampaignSession.create(
        path, "simple_d6", "Ash", 2, providers_factory=fake_providers, more_names=("Bram",)
    )
    assert [(pc, name) for pc, name, _ in session.summary().party] == [
        ("player", "Ash"),
        ("pc2", "Bram"),
    ]
    session.play_turn('{"kind":"freeform","foes":[]}', actor="pc2")
    reopened = CampaignSession.open(path, providers_factory=fake_providers)
    assert [pc for pc, _, _ in reopened.summary().party] == ["player", "pc2"]
    with pytest.raises(ValueError, match="at most 6"):
        CampaignSession.create(
            tmp_path / "big.sqlite3",
            "simple_d6",
            "A",
            1,
            providers_factory=fake_providers,
            more_names=("B", "C", "D", "E", "F", "G"),
        )


def test_a_party_of_six_is_allowed(tmp_path: Path) -> None:
    session = CampaignSession.create(
        tmp_path / "six.sqlite3",
        "simple_d6",
        "A",
        1,
        providers_factory=fake_providers,
        more_names=("B", "C", "D", "E", "F"),
    )
    assert len(session.summary().party) == 6
