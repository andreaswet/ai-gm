"""Sandbox starts with a pace (issue #233)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aigm.llm import Completion, FakeProvider, Usage
from aigm.pipeline import Providers
from aigm.session import CampaignSession
from aigm.session.settings import PACES, SettingPackError, load_setting_pack
from tests.test_web import SETTING_SAMPLE, client, login, web_config  # noqa: F401

USAGE = Usage(0, 0, 0.0)


def test_the_pack_lists_starts_with_a_pace() -> None:
    starts = {s.id: s for s in load_setting_pack(SETTING_SAMPLE).starts}
    ashore = starts["washed_ashore"]
    assert (ashore.place, ashore.people, ashore.pace) == (
        "east_landing",
        ("osk_ferryman",),
        "relaxed",
    )
    assert starts["ferry_brawl"].pace == "action"
    assert ashore.summary.endswith(PACES["relaxed"])


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (('place = "east_landing"', 'place = "nowhere"'), "place must name a place"),
        (('pace = "relaxed"', 'pace = "frantic"'), "pace must be one of"),
        (
            ('people = ["osk_ferryman"]\npace = "relaxed"', 'people = ["ghost"]\npace = "relaxed"'),
            "people must list",
        ),
        (('id = "ferry_brawl"', 'id = "washed_ashore"'), "unique"),
    ],
)
def test_bad_starts_are_refused(tmp_path: Path, change: tuple[str, str], problem: str) -> None:
    pack = shutil.copytree(SETTING_SAMPLE, tmp_path / "pack")
    toml = pack / "setting.toml"
    toml.write_text(toml.read_text().replace(*change, 1))
    with pytest.raises(SettingPackError, match=problem):
        load_setting_pack(pack)


def _create(tmp_path: Path, start: str | None) -> CampaignSession:
    data = tmp_path / "data"
    shutil.copytree(SETTING_SAMPLE, data / "settings" / "brackenreach", dirs_exist_ok=True)
    narrators: list[FakeProvider] = []

    def providers(text: str) -> Providers:
        narrators.append(FakeProvider([Completion("The river slides by.", USAGE)]))
        return Providers(
            FakeProvider([Completion('{"kind":"freeform","foes":[]}', USAGE)]),
            narrators[-1],
            FakeProvider([Completion('{"deltas":[],"scene":{"came_along":[]}}', USAGE)]),
        )

    game = CampaignSession.create(
        tmp_path / f"{start}.sqlite3",
        "simple_d6",
        "Ash",
        1,
        providers_factory=providers,
        setting_id="brackenreach",
        data_dir=data,
        start=start,
    )
    game.narrators = narrators  # type: ignore[attr-defined]
    return game


def test_the_opening_uses_the_chosen_place_situation_and_people(tmp_path: Path) -> None:
    game = _create(tmp_path, "washed_ashore")
    scene = game._state.scene
    assert scene.location == "east_landing" and "osk_ferryman" in scene.present
    game.play_turn("I sit up")
    sent = str(game.narrators[-1].calls[0].messages)  # type: ignore[attr-defined]
    assert "You wake on the riverbank" in sent and "Start gently" in sent
    plain = _create(tmp_path, None)._state.scene
    assert plain.location == "alderbank" and plain.present == ["player"]


def test_the_start_screen_lists_starts_and_checks_the_setting(
    client: TestClient,  # noqa: F811
    tmp_path: Path,
) -> None:
    data = tmp_path / "campaigns"
    shutil.copytree(SETTING_SAMPLE, data / "settings" / SETTING_SAMPLE.name)
    token = login(client)
    page = client.get("/").text
    assert '<option value="washed_ashore">Brackenreach · Washed ashore (relaxed)</option>' in page
    assert "Trouble at the ferry (action)" in page
    form = {"csrf": token, "ruleset": "simple_d6", "character": "Rowan", "start": "ferry_brawl"}
    no_setting = client.post("/campaigns", data={**form, "name": "lost"})
    assert no_setting.status_code == 400 and not (data / "lost.sqlite3").exists()
    made = client.post(
        "/campaigns",
        data={**form, "name": "brawl", "setting": "brackenreach"},
        follow_redirects=False,
    )
    assert made.status_code == 303
