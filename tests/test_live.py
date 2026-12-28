"""Every open screen hears that its campaign changed (D-411), over a real connection."""

import json
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient
from test_api import Table, state_of
from test_web import csrf

from aigm.web import live
from aigm.web.screen_data import campaign_state

pytest_plugins = ("test_api",)
LIVE = "/api/v1/campaigns/party/live"
WAIT = 5.0


@pytest.fixture
def server(table: Table, monkeypatch: pytest.MonkeyPatch) -> Iterator[uvicorn.Server]:
    monkeypatch.setattr(live, "BEAT", 0.5)
    config = uvicorn.Config(
        table.app, host="127.0.0.1", port=0, log_level="warning", timeout_graceful_shutdown=1
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    until = time.monotonic() + WAIT
    while not server.started:
        assert thread.is_alive() and time.monotonic() < until, "the server didn't start"
        time.sleep(0.01)
    yield server
    server.should_exit = True
    thread.join(5)
    assert not thread.is_alive(), "an open screen kept the server from stopping"


@contextmanager
def screen(server: uvicorn.Server, device: TestClient) -> Iterator[Iterator[str]]:
    """An open screen: the lines it hears."""
    port = server.servers[0].sockets[0].getsockname()[1]
    cookie = "; ".join(f"{c.name}={c.value}" for c in device.cookies.jar)
    url = f"http://127.0.0.1:{port}{LIVE}"
    with (
        httpx.Client(trust_env=False, timeout=5) as http,
        http.stream("GET", url, headers={"Cookie": cookie}) as heard,
    ):
        assert heard.status_code == 200
        assert heard.headers["content-type"].startswith("text/event-stream")
        yield heard.iter_lines()


def changed(lines: Iterator[str]) -> str:
    """Wait for the next change, past the quiet lines."""
    return heard(lines, "changed")


def heard(lines: Iterator[str], kind: str) -> str:
    """Wait for the next event of a kind, and give its data."""
    until, event = time.monotonic() + WAIT, ""
    for line in lines:
        if line.startswith("event:"):
            event = line.removeprefix("event: ")
        elif line.startswith("data:") and event == kind:
            return line.removeprefix("data: ")
        assert time.monotonic() < until, "no change was announced"
    raise AssertionError("the connection ended")


def write(device: TestClient, text: str, hero: str) -> None:
    body = {"text": json.dumps({"kind": "freeform", "actor": hero, "text": text}), "hero": hero}
    sent = device.post("/api/v1/campaigns/party/turn", json=body)
    assert sent.status_code == 200, sent.text


def test_every_screen_hears_a_turn_and_one_that_was_away_catches_up(
    table: Table, server: uvicorn.Server
) -> None:
    ann, bo, _ = (hero["id"] for hero in state_of(table.owner, "party")["heroes"])
    (first, _), (second, _) = table.invite("Mia", [ann]), table.invite("Tom", [bo])
    with screen(server, second) as toms:
        with screen(server, first) as mias:
            assert changed(mias) and changed(toms)  # each asks for the state on connecting
            write(first, "Look around", ann)
            assert changed(mias) and changed(toms)
            shown = [state_of(device, "party") for device in (first, second)]
            assert shown[0]["turn"] == shown[1]["turn"] == 1
            assert shown[0]["turns"] == shown[1]["turns"]
        # Mia's screen is away for a turn played on today's page.
        page = table.owner.get("/campaigns/party").text
        form = {"action": "Wait", "csrf": csrf(page)}
        assert table.owner.post("/campaigns/party/turn", data=form).status_code == 200
        assert changed(toms)
    with screen(server, first) as mias:
        assert changed(mias)
        assert state_of(first, "party")["turn"] == 2


def test_the_others_hear_that_a_turn_is_being_told(
    table: Table, server: uvicorn.Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    ann = state_of(table.owner, "party")["heroes"][0]["id"]
    told, shown = threading.Event(), campaign_state

    def slow(*args: object) -> object:
        assert told.wait(WAIT)
        return shown(*args)

    monkeypatch.setattr("aigm.web.api.campaign_state", slow)
    turn = threading.Thread(target=write, args=(table.owner, "Look around", ann))
    with screen(server, table.owner) as lines:
        assert changed(lines)
        turn.start()
        assert heard(lines, "telling") == "1"
        told.set()
        assert heard(lines, "telling") == "0"
        assert changed(lines)
    turn.join(WAIT)


def test_a_saved_turn_is_heard_even_when_its_answer_fails(
    table: Table, server: uvicorn.Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    ann = state_of(table.owner, "party")["heroes"][0]["id"]
    device = TestClient(table.app, base_url="https://testserver", raise_server_exceptions=False)
    device.cookies = table.owner.cookies

    def broken(*_: object) -> None:
        raise RuntimeError("the answer can't be built")

    with screen(server, table.owner) as lines:
        assert changed(lines)
        with monkeypatch.context() as patch:
            patch.setattr("aigm.web.api.campaign_state", broken)
            body = {"text": "Wait", "hero": ann}
            assert device.post("/api/v1/campaigns/party/turn", json=body).status_code == 500
        assert changed(lines)
    assert state_of(table.owner, "party")["turn"] == 1


def test_a_screen_stops_hearing_when_its_player_may_not_watch(
    table: Table, server: uvicorn.Server
) -> None:
    device, pid = table.invite("Mia", [])
    with screen(server, device) as lines:
        assert changed(lines)
        seat = {"campaign": "party", "heroes": None}
        assert table.owner.post(f"/api/v1/players/{pid}/seat", json=seat).status_code == 200
        assert not [line for line in lines if line.startswith("data:")]  # and it ends
    assert device.get(LIVE).status_code == 404
    assert TestClient(table.app, base_url="https://testserver").get(LIVE).status_code == 401


def test_a_quiet_connection_is_kept_open_and_an_open_one_never_blocks_a_stop(
    table: Table, server: uvicorn.Server
) -> None:
    lines = screen(server, table.owner)
    quiet = lines.__enter__()
    assert changed(quiet)
    assert next(line for line in quiet if line.startswith(":")) == ": quiet"
    # Left open on purpose: the fixture checks that the server stops all the same.
