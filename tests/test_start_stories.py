"""A start may carry its own story: background, rumors in order, no goal (D-161)."""

from __future__ import annotations

import shutil
from dataclasses import replace
from pathlib import Path

import pytest

from aigm.pipeline.prepared import heard_rumors
from aigm.session import CampaignSession, fake_providers
from aigm.session.settings import START_KEY, SettingPackError, load_setting_pack

SETTING_SAMPLE = Path(__file__).parents[1] / "playtests" / "settings" / "brackenreach"
TOP = 'background = "The river cult hunts the crown."\n'
STORY = """
[[starts]]
id = "lone_errand"
title = "The hermit's errands"
situation = "A hermit waits for you at the landing."
place = "east_landing"
pace = "relaxed"
solo = true
background = "A hermit sends one hero on errands, one after another."
rumors = ["m2", "m1"]
goal = false

[[rumors]]
id = "m1"
text = "First errand."
site = "alderbank"

[[rumors]]
id = "m2"
text = "Second errand, told first."
site = "reedcross"

[[rumors]]
id = "tale"
text = "A tale anyone might tell."
site = "mereward"

[goal]
item = "crown piece"
pieces = 2
given = 1
sites = ["alderbank", "reedcross"]

[[omens]]
text = "A cold wind."
"""


def _pack(data: Path, story: str = STORY) -> Path:
    pack = shutil.copytree(SETTING_SAMPLE, data / "settings" / "brackenreach")
    toml = pack / "setting.toml"
    toml.write_text(TOP + toml.read_text() + story)
    return pack


def _create(tmp_path: Path, start: str) -> CampaignSession:
    return CampaignSession.create(
        tmp_path / f"{start}.sqlite3",
        "simple_d6",
        "Ash",
        1,
        providers_factory=fake_providers,
        setting_id="brackenreach",
        data_dir=tmp_path / "data",
        start=start,
    )


def test_a_start_reads_its_own_story(tmp_path: Path) -> None:
    starts = {s.id: s for s in load_setting_pack(_pack(tmp_path)).starts}
    story = starts["lone_errand"]
    assert story.rumors == ("m2", "m1") and not story.goal and story.own_story
    assert not starts["ferry_brawl"].own_story


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (('rumors = ["m2", "m1"]', 'rumors = ["m9"]'), "rumors names no rumor m9"),
        (("goal = false", 'goal = "no"'), "goal must be true or false"),
        (('rumors = ["m2", "m1"]', 'rumors = ["m1", "m1"]'), "rumors must not repeat"),
    ],
)
def test_a_bad_story_is_refused(tmp_path: Path, change: tuple[str, str], problem: str) -> None:
    with pytest.raises(SettingPackError, match=problem):
        load_setting_pack(_pack(tmp_path, STORY.replace(*change)))


def test_the_story_start_plays_its_own_background_rumors_and_no_goal(tmp_path: Path) -> None:
    _pack(tmp_path / "data")
    session = _create(tmp_path, "lone_errand")
    state = session._state
    assert state.campaign[START_KEY] == "lone_errand"
    assert state.campaign["rumors"]["order"] == ["m2", "m1"]
    assert state.campaign["rumors"]["in_order"] and "goal" not in state.campaign
    assert "crown piece" not in str(state.entities["player"].attrs)
    setting = session.setting
    assert setting.background.startswith("A hermit") and setting.goal is None
    assert not setting.omens and [r.id for r in setting.rumors] == ["m2", "m1"]
    reopened = CampaignSession.open(
        tmp_path / "lone_errand.sqlite3",
        providers_factory=fake_providers,
        data_dir=tmp_path / "data",
    )
    assert reopened.setting.background.startswith("A hermit")
    assert reopened.setting.goal is None


def test_other_starts_leave_out_the_rumors_a_start_claims(tmp_path: Path) -> None:
    _pack(tmp_path / "data")
    session = _create(tmp_path, "ferry_brawl")
    state = session._state
    assert START_KEY not in state.campaign
    assert state.campaign["rumors"]["order"] == ["tale"]
    assert "in_order" not in state.campaign["rumors"]
    assert session.setting.background == "The river cult hunts the crown."
    assert session.setting.goal is not None and session.setting.omens
    assert heard_rumors(state, session.setting.rumors) == []


def test_a_start_with_only_a_background_still_leaves_out_claimed_rumors(tmp_path: Path) -> None:
    pack = load_setting_pack(_pack(tmp_path))
    starts = tuple(
        replace(s, background="Other.") if s.id == "ferry_brawl" else s for s in pack.starts
    )
    pack = replace(pack, starts=starts)
    seen = pack.for_start("ferry_brawl")
    assert seen.background == "Other." and [r.id for r in seen.rumors] == ["tale"]
