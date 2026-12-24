"""People have a usual place (issue #231): pack people with a home, an extractor field for
people met in play, and a narrator brief that lists who is usually here apart from who is
present."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from aigm.core import Entity, GameState, Scene
from aigm.llm import Completion, FakeProvider, Usage
from aigm.pipeline import Providers
from aigm.pipeline.extraction import (
    check_extracted,
    dead_here,
    extractor_entities,
    usually_here_brief,
)
from aigm.ruleset import StateDelta
from aigm.session import CampaignSession
from aigm.session.settings import SettingPackError, load_setting_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "settings" / "brackenreach"
USAGE = Usage(0, 0, 0.0)


def test_the_pack_lists_people_with_a_home() -> None:
    pack = load_setting_pack(SAMPLE)
    osk, brenna, thief = pack.people
    assert osk.id == "osk_ferryman" and osk.kind == "character"
    # The evening play-tests' smith and cutpurse are in the world, not made up by the
    # player's words (D-077, #924).
    assert (brenna.attrs["name"], brenna.attrs["home"]) == ("Brenna", "alderbank")
    assert (thief.attrs["label"], thief.attrs["home"]) == ("the cutpurse", "reedcross")
    assert osk.attrs["home"] == "east_landing" and osk.attrs["notes"]


@pytest.mark.parametrize(
    ("person", "problem"),
    [
        ('id = "bo"\nname = "Bo"\nhome = "nowhere"', "home must name a place"),
        ('id = "bo"\nname = "Bo"', "bo home must be non-empty text"),
        ('id = "bo"\nname = "Bo"\nhome = "alderbank"\nage = 3', "unknown fields age"),
        (
            'id = "bo"\nname = "Bo"\nhome = "alderbank"\ndescription = "' + "w " * 101 + '"',
            "description must be at most 100 words",
        ),
    ],
)
def test_bad_people_are_refused(tmp_path: Path, person: str, problem: str) -> None:
    pack = tmp_path / "pack"
    shutil.copytree(SAMPLE, pack)
    text = (pack / "setting.toml").read_text().split("[[people]]")[0]
    (pack / "setting.toml").write_text(text + "[[people]]\n" + person + "\n")
    with pytest.raises(SettingPackError, match=problem):
        load_setting_pack(pack)


def _state() -> GameState:
    return GameState(
        entities={
            "pc": Entity("pc", "character", {"name": "Ash"}),
            "dock": Entity("dock", "place", {"name": "The Dock", "scale": "location"}),
            "inn": Entity("inn", "place", {"name": "The Inn", "scale": "location"}),
            "osk": Entity("osk", "character", {"name": "Osk", "home": "dock"}),
            "mara": Entity("mara", "character", {"name": "Mara", "home": "dock"}),
            "gone": Entity("gone", "character", {"name": "Gone", "home": "dock", "dead": True}),
            "tam": Entity("tam", "character", {"name": "Tam", "home": "inn"}),
        },
        scene=Scene(location="dock", present=["pc", "mara"]),
    )


def test_the_brief_lists_who_is_usually_here_apart_from_who_is_present() -> None:
    brief = usually_here_brief(_state(), ["pc"])
    assert "People who usually are here" in brief and "Osk (osk)" in brief
    assert "Mara" not in brief and "Gone" not in brief and "Tam" not in brief
    assert usually_here_brief(GameState(), ["pc"]) == ""


def test_the_dead_are_named_at_their_home_and_inside_it() -> None:
    state = _state()
    assert dead_here(state, ["pc"]) == ["Gone"]
    state.entities["cellar"] = Entity(
        "cellar", "place", {"name": "Cellar", "scale": "location", "inside": "dock"}
    )
    state.scene.location = "cellar"
    assert dead_here(state, ["pc"]) == ["Gone"]
    assert dead_here(state, ["pc", "gone"]) == []  # a hero who fell
    state.scene.location = "inn"
    assert dead_here(state, ["pc"]) == dead_here(GameState(), ["pc"]) == []


def test_the_extractor_sees_people_usually_here_in_full() -> None:
    shown = extractor_entities(_state(), found=[])
    assert shown["osk"]["home"] == "dock"
    assert shown["tam"] == "character: Tam"


def test_the_extractor_may_set_a_home_only_to_a_known_place() -> None:
    state = _state()

    def why(op: str, target: str, path: str, value: object) -> str | None:
        return check_extracted(StateDelta(op, target, path, value), state, ["pc"])

    assert why("set", "tam", "home", "dock") is None
    assert why("create", "x", "", {"kind": "character", "name": "X", "home": "inn"}) is None
    assert why("set", "tam", "home", "nowhere") is not None
    assert why("set", "tam", "home", "osk") is not None  # a person, not a place
    assert why("set", "pc", "home", "dock") is not None
    assert why("create", "x", "", {"kind": "character", "home": "atlantis"}) is not None


def test_the_ferryman_is_named_to_the_narrator_at_his_dock(tmp_path: Path) -> None:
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

    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "settings" / "brackenreach")
    game = CampaignSession.create(
        tmp_path / "c.sqlite3",
        "simple_d6",
        "Ash",
        3,
        providers_factory=providers,
        setting_id="brackenreach",
        data_dir=data,
    )
    game.play_turn("I walk down to the ferry")
    game.play_turn("Is anyone here?")
    sent = json.dumps(narrators[-1].calls[0].messages)
    assert "People who usually are here" in sent and "Osk (osk_ferryman)" in sent
    assert "osk_ferryman" not in game._state.scene.present
