"""Foes a setting keeps at a place, placed by code when the party is there (D-180)."""

from __future__ import annotations

import json
import shutil
from functools import partial
from pathlib import Path
from typing import Any

import pytest

from aigm.core import Entity, GameState, apply_delta
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline.extraction import LAST_PLACE
from aigm.pipeline.intent import (
    PLACED_FOES,
    START_FOE,
    WAITING_FOE,
    foe_signs,
    place_foe_deltas,
    start_foes_in,
)
from aigm.pipeline.turn import Providers, TurnPipeline, TurnPrompts, TurnResult, replay
from aigm.ruleset import FOE_WHEN
from aigm.rulesets.simple_d6 import SimpleD6
from aigm.session import CampaignSession
from aigm.session.campaign import use_setting
from aigm.session.providers import fake_providers
from aigm.session.settings import SettingPackError, StartFoe, foe_entities, load_setting_pack

SETTING_SAMPLE = Path(__file__).parents[1] / "playtests" / "settings" / "brackenreach"
DOCK = "position = { x = 39, y = 50 }\n"
FOES = '\n[[places.foes]]\nkind = "cutpurse"\ncount = 4\nname = "Cultist"\n'


def _pack(tmp_path: Path, foes: str = FOES, start: str = "alderbank") -> Path:
    pack = shutil.copytree(SETTING_SAMPLE, tmp_path / "data" / "settings" / "brackenreach")
    toml = pack / "setting.toml"
    text = toml.read_text().replace('start = "alderbank"', f'start = "{start}"', 1)
    at = text.index(DOCK) + len(DOCK)
    toml.write_text(text[:at] + foes + text[at:])
    return pack


def test_a_place_lists_its_foes(tmp_path: Path) -> None:
    (foe,) = load_setting_pack(_pack(tmp_path)).place_foes["east_landing"]
    assert (foe.kind, foe.count, foe.name) == ("cutpurse", 4, "Cultist")


def test_a_place_foe_takes_no_distance(tmp_path: Path) -> None:
    pack = _pack(tmp_path, FOES + "distance = 10\n")
    with pytest.raises(SettingPackError, match="take no distance"):
        load_setting_pack(pack)


def _state(location: str) -> GameState:
    state = GameState()
    state.add(Entity("pc", "character", {"name": "Richard"}))
    state.add(Entity("altar", "place", {"name": "Altar", "scale": "area"}))
    state.add(Entity("hall", "place", {"name": "Hall", "scale": "area"}))
    state.scene.present = ["pc"]
    state.scene.location = location
    return state


def test_the_foes_are_placed_once_when_the_party_is_there() -> None:
    waiting = {"altar": [Entity("altar_foe_1", "character", {"name": "Cultist", START_FOE: "x"})]}
    assert place_foe_deltas(_state("hall"), waiting) == []
    state = _state("altar")
    for delta in place_foe_deltas(state, waiting):
        state = apply_delta(state, delta)
    assert "altar_foe_1" in state.scene.present
    assert state.entities["altar_foe_1"].attrs[START_FOE] == "x"
    assert state.campaign == {PLACED_FOES: ["altar"]}
    state.scene.present = ["pc"]  # they fled, or died
    assert place_foe_deltas(state, waiting) == []  # never made again


def test_a_waiting_foe_whose_id_is_taken_gets_a_free_one() -> None:
    waiting = {"altar": [Entity("altar_foe_1", "character", {"name": "Cultist", START_FOE: "x"})]}
    state = _state("altar")
    state.add(Entity("altar_foe_1", "character", {"name": "Someone else"}))
    for delta in place_foe_deltas(state, waiting):
        state = apply_delta(state, delta)
    assert state.entities["altar_foe_1_2"].attrs["name"] == "Cultist"
    assert "altar_foe_1_2" in state.scene.present


def test_a_campaign_under_way_gets_the_foes_on_its_next_turn_there(tmp_path: Path) -> None:
    _pack(tmp_path, foes="", start="east_landing")  # the pack gains its foes later
    game = CampaignSession.create(
        tmp_path / "c.sqlite3",
        "simple_d6",
        "Richard",
        1,
        providers_factory=fake_providers,
        setting_id="brackenreach",
        data_dir=tmp_path / "data",
    )
    shutil.rmtree(tmp_path / "data")
    _pack(tmp_path, start="east_landing")
    game = CampaignSession.open(
        tmp_path / "c.sqlite3", providers_factory=fake_providers, data_dir=tmp_path / "data"
    )
    assert not any(START_FOE in game._state.entities[e].attrs for e in game._state.scene.present)
    game.play_turn("I look around the dock")
    state = game._state
    foes = [state.entities[e] for e in state.scene.present if START_FOE in state.entities[e].attrs]
    assert [f.attrs["name"] for f in foes] == [f"Cultist {n}" for n in range(1, 5)]
    game.play_turn("I wait")
    assert (
        len([e for e in game._state.scene.present if START_FOE in game._state.entities[e].attrs])
        == 4
    )


def test_a_party_count_makes_one_each() -> None:
    made = foe_entities("x_foe", [StartFoe("cutpurse", "party", "Thief")], 3)
    assert [(e.id, e.attrs["name"]) for e in made] == [
        ("x_foe_1", "Thief 1"),
        ("x_foe_2", "Thief 2"),
        ("x_foe_3", "Thief 3"),
    ]


def test_a_cultist_the_extractor_saved_on_arrival_is_one_of_the_waiting_foes(
    tmp_path: Path,
) -> None:
    state = _state("hall")
    state.party = ["pc"]
    made = foe_entities("altar_foe", [StartFoe("cutpurse", 2, "Cultist")], 1)
    usage = Usage(0, 0, 0.0)
    report = {
        "deltas": [
            {
                "op": "create",
                "target": "hooded_cultist",
                "path": "",
                "value": {"kind": "character", "label": "a hooded cultist"},
            }
        ],
        "scene": {"location": "altar", "came_along": [], "arrived": ["hooded_cultist"]},
    }
    providers = Providers(
        FakeProvider([Completion('{"kind":"freeform"}', usage)]),
        FakeProvider([Completion("Robed figures chant at the altar.", usage)] * 3),
        FakeProvider([Completion(json.dumps(report), usage)] * 3),
    )
    with MemoryStore(tmp_path / "t.sqlite") as store:
        pipeline = TurnPipeline(SimpleD6(), providers, store, TurnPrompts.load(), "pc")
        pipeline.place_foes = {"altar": made}
        result = pipeline.start("I go to the altar", state, 1)
    assert isinstance(result, TurnResult)
    after = result.state
    assert after.scene.location == "altar"
    foes = [e for e in after.scene.present if START_FOE in after.entities[e].attrs]
    assert sorted(foes) == ["altar_foe_2", "hooded_cultist"]
    assert {after.entities[e].attrs.get(LAST_PLACE) for e in foes} == {"altar"}


def test_foes_waiting_where_play_begins_are_there_before_the_first_action(
    tmp_path: Path,
) -> None:
    _pack(tmp_path, start="east_landing")
    game = CampaignSession.create(
        tmp_path / "c.sqlite3",
        "simple_d6",
        "Richard",
        1,
        providers_factory=fake_providers,
        setting_id="brackenreach",
        data_dir=tmp_path / "data",
    )
    present = game._state.scene.present
    assert [e for e in present if START_FOE in game._state.entities[e].attrs] == [
        f"east_landing_waiting_foe_{n}" for n in range(1, 5)
    ]
    reopened = CampaignSession.open(
        tmp_path / "c.sqlite3", providers_factory=fake_providers, data_dir=tmp_path / "data"
    )
    assert reopened._state.scene.present == present


def test_only_whole_words_make_a_new_character_a_waiting_foe() -> None:
    waiting = {"altar": [Entity("altar_foe_1", "character", {"name": "Orc", START_FOE: "orc"})]}
    state = _state("altar")
    state.add(Entity("torchbearer", "character", {"label": "a human torchbearer"}))
    state.add(Entity("grunts", "character", {"label": "two orcs"}))
    state.scene.present += ["torchbearer", "grunts"]
    for delta in place_foe_deltas(state, waiting, ["torchbearer", "grunts"]):
        state = apply_delta(state, delta)
    assert START_FOE not in state.entities["torchbearer"].attrs
    assert state.entities["grunts"].attrs[START_FOE] == "orc"
    assert "altar_foe_1" not in state.entities


def test_waiting_foes_start_no_fight_on_the_first_turn() -> None:
    state = _state("altar")
    state.add(Entity("a", "character", {"name": "Cultist", START_FOE: "x", WAITING_FOE: "altar"}))
    state.scene.present.append("a")
    assert start_foes_in(state, ()) == ()


def test_a_foe_row_may_give_a_purpose_and_a_breaking_point(tmp_path: Path) -> None:
    from aigm.ruleset import FOE_AIM, FOE_BREAKS, FOE_PURPOSE

    more = 'purpose = "Keep strangers from the altar until the rite is done"\nbreaks = "half"\n'
    more += 'aim = "hold"\n'
    (foe,) = load_setting_pack(_pack(tmp_path, FOES + more)).place_foes["east_landing"]
    assert (foe.purpose, foe.breaks) == (
        "Keep strangers from the altar until the rite is done",
        "half",
    )
    made = foe_entities("altar_foe", [foe], 1)
    assert made[0].attrs[FOE_PURPOSE] == foe.purpose and made[0].attrs[FOE_BREAKS] == "half"
    assert made[0].attrs[FOE_AIM] == "hold"
    plain = foe_entities("x", [StartFoe("cutpurse", 1, "Thief")], 1)
    assert FOE_PURPOSE not in plain[0].attrs and FOE_BREAKS not in plain[0].attrs


@pytest.mark.parametrize(
    ("line", "error"),
    [
        ('breaks = "soon"\n', "breaks at one of"),
        ('aim = "x"\n', "aim is one of"),
        (f'purpose = "{"w " * 21}"\n', "at most 20 words"),
    ],
)
def test_a_bad_purpose_or_breaking_point_is_refused(tmp_path: Path, line: str, error: str) -> None:
    with pytest.raises(SettingPackError, match=error):
        load_setting_pack(_pack(tmp_path, FOES + line))


def test_the_narrator_is_told_what_foes_are_here_for_and_when_their_fight_ends() -> None:
    from aigm.pipeline.aims import foe_purposes_brief
    from aigm.pipeline.extraction import check_extracted
    from aigm.ruleset import FOE_PURPOSE, StateDelta

    state = _state("altar")
    assert foe_purposes_brief(state, state, "are here for", "The fight is over.") == ("", [])
    state.add(Entity("cultist", "character", {"name": "Cultist", FOE_PURPOSE: "guard the altar"}))
    state.scene.present.append("cultist")
    text, settled = foe_purposes_brief(state, state, "are here for", "The fight is over.")
    assert "are here for" in text and "- Cultist: guard the altar" in text and not settled
    state.add(Entity("watcher", "character", {"name": "Watcher", FOE_PURPOSE: "watch"}))
    state.scene.present.append("watcher")
    fought = state.copy()
    fought.fight = {"round": 2, "order": ["pc", "cultist"]}  # the watcher took no part
    over = state.copy()
    text, settled = foe_purposes_brief(fought, over, "are here for", "The fight is over.")
    ended, ongoing = text.split("are here for")
    assert "The fight is over." in ended and "guard the altar" in ended
    assert "Watcher: watch" in ongoing and "Watcher" not in ended
    # The fight's end settles it: a beaten foe still here is not told to press on.
    assert [d.target for d in settled] == ["cultist"]
    for delta in settled:
        over = apply_delta(over, delta)
    assert "Cultist" not in foe_purposes_brief(over, over, "are here for", "over")[0]
    # With no fight record, a foe still standing keeps its purpose; one that fled or died
    # this turn is closed.
    fled = state.copy()
    fled.scene.present.remove("cultist")
    assert [d.target for d in foe_purposes_brief(state, fled, "g", "e")[1]] == ["cultist"]
    slain = state.copy()
    slain.entities["cultist"].attrs["dead"] = True
    assert [d.target for d in foe_purposes_brief(state, slain, "g", "e")[1]] == ["cultist"]
    assert "Cultist" not in foe_purposes_brief(slain, slain, "g", "e")[0]  # the dead have none
    assert foe_purposes_brief(state, state, "g", "e")[1] == []
    # Only code writes the field.
    change = StateDelta("set", "cultist", FOE_PURPOSE, "dance")
    assert check_extracted(change, state, ["pc"], "", [], "") is not None


def test_a_character_taken_as_a_waiting_foe_gets_its_purpose_and_breaking_point() -> None:
    from aigm.ruleset import FOE_AIM, FOE_BREAKS, FOE_PURPOSE

    attrs = {
        "name": "Orc",
        START_FOE: "orc",
        FOE_PURPOSE: "hold the altar",
        FOE_BREAKS: "half",
        FOE_AIM: "hold",
    }
    waiting = {"altar": [Entity("altar_foe_1", "character", attrs)]}
    state = _state("altar")
    state.add(Entity("grunt", "character", {"label": "an orc"}))
    state.scene.present.append("grunt")
    for delta in place_foe_deltas(state, waiting, ["grunt"]):
        state = apply_delta(state, delta)
    grunt = state.entities["grunt"].attrs
    assert (grunt[FOE_PURPOSE], grunt[FOE_BREAKS]) == ("hold the altar", "half")
    assert grunt[FOE_AIM] == "hold"


def test_a_foe_of_the_night_is_gone_by_day_and_back_the_next_night() -> None:
    def there(state: GameState, dark: bool) -> GameState:
        for delta in place_foe_deltas(state, waiting, dark=dark):
            state = apply_delta(state, delta)
        return state

    ghost = {"name": "Ghost", START_FOE: "x", FOE_WHEN: "night"}
    waiting = {
        "altar": [
            Entity("altar_foe_1", "character", ghost),
            Entity("altar_foe_2", "character", {"name": "Guard", START_FOE: "y"}),
        ]
    }
    state = there(_state("altar"), False)
    assert state.scene.present == ["pc", "altar_foe_2"]  # the guard, but no ghost by day
    outside = _state("hall")
    outside.entities["altar"].attrs["inside"] = "hall"
    ghosts = {"altar": waiting["altar"][:1]}
    assert not foe_signs(outside, ghosts, "$places", False)
    assert foe_signs(outside, ghosts, "$places", True)
    state = there(state, True)
    assert "altar_foe_1" in state.scene.present
    assert there(state, True).scene.present == state.scene.present  # never twice
    state = there(state, False)
    assert "altar_foe_1" not in state.scene.present and "altar_foe_1" in state.entities
    state.scene.present.append("altar_foe_1")  # a model says it is back too early
    state = there(state, False)
    assert "altar_foe_1" not in state.scene.present
    state = there(state, True)
    assert state.scene.present.count("altar_foe_1") == 1
    state = there(state, False)
    state.entities["altar_foe_1"].attrs["dead"] = True
    assert "altar_foe_1" not in there(state, True).scene.present  # the dead stay away


def test_a_places_foe_says_when_it_is_there(tmp_path: Path) -> None:
    pack = load_setting_pack(_pack(tmp_path, FOES + 'when = "night"\n'))
    (foe,) = pack.place_foes["east_landing"]
    assert foe.when == "night"
    (entity, *_) = foe_entities("x", [foe], 1)
    assert entity.attrs[FOE_WHEN] == "night"


TABLES = """
[[tables]]
id = "space"
rows = [{ text = "Reed maze" }, { text = "Low cave" }, { text = "Flooded hall" }]

[[new_places]]
region = "mereward"
table = "space"
"""


@pytest.mark.parametrize(
    ("asked", "scene"),
    [({"new_place": {"reason": "a side path"}}, {}), ({}, {"location": "east_landing"})],
)
def test_a_replay_rolls_the_settings_tables_and_meets_its_foes(
    tmp_path: Path, asked: dict[str, Any], scene: dict[str, Any]
) -> None:
    pack = _pack(tmp_path)
    toml = pack / "setting.toml"
    toml.write_text(toml.read_text() + TABLES)
    usage = Usage(0, 0, 0.0)
    report = {"deltas": [], "scene": {"came_along": [], "arrived": [], **scene}}

    def providers(_: str) -> Providers:
        return Providers(
            FakeProvider([Completion(json.dumps({"kind": "freeform", **asked}), usage)]),
            FakeProvider([Completion("The mist parts.", usage)] * 3),
            FakeProvider([Completion(json.dumps(report), usage)] * 3),
        )

    path = tmp_path / "c.sqlite3"
    game = CampaignSession.create(
        path,
        "simple_d6",
        "Ash",
        5,
        providers_factory=providers,
        setting_id="brackenreach",
        data_dir=tmp_path / "data",
    )
    before, after = game._state.copy(), tmp_path / "scratch.sqlite3"
    shutil.copy(path, after)
    game.play_turn("I go on")
    with MemoryStore(path) as store:
        event = list(store.iter_events())[-1]
    drawn = any(roll.sides == 3 for roll in event.rolls)
    assert drawn if asked else "east_landing_waiting_foe_1" in game._state.scene.present
    with MemoryStore(after) as scratch:
        again = replay(
            event,
            before,
            ruleset=game.ruleset,
            memory=scratch,
            prompts=TurnPrompts.load(),
            player_id=game._player_id,
            prepare=partial(use_setting, setting=game.setting, state=before),
            campaign_seed=game._campaign_seed,
        )
    assert again.event.rolls == event.rolls
    assert again.state.to_json() == game._state.to_json()
