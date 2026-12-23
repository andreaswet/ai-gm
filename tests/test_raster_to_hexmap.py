"""The map converter turns raster grids into a map file the game loads (#858)."""

import importlib.util
import json
import math
import tomllib
from pathlib import Path

import pytest

from aigm.core.worldmap import parse_world_map

np = pytest.importorskip("numpy")
SCRIPT = Path(__file__).parent.parent / "scripts" / "raster_to_hexmap.py"
CRS = "+proj=lcc +lat_1=12 +lat_2=24 +lat_0=18 +lon_0=-74.75 +datum=WGS84 +units=m"


def _script():  # noqa: ANN202
    spec = importlib.util.spec_from_file_location("raster_to_hexmap", SCRIPT)
    module = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


def test_a_made_up_island_becomes_land_with_its_name_and_port(tmp_path: Path) -> None:
    script = _script()
    proj = script.Lcc(CRS)
    px, radius, h, w = 2000.0, 10000.0, 60, 80
    ox, oy = proj.forward(-75.5, 18.5)
    (tmp_path / "grid.json").write_text(json.dumps({"crs": CRS, "px_m": px, "origin": [ox, oy]}))
    (tmp_path / "hex_layout.json").write_text(json.dumps({"corner_radius_m": radius}))
    land = np.zeros((h, w), dtype=bool)
    land[20:40, 30:50] = True  # a square island in the middle
    reef = np.zeros((h, w), dtype=bool)
    reef[45, :] = True  # a reef line to the south
    for name, grid in {
        "land": land,
        "dem": np.where(land, 50.0, -500.0),
        "shallow": np.zeros((h, w), dtype=bool),
        "reef": reef,
        "cover1716": np.where(land, 10, 80).astype(np.uint8),
    }.items():
        np.save(tmp_path / f"grid_{name}.npy", grid)
    middle = (ox + 40 * px, oy - 30 * px)
    lon, lat = _inverse(proj, *middle)
    ring = [
        [lon - 0.1, lat - 0.1],
        [lon + 0.1, lat - 0.1],
        [lon + 0.1, lat + 0.1],
        [lon - 0.1, lat + 0.1],
    ]
    outlines = {
        "features": [
            {
                "properties": {"name": "Made Isle", "kind": "island"},
                "geometry": {"type": "Polygon", "coordinates": [ring]},
            },
            {
                "properties": {"name": None, "kind": "island"},
                "geometry": {"type": "Polygon", "coordinates": [ring]},
            },
            {  # an island group whose second islet is smaller than a pixel
                "properties": {"name": "Twin Cays", "kind": "island group"},
                "geometry": {
                    "type": "MultiPolygon",
                    "coordinates": [[ring], [_square(lon + 0.6, lat + 0.3, 0.001)]],
                },
            },
            {  # a bank in narrow strips that only cover a hex together
                "properties": {"name": "Split Bank", "kind": "bank"},
                "geometry": {
                    "type": "MultiPolygon",
                    "coordinates": [
                        [_box(lon - 0.3 + 0.04 * i, lat + 0.5, lon - 0.26 + 0.04 * i, lat + 0.8)]
                        for i in range(15)
                    ],
                },
            },
            {  # a sound that takes in a little of the island's shore
                "properties": {"name": "Wide Sound", "kind": "sound"},
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [_box(lon, lat - 0.5, lon + 0.6, lat)],
                },
            },
            {  # a reef line running far past the map's edges
                "properties": {"name": "Long Reef", "kind": "reef"},
                "geometry": {"type": "LineString", "coordinates": [[lon - 9, lat], [lon + 9, lat]]},
            },
            {  # a bank around a deep hole where the island stands
                "properties": {"name": "Ring Bank", "kind": "bank"},
                "geometry": {"type": "Polygon", "coordinates": [_square(lon, lat, 0.4), ring]},
            },
        ]
    }
    (tmp_path / "outlines.geojson").write_text(json.dumps(outlines))
    (tmp_path / "places.csv").write_text(f"id,lat,lon\nport,{lat},{lon}\n")
    out = tmp_path / "made.toml"
    out.write_text(
        script.convert(tmp_path, tmp_path / "outlines.geojson", tmp_path / "places.csv", "Made")
    )
    errors: list[str] = []
    world = parse_world_map("made", tomllib.loads(out.read_text()), errors)
    assert errors == [] and world is not None
    assert world.hex_size == round(radius * 3**0.5 / 1609.344, 3)  # fractional miles kept
    spot = world.places["port"]
    assert not world.land(spot).water
    assert any(
        world.land((c, r)).type == "reef" for c in range(world.width) for r in range(world.height)
    )
    features = {f.name: f for f in world.features}
    assert set(features) == {
        "Made Isle",
        "Long Reef",
        "Ring Bank",
        "Twin Cays",
        "Split Bank",
        "Wide Sound",
    }
    sound = features["Wide Sound"].hexes
    assert len(sound) > 10  # its open water, not only the shore hexes
    assert features["Twin Cays"].hexes > features["Made Isle"].hexes  # the islet counts too
    assert spot in features["Made Isle"].hexes and features["Long Reef"].hexes
    assert spot not in features["Ring Bank"].hexes and features["Ring Bank"].hexes


def test_the_chart_marks_the_open_sea_apart_from_lakes(tmp_path: Path) -> None:
    land = np.zeros((9, 12), dtype=bool)
    land[2:7, 3:9] = True
    land[4, 5] = False  # a lake
    land[6, 8] = land[7, 9] = False
    shallow = np.zeros_like(land)
    shallow[4, :] = True
    reef = np.zeros_like(land)
    reef[0, :3] = True
    frame = np.ones_like(land)
    frame[:, 11] = False
    layer = {"land": land, "shallow": shallow, "reef": reef, "inframe": frame}
    cells = _script().chart(layer, np.where(land, 10, 80))
    rows = ["".join(map(chr, row)) for row in cells]
    assert rows[0] == "%%%~~~~~~~~w"  # outside the frame no ship sails
    assert rows[4] == ",,,ffwfff,,w"


def _box(west: float, south: float, east: float, north: float) -> list[list[float]]:
    return [[west, south], [east, south], [east, north], [west, north]]


def _square(lon: float, lat: float, half: float) -> list[list[float]]:
    return [
        [lon - half, lat - half],
        [lon + half, lat - half],
        [lon + half, lat + half],
        [lon - half, lat + half],
    ]


def _inverse(proj, x: float, y: float) -> tuple[float, float]:  # noqa: ANN001
    """Longitude and latitude of a projected point, by search: the script only projects one way."""
    lon, lat = -74.75, 18.0
    for _ in range(60):
        fx, fy = proj.forward(lon, lat)
        lon += (x - fx) / 100000
        lat += (y - fy) / 111000
    return lon, lat


def test_lcc_with_one_standard_parallel() -> None:
    lcc = _script().Lcc("+proj=lcc +lat_1=18 +lat_2=18 +lat_0=18 +lon_0=-75 +ellps=WGS84")
    x, y = lcc.forward(-75, 18)
    assert abs(x) < 1e-6 and abs(y) < 1e-6
    # true scale along the standard parallel: 0.01 degrees east is m(18) * a * angle
    x1, _ = lcc.forward(-74.99, 18)
    assert abs(x1 - lcc._m(math.radians(18)) * lcc.A * math.radians(0.01)) < 0.01


def test_lcc_applies_false_easting_and_northing() -> None:
    lcc = _script().Lcc(CRS + " +x_0=500000 +y_0=1000000")
    x, y = lcc.forward(-74.75, 18)
    assert abs(x - 500000) < 1e-6 and abs(y - 1000000) < 1e-6
