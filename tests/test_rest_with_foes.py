"""No rest while a start's foes are here, and a refused rest costs no fight turn (#561)."""

from __future__ import annotations

import json
import shutil
import sqlite3
from pathlib import Path

import pytest

from aigm.ruleset import START_FOE, IntentError
from aigm.session import CampaignSession, fake_providers

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"


def _session(tmp_path: Path, **foe: object) -> CampaignSession:
    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "rules" / "sample")
    path = tmp_path / "c.sqlite3"
    CampaignSession.create(
        path, "d20", "Wren", 3, providers_factory=fake_providers, rules_pack="sample", data_dir=data
    )
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        cutpurse = {"kind": "character", "name": "Cutpurse", START_FOE: "cutpurse", **foe}
        state["entities"]["start_foe_1"] = cutpurse
        state["scene"]["present"].append("start_foe_1")
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    return CampaignSession.open(path, providers_factory=fake_providers, data_dir=data)


def _rests(session: CampaignSession) -> list[tuple[str, bool, str]]:
    panel = session.ruleset.panel("player", session._state.to_json())
    assert panel is not None
    return [(b.id, b.enabled, b.reason) for b in panel.buttons if b.id.startswith("rest_")]


def test_rest_buttons_are_greyed_while_a_start_foe_is_up(tmp_path: Path) -> None:
    session = _session(tmp_path)
    rests = _rests(session)
    assert rests and all(not on for _, on, _ in rests)
    assert {why for _, _, why in rests} == {"No rest with Cutpurse close by."}
    with pytest.raises(IntentError, match="close by"):
        session.press_turn("rest_stretch", None, None)
    assert session._state.turn == 0 and session._state.fight is None  # no turn was played


@pytest.mark.parametrize(
    "state", [{"dead": True, "hp": 0}, {"surrendered": True}, {"prisoner_of": "player"}]
)
def test_a_start_foe_out_of_the_fight_does_not_stop_a_rest(tmp_path: Path, state: dict) -> None:
    rests = _rests(_session(tmp_path, **state))
    assert rests and all(on for _, on, _ in rests)


def test_a_typed_rest_that_meets_the_foes_leaves_the_hero_their_turn(tmp_path: Path) -> None:
    session = _session(tmp_path)
    view = session.play_turn('{"kind":"rest","params":{"unit":"stretch","interrupted":false}}')
    assert view.intent_error  # refused: foes are close by
    fight = session._state.fight
    assert fight is not None and fight["round"] == 1
    assert session.turn_of() == "player"
    assert "player" not in fight.get("acted", [])
    assert not (fight.get("turn") or {}).get("action")
