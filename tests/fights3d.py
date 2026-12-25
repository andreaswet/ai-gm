"""Fights for the play screens' tests (D-259, D-354): a saved duel in either ruleset, a fight at
sea, and a stand-in for the built Godot view that answers the page at once."""

from __future__ import annotations

import gzip
import json
import shutil
import sqlite3
import struct
import zipfile
from contextlib import closing
from pathlib import Path

from test_fight_data import BORG, DRAGONS, _state

from aigm.session import CampaignSession, fake_providers
from aigm.web import fight3d

RULES = Path(__file__).resolve().parents[1] / "playtests" / "rules"
SETTINGS = RULES.parent / "settings"
GRID = "P......\n.#..r..\n......F"
SHORE = "Psswwww\n.#swwww\n.sswwwF"
TAGS = {"r": "rough", "s": "sand", "w": "water"}
RULESETS = {"d20": (DRAGONS, "sample"), "d20_dr": (BORG, "d20_dr-sample")}


def duel(
    data: Path,
    name: str,
    ruleset: str,
    foes: int = 1,
    hp: int = 4,
    mate: bool = False,
    near: bool = False,
    aboard: bool = False,
    setting: str | None = None,
    grid: str = GRID,
    **sheet: object,
) -> Path:
    """A campaign in the middle of a fight on a small board: Wren, with Tam as her ``mate`` or
    alone, against orcs, the first one beside her when ``near``, nowhere special, where the
    ``setting`` starts or ``aboard`` her ship, lashed to theirs. The rest goes on Wren's sheet."""
    rs, pack = RULESETS[ruleset]
    shutil.copytree(RULES / pack, data / "rules" / pack, dirs_exist_ok=True)
    if setting:
        shutil.copytree(SETTINGS / setting, data / "settings" / setting, dirs_exist_ok=True)
    path = data / f"{name}.sqlite3"
    CampaignSession.create(
        path,
        ruleset,
        "Wren",
        5,
        providers_factory=fake_providers,
        setting_id=setting,
        rules_pack=pack,
        data_dir=data,
    )
    board = {"objects": [{"at": "D1", "name": "crate"}], "counts_as": {"crate": "half_wall"}}
    with closing(sqlite3.connect(path)) as db, db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        fresh = _state(rs, grid, "A1", "G3", tags=TAGS, **board)
        hero = state["entities"]["player"]
        hero.update(hp=40, max_hp=40, **sheet)
        fight = json.loads(json.dumps(fresh["fight"]).replace('"pc"', '"player"'))
        if near:
            fight["board"]["at"]["orc"] = [1, 0]
        for n in range(foes):
            foe = "orc" if not n else f"orc_{n + 1}"
            orc = {**fresh["entities"]["orc"], "hp": hp, "max_hp": hp}
            state["entities"][foe] = {**orc, "name": f"Orc {n + 1}" if foes > 1 else "Orc"}
            state["scene"]["present"].append(foe)
            if not n:
                continue
            fight["board"]["at"][foe] = [6 - n // 2, 2 - n % 2]
            if ruleset == "d20":
                fight["cards"][foe] = 2 + n
                fight["fighters"].append(foe)
            else:
                fight["foes"].append(foe)
        if aboard:
            for ship, other in (("gull", "raven"), ("raven", "gull")):
                place = {"kind": "place", "name": f"The {ship.title()}", "scale": "area"}
                state["entities"][ship] = {**place, "ship": {"type": "cog", "boarded": other}}
            state["entities"]["raven"]["in_sight_of"] = state["scene"]["location"] = "gull"
            hero["own_ship"] = "gull"
        if mate:
            state["entities"]["tam"] = {**hero, "name": "Tam", "hp": 20, "dead": False}
            state["party"] = ["player", "tam"]
            state["scene"]["present"].append("tam")
            fight["board"]["at"]["tam"] = [0, 2]
            fight["board"]["party"] = ["player", "tam"]
        state["fight"] = fight
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    return path


def sea_fight(data: Path, name: str, foes: int = 1, peace: bool = False, **ship: object) -> Path:
    """A campaign in the middle of a sea fight: Wren's Gull, off a shore with a reef and rocks,
    against the Raven and more. In ``peace`` they only lie alongside. The rest goes on the
    Raven's ship."""
    shutil.copytree(RULES / "d20_dr-sample", data / "rules" / "d20_dr-sample", dirs_exist_ok=True)
    path = data / f"{name}.sqlite3"
    CampaignSession.create(
        path,
        "d20_dr",
        "Wren",
        3,
        providers_factory=fake_providers,
        rules_pack="d20_dr-sample",
        data_dir=data,
    )
    lie = {"gull": ("B4", 1), "raven": ("F4", 4), "heron": ("H2", 3)}
    ships = {sid: {"at": at, "facing": to} for sid, (at, to) in list(lie.items())[: foes + 1]}
    rows = ["." * 8, "." * 8, "..#.....", "." * 8, "...R....", "L" * 8]
    tags = {"L": "land", "R": "reef"}
    with closing(sqlite3.connect(path)) as db, db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        for sid in ships:
            block = {"type": "cog", **(ship if sid == "raven" else {})}
            place = {"kind": "place", "name": f"The {sid.title()}", "scale": "area"}
            near = {"in_sight_of": "gull"} if peace and sid != "gull" else {}
            state["entities"][sid] = {**place, **near, "ship": block}
        if ship.get("boarded"):
            state["entities"]["gull"]["ship"]["boarded"] = "raven"
        state["entities"]["player"]["own_ship"] = state["scene"]["location"] = "gull"
        state["fight"] = {
            "sea": True,
            "round": 1,
            "board": {"rows": rows, "tags": tags, "closed": ["land", "reef"]},
            "ships": ships,
            "party_ship": "gull",
            "foes": list(ships)[1:],
            "wind": 3,
            "weather": {"effect": "fair"},
        }
        if peace:
            del state["fight"]
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    return path


BURNING = ("flame", "lamp_glass", "window")
TILE = """[gd_resource type="PlaneMesh" format=3]

[resource]
size = Vector2(1.3, 4.3)
center_offset = Vector3({middle})
"""


def finished_place(data: Path, setting: str, place: str) -> Path:
    """A place of one large violet slab, 3 m high, that has the duel's board (#1097). A flame covers
    column C, lamp glass D and a window E."""
    path = data / fight3d.PLACES / setting / f"{place}.zip"
    path.parent.mkdir(parents=True, exist_ok=True)
    about = {
        "looks": {
            "slab": {"colour": "#c030ff", "hue": [0, 0, 0], "grime": 0},
            **{kind: {"kind": kind} for kind in BURNING},
        },
        "boards": {"yard": {"at": [40, -20]}},
        "lamps": [{"at": [44, 5, -19], "strength": 6, "colour": "#ffbc73"}],
    }
    slab = '[gd_resource type="BoxMesh" format=3]\n\n[resource]\nsize = Vector3(200, 6, 200)\n'
    rows = GRID.split("\n")
    corners = ((len(rows[0]) + 10) * 4 + 1) * ((len(rows) + 10) * 4 + 1)
    with zipfile.ZipFile(path, "w") as file:
        file.writestr("place/place.json", json.dumps(about))
        file.writestr("place/shapes/slab.tres", slab)
        for at, kind in enumerate(BURNING):
            middle = f"{40 + (at + 2.5) * 1.5}, 3.03, {-20 + 2.25}"  # a square is 1.5 m
            file.writestr(f"place/shapes/{kind}.tres", TILE.format(middle=middle))
        file.writestr("place/boards/yard.heights", struct.pack("<f", 3.0) * corners)
    return path


STAND_IN = """
window.Engine = class {
  constructor(config) { this.config = config; }
  async startGame() {
    const host = window.fightHost;
    const log = (window.viewLog = []);
    window.fightView = {
      settle(text) { this.data = JSON.parse(text); log.push(["settle", this.data.turn]); },
      play(text) {
        const { events } = JSON.parse(text);
        log.push(["play", events.map((one) => one.do)]);
        events.forEach((one, at) => {
          host.act(at);
          if (one.shot) host.shot(at);
          if (one.do === "attack") host.landed(JSON.stringify({ at, x: 0.5, y: 0.5 }));
          if (one.shot) host.shot(-1);
        });
        setTimeout(() => host.done(), window.slowView ?? 50);
      },
      skip() { log.push(["skip"]); host.done(); },
      hurry() { log.push(["hurry"]); },
      mark(text) { log.push(["mark", JSON.parse(text)]); },
      fit(...edges) { log.push(["fit", edges]); },
      over() {},
    };
    host.rate(JSON.stringify({ frames: 60, draws: 10, triangles: 1000 }));
    host.ready();
  }
};
"""


def stand_in(folder: Path) -> Path:
    """The files of a built view whose engine is the stand-in."""
    folder.mkdir(parents=True, exist_ok=True)
    files = {"index.js": STAND_IN.encode(), "index.wasm": b"wasm", "index.pck": b"pack"}
    for name, content in files.items():
        (folder / f"{name}.gz").write_bytes(gzip.compress(content, mtime=0))
    return folder
