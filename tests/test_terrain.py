"""The fine chart: exact points and ways across open water (D-238)."""

import random
import shutil
import zlib
from pathlib import Path

import pytest

from aigm.core.terrain import Terrain, distance
from aigm.core.worldmap import parse_world_map
from aigm.session.settings import SettingPackError, load_setting_pack

SALTREACH = Path(__file__).parent.parent / "playtests" / "settings" / "saltreach"
COSTS = {"~": 1, "%": 4, "f": 0}


def chart(*rows: str, cell: int = 10) -> Terrain:
    costs = bytes(COSTS[c] for row in rows for c in row)
    return Terrain(len(rows[0]), len(rows), cell, 1.0, costs)


def at(x: int, y: int) -> tuple[int, int]:
    return x * 10 + 5, y * 10 + 5


def touched(a: tuple[int, int], b: tuple[int, int]) -> set[tuple[int, int]]:
    """Every cell a line goes through, found the slow way: by many small steps."""
    n = 40 * max(1, distance(a, b))
    return {
        ((a[0] * (n - i) + b[0] * i) // (10 * n), (a[1] * (n - i) + b[1] * i) // (10 * n))
        for i in range(n + 1)
    }


def test_open_water_is_one_straight_line() -> None:
    sea = chart(*["~" * 30] * 20)
    assert sea.path(at(1, 1), at(27, 15)) == (at(1, 1), at(27, 15))
    assert sea.path((3, 4), (287, 191)) == ((3, 4), at(0, 0), at(28, 19), (287, 191))
    assert sea.path((3, 4), (6, 8)) == ((3, 4), (6, 8))


def test_a_long_slanting_way_is_as_short_as_it_looks() -> None:
    sea = chart(*["~" * 300] * 200)
    assert sea.path(at(2, 3), at(290, 190)) == (at(2, 3), at(290, 190))


def test_a_way_goes_through_a_strait_one_cell_wide() -> None:
    wall = ["~" * 12 + "f" + "~" * 12 for _ in range(40)]
    assert chart(*wall).path(at(2, 2), at(22, 2)) is None
    wall[37] = "~" * 25
    way = chart(*wall).path(at(2, 2), at(22, 2))
    assert way is not None and at(12, 37)[1] in {y for _, y in way}


def test_a_ship_does_not_slip_between_two_corners_of_land() -> None:
    assert chart("~f", "f~").path(at(0, 0), at(1, 1)) is None


def test_a_straight_line_is_open_only_when_every_cell_it_crosses_is_water() -> None:
    clips = chart("~f", "~~", cell=100)
    assert not clips.open((50, 48), (150, 150)) and not clips.open((150, 150), (50, 48))
    assert clips.open((50, 60), (150, 170)) and not clips.open((50, 60), (50, 200))
    rng = random.Random(248)
    for _ in range(300):
        sea = chart(*("".join(rng.choice("~~~f") for _ in range(6)) for _ in range(6)), cell=7)
        a, b = ((rng.randrange(42), rng.randrange(42)) for _ in range(2))
        steps = 2000
        spots = (
            (int(a[0] + (b[0] - a[0]) * i / steps), int(a[1] + (b[1] - a[1]) * i / steps))
            for i in range(steps + 1)
        )
        dry = not all(map(sea.is_water, spots))
        assert sea.open(a, b) == sea.open(b, a)
        if dry:
            assert not sea.open(a, b)


def test_a_way_keeps_off_a_reef_unless_it_ends_there() -> None:
    sea = chart(*["~" * 21] * 4, *["~" * 8 + "%%%%" + "~" * 9] * 3, *["~" * 21] * 4)
    way = sea.path(at(1, 5), at(19, 5))
    assert way is not None and len(way) > 2
    crossed = set().union(*(touched(a, b) for a, b in zip(way, way[1:], strict=False)))
    assert not any(sea.costs[y * 21 + x] == 4 for x, y in crossed)
    assert sea.path(at(1, 5), at(9, 5)) is not None


def test_a_way_goes_round_a_wide_stretch_of_costly_water() -> None:
    bank = "~" * 30 + "%" * 40 + "~" * 30
    sea = chart(*["~" * 100] * 20, *[bank] * 60, *["~" * 100] * 20)
    way = sea.path(at(10, 50), at(90, 50))
    assert way is not None and at(30, 19) in way and at(69, 19) in way  # along its north side


def test_a_way_from_reef_to_reef_goes_by_the_open_water_beside_it() -> None:
    sea = chart("~" * 25, "~" * 25, "%" * 25, "~" * 25, "~" * 25)
    way = sea.path(at(1, 2), at(23, 2))
    assert way is not None and len(way) == 4
    assert {y // 10 for _, y in way[1:-1]} < {1, 3}


def test_ways_on_random_charts_never_touch_land() -> None:
    rng = random.Random(7)
    found = 0
    for _ in range(60):
        w, h = rng.randint(9, 40), rng.randint(9, 40)
        rows = ["".join(rng.choices("~%f", (6, 1, 2), k=w)) for _ in range(h)]
        sea = chart(*rows)
        water = [(x, y) for y in range(h) for x in range(w) if rows[y][x] != "f"]
        a, b = (rng.choice(water) for _ in range(2))
        start = (a[0] * 10 + rng.randrange(10), a[1] * 10 + rng.randrange(10))
        end = (b[0] * 10 + rng.randrange(10), b[1] * 10 + rng.randrange(10))
        reached, queue = {a}, [a]  # the plain answer to whether there is a way at all
        while queue:
            x, y = queue.pop()
            for c in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if c in set(water) - reached:
                    reached.add(c)
                    queue.append(c)
        way = sea.path(start, end)
        assert (way is not None) == (b in reached)
        if way is not None:
            found += 1
            assert way[0] == start and way[-1] == end
            for p, q in zip(way, way[1:], strict=False):
                assert all(rows[y][x] != "f" for x, y in touched(p, q))
    assert found > 10


def test_a_berth_is_the_nearest_water() -> None:
    sea = chart("fffff", "fffff", "ff~ff", "fffff", "~ffff")
    assert sea.berth(at(2, 2), 50) == at(2, 2)
    assert sea.berth((27, 1), 50) == at(2, 2)
    assert sea.berth(at(0, 3), 50) == at(0, 4)
    assert sea.berth(at(2, 0), 15) is None


def test_points_hexes_and_the_picture_agree() -> None:
    errors: list[str] = []
    data = {
        "name": "T", "hex_size": 25, "unit": "miles", "rows": ["~" * 9] * 7,
        "lands": {"~": {"type": "sea", "water": True}},
    }  # fmt: skip
    world = parse_world_map("t", data, errors)
    assert world is not None and not errors
    world = type(world)(**{**world.__dict__, "terrain": Terrain(1, 1, 15000, 16093.44, b"\1")})
    for h in ((0, 0), (3, 2), (8, 6)):
        point = world.point(h)
        assert world.hex_at(point) == h
        assert world.point_percent(point) == pytest.approx(world.percent(h), abs=0.01)
        assert distance(world.percent_point(*world.point_percent(point)), point) < 200
    assert distance(world.point((0, 0)), world.point((0, 1))) == round(25 * 16093.44)


def _pack(tmp_path: Path, table: str, cells: bytes | None) -> Path:
    folder = tmp_path / "saltreach"
    shutil.copytree(SALTREACH, folder)
    with (folder / "isles.toml").open("a") as file:
        file.write(f"\n[terrain]\n{table}\n")
    if cells is not None:
        (folder / "isles.terrain").write_bytes(cells)
    return folder


TABLE = 'file = "isles.terrain"\nwidth = 3\nheight = 2\ncell_metres = 1500\nunit_metres = 1609.344'


def test_a_pack_carries_its_chart(tmp_path: Path) -> None:
    folder = _pack(tmp_path, TABLE, zlib.compress(b"~~f%~f"))
    pack = load_setting_pack(folder)
    assert pack.atlas is not None
    chart = pack.atlas.maps["isles"].terrain
    assert chart is not None and chart.costs == bytes([1, 1, 0, 4, 1, 0])
    assert load_setting_pack(folder).atlas.maps["isles"].terrain is chart  # type: ignore[union-attr]
    assert load_setting_pack(SALTREACH).atlas.maps["isles"].terrain is None  # type: ignore[union-attr]


@pytest.mark.parametrize(
    ("table", "cells", "problem"),
    [
        (TABLE, None, "must be a file inside the pack folder"),
        (TABLE.replace("isles.", "../isles."), None, "must be a file inside the pack folder"),
        (TABLE, b"not packed", "isles.terrain"),
        (TABLE, zlib.compress(b"~~~"), "exactly 3 by 2 cells"),
        (TABLE, zlib.compress(b"~" * 90), "exactly 3 by 2 cells"),
        (TABLE, zlib.compress(b"~~~?~~"), "no land type"),
        (TABLE.replace("= 3", "= 0"), None, "whole numbers above 0"),
        (TABLE.replace("= 3", "= 30000000"), None, "at most"),
        ("width = 3", None, "needs the name of its file"),
    ],
)
def test_a_broken_chart_is_named(tmp_path: Path, table: str, cells: bytes, problem: str) -> None:
    with pytest.raises(SettingPackError) as raised:
        load_setting_pack(_pack(tmp_path, table, cells))
    assert any(problem in line for line in raised.value.problems)
