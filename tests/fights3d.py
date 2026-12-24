"""Fights for the 3D page's tests (D-256): a saved duel in either ruleset, and a stand-in for the
built Godot view that answers the page at once."""

from __future__ import annotations

import gzip
import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

from test_fight_data import BORG, DRAGONS, _state

from aigm.session import CampaignSession, fake_providers

RULES = Path(__file__).resolve().parents[1] / "playtests" / "rules"
GRID = "P......\n.#..r..\n......F"
RULESETS = {"d20": (DRAGONS, "sample"), "d20_dr": (BORG, "d20_dr-sample")}


def duel(
    data: Path, name: str, ruleset: str, foes: int = 1, hp: int = 4, mate: bool = False
) -> Path:
    """A campaign in the middle of a fight on a small board: Wren, with Tam as her ``mate`` or
    alone, against orcs."""
    rs, pack = RULESETS[ruleset]
    shutil.copytree(RULES / pack, data / "rules" / pack, dirs_exist_ok=True)
    path = data / f"{name}.sqlite3"
    CampaignSession.create(
        path, ruleset, "Wren", 5, providers_factory=fake_providers, rules_pack=pack, data_dir=data
    )
    board = {"objects": [{"at": "D1", "name": "crate"}], "counts_as": {"crate": "half_wall"}}
    with closing(sqlite3.connect(path)) as db, db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        fresh = _state(rs, GRID, "A1", "G3", tags={"r": "rough"}, **board)
        hero = state["entities"]["player"]
        hero.update(hp=40, max_hp=40)
        fight = json.loads(json.dumps(fresh["fight"]).replace('"pc"', '"player"'))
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
        if mate:
            state["entities"]["tam"] = {**hero, "name": "Tam", "hp": 20}
            state["party"] = ["player", "tam"]
            state["scene"]["present"].append("tam")
            fight["board"]["at"]["tam"] = [0, 2]
            fight["board"]["party"] = ["player", "tam"]
        state["fight"] = fight
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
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
