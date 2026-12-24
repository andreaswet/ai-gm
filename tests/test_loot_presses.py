"""Looting a beaten ship is settled by the rules at once, and told once (D-305)."""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_d20_dr_voyage import SAMPLE
from test_round_telling import Models

from aigm.session import CampaignSession
from aigm.web import create_app

LOOT = (("prize:cargo", "all"), ("prize:cabin", None), ("prize:crew", None))
PAPERS, CAPTURED = "just searched a captain's cabin", "just taken the surviving crew"


@pytest.fixture
def data(tmp_path: Path) -> Path:
    shutil.copytree(SAMPLE, tmp_path / "rules" / SAMPLE.name)
    return tmp_path


def _game(data: Path, models: Models) -> CampaignSession:
    """The Raven lies taken beside Ann's ship, laden."""
    path = data / "prize.sqlite3"
    given = {"providers_factory": models, "data_dir": data}
    CampaignSession.create(path, "d20_dr", "Ann", 3, rules_pack=SAMPLE.name, **given)
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        entities = state["entities"]
        ship = {"type": "cog", "hp": 30, "crew": 9, "food": 5, "water": 5, "rum": 5, "cargo": 0}
        prize = {**ship, "cargo": 3, "hold": {"Barley": 2, "Bog amber": 1}, "broken": True}
        area = {"kind": "place", "scale": "area", "inside": "sea"}
        entities["sea"] = {"kind": "place", "name": "The sea", "scale": "region"}
        entities["gull"] = {**area, "name": "The Gull", "ship": {**ship, "boarded": "raven"}}
        entities["raven"] = {**area, "name": "The Raven", "ship": {**prize, "boarded": "gull"}}
        entities["raven"]["in_sight_of"] = "gull"
        state["scene"] |= {"location": "gull"}
        entities["player"] |= {"own_ship": "gull", "captain": True, "coins": {"silver": 10}}
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    session = CampaignSession.open(path, **given)
    session.play_turn("I look around.")
    return session


def _ann(session: CampaignSession) -> dict:
    who = session._state.pcs(session._player_id)[0]  # noqa: SLF001
    return session._state.entities[who].attrs  # noqa: SLF001


def _loot(session: CampaignSession) -> None:
    for button, option in LOOT:
        view = session.press_turn(button, option)
        assert view.pressed and view.result and view.slip and not view.narration
        assert not session.telling_due()


@pytest.mark.parametrize("last", ["cast_off", "scuttle", "typed"])
def test_looting_waits_for_the_choice_that_ends_it(data: Path, last: str) -> None:
    models = Models()
    session = _game(data, models)
    told = len(models.briefs())
    _loot(session)
    assert len(models.briefs()) == told
    session = CampaignSession.open(  # what is still to be told is read from the saved turns
        data / "prize.sqlite3", providers_factory=models, data_dir=data
    )
    assert not session.telling_due()
    if last == "typed":
        view = session.play_turn("I wave.")
    else:
        view = session.press_turn(f"prize:{last}", {"cast_off": "adrift", "scuttle": "yes"}[last])
    assert view.narration
    brief = models.briefs()[-1]
    assert brief.count(PAPERS) == brief.count(CAPTURED) == 1
    assert "In the cabin of The Raven" in brief and "Moved to the hold of The Gull" in brief
    assert [s.turn for s in session.latest_turns(1)[0].steps] == [2, 3, 4]
    session.play_turn("I look at the horizon.")
    assert PAPERS not in models.briefs()[-1] and CAPTURED not in models.briefs()[-1]


def test_what_was_found_is_not_added_again_when_it_is_told(data: Path) -> None:
    models = Models()
    session = _game(data, models)
    _loot(session)
    had = _ann(session)
    (paper,) = (item for item in had["items"] if item.endswith("from The Raven"))
    assert had["coins"]["silver"] > 10
    who = session._state.pcs(session._player_id)[0]  # noqa: SLF001
    row = {"id": who, "change": "gained"}
    silver = {**row, "item": "silver", "count": had["coins"]["silver"] - 10}
    models.extracted = {"deltas": [], "items": [{**row, "item": paper, "count": 1}, silver]}
    session.press_turn("prize:cast_off", "adrift")
    now = _ann(session)
    assert now["items"][paper] == 1 and now["coins"] == had["coins"]


def test_the_page_shows_the_strip_and_keeps_the_panel(
    data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _game(data, Models())
    monkeypatch.setenv("AIGM_PASSWORD", "pw")
    monkeypatch.setenv("AIGM_SECRET_KEY", "key")
    monkeypatch.setenv("AIGM_DATA_DIR", str(data))
    app = create_app(providers_factory=Models())
    with TestClient(app, base_url="https://testserver") as client:
        page = client.get("/login")
        token = re.search(r'name="csrf" value="([^"]+)"', page.text)[1]
        client.post("/login", data={"password": "pw", "csrf": token})
        page = client.get("/campaigns/prize")
        token = re.search(r'name="csrf" value="([^"]+)"', page.text)[1]
        sent = {"csrf": token, "button": "prize:cabin", "after": "1"}
        back = client.post("/campaigns/prize/press", data=sent, follow_redirects=False)
        assert back.headers["location"].endswith("#rest")
        page = client.get("/campaigns/prize").text
    latest = page.split('id="latest-turn"')[1].split("</article>")[0]
    assert "an unread " in latest
    assert 'id="done"' not in page and 'id="roll-show"' not in page and 'id="tell"' not in page
    assert 'value="prize:crew"' in page and 'value="prize:cabin"' not in page
