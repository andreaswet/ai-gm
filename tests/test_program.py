"""The desktop program (D-394): what the server tells it in place of a page, and the program
itself, run without a screen against the real app. The second part needs Godot, whose path is in
``GODOT`` or which ``fight3d/build.py`` has fetched; without it, it is skipped."""

from __future__ import annotations

import importlib.util
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from serving import PASSWORD, serving

from aigm.session import CampaignSession, fake_providers
from aigm.web import create_app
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


def _godot() -> tuple[Path, object] | None:
    spec = importlib.util.spec_from_file_location("fight3d_build", ROOT / "fight3d" / "build.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    godot = build.found_godot()
    return (godot, build) if godot else None


GODOT = _godot()


@pytest.mark.skipif(GODOT is None, reason="no Godot: python fight3d/build.py --windows")
def test_the_program_itself(tmp_path: Path) -> None:
    """Sign in, wrongly and rightly, open a campaign and sign out, in the real program."""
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
