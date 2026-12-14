"""A prepared campaign in a setting pack (D-127): hidden GM notes, background and rumors."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from aigm.core import CAMPAIGN_TARGET, DeltaError, Entity, GameState, Scene, apply_delta
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage, load_fragment
from aigm.pipeline import Providers
from aigm.pipeline.extraction import check_extracted
from aigm.pipeline.prepared import (
    Rumor,
    notes_brief,
    offered_rumor,
    rumor_deltas,
    rumors_brief,
    start_rumors,
)
from aigm.ruleset import StateDelta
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
    brief = notes_brief(_state("east_landing"), NOTES, "A crown was broken.", "Hidden GM notes")
    assert "Campaign background: A crown was broken." in brief
    for place in ("mereward", "alderbank", "east_landing"):
        assert NOTES[place] in brief
    assert NOTES["reedcross"] not in brief  # a sibling site is never spoiled
    assert brief.index("Mereward") < brief.index("Alderbank") < brief.index("East Landing")


def test_no_notes_and_no_background_give_no_brief() -> None:
    assert notes_brief(_state("reedcross"), {}, None, "g") == ""
    assert notes_brief(GameState(), NOTES, None, "g") == ""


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


RUMORS = (
    Rumor("r1", "Lights over the marsh.", "mereward"),
    Rumor("r2", "The reeve hides salt.", "alderbank"),
    Rumor("r3", "A bell went missing.", "reedcross"),
    Rumor("r4", "A ring under the dock.", "east_landing"),
    Rumor("r5", "Pike as big as boats.", "reedcross"),
)


def _talk(location: str, record: dict) -> GameState:
    state = _state(location)
    state.entities["pc"] = Entity("pc", "character", {"name": "Ash"})
    state.entities["osk"] = Entity("osk", "character", {"name": "Osk"})
    state.scene.present = ["pc", "osk"]
    state.campaign = {"rumors": record}
    return state


def test_rumors_are_shuffled_by_seed_and_three_open() -> None:
    one = start_rumors(RUMORS, Dice(5))
    assert one == start_rumors(RUMORS, Dice(5))
    assert sorted(one["order"]) == ["r1", "r2", "r3", "r4", "r5"] and one["open"] == 3
    orders = {tuple(start_rumors(RUMORS, Dice(seed))["order"]) for seed in range(20)}
    assert len(orders) > 1
    assert start_rumors((), Dice(5)) is None


def test_a_present_person_is_offered_the_first_open_rumor() -> None:
    record = {"order": ["r3", "r1", "r2", "r4", "r5"], "open": 3, "heard": [], "reached": []}
    state = _talk("alderbank", record)
    rumor = offered_rumor(state, RUMORS, ["pc"])
    assert rumor is not None and rumor.id == "r3"
    brief = rumors_brief(state, rumor, load_fragment("rumors", 1))
    assert "A bell went missing." in brief and "Reedcross (reedcross)" in brief
    state.scene.present = ["pc"]
    assert offered_rumor(state, RUMORS, ["pc"]) is None  # nobody to tell it


def test_a_rumor_is_heard_only_when_open_and_told_by_someone_present() -> None:
    record = {"order": ["r3", "r1", "r2", "r4", "r5"], "open": 3, "heard": [], "reached": []}
    state = _talk("reedcross", record)
    report = {
        "rumors_heard": [
            {"rumor": "r4", "teller": "osk"},  # not open yet
            {"rumor": "r1", "teller": "pc"},  # the party can't tell it
            {"rumor": "r1", "teller": "nobody"},
            {"rumor": "r1", "teller": "osk"},
            {"rumor": "r1", "teller": "osk"},  # already heard
        ]
    }
    (delta,), bad = rumor_deltas(report, state, RUMORS, ["pc"])
    assert len(bad) == 4
    new = delta.value["rumors"]
    assert new["heard"] == ["r1"] and new["reached"] == ["mereward", "reedcross"]
    assert new["open"] == 3  # r2 is still open to hear


def test_the_next_rumors_open_once_the_open_ones_are_heard_or_reached() -> None:
    record = {"order": ["r3", "r1", "r2", "r4", "r5"], "open": 3, "heard": ["r1"], "reached": []}
    state = _talk("alderbank", record)  # reaching Alderbank passes r2 over; r3 is told
    (delta,), _ = rumor_deltas(
        {"rumors_heard": [{"rumor": "r3", "teller": "osk"}]}, state, RUMORS, ["pc"]
    )
    assert delta.value["rumors"]["open"] == 5
    assert offered_rumor(apply_delta(state, delta), RUMORS, ["pc"]).id == "r4"


def test_a_quiet_turn_changes_nothing() -> None:
    record = {"order": ["r3", "r1"], "open": 2, "heard": [], "reached": ["mereward", "reedcross"]}
    assert rumor_deltas({}, _talk("reedcross", record), RUMORS, ["pc"]) == ([], [])
    assert rumor_deltas({}, _state("reedcross"), RUMORS, ["pc"]) == ([], [])


def test_the_extractor_cannot_write_the_campaign_record() -> None:
    state = _talk("reedcross", {"order": [], "open": 0, "heard": [], "reached": []})
    for delta in (
        StateDelta("set", CAMPAIGN_TARGET, "", {}),
        StateDelta("set", CAMPAIGN_TARGET, "rumors", {}),
    ):
        assert check_extracted(delta, state, ["pc"]) is not None
    with pytest.raises(DeltaError):
        apply_delta(state, StateDelta("create", CAMPAIGN_TARGET, "", {"kind": "place"}))


def test_bad_rumors_are_refused(tmp_path: Path) -> None:
    pack = _pack(tmp_path, notes={})
    with (pack / "setting.toml").open("a") as file:
        file.write('\n[[rumors]]\nid = "r1"\ntext = "Odd lights."\nsite = "nowhere"\n')
        file.write('\n[[rumors]]\nid = "r1"\ntext = "Odd lights."\nsite = "reedcross"\n')
    with pytest.raises(SettingPackError, match="site must name a place") as caught:
        load_setting_pack(pack)
    assert "rumor IDs must be unique" in str(caught.value)


def test_a_told_rumor_shows_on_the_jobs_tab_and_replays_the_same(tmp_path: Path) -> None:
    def providers(text: str) -> Providers:
        heard = [{"rumor": rid, "teller": "osk_ferryman"} for rid in ("r1", "r2", "r3", "r4", "r5")]
        extracted = {"deltas": [], "rumors_heard": heard if "tell" in text else []}
        return Providers(
            FakeProvider([Completion('{"kind":"freeform"}', USAGE)]),
            FakeProvider([Completion("Osk talks.", USAGE)]),
            FakeProvider([Completion(json.dumps(extracted), USAGE)]),
        )

    pack = _pack(tmp_path, notes={})
    with (pack / "setting.toml").open("a") as file:
        for rumor in RUMORS:
            file.write(
                f'\n[[rumors]]\nid = "{rumor.id}"\ntext = "{rumor.text}"\nsite = "{rumor.site}"\n'
            )
    games = [
        CampaignSession.create(
            tmp_path / f"{n}.sqlite3",
            "simple_d6",
            "Ash",
            3,
            providers_factory=providers,
            setting_id="brackenreach",
            data_dir=tmp_path / "data",
            start="washed_ashore",
        )
        for n in (1, 2)
    ]
    for game in games:
        game.play_turn("Osk, tell me the news")
    first, second = (game.summary() for game in games)
    assert first.rumors == second.rumors and len(first.rumors) == 3  # the open ones
    record = games[0]._state.campaign["rumors"]
    assert first.rumors[0][0] == next(r.text for r in RUMORS if r.id == record["heard"][0])
    reopened = CampaignSession.open(
        tmp_path / "1.sqlite3", providers_factory=providers, data_dir=tmp_path / "data"
    )
    assert reopened._state.campaign == games[0]._state.campaign
