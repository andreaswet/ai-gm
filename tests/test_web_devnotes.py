"""Developer notes from inside the game (D-188), with an in-memory note store."""

import base64
import json
import logging
import re
import threading
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aigm import web
from aigm.session import campaign_access, fake_providers
from aigm.web import create_app
from aigm.web import storage as web_storage
from aigm.web.devnotes import (
    RECENT,
    NoteError,
    browser_errors,
    github_store,
    new_note_id,
    store_from_env,
    watch_errors,
)

PASSWORD = "test-password"
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 100


class Notes:
    def __init__(self) -> None:
        self.saved: list[tuple[str, dict[str, object], bytes | None]] = []
        self.fail = False

    def __call__(self, note_id: str, record: dict[str, object], picture: bytes | None) -> None:
        if self.fail:
            raise NoteError("GitHub said no")
        self.saved.append((note_id, record, picture))


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AIGM_PASSWORD", PASSWORD)
    monkeypatch.setenv("AIGM_SECRET_KEY", "a-test-signing-key")
    monkeypatch.setenv("AIGM_DATA_DIR", str(tmp_path / "campaigns"))
    monkeypatch.setenv("AIGM_CONFIG", str(tmp_path / "aigm.toml"))
    monkeypatch.delenv("AIGM_DEVNOTES_TOKEN", raising=False)
    monkeypatch.delenv("AIGM_DEVNOTES_REPO", raising=False)
    monkeypatch.setattr(web_storage, "disk_usage", lambda _: (100_000_000, 1, 99_000_000))


def client_for(notes: Notes | None) -> TestClient:
    app = create_app(providers_factory=fake_providers, note_store=notes)
    return TestClient(app, base_url="https://testserver")


@pytest.fixture
def notes() -> Notes:
    return Notes()


@pytest.fixture
def client(env: None, notes: Notes) -> Iterator[TestClient]:
    with client_for(notes) as client:
        yield client


def login(client: TestClient) -> str:
    token = re.search(r'name="csrf" value="([^"]+)"', client.get("/login").text)
    assert token
    client.post("/login", data={"password": PASSWORD, "csrf": token[1]})
    signed_in = re.search(r'name="csrf" value="([^"]+)"', client.get("/").text)
    assert signed_in
    return signed_in[1]


def send(client: TestClient, token: str, **fields: str) -> object:
    data = {"csrf": token, "note": "The door art is upside down", "page": "/", **fields}
    return client.post("/devnotes", data=data, files={"picture": ("page.jpg", JPEG)})


def test_note_window_is_left_out_without_a_store(env: None) -> None:
    with client_for(None) as client:
        token = login(client)
        page = client.get("/").text
        assert "devnote" not in page and "Write a note" not in page
        assert send(client, token).status_code == 404


def test_note_window_is_on_every_signed_in_page(client: TestClient) -> None:
    assert "devnote" not in client.get("/login").text
    login(client)
    page = client.get("/").text
    assert 'id="devnote"' in page and "Write a note" in page and "devnote.js" in page


def test_note_is_saved_with_picture_and_campaign_state(client: TestClient, notes: Notes) -> None:
    token = login(client)
    client.post(
        "/campaigns",
        data={"csrf": token, "name": "first", "ruleset": "simple_d6", "character": "Rowan"},
    )
    client.post("/campaigns/first/turn", data={"csrf": token, "action": "I look around"})
    logging.getLogger("aigm.test").error("Something broke on the server")
    response = send(
        client,
        token,
        page="/campaigns/first",
        errors=json.dumps(["TypeError: x is undefined (play.js:3)"]),
    )
    assert response.status_code == 200 and response.json()["saved"] is True
    [(note_id, record, picture)] = notes.saved
    assert picture == JPEG
    assert record["id"] == note_id and record["status"] == "new"
    assert record["note"] == "The door art is upside down"
    assert record["picture"] == f"notes/{note_id}.jpg"
    assert record["campaign"] == "first" and record["ruleset"] == "simple_d6"
    assert record["turn"] == 1 and record["last_action"] == "I look around"
    assert record["browser_errors"] == ["TypeError: x is undefined (play.js:3)"]
    assert any("Something broke on the server" in line for line in record["server_errors"])


def test_note_outside_a_campaign_has_no_game_state(client: TestClient, notes: Notes) -> None:
    token = login(client)
    response = client.post("/devnotes", data={"csrf": token, "note": "Hi", "page": "/admin"})
    assert response.status_code == 200
    [(_, record, picture)] = notes.saved
    assert picture is None and record["picture"] is None and "campaign" not in record


def test_note_needs_text_and_a_valid_form_token(client: TestClient, notes: Notes) -> None:
    token = login(client)
    assert send(client, token, note="   ").status_code == 400
    assert send(client, "wrong").status_code == 403
    assert notes.saved == []


def test_a_non_jpeg_picture_is_dropped(client: TestClient, notes: Notes) -> None:
    token = login(client)
    data = {"csrf": token, "note": "x", "page": "/"}
    client.post("/devnotes", data=data, files={"picture": ("a.jpg", b"<svg/>")})
    assert notes.saved[0][2] is None


def test_store_failure_is_reported_and_saves_nothing(client: TestClient, notes: Notes) -> None:
    token = login(client)
    notes.fail = True
    response = send(client, token)
    assert response.status_code == 502 and response.json() == {"saved": False}


def test_store_comes_from_both_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AIGM_DEVNOTES_TOKEN", raising=False)
    monkeypatch.setenv("AIGM_DEVNOTES_REPO", "me/notes")
    assert store_from_env() is None
    monkeypatch.setenv("AIGM_DEVNOTES_TOKEN", "t")
    assert store_from_env() is not None
    monkeypatch.setenv("AIGM_DEVNOTES_REPO", "not a repo")
    with pytest.raises(RuntimeError, match="owner/name"):
        store_from_env()


def test_helpers() -> None:
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d-\d\d-\d\dZ-[0-9a-f]{4}", new_note_id())
    assert browser_errors("not json") == [] and browser_errors('{"a": 1}') == []
    assert browser_errors(json.dumps(["a", 2, "b"])) == ["a", "b"]


def test_github_store_puts_picture_then_note(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, str, dict[str, str]]] = []

    class Reply:
        def __enter__(self) -> "Reply":
            return self

        def __exit__(self, *_: object) -> None:
            return None

    def urlopen(request: urllib.request.Request, timeout: float) -> Reply:
        assert request.data is not None
        calls.append((request.get_method(), request.full_url, json.loads(request.data)))
        assert request.get_header("Authorization") == "Bearer secret"
        return Reply()

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    github_store("me/notes", "secret")("n1", {"note": "hi"}, JPEG)
    assert [(m, u.rsplit("/contents/", 1)[1]) for m, u, _ in calls] == [
        ("PUT", "notes/n1.jpg"),
        ("PUT", "notes/n1.json"),
    ]
    assert base64.b64decode(calls[0][2]["content"]) == JPEG
    assert json.loads(base64.b64decode(calls[1][2]["content"])) == {"note": "hi"}

    def refuse(request: urllib.request.Request, timeout: float) -> Reply:
        raise urllib.error.URLError("offline")

    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    with pytest.raises(NoteError):
        github_store("me/notes", "secret")("n2", {}, None)


def test_note_does_not_wait_for_a_running_turn(
    client: TestClient, notes: Notes, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    token = login(client)
    client.post(
        "/campaigns",
        data={"csrf": token, "name": "first", "ruleset": "simple_d6", "character": "Rowan"},
    )
    monkeypatch.setattr(web, "NOTE_WAIT", 0.05)
    held, done = threading.Event(), threading.Event()

    def turn() -> None:  # Another thread holds the campaign, as a running turn does.
        with campaign_access(tmp_path / "campaigns" / "first.sqlite3"):
            held.set()
            done.wait(5)

    worker = threading.Thread(target=turn)
    worker.start()
    held.wait(5)
    try:
        assert send(client, token, page="/campaigns/first").status_code == 200
    finally:
        done.set()
        worker.join()
    record = notes.saved[0][1]
    assert record["campaign"] == "first" and record["busy"] is True and "turn" not in record


def test_server_errors_include_uvicorns_log() -> None:
    watch_errors()
    assert RECENT in logging.getLogger("uvicorn").handlers
    logging.getLogger("uvicorn.error").error("Exception in ASGI application")
    assert RECENT.lines[-1].endswith("uvicorn.error: Exception in ASGI application")
