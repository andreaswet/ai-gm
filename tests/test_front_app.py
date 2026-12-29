"""The desktop app itself (D-428), run without a window on the screen: finding the server,
signing in, and playing a game that was started in the browser.

Skipped unless the app is built (``npm run build:app`` in ``front/``) and its Electron is
installed (``npm ci`` in ``front/app/``).
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from test_front_browser import (  # noqa: E402, F401
    PASSWORD,
    Server,
    data,
    heading,
    server,
    shown,
)

from aigm.web import api  # noqa: E402
from aigm.web.players import Players  # noqa: E402

APP = Path(__file__).parents[1] / "front/app"
# The packed app (``npm run pack linux``), which has its own files in it, or Electron on APP.
PACKED = os.environ.get("AIGM_PACKED_APP")
ELECTRON = Path(PACKED or APP / "node_modules/electron/dist/electron")
if not PACKED and not (ELECTRON.is_file() and (APP / "built/index.html").is_file()):
    pytest.skip("the desktop app isn't built", allow_module_level=True)


class Outside(BaseHTTPRequestHandler):
    """Notes who the app tries to reach on the internet."""

    def do_CONNECT(self) -> None:
        self.server.asked.append(self.path)  # type: ignore[attr-defined]
        self.send_error(502)

    do_GET = do_CONNECT

    def log_message(self, *_: object) -> None:
        pass


class Desktop:
    """The app, which can be closed and opened again with what it remembers."""

    def __init__(self, folder: Path, playwright: sync_api.Playwright) -> None:
        self.folder, self.playwright = folder, playwright
        self.problems: list[str] = []
        # Whatever isn't on this computer goes through here, and gets no answer.
        self.outside = HTTPServer(("127.0.0.1", 0), Outside)
        self.asked: list[str] = []
        self.outside.asked = self.asked  # type: ignore[attr-defined]
        threading.Thread(target=self.outside.serve_forever, daemon=True).start()
        self.opened = folder / "opened"  # the addresses it opened in the player's own browser
        # A stand-in for the system's way of opening a link.
        stand_in = folder / "bin/xdg-open"
        stand_in.parent.mkdir(parents=True)
        stand_in.write_text(f'#!/bin/sh\necho "$1" >> "{self.opened}"\n')
        stand_in.chmod(0o755)

    def open(self) -> sync_api.Page:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        self.process = subprocess.Popen(
            [
                str(ELECTRON),
                *([] if PACKED else [str(APP)]),
                f"--user-data-dir={self.folder / 'profile'}",
                f"--remote-debugging-port={port}",
                f"--proxy-server=127.0.0.1:{self.outside.server_port}",
                "--ozone-platform=headless",
                "--ozone-override-screen-size=1920,1080",
                "--no-sandbox",  # a test machine may not let Chromium make its sandbox
            ],
            env={**os.environ, "PATH": f"{self.folder / 'bin'}:{os.environ['PATH']}"},
            stderr=subprocess.DEVNULL,
        )
        until(lambda: answers(port))
        browser = self.playwright.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
        until(lambda: browser.contexts[0].pages)
        page = browser.contexts[0].pages[0]
        page.set_default_timeout(10_000)
        page.on("pageerror", lambda error: self.problems.append(str(error)))
        page.on(
            "console",
            lambda line: "Content Security" in line.text and self.problems.append(line.text),
        )
        return page

    def close(self) -> None:
        if self.process.poll() is None:
            self.process.terminate()
            self.process.wait(10)


def until(ready: Callable[[], object]) -> None:
    for _ in range(200):
        if ready():
            return
        time.sleep(0.05)
    raise AssertionError("it never happened")


def answers(port: int) -> bool:
    with socket.socket() as probe:
        return probe.connect_ex(("127.0.0.1", port)) == 0


@pytest.fixture(scope="module")
def playwright() -> Iterator[sync_api.Playwright]:
    with sync_api.sync_playwright() as started:
        yield started


@pytest.fixture
def desktop(
    tmp_path_factory: pytest.TempPathFactory, playwright: sync_api.Playwright
) -> Iterator[Desktop]:
    desktop = Desktop(tmp_path_factory.mktemp("app"), playwright)
    yield desktop
    desktop.close()
    desktop.outside.shutdown()
    assert desktop.problems == []
    assert desktop.asked == []  # the app talks to nobody but the player's server


def connect(page: sync_api.Page, text: str) -> None:
    page.get_by_label("Server address or invitation link").fill(text)
    page.keyboard.press("Enter")


def as_owner(page: sync_api.Page, server: Server) -> None:  # noqa: F811
    connect(page, server.url)
    page.get_by_text("I run this server").click()
    page.get_by_label("Password").fill(PASSWORD)
    page.keyboard.press("Enter")
    shown(heading(page, "Your campaigns"))


def test_a_game_started_in_the_browser_goes_on_in_the_app(
    desktop: Desktop,
    server: Server,  # noqa: F811
) -> None:
    # The browser version's player, seen from the server.
    browser = desktop.playwright.request.new_context(base_url=f"{server.url}/api/v1/")
    turns = "campaigns/red-reef/turn"
    assert browser.post("login", data={"password": PASSWORD}).ok
    assert browser.post(turns, data={"hero": "", "text": "I stand up"}).ok

    page = desktop.open()
    as_owner(page, server)
    page.get_by_role("link", name="red reef").click()
    shown(page.get_by_role("article", name="Turn 2").get_by_text("I stand up", exact=True))
    page.get_by_label("What do you do?").fill("I sit down")
    page.keyboard.press("Enter")
    shown(page.get_by_role("article", name="Turn 3").get_by_text("I sit down", exact=True))
    assert browser.post(turns, data={"hero": "", "text": "I lie down"}).ok
    shown(page.get_by_role("article", name="Turn 4").get_by_text("I lie down", exact=True))
    browser.dispose()

    # The page never sees the sign-in, and the app remembers it.
    assert page.evaluate("document.cookie") == ""
    desktop.close()
    shown(heading(desktop.open(), "Your campaigns"))


def test_an_invitation_link_finds_the_server_and_signs_in(
    desktop: Desktop,
    server: Server,  # noqa: F811
    data: Path,  # noqa: F811
) -> None:
    players = Players(data)
    tamsin, key = players.add("Tamsin")
    players.seat(tamsin.id, "red-reef", [])
    page = desktop.open()
    connect(page, f" {server.url}/play#key={key} ")
    shown(page.get_by_role("region", name="The story"))
    assert key not in page.url
    page.get_by_role("button", name="Sign out").click()
    shown(heading(page, "Sign in"))
    shown(page.get_by_text(f"Server: 127.0.0.1:{server.port}"))
    page.get_by_role("button", name="Change server").click()
    connect(page, f"{server.url}/play#key=wrong")
    shown(page.get_by_role("alert").filter(has_text="no longer works"))


class Stranger(BaseHTTPRequestHandler):
    """A server that isn't the game's, or that sends the app on to the game's."""

    game = ""

    def do_GET(self) -> None:
        if self.game:
            self.send_response(302)
            self.send_header("Location", self.game + self.path)
            self.end_headers()
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"<h1>Fresh bread</h1>")

    def log_message(self, *_: object) -> None:
        pass


def test_a_wrong_address_says_what_is_wrong(
    desktop: Desktop,
    server: Server,  # noqa: F811
) -> None:
    stranger = HTTPServer(("127.0.0.1", 0), Stranger)
    threading.Thread(target=stranger.serve_forever, daemon=True).start()
    page = desktop.open()
    field = page.get_by_label("Server address or invitation link")
    sync_api.expect(field).to_be_focused()
    for text, line in {
        "two words": "That doesn't look like an address or an invitation link.",
        "file:///etc/passwd": "That doesn't look like an address or an invitation link.",
        "http://game.example": "Use the https address.",
        "localhost.example:8443": "No answer from localhost.example:8443.",
        "127.0.0.1:1": "No answer from 127.0.0.1:1.",
        f"127.0.0.1:{stranger.server_port}/play": "isn't an AI Game Master server.",
    }.items():
        connect(page, text)
        shown(page.get_by_role("alert").filter(has_text=line))
        sync_api.expect(field).to_be_focused()
        assert field.input_value() == text
    assert set(desktop.asked) == {"localhost.example:8443"}
    desktop.asked.clear()
    Stranger.game = server.url
    connect(page, f"127.0.0.1:{stranger.server_port}")
    shown(page.get_by_role("alert").filter(has_text="No answer from"))
    Stranger.game = ""
    stranger.shutdown()
    connect(page, f"127.0.0.1:{server.port}")
    shown(heading(page, "Sign in"))


def test_a_player_can_leave_a_server_that_is_gone(
    desktop: Desktop,
    server: Server,  # noqa: F811
) -> None:
    page = desktop.open()
    as_owner(page, server)
    server.stop()
    page.get_by_role("button", name="Sign out").click()
    shown(heading(page, "Sign in"))
    desktop.close()
    page = desktop.open()
    shown(page.get_by_role("alert").filter(has_text="The server didn't answer."))
    page.get_by_role("button", name="Change server").click()
    page.get_by_role("button", name="Back").click()
    server.start()
    page.get_by_role("button", name="Try again").click()
    shown(heading(page, "Sign in"))  # signed out here, although the server never heard of it


def test_a_new_server_never_gets_the_old_sign_in(
    desktop: Desktop,
    server: Server,  # noqa: F811
) -> None:
    page = desktop.open()
    as_owner(page, server)
    other = Server()  # the same game at another port, which cookies don't tell apart
    page.evaluate("text => aigm.connect(text)", other.url)
    page.reload()
    shown(heading(page, "Sign in"))
    other.stop()


def test_links_open_in_the_players_browser_and_an_old_app_says_so(
    desktop: Desktop,
    server: Server,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    page = desktop.open()
    as_owner(page, server)
    monkeypatch.setattr(api, "VERSION", api.VERSION + 1)
    page.get_by_role("link", name="red reef").click()
    shown(page.get_by_text("This app is older than the server"))
    page.get_by_role("link", name="Open it in the browser").click(modifiers=["Control"])
    page.evaluate("open('https://elsewhere.example/a'); open('file:///etc/passwd')")
    # Last, since Playwright waits for the page that the app refuses to go to.
    page.get_by_role("link", name="Play in the browser").evaluate("link => link.click()")
    until(lambda: desktop.opened.is_file() and len(desktop.opened.read_text().split()) == 3)
    assert set(desktop.opened.read_text().split()) == {
        f"{server.url}/campaigns/red-reef",
        f"{server.url}/play",
        "https://elsewhere.example/a",
    }
    assert page.evaluate("location.href") == "aigm://game/#/c/red-reef"


def test_the_page_reaches_only_the_games_own_part_of_the_server(
    desktop: Desktop,
    server: Server,  # noqa: F811
) -> None:
    page = desktop.open()
    as_owner(page, server)
    found = page.evaluate(
        """async (server) => {
          const paths = ["/api/version", "/campaigns/red-reef", "/admin", "/../main.mjs",
                         "/%2e%2e%2fmain.mjs", "/index.html"];
          const status = async (path) => (await fetch(path)).status;
          return [...await Promise.all(paths.map(status)),
                  await fetch(`${server}/api/version`).then(() => "in", () => "out")];
        }""",
        server.url,
    )
    assert found == [200, 404, 404, 404, 404, 200, "out"]
    assert desktop.problems and all(server.url in line for line in desktop.problems)
    desktop.problems.clear()  # the page's own rules stopped the last try


def test_the_window_is_as_it_was_left(desktop: Desktop) -> None:
    kept = desktop.folder / "profile/settings.json"
    kept.parent.mkdir()
    place = {"x": 100, "y": 50, "width": 1200, "height": 800}
    size = "[outerWidth, outerHeight]"
    for left, opens in (
        (json.dumps({"window": place, "zoom": 2}), [1200, 800]),
        (json.dumps({"window": {**place, "x": 9000}}), [1440, 900]),  # on a screen that is gone
        ("{damaged", [1440, 900]),
        ('{"server": 5, "zoom": "big", "window": {"x": "far"}}', [1440, 900]),
    ):
        kept.write_text(left)
        page = desktop.open()
        shown(heading(page, "Connect to a game"))
        assert page.evaluate(size) == opens
        assert (page.evaluate("innerWidth") < opens[0]) == ('"zoom": 2' in left)
        # Its lettering is its own, since there is no server yet.
        assert page.evaluate("document.fonts.ready.then(all => [...all].map(f => f.status))") == [
            "loaded"
        ]
        desktop.close()
        assert json.loads(kept.read_text())["window"]["width"] == opens[0]
