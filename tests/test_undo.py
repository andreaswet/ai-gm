"""Undo the last turn (D-085)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers
from aigm.session import CampaignSession, TurnWaitingError

USAGE = Usage(10, 5, 0.01)
ATTACK = '{"kind":"attack","params":{"target":"player"}}'
OLLA = {
    "op": "create",
    "target": "olla",
    "path": "",
    "value": {"kind": "character", "name": "Olla", "description": "The innkeeper."},
}


def _providers(line: str) -> Providers:
    deltas = [OLLA] if "Olla" in line else []
    if "rename" in line:
        deltas = [{"op": "set", "target": "olla", "path": "description", "value": "A liar."}]
    return Providers(
        FakeProvider([Completion(line if line.startswith("{") else '{"kind":"freeform"}', USAGE)]),
        FakeProvider([Completion(f"You act: {line}", USAGE)]),
        FakeProvider([Completion(json.dumps({"deltas": deltas}), USAGE)]),
    )


def _game(tmp_path: Path) -> CampaignSession:
    return CampaignSession.create(
        tmp_path / "c.sqlite3", "simple_d6", "Ash", 3, providers_factory=_providers
    )


def _records(path: Path) -> list[tuple]:
    with MemoryStore(path) as store:
        rows = store._connection.execute(
            "SELECT id, attributes, last_seen_turn FROM entities ORDER BY id"
        ).fetchall()
        search = store._connection.execute(
            "SELECT kind, source_id, body FROM memory_search ORDER BY kind, source_id"
        ).fetchall()
    return [tuple(r) for r in rows] + [tuple(r) for r in search]


def test_undo_puts_back_the_campaign_as_it_was(tmp_path: Path) -> None:
    game = _game(tmp_path)
    game.play_turn("I meet Olla")
    game.play_turn("I look around")
    two = (_records(game.path), game._state.to_json(), game.usage())
    game.play_turn("I rename her")
    assert game._state.entities["olla"].attrs["description"] == "A liar."

    game.undo_turn(3)
    assert (_records(game.path), game._state.to_json(), game.usage()) == two
    assert [t.turn for t in game.history()] == [1, 2]

    game.undo_turn()
    game.undo_turn()
    assert "olla" not in game._state.entities and game._state.turn == 0
    assert all(row[0] != "olla" for row in _records(game.path))
    assert game.latest() is None

    again = game.play_turn("I meet Olla")
    assert again.turn == 1 and "olla" in game._state.entities
    with pytest.raises(LookupError):
        game.undo_turn(5)  # not the latest turn


def test_the_same_turn_number_rolls_the_same_dice(tmp_path: Path) -> None:
    game = _game(tmp_path)
    first = game.play_turn(ATTACK)
    game.undo_turn()
    second = game.play_turn(ATTACK)
    assert second.rolls == first.rolls and first.rolls


def test_another_open_session_sees_the_undo(tmp_path: Path) -> None:
    game = _game(tmp_path)
    game.play_turn("I meet Olla")
    other = CampaignSession.open(game.path, providers_factory=_providers)
    game.undo_turn()
    game.play_turn("I look around")
    assert [t.narration for t in other.history()] == ["You act: I look around"]
    assert "olla" not in other._state.entities
    other.play_turn("I wait")
    assert game.usage().turns == 2


def test_nothing_to_undo_or_a_waiting_roll_refuses(tmp_path: Path) -> None:
    game = _game(tmp_path)
    with pytest.raises(LookupError):
        game.undo_turn()
    game.play_turn("I look around")
    game.start_turn(ATTACK, throwing=True)
    with pytest.raises(TurnWaitingError):
        game.undo_turn(1)
    game.drop_waiting(2)
    assert game.waiting() is None
    with pytest.raises(LookupError):
        game.drop_waiting(2)  # pressed twice
    game.play_turn("I look around")
    with pytest.raises(LookupError):
        game.drop_waiting(2)  # finished meanwhile on another screen: it stays
    assert game.usage().turns == 2
