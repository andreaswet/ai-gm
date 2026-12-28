"""The parts of ``tests/test_web.py`` that play with the d20_dr rules."""

import json
import shutil
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient
from test_api import state_of
from test_web import login, rules_offered

from aigm.session import (
    CampaignSession,
    fake_providers,
)


def test_the_other_pack_is_offered_only_with_the_ruleset_it_fits(
    client: TestClient, tmp_path: Path
) -> None:
    offered = rules_offered(client, tmp_path)
    assert [o for o in offered if o[0].startswith("d20_dr:")] == [
        ("d20_dr:d20_dr-sample", "Sample rules (d20 against a difficulty)")
    ]


def test_the_play_page_draws_a_sea_fight_on_hexes(client: TestClient, tmp_path: Path) -> None:
    root = Path(__file__).parents[3] / "playtests"
    data = tmp_path / "campaigns"
    shutil.copytree(root / "rules" / "d20_dr-sample", data / "rules" / "d20_dr-sample")
    path = data / "sea.sqlite3"
    CampaignSession.create(
        path,
        "d20_dr",
        "Wren",
        3,
        providers_factory=fake_providers,
        rules_pack="d20_dr-sample",
        data_dir=data,
    )
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        for sid, name in (("gull", "The Gull"), ("raven", "The Raven")):
            state["entities"][sid] = {
                "kind": "place",
                "name": name,
                "scale": "area",
                "ship": {"type": "cog"},
            }
        rows = ["." * 8] * 6
        rows[2] = "..#....."
        state["fight"] = {
            "sea": True,
            "round": 1,
            "board": {"rows": rows, "tags": {}},
            "ships": {"gull": {"at": "B4", "facing": 1}, "raven": {"at": "F4", "facing": 4}},
            "party_ship": "gull",
            "foes": ["raven"],
            "wind": 3,
            "weather": {"effect": "fog"},
        }
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    login(client)
    page = client.get("/campaigns/sea")
    assert page.status_code == 200 and "<summary>Sea fight</summary>" in page.text
    assert page.text.count('class="b-open b-hex"') == 47
    assert "The Gull at B4, facing north-east" in page.text
    assert "The Raven at F4, facing south-west" in page.text
    assert "Wind from the south (fog)." in page.text
    seen = state_of(client, "sea")
    here = seen["weather"]["here"]  # the fight's own weather (D-413)
    assert (here["kind"], here["wind_from"]) == ("mist", 180)
    board = seen["board"]
    assert (board["title"], board["grid"], board["width"], board["height"]) == (
        "Sea fight",
        "hex",
        8,
        6,
    )
    assert board["cells"] == [{"at": [2, 2], "kind": "wall", "name": ""}]
    assert board["note"] == "Wind from the south (fog)."
    gull, raven = board["pieces"]
    assert (gull["id"], gull["at"], gull["facing"], gull["party"]) == ("gull", [1, 3], 1, True)
    assert (raven["at"], raven["facing"], raven["party"]) == ([5, 3], 4, False)
