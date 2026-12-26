"""The desktop program (D-394): what the server tells it in place of a page, and the program
itself, run without a screen against the real app. The second part needs Godot, whose path is in
``GODOT`` or which ``fight3d/build.py`` has fetched; without it, it is skipped."""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from fights3d import duel
from serving import PASSWORD, serving

from aigm.ruleset import AttackRecord, RollCard
from aigm.session import CampaignSession, fake_providers
from aigm.session.campaign import TurnView
from aigm.web import create_app, program
from aigm.web.program import ACCEPTS

ROOT = Path(__file__).resolve().parents[1]
JSON = {"accept": ACCEPTS}


@pytest.fixture
def app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("AIGM_PASSWORD", PASSWORD)
    monkeypatch.setenv("AIGM_SECRET_KEY", "key")
    monkeypatch.setenv("AIGM_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("AIGM_CONFIG", str(tmp_path / "aigm.toml"))
    _campaign(tmp_path, "the-long-road")
    return TestClient(create_app(providers_factory=fake_providers), base_url="https://testserver")


def _campaign(data: Path, name: str) -> None:
    path = data / f"{name}.sqlite3"
    CampaignSession.create(path, "simple_d6", "Wren", 5, providers_factory=fake_providers)


def test_signing_in_tells_the_program_what_the_pages_show(app: TestClient) -> None:
    asked = app.get("/", headers=JSON).json()  # not signed in, so sent on to the login page
    assert asked["page"] == "login" and asked["error"] == ""
    wrong = app.post("/login", data={"password": "no", "csrf": asked["csrf"]}, headers=JSON)
    assert (wrong.status_code, wrong.json()["error"]) == (401, "Incorrect password.")

    right = {"password": PASSWORD, "csrf": asked["csrf"]}
    told = app.post("/login", data=right, headers=JSON).json()
    assert told["page"] == "campaigns" and told["csrf"] != asked["csrf"]
    (row,) = told["campaigns"]
    assert row == {"name": "the-long-road", "title": "the long road", "note": row["note"]}
    assert row["note"].startswith("Not started yet")
    assert PASSWORD not in str(told)


def test_a_browser_still_gets_pages(app: TestClient) -> None:
    for accept in ("text/html,application/xhtml+xml,*/*;q=0.8", "*/*"):
        page = app.get("/login", headers={"accept": accept})
        assert page.headers["content-type"].startswith("text/html")


def _sign_in(app: TestClient) -> None:
    key = app.get("/login", headers=JSON).json()["csrf"]
    app.post("/login", data={"password": PASSWORD, "csrf": key}, headers=JSON)


def test_a_turn_and_its_undo_are_told_and_can_be_pressed(app: TestClient) -> None:
    _sign_in(app)
    told = app.get("/campaigns/the-long-road", headers=JSON).json()
    assert (told["page"], told["turns"], told["undo"], told["elsewhere"]) == (
        "play",
        [],
        None,
        False,
    )
    assert [hero["name"] for hero in told["party"]] == ["Wren"]

    def press(act: dict, **fields: str) -> dict:
        form = {**act["fields"], **fields, "csrf": told["csrf"]}
        return app.post(act["path"], data=form, headers=JSON).json()

    say = told["say"]
    long = press(say, action="?" + "why " * 501)
    assert "Write a question of up to" in long["error"] and long["say"]["typed"].startswith("?why")
    now = press(say, action="I look for a boat.", actor=say["actor"])
    (turn,) = now["turns"]
    assert turn["said"] == [["I look for a boat.", False]] and turn["told"] and not turn["heading"]
    assert now["say"]["fields"]["after"] == "1"
    for item in now["menu"] + now["tools"]:
        assert app.get(item["path"]).status_code == 200
    assert press(now["undo"]["act"])["turns"] == []


def test_a_fight_is_still_played_in_the_browser(app: TestClient, tmp_path: Path) -> None:
    duel(tmp_path, "duel", "d20_dr", foes=2, mate=True)
    _sign_in(app)
    told = app.get("/campaigns/duel", headers=JSON).json()
    assert told["elsewhere"] and told["path"] == "/campaigns/duel"
    assert [one["foe"] for one in told["here"]] == [True, True]


def _turn(**given: object) -> dict:
    fixed = {"outcome": None, "rolls": (), "intent_error": None, "cost_usd": 0}
    turn = TurnView(**{"turn": 4, "player_input": "I wait.", "narration": "", **fixed, **given})
    return program._turn(turn, "Wren")


def test_how_a_turn_went_is_told_as_on_the_page() -> None:
    blow = AttackRecord(attacker="Wren", target="Orc", hit=True, damage=5)
    back = AttackRecord(attacker="Orc", target="Wren", hit=False, damage=0)
    pressed = _turn(
        pressed=True, player_input="Attack Orc", result="Wren hits", attacks=(blow, back)
    )
    # The sentence stands for the blow it names, and the answer to it keeps its own line.
    assert (pressed["heading"], pressed["said"], pressed["sentence"]) == ("", [], "")
    assert [line[0][0] for line in pressed["lines"]] == ["Wren hits.", "Orc → Wren  "]

    lost = RollCard(title="Panic", outcome="Bo flees", good=False, slip=True)
    test = _turn(
        combat_test="sleight of hand", roll_success=False, roll_odds="likely", cards=(lost,)
    )
    words = "".join(piece for piece, _ in test["lines"][0]).replace("\N{NO-BREAK SPACE}", " ")
    assert words == "Failure · Sleight of hand · Likely"
    assert test["lines"][1] == [("Panic  ", "strong"), ("Bo flees", "muted")]

    other = _turn(actor_name="Bo", unread=("wait",))
    assert other["heading"] == "Bo · Turn 4"
    assert other["said"] == [("I ", False), ("wait", True), (".", False)]


def test_narration_comes_in_pieces_with_how_each_is_written() -> None:
    told = _turn(narration='A **loud** *knock* & <b>.\n\nMara (low): "Who *is* it?"')["told"]
    assert told[0]["words"] == [
        ("A ", ""),
        ("loud", "strong"),
        (" ", ""),
        ("knock", "em"),
        (" & <b>.", ""),
    ]
    assert (told[1]["speaker"], told[1]["manner"]) == ("Mara", "low")
    assert told[1]["words"] == [('"Who ', ""), ("is", "em"), (' it?"', "")]


def _godot() -> tuple[Path, object] | None:
    spec = importlib.util.spec_from_file_location("fight3d_build", ROOT / "fight3d" / "build.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    godot = build.found_godot()
    return (godot, build) if godot else None


GODOT = _godot()


@pytest.mark.skipif(GODOT is None, reason="no Godot: python fight3d/build.py --windows")
def test_the_program_itself(tmp_path: Path) -> None:
    """Sign in, play a turn and take it back, and sign out, in the real program."""
    godot, build = GODOT
    data = tmp_path / "data"
    data.mkdir()
    _campaign(data, "the-long-road")
    project = build.copy(tmp_path / "project", program=True)
    run = [str(godot), "--headless", "--path", str(project)]
    home = {
        "HOME": str(tmp_path),
        "XDG_DATA_HOME": str(tmp_path / "share"),
        "PATH": "/usr/bin:/bin",
    }
    subprocess.run([*run, "--import"], env=home, capture_output=True, timeout=120, check=True)
    with serving(data) as address:
        play = [*run, "-s", str(ROOT / "tests" / "program.gd"), "--", address, PASSWORD]
        ran = subprocess.run(play, env=home, capture_output=True, text=True, timeout=120)
    said = ran.stdout + ran.stderr
    assert ran.returncode == 0 and "ERROR" not in said, said
    kept = "".join(p.read_text() for p in (tmp_path / "share").rglob("settings.cfg"))
    assert address in kept and PASSWORD not in kept
