"""Where the party is as data for the 3D view (D-347)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from test_clock import NIGHTS, UNITS
from test_sailing import _open, game  # noqa: F401

from aigm.core import CAMPAIGN_TARGET, CLOCK_TARGET, Event, GameState
from aigm.core.clock import daylight
from aigm.pipeline.skies import SKY, sky_now
from aigm.ruleset import Resolution, StateDelta
from aigm.rulesets.d20_dr import D20DR
from aigm.rulesets.d20_dr.sheet import DAY, HOUR
from aigm.session import CampaignSession


def _with(session: CampaignSession, folder: Path, *deltas: StateDelta) -> CampaignSession:
    """The same campaign after one more turn with the changes."""
    with session._open() as store:
        done = Resolution(True, "", list(deltas), {})
        store.save_turn(Event(session._state.turn + 1, 1, "", resolution=done), [])
    return _open(session, folder / "data")


def test_the_light_turns_an_hour_around_nightfall_and_daybreak() -> None:
    lights = [daylight(hour, NIGHTS) for hour in range(25)]
    assert lights[1:11] == ["day"] * 10 and lights[13:23] == ["night"] * 10
    assert {lights[n] for n in (0, 11, 12, 23, 24)} == {"dusk"}
    assert daylight(12, UNITS) == "day" and daylight(12, ()) == "day"


def test_the_scene_says_where_the_party_is_and_who_is_there(
    game: CampaignSession,  # noqa: F811
    tmp_path: Path,
) -> None:
    mara = {"kind": "character", "name": "Mara", "hp": 0, "max_hp": 5, "companion": True}
    game = _with(
        game,
        tmp_path,
        StateDelta("create", "mara", "", {**mara, "notes": "she is the thief"}),
        StateDelta("add", "@scene", "present", "mara"),
    )
    data = game.scene_data()
    places = data["scene"]["places"]
    assert [p["id"] for p in places] == ["gull", "gullhaven", "gull_island"]
    assert places[1] == {"id": "gullhaven", "name": "Gullhaven", "scale": "location"}
    assert (data["setting"], data["fight"], data["turn"]) == ("saltreach", False, 2)
    ann, other = data["people"]
    assert ann["id"] == game._pcs()[0] and ann["party"] and not ann["down"]
    said = {"id": "mara", "name": "Mara", "party": False, "companion": True}
    assert other == {**said, "foe": False, "down": True}
    assert "thief" not in json.dumps(data)
    fight = game.fight_data()
    assert (fight["setting"], fight["scene"]) == (data["setting"], data["scene"])


def test_the_scene_has_the_hour_and_the_weather(
    game: CampaignSession,  # noqa: F811
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert sky_now(GameState(), NIGHTS, "warm") == ("", "", "")  # before the first turn
    campaign = {**(game._state.campaign or {}), SKY: {"step": 3, "until": 9**9, "season": 0}}
    game = _with(
        game,
        tmp_path,
        StateDelta("add", CLOCK_TARGET, "", 18 * HOUR - game._state.clock % DAY),
        StateDelta("set", CAMPAIGN_TARGET, "", campaign),
    )
    scene = game.scene_data()["scene"]
    assert (scene["light"], scene["weather"]) == ("night", "light rain")
    monkeypatch.setattr(D20DR, "weather", lambda *_: "Dead calm")  # a ship's own comes first
    assert game.scene_data()["scene"]["weather"] == "dead calm"
