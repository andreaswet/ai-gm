"""The new front end in a real browser (D-419): signing in, the campaigns and the connection.

Skipped unless the front end is built (``npm run build`` in ``front/``) and Playwright has a
Chromium, as in ``games/d20/tests/test_browser.py``. ``AIGM_SCREENSHOTS`` names a folder for
the pictures.
"""

from __future__ import annotations

import os
import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
uvicorn = pytest.importorskip("uvicorn")

from aigm.session import CampaignSession, fake_providers  # noqa: E402
from aigm.web import create_app, front  # noqa: E402
from aigm.web.players import Players  # noqa: E402

if not (front.BUILT / "index.html").is_file():
    pytest.skip("the front end isn't built", allow_module_level=True)

PASSWORD = "front-check-password"
SIZES = {"desktop": (1440, 900), "phone": (390, 844)}


class Server:
    """A server that can go away and come back at the same address."""

    def __init__(self) -> None:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self.start()

    def start(self) -> None:
        app = create_app(providers_factory=fake_providers)
        config = uvicorn.Config(
            app,
            host="127.0.0.1",
            port=self.port,
            log_level="error",
            timeout_graceful_shutdown=1,
        )
        self.running = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.running.run, daemon=True)
        self.thread.start()
        for _ in range(100):
            if self.running.started:
                return
            time.sleep(0.05)
        raise RuntimeError("the server did not start")

    def stop(self) -> None:
        self.running.should_exit = True
        self.thread.join(10)


@pytest.fixture
def data(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("AIGM_PASSWORD", PASSWORD)
    monkeypatch.setenv("AIGM_SECRET_KEY", "front-check-key")
    monkeypatch.setenv("AIGM_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("AIGM_CONFIG", str(tmp_path / "aigm.toml"))
    for name in ("red-reef", "salt-and-smoke"):
        CampaignSession.create(
            tmp_path / f"{name}.sqlite3", "simple_d6", "Wren", 3, providers_factory=fake_providers
        ).play_turn("I look around")
    return tmp_path


@pytest.fixture
def server(data: Path) -> Iterator[Server]:
    server = Server()
    yield server
    server.stop()


@pytest.fixture(scope="module")
def chromium() -> Iterator[sync_api.Browser]:
    with sync_api.sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(executable_path=os.environ.get("AIGM_CHROMIUM"))
        except sync_api.Error as exc:
            pytest.skip(f"no Chromium: {exc}")
        yield browser
        browser.close()


@pytest.fixture(params=sorted(SIZES))
def page(request: pytest.FixtureRequest, chromium: sync_api.Browser) -> Iterator[sync_api.Page]:
    width, height = SIZES[request.param]
    context = chromium.new_context(viewport={"width": width, "height": height})
    page = context.new_page()
    page.set_default_timeout(10_000)
    problems: list[str] = []
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on(
        "console",
        lambda line: "Content Security" in line.text and problems.append(line.text),
    )
    yield page
    if folder := os.environ.get("AIGM_SCREENSHOTS"):
        Path(folder).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=Path(folder) / f"front-{request.node.name}.png")
    context.close()
    assert problems == []


def heading(page: sync_api.Page, name: str) -> sync_api.Locator:
    return page.get_by_role("heading", name=name, level=1)


def shown(where: sync_api.Locator) -> None:
    sync_api.expect(where).to_be_visible()


def sign_in(page: sync_api.Page, server: Server, password: str = PASSWORD) -> None:
    page.goto(f"{server.url}/play")
    page.get_by_text("I run this server").click()
    page.get_by_label("Password").fill(password)
    page.keyboard.press("Enter")


def test_the_owner_signs_in_opens_a_campaign_and_signs_out(
    page: sync_api.Page, server: Server
) -> None:
    sign_in(page, server, "wrong")
    shown(page.get_by_role("alert").filter(has_text="Incorrect password."))
    sync_api.expect(page.get_by_label("Password")).to_be_focused()
    page.get_by_label("Password").fill(PASSWORD)
    page.keyboard.press("Enter")
    sync_api.expect(heading(page, "Your campaigns")).to_be_focused()
    page.get_by_role("link", name="red reef").click()
    shown(page.get_by_text("Wren"))
    shown(page.get_by_role("link", name="Open it in the current version"))
    page.reload()  # the address keeps the campaign, and the cookie the player
    shown(page.get_by_text("Wren"))
    page.go_back()
    shown(heading(page, "Your campaigns"))
    page.get_by_role("button", name="Sign out").click()
    shown(heading(page, "Sign in"))
    page.goto(f"{server.url}/play#/c/red-reef")
    page.reload()
    shown(heading(page, "Sign in"))


def test_an_invitation_signs_in_by_itself_and_leaves_the_address(
    page: sync_api.Page, server: Server, data: Path
) -> None:
    players = Players(data)
    tamsin, key = players.add("Tamsin")
    page.goto(f"{server.url}/play#key={key}")
    shown(page.get_by_text("You have no seat in a campaign yet."))
    assert key not in page.url
    players.seat(tamsin.id, "red-reef", [])
    page.get_by_role("button", name="Sign out").click()
    # Pasting the whole link works too, and one campaign opens at once.
    page.get_by_label("Your invitation").fill(f" {server.url}/play#key={key} ")
    page.get_by_role("button", name="Sign in").click()
    shown(page.get_by_text("Wren"))
    assert page.get_by_role("link", name="current version").count() == 0
    players.remove(tamsin.id)  # noticed by the open connection
    page.evaluate("dispatchEvent(new Event('online'))")
    shown(page.get_by_role("alert").filter(has_text="You were signed out."))
    page.goto(f"{server.url}/play#key={key}")
    shown(page.get_by_role("alert").filter(has_text="no longer works"))


def test_the_page_survives_a_restart_and_says_when_it_is_old(
    page: sync_api.Page, server: Server, data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sign_in(page, server)
    page.get_by_role("link", name="red reef").click()
    shown(page.get_by_text("Wren"))
    server.stop()
    shown(page.get_by_text("Connection lost."))
    monkeypatch.setenv("FLY_IMAGE_REF", "a-newer-server")
    server.start()
    shown(page.get_by_text("The game was updated."))
    sync_api.expect(page.get_by_text("Connection lost.")).to_have_count(0)
    page.get_by_role("button", name="Reload").click()
    shown(page.get_by_text("Wren"))
    assert page.get_by_text("The game was updated.").count() == 0


def test_an_old_page_says_so_without_having_seen_the_restart(
    page: sync_api.Page, server: Server, monkeypatch: pytest.MonkeyPatch
) -> None:
    sign_in(page, server)
    shown(heading(page, "Your campaigns"))
    server.stop()
    monkeypatch.setenv("FLY_IMAGE_REF", "a-newer-server")
    server.start()
    assert page.get_by_text("The game was updated.").count() == 0
    page.get_by_role("link", name="red reef").click()
    shown(page.get_by_text("The game was updated."))


def test_an_invitation_opened_during_a_restart_keeps_its_key(
    page: sync_api.Page, server: Server, data: Path
) -> None:
    _, key = Players(data).add("Tamsin")
    page.route("**/api/v1/login", lambda route: route.fulfill(status=502, body="restarting"))
    page.goto(f"{server.url}/play#key={key}")
    shown(page.get_by_role("alert").filter(has_text="The server didn't answer."))
    assert key in page.url
    page.unroute("**/api/v1/login")
    page.get_by_role("button", name="Try again").click()
    shown(heading(page, "Your campaigns"))
    assert key not in page.url


def test_a_mistyped_address_still_opens(page: sync_api.Page, server: Server) -> None:
    page.goto(f"{server.url}/play#key=%")
    shown(page.get_by_role("alert").filter(has_text="no longer works"))
    sign_in(page, server)
    shown(heading(page, "Your campaigns"))
    page.goto(f"{server.url}/play#/c/%")
    shown(page.get_by_text("That campaign is no longer open to you."))


def test_a_campaign_that_is_gone_leads_back_to_the_list(
    page: sync_api.Page, server: Server, data: Path
) -> None:
    sign_in(page, server)
    page.get_by_role("link", name="red reef").click()
    shown(page.get_by_text("Wren"))
    (data / "red-reef.sqlite3").unlink()
    page.evaluate("dispatchEvent(new Event('online'))")
    shown(page.get_by_text("That campaign is no longer open to you."))
    shown(heading(page, "Your campaigns"))
    assert page.get_by_role("link", name="red reef").count() == 0
