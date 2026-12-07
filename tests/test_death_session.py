"""0 HP through a whole session: death rolls outside a fight, rally and save life from the
panel, the defence pause staying in step with them, and the end of the campaign (D-035)."""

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
    CampaignEndedError,
    CampaignSession,
    TurnView,
    WaitingView,
    fake_providers,
)

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
USAGE = Usage(1, 1, 0.001)
DOWN = {"hp": 0, "death": {"ok": 0, "fail": 0, "fresh": False}}


def _freeform(_text: str) -> Providers:
    return Providers(
        FakeProvider([Completion('{"kind":"freeform","params":{}}', USAGE)]),
        FakeProvider([Completion("Wren lies still.", USAGE)]),
        FakeProvider([Completion('{"deltas":[]}', USAGE)]),
    )


def _session(
    tmp_path: Path, down: dict | None = None, orc: bool = False, factory=fake_providers
) -> CampaignSession:
    """Wren (player) and Ash (pc2); Ash is changed by ``down``, and an orc may be fighting."""
    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "rules" / "sample")
    path = data / "death.sqlite3"
    CampaignSession.create(
        path, "d20", "Wren", 5, providers_factory=factory, rules_pack="sample",
        data_dir=data, more_names=["Ash"],
    )  # fmt: skip
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["pc2"].update(down or {})
        if orc:
            state["entities"]["orc"] = {
                "kind": "character", "name": "Orc", "hp": 30, "max_hp": 30,
                "attack": 19, "damage": 4,
            }  # fmt: skip
            state["scene"]["present"].append("orc")
            fight = fights.join(None, ["player", "pc2", "orc"], ["player", "pc2"], Dice(1))
            state["fight"] = {**fight, "cards": {"player": 2, "pc2": 3, "orc": 1}}
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    return CampaignSession.open(path, providers_factory=factory, data_dir=data)


def _replayed(session: CampaignSession, tmp_path: Path):
    with MemoryStore(session.path) as store:
        (event,) = store.iter_events()
        _, _, player, before = store.load_campaign()
    with MemoryStore(tmp_path / "scratch.sqlite3") as scratch:
        return event, replay(
            event, before, ruleset=session.ruleset, memory=scratch,
            prompts=TurnPrompts.load(), player_id=player,
        )  # fmt: skip


def test_a_fallen_character_rolls_for_death_on_a_turn_with_no_fight(tmp_path: Path) -> None:
    session = _session(tmp_path, DOWN, factory=_freeform)
    view = session.play_turn("I look around")
    assert [r.label for r in view.rolls if "death" in r.label] == ["Ash death roll"]
    ash = session._state.entities["pc2"].attrs  # noqa: SLF001
    assert ash["death"]["ok"] + ash["death"]["fail"] >= 1
    brief = session.narrator_input()
    assert brief is not None
    event, again = _replayed(session, tmp_path)
    assert again.event.rolls == event.rolls and again.event.resolution == event.resolution
    assert event.resolution.details["deaths"][0]["name"] == "Ash"


def test_rally_and_save_life_are_buttons_even_outside_a_fight(tmp_path: Path) -> None:
    session = _session(tmp_path, DOWN)
    panel = session.panel("player")
    assert panel is not None and [b.id for b in panel.buttons] == ["rally", "save_life"]
    assert panel.buttons[0].options == (("pc2", "Ash"),)
    assert session.panel("pc2").buttons[1].enabled is False  # Ash can't save themselves
    view = session.press_turn("rally", "pc2", actor="player")
    assert isinstance(view, TurnView)
    assert view.rolls[0].label == "Wren rally roll"
    assert any(r.label == "Ash death roll" for r in view.rolls)


def test_the_defence_pause_matches_the_rolls_the_turn_makes(tmp_path: Path) -> None:
    session = _session(tmp_path, DOWN, orc=True)
    waiting = session.press_turn("hold", actor="player")
    assert isinstance(waiting, WaitingView) and waiting.defence
    view = session.choose("parry")
    labels = [r.label for r in view.rolls]
    # The orc has the lower card: it attacks first, then the round goes on (D-041).
    assert labels.index("Orc attack") < labels.index("Wren parry") < labels.index("Ash death roll")
    event, again = _replayed(session, tmp_path)
    assert again.event.rolls == event.rolls and again.event.resolution == event.resolution


def test_the_campaign_ends_when_every_player_character_is_dead(tmp_path: Path) -> None:
    session = _session(tmp_path, {"hp": 0, "dead": True}, factory=_freeform)
    assert not session.ended
    with sqlite3.connect(session.path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["player"].update(hp=0, dead=True)
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    ended = CampaignSession.open(
        session.path, providers_factory=_freeform, data_dir=tmp_path / "data"
    )
    assert ended.ended
    with pytest.raises(CampaignEndedError):
        ended.play_turn("I wake")
    with pytest.raises(CampaignEndedError):
        ended.press_turn("hold")
    assert ended.history() == []  # the story stays readable


def test_the_last_blow_that_kills_ends_the_campaign_on_the_next_turn(tmp_path: Path) -> None:
    session = _session(tmp_path, {"hp": 0, "dead": True}, orc=True)
    with sqlite3.connect(session.path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["player"].update(hp=1, max_hp=3)
        state["entities"]["orc"].update(attack=20, damage=30)
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    session = CampaignSession.open(
        session.path, providers_factory=fake_providers, data_dir=tmp_path / "data"
    )
    waiting = session.press_turn("hold", actor="player")
    view = session.choose("take") if isinstance(waiting, WaitingView) else waiting
    assert isinstance(view, TurnView) and session.ended
    assert session._state.entities["player"].attrs["dead"] is True  # noqa: SLF001


def _moving(intent: str):
    extraction = json.dumps(
        {
            "deltas": [
                {
                    "op": "create",
                    "target": "yard",
                    "path": "",
                    "value": {"kind": "place", "name": "Courtyard", "scale": "location"},
                }
            ],
            "scene": {"location": "yard", "came_along": ["player", "pc2"]},
        }
    )

    def factory(_text: str) -> Providers:
        return Providers(
            FakeProvider([Completion(intent, USAGE)]),
            FakeProvider([Completion("Ash drags themselves to the courtyard.", USAGE)]),
            FakeProvider([Completion(extraction, USAGE)]),
        )

    return factory


def test_a_character_at_0_hp_cannot_move_the_scene_by_a_typed_freeform_turn(
    tmp_path: Path,
) -> None:
    freeform = '{"kind":"freeform","params":{},"actor":"pc2"}'
    down = _session(tmp_path / "down", DOWN, factory=_moving(freeform))
    down.play_turn("Ash walks to the courtyard", actor="pc2")
    assert down._state.scene.location is None  # noqa: SLF001
    up = _session(tmp_path / "up", factory=_moving(freeform))
    up.play_turn("Ash walks to the courtyard", actor="pc2")
    assert up._state.scene.location == "yard"  # noqa: SLF001
