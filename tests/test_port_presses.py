"""Business in port is settled by the rules at once and told with the next turn (D-294)."""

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


@pytest.fixture
def data(tmp_path: Path) -> Path:
    shutil.copytree(SAMPLE, tmp_path / "rules" / SAMPLE.name)
    return tmp_path


def _game(data: Path, models: Models) -> CampaignSession:
    """Ann's ship lies in port with cargo, and she has silver."""
    path = data / "port.sqlite3"
    given = {"providers_factory": models, "data_dir": data}
    CampaignSession.create(path, "d20_dr", "Ann", 3, rules_pack=SAMPLE.name, **given)
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        entities = state["entities"]
        ship = {"type": "cog", "hp": 30, "crew": 9, "food": 5, "water": 5, "rum": 5, "cargo": 3}
        ship["hold"] = {"Barley": 2, "Bog amber": 1}
        place = {"kind": "place", "scale": "location"}
        entities["sea"] = {**place, "name": "The sea", "scale": "region"}
        entities["isle"] = {**place, "name": "Port Rot", "inside": "sea"}
        entities["gull"] = {
            **{**place, "name": "The Gull", "scale": "area"},
            **{"inside": "isle", "ship": ship},
        }
        entities["olla"] = {"kind": "character", "name": "Olla", "inside": "gull"}
        state["scene"] |= {"location": "gull", "present": [*state["scene"]["present"], "olla"]}
        ann = entities["player"]
        ann |= {"own_ship": "gull", "captain": True, "coins": {"silver": 1000}}
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    session = CampaignSession.open(path, **given)
    session.play_turn("I look around.")
    return session


def _silver(session: CampaignSession) -> int:
    who = session._state.pcs(session._player_id)[0]  # noqa: SLF001
    return session._state.entities[who].attrs["coins"]["silver"]  # noqa: SLF001


def test_sales_and_stores_wait_for_the_next_told_turn(data: Path) -> None:
    models = Models()
    session = _game(data, models)
    told = len(models.briefs())
    for button, option in (("port:sell", "*"), ("port:stores", "10")):
        view = session.press_turn(button, option)
        assert view.pressed and view.result and not view.narration
        assert not session.telling_due()
    assert len(models.briefs()) == told and _silver(session) > 1000
    session.play_turn("I walk along the quay.")
    brief = models.briefs()[-1]
    assert "Ann sells cargo; The Gull takes on stores." in brief
    assert "480" not in brief.split("## Resolution brief")[1].split("Ann carries")[0]
    assert [s.turn for s in session.latest_turns(1)[0].steps] == [2, 3]


def test_a_sale_sets_no_limit_on_what_a_later_turn_pays(data: Path) -> None:
    models = Models()
    session = _game(data, models)
    who = session._state.pcs(session._player_id)[0]  # noqa: SLF001
    session.press_turn("port:sell", "*")
    after_sale = _silver(session)
    paid = {"id": who, "item": "silver", "count": 50, "change": "gained", "from": "olla"}
    models.extracted = {"deltas": [], "items": [paid]}
    session.play_turn("I collect the harbour master's reward.")
    assert _silver(session) == after_sale + 50


def test_mending_takes_days_and_is_told_at_once(data: Path) -> None:
    models = Models()
    session = _game(data, models)
    (mend,) = (b for b in session.panel().buttons if b.id == "port:mend")
    assert mend.roll and any(mend.option_rolls)  # no chance to hit wipes the prices (D-280)
    view = session.press_turn("port:mend", mend.options[0][0])
    assert view.narration and not view.result


def test_the_page_comes_back_to_the_open_drawer(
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
        page = client.get("/campaigns/port")
        assert 'id="done"' not in page.text
        token = re.search(r'name="csrf" value="([^"]+)"', page.text)[1]
        sent = {"csrf": token, "button": "port:sell", "option": "*", "after": "1"}
        back = client.post("/campaigns/port/press", data=sent, follow_redirects=False)
        assert back.headers["location"].endswith("#rest")
        page = client.get("/campaigns/port").text
        done = re.search(r'id="done"[^>]*>(.*?)</p>', page, re.DOTALL)[1]
        assert re.sub(r"<[^>]+>", "", done) == "Sold 3 slots · 480 silver"
