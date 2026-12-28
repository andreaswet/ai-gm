"""The weather by climate, month and hour (D-413)."""

import json
import math
import sqlite3
from dataclasses import asdict
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_api import sign_in, state_of
from test_web import ACTION

from aigm.core.clock import clock_days
from aigm.core.weather import BLOCK, Climate, _between, load_climates, made, sky_at, weather_at
from aigm.pipeline import Providers
from aigm.ruleset import ClockUnit
from aigm.rulesets.simple_d6 import SimpleD6
from aigm.session import CampaignSession, fake_providers
from aigm.session.settings import SettingPackError, load_setting_pack

WET = [0, 0, 0, 0, 8, 15, 15, 15, 15, 8, 0, 0]
TOML = f"""
[wet_summer]
name = "Wet summer"
wind = {[4] * 12}
wind_from = {[350, 10] * 6}
sways = 20
[wet_summer.share]
storm = {WET}
[wet_summer.hours]
fair = 5
storm = 2
[wet_summer.day]
storm = [0.5, 0.5, 2, 1]
"""
JANUARY, JULY = 0, 181


def climate(tmp_path: Path, text: str = TOML) -> Climate:
    (tmp_path / "climates.toml").write_text(text)
    errors: list[str] = []
    found = load_climates(tmp_path, errors)
    assert errors == []
    return found["wet_summer"]


def hours(of: Climate, place: str, first_day: int, days: int = 40, seed: int = 1) -> list:
    return [weather_at(of, place, seed, h / 24, first_day) for h in range(days * 24)]


def test_the_same_hour_always_has_the_same_weather(tmp_path):
    wet = climate(tmp_path)
    late = weather_at(wet, "cove", 7, 123.4, JULY)
    assert late == weather_at(wet, "cove", 7, 123.4, JULY)
    here, there, other = (
        [w.kind for w in hours(wet, place, JULY, 20, seed)]
        for place, seed in (("cove", 7), ("cape", 7), ("cove", 8))
    )
    assert here != there and here != other


def test_the_months_and_the_hours_keep_their_shares(tmp_path):
    wet = climate(tmp_path)
    summer = [
        (h % 24, w.kind == "storm")
        for seed in range(8)
        for h, w in enumerate(hours(wet, "cove", JULY, 30, seed))
    ]
    assert 0.11 < sum(s for _, s in summer) / len(summer) < 0.19
    after, night = (sum(s for h, s in summer if low <= h < low + 6) for low in (13, 1))
    assert after > 1.2 * night
    winter = hours(wet, "cove", JANUARY, 60)
    assert {w.kind for w in winter} == {"fair"}


def test_weather_changes_gradually_even_where_drawing_starts_anew(tmp_path):
    wet = climate(tmp_path)
    step = 1 / 24 / 60  # a minute
    for seed in range(8):
        seen = [weather_at(wet, "cove", seed, i * step, JULY) for i in range(2 * 24 * 60)]
        for name in ("cover", "storm", "rain", "wind"):
            values = [getattr(w, name) for w in seen]
            assert max(abs(a - b) for a, b in zip(values, values[1:], strict=False)) < 0.03, name
    changed = 0
    for n in range(1, 30):  # around the hour where a new block of days is drawn
        edge = [weather_at(wet, "cove", 3, BLOCK * n + i * step, JULY - 9) for i in range(-3, 4)]
        changed += edge[0].kind != edge[-1].kind
        for name in ("cover", "wind", "wet"):
            values = [getattr(w, name) for w in edge]
            assert max(abs(a - b) for a, b in zip(values, values[1:], strict=False)) < 0.07, name
    assert changed


def test_opposite_winds_turn_through_the_same_side():
    one, other = made("fair", 0.2, 126), made("fair", 0.2, 306)
    assert _between(one, other, 0.5).wind_from == _between(other, one, 0.5).wind_from == 216


def test_a_norther_blows_from_the_north(tmp_path):
    cold = climate(
        tmp_path, TOML.replace("storm =", "norther =").replace("sways = 20", "sways = 85")
    )
    sides = {
        weather_at(cold, "cove", seed, h / 24 + 0.02, JULY).wind_from
        for seed in range(4)
        for h, now in enumerate(hours(cold, "cove", JULY, 40, seed))
        if {now.kind, weather_at(cold, "cove", seed, h / 24 + 0.04, JULY).kind} == {"norther"}
        and weather_at(cold, "cove", seed, h / 24 - 0.03, JULY).kind == "norther"
    }
    assert len(sides) > 20 and all(side >= 320 or side <= 20 for side in sides)


def test_ground_stays_wet_after_rain_and_then_dries(tmp_path):
    seen = hours(climate(tmp_path), "cove", JULY)
    assert all(0 <= value <= 1 for w in seen for k, value in asdict(w).items() if k in ("wet",))
    after = [b for a, b in zip(seen, seen[1:], strict=False) if a.rain > 0.8 and not b.rain]
    assert after and all(w.wet > 0.2 for w in after)
    assert any(w.wet < 0.05 for w in seen)


def test_squalls_come_with_rain_and_move_without_jumps(tmp_path):
    wet = climate(tmp_path)
    step = 1 / 24 / 60  # a minute
    # Past day 10, where drawing starts anew.
    seen = [sky_at(wet, "cove", 3, 6 + i * step, JULY) for i in range(6 * 24 * 60)]
    assert seen[500] == sky_at(wet, "cove", 3, 6 + 500 * step, JULY)
    assert all(squalls for weather, squalls in seen if weather.kind == "storm")
    assert any(not squalls for _, squalls in seen)
    for (_, before), (_, after) in zip(seen, seen[1:], strict=False):
        old, new = ({q.id: q for q in squalls} for squalls in (before, after))
        for sid in old.keys() | new.keys():
            a, b = old.get(sid), new.get(sid)
            assert abs((a.strength if a else 0) - (b.strength if b else 0)) < 0.02
            if a and b:  # no faster than 50 km an hour
                assert math.hypot(a.east - b.east, a.north - b.north) < 0.9
                assert (a.size, a.storm) == (b.size, b.storm)


def test_a_squall_passes_over_the_region_downwind(tmp_path):
    wet = climate(tmp_path)
    paths: dict[str, list] = {}
    for i in range(20 * 24 * 12):
        weather, squalls = sky_at(wet, "cove", 5, i / 24 / 12, JULY)
        for squall in squalls:
            if squall.id.endswith("-0"):
                paths.setdefault(squall.id, []).append((squall, weather.kind))
    paths = {  # only those seen from beginning to end
        sid: path for sid, path in paths.items() if path[0][0].strength < 0.1 > path[-1][0].strength
    }
    nearest = [
        min(path, key=lambda q: math.hypot(q[0].east, q[0].north)) for path in paths.values()
    ]
    assert len(nearest) > 5
    assert all(math.hypot(q.east, q.north) < 3 and kind == "storm" for q, kind in nearest)
    # The wind is northerly in this climate, so squalls end south of where they began.
    assert all(path[-1][0].north < path[0][0].north for path in paths.values() if len(path) > 12)


def test_a_squall_is_seen_three_hours_ahead_and_keeps_its_course(tmp_path):
    wet, warnings = climate(tmp_path), []
    paths: dict[str, list] = {}
    for i in range(25 * 24 * 12):
        for squall in sky_at(wet, "cove", 5, i / 24 / 12, JULY)[1]:
            paths.setdefault(squall.id, []).append((i / 12, squall))
    for path in paths.values():
        (first, a), (last, b) = path[0], path[-1]
        gone, course = (last - first) * a.speed, math.radians(a.heading)
        assert abs(b.east - a.east - gone * math.sin(course)) < 0.02 * gone + 0.2
        assert abs(b.north - a.north - gone * math.cos(course)) < 0.02 * gone + 0.2
        full = [hour for hour, squall in path if squall.strength == 1]
        if first and full:
            warnings.append(full[0] - first)
    assert len(warnings) > 20
    assert all(2.8 < hours < 3.01 for hours in warnings), warnings


def test_the_words_match_the_numbers():
    assert made("storm", 0.2, 45).text == "a thunderstorm, a fresh wind from the north-east"
    assert made("fair", 0.0, 90).text == "fair, hardly any wind"
    assert made("fair", 1.0, 359).wind_from == 359


def test_days_are_counted_from_midnight():
    units = (ClockUnit("hour", 1), ClockUnit("day", 24))
    assert clock_days(0, units) == 0.25  # a game's day begins in the morning
    assert clock_days(30, units) == 1.5
    assert clock_days(30, ()) is None


@pytest.mark.parametrize(
    ("old", "new", "why"),
    [
        ('name = "Wet summer"', "", "needs a name"),
        ("storm = 2", "", "hours needs a number of 1 or more for storm"),
        ("fair = 5", "", "for fair"),
        ("sways = 20", "gusts = 1", "unknown fields gusts"),
        ("[wet_summer.share]", "[wet_summer.share]\nsnow = 1", "by kind of weather"),
        (f"storm = {WET}", "storm = [1]", "share storm needs 12 numbers"),
        (f"storm = {WET}", f"storm = {[101] * 12}", "more than 100"),
        ("[0.5, 0.5, 2, 1]", "[0, 1, 1, 1]", "day needs numbers above 0"),
        ("[wet_summer]", "other = 1\n[wet_summer]", "must be a table"),
    ],
)
def test_a_broken_climate_is_refused(tmp_path, old, new, why):
    (tmp_path / "climates.toml").write_text(TOML.replace(old, new, 1))
    errors: list[str] = []
    load_climates(tmp_path, errors)
    assert any(why in error for error in errors), errors


PACK = """
name = "Shores"
first_day = "07-01"

[[places]]
id = "shore"
name = "Shore"
scale = "region"
climate = "wet_summer"
description = "A shore."
position = { x = 10, y = 20 }

[[places]]
id = "inn"
name = "Inn"
scale = "location"
inside = "shore"
description = "An inn."
"""


TOWN = """
[[places]]
id = "town"
name = "Town"
scale = "location"
inside = "shore"
climate = "wet_summer"
description = "A town on the shore's own map."
position = { x = 90, y = 90 }
"""


def pack(tmp_path: Path, text: str = PACK) -> Path:
    folder = tmp_path / "settings" / "shores"
    folder.mkdir(parents=True)
    (folder / "setting.toml").write_text(text)
    (folder / "climates.toml").write_text(TOML)
    return folder


def test_a_pack_gives_places_a_climate_and_play_a_first_day(tmp_path):
    setting = load_setting_pack(pack(tmp_path))
    assert setting.place_climates == {"shore": "wet_summer"}
    assert setting.first_day == JULY


@pytest.mark.parametrize(
    ("old", "new", "why"),
    [
        ('"wet_summer"', '"desert"', "climate must name one in climates.toml"),
        ('"07-01"', '"31 July"', "first_day must be a month and a day"),
    ],
)
def test_a_pack_with_a_wrong_climate_or_date_is_refused(tmp_path, old, new, why):
    with pytest.raises(SettingPackError, match=why):
        load_setting_pack(pack(tmp_path, PACK.replace(old, new)))


def test_screens_and_the_narrator_get_the_weather_where_the_party_is(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    units = (ClockUnit("hour", 1), ClockUnit("day", 24))
    monkeypatch.setattr(SimpleD6, "clock_units", lambda self: units)
    data = tmp_path / "campaigns"
    pack(data)
    CampaignSession.create(
        data / "first.sqlite3",
        "simple_d6",
        "Rowan",
        3,
        setting_id="shores",
        data_dir=data,
        providers_factory=fake_providers,
    )
    sign_in(client)
    seen = state_of(client, "first")
    assert seen["time"]["hour"] == 6 and seen["weather"]["here"] is None  # nowhere yet
    (region,) = seen["weather"]["regions"]
    assert (region["id"], region["at"]) == ("shore", [10, 20])
    with sqlite3.connect(data / "first.sqlite3") as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["scene"]["location"] = "inn"
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    here = state_of(client, "first")["weather"]["here"]
    assert here == {k: v for k, v in region.items() if k not in ("id", "at", "squalls")}
    asked: list[Providers] = []

    def listening(text: str) -> Providers:
        asked.append(fake_providers(text))
        return asked[-1]

    path = data / "first.sqlite3"
    rules, given = SimpleD6.resolve, []

    def resolve(self, action, state, dice):
        given.append(state)
        return rules(self, action, state, dice)

    monkeypatch.setattr(SimpleD6, "resolve", resolve)
    session = CampaignSession.open(path, data_dir=data, providers_factory=listening)
    session.start_turn(ACTION)
    assert given[0]["weather"] == here
    assert f'"weather": "{here["text"]}"' in asked[0].narrator.calls[0].messages[-1]["content"]


def test_a_town_plotted_on_a_site_map_is_not_on_the_settings_map(tmp_path, monkeypatch):
    units = (ClockUnit("hour", 1), ClockUnit("day", 24))
    monkeypatch.setattr(SimpleD6, "clock_units", lambda self: units)
    folder = pack(tmp_path, PACK.replace('id = "shore"', 'id = "shore"\nmap = "shore.png"') + TOWN)
    (folder / "shore.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 16)
    session = CampaignSession.create(
        tmp_path / "first.sqlite3",
        "simple_d6",
        "Rowan",
        3,
        setting_id="shores",
        data_dir=tmp_path,
        providers_factory=fake_providers,
    )
    assert set(session.setting.place_climates) == {"shore", "town"}
    assert set(session.weather()[1]) == {"shore"}
