"""Starts for one player character, and rumors released in the listed order (D-156)."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aigm.core import Entity, GameState
from aigm.dice import Dice
from aigm.pipeline.prepared import Rumor, offered_rumor, rumor_deltas, start_rumors
from aigm.session import CampaignSession, SoloStartError, fake_providers
from aigm.session.settings import SettingPackError, load_setting_pack
from aigm.web import create_app

SETTING_SAMPLE = Path(__file__).parents[1] / "playtests" / "settings" / "brackenreach"
SOLO = """
[[starts]]
id = "lone_crossing"
title = "Alone at the ferry"
situation = "You wait alone for the ferry."
place = "east_landing"
pace = "relaxed"
solo = true
"""


def _pack(data: Path, extra: str = SOLO, top: str = "") -> Path:
    pack = shutil.copytree(SETTING_SAMPLE, data / "settings" / "brackenreach")
    toml = pack / "setting.toml"
    toml.write_text(top + toml.read_text() + extra)
    return pack


def test_a_start_may_be_solo(tmp_path: Path) -> None:
    starts = {s.id: s for s in load_setting_pack(_pack(tmp_path)).starts}
    assert starts["lone_crossing"].solo and not starts["ferry_brawl"].solo


def test_a_bad_solo_flag_is_refused(tmp_path: Path) -> None:
    with pytest.raises(SettingPackError, match="solo must be true or false"):
        load_setting_pack(_pack(tmp_path, SOLO.replace("solo = true", 'solo = "yes"')))


def _create(tmp_path: Path, *more: str) -> CampaignSession:
    return CampaignSession.create(
        tmp_path / "c.sqlite3",
        "simple_d6",
        "Ash",
        1,
        providers_factory=fake_providers,
        setting_id="brackenreach",
        data_dir=tmp_path / "data",
        start="lone_crossing",
        more_names=list(more),
    )


def test_a_solo_start_makes_a_campaign_for_one_hero_only(tmp_path: Path) -> None:
    _pack(tmp_path / "data")
    with pytest.raises(SoloStartError, match="solo start"):
        _create(tmp_path, "Bo")
    assert not (tmp_path / "c.sqlite3").exists()
    assert _create(tmp_path)._state.scene.location == "east_landing"


def _csrf(html: str) -> str:
    match = re.search(r'name="csrf" value="([^"]+)"', html)
    assert match
    return match[1]


def login(client: TestClient) -> str:
    token = _csrf(client.get("/login").text)
    client.post("/login", data={"password": "test-password", "csrf": token})
    return _csrf(client.get("/").text)


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("AIGM_PASSWORD", "test-password")
    monkeypatch.setenv("AIGM_SECRET_KEY", "a-test-signing-key")
    monkeypatch.setenv("AIGM_DATA_DIR", str(tmp_path / "campaigns"))
    monkeypatch.setenv("AIGM_CONFIG", str(tmp_path / "aigm.toml"))
    return TestClient(create_app(providers_factory=fake_providers), base_url="https://testserver")


def test_the_form_marks_a_solo_start_and_refuses_a_party(
    client: TestClient, tmp_path: Path
) -> None:
    data = tmp_path / "campaigns"
    _pack(data)
    with client:
        token = login(client)
        assert "One hero only · Brackenreach · Alone at the ferry (relaxed)" in client.get("/").text
        form = {
            "csrf": token,
            "name": "lone",
            "ruleset": "simple_d6",
            "setting": "brackenreach",
            "start": "lone_crossing",
        }
        refused = client.post("/campaigns", data={**form, "character": "Ash, Bo"})
        assert refused.status_code == 400
        assert "That start is for one hero. Enter only one character name." in refused.text
        assert not (data / "lone.sqlite3").exists()
        made = client.post("/campaigns", data={**form, "character": "Ash"}, follow_redirects=False)
        assert made.status_code == 303


MISSIONS = (
    Rumor("m1", "Free the prisoner.", "alderbank"),
    Rumor("m2", "Raid the warren.", "reedcross"),
    Rumor("m3", "Climb the tower.", "reedcross"),
)


def _talk(location: str, record: dict) -> GameState:
    state = GameState()
    state.add(Entity("mereward", "place", {"name": "Mereward", "scale": "region"}))
    for pid in ("alderbank", "reedcross"):
        state.add(Entity(pid, "place", {"name": pid, "scale": "location", "inside": "mereward"}))
    state.add(Entity("pc", "character", {"name": "Ash"}))
    state.add(Entity("osk", "character", {"name": "Osk"}))
    state.scene.location = location
    state.scene.present = ["pc", "osk"]
    state.campaign = {"rumors": record}
    return state


def test_rumors_in_order_open_one_at_a_time_without_dice() -> None:
    dice = Dice(5)
    record = start_rumors(MISSIONS, dice, in_order=True)
    assert record == {
        "order": ["m1", "m2", "m3"],
        "open": 1,
        "heard": [],
        "reached": [],
        "in_order": True,
    }
    assert dice.log == []


def test_the_next_mission_opens_only_once_the_last_site_is_reached() -> None:
    state = _talk("mereward", start_rumors(MISSIONS, Dice(5), in_order=True))
    assert offered_rumor(state, MISSIONS, ["pc"]).id == "m1"
    (delta,), _ = rumor_deltas(
        {"rumors_heard": [{"rumor": "m1", "teller": "osk"}]}, state, MISSIONS, ["pc"]
    )
    heard = delta.value["rumors"]
    assert heard["heard"] == ["m1"] and heard["open"] == 1  # m1's site isn't reached yet
    state = _talk("mereward", heard)
    assert offered_rumor(state, MISSIONS, ["pc"]) is None  # m2 waits
    state.scene.location = "alderbank"
    (delta,), _ = rumor_deltas({}, state, MISSIONS, ["pc"])
    state.campaign = {"rumors": delta.value["rumors"]}
    assert delta.value["rumors"]["open"] == 2
    assert offered_rumor(state, MISSIONS, ["pc"]).id == "m2"


def test_a_pack_may_keep_its_rumors_in_order(tmp_path: Path) -> None:
    assert load_setting_pack(_pack(tmp_path, "", "rumors_in_order = true\n")).rumors_in_order
    with pytest.raises(SettingPackError, match="rumors_in_order"):
        load_setting_pack(_pack(tmp_path / "b", "", 'rumors_in_order = "yes"\n'))
