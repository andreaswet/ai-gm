"""Turns that wait for a player to throw the dice (D-412)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aigm.core import Event
from aigm.dice import Dice, Throw, ThrowNeeded, Throws, TurnChanged
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPrompts, replay
from aigm.ruleset import Action
from aigm.rulesets.simple_d6 import SimpleD6
from aigm.session import (
    CampaignSession,
    IntentError,
    TurnChangedError,
    TurnView,
    TurnWaitingError,
    WaitingView,
    delete_campaign,
)
from aigm.session import campaign as campaign_module

USAGE = Usage(10, 5, 0.01)
ATTACK = json.dumps(
    {"kind": "attack", "params": {"target": "rat"}, "foes": [{"id": "rat", "danger": "weak"}]}
)
RAT = {
    "op": "create",
    "target": "rat",
    "path": "",
    "value": {"kind": "character", "name": "Rat", "description": "A rat."},
}


class Asked:
    """Providers that count what is asked of the AI."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.down = False

    def __call__(self, line: str) -> Providers:
        asked = self

        class One(FakeProvider):
            def __init__(self, role: str, text: str) -> None:
                super().__init__([Completion(text, USAGE)])
                self.role = role

            def complete(self, messages, *, json_schema=None):  # type: ignore[no-untyped-def]
                if asked.down:
                    raise RuntimeError("the AI service is away")
                asked.calls.append(self.role)
                return super().complete(messages, json_schema=json_schema)

        deltas = [RAT] if "rat" in line and not line.startswith("{") else []
        return Providers(
            One("intent", line if line.startswith("{") else '{"kind":"freeform"}'),
            One("narrator", "It happens."),
            One("extractor", json.dumps({"deltas": deltas})),
        )


def restart(game: CampaignSession, asked: Asked) -> CampaignSession:
    """What a restart of the server leaves: the file alone."""
    campaign_module._waiting.clear()
    return CampaignSession.open(game.path, providers_factory=asked)


@pytest.fixture
def asked() -> Asked:
    return Asked()


@pytest.fixture
def game(tmp_path: Path, asked: Asked) -> CampaignSession:
    game = CampaignSession.create(
        tmp_path / "c.sqlite3", "simple_d6", "Ash", 3, providers_factory=asked
    )
    game.play_turn("I meet a rat")
    asked.calls.clear()
    return game


def throw_id(game: CampaignSession) -> str:
    waiting = game.waiting()
    assert waiting is not None and waiting.throw is not None
    return waiting.throw.id


def last_event(path: Path) -> Event:
    with MemoryStore(path) as store:
        return store.recent_events(1)[0]


def test_a_turn_stops_for_the_heros_throw_and_not_for_the_foes(
    game: CampaignSession, asked: Asked
) -> None:
    view = game.start_turn(ATTACK, throwing=True)
    assert isinstance(view, WaitingView) and view.throw is not None
    assert view.throw.hero == "player"
    assert (view.throw.label, view.throw.sides) == ("reflex test", 6)
    assert [roll.label for roll in view.turn.rolls] == ["Rat HP"]  # rolled by the rules, shown
    assert not view.choices and game.usage().turns == 1
    done, roll = game.throw(throw_id(game))
    assert isinstance(done, TurnView)
    assert roll.label == "reflex test" and len(roll.results) == view.throw.count
    assert roll in done.rolls and game.waiting() is None
    assert asked.calls == ["intent", "narrator", "extractor"]  # each asked once


def test_the_throws_change_no_number_and_the_turn_replays(
    game: CampaignSession, asked: Asked, tmp_path: Path
) -> None:
    other = tmp_path / "other.sqlite3"
    other.write_bytes(game.path.read_bytes())
    before = game._state.copy()
    game.start_turn(ATTACK, throwing=True)
    game.throw(throw_id(game))
    CampaignSession.open(other, providers_factory=asked).play_turn(ATTACK)
    event = last_event(game.path)
    assert event == last_event(other)
    with MemoryStore(tmp_path / "scratch.sqlite3") as scratch:
        again = replay(
            event,
            before,
            ruleset=SimpleD6(),
            memory=scratch,
            prompts=TurnPrompts.load(),
            player_id="player",
        )
    assert again.event.rolls == event.rolls and again.event.resolution == event.resolution


def test_a_restart_keeps_the_throw_and_asks_the_ai_nothing_again(
    game: CampaignSession, asked: Asked
) -> None:
    first = game.start_turn(ATTACK, throwing=True)
    again = restart(game, asked)
    assert again.waiting() == first and asked.calls == ["intent"]
    with pytest.raises(TurnWaitingError):
        again.start_turn("I run")
    done, _ = restart(game, asked).throw(throw_id(game))
    assert isinstance(done, TurnView) and asked.calls == ["intent", "narrator", "extractor"]
    assert restart(game, asked).waiting() is None


def test_a_throw_counts_once(game: CampaignSession) -> None:
    game.start_turn(ATTACK, throwing=True)
    with pytest.raises(LookupError):
        game.throw("another")
    with pytest.raises(IntentError):
        game.choose("push")
    made = throw_id(game)
    game.throw(made)
    with pytest.raises(LookupError):
        game.throw(made)
    assert game.usage().turns == 2
    game.start_turn(ATTACK, throwing=True)
    with pytest.raises(LookupError):
        game.throw(made)  # a late press must not make the next turn's throw
    assert game.usage().turns == 2


@pytest.mark.parametrize("finished", [False, True])
def test_a_late_press_cannot_land_on_the_same_turn_played_again(
    game: CampaignSession, finished: bool
) -> None:
    game.start_turn(ATTACK, throwing=True)
    old = throw_id(game)
    if finished:
        game.throw(old)
        game.undo_turn(2)
    else:
        game.drop_waiting(2)
    game.start_turn(ATTACK, throwing=True)
    with pytest.raises(LookupError):
        game.throw(old)
    assert isinstance(game.throw(throw_id(game))[0], TurnView)


def test_a_failed_step_keeps_the_throw_for_another_try(game: CampaignSession, asked: Asked) -> None:
    waiting = game.start_turn(ATTACK, throwing=True)
    asked.down = True
    with pytest.raises(RuntimeError):
        game.throw(throw_id(game))
    assert game.waiting() == waiting
    asked.down = False
    assert isinstance(game.throw(throw_id(game))[0], TurnView)


def test_going_on_makes_the_throw(game: CampaignSession) -> None:
    """The pages have one Continue button for whatever waits."""
    game.start_turn(ATTACK, throwing=True)
    assert isinstance(game.choose(None), TurnView)


def test_without_throwing_nothing_stops(game: CampaignSession) -> None:
    assert isinstance(game.start_turn(ATTACK), TurnView)


def test_rules_that_changed_while_it_waited_drop_the_turn_and_say_so(
    game: CampaignSession, asked: Asked, monkeypatch: pytest.MonkeyPatch
) -> None:
    game.start_turn(ATTACK, throwing=True)
    monkeypatch.setattr("aigm.rulesets.simple_d6.DEFAULT_ATTRIBUTE", 5)
    monkeypatch.setattr(
        SimpleD6, "_first_fight", lambda self, changes, foe, dice: dice.roll(2, 6, "new rule")
    )
    with pytest.raises(TurnChangedError, match="play it again"):
        game.throw(throw_id(game))
    assert game.waiting() is None and game.usage().turns == 1


def test_a_turn_that_no_longer_throws_is_not_saved_behind_the_players_backs(
    game: CampaignSession, asked: Asked, monkeypatch: pytest.MonkeyPatch
) -> None:
    game.start_turn(ATTACK, throwing=True)
    made = throw_id(game)
    monkeypatch.setattr(SimpleD6, "_test", lambda *args: (True, 1))
    with pytest.raises(TurnChangedError):
        game.throw(made)  # the turn would now run to its end without that throw
    assert restart(game, asked).usage().turns == 1 and last_event(game.path).turn == 1


def test_an_update_that_changed_the_turn_is_told_after_the_restart(
    game: CampaignSession, asked: Asked, monkeypatch: pytest.MonkeyPatch
) -> None:
    game.start_turn(ATTACK, throwing=True)
    # The rules now refuse the turn's first step, so it can't be brought back.
    monkeypatch.setattr(SimpleD6, "_test", lambda *args: (True, 1))
    again = restart(game, asked)
    assert again.waiting() is None
    lost = again.dropped()
    assert lost is not None and lost.words == ATTACK and "play it again" in lost.line
    assert asked.calls == ["intent"]  # a look never asks the AI anything
    monkeypatch.undo()
    again.start_turn(ATTACK, throwing=True)  # a new turn waits, so the old one is past
    assert again.waiting() is not None and again.dropped() is None


@pytest.mark.parametrize("problem", [IntentError("not now"), KeyError("gone")])
def test_a_turn_that_cannot_be_brought_back_never_locks_the_campaign(
    game: CampaignSession, asked: Asked, monkeypatch: pytest.MonkeyPatch, problem: Exception
) -> None:
    """An update may refuse the button a waiting turn began with, or fail on it."""

    def press(*args: object) -> Action:
        if broken:
            raise problem
        return Action("test", "player", {"attribute": "body"})

    broken = False
    monkeypatch.setattr(SimpleD6, "press", press)
    waiting = game.press_turn("test", throwing=True)
    assert isinstance(waiting, WaitingView) and asked.calls == []
    broken = True
    again = restart(game, asked)
    assert again.waiting() is None and again.summary().turn == 1
    lost = again.dropped()
    assert lost is not None and lost.words == ""  # a button's turn has none to send again
    assert isinstance(again.start_turn("I wait"), TurnView)


def test_a_waiting_turn_kept_in_another_shape_is_dropped(
    game: CampaignSession, asked: Asked
) -> None:
    game.start_turn(ATTACK, throwing=True)
    with MemoryStore(game.path) as store:
        store.set_waiting_turn({"turn": 2, "text": "I hit the rat"})
    again = restart(game, asked)
    assert again.waiting() is None
    lost = again.dropped()
    assert lost is not None and lost.words == "I hit the rat"
    again.start_turn(ATTACK, throwing=True)
    again.drop_waiting(2)
    assert again.dropped() is None


def test_a_waiting_turn_can_be_dropped_without_running_it(
    game: CampaignSession, asked: Asked, monkeypatch: pytest.MonkeyPatch
) -> None:
    game.start_turn(ATTACK, throwing=True)
    monkeypatch.setattr(campaign_module, "play", lambda *args: pytest.fail("it was run"))
    again = restart(game, asked)
    again.drop_waiting(2)
    assert again.waiting() is None and again.dropped() is None


def test_a_new_campaign_does_not_hear_of_a_deleted_ones_turn(
    game: CampaignSession, asked: Asked, monkeypatch: pytest.MonkeyPatch
) -> None:
    game.start_turn(ATTACK, throwing=True)
    monkeypatch.setattr(SimpleD6, "_test", lambda *args: (True, 1))
    assert restart(game, asked).dropped() is not None
    delete_campaign(game.path)
    new = CampaignSession.create(game.path, "simple_d6", "Ash", 3, providers_factory=asked)
    assert new.dropped() is None


def test_a_dry_run_and_a_ruleset_that_swallows_errors_make_one_throw() -> None:
    import copy

    throws = Throws({"ash"})
    with pytest.raises(ThrowNeeded) as stop:
        try:
            Dice(1, throws=throws).roll(1, 20, "test", by="ash")
        except Exception:
            pytest.fail("a stop is not a failure of the rules")
    throws = Throws({"ash"}, [stop.value.throw])
    dice = Dice(1, throws=throws)
    ahead = copy.deepcopy(dice).roll(1, 20, "test", by="ash")
    assert dice.roll(1, 20, "test", by="ash") == ahead == Dice(1).roll(1, 20)
    throws.check()
    dice.roll(1, 6, "bite", by="rat")  # not a player's hero


def test_a_number_a_player_has_seen_never_changes() -> None:
    seen = Throw(0, "ash", "test", 1, 20, (99,))
    with pytest.raises(TurnChanged):
        Dice(1, throws=Throws({"ash"}, [seen])).roll(1, 20, "test", by="ash")
