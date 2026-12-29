"""Companions who are with the party as play begins (D-434), in a land fight."""

from __future__ import annotations

import shutil
from pathlib import Path

from aigm.session import CampaignSession, fake_providers
from aigm.session.settings import load_setting_pack

PLAYTESTS = Path(__file__).parents[3] / "playtests"
START = """
[[starts]]
id = "crossing"
title = "At the ferry"
situation = "You wait for the ferry."
place = "east_landing"
people = ["{who}"]
pace = "action"
[[starts.foes]]
kind = "thug"
[[starts.companions]]
person = "{who}"
approves = "keeping your word"
disapproves = "harming the river folk"
goal = "a new boat"
"""


def test_they_fight_beside_the_hero_from_the_first_round(tmp_path: Path) -> None:
    data = tmp_path / "data"
    shutil.copytree(PLAYTESTS / "rules" / "d20_dr-sample", data / "rules" / "d20_dr-sample")
    pack = shutil.copytree(
        PLAYTESTS / "settings" / "brackenreach", data / "settings" / "brackenreach"
    )
    who, toml = load_setting_pack(pack).people[0].id, pack / "setting.toml"
    ground = "ground = { size = [60, 40], party = [[5, 20], [5, 14]], foes = [[50, 20]] }"
    place, text = 'id = "east_landing"\n', toml.read_text()
    assert text.count(place) == 1
    toml.write_text(text.replace(place, f"{place}{ground}\n") + START.format(who=who))
    session = CampaignSession.create(
        tmp_path / "c.sqlite3",
        "d20_dr",
        "Ash",
        1,
        providers_factory=fake_providers,
        setting_id="brackenreach",
        rules_pack="d20_dr-sample",
        data_dir=data,
        start="crossing",
    )
    session.play_turn("I draw my knife")
    fight = session._state.fight
    assert fight and fight["allies"] == [who] and who in fight["at"]
