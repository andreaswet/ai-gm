"""The sample sea with a fine chart made from its hexes, for tests of free sailing (D-238)."""

import shutil
import tomllib
import zlib
from pathlib import Path

from aigm.core.terrain import Terrain
from aigm.core.worldmap import parse_world_map
from aigm.session.settings import SettingPack, load_setting_pack

ROOT = Path(__file__).parent.parent / "playtests"
WIDTH, HEIGHT, CELL = 320, 200, 1500


def charted_saltreach(folder: Path) -> SettingPack:
    """Copy the pack to ``folder`` and give its map a chart: each cell is as its hex."""
    shutil.copytree(ROOT / "settings" / "saltreach", folder)
    manifest = folder / "isles.toml"
    data = tomllib.loads(manifest.read_text())
    world = parse_world_map("isles", data, [])
    assert world is not None
    chart = Terrain(WIDTH, HEIGHT, CELL * 10, 16093.44, b"")
    world = type(world)(**{**world.__dict__, "terrain": chart})
    cells = bytearray()
    for y in range(HEIGHT):
        for x in range(WIDTH):
            col, row = world.hex_at(chart.middle((x, y)))
            cells.append(ord(world.rows[row][col]))
    (folder / "isles.terrain").write_bytes(zlib.compress(bytes(cells)))
    with manifest.open("a") as file:
        file.write(
            f'\n[terrain]\nfile = "isles.terrain"\nwidth = {WIDTH}\nheight = {HEIGHT}\n'
            f"cell_metres = {CELL}\nunit_metres = 1609.344\n"
        )
    return load_setting_pack(folder)
