"""The defence pause: a foe's hit on the player's character waits for Parry, Dodge or Take it
(D-035), and the extractor never writes harm (D-036)."""

from __future__ import annotations

import json
import shutil
import sqlite3
from pathlib import Path

import pytest

from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPrompts, replay
from aigm.rulesets.d20 import fight as fights
from aigm.session import (
    CampaignSession,
    IntentError,
    TurnView,
    WaitingView,
    fake_providers,
)

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
ORC = {"kind": "character", "name": "Orc", "hp": 30, "max_hp": 30, "attack": 19, "damage": 4}
USAGE = Usage(1, 1, 0.001)


def _session(tmp_path: Path, **orc: object) -> CampaignSession:
    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "rules" / "sample")
    path = data / "fight.sqlite3"
    CampaignSession.create(
        path, "d20", "Wren", 5, providers_factory=fake_providers, rules_pack="sample", data_dir=data
    )
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["orc"] = {**ORC, **orc}
        state["scene"]["present"].append("orc")
        fight = fights.join(None, ["player", "orc"], ["player"], Dice(1))
        state["fight"] = {**fight, "cards": {"player": 2, "orc": 1}}  # the orc acts first
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    return CampaignSession.open(path, providers_factory=fake_providers, data_dir=data)


def test_a_hit_waits_for_a_defence_and_taking_it_lands_the_blow(tmp_path: Path) -> None:
    session = _session(tmp_path)
    waiting = session.press_turn("hold")
    assert isinstance(waiting, WaitingView) and waiting.defence
    assert [c.id for c in waiting.choices] == ["parry", "dodge", "take"]
    assert session.history() == [] and session.summary().sheet["hp"] == 13
    view = session.choose(None)  # going on takes the blow
    assert isinstance(view, TurnView)
    assert 10 <= session.summary().sheet["hp"] <= 12  # a d4, less Leather's 1


def test_a_parry_rolls_in_code_and_the_turn_replays(tmp_path: Path) -> None:
    session = _session(tmp_path)
    waiting = session.press_turn("hold")
    assert isinstance(waiting, WaitingView)
    view = session.choose("parry")
    assert isinstance(view, TurnView)
    labels = [roll.label for roll in view.rolls]
    assert labels.index("Orc attack") < labels.index("Wren parry")
    with MemoryStore(session.path) as store:
        (event,) = store.iter_events()
        _, _, player, before = store.load_campaign()
    assert [p["choice"] for p in event.resolution.details["picks"]] == ["parry"]
    with MemoryStore(session.path.parent / "scratch.sqlite3") as scratch:
        again = replay(
            event,
            before,
            ruleset=session.ruleset,
            memory=scratch,
            prompts=TurnPrompts.load(),
            player_id=player,
        )
    assert again.event.rolls == event.rolls and again.event.resolution == event.resolution


def test_a_greyed_defence_cannot_be_picked(tmp_path: Path) -> None:
    session = _session(tmp_path)
    with sqlite3.connect(session.path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        del state["entities"]["player"]["weapon"]
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    session = CampaignSession.open(
        session.path, providers_factory=fake_providers, data_dir=tmp_path / "data"
    )
    waiting = session.press_turn("hold")
    assert isinstance(waiting, WaitingView)
    assert not waiting.choices[0].enabled
    with pytest.raises(IntentError, match="no weapon"):
        session.choose("parry")


def test_no_pause_when_the_foe_misses(tmp_path: Path) -> None:
    session = _session(tmp_path, attack=1)  # hits only on a natural 1: nearly never
    view = session.press_turn("hold")
    assert isinstance(view, TurnView)


def test_the_extractor_cannot_write_harm(tmp_path: Path) -> None:
    """Whatever the extractor proposes, HP, death and fled or surrendered stay in code (D-036)."""
    session = _session(tmp_path, attack=1)
    harm = json.dumps(
        {
            "deltas": [
                {"op": "set", "target": "orc", "path": "hp", "value": 0},
                {"op": "set", "target": "player", "path": "hp", "value": 0},
                {"op": "set", "target": "@fight", "path": "out", "value": {"orc": "fled"}},
                {"op": "add", "target": "@fight", "path": "prisoners", "value": "orc"},
            ]
        }
    )

    def providers(_text: str) -> Providers:
        return Providers(
            FakeProvider([Completion('{"kind":"freeform","params":{}}', USAGE)]),
            FakeProvider([Completion("The orc roars.", USAGE)]),
            FakeProvider([Completion(harm, USAGE)]),
        )

    session._providers_factory = providers  # noqa: SLF001
    session.play_turn("I wait")
    sheet = session.summary().sheet
    assert sheet["hp"] > 0 and session._state.entities["orc"].attrs["hp"] == 30  # noqa: SLF001
    fight = session._state.fight or {}  # noqa: SLF001
    assert not fight.get("out") and not fight.get("prisoners")
