"""Sandbox starts with a pace (issue #233)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from aigm.llm import Completion, FakeProvider, Usage
from aigm.pipeline import Providers
from aigm.session import CampaignSession
from aigm.session.settings import PACES, SettingPackError, load_setting_pack

SETTING_SAMPLE = Path(__file__).parents[1] / "playtests" / "settings" / "brackenreach"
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


def test_the_player_reads_the_situation_without_the_pace_hint(tmp_path: Path) -> None:
    game = _create(tmp_path, "ferry_brawl")
    shown = game.summary().scene
    assert shown and PACES["action"] not in shown
    assert game._state.scene.summary.endswith(PACES["action"])  # the narrator still gets it
