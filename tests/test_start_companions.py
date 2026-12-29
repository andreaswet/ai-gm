"""Companions who are with the party as play begins (D-434)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from aigm.pipeline.companions import bond
from aigm.pipeline.minds import knows_player
from aigm.pipeline.relations import relationship
from aigm.session import CampaignSession, fake_providers
from aigm.session.settings import SettingPackError, load_setting_pack

SETTING_SAMPLE = Path(__file__).parents[1] / "playtests" / "settings" / "brackenreach"
START = """
[[starts]]
id = "crossing"
title = "At the ferry"
situation = "You wait for the ferry."
place = "east_landing"
people = ["{who}"]
pace = "relaxed"
[[starts.companions]]
person = "{who}"
approves = "keeping your word"
disapproves = "harming the river folk"
goal = "a new boat"
"""


def _pack(data: Path, change: tuple[str, str] = ("", "")) -> Path:
    who = load_setting_pack(SETTING_SAMPLE).people[0].id
    pack = shutil.copytree(SETTING_SAMPLE, data / "settings" / "brackenreach")
    toml = pack / "setting.toml"
    toml.write_text(toml.read_text() + START.format(who=who).replace(*change))
    return pack


def test_a_start_gives_the_party_a_companion(tmp_path: Path) -> None:
    pack = load_setting_pack(_pack(tmp_path / "data"))
    who = pack.people[0].id
    session = CampaignSession.create(
        tmp_path / "c.sqlite3",
        "simple_d6",
        "Ash",
        1,
        providers_factory=fake_providers,
        setting_id="brackenreach",
        data_dir=tmp_path / "data",
        start="crossing",
    )
    assert who in session._state.scene.present
    assert bond(session._state, who) == {
        "agreed_by": "player",
        "approves": "keeping your word",
        "disapproves": "harming the river folk",
        "goal": "a new boat",
        "step": 0,
    }
    assert knows_player(session._state, who) == "name"
    assert (relationship(session._state, who) or {})["score"] > 0
    assert "companion" not in pack.people[0].attrs  # the pack itself stays as it was


@pytest.mark.parametrize(
    ("change", "why"),
    [
        (('goal = "a new boat"', ""), "need 1 to 20 words"),
        (('goal = "a new boat"', f'goal = "{"far " * 21}"'), "need 1 to 20 words"),
        (
            ("[[starts.companions]]\nperson = ", '[[starts.companions]]\nperson = "nobody" #'),
            "once",
        ),
        (('goal = "a new boat"', 'goal = "a new boat"\nhp = 9'), "unknown fields"),
        (("[[starts.companions]]", "[starts.companions]"), "list of tables"),
    ],
)
def test_a_bad_companion_is_refused(tmp_path: Path, change: tuple[str, str], why: str) -> None:
    with pytest.raises(SettingPackError, match=why):
        load_setting_pack(_pack(tmp_path, change))
