"""The sample sea with a fine chart made from its hexes, for tests of free sailing (D-238)."""

import shutil
import tomllib
import zlib
from pathlib import Path

from aigm.core.terrain import Terrain
from aigm.core.worldmap import parse_world_map
from aigm.ruleset import IntentError
from aigm.session import CampaignSession, fake_providers
from aigm.session.sailing import Order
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


SHIP = """
[[places]]
id = "gull"
name = "The Gull"
scale = "area"
inside = "gullhaven"
ship = { type = "cog", food = 9, water = 9, rum = 2 }
description = "A round-bellied trader with patched brown sails."

[[starts]]
id = "own_ship"
title = "A ship of your own"
situation = "The Gull lies at the quay, and she is yours."
place = "gull"
ship = "gull"
people = ["marra_quill"]
pace = "relaxed"
"""


def sailing_saltreach(folder: Path) -> SettingPack:
    """The charted sea with a picture and a start aboard the party's own ship."""
    charted_saltreach(folder)
    shutil.copy(ROOT / "settings" / "brackenreach" / "map.png", folder)
    manifest = folder / "setting.toml"
    text = manifest.read_text().replace(
        'start = "gullhaven"', 'start = "gullhaven"\npicture = "map.png"', 1
    )
    for place, x, y in (("gullhaven", 34, 47), ("thorn_landing", 76, 47)):  # their dots
        row = f'id = "{place}"\n'
        assert row in text
        text = text.replace(row, f"{row}position = {{ x = {x}, y = {y} }}\n", 1)
    manifest.write_text(text + SHIP)
    return load_setting_pack(folder)


def sail_in_sight(data: Path, name: str = "sail") -> CampaignSession:
    """A campaign ``name`` with the party at sea, one ship in sight that it can catch within
    hours, and the GM's turn about it played. ``data`` may hold the sample packs already."""
    if not data.exists():
        sailing_saltreach(data / "settings" / "saltreach")
        shutil.copytree(ROOT / "rules" / "d20_dr-sample", data / "rules" / "sea")
    for seed in range(200):
        path = data / f"{name}.sqlite3"
        path.unlink(missing_ok=True)
        game = CampaignSession.create(
            path,
            "d20_dr",
            "Ann",
            seed,
            providers_factory=fake_providers,
            setting_id="saltreach",
            rules_pack="sea",
            data_dir=data,
            start="own_ship",
        )
        order = Order("thorn_landing")
        voyage = game.voyage(order, 0)
        if voyage.stop == "met":
            game.stop_ship(order, 0, voyage.track[-1][0])
            assert (view := game.sea_view()) is not None and not view.sights  # the GM tells first
            game.play_turn(view.tell)
            assert (view := game.sea_view()) is not None
            if [s.does for s in view.sights] == ["holds her course"]:
                try:
                    plan = game.plot(Order(chase=view.sights[0].id), view.clock)
                    if "hour" in plan.takes:
                        return game
                except IntentError:
                    pass
    raise AssertionError("no voyage met a ship that the party can catch")
