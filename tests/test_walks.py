"""Walks between places on a map to scale take time, and may meet someone (D-335)."""

import json
import shutil
from pathlib import Path

import pytest

from aigm.core.clock import clock_label
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.pipeline import Providers
from aigm.pipeline.sites import told_deltas
from aigm.pipeline.walks import walk_miles, walk_time
from aigm.rulesets.d20 import CLOCK_UNITS
from aigm.rulesets.d20_dr import with_rules_pack
from aigm.rulesets.d20_dr.sheet import DAY, HOUR
from aigm.rulesets.simple_d6 import SimpleD6
from aigm.session import CampaignSession, fake_providers
from aigm.session.settings import SettingPackError, load_setting_pack

SAMPLE = Path(__file__).parents[1] / "playtests" / "settings" / "brackenreach"
RULES = SAMPLE.parents[1] / "rules" / "d20_dr-sample"
DR = with_rules_pack(RULES)
AT = "position = { x = 56, y = 33 }\n"
"""The region's own place on the picture; its map goes after it."""
MEETS = """
[[encounters]]
region = "mereward"
always = true
rows = [{ text = "Owls hunt.", when = "night" }, { text = "Larks sing.", when = "day" }]
"""


def _data(tmp_path: Path, size: str = "size_miles = [20, 10]\n", extra: str = "") -> Path:
    pack = shutil.copytree(SAMPLE, tmp_path / "data" / "settings" / "brackenreach")
    shutil.copytree(RULES, tmp_path / "data" / "rules" / "sample")
    toml = pack / "setting.toml"
    text = toml.read_text()
    assert AT in text
    toml.write_text(text.replace(AT, f'{AT}map = "map.png"\n{size}', 1) + extra)
    return tmp_path / "data"


def _game(tmp_path: Path, data: Path, seed: int = 1) -> CampaignSession:
    path = tmp_path / "c.sqlite3"
    CampaignSession.create(
        path,
        "d20_dr",
        "Ann",
        seed,
        providers_factory=fake_providers,
        setting_id="brackenreach",
        rules_pack="sample",
        data_dir=data,
    )
    return CampaignSession.open(path, providers_factory=fake_providers, data_dir=data)


def _go(game_path: Path, data: Path, intent: str, to: str) -> tuple[CampaignSession, str]:
    """One turn whose player goes to a place; the session, and what the narrator was sent."""
    usage = Usage(0, 0, 0.0)
    narrator = FakeProvider([Completion("They go.", usage)] * 3)
    report = json.dumps({"deltas": [], "scene": {"location": to, "came_along": []}})

    def scripted(_text: str) -> Providers:
        return Providers(
            FakeProvider([Completion(intent, usage)] * 3),
            narrator,
            FakeProvider([Completion(report, usage)] * 3),
        )

    game = CampaignSession.open(game_path, providers_factory=scripted, data_dir=data)
    game.play_turn("I walk on.")
    return game, "\n".join(str(m) for call in narrator.calls for m in call.messages)


GOES = '{"kind":"freeform","goes_to":"reedcross","foes":[],"surprise":[]}'


def test_a_walk_is_measured_on_a_map_to_scale(tmp_path: Path) -> None:
    state = _game(tmp_path, _data(tmp_path))._state
    assert walk_miles(state, "alderbank", "reedcross") == pytest.approx(8.5, abs=0.01)
    assert walk_miles(state, "east_landing", "reedcross") == pytest.approx(8.5, abs=0.01)
    assert walk_miles(state, "alderbank", "east_landing") is None  # no way worth counting
    assert walk_miles(state, "alderbank", None) is None
    assert walk_time(DR, state, "alderbank", "reedcross") == 4 * HOUR
    assert walk_time(SimpleD6(), state, "alderbank", "reedcross") == 0
    state.entities["reedcross"].attrs["by_boat"] = True
    assert walk_time(DR, state, "alderbank", "reedcross") == 0
    del state.entities["reedcross"].attrs["by_boat"]
    state.entities["mereward"].attrs.pop("size_miles")
    assert walk_time(DR, state, "alderbank", "reedcross") == 0


def test_a_short_walk_takes_an_hour() -> None:
    assert DR.walk_time(0.2) == HOUR and DR.walk_time(5) == 2 * HOUR


def test_the_day_has_six_parts_and_others_keep_theirs() -> None:
    units = DR.clock_units()
    parts = [clock_label(n * 4 * HOUR, units) for n in range(6)]
    assert parts[0] == "Day 1, morning" and parts[-1] == "Day 1, late night"
    assert clock_label(DAY, units) == "Day 2, morning"
    assert clock_label(CLOCK_UNITS[-1].size - 1, CLOCK_UNITS) == "Day 1, night"


def test_walking_there_moves_the_clock_once_and_the_story_says_so(tmp_path: Path) -> None:
    data = _data(tmp_path, extra=MEETS)
    _game(tmp_path, data)
    game, sent = _go(tmp_path / "c.sqlite3", data, GOES, "reedcross")
    assert game._state.scene.location == "reedcross" and game._state.clock == 4 * HOUR
    assert "The way to Reedcross takes 4 hours on foot." in sent
    assert "Day 1, midday" in sent and "The time now, kept by code: Day 1, morning." in sent
    assert game.latest().walk == "4 hours on foot"
    game, _ = _go(tmp_path / "c.sqlite3", data, '{"kind":"freeform"}', "reedcross")
    assert game._state.clock == 4 * HOUR and game.latest().walk == ""  # they stayed
    again = CampaignSession.open(
        tmp_path / "c.sqlite3", providers_factory=fake_providers, data_dir=data
    )
    assert again._state == game._state


def test_now_and_then_someone_is_on_the_way(tmp_path: Path) -> None:
    data = _data(tmp_path, extra=MEETS)
    met = []
    for seed in range(1, 13):
        (tmp_path / "c.sqlite3").unlink(missing_ok=True)
        _game(tmp_path, data, seed)
        _, sent = _go(tmp_path / "c.sqlite3", data, GOES, "reedcross")
        assert "Owls hunt." not in sent  # they set out in the morning
        met.append("Larks sing." in sent)
    assert 0 < sum(met) < 12


def test_a_table_with_nothing_for_the_hour_still_brings_someone(tmp_path: Path) -> None:
    data = _data(tmp_path, extra=MEETS.replace("Larks sing.", "Bats fly.").replace("day", "night"))
    told = []
    for seed in range(1, 13):
        (tmp_path / "c.sqlite3").unlink(missing_ok=True)
        _game(tmp_path, data, seed)
        _, sent = _go(tmp_path / "c.sqlite3", data, GOES, "reedcross")
        assert "Owls hunt." not in sent and "Bats fly." not in sent
        told.append(sent.count("The party meets someone or something now."))
    assert 0 < sum(told) < 12 and set(told) == {0, 1}


def test_the_map_tab_says_how_long_the_walk_is(tmp_path: Path) -> None:
    game = _game(tmp_path, _data(tmp_path))
    view = game.map_view()
    assert view is not None
    assert {p.id: p.walk for p in view.points} == {
        "alderbank": "",
        "east_landing": "",
        "reedcross": "4 hours on foot",
    }


def test_a_hidden_place_goes_on_the_map_once_it_is_named(tmp_path: Path) -> None:
    data = _data(tmp_path)
    toml = data / "settings" / "brackenreach" / "setting.toml"
    toml.write_text(
        toml.read_text().replace('id = "reedcross"', 'id = "reedcross"\nhidden = true', 1)
    )
    game = _game(tmp_path, data)
    view = game.map_view()
    assert view is not None and "reedcross" not in {p.id for p in view.points}
    named = told_deltas(game._state, "She points down the bank, toward Reedcross.")
    assert [d.target for d in named] == ["reedcross"]
    assert told_deltas(game._state, "She points down the bank.") == []


def test_a_campaign_can_start_at_a_hidden_place(tmp_path: Path) -> None:
    data = _data(tmp_path)
    toml = data / "settings" / "brackenreach" / "setting.toml"
    toml.write_text(
        toml.read_text().replace('id = "alderbank"', 'id = "alderbank"\nhidden = true', 1)
    )
    view = _game(tmp_path, data).map_view()
    assert view is not None and view.marker is not None
    assert view.marker.id == "alderbank"


def test_hidden_is_yes_or_no(tmp_path: Path) -> None:
    data = _data(tmp_path, 'hidden = "yes"\n')
    with pytest.raises(SettingPackError, match="hidden must be true or false"):
        load_setting_pack(data / "settings" / "brackenreach")


@pytest.mark.parametrize("size", ["[20]", "[20, 0]", '"far"', "20"])
def test_a_size_is_two_lengths_in_miles(tmp_path: Path, size: str) -> None:
    data = _data(tmp_path, f"size_miles = {size}\n")
    with pytest.raises(SettingPackError, match="miles across and down"):
        load_setting_pack(data / "settings" / "brackenreach")


def test_a_place_needs_a_boat_or_not(tmp_path: Path) -> None:
    data = _data(tmp_path, 'by_boat = "yes"\n')
    with pytest.raises(SettingPackError, match="by_boat must be true or false"):
        load_setting_pack(data / "settings" / "brackenreach")


def test_a_size_needs_a_map(tmp_path: Path) -> None:
    pack = _data(tmp_path) / "settings" / "brackenreach"
    toml = pack / "setting.toml"
    toml.write_text(toml.read_text().replace('map = "map.png"\n', "", 1))
    with pytest.raises(SettingPackError, match="needs a map"):
        load_setting_pack(pack)


def test_the_rules_catch_up_with_the_hour(tmp_path: Path) -> None:
    """A dawn on the way ends summons and renews luck before the next
    action, and the narrator hears of it (D-341)."""
    data = _data(tmp_path)
    path = tmp_path / "c.sqlite3"
    game = _game(tmp_path, data)
    state = game._state
    state.clock = DAY - HOUR
    state.entities["player"].attrs |= {"features": ["cat luck"], "_dawn": 0, "luck": 0}
    hand = {"name": "Grave hand", "companion": True, "_summoned": {"by": "player", "until": DAY}}
    state.entities["hand"] = type(state.entities["player"])("hand", "character", hand)
    state.scene.present.append("hand")
    with game._open() as store:
        store.replace_initial_state(state)
    game, _ = _go(path, data, GOES, "reedcross")
    now = game._state
    assert now.clock > DAY and "hand" not in now.scene.present
    luck = now.entities["player"].attrs["luck"]
    assert luck >= 1
    notes = ["Grave hand is gone with the dawn.", f"Ann has {luck} luck today."]
    with game._open() as store:
        (event,) = store.recent_events(1)
    assert event.resolution is not None and event.resolution.details["hour_brought"] == notes
    again, sent = _go(path, data, '{"kind":"freeform"}', now.scene.location or "")
    assert f"heard of it yet: {' '.join(notes)}" in sent
    assert again._state.entities["player"].attrs["luck"] == luck  # rolled once a day


def test_what_hurts_waits_for_the_upkeep() -> None:
    hero = {"kind": "character", "name": "Ann", "hp": 5, "_dawn": 0}
    state = {
        "entities": {"player": {**hero, "features": ["cat luck", "rot"]}},
        "scene": {"present": ["player"]},
        "clock": DAY,
    }
    assert DR.catch_up(state, Dice(1)) is None
    later = DR.upkeep(state, Dice(1))
    assert later is not None and "did not feed" in later.details["notes"][0]
