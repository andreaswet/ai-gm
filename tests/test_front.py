"""How the server hands out the new front end (D-419). ``test_front_browser.py`` uses it."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aigm.registry import available, look_folder
from aigm.session import fake_providers
from aigm.web import create_app, front


@pytest.fixture
def visitor(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Somebody who hasn't signed in, at a server with a built front end."""
    built = tmp_path / "front"
    (built / "assets").mkdir(parents=True)
    (built / "index.html").write_text("<p>new screens</p>")
    (built / "assets" / "index-1a2b.js").write_text("1")
    monkeypatch.setattr(front, "BUILT", built)
    monkeypatch.setenv("AIGM_PASSWORD", "test-password")
    monkeypatch.setenv("AIGM_SECRET_KEY", "test-key")
    monkeypatch.setenv("AIGM_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AIGM_CONFIG", str(tmp_path / "missing.toml"))
    return TestClient(create_app(providers_factory=fake_providers), base_url="https://testserver")


def test_the_front_end_opens_before_signing_in_and_nothing_else_does(visitor: TestClient) -> None:
    page = visitor.get("/play", follow_redirects=False)
    assert page.status_code == 200 and "new screens" in page.text
    assert page.headers["cache-control"] == "no-cache"  # an update shows at the next visit
    assert "default-src 'self'" in page.headers["content-security-policy"]
    built = visitor.get("/play/assets/index-1a2b.js")
    assert built.status_code == 200 and "immutable" in built.headers["cache-control"]
    missing = visitor.get("/play/assets/index-old.js")
    assert missing.status_code == 404 and missing.headers["cache-control"] == "no-cache"
    for path in ("/", "/campaigns/first", "/playing", "/play/../campaigns/first"):
        assert visitor.get(path, follow_redirects=False).status_code == 303, path
    assert visitor.get("/play/assets/%2e%2e/%2e%2e/players.json").status_code == 404


def test_without_built_files_only_the_new_screens_are_missing(
    visitor: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(front, "BUILT", tmp_path / "nowhere")
    assert visitor.get("/play").status_code == 404
    assert visitor.get("/login").status_code == 200


def test_a_games_look_holds_only_files_anyone_may_have(visitor: TestClient) -> None:
    for game in available():
        folder = look_folder(game)
        if folder is None:
            empty = visitor.get(f"/play/look/{game}/look.css")
            assert (empty.status_code, empty.content) == (200, b"")
            continue
        names = {path.name for path in folder.iterdir()}
        assert "look.css" in names
        assert {Path(name).suffix for name in names} <= {".css", ".woff2", ".txt", ".webp", ".svg"}
        for name in names:
            assert visitor.get(f"/play/look/{game}/{name}").status_code == 200
