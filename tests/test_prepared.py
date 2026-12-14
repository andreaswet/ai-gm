"""A prepared campaign in a setting pack (D-127): hidden GM notes and background."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from aigm.core import Entity, GameState, Scene
from aigm.llm import Completion, FakeProvider, Usage
from aigm.pipeline import Providers
from aigm.pipeline.prepared import notes_brief
from aigm.session import CampaignSession
from aigm.session.settings import SettingPackError, load_setting_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "settings" / "brackenreach"
USAGE = Usage(0, 0, 0.0)
NOTES = {
    "mereward": "Marsh lights lure travellers off the paths.",
    "alderbank": "The reeve hides smuggled salt.",
    "east_landing": "A drowned ring lies under the dock.",
    "reedcross": "The market cellar holds the stolen bell.",
}


def _pack(tmp_path: Path, head: str = "", notes: dict[str, str] = NOTES) -> Path:
    """The sample pack with a background line at the top and notes on its places."""
    pack = tmp_path / "data" / "settings" / "brackenreach"
    shutil.copytree(SAMPLE, pack)
    text = (pack / "setting.toml").read_text()
    for place, note in notes.items():
        marker = f'id = "{place}"\n'
        text = text.replace(marker, marker + f"notes = {json.dumps(note)}\n", 1)
    (pack / "setting.toml").write_text(head + text)
    return pack


def test_the_pack_keeps_place_notes_and_background_apart_from_the_places(
    tmp_path: Path,
) -> None:
    pack = load_setting_pack(_pack(tmp_path, 'background = "A crown was broken."\n'))
    assert pack.background == "A crown was broken."
    assert pack.place_notes["reedcross"] == NOTES["reedcross"]
    assert all("notes" not in place.attrs for place in pack.places)


@pytest.mark.parametrize(
    ("head", "notes", "problem"),
    [
        ("", {"reedcross": "w " * 201}, "reedcross notes must be at most 200 words"),
        ("", {"reedcross": " "}, "reedcross notes must be non-empty text"),
        ('background = "' + "w " * 301 + '"\n', {}, "background must be at most 300 words"),
        ("background = 3\n", {}, "background must be non-empty text"),
    ],
)
def test_bad_notes_and_backgrounds_are_refused(
    tmp_path: Path, head: str, notes: dict[str, str], problem: str
) -> None:
    with pytest.raises(SettingPackError, match=problem):
        load_setting_pack(_pack(tmp_path, head, notes))


def _state(location: str) -> GameState:
    places = {
        "mereward": Entity("mereward", "place", {"name": "Mereward", "scale": "region"}),
        "alderbank": Entity(
            "alderbank", "place", {"name": "Alderbank", "scale": "location", "inside": "mereward"}
        ),
        "east_landing": Entity(
            "east_landing",
            "place",
            {"name": "East Landing", "scale": "area", "inside": "alderbank"},
        ),
        "reedcross": Entity(
            "reedcross", "place", {"name": "Reedcross", "scale": "location", "inside": "mereward"}
        ),
    }
    return GameState(entities=places, scene=Scene(location=location))


def test_the_brief_gives_the_notes_of_the_place_and_what_it_is_inside_only() -> None:
    brief = notes_brief(_state("east_landing"), NOTES, "A crown was broken.")
    assert "Campaign background: A crown was broken." in brief
    for place in ("mereward", "alderbank", "east_landing"):
        assert NOTES[place] in brief
    assert NOTES["reedcross"] not in brief  # a sibling site is never spoiled
    assert brief.index("Mereward") < brief.index("Alderbank") < brief.index("East Landing")


def test_no_notes_and_no_background_give_no_brief() -> None:
    assert notes_brief(_state("reedcross"), {}, None) == ""
    assert notes_brief(GameState(), NOTES, None) == ""


def test_the_narrator_reads_the_notes_and_the_player_never_sees_them(tmp_path: Path) -> None:
    narrators: list[FakeProvider] = []

    def providers(text: str) -> Providers:
        narrator = FakeProvider([Completion("The river slides by.", USAGE)])
        narrators.append(narrator)
        extracted = {"deltas": [], "scene": {"location": "east_landing", "came_along": []}}
        return Providers(
            FakeProvider([Completion('{"kind":"freeform"}', USAGE)]),
            narrator,
            FakeProvider([Completion(json.dumps(extracted), USAGE)]),
        )

    _pack(tmp_path, 'background = "A crown was broken."\n')
    game = CampaignSession.create(
        tmp_path / "c.sqlite3",
        "simple_d6",
        "Ash",
        3,
        providers_factory=providers,
        setting_id="brackenreach",
        data_dir=tmp_path / "data",
    )
    game.play_turn("I walk down to the ferry")
    view = game.play_turn("I look around the dock")
    sent = json.dumps(narrators[-1].calls[0].messages)
    assert NOTES["east_landing"] in sent and "A crown was broken." in sent
    assert NOTES["reedcross"] not in sent
    shown = json.dumps(game._state.to_json()) + repr(view)
    assert all(note not in shown for note in NOTES.values())
    assert "A crown was broken." not in shown
