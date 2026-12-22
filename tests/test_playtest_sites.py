"""What a play-test records about the map and the made-up quests (#857)."""

from pathlib import Path

import pytest

from aigm.cli.playtest_scenario import Check, evaluate_checks, load_scenario
from aigm.cli.playtest_sites import map_checks, quest_places, spark_picks, variety
from aigm.core import Entity, GameState
from aigm.core.delta import apply_delta
from aigm.core.state import Scene
from aigm.dice import BACKGROUND, Dice, Roll
from aigm.pipeline.charts import route_to
from aigm.pipeline.sites import SITES, site_deltas
from aigm.pipeline.sparks import KINDS, WHERE
from aigm.session import SceneSnapshot
from aigm.session.settings import SettingPack, load_setting_pack

ROOT = Path(__file__).parent.parent / "playtests"


@pytest.fixture(scope="module")
def pack() -> SettingPack:
    return load_setting_pack(ROOT / "settings" / "saltreach")


def _state(pack: SettingPack, *rows: dict) -> GameState:
    entities = {p.id: Entity(p.id, p.kind, dict(p.attrs)) for p in pack.places}
    state = GameState(entities=entities, scene=Scene(location="gullhaven"))
    deltas, bad = site_deltas({SITES: list(rows)}, state, pack.atlas, Dice(3))
    assert bad == []
    for delta in deltas:
        state = apply_delta(state, delta)
    return state


def _row(name: str, kind: str, lead: str) -> dict:
    told = f"They say there is a {kind} on Thornkey."
    return {"name": name, "type": kind, "description": "A quiet place.", "area": "Thornkey"} | {
        "lead": lead,
        "told": told,
    }


def test_map_checks_count_sites_and_vague_leads(pack: SettingPack) -> None:
    state = _state(pack, _row("Pirate Hoard", "cache", "vague"), _row("Old Hut", "hut", "exact"))
    checks = (Check("sites", 2), Check("sites", 3), Check("vague", 1), Check("location", "x"))
    results = map_checks(checks, state, pack.atlas, "")
    assert [(r.kind, r.passed) for r in results] == [("sites", True), ("sites", False)] + [
        ("vague", True)
    ]


def test_the_way_check_wants_code_s_length_for_each_place_named(pack: SettingPack) -> None:
    state = _state(pack)
    route = route_to(state, pack.atlas, "thorn_landing")
    assert route is not None
    length = f"{route['water']['length']:g}"
    home = f"{route_to(state, pack.atlas, 'thornkey')['water']['length']:g}"  # type: ignore[index]
    cases = {
        f"Thorn Landing is {length} miles off.": True,
        "Thorn Landing is 3 miles off.": False,
        f"Thorn Landing is {length} miles off. Thorn Landing is 3 miles off.": False,
        f"Thorn Landing is {length}.0 miles by sea.": True,
        f"Thorn Landing is {length} miles by sea. Thorn Landing is 1 mile by sea.": False,
        f"Thorn Landing is 1,{int(length):03d} miles by sea.": False,
        f"Thorn Landing is {length} miles overland.": False,  # there is no way by land
        f"Thorn Landing is 3 miles off, and a berth costs {length} pence.": False,
        f"Thornkey lies {length} miles east, Thorn Landing {home} miles.": length == home,
        "The sea is calm, and Thorn Landing is quiet.": False,
    }
    for narration, passed in cases.items():
        (result,) = map_checks((Check("way", True),), state, pack.atlas, narration)
        assert result.passed is passed, narration


def test_map_checks_are_left_out_of_the_scene_checks() -> None:
    scene = SceneSnapshot(1, None, (), ())
    assert evaluate_checks((Check("sites", 1), Check("way", True)), scene, rolled=False) == ()


def test_quest_places_list_made_places_with_their_lead_and_first_turn(pack: SettingPack) -> None:
    state = _state(pack, _row("Pirate Hoard", "cache", "vague"))
    (place,) = quest_places(state, {"pirate_hoard": 4})
    assert (place.name, place.type, place.lead, place.near, place.turn) == (
        "Pirate Hoard",
        "cache",
        "vague",
        "Thornkey",
        4,
    )


def test_spark_picks_and_variety_read_code_s_hidden_seeds() -> None:
    rolls = [
        Roll(BACKGROUND + "spark kind", len(KINDS), (3,)),
        Roll(BACKGROUND + "spark where", len(WHERE), (1,)),
        Roll(BACKGROUND + "spark kind", len(KINDS), (3,)),
        Roll("attack roll", 20, (12,)),
    ]
    picks = spark_picks(rolls)
    assert picks == (KINDS[2], WHERE[0], KINDS[2])
    summary = variety((), picks)
    assert summary["spark_kinds"] == {KINDS[2]: 2} and summary["same_kind_twice_running"] == 1


def test_the_sea_scenario_uses_the_map_checks() -> None:
    kinds = {c.kind for t in load_scenario(ROOT / "sea-rumours.toml").turns for c in t.checks}
    assert {"sites", "vague", "way"} <= kinds
