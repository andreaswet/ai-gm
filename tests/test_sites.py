"""Quest sites the AI makes up, placed on the setting's map by code (D-217)."""

from pathlib import Path

import pytest

from aigm.core import Entity, GameState
from aigm.core.delta import apply_delta
from aigm.core.state import Scene
from aigm.dice import Dice
from aigm.llm.prompts import load_fragment
from aigm.pipeline.charts import locate, map_brief
from aigm.pipeline.sites import SITES, fits, site_deltas
from aigm.session.settings import SettingPack, load_setting_pack

SALTREACH = Path(__file__).parent.parent / "playtests" / "settings" / "saltreach"


@pytest.fixture(scope="module")
def pack() -> SettingPack:
    return load_setting_pack(SALTREACH)


def _state(pack: SettingPack) -> GameState:
    entities = {p.id: Entity(p.id, p.kind, dict(p.attrs)) for p in pack.places}
    return GameState(entities=entities, scene=Scene(location="gullhaven"))


def _site(name: str, kind: str, area: str) -> dict:
    return {"name": name, "type": kind, "description": "A quiet place.", "area": area}


def test_a_cove_lands_on_the_coast_of_the_island_named(pack: SettingPack) -> None:
    state = _state(pack)
    deltas, bad = site_deltas(
        {SITES: [_site("Smugglers' Cove", "cove", "Thornkey")]}, state, pack.atlas, Dice(7)
    )
    assert bad == [] and len(deltas) == 1
    made = deltas[0]
    assert made.target == "smugglers_cove" and made.value["inside"] == "thornkey"
    state = apply_delta(state, made)
    world, spot = locate(state, pack.atlas, "smugglers_cove")  # type: ignore[arg-type, misc]
    assert world.is_coast(spot)
    assert spot in world.feature("Thornkey").hexes  # type: ignore[union-attr]


def test_the_same_seed_gives_the_same_spot(pack: SettingPack) -> None:
    rows = {SITES: [_site("Old Watch", "watchtower", "Gull Island")]}
    first, _ = site_deltas(rows, _state(pack), pack.atlas, Dice(3))
    again, _ = site_deltas(rows, _state(pack), pack.atlas, Dice(3))
    assert first == again


def test_a_wreck_lies_in_water_beside_land_or_on_the_shore(pack: SettingPack) -> None:
    deltas, bad = site_deltas(
        {SITES: [_site("The Sunk Brig", "wreck", "The Teeth")]}, _state(pack), pack.atlas, Dice(1)
    )
    assert bad == [] and deltas
    world = pack.atlas.maps["isles"]  # type: ignore[union-attr]
    spot = tuple(deltas[0].value["at"]["hex"])
    assert fits(world, spot, "wreck")  # type: ignore[arg-type]


def test_two_sites_never_share_a_hex(pack: SettingPack) -> None:
    rows = {SITES: [_site(f"Camp {n}", "camp", "Thornkey") for n in "ABC"]}
    deltas, _ = site_deltas(rows, _state(pack), pack.atlas, Dice(5))
    spots = [tuple(d.value["at"]["hex"]) for d in deltas]
    assert len(spots) == 3 == len(set(spots))


@pytest.mark.parametrize(
    ("row", "why"),
    [
        (_site("Lost Bay", "cove", "Atlantis"), "area must name"),
        (_site("Gullhaven", "cove", "Thornkey"), "already kept"),
        (_site("Odd Spot", "castle", "Thornkey"), "listed type"),
        ({"name": "Bare"}, "listed type"),
        (_site("Lost Camp", [], "Thornkey"), "listed type"),  # type: ignore[arg-type]
    ],
)
def test_bad_sites_are_refused(pack: SettingPack, row: dict, why: str) -> None:
    deltas, bad = site_deltas({SITES: [row]}, _state(pack), pack.atlas, Dice(1))
    assert deltas == [] and why in bad[0][1]


def test_no_sites_without_a_map(pack: SettingPack) -> None:
    rows = {SITES: [_site("Smugglers' Cove", "cove", "Thornkey")]}
    assert site_deltas(rows, _state(pack), None, Dice(1)) == ([], [])
    assert site_deltas("not json", _state(pack), pack.atlas, Dice(1)) == ([], [])


def test_a_made_site_shows_in_the_map_brief(pack: SettingPack) -> None:
    state = _state(pack)
    deltas, _ = site_deltas(
        {SITES: [_site("Gull Rock Camp", "camp", "Gull Island")]}, state, pack.atlas, Dice(2)
    )
    state = apply_delta(state, deltas[0])
    assert "- Gull Rock Camp:" in map_brief(state, pack.atlas, load_fragment("map", 1))
