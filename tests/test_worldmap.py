"""World maps a setting pack carries, and the geography code works out on them (D-217)."""

from pathlib import Path

import pytest

from aigm.core.worldmap import Atlas, Link, heading, parse_world_map
from aigm.session.settings import SettingPackError, load_setting_pack

SALTREACH = Path(__file__).parent.parent / "playtests" / "settings" / "saltreach"

LANDS = {
    "~": {"type": "sea", "water": True},
    "%": {"type": "reef", "water": True, "cost": 4},
    "f": {"type": "forest"},
}


def world(rows: list[str], **extra: object):
    errors: list[str] = []
    data = {"name": "Test", "hex_size": 10, "unit": "miles", "rows": rows, "lands": LANDS}
    found = parse_world_map(extra.pop("map_id", "test"), {**data, **extra}, errors)  # type: ignore[arg-type]
    assert errors == []
    assert found is not None
    return found


@pytest.fixture(scope="module")
def isles():
    pack = load_setting_pack(SALTREACH)
    assert pack.atlas is not None
    return pack.atlas


def test_the_sample_pack_loads_its_map(isles: Atlas) -> None:
    isle = isles.maps["isles"]
    assert (isle.width, isle.height, isle.hex_size, isle.unit) == (14, 7, 25.0, "miles")
    assert isles.where("gullhaven") == (isle, (4, 3))
    assert [f.name for f in isle.features_at((2, 3))] == ["Gull Island"]
    assert isle.land((7, 3)).type == "reef"  # type: ignore[union-attr]


def test_coast_is_land_beside_water(isles: Atlas) -> None:
    isle = isles.maps["isles"]
    assert isle.is_coast((4, 3))
    assert not isle.is_coast((2, 3))  # inland forest
    assert not isle.is_coast((0, 0))  # the sea itself


def test_a_ship_sails_round_the_reef(isles: Atlas) -> None:
    isle = isles.maps["isles"]
    route = isle.route((4, 3), (10, 3), by_water=True)
    assert route is not None
    assert route.hexes[0] == (4, 3) and route.hexes[-1] == (10, 3)
    assert not {(7, 3), (8, 3), (7, 4)} & set(route.hexes)
    assert all(isle.is_water(h) for h in route.hexes[1:-1])
    assert route.length == (len(route.hexes) - 1) * 25
    assert isles.travel("gullhaven", "thorn_landing", by_water=True) == route.length


def test_a_route_names_what_it_passes() -> None:
    reef = {"name": "The Teeth", "kind": "reef", "hexes": [[2, 0], [2, 1], [2, 2]]}
    found = world(["~~%~~", "~~%~~", "~~%~~"], features=[reef])
    route = found.route((0, 1), (4, 1), by_water=True)
    assert route is not None and route.passes == ("The Teeth",)


def test_no_route_by_water_between_inland_hexes() -> None:
    found = world(["fff", "f~f", "fff"])
    assert found.route((0, 0), (2, 2), by_water=True) is None
    assert found.route((0, 0), (2, 2), by_water=False) is not None


def test_land_neighbours_are_no_voyage() -> None:
    found = world(["fff", "fff", "fff"])
    assert found.route((1, 1), (1, 2), by_water=True) is None
    coast = world(["~ff", "~ff"])
    route = coast.route((1, 0), (1, 1), by_water=True)
    assert route is not None and len(route.hexes) > 2
    assert all(coast.is_water(h) for h in route.hexes[1:-1])


def test_headings_use_eight_compass_words() -> None:
    assert heading((2, 2), (2, 0)) == "north"
    assert heading((2, 2), (2, 4)) == "south"
    assert heading((2, 2), (5, 2)) in ("east", "south-east")
    assert heading((2, 2), (6, 2)) == "east"
    assert heading((2, 2), (2, 2)) is None


def test_places_near_are_nearest_first() -> None:
    found = world(["~~~~~~"], places={"a": [1, 0], "b": [4, 0], "c": [5, 0]})
    assert found.places_near((0, 0), 4) == [("a", 1), ("b", 4)]


def test_two_maps_join_through_a_link() -> None:
    north = world(
        ["~~~~"],
        map_id="north",
        places={"port": [0, 0]},
        links=[{"to_map": "south", "at": [3, 0], "to": [0, 0], "length": 100}],
    )
    south = world(["~~~"], map_id="south", places={"cove": [2, 0]})
    atlas = Atlas({"north": north, "south": south})
    assert north.links == (Link("south", (3, 0), (0, 0), 100.0),)
    assert atlas.travel("port", "cove", by_water=True) == 30 + 100 + 20
    assert atlas.travel("cove", "port", by_water=True) is None  # no link back named
    # A spot on no pack place, such as a site made in play, goes the same way.
    assert atlas.travel_between((north, (0, 0)), (south, (2, 0)), by_water=True) == 150


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"rows": ["~~", "~"]}, "equal length"),
        ({"rows": ["~?"]}, "no land type"),
        ({"hex_size": 0}, "hex_size"),
        ({"hex_size": float("inf")}, "hex_size"),
        ({"hex_size": float("nan")}, "hex_size"),
        (
            {"links": [{"to_map": "b", "at": [0, 0], "to": [0, 0], "length": float("inf")}]},
            "length",
        ),
        ({"lands": {"~": {"type": "sea", "cost": 0}}}, "cost"),
        ({"places": {"port": [9, 0]}}, "[column, row]"),
        ({"features": [{"name": "Isle", "kind": "island"}]}, "hexes it covers"),
    ],
)
def test_bad_map_files_are_refused(change: dict, message: str) -> None:
    errors: list[str] = []
    data = {"name": "Test", "hex_size": 10, "unit": "miles", "rows": ["~~"], "lands": LANDS}
    assert parse_world_map("test", {**data, **change}, errors) is None
    assert any(message in e for e in errors), errors


def test_a_pack_map_must_name_the_packs_places(tmp_path: Path) -> None:
    pack = tmp_path / "isles"
    pack.mkdir()
    text = (SALTREACH / "setting.toml").read_text(encoding="utf-8")
    (pack / "setting.toml").write_text(text, encoding="utf-8")
    isle = (SALTREACH / "isles.toml").read_text(encoding="utf-8")
    (pack / "isles.toml").write_text(isle + "nowhere = [0, 0]\n", encoding="utf-8")
    with pytest.raises(SettingPackError, match="names no place 'nowhere'"):
        load_setting_pack(pack)


def test_a_hex_maps_to_a_spot_on_a_picture_of_the_grid() -> None:
    found = world(["~~~~", "~~~~"])
    left, top = found.percent((0, 0))
    right, bottom = found.percent((3, 1))
    assert 0 < left < 20 and 0 < top < 40
    assert 80 < right < 100 and 60 < bottom < 100
