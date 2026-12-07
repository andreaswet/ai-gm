"""The round runs in card order around the player's action (D-041): foes with a lower card
attack first, a parry or dodge then spends the action, the rest attack after."""

from __future__ import annotations

import json
import shutil
import sqlite3
from pathlib import Path

from aigm.dice import Dice
from aigm.memory import MemoryStore
from aigm.pipeline import TurnPrompts, replay
from aigm.rulesets.d20 import fight as fights
from aigm.session import CampaignSession, TurnView, WaitingView, fake_providers

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
ORC = {"kind": "character", "name": "Orc", "hp": 30, "max_hp": 30, "attack": 19, "damage": 4}


def _session(tmp_path: Path, orc_first: bool, seed: int = 5) -> CampaignSession:
    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "rules" / "sample")
    path = data / "fight.sqlite3"
    CampaignSession.create(
        path, "d20", "Wren", seed, providers_factory=fake_providers, rules_pack="sample",
        data_dir=data,
    )  # fmt: skip
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["orc"] = ORC
        state["scene"]["present"].append("orc")
        fight = fights.join(None, ["player", "orc"], ["player"], Dice(1))
        cards = {"player": 2, "orc": 1} if orc_first else {"player": 1, "orc": 2}
        state["fight"] = {**fight, "cards": cards}
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    return CampaignSession.open(path, providers_factory=fake_providers, data_dir=data)


def _labels(view: TurnView) -> list[str]:
    return [roll.label for roll in view.rolls]


def test_a_foe_with_a_higher_card_attacks_after_the_players_action(tmp_path: Path) -> None:
    session = _session(tmp_path, orc_first=False)
    view = session.press_turn("attack", "orc")
    if isinstance(view, WaitingView):  # the defence is asked after the player's own attack
        assert [r.label for r in view.turn.rolls][0] == "Blades attack"
    while isinstance(view, WaitingView):
        view = session.choose("take")
    labels = _labels(view)
    assert labels.count("Orc attack") == 1
    assert labels.index("Blades attack") < labels.index("Orc attack")


def test_a_foe_with_a_lower_card_attacks_first_and_only_once(tmp_path: Path) -> None:
    session = _session(tmp_path, orc_first=True)
    view = session.press_turn("attack", "orc")
    while isinstance(view, WaitingView):
        view = session.choose("take")
    labels = _labels(view)
    assert labels.count("Orc attack") == 1
    assert labels.index("Orc attack") < labels.index("Blades attack")


def test_a_parry_before_the_action_spends_it(tmp_path: Path) -> None:
    session = _session(tmp_path, orc_first=True)
    waiting = session.press_turn("attack", "orc")
    assert isinstance(waiting, WaitingView) and waiting.defence
    view = session.choose("parry")
    while isinstance(view, WaitingView):
        view = session.choose("take")
    labels = _labels(view)
    assert "Wren parry" in labels and "Blades attack" not in labels
    assert "used their action" in (view.outcome or "") or "parry" in (view.outcome or "")
    with MemoryStore(session.path) as store:
        (event,) = store.iter_events()
        _, _, player, before = store.load_campaign()
    assert event.action is not None and event.action.kind == "attack"
    with MemoryStore(tmp_path / "scratch.sqlite3") as scratch:
        again = replay(
            event, before, ruleset=session.ruleset, memory=scratch,
            prompts=TurnPrompts.load(), player_id=player,
        )  # fmt: skip
    assert again.event.rolls == event.rolls and again.event.resolution == event.resolution
    assert session._state.fight["reacted"] == []  # noqa: SLF001  (a new round starts clean)
