"""Browser flows over real campaigns with offline model providers."""

import json
import re
import shutil
import sqlite3
import stat
import zipfile
import zlib
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from dataclasses import replace
from html import unescape
from io import BytesIO
from pathlib import Path
from threading import Event as ThreadEvent

import pytest
from fastapi.testclient import TestClient
from fights3d import sea_fight
from httpx import Response

from aigm import web
from aigm.core import SCENE_TARGET, Event
from aigm.core.board import parse_board
from aigm.dice import Roll
from aigm.llm import Completion, CompletionError, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers
from aigm.ruleset import Action, Resolution, StateDelta
from aigm.session import (
    INTENT_ERROR_MESSAGE,
    RULES_ERROR_MESSAGE,
    SETTING_UPLOAD_LIMIT,
    CampaignSession,
    campaign_rules_pack,
    fake_providers,
    load_setting_pack,
)
from aigm.web import create_app
from aigm.web import storage as web_storage

PASSWORD = "test-password"
COOKIE = "aigm_session"
ACTION = '{"kind":"test","params":{"attribute":"body"}}'
MB = 1_000_000
STORAGE_WARNING = "Server storage is nearly full."
SETTING_SAMPLE = Path(__file__).parents[1] / "playtests" / "settings" / "brackenreach"


def _h1(here: str, up: str) -> str:
    """The play page's heading: the place, then the wider places it lies in (D-200)."""
    return (
        f'<h1><span class="place-here">{here}</span>'
        f'<span class="place-up"><span class="sep"> · </span>{up}</span></h1>'
    )


@pytest.fixture
def web_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("AIGM_PASSWORD", PASSWORD)
    monkeypatch.setenv("AIGM_SECRET_KEY", "a-test-signing-key")
    monkeypatch.setenv("AIGM_DATA_DIR", str(tmp_path / "campaigns"))
    config = tmp_path / "aigm.toml"
    monkeypatch.setenv("AIGM_CONFIG", str(config))
    monkeypatch.setattr(web_storage, "disk_usage", lambda _: (100 * MB, 30 * MB, 70 * MB))
    return config


@pytest.fixture
def client(web_config: Path) -> Iterator[TestClient]:
    def providers(text: str) -> Providers:
        if text == "Fail this turn":
            raise CompletionError("private provider details", Usage(0, 0, 0))
        return fake_providers(text)

    with TestClient(
        create_app(providers_factory=providers), base_url="https://testserver"
    ) as client:
        yield client


def csrf(html: str) -> str:
    match = re.search(r'name="csrf" value="([^"]+)"', html)
    assert match
    return match[1]


def sheet_of(page: str) -> str:
    """The Sheet drawer of a play page (D-157)."""
    return page.split('id="character-sheet"', 1)[1].split("</dialog>", 1)[0]


def login(client: TestClient) -> str:
    token = csrf(client.get("/login").text)
    response = client.post(
        "/login", data={"password": PASSWORD, "csrf": token}, follow_redirects=False
    )
    assert response.status_code == 303
    cookie = response.headers["set-cookie"].lower()
    assert all(flag in cookie for flag in ("httponly", "secure", "samesite=lax"))
    signed_in_token = csrf(client.get("/").text)
    assert token != signed_in_token
    return signed_in_token


def set_testing_mode(
    client: TestClient, token: str, enabled: bool, name: str = "first"
) -> Response:
    return client.post(
        "/testing-mode",
        data={"csrf": token, "name": name, "enabled": "on" if enabled else "off"},
        follow_redirects=False,
    )


def create_campaign(client: TestClient, token: str, name: str = "first") -> Response:
    return client.post(
        "/campaigns",
        data={"csrf": token, "name": name, "ruleset": "simple_d6", "character": "<Rowan>"},
        follow_redirects=False,
    )


@pytest.mark.parametrize("variable", ["AIGM_PASSWORD", "AIGM_SECRET_KEY"])
def test_startup_requires_both_secrets(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, variable: str
) -> None:
    monkeypatch.delenv(variable)
    with pytest.raises(RuntimeError, match="AIGM_PASSWORD and AIGM_SECRET_KEY"):
        create_app(providers_factory=fake_providers)


@pytest.mark.parametrize(
    ("pricing", "message"),
    [
        ("", r"\[pricing\.intent\]"),
        (
            "[pricing.intent]\ninput_per_million = 1\noutput_per_million = 2\n",
            "Set ANTHROPIC_API_KEY",
        ),
    ],
)
def test_live_startup_rejects_unusable_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, pricing: str, message: str
) -> None:
    monkeypatch.setenv("AIGM_PASSWORD", PASSWORD)
    monkeypatch.setenv("AIGM_SECRET_KEY", "a-test-signing-key")
    monkeypatch.setenv("AIGM_DATA_DIR", str(tmp_path / "campaigns"))
    config = tmp_path / "aigm.toml"
    config.write_text('[models]\nintent = "anthropic:test-model"\n' + pricing)
    monkeypatch.setenv("AIGM_CONFIG", str(config))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    with pytest.raises(ValueError, match=message):
        create_app()


def test_health_and_login_required(client: TestClient) -> None:
    assert client.get("/healthz").status_code == 200
    for path in ("/", "/campaigns/first", "/campaigns/first/story", "/static/play.js", "/docs"):
        response = client.get(path, follow_redirects=False)
        assert response.status_code == 303
        assert response.headers["location"].endswith("/login")
    assert create_campaign(client, "").status_code == 303
    login(client)
    assert client.get("/static/play.js").status_code == 200


def test_login_loads_the_shared_theme_before_authentication(client: TestClient) -> None:
    page = client.get("/login")
    # A version in the address makes browsers fetch a changed file despite the day-long cache.
    version = re.search(r'href="/static/theme\.css\?v=([0-9a-f]{8})"', page.text)
    assert version
    # The script sits in the head: it listens for page changes before the page shows (D-200).
    head = page.text.split("</head>", 1)[0]
    assert f'<script src="/static/theme.js?v={version[1]}"></script>' in head
    script = client.get("/static/theme.js", follow_redirects=False)
    assert script.status_code == 200
    stylesheet = client.get("/static/theme.css")
    assert stylesheet.status_code == 200
    fonts = re.findall(r'url\("(fonts/[^"]+\.woff2)"\)', stylesheet.text)
    assert len(fonts) == 4
    for font in fonts:
        assert client.get(f"/static/{font}").status_code == 200


def test_static_assets_are_cached_by_browsers_and_pages_are_not(client: TestClient) -> None:
    asset_cache = "private, max-age=86400"
    assert client.get("/login").headers["cache-control"] == "no-store"
    stylesheet = client.get("/static/theme.css")
    assert stylesheet.headers["cache-control"] == asset_cache
    font = client.get("/static/fonts/SourceSerif4.woff2")
    assert font.headers["cache-control"] == asset_cache
    unchanged = client.get(
        "/static/theme.css", headers={"If-None-Match": stylesheet.headers["etag"]}
    )
    assert unchanged.status_code == 304 and unchanged.headers["cache-control"] == asset_cache

    protected = client.get("/static/play.js", follow_redirects=False)
    assert protected.status_code == 303 and protected.headers["cache-control"] == "no-store"
    login(client)
    assert client.get("/static/play.js").headers["cache-control"] == asset_cache
    assert client.get("/static/missing.css").headers["cache-control"] == "no-store"
    assert client.get("/").headers["cache-control"] == "no-store"


def test_wrong_password_and_rate_limit(client: TestClient) -> None:
    token = csrf(client.get("/login").text)
    for _ in range(5):
        response = client.post("/login", data={"password": "wrong", "csrf": token})
        assert response.status_code == 401
        assert "Incorrect password" in response.text
    response = client.post("/login", data={"password": PASSWORD, "csrf": token})
    assert response.status_code == 429
    assert response.headers["retry-after"] == "60"
    assert client.get("/", follow_redirects=False).status_code == 303


def test_csrf_logout_and_cookie_tampering(client: TestClient) -> None:
    assert client.post("/login", data={"password": PASSWORD}).status_code == 403
    token = login(client)
    assert create_campaign(client, "wrong-token").status_code == 403
    assert client.post("/logout").status_code == 403
    assert client.post("/logout", data={"csrf": token}, follow_redirects=False).status_code == 303
    assert client.get("/", follow_redirects=False).status_code == 303
    login(client)
    session_cookie = client.cookies[COOKIE]
    client.cookies.clear()
    response = client.get(
        "/", headers={"Cookie": f"{COOKIE}={session_cookie}0"}, follow_redirects=False
    )
    assert response.status_code == 303


@pytest.mark.parametrize("name", ["../outside", "/tmp/outside", r"..\outside", "%2e%2e"])
def test_campaign_path_traversal_rejected(client: TestClient, tmp_path: Path, name: str) -> None:
    assert create_campaign(client, login(client), name).status_code == 400
    assert client.get("/campaigns/%2e%2e").status_code == 400
    assert not list(tmp_path.rglob("*.sqlite3"))


def test_campaign_symlink_is_neither_listed_nor_opened(client: TestClient, tmp_path: Path) -> None:
    login(client)
    outside = tmp_path / "outside.sqlite3"
    outside.touch()
    (tmp_path / "campaigns" / "escape.sqlite3").symlink_to(outside)
    assert "escape" not in client.get("/").text
    assert client.get("/campaigns/escape").status_code == 404


def test_delete_campaign_requires_login_and_csrf(client: TestClient, tmp_path: Path) -> None:
    path = tmp_path / "campaigns" / "first.sqlite3"
    path.write_bytes(b"old campaign")
    form = {"name": "first", "confirmation": "first"}
    assert client.get("/campaigns/first/delete", follow_redirects=False).status_code == 303
    response = client.post("/campaigns/delete", data=form, follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/login"
    token = login(client)
    assert client.post("/campaigns/delete", data=form).status_code == 403
    assert path.read_bytes() == b"old campaign"
    response = client.post(
        "/campaigns/delete", data={**form, "csrf": token}, follow_redirects=False
    )
    assert response.status_code == 303 and not path.exists()


def test_delete_campaign_refuses_unsafe_paths(client: TestClient, tmp_path: Path) -> None:
    token = login(client)
    data = tmp_path / "campaigns"
    outside = tmp_path / "outside.sqlite3"
    outside.write_bytes(b"outside")
    link = data / "link.sqlite3"
    link.symlink_to(outside)
    assert create_campaign(client, token, "with-sidecar").status_code == 303
    sidecar = data / "with-sidecar.sqlite3-wal"
    sidecar.symlink_to(outside)
    for name, status in (("../outside", 400), ("link", 404), ("with-sidecar", 400)):
        response = client.post(
            "/campaigns/delete", data={"name": name, "confirmation": name, "csrf": token}
        )
        assert response.status_code == status
    assert link.is_symlink() and sidecar.is_symlink()
    assert (data / "with-sidecar.sqlite3").is_file()
    assert outside.read_bytes() == b"outside"


def test_delete_campaign_refuses_a_running_turn(web_config: Path) -> None:
    entered, finish = ThreadEvent(), ThreadEvent()

    def providers(text: str) -> Providers:
        entered.set()
        assert finish.wait(10)
        return fake_providers(text)

    with TestClient(
        create_app(providers_factory=providers), base_url="https://testserver"
    ) as client:
        token = login(client)
        assert create_campaign(client, token).status_code == 303
        assert create_campaign(client, token, "second").status_code == 303
        form = {"name": "first", "confirmation": "first", "csrf": token}
        with ThreadPoolExecutor() as pool:
            turn = pool.submit(
                client.post,
                "/campaigns/first/turn",
                data={"action": ACTION, "csrf": token},
                follow_redirects=False,
            )
            try:
                assert entered.wait(5)
                response = client.post("/campaigns/delete", data=form)
                assert response.status_code == 409
                assert "Wait for the turn to finish" in response.text
                assert (web_config.parent / "campaigns" / "first.sqlite3").is_file()
                assert not turn.done()
                other = client.post(
                    "/campaigns/delete", data={**form, "name": "second", "confirmation": "second"}
                )
                assert other.status_code == 200 and 'href="/campaigns/second"' not in other.text
            finally:
                finish.set()
            assert turn.result(timeout=5).status_code == 303
        assert (
            client.post("/campaigns/delete", data=form, follow_redirects=False).status_code == 303
        )


def test_create_play_rolls_and_resume(client: TestClient) -> None:
    token = login(client)
    created = create_campaign(client, token)
    assert created.status_code == 303
    assert create_campaign(client, token).status_code == 409
    play_url = created.headers["location"]
    page = client.get(play_url)
    assert "<h1>first</h1>" in page.text
    assert "Your adventure begins" in page.text
    assert "&lt;Rowan&gt;" in page.text
    assert client.post(f"{play_url}/turn", data={"action": ACTION}).status_code == 403

    set_testing_mode(client, token, True)
    harder = '{"kind":"test","params":{"attribute":"body","odds":"harder"}}'
    played = client.post(f"{play_url}/turn", data={"action": harder, "csrf": token})
    assert played.status_code == 200
    assert played.history[0].status_code == 303
    assert "Turn 1 cost $0.0000" in played.text
    assert 'id="dice-panel"' in played.text
    assert "body test · 1d6: " in played.text
    # The roll card (D-155) names the pool's dice as they landed and the ruleset's words.
    die = re.search(
        r'id="roll-show".*?data-dice="6:([1-6])" aria-label="6-sided die: \1"', played.text, re.S
    )
    assert die and f"body test · 1d6: {die[1]}" in played.text
    assert 'data-outcome="Success"' in played.text or 'data-outcome="Failure"' in played.text
    assert "<dt>Odds</dt><dd>Harder</dd>" in played.text
    assert "You make your move." in played.text

    resumed = client.get(play_url)
    assert "body test · 1d6: " in resumed.text
    assert "<dt>Odds</dt><dd>Harder</dd>" in resumed.text
    assert "You make your move." in resumed.text
    assert 'href="/campaigns/first"' in client.get("/").text
    journal = client.get(f"{play_url}/story").text
    assert "&lt;Rowan&gt; · Turn 1</figcaption>" in journal
    assert 'aria-label="Roll result"' in journal and "<dt>Odds</dt><dd>Harder</dd>" in journal
    assert "body test · 1d6: " not in journal  # the dice panel is on the play page only


def test_campaign_form_offers_valid_settings_and_resumes_at_the_start(
    client: TestClient, tmp_path: Path
) -> None:
    data = tmp_path / "campaigns"
    pack = shutil.copytree(SETTING_SAMPLE, data / "settings" / SETTING_SAMPLE.name)
    (pack.parent / "broken").mkdir()
    token = login(client)
    page = client.get("/").text
    assert '<option value="">None</option>' in page
    assert '<option value="brackenreach">Brackenreach</option>' in page
    assert '<option value="broken">' not in page
    assert "is missing its setting.toml" not in page  # pack errors are for the owner (D-166)
    assert '<p role="alert" class="notice">' in client.get("/admin").text
    assert "is missing its setting.toml" in client.get("/admin").text

    form = {"csrf": token, "name": "mapped", "ruleset": "simple_d6", "character": "Rowan"}
    broken = client.post("/campaigns", data={**form, "setting": "broken"})
    assert broken.status_code == 400
    assert not (data / "mapped.sqlite3").exists()
    created = client.post(
        "/campaigns", data={**form, "setting": "brackenreach"}, follow_redirects=False
    )
    assert created.status_code == 303
    assert _h1("Alderbank", "Mereward") in client.get(created.headers["location"]).text

    pack.rename(pack.with_name("relocated"))
    response = client.get(created.headers["location"])
    assert response.status_code == 409
    assert "Setting 'brackenreach' is missing its setting.toml" in response.json()["detail"]


@pytest.fixture
def mapped_campaign(client: TestClient, tmp_path: Path) -> Path:
    data = tmp_path / "campaigns"
    shutil.copytree(SETTING_SAMPLE, data / "settings" / SETTING_SAMPLE.name)
    response = client.post(
        "/campaigns",
        data={
            "csrf": login(client),
            "name": "mapped",
            "ruleset": "simple_d6",
            "character": "Rowan",
            "setting": SETTING_SAMPLE.name,
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    return data / "mapped.sqlite3"


def test_delete_campaign_and_sidecars_keeps_settings(
    client: TestClient, mapped_campaign: Path
) -> None:
    pack = mapped_campaign.parent / "settings" / SETTING_SAMPLE.name
    settings = {path: path.read_bytes() for path in pack.rglob("*") if path.is_file()}
    sidecars = [
        mapped_campaign.with_name(mapped_campaign.name + suffix)
        for suffix in ("-wal", "-shm", "-journal")
    ]
    for sidecar in sidecars:
        sidecar.write_bytes(b"campaign side file")

    page = client.get("/")
    assert 'href="/campaigns/mapped/delete"' in page.text
    confirmation = client.get("/campaigns/mapped/delete")
    assert confirmation.status_code == 200 and "Delete mapped?" in confirmation.text
    form = {"name": "mapped", "csrf": csrf(confirmation.text)}
    for wrong in ("", "Mapped", "mapped "):
        response = client.post("/campaigns/delete", data={**form, "confirmation": wrong})
        assert response.status_code == 400
        assert "Enter the exact campaign name" in response.text
        assert all(path.is_file() for path in [mapped_campaign, *sidecars])

    response = client.post("/campaigns/delete", data={**form, "confirmation": "mapped"})
    assert response.history[0].status_code == 303 and response.url.path == "/"
    assert "No saved campaigns yet." in response.text
    assert list(mapped_campaign.parent.iterdir()) == [pack.parent]
    assert "Brackenreach" in response.text
    assert {path: path.read_bytes() for path in pack.rglob("*") if path.is_file()} == settings
    assert client.get("/campaigns/mapped/delete").status_code == 404


def test_play_shows_current_place_description_and_map_tab(
    client: TestClient, mapped_campaign: Path
) -> None:
    page = client.get("/campaigns/mapped").text
    assert re.search(  # The heading, the phone's time and place line, the description.
        re.escape(_h1("Alderbank", "Mereward")) + r'.*?<p class="place-line" aria-hidden="true">'
        r'.*?</p>\s*<p class="place-description">'
        r"A ferry village of weathered cottages on the west bank\.</p>",
        page,
        re.S,
    )
    assert '<a href="/campaigns/mapped" aria-current="page">Play</a>' in page
    assert '<a href="/campaigns/mapped/map">Map</a>' in page

    with MemoryStore(mapped_campaign) as store:
        store.save_event(
            Event(
                1,
                1,
                extracted=[
                    StateDelta(
                        "create",
                        "workshop",
                        "",
                        {
                            "kind": "place",
                            "name": "Workshop",
                            "scale": "area",
                            "inside": "alderbank",
                            "description": "Tools lie beneath a <high> roof.",
                        },
                    ),
                    StateDelta("set", SCENE_TARGET, "location", "workshop"),
                ],
            )
        )
    page = client.get("/campaigns/mapped").text
    # The turn that arrived shows the description before its narration, not the top (D-177).
    assert re.search(
        re.escape(_h1("Workshop", "Alderbank · Mereward"))
        + r'\s*<p class="place-line" aria-hidden="true">'
        r"Workshop · Alderbank</p>\s*</header>",
        page,
    )
    assert re.search(
        r'<article class="turn" aria-label="Turn 1".*?</figure>\s*<div class="arrival">\s*'
        r'<p class="kicker">Workshop</p>\s*<p class="place-description">'
        r"Tools lie beneath a &lt;high&gt; roof\.</p>",
        page,
        re.S,
    )
    assert "A ferry village of weathered cottages" not in page
    with MemoryStore(mapped_campaign) as store:
        store.save_event(Event(2, 2))  # staying put shows no second arrival
    page = client.get("/campaigns/mapped").text
    assert page.count('class="arrival"') == 1
    with MemoryStore(mapped_campaign) as store:  # a changed description shows at the top
        store.save_event(
            Event(3, 3, extracted=[StateDelta("set", "workshop", "description", "Now empty.")])
        )
    page = client.get("/campaigns/mapped").text
    assert re.search(r'</p>\s*<p class="place-description">Now empty\.</p>\s*</header>', page)


@pytest.mark.parametrize("with_setting", [False, True])
def test_map_tab_hidden_without_picture(
    client: TestClient, tmp_path: Path, with_setting: bool
) -> None:
    setting = ""
    if with_setting:
        data = tmp_path / "campaigns"
        pack = shutil.copytree(SETTING_SAMPLE, data / "settings" / SETTING_SAMPLE.name)
        manifest = pack / "setting.toml"
        manifest.write_text(manifest.read_text().replace('picture = "map.png"\n', ""))
        setting = pack.name
    response = client.post(
        "/campaigns",
        data={
            "csrf": login(client),
            "name": "first",
            "ruleset": "simple_d6",
            "character": "Rowan",
            "setting": setting,
        },
        follow_redirects=False,
    )
    assert response.status_code == 303
    page = client.get(response.headers["location"]).text
    assert '<a class="button secondary" href="/campaigns/first/people">People</a>' in page
    assert "/campaigns/first/map" not in page
    assert ('class="place-description"' in page) == with_setting
    assert client.get("/campaigns/first/map").status_code == 404
    assert client.get("/campaigns/first/map/picture").status_code == 404
    people = client.get("/campaigns/first/people").text
    assert 'href="/campaigns/first/people" aria-current="page">People</a>' in people
    assert "You haven't met anyone yet." in people


def test_map_marks_current_place_and_nearest_plotted_ancestor(
    client: TestClient, mapped_campaign: Path
) -> None:
    response = client.get("/campaigns/mapped/map")
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    page = response.text
    assert '<a href="/campaigns/mapped/map" aria-current="page">Map</a>' in page
    assert re.search(r'data-place="alderbank"\s+style="--x: 30%; --y: 45%"', page)
    assert "You are here · Alderbank" in page
    assert re.findall(r'class="map-dot" href="#map-place-([\w]+)"', page) == [
        "mereward",
        "alderbank",
        "reedcross",
        "east_landing",
    ]
    assert re.search(
        r'id="map-place-reedcross"[^>]*>\s*<h2>Reedcross</h2>\s*<p>A small market town',
        page,
    )

    with MemoryStore(mapped_campaign) as store:
        store.save_event(
            Event(
                1,
                1,
                extracted=[
                    StateDelta(
                        "create",
                        "mill",
                        "",
                        {
                            "kind": "place",
                            "name": "Mill",
                            "scale": "area",
                            "inside": "reedcross",
                            "position": {"x": 99, "y": 99},
                        },
                    ),
                    StateDelta("set", SCENE_TARGET, "location", "mill"),
                ],
            )
        )
    page = client.get("/campaigns/mapped/map").text
    assert re.search(r'data-place="reedcross"\s+style="--x: 72%; --y: 58%"', page)
    assert "You are here · Reedcross" in page
    assert "#map-place-mill" not in page


def test_map_hides_dots_when_the_pack_says_so(client: TestClient, mapped_campaign: Path) -> None:
    assert "data-hidden-dots" not in client.get("/campaigns/mapped/map").text
    manifest = mapped_campaign.parent / "settings" / SETTING_SAMPLE.name / "setting.toml"
    manifest.write_text("dots = false\n" + manifest.read_text())
    page = client.get("/campaigns/mapped/map").text
    assert '<div class="map-picture" data-hidden-dots>' in page
    assert 'class="map-dot" href="#map-place-alderbank"' in page  # still tappable
    assert "You are here · Alderbank" in page


def test_a_tap_opens_the_map_full_screen(client: TestClient, mapped_campaign: Path) -> None:
    """Issue #453: on a phone a tap on the map opens the picture full-screen, to zoom."""
    page = client.get("/campaigns/mapped/map").text
    assert 'class="map-full-open" type="button" data-opens="map-full"' in page
    full = page.split('<dialog class="map-full" id="map-full"', 1)[1].split("</dialog>", 1)[0]
    assert '<img src="/campaigns/mapped/map/picture" alt="Map of' in full
    assert 'aria-label="Close"' in full


def test_map_with_no_plotted_ancestor_has_no_marker(
    client: TestClient, mapped_campaign: Path
) -> None:
    with MemoryStore(mapped_campaign) as store:
        store.save_event(
            Event(
                1,
                1,
                extracted=[
                    StateDelta("create", "moor", "", {"kind": "place", "scale": "location"}),
                    StateDelta("set", SCENE_TARGET, "location", "moor"),
                ],
            )
        )
    page = client.get("/campaigns/mapped/map").text
    assert 'class="map-dot"' in page
    assert 'class="map-marker"' not in page


def test_map_tab_shows_the_site_map_while_the_party_is_there(
    client: TestClient, mapped_campaign: Path
) -> None:
    pack = mapped_campaign.parent / "settings" / SETTING_SAMPLE.name
    manifest = pack / "setting.toml"
    site_map = b"\x89PNG\r\n\x1a\n site map"
    (pack / "alderbank-map.png").write_bytes(site_map)
    manifest.write_text(
        manifest.read_text().replace(
            "x = 30, y = 45 }", 'x = 30, y = 45 }\nmap = "alderbank-map.png"', 1
        )
    )
    page = client.get("/campaigns/mapped/map").text
    assert "<h1>Alderbank</h1>" in page
    assert 'src="/campaigns/mapped/map/picture?place=alderbank"' in page
    assert re.findall(r'class="map-dot" href="#map-place-([\w]+)"', page) == ["east_landing"]
    assert '<a href="/campaigns/mapped/map?whole=true">Show the map of Brackenreach</a>' in page

    page = client.get("/campaigns/mapped/map?whole=true").text
    assert "<h1>Brackenreach</h1>" in page and "You are here · Alderbank" in page
    assert re.findall(r'class="map-dot" href="#map-place-([\w]+)"', page) == [
        "mereward",
        "alderbank",
        "reedcross",
    ]
    assert '<a href="/campaigns/mapped/map">Show the map of Alderbank</a>' in page

    response = client.get("/campaigns/mapped/map/picture?place=alderbank")
    assert response.status_code == 200 and response.content == site_map
    assert client.get("/campaigns/mapped/map/picture?place=reedcross").status_code == 404

    with MemoryStore(mapped_campaign) as store:
        store.save_event(
            Event(1, 1, extracted=[StateDelta("set", SCENE_TARGET, "location", "east_landing")])
        )
    page = client.get("/campaigns/mapped/map").text
    assert "<h1>Alderbank</h1>" in page and "You are here · East Landing" in page

    # Without a setting map, the tab shows only while the party is at a mapped site.
    manifest.write_text(manifest.read_text().replace('picture = "map.png"\n', ""))
    assert '<a href="/campaigns/mapped/map">Map</a>' in client.get("/campaigns/mapped").text
    with MemoryStore(mapped_campaign) as store:
        store.save_event(
            Event(2, 2, extracted=[StateDelta("set", SCENE_TARGET, "location", "reedcross")])
        )
    assert "/campaigns/mapped/map" not in client.get("/campaigns/mapped").text
    assert client.get("/campaigns/mapped/map").status_code == 404


def test_map_picture_requires_login_and_is_never_publicly_cached(
    client: TestClient, mapped_campaign: Path
) -> None:
    url = "/campaigns/mapped/map/picture"
    response = client.get(url)
    assert response.status_code == 200
    assert response.content == (SETTING_SAMPLE / "map.png").read_bytes()
    assert response.headers["content-type"] == "image/png"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"

    client.cookies.clear()
    response = client.get(url, follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/login"
    assert response.headers["cache-control"] == "no-store"


def _setting_zip(
    manifest: str | None = None,
    *,
    extra: tuple[tuple[str | zipfile.ZipInfo, bytes], ...] = (),
) -> bytes:
    payload = BytesIO()
    if manifest is None:
        manifest = (SETTING_SAMPLE / "setting.toml").read_text()
    with zipfile.ZipFile(payload, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("brackenreach/setting.toml", manifest)
        archive.write(SETTING_SAMPLE / "map.png", "brackenreach/map.png")
        for path, content in extra:
            archive.writestr(path, content)
    return payload.getvalue()


def _upload_setting(client: TestClient, token: str, payload: bytes) -> Response:
    return client.post(
        "/settings/upload",
        data={"csrf": token},
        files={"pack": ("pack.zip", payload, "application/zip")},
        follow_redirects=False,
    )


def test_setting_upload_requires_login_and_csrf(client: TestClient, tmp_path: Path) -> None:
    payload = _setting_zip()
    logged_out = _upload_setting(client, "", payload)
    assert logged_out.status_code == 303 and logged_out.headers["location"] == "/login"
    login(client)
    assert _upload_setting(client, "incorrect", payload).status_code == 403
    assert not (tmp_path / "campaigns" / "settings").exists()


def test_upload_setting_installs_and_lists_pack(client: TestClient, tmp_path: Path) -> None:
    token = login(client)
    page = client.get("/admin").text
    assert 'enctype="multipart/form-data"' in page and 'action="/settings/upload"' in page
    assert "/settings/upload" not in client.get("/").text  # packs live on the admin page (#452)
    payload = _setting_zip(
        extra=(
            ("__MACOSX/brackenreach/._map.png", b"macOS metadata"),
            ("brackenreach/.DS_Store", b"Finder view settings"),
        ),
    )
    uploaded = _upload_setting(client, token, payload)
    assert uploaded.status_code == 303 and uploaded.headers["location"] == "/admin#settings-heading"
    page = client.get(uploaded.headers["location"]).text
    assert "<dt>Brackenreach</dt><dd>4 places · Has map</dd>" in page
    assert '<option value="brackenreach">Brackenreach</option>' in client.get("/").text
    root = tmp_path / "campaigns" / "settings"
    assert [folder.name for folder in root.iterdir()] == ["brackenreach"]
    assert {file.name for file in (root / "brackenreach").iterdir()} == {"setting.toml", "map.png"}


def test_upload_installs_a_setting_with_a_world_map(client: TestClient, tmp_path: Path) -> None:
    token = login(client)
    saltreach = SETTING_SAMPLE.parent / "saltreach"
    payload = BytesIO()
    with zipfile.ZipFile(payload, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.write(saltreach / "setting.toml", "saltreach/setting.toml")
        archive.write(saltreach / "decks.toml", "saltreach/decks.toml")
        chart = (  # and the fine chart ships sail on (D-238)
            '\n[terrain]\nfile = "isles.terrain"\nwidth = 2\nheight = 1\n'
            "cell_metres = 1500\nunit_metres = 1609.344\n"
        )
        archive.writestr("saltreach/isles.toml", (saltreach / "isles.toml").read_text() + chart)
        archive.writestr("saltreach/isles.terrain", zlib.compress(b"~~"))
    uploaded = _upload_setting(client, token, payload.getvalue())
    assert uploaded.status_code == 303, uploaded.text
    root = tmp_path / "campaigns" / "settings" / "saltreach"
    files = {"setting.toml", "decks.toml", "isles.toml", "isles.terrain"}
    assert {f.name for f in root.iterdir()} == files


def test_a_place_made_in_play_shows_on_a_map_with_hidden_dots(
    client: TestClient, tmp_path: Path
) -> None:
    token = login(client)
    pack = tmp_path / "campaigns" / "settings" / "saltreach"
    shutil.copytree(SETTING_SAMPLE.parent / "saltreach", pack)
    shutil.copy(SETTING_SAMPLE / "map.png", pack / "map.png")
    manifest = (pack / "setting.toml").read_text()
    head = 'maps = ["isles.toml"]\n'
    (pack / "setting.toml").write_text(
        manifest.replace(head, head + 'picture = "map.png"\ndots = false\n', 1)
    )
    form = {"csrf": token, "name": "isles", "ruleset": "simple_d6", "character": "Rowan"}
    made = client.post("/campaigns", data={**form, "setting": "saltreach"}, follow_redirects=False)
    assert made.status_code == 303, made.text
    with closing(sqlite3.connect(tmp_path / "campaigns" / "isles.sqlite3")) as db, db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        cove = {"kind": "place", "name": "Smugglers' Cove", "scale": "area", "type": "cove"}
        cove |= {"inside": "thornkey", "at": {"map": "isles", "hex": [11, 2]}}
        state["entities"]["smugglers_cove"] = cove
        hoard = {"kind": "place", "name": "Pirate Hoard", "scale": "location", "type": "cache"}
        hoard |= {"at": {"map": "isles", "hex": [10, 4]}, "lead": "vague", "lead_near": "Thornkey"}
        hoard |= {"lead_area": {"hex": [11, 4], "radius": 2}}
        hoard["lead_told"] = "Gold, somewhere on Thornkey."
        state["entities"]["pirate_hoard"] = hoard
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    page = client.get("/campaigns/isles/map?whole=true").text
    assert "data-hidden-dots" in page
    assert re.findall(r'class="map-dot map-dot-made" href="#map-place-(\w+)"', page) == [
        "smugglers_cove"
    ]
    assert re.findall(r'class="map-area" href="#map-place-(\w+)"', page) == ["pirate_hoard"]
    assert 'aria-label="Pirate Hoard, somewhere in this area"' in page
    assert "Choose a dot or a circle" in page and "Somewhere in this area</p>" in page
    assert "Torn map" not in page
    play = client.get("/campaigns/isles").text
    assert (
        "Points to Pirate Hoard, somewhere around Thornkey</p><p>Gold, somewhere on Thornkey.</p>"
        in play
    )


def test_a_map_in_pieces_shows_how_many_are_found(client: TestClient, tmp_path: Path) -> None:
    token = login(client)
    pack = tmp_path / "campaigns" / "settings" / "saltreach"
    shutil.copytree(SETTING_SAMPLE.parent / "saltreach", pack)
    shutil.copy(SETTING_SAMPLE / "map.png", pack / "map.png")
    manifest = (pack / "setting.toml").read_text()
    head = 'maps = ["isles.toml"]\n'
    (pack / "setting.toml").write_text(manifest.replace(head, head + 'picture = "map.png"\n', 1))
    form = {"csrf": token, "name": "isles", "ruleset": "simple_d6", "character": "Rowan"}
    client.post("/campaigns", data={**form, "setting": "saltreach"}, follow_redirects=False)

    def show(held: list[str], lead: str) -> tuple[str, str]:
        with closing(sqlite3.connect(tmp_path / "campaigns" / "isles.sqlite3")) as db, db:
            state = json.loads(db.execute("SELECT initial_state FROM campaign").fetchone()[0])
            hoard = {"kind": "place", "name": "Pirate Hoard", "scale": "location"}
            hoard |= {"at": {"map": "isles", "hex": [10, 4]}, "lead": lead, "type": "cache"}
            hoard |= {"lead_near": "Thornkey", "lead_told": "Gold, somewhere on Thornkey."}
            hoard |= {"lead_area": {"hex": [11, 4], "radius": 2}}
            hoard["lead_map"] = {"of": 2, "held": held}
            state["entities"]["pirate_hoard"] = hoard
            db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
        return client.get("/campaigns/isles/map").text, client.get("/campaigns/isles").text

    page, play = show(["the torn north corner"], "vague")
    assert "Torn map: 1 of 2 pieces found" in page and "Torn map: 1 of 2 pieces found" in play
    assert "somewhere in this area, torn map, 1 of 2 pieces found" in page
    assert "<li>the torn north corner</li>" in page
    page, play = show(["the torn north corner", "the south half"], "exact")
    assert "Map whole: all 2 pieces found" in page and "Map whole: all 2 pieces found" in play
    assert 'class="map-area"' not in page and "<li>the south half</li>" not in page


def test_upload_reports_all_manifest_problems(client: TestClient, tmp_path: Path) -> None:
    token = login(client)
    manifest = """
name = ""
start = "missing"
picture = "missing.png"
[[places]]
id = "mereward"
name = "Mereward"
scale = "room"
position = {x = 101, y = 24}
"""
    response = _upload_setting(client, token, _setting_zip(manifest))
    assert response.status_code == 400
    for problem in (
        "name must be non-empty text",
        "must name an existing place",
        "picture file",
        "invalid scale",
        "description must be non-empty text",
        "position needs x and y percentages",
    ):
        assert problem in response.text
    assert not list((tmp_path / "campaigns" / "settings").iterdir())


@pytest.mark.parametrize(
    ("path", "error"),
    [
        ("brackenreach/readme.txt", "Unsupported file type in ZIP"),
        ("brackenreach/script.svg", "Unsupported file type in ZIP"),
        ("brackenreach/fake.png", "does not match its file type"),
        ("brackenreach/../../outside.png", "Unsafe path in ZIP"),
        ("/outside.png", "Unsafe path in ZIP"),
        (r"brackenreach\..\outside.png", "Unsafe path in ZIP"),
        ("brackenreach/nested/map.png", "directly inside one pack folder"),
        ("second-pack/other.png", "one pack folder"),
        ("brackenreach/MAP.PNG", "Duplicate file in ZIP"),
    ],
)
def test_upload_rejects_bad_archive_members(
    client: TestClient, tmp_path: Path, path: str, error: str
) -> None:
    token = login(client)
    response = _upload_setting(client, token, _setting_zip(extra=((path, b"text"),)))
    assert response.status_code == 400
    assert error in response.text
    assert not (tmp_path / "outside.png").exists()
    root = tmp_path / "campaigns" / "settings"
    assert not root.exists() or not list(root.iterdir())


def test_upload_rejects_symbolic_links(client: TestClient, tmp_path: Path) -> None:
    token = login(client)
    link = zipfile.ZipInfo("brackenreach/linked.png")
    link.create_system = 3
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    response = _upload_setting(client, token, _setting_zip(extra=((link, b"../outside.png"),)))
    assert response.status_code == 400
    assert "only regular files and folders" in response.text
    assert not (tmp_path / "campaigns" / "settings").exists()


def test_upload_rejects_invalid_zip(client: TestClient, tmp_path: Path) -> None:
    response = _upload_setting(client, login(client), b"Not a ZIP file")
    assert response.status_code == 400
    assert "The ZIP is invalid or damaged" in response.text
    assert not (tmp_path / "campaigns" / "settings").exists()


def test_upload_rejects_malformed_multipart(client: TestClient, tmp_path: Path) -> None:
    login(client)
    response = client.post(
        "/settings/upload",
        headers={"Content-Type": "multipart/form-data; boundary=example"},
        content=b"This is not a multipart form.",
    )
    assert response.status_code == 400
    assert "Invalid upload form" in response.text
    assert not (tmp_path / "campaigns" / "settings").exists()


def test_upload_rejects_file_over_twenty_megabytes(client: TestClient, tmp_path: Path) -> None:
    response = _upload_setting(client, login(client), b"x" * (SETTING_UPLOAD_LIMIT + 1))
    assert response.status_code == 413
    assert "The ZIP must be 20 MB or smaller" in response.text
    assert not (tmp_path / "campaigns" / "settings").exists()


def test_upload_bounds_multipart_body(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(web, "SETTING_FORM_LIMIT", 1024)
    response = _upload_setting(client, login(client), _setting_zip())
    assert response.status_code == 413
    assert "The ZIP must be 20 MB or smaller" in response.text
    assert not (tmp_path / "campaigns" / "settings").exists()


def test_upload_rejects_zip_that_expands_past_limit(client: TestClient, tmp_path: Path) -> None:
    payload = _setting_zip(extra=(("brackenreach/extra.png", b"x" * SETTING_UPLOAD_LIMIT),))
    assert len(payload) < SETTING_UPLOAD_LIMIT
    response = _upload_setting(client, login(client), payload)
    assert response.status_code == 413
    assert "must unpack to 20 MB or less" in response.text
    assert not (tmp_path / "campaigns" / "settings").exists()


def test_upload_refuses_low_storage(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    token = login(client)
    monkeypatch.setattr(web_storage, "disk_usage", lambda _: (100 * MB, 99 * MB, 1 * MB))
    response = _upload_setting(client, token, _setting_zip())
    assert response.status_code == 507
    assert "Server storage is too full to install this setting" in response.text
    assert not (tmp_path / "campaigns" / "settings").exists()


def test_upload_replaces_pack_for_new_campaigns_only(client: TestClient, tmp_path: Path) -> None:
    token = login(client)
    root = tmp_path / "campaigns" / "settings"
    # A pack copied there manually under #108 can also be replaced from the app.
    shutil.copytree(SETTING_SAMPLE, root / "brackenreach")
    form = {"csrf": token, "ruleset": "simple_d6", "character": "Rowan", "setting": "brackenreach"}
    before = client.post("/campaigns", data={**form, "name": "before"}, follow_redirects=False)
    assert before.status_code == 303

    manifest = (SETTING_SAMPLE / "setting.toml").read_text()
    updated = (
        manifest.replace('name = "Brackenreach"', 'name = "New Brackenreach"')
        .replace('name = "Alderbank"', 'name = "New Alderbank"')
        .replace('picture = "map.png"\n', "")
    )
    response = _upload_setting(client, token, _setting_zip(updated))
    assert response.status_code == 303
    assert [folder.name for folder in root.iterdir()] == ["brackenreach"]
    assert "<dt>New Brackenreach</dt><dd>4 places · No map</dd>" in client.get("/admin").text

    after = client.post("/campaigns", data={**form, "name": "after"}, follow_redirects=False)
    assert after.status_code == 303
    assert _h1("Alderbank", "Mereward") in client.get(before.headers["location"]).text
    assert _h1("New Alderbank", "Mereward") in client.get(after.headers["location"]).text


RULES_SAMPLE = Path(__file__).parents[1] / "playtests" / "rules" / "sample" / "rules.toml"
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 16


def _upload_rules(
    client: TestClient,
    token: str,
    *extra: tuple[str, bytes],
    manifest: str | None = None,
    name: str = "sample/rules.toml",
) -> Response:
    payload = BytesIO()
    with zipfile.ZipFile(payload, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(name, RULES_SAMPLE.read_text() if manifest is None else manifest)
        for path, content in extra:
            archive.writestr(path, content)
    return client.post(
        "/rules/upload",
        data={"csrf": token},
        files={"pack": ("pack.zip", payload.getvalue(), "application/zip")},
        follow_redirects=False,
    )


def test_upload_rules_pack_with_pictures(client: TestClient, tmp_path: Path) -> None:
    """Issue #477: a rules pack and its pictures (D-121) are installed from the app."""
    logged_out = _upload_rules(client, "")
    assert logged_out.status_code == 303 and logged_out.headers["location"] == "/login"
    token = login(client)
    assert _upload_rules(client, "incorrect").status_code == 403
    root = tmp_path / "campaigns" / "rules"
    assert not root.exists() and 'action="/rules/upload"' in client.get("/admin").text

    uploaded = _upload_rules(
        client,
        token,
        ("sample/pictures/marsh-folk.png", PNG),
        ("sample/pictures/sizes.toml", b"marsh-folk = 0.8\n"),
        ("sample/pictures/.DS_Store", b"Finder view settings"),
        ("__MACOSX/sample/pictures/._marsh-folk.png", b"macOS metadata"),
    )
    assert uploaded.status_code == 303 and uploaded.headers["location"] == "/admin#rules-heading"
    assert "<li>Sample rules</li>" in client.get("/admin").text
    assert '<option value="d20:sample">Sample rules</option>' in client.get("/").text
    assert {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()} == {
        "sample/rules.toml",
        "sample/pictures/marsh-folk.png",
        "sample/pictures/sizes.toml",
    }
    form = {"csrf": token, "name": "made", "ruleset": "d20", "character": "Wren", "rules": "sample"}
    client.post("/campaigns", data={**form, "build": "on"})
    picture = "/campaigns/made/rules/pictures/marsh-folk.png"
    assert picture in client.get("/campaigns/made/create/player?step=kin").text
    assert client.get(picture).status_code == 200

    # The same folder name replaces the whole pack, pictures included.
    assert _upload_rules(client, token).status_code == 303
    assert [p.name for p in (root / "sample").iterdir()] == ["rules.toml"]
    assert client.get(picture).status_code == 404


def test_a_refused_rules_upload_keeps_the_installed_pack(
    client: TestClient, tmp_path: Path
) -> None:
    token = login(client)
    assert _upload_rules(client, token, ("sample/pictures/marsh-folk.png", PNG)).status_code == 303
    pack = tmp_path / "campaigns" / "rules" / "sample"
    refused: tuple[tuple[dict, str], ...] = (
        ({"manifest": 'name = "Half a pack"\n'}, "d20: "),
        ({"manifest": "name = "}, "d20: "),
        ({"name": "sample/setting.toml"}, "Unsupported file type in ZIP"),
        ({"name": "sample/pictures/reed.png"}, "one pack folder with a rules.toml file"),
        ({"extra": ("sample/notes.txt", b"text")}, "Unsupported file type in ZIP"),
        ({"extra": ("sample/map.png", PNG)}, "Unsupported file type in ZIP"),
        ({"extra": ("sample/pictures/Marsh Folk.png", PNG)}, "lower-case letters"),
        ({"extra": ("sample/pictures/notes.txt", b"text")}, "lower-case letters"),
        ({"extra": ("sample/pictures/reed.png", b"text")}, "does not match its file type"),
        ({"extra": ("sample/pictures/more/reed.png", PNG)}, "pictures in its pictures folder"),
        ({"extra": ("sample/pictures/sizes.toml", b"reed = 9")}, "from 0.25 to 4"),
        ({"extra": ("sample/pictures/sizes.toml", b"Reed = 1")}, "not a picture name"),
        ({"extra": ("sample/pictures/sizes.toml", b"reed =")}, "not valid TOML"),
        ({"extra": ("other/pictures/reed.png", PNG)}, "one pack folder"),
    )
    for how, message in refused:
        extra = (how.pop("extra"),) if "extra" in how else ()
        response = _upload_rules(client, token, *extra, **how)
        assert response.status_code == 400, message
        assert "Rules pack could not be uploaded." in response.text
        assert "Setting pack could not be uploaded." not in response.text
        assert message in response.text
        assert (pack / "rules.toml").read_text() == RULES_SAMPLE.read_text()
        assert [p.name for p in (pack / "pictures").iterdir()] == ["marsh-folk.png"]


def test_failed_replacement_preserves_pack(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    token = login(client)
    assert _upload_setting(client, token, _setting_zip()).status_code == 303
    root = tmp_path / "campaigns" / "settings"
    path = root / "brackenreach" / "setting.toml"
    original = path.read_bytes()
    broken = _setting_zip('name = "Broken"')
    assert _upload_setting(client, token, broken).status_code == 400
    assert path.read_bytes() == original

    rename = Path.rename

    def broken_publish(source: Path, destination: Path) -> Path:
        if source.parent.name.startswith(".upload-") and destination == path.parent:
            assert not destination.exists()
            (previous,) = root.glob(".previous-*/brackenreach/setting.toml")
            assert previous.read_bytes() == original
            raise OSError("install failed")
        return rename(source, destination)

    monkeypatch.setattr(Path, "rename", broken_publish)
    replacement = _setting_zip(original.decode().replace("Brackenreach", "Revised Brackenreach"))
    assert _upload_setting(client, token, replacement).status_code == 500
    assert path.read_bytes() == original
    assert [folder.name for folder in root.iterdir()] == ["brackenreach"]


def test_campaign_pages_show_tabs_and_a_settings_cog_not_the_name(client: TestClient) -> None:
    token = login(client)
    created = create_campaign(client, token, "The-Salt-Road")
    assert created.headers["location"] == "/campaigns/The-Salt-Road"
    page = client.get(created.headers["location"]).text
    assert "<title>The Salt Road · AI Game Master</title>" in page  # the name's one place now
    story = client.get(created.headers["location"] + "/story").text
    assert "<title>Story · The Salt Road" in story and "<h1>Story</h1>" in story  # as its tab
    for path in ("", "/people", "/story"):
        shown = client.get(created.headers["location"] + path).text
        assert 'class="brand"' not in shown and 'class="campaign-tabs"' in shown
        # The cogwheel opens the settings; the way back to the list is its first entry.
        assert '<summary aria-label="Settings" title="Settings">' in shown
        assert '<li><a class="button secondary" href="/">All campaigns</a></li>' in shown
    listing = client.get("/").text
    assert 'class="brand"' in listing and "All campaigns</a></li>" not in listing
    assert 'action="/campaigns/The-Salt-Road/turn"' in page


def test_play_serves_only_variant_a_fonts(client: TestClient) -> None:
    login(client)
    assert client.get("/static/fonts/CormorantGaramond-Italic.woff2").status_code == 200
    assert client.get("/static/fonts/Caveat.woff2").status_code == 404
    assert client.get("/static/fonts/caveat-OFL.txt").status_code == 404
    assert "Caveat" not in client.get("/static/theme.css").text


def test_failed_turn_preserves_action_and_allows_retry(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    token = login(client)
    create_campaign(client, token)
    url = "/campaigns/first/turn"
    failed = client.post(url, data={"action": "Fail this turn", "csrf": token})
    assert failed.status_code == 503
    assert "The turn could not be completed. Try again." in failed.text
    assert "private provider details" not in failed.text
    assert "Turn failed for campaign first: private provider details" in caplog.text
    assert ">Fail this turn</textarea>" in failed.text
    assert 'id="latest-turn"' not in failed.text

    retried = client.post(url, data={"action": "Look around <script>", "csrf": token})
    assert "Turn 1" in retried.text
    assert "You act: Look around &lt;script&gt;" in retried.text


@pytest.mark.parametrize(
    ("action", "message"),
    [
        ('{"kind":"attack","params":{"target":"missing"}}', INTENT_ERROR_MESSAGE),
        ('{"kind":"unknown"}', RULES_ERROR_MESSAGE),
    ],
)
def test_action_failure_is_friendly(client: TestClient, action: str, message: str) -> None:
    token = login(client)
    create_campaign(client, token)
    response = client.post("/campaigns/first/turn", data={"action": action, "csrf": token})
    assert response.status_code == 200
    assert message in unescape(response.text)


def test_admin_page_shows_volume_and_folder_sizes(client: TestClient, tmp_path: Path) -> None:
    data_dir = tmp_path / "campaigns"
    (data_dir / "first.sqlite3").write_bytes(b"x" * 1500)
    (data_dir / "second.sqlite3").write_bytes(b"x" * 2000)
    pack = data_dir / "lore <packs>"
    entries = pack / "entries"
    entries.mkdir(parents=True)
    (pack / "index").write_bytes(b"x" * 500)
    (entries / "intro").write_bytes(b"x" * 2000)
    (data_dir / "empty").mkdir()
    (data_dir / "lost+found").mkdir()
    (data_dir / ".hidden").mkdir()
    (entries / "loop").symlink_to(pack, target_is_directory=True)
    (entries / "linked-file").symlink_to(data_dir / "first.sqlite3")
    (data_dir / "linked-folder").symlink_to(pack, target_is_directory=True)

    login(client)
    page = client.get("/").text  # the players' list has no sizes or folders (#452)
    for name in ("first", "second"):
        assert f"<h2>{name}</h2>" in page and f'href="/campaigns/{name}"' in page
    assert not re.search(r"\d (MB|kB|Bytes)\b", page) and "lore" not in page
    page = client.get("/admin").text
    assert "30.0 MB" in page and "(30.0%)" in page
    assert "70.0 MB" in page and "(70.0%)" in page
    assert re.search(r"<dt>lore &lt;packs&gt;</dt>\s*<dd>2\.5 kB</dd>", page)
    assert re.search(r"<dt>empty</dt>\s*<dd>0 Bytes</dd>", page)
    assert "linked-folder" not in page
    assert "lost+found" not in page
    assert ".hidden" not in page


def test_saved_campaigns_show_last_played_and_place_now(
    client: TestClient, mapped_campaign: Path
) -> None:
    """Issue #452: a saved campaign shows when it was last played and where the party is."""
    entry = re.compile(r'<h2>mapped</h2>\s*<p class="section-note">([^<]*)</p>')
    assert entry.search(client.get("/").text)[1] == "Not started yet · Alderbank"
    with closing(MemoryStore(mapped_campaign)) as store:  # a logged move, as replay reads it
        move = StateDelta("set", SCENE_TARGET, "location", "reedcross")
        store.save_event(Event(turn=1, seed=1, extracted=[move]))
        store.save_event(Event(turn=2, seed=2))
    note = entry.search(client.get("/").text)[1]
    assert re.fullmatch(r"Last played \d{1,2} \w{3} \d{4} · Reedcross", note)


def test_the_menu_links_the_admin_page(client: TestClient) -> None:
    login(client)
    settings = client.get("/").text.split('<details class="settings">', 1)[1]
    assert '<a class="button secondary" href="/admin">Packs and storage</a>' in settings
    page = client.get("/admin").text
    assert "<h1>Packs and storage</h1>" in page and "Server storage" in page


def test_rules_choices_name_rulesets_and_fitting_packs(client: TestClient, tmp_path: Path) -> None:
    """Issue #452: one Rules list by name; a pack is offered only with a ruleset it fits."""
    rules = tmp_path / "campaigns" / "rules"
    for pack in ("sample", "d20_dr-sample"):
        shutil.copytree(RULES_SAMPLE.parents[1] / pack, rules / pack)
    token = login(client)
    page = client.get("/").text
    options = re.findall(r'<option value="([^"]*)">([^<]*)</option>', page.split('id="ruleset"')[1])
    assert options[:3] == [
        ("d20:sample", "Sample rules"),
        ("d20_dr:d20_dr-sample", "Sample rules (d20 against a difficulty)"),
        ("simple_d6", "Simple d6"),
    ]
    assert 'id="rules"' not in page
    form = {"csrf": token, "name": "picked", "ruleset": "d20:sample", "character": "Wren"}
    assert client.post("/campaigns", data=form, follow_redirects=False).status_code == 303
    assert campaign_rules_pack(tmp_path / "campaigns" / "picked.sqlite3") == "sample"


def test_a_new_campaign_has_no_rest_panel_before_turn_one(
    client: TestClient, tmp_path: Path
) -> None:
    """Issue #452: nothing to rest from before the first turn."""
    shutil.copytree(RULES_SAMPLE.parent, tmp_path / "campaigns" / "rules" / "sample")
    token = login(client)
    form = {"csrf": token, "name": "fresh", "ruleset": "d20:sample", "character": "Wren"}
    client.post("/campaigns", data=form)
    assert 'id="open-rest"' not in client.get("/campaigns/fresh").text
    client.post("/campaigns/fresh/turn", data={"action": "I wait.", "csrf": token})
    assert 'id="open-rest"' in client.get("/campaigns/fresh").text


def test_first_moves_hint_only_without_a_ready_made_start(
    client: TestClient, tmp_path: Path
) -> None:
    shutil.copytree(SETTING_SAMPLE, tmp_path / "campaigns" / "settings" / SETTING_SAMPLE.name)
    token = login(client)
    form = {"csrf": token, "ruleset": "simple_d6", "character": "Rowan", "setting": "brackenreach"}
    client.post("/campaigns", data={**form, "name": "own"})
    client.post("/campaigns", data={**form, "name": "brawl", "start": "washed_ashore"})
    client.post("/campaigns", data={**form, "name": "pair", "character": "Rowan, Wren"})
    assert "what your hero does first" in client.get("/campaigns/own").text
    assert "what your heroes do first" in client.get("/campaigns/pair").text
    assert 'id="first-moves"' not in client.get("/campaigns/brawl").text
    client.post("/campaigns/own/turn", data={"action": ACTION, "csrf": token})
    assert 'id="first-moves"' not in client.get("/campaigns/own").text


def test_storage_warning_is_private_and_logs_once_per_crossing(
    client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    used = 81

    def disk_usage(path: Path) -> tuple[int, int, int]:
        assert path == tmp_path / "campaigns"
        # 10 MB is reserved by the filesystem and unavailable to the app.
        return 110 * MB, used * MB, (100 - used) * MB

    monkeypatch.setattr(web_storage, "disk_usage", disk_usage)
    assert STORAGE_WARNING not in client.get("/login").text
    assert "Server storage" not in client.get("/").text
    assert client.get("/healthz").json() == {"status": "ok"}
    assert not caplog.records

    token = login(client)
    create_campaign(client, token)
    assert "See how much is used" in client.get("/").text
    assert STORAGE_WARNING in client.get("/campaigns/first").text
    admin = client.get("/admin").text  # the figures are right there: no link to itself
    assert STORAGE_WARNING in admin and "See how much is used" not in admin
    assert caplog.text.count("Storage is 81.0% used") == 1

    used = 80
    assert STORAGE_WARNING not in client.get("/campaigns/first").text
    used = 81
    assert STORAGE_WARNING in client.get("/campaigns/first").text
    assert caplog.text.count("Storage is 81.0% used") == 2


def test_minimum_storage_refuses_turn_and_preserves_input(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    token = login(client)
    create_campaign(client, token)
    campaign = tmp_path / "campaigns" / "first.sqlite3"
    original = campaign.read_bytes()
    url = "/campaigns/first/turn"
    monkeypatch.setattr(web_storage, "disk_usage", lambda _: (100, 96, 4))

    action = "Look around <outside>"
    refused = client.post(url, data={"action": action, "csrf": token})
    assert refused.status_code == 507
    assert "Server storage is too full to save a new turn." in refused.text
    assert STORAGE_WARNING in refused.text
    assert ">Look around &lt;outside&gt;</textarea>" in refused.text
    assert campaign.read_bytes() == original

    monkeypatch.setattr(web_storage, "disk_usage", lambda _: (100, 95, 5))
    retried = client.post(url, data={"action": action, "csrf": token})
    assert "Turn 1" in retried.text
    assert "You act: Look around &lt;outside&gt;" in retried.text


def test_storage_thresholds_are_loaded_from_config(
    web_config: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    web_config.write_text("[storage]\nstorage_warn_percent = 60.5\nstorage_min_free_percent = 20\n")
    with TestClient(
        create_app(providers_factory=fake_providers), base_url="https://testserver"
    ) as custom:
        token = login(custom)
        create_campaign(custom, token)
        monkeypatch.setattr(web_storage, "disk_usage", lambda _: (1000, 605, 395))
        assert STORAGE_WARNING not in custom.get("/").text
        monkeypatch.setattr(web_storage, "disk_usage", lambda _: (1000, 606, 394))
        assert STORAGE_WARNING in custom.get("/").text
        monkeypatch.setattr(web_storage, "disk_usage", lambda _: (100, 81, 19))
        response = custom.post("/campaigns/first/turn", data={"action": ACTION, "csrf": token})
        assert response.status_code == 507


@pytest.mark.parametrize("value", ["-1", "101", "true", '"80"', "nan"])
def test_invalid_storage_threshold_is_rejected(web_config: Path, value: str) -> None:
    web_config.write_text(f"[storage]\nstorage_warn_percent = {value}\n")
    with pytest.raises(ValueError, match=r"\[storage\]\.storage_warn_percent"):
        create_app(providers_factory=fake_providers)


def test_storage_read_failure_keeps_pages_available_and_refuses_turn(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    token = login(client)
    create_campaign(client, token)

    def unavailable(_: Path) -> tuple[int, int, int]:
        raise OSError("private filesystem error")

    monkeypatch.setattr(web_storage, "disk_usage", unavailable)
    assert "Server storage information is unavailable." in client.get("/admin").text
    assert client.get("/campaigns/first").status_code == 200
    response = client.post("/campaigns/first/turn", data={"action": ACTION, "csrf": token})
    assert response.status_code == 503
    assert "The server could not check its free storage." in response.text
    assert "private filesystem error" not in response.text


def test_play_page_shows_costs_and_what_the_narrator_saw(web_config: Path, tmp_path: Path) -> None:
    def priced(text: str) -> Providers:
        return Providers(
            FakeProvider([Completion('{"kind":"freeform"}', Usage(100, 10, 0.001))]),
            FakeProvider([Completion(f"You act: {text}", Usage(400, 50, 0.01))]),
            FakeProvider([Completion('{"deltas":[]}', Usage(200, 5, 0.002))]),
        )

    with TestClient(create_app(providers_factory=priced), base_url="https://testserver") as client:
        token = login(client)
        create_campaign(client, token)
        set_testing_mode(client, token, True)
        fresh = client.get("/campaigns/first").text
        assert "Total $0.0000" in fresh and "What the narrator saw" not in fresh

        client.post("/campaigns/first/turn", data={"action": "Look", "csrf": token})
        page = client.post("/campaigns/first/turn", data={"action": "Wait", "csrf": token}).text

    assert "Turn 2 cost $0.0130" in page
    assert "Total $0.0260" in page
    assert "Average $0.0130 per turn" in page
    assert "<dt>narrator</dt>" in page and "$0.0100" in page
    assert "400 in / 50 out tokens" in page
    assert "estimated as characters ÷ 4" in page
    assert "rules result" in page and "retrieved events" in page
    # The narrator view is collapsed by default and names who was in the scene.
    assert '<details id="narrator-saw">' in page
    assert "&lt;Rowan&gt; (player)" in page


def _turn_order(html: str, texts: list[str]) -> list[str]:
    found = [t for t in texts if f"You act: {t}<" in html]
    return sorted(found, key=lambda t: html.index(f"You act: {t}<"))


def test_play_page_shows_only_the_last_three_turns(client: TestClient) -> None:
    token = login(client)
    create_campaign(client, token)
    page = client.get("/campaigns/first").text
    assert "Your adventure begins" in page
    assert 'href="/campaigns/first/story"' in page

    actions = [f"step {n}" for n in range(1, 6)]
    for action in actions[:2]:
        page = client.post("/campaigns/first/turn", data={"action": action, "csrf": token}).text
    # Fewer than three turns: all of them, after the opening text.
    assert _turn_order(page, actions) == ["step 1", "step 2"]
    assert page.index("Your adventure begins") < page.index("You act: step 1")

    for action in actions[2:]:
        page = client.post("/campaigns/first/turn", data={"action": action, "csrf": token}).text
    assert _turn_order(page, actions) == ["step 3", "step 4", "step 5"]
    assert "Your adventure begins" not in page
    assert page.index('id="latest-turn"') > page.index("You act: step 4")
    assert page.index("You act: step 5") < page.index('id="composer"')


DIAGNOSTICS = (
    "Turn 1 cost",
    "Total $",
    "Average $",
    "Cost and input",
    "What the narrator saw",
    'id="scene-now"',
)


def test_testing_mode_shows_diagnostics_and_is_remembered(client: TestClient) -> None:
    token = login(client)
    create_campaign(client, token)
    create_campaign(client, token, "second")
    for name in ("first", "second"):
        client.post(f"/campaigns/{name}/turn", data={"action": ACTION, "csrf": token})

    # Off by default: the story, sheet and story link only.
    normal = client.get("/campaigns/first").text
    assert not [d for d in DIAGNOSTICS if d in normal]
    assert "data-open-sheet" in normal and 'id="open-data"' not in normal
    assert "10/10 HP" in sheet_of(normal)
    assert "<dt>Odds</dt><dd>Normal</dd>" in normal
    assert "<dt>Test</dt><dd>Body test</dd>" in normal
    assert re.search(
        r'<dt>Result</dt><dd><strong class="(?:hit|miss)">(Success|Failure)</strong>', normal
    )
    # The dice panel is for every player, not only in testing mode (D-065).
    assert 'aria-controls="dice-panel"' in normal and "body test · 2d6: " in normal
    assert 'href="/campaigns/first/story"' in normal and "You make your move." in normal
    assert 'aria-pressed="false">Testing mode: off' in normal

    # The toggle needs the form token and changes nothing but a browser cookie.
    assert client.post("/testing-mode", data={"enabled": "on"}).status_code == 403
    turned_on = set_testing_mode(client, token, True)
    assert turned_on.status_code == 303
    assert turned_on.headers["location"] == "/campaigns/first"
    cookie = turned_on.headers["set-cookie"].lower()
    assert all(flag in cookie for flag in ("httponly", "secure", "samesite=lax", "max-age"))

    # On: every diagnostic, after a reload and on another campaign too.
    for name in ("first", "second"):
        page = client.get(f"/campaigns/{name}").text
        assert [d for d in DIAGNOSTICS if d not in page] == []
        assert 'aria-pressed="true">Testing mode: on' in page
        assert 'id="open-data"' in page and ">Data</button>" in page
    assert client.get("/campaigns/first/turn").status_code == 405  # nothing else changed

    # Off again; a bad campaign name just goes back to the list.
    set_testing_mode(client, token, False)
    assert not [d for d in DIAGNOSTICS if d in client.get("/campaigns/first").text]
    assert set_testing_mode(client, token, True, "../x").headers["location"] == "/"

    # Testing mode is not an access control: signed out, nothing is shown.
    client.post("/logout", data={"csrf": token})
    assert client.get("/campaigns/first", follow_redirects=False).status_code == 303
    assert client.post("/testing-mode", follow_redirects=False).status_code == 303


def test_scene_now_shows_the_scene_after_a_move(web_config: Path) -> None:
    usage = Usage(0, 0, 0.0)
    moves = {
        "I go to the tavern": (
            'You enter the tavern; Mara follows with a lamp.\n\nMara (quietly): "Mind the step."',
            {
                "deltas": [
                    {
                        "op": "create",
                        "target": "vale",
                        "value": {"kind": "place", "name": "Alderhush Valley", "scale": "region"},
                    },
                    {
                        "op": "create",
                        "target": "greywick",
                        "value": {
                            "kind": "place",
                            "name": "Greywick",
                            "scale": "location",
                            "inside": "vale",
                        },
                    },
                    {
                        "op": "create",
                        "target": "tavern",
                        "value": {
                            "kind": "place",
                            "name": "The Salty Dog",
                            "scale": "area",
                            "inside": "greywick",
                        },
                    },
                    {
                        "op": "create",
                        "target": "mara",
                        "path": "",
                        "value": {"kind": "character", "name": "Mara", "label": "the ferrier"},
                    },
                    {
                        "op": "create",
                        "target": "porter",
                        "path": "",
                        "value": {"kind": "character", "label": "the porter", "role": "Watch"},
                    },
                ],
                "scene": {"location": "tavern", "came_along": [], "arrived": ["mara", "porter"]},
            },
        ),
        "I go to the yard": (
            "You step into the yard alone.",
            {
                "deltas": [
                    {"op": "create", "target": "yard", "path": "", "value": {"kind": "place"}},
                ],
                "scene": {"location": "yard", "came_along": []},
            },
        ),
    }

    def scripted(text: str) -> Providers:
        narration, extracted = moves[text]
        return Providers(
            FakeProvider([Completion('{"kind":"freeform"}', usage)]),
            FakeProvider([Completion(narration, usage)]),
            FakeProvider([Completion(json.dumps(extracted), usage)]),
        )

    with TestClient(
        create_app(providers_factory=scripted), base_url="https://testserver"
    ) as client:
        token = login(client)
        create_campaign(client, token)
        set_testing_mode(client, token, True)
        fresh = client.get("/campaigns/first").text
        assert "Scene now (before the first turn)" in fresh

        arrived = client.post(
            "/campaigns/first/turn", data={"action": "I go to the tavern", "csrf": token}
        ).text
        assert _h1("The Salty Dog", "Greywick · Alderhush Valley") in arrived
        assert "&lt;Rowan&gt; · Turn 1</figcaption>" in arrived
        assert '<span class="speaker">Mara</span> – <em>quietly</em>' in arrived
        assert 'aria-label="Roll result"' not in arrived
        cast = arrived.split('<ul class="cast-list">', 1)[1].split("</ul>", 1)[0]
        assert "<strong>Mara</strong>" in cast and "the ferrier" not in cast
        assert "<strong>the porter</strong>" in cast and "Watch" in cast
        assert re.findall(r'<meter.*?aria-label="(.*?) HP"', cast) == ["&lt;Rowan&gt;"]
        page = client.post(
            "/campaigns/first/turn", data={"action": "I go to the yard", "csrf": token}
        ).text
        journal = client.get("/campaigns/first/story").text
        assert journal.count('<h2 class="journal-chapter">Alderhush Valley</h2>') == 1
        city_heading = journal.index('<h3 class="journal-location">Greywick</h3>')
        tavern_heading = journal.index('<h4 class="journal-place">The Salty Dog</h4>')
        yard_heading = journal.index('<h4 class="journal-place">yard</h4>')
        assert city_heading < yard_heading < tavern_heading

    saw = page.split('id="narrator-saw"', 1)[1].split("</details>", 1)[0]
    now = page.split('id="scene-now"', 1)[1].split("</details>", 1)[0]
    assert "What the narrator saw (start of turn 2)" in saw
    assert "Scene now (after turn 2)" in now
    # The narrator saw the old location at the start of turn 2; Scene now has the new one.
    assert "<dd>The Salty Dog (tavern)</dd>" in saw and "Mara (mara)" in saw
    assert "<dd>yard</dd>" in now and "Mara" not in now
    assert "<dd>&lt;Rowan&gt; (player)</dd>" in now


def test_story_page_lists_every_turn_newest_first_and_pages(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert client.get("/campaigns/first/story", follow_redirects=False).status_code == 303
    token = login(client)
    create_campaign(client, token)
    actions = [f"step {n}" for n in range(1, 6)]
    for action in actions:
        client.post("/campaigns/first/turn", data={"action": action, "csrf": token})

    story = client.get("/campaigns/first/story").text
    assert _turn_order(story, actions) == actions[::-1]
    assert story.index("You act: step 1") < story.index("Your adventure begins")
    assert "Page 1 of" not in story

    monkeypatch.setattr(web, "STORY_PAGE_SIZE", 2)
    first = client.get("/campaigns/first/story").text
    assert _turn_order(first, actions) == ["step 5", "step 4"]
    assert "Page 1 of 3" in first and 'href="/campaigns/first/story?page=2"' in first
    assert "Your adventure begins" not in first
    last = client.get("/campaigns/first/story?page=3").text
    assert _turn_order(last, actions) == ["step 1"] and "Your adventure begins" in last
    assert 'href="/campaigns/first/story?page=2">Newer turns' in last
    beyond = client.get("/campaigns/first/story?page=99").text
    assert "Page 3 of 3" in beyond
    assert client.get("/campaigns/missing/story").status_code == 404


def test_journal_groups_consecutive_turns_by_their_recorded_location(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    token = login(client)
    create_campaign(client, token)
    path = tmp_path / "campaigns" / "first.sqlite3"
    with MemoryStore(path) as store:
        store.save_event(Event(1, 1, narration="You set out."))
        store.save_event(
            Event(
                2,
                2,
                narration='The porter (quietly): "Come in."',
                extracted=[
                    StateDelta("create", "gate", "", {"kind": "place", "label": "the gate"}),
                    StateDelta("set", SCENE_TARGET, "location", "gate"),
                ],
            )
        )
        store.save_event(Event(3, 3, narration="The porter waits."))
        store.save_event(
            Event(
                4,
                4,
                narration="You cross the yard.",
                extracted=[
                    StateDelta("create", "yard", "", {"kind": "place", "name": "Courtyard"}),
                    StateDelta("set", SCENE_TARGET, "location", "yard"),
                ],
            )
        )
        store.save_event(
            Event(
                5,
                5,
                narration="You return through the gate.",
                extracted=[
                    StateDelta("create", "gate", "name", "Gate of <Ash>"),
                    StateDelta("set", SCENE_TARGET, "location", "gate"),
                ],
            )
        )

    url = "/campaigns/first/story"
    page = client.get(url).text
    headings = re.findall(r"<h2>(.*?)</h2>", page)
    assert headings == [
        "Gate of &lt;Ash&gt;",
        "Courtyard",
        "the gate",
        "Location unknown",
        "Opening",
    ]
    assert '<span class="speaker">The porter</span> – <em>quietly</em>' in page
    assert page.index("<h2>the gate</h2>") < page.index('aria-label="Turn 3"')
    assert page.index('aria-label="Turn 2"') < page.index("<h2>Location unknown</h2>")

    monkeypatch.setattr(web, "STORY_PAGE_SIZE", 3)
    second = client.get(f"{url}?page=2").text
    assert re.findall(r"<h2>(.*?)</h2>", second) == ["the gate", "Location unknown", "Opening"]
    assert '<article class="turn journal-entry" aria-label="Turn 2">' in second


def test_play_and_journal_show_places_across_moves(client: TestClient, tmp_path: Path) -> None:
    token = login(client)
    create_campaign(client, token)
    places = (
        ("vale", "Alderhush Valley", "region", None),
        ("town", "Thornby", "location", "vale"),
        ("tavern", "The Salty Dog", "area", "town"),
        ("market", "Market Square", "area", "town"),
    )
    creations = []
    for eid, name, scale, parent in places:
        attrs = {"kind": "place", "name": name, "scale": scale}
        if parent:
            attrs["inside"] = parent
        creations.append(StateDelta("create", eid, "", attrs))

    path = tmp_path / "campaigns" / "first.sqlite3"
    with MemoryStore(path) as store:
        for turn, eid in enumerate(("town", "tavern", "market", "tavern", "town", "market"), 1):
            move = StateDelta("set", SCENE_TARGET, "location", eid)
            store.save_event(Event(turn, turn, extracted=[*(creations if turn == 1 else []), move]))

    story = client.get("/campaigns/first/story").text
    assert story.count('<h2 class="journal-chapter">Alderhush Valley</h2>') == 1
    headings_and_turns = re.findall(
        r'<h[34] class="journal-(?:location|place)">(.*?)</h[34]>\s*'
        r'<article class="turn journal-entry" aria-label="Turn (\d+)">',
        story,
    )
    assert headings_and_turns == [
        ("Market Square", "6"),
        ("Thornby", "5"),
        ("The Salty Dog", "4"),
        ("Market Square", "3"),
        ("The Salty Dog", "2"),
        ("Thornby", "1"),
    ]
    play = client.get("/campaigns/first").text
    assert _h1("Market Square", "Thornby · Alderhush Valley") in play


def test_narration_shows_emphasis_and_escapes_html(client: TestClient) -> None:
    token = login(client)
    create_campaign(client, token)
    action = "She *whispers* the name. **Stop!** 5 * 3 <script>alert(1)</script>"
    page = client.post("/campaigns/first/turn", data={"action": action, "csrf": token}).text
    narration = (
        "You act: She <em>whispers</em> the name. <strong>Stop!</strong> 5 * 3 "
        "&lt;script&gt;alert(1)&lt;/script&gt;</p>"
    )
    assert narration in page
    assert "<script>alert(1)" not in page
    assert narration in client.get("/campaigns/first/story").text


def test_combat_roll_slip_and_scene_health(web_config: Path) -> None:
    def providers(text: str) -> Providers:
        usage = Usage(0, 0, 0)
        intent = {
            "kind": "attack",
            "params": {"target": "hound"},
            "foes": [{"id": foe} for foe in ("hound", "guard", "scout")],
        }
        narration = "The hound falls. The guard lands a blow, but the scout swings wide."
        return Providers(
            FakeProvider([Completion(json.dumps(intent), usage)]),
            FakeProvider([Completion(narration, usage)]),
            FakeProvider([Completion('{"deltas":[]}', usage)]),
        )

    name = "mill-at-dusk"
    path = web_config.parent / "campaigns" / f"{name}.sqlite3"
    path.parent.mkdir()
    campaign = CampaignSession.create(path, "simple_d6", "Rowan", 5, providers_factory=providers)
    cast = [
        StateDelta(
            "create",
            eid,
            "",
            {**attrs, "kind": "character", "name": label},
        )
        for eid, label, attrs in (
            ("hound", "Hound", {"hp": 1, "max_hp": 2, "attack": 2}),
            ("guard", "Mill guard", {"hp": 4, "max_hp": 4, "attack": 2}),
            ("scout", "Scout", {"hp": 3, "max_hp": 3, "attack": 2}),
            ("miller", "Miller", {"role": "Witness"}),
        )
    ]
    with MemoryStore(path) as store:
        store.save_event(
            Event(
                1,
                1,
                player_input="I push open the mill door.",
                action=Action("test", "player", {"attribute": "body"}),
                resolution=Resolution(True, "Rowan passes a body test."),
                narration="A hound lunges from the shadows.",
                rolls=[Roll("body test", 6, (5, 2))],
                extracted=[
                    *cast,
                    StateDelta("create", "mill", "", {"kind": "place", "name": "The old mill"}),
                    StateDelta("set", SCENE_TARGET, "location", "mill"),
                    *(StateDelta("add", SCENE_TARGET, "present", d.target) for d in cast),
                ],
            )
        )
    campaign.play_turn("I strike at the hound.")

    with TestClient(
        create_app(providers_factory=providers), base_url="https://testserver"
    ) as client:
        login(client)
        play = client.get(f"/campaigns/{name}").text
        story = client.get(f"/campaigns/{name}/story").text

    attacks = [
        ("Rowan → Hound", "Hit", "1 damage"),
        ("Mill guard → Rowan", "Hit", "1 damage"),
        ("Scout → Rowan", "Miss", "0 damage"),
    ]
    row = (
        r'<div class="attack-row">\s*<dt>(.*?)</dt>\s*<dd>'
        r'<strong class="(?:hit|miss)">(.*?)</strong> · '
        r'<span class="(?:dmg|no-dmg)">(.*?)</span></dd>'
    )
    for page in (play, story):
        assert re.findall(row, page) == attacks
        assert "<dt>Test</dt><dd>Body test</dd>" in page
        combat = page.split('aria-label="Turn 2"', 1)[1].split("</article>", 1)[0]
        assert "<dt>Result</dt>" not in combat

    rail = play.split('class="scene-rail"', 1)[1].split("</aside>", 1)[0]
    assert re.findall(r'<meter.*?aria-label="(.*?) HP"', rail) == [
        "Rowan",
        "Hound",
        "Mill guard",
        "Scout",
    ]
    assert "<strong>Miller</strong>" in play
    rail = play.split('<ul class="cast-list">', 1)[1].split("</ul>", 1)[0]
    assert rail.index("<strong>Rowan</strong>") < rail.index("Also here") < rail.index("Miller")
    assert (
        'class="cast-health down"' in play
        and '0/2 HP · <span class="down-word">Down</span>' in play
    )
    assert "9/10 HP" in sheet_of(play)


def test_an_old_save_shows_a_clear_message(client: TestClient, web_config: Path) -> None:
    token = login(client)
    assert create_campaign(client, token).status_code == 303
    path = web_config.parent / "campaigns" / "first.sqlite3"
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("PRAGMA user_version = 6")
    response = client.get("/campaigns/first")
    assert response.status_code == 409
    assert "saved by an older version of aigm" in response.json()["detail"]
    assert "first" in client.get("/").text  # still listed, so it can be deleted


def test_d20_campaign_uses_a_rules_pack_from_the_data_directory(
    client: TestClient, tmp_path: Path
) -> None:
    shutil.copytree(
        Path(__file__).parents[1] / "playtests" / "rules" / "sample",
        tmp_path / "campaigns" / "rules" / "sample",
    )
    token = login(client)
    assert '<option value="d20:sample">Sample rules</option>' in client.get("/").text
    form = {"csrf": token, "name": "d20", "ruleset": "d20", "character": "Wren"}
    missing = client.post("/campaigns", data=form, follow_redirects=False)
    assert missing.status_code == 400 and "needs a rules pack" in missing.text

    created = client.post("/campaigns", data={**form, "rules": "sample"}, follow_redirects=False)
    assert created.status_code == 303
    play_url = created.headers["location"]
    sheet = client.get(play_url).text
    climbing = '<span class="sheet-label">Climbing</span><span class="sheet-value">'
    assert climbing in sheet_of(sheet) and '<span class="sheet-value">16</span>' in sheet_of(sheet)
    assert "bane on" not in sheet_of(sheet)  # no conditions (D-157)
    tabs = re.findall(r'role="tab"[^>]*data-tab="([^"]+)"', sheet_of(sheet))
    assert tabs[0] == "Skills" and tabs[-1] == "Portrait"  # one part at a time (D-168)
    assert sheet_of(sheet).count('role="tabpanel"') == len(tabs)
    assert '<p class="kicker game-clock">Day 1, morning</p>' in sheet
    marks = '<span class="time-marks" aria-hidden="true"><i class="past"></i>' + "<i></i>" * 3
    assert marks + "</span>Day 1, morning</span>" in sheet  # one mark per part of the day (D-204)
    set_testing_mode(client, token, True, "d20")
    action = '{"kind":"test","params":{"skill":"Climbing","banes":["wet <rock>"]}}'
    played = client.post(f"{play_url}/turn", data={"action": action, "csrf": token})
    assert played.status_code == 200
    if "Your roll is waiting" in played.text:  # a failed roll waits for Push or Continue
        played = client.post(f"{play_url}/choose", data={"csrf": token})
    assert "Climbing roll · 2d20: " in played.text
    assert '<span class="roll-title">Climbing</span>' in played.text  # its dice card (D-065)
    assert "<dt>Bane</dt><dd>wet &lt;rock&gt;</dd>" in played.text
    assert "<dt>Bane</dt><dd>wet &lt;rock&gt;</dd>" in played.text
    assert re.search(r"<dt>Roll</dt><dd>\d+ against 16</dd>", played.text)
    assert "<dt>Odds</dt>" not in played.text


def test_waiting_roll_shows_push_and_continue(client: TestClient, tmp_path: Path) -> None:
    data = tmp_path / "campaigns"
    shutil.copytree(
        Path(__file__).parents[1] / "playtests" / "rules" / "sample", data / "rules" / "sample"
    )
    for name in ("push", "fall"):
        # Seed 10: the first Climbing roll fails with a 17 (D-038).
        CampaignSession.create(
            data / f"{name}.sqlite3",
            "d20",
            "Wren",
            10,
            providers_factory=fake_providers,
            rules_pack="sample",
            data_dir=data,
        )
    with closing(sqlite3.connect(data / "push.sqlite3")) as db, db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["player"]["abilities"] = ["Reed-sense"]
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    token = login(client)
    climb = '{"kind":"test","params":{"skill":"Climbing","banes":["wet rock"]}}'
    played = client.post("/campaigns/push/turn", data={"action": climb, "csrf": token})
    assert played.status_code == 200
    page = played.text
    assert "Your roll is waiting. What do you do?" in page
    # No Use button while the roll waits: the drawer says why instead (#584).
    assert 'value="ability:Reed-sense"' not in page
    assert "Not now: settle the waiting roll first." in page
    assert 'id="open-abilities"' in page  # the drawer still opens to read them (D-175)
    set_testing_mode(client, token, True, "push")  # Data still opens while a roll waits
    waiting_page = client.get("/campaigns/push").text
    assert 'id="open-data"' in waiting_page and 'id="diagnostics"' in waiting_page
    set_testing_mode(client, token, False, "push")
    assert "<dt>Roll</dt><dd>17 against 16</dd>" in page
    # Each choice says in one visible line what it does and costs; each condition what it
    # harms; Continue is the default button and says what it does too (#451).
    push = page.split('<summary><span class="button secondary">Push</span>', 1)[1]
    line = '<span class="choice-line">Roll again; the new roll stands. Costs a condition.</span>'
    assert push.startswith(line + "</summary>")
    assert page.count('type="radio" name="option"') == 6
    assert "Worn: MIG rolls" in page
    assert 'name="text"' not in page  # a button press is enough: no reason to write (D-170)
    assert '<button class="button" type="submit" data-go-on>Continue</button>' in page
    assert '<p class="choice-line">Go on without any of these.</p>' in page
    assert 'id="action"' not in page  # the text box waits too

    again = client.post("/campaigns/push/turn", data={"action": climb, "csrf": token})
    assert again.status_code == 409 and "Your last roll is waiting" in again.text
    no_option = client.post("/campaigns/push/choose", data={"choice": "push", "csrf": token})
    assert no_option.status_code == 400 and "Pick one of the options" in no_option.text
    assert "Your roll is waiting" in no_option.text

    pushed = client.post(
        "/campaigns/push/choose",
        data={"choice": "push", "option": "worn", "csrf": token},
    )
    assert pushed.status_code == 200
    assert "<dt>Pushed</dt><dd>Worn</dd>" in pushed.text
    assert "<dt>Re-roll</dt><dd>16 against 16</dd>" in pushed.text
    assert "worn: bane on MIG rolls" in sheet_of(pushed.text)
    assert 'id="action"' in pushed.text and "Your roll is waiting" not in pushed.text

    client.post("/campaigns/fall/turn", data={"action": climb, "csrf": token})
    fell = client.post("/campaigns/fall/choose", data={"csrf": token})
    assert fell.status_code == 200 and "Your roll is waiting" not in fell.text
    assert '<dt>Result</dt><dd><strong class="miss">Failure</strong></dd>' in fell.text
    assert "bane on" not in sheet_of(fell.text)


def test_a_party_is_created_from_comma_separated_names_and_an_actor_is_chosen(
    client: TestClient,
) -> None:
    token = login(client)
    data = {"csrf": token, "name": "trio", "ruleset": "simple_d6"}
    too_many = client.post("/campaigns", data={**data, "character": "A, B, C, D, E, F, G"})
    assert too_many.status_code == 400 and "Choose rules and 1 to 6 heroes." in too_many.text
    created = client.post(
        "/campaigns", data={**data, "character": "Ash, Bram"}, follow_redirects=False
    )
    assert created.status_code == 303
    page = client.get(created.headers["location"])
    # Each hero's portrait picks who acts; the pick is the composer's hidden actor field.
    assert 'data-acts="pc2" aria-pressed="false" aria-label="Bram acts">' in page.text
    assert '<input type="hidden" id="actor" name="actor" value="">' in page.text
    assert "Who acts?" not in page.text
    assert '<p class="acts-note" id="acts-note" aria-live="polite">' in page.text
    played = client.post(
        f"{created.headers['location']}/turn",
        data={"action": '{"kind":"freeform","foes":[]}', "actor": "pc2", "csrf": token},
    )
    assert played.status_code == 200
    solo = client.post("/campaigns", data={**data, "name": "solo", "character": "Ash"})
    assert 'name="actor"' not in client.get(solo.history[0].headers["location"]).text


def test_an_ended_campaign_shows_the_story_and_refuses_turns(
    client: TestClient, tmp_path: Path
) -> None:
    data = tmp_path / "campaigns"
    shutil.copytree(
        Path(__file__).parents[1] / "playtests" / "rules" / "sample", data / "rules" / "sample"
    )
    path = data / "over.sqlite3"
    CampaignSession.create(
        path, "d20", "Wren", 3, providers_factory=fake_providers, rules_pack="sample", data_dir=data
    )
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["player"].update(hp=0, dead=True)
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    token = login(client)
    page = client.get("/campaigns/over")
    assert page.status_code == 200 and "Your characters have fallen" in page.text
    assert 'id="action"' not in page.text
    refused = client.post("/campaigns/over/turn", data={"action": "I wake", "csrf": token})
    assert refused.status_code == 409 and "The campaign has ended" in refused.text
    # Play on with a new character made on the creator page (D-055, issue #406).
    started = client.post(
        "/campaigns/over/play-on",
        data={"character": "Moss", "csrf": token},
        follow_redirects=False,
    )
    assert started.headers["location"] == "/campaigns/over/create/pc2"
    assert client.get("/campaigns/over", follow_redirects=False).status_code == 303
    client.post("/campaigns/over/create/pc2", data={"action": "roll_rest", "csrf": token})
    done = client.post("/campaigns/over/create/pc2", data={"action": "finish", "csrf": token})
    assert done.status_code == 200 and 'id="action"' in done.text and "Moss" in done.text
    assert "Moss joins the story" in done.text


PNG = b"\x89PNG\r\n\x1a\n" + b"portrait"
JPEG = b"\xff\xd8\xff\xe0" + b"portrait"


def _portrait(
    client: TestClient, token: str, character: str, data: bytes, name: str = "first"
) -> Response:
    return client.post(
        f"/campaigns/{name}/portrait",
        data={"csrf": token, "character": character},
        files={"picture": ("me.png", data, "image/png")},
    )


def test_portrait_upload_replace_remove_and_delete(client: TestClient, tmp_path: Path) -> None:
    token = login(client)
    create_campaign(client, token)
    folder = tmp_path / "campaigns" / "portraits" / "first"
    assert "Upload portrait" in client.get("/campaigns/first").text
    assert client.get("/campaigns/first/portrait/player").status_code == 404

    uploaded = _portrait(client, token, "player", PNG)
    assert uploaded.history[0].status_code == 303
    assert 'src="/campaigns/first/portrait/player"' in uploaded.text
    assert "Replace portrait" in uploaded.text and "Remove portrait" in uploaded.text
    picture = client.get("/campaigns/first/portrait/player")
    assert picture.content == PNG and picture.headers["content-type"] == "image/png"
    assert picture.headers["cache-control"] == "no-store"
    assert picture.headers["x-content-type-options"] == "nosniff"

    _portrait(client, token, "player", JPEG)  # the file name says PNG; the bytes decide
    assert [path.name for path in folder.iterdir()] == ["player.jpg"]
    assert client.get("/campaigns/first/portrait/player").headers["content-type"] == "image/jpeg"

    removed = client.post(
        "/campaigns/first/portrait",
        data={"csrf": token, "character": "player", "remove": "on"},
    )
    assert removed.status_code == 200 and "Upload portrait" in removed.text
    assert list(folder.iterdir()) == []

    _portrait(client, token, "player", PNG)
    confirmation = client.get("/campaigns/first/delete")
    client.post(
        "/campaigns/delete",
        data={"name": "first", "confirmation": "first", "csrf": csrf(confirmation.text)},
    )
    assert not (tmp_path / "campaigns" / "portraits").exists()
    create_campaign(client, token)
    assert client.get("/campaigns/first/portrait/player").status_code == 404


def test_portrait_upload_refuses_bad_pictures_and_forms(client: TestClient, tmp_path: Path) -> None:
    token = login(client)
    create_campaign(client, token)
    assert _portrait(client, "wrong", "player", PNG).status_code == 403
    text = _portrait(client, token, "player", b"<svg></svg>")
    assert text.status_code == 400 and "Choose a PNG, JPEG or WebP picture." in text.text
    stranger = _portrait(client, token, "goblin", PNG)
    assert stranger.status_code == 400 and "Unknown character." in stranger.text
    huge = _portrait(client, token, "player", b"\x89PNG\r\n\x1a\n" + b"0" * 2_100_000)
    assert huge.status_code == 413 and "2 MB or smaller" in huge.text
    empty = client.post("/campaigns/first/portrait", data={"csrf": token, "character": "player"})
    assert empty.status_code == 400 and "Choose a picture." in empty.text
    assert not (tmp_path / "campaigns" / "portraits").exists()
    assert client.get("/campaigns/first/portrait/Player").status_code == 404


def test_portrait_upload_keeps_the_storage_reserve(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    token = login(client)
    create_campaign(client, token)
    monkeypatch.setattr(web_storage, "disk_usage", lambda _: (100 * MB, 95 * MB, 5 * MB))
    full = _portrait(client, token, "player", PNG)
    assert full.status_code == 507 and "too full" in full.text


def test_each_party_member_has_their_own_portrait(client: TestClient) -> None:
    token = login(client)
    client.post(
        "/campaigns",
        data={"csrf": token, "name": "trio", "ruleset": "simple_d6", "character": "Ash, Bram"},
    )
    page = _portrait(client, token, "pc2", PNG, name="trio")
    assert 'alt="Portrait of Bram"' in page.text and 'alt="Portrait of Ash"' not in page.text
    assert client.get("/campaigns/trio/portrait/pc2").content == PNG
    assert client.get("/campaigns/trio/portrait/pc1").status_code == 404


def test_story_is_in_the_settings_menu(client: TestClient) -> None:
    token = login(client)
    create_campaign(client, token)

    journal = client.get("/campaigns/first/story").text
    masthead = journal.split('<header class="masthead">', 1)[1].split("</header>", 1)[0]

    assert 'href="/campaigns/first/story" aria-current="page">Story</a>' in masthead
    assert '<a href="/campaigns/first">Play</a>' in masthead


def test_the_start_screen_lists_starts_and_checks_the_setting(
    client: TestClient,
    tmp_path: Path,
) -> None:
    data = tmp_path / "campaigns"
    shutil.copytree(SETTING_SAMPLE, data / "settings" / SETTING_SAMPLE.name)
    token = login(client)
    page = client.get("/").text
    assert '<option value="washed_ashore">Brackenreach · Washed ashore (relaxed)</option>' in page
    assert "Trouble at the ferry (action)" in page
    form = {"csrf": token, "ruleset": "simple_d6", "character": "Rowan", "start": "ferry_brawl"}
    no_setting = client.post("/campaigns", data={**form, "name": "lost"})
    assert no_setting.status_code == 400 and not (data / "lost.sqlite3").exists()
    made = client.post(
        "/campaigns",
        data={**form, "name": "brawl", "setting": "brackenreach"},
        follow_redirects=False,
    )
    assert made.status_code == 303


def test_settings_offer_sign_out_on_every_signed_in_page(client: TestClient) -> None:
    token = login(client)
    create_campaign(client, token)

    for url in ("/", "/campaigns/first", "/campaigns/first/people", "/campaigns/first/story"):
        page = client.get(url).text
        settings = page.split('<details class="settings">', 1)[1].split("</details>", 1)[0]
        assert 'action="/logout"' in settings
        assert "dark mode" not in settings and "light mode" not in settings  # dark only (D-361)
        assert ("Testing mode" in settings) == (url == "/campaigns/first")


class _TwoSteps:
    """A made-up ruleset with two creation steps: the creator page knows no d20 names."""

    def __init__(self, inner: object) -> None:
        self._inner = inner

    def __getattr__(self, name: str) -> object:
        return getattr(self._inner, name)

    def creation_steps(self, draft: dict) -> list:
        from aigm.ruleset import CreationOption, CreationStep

        picked = lambda key: (draft[key],) if key in draft else ()  # noqa: E731
        colours = (
            CreationOption("red", "Red", description="Warm."),
            CreationOption("blue", "Blue"),
        )
        return [
            CreationStep(
                "colour", "Colour", colours, 0 if "colour" in draft else 1, picked("colour")
            ),
            CreationStep("motto", "Motto", (), 0 if "motto" in draft else 1, picked("motto"), True),
        ]

    def apply_creation_choice(self, draft: dict, step: str, choice: str, dice: object) -> dict:
        from aigm.ruleset import CreationError

        if step == "colour" and choice not in ("red", "blue"):
            raise CreationError("pick red or blue")
        return {**draft, step: choice}

    def roll_rest(self, draft: dict, dice: object) -> dict:
        return {"colour": "blue", "motto": "Onward", **draft}

    def finish(self, draft: dict) -> dict:
        sheet = self._inner.new_character({"name": draft["name"]})
        return {**sheet, "colour": draft["colour"]}

    def join_late(self, sheet: dict, state: dict, dice: object) -> tuple[dict, list]:
        return sheet, []

    def play_on(self, sheet: dict) -> dict | None:
        return sheet


def test_characters_are_made_step_by_step_before_the_first_turn(
    client: TestClient, web_config: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from aigm.session import campaign as campaign_module

    real = campaign_module.load_ruleset
    monkeypatch.setattr(campaign_module, "load_ruleset", lambda *a, **k: _TwoSteps(real(*a, **k)))
    token = login(client)
    form = {"csrf": token, "name": "made", "ruleset": "simple_d6", "character": "Rowan, Ash"}
    created = client.post("/campaigns", data={**form, "build": "on"}, follow_redirects=False)
    play = client.get(created.headers["location"], follow_redirects=False)
    assert play.status_code == 303 and play.headers["location"] == "/campaigns/made/create/player"
    page = client.get("/campaigns/made/create/player").text
    assert "Colour" in page and "character 1 of 2" in page and "2 steps left" in page
    assert 'aria-label="1 step left">1</span>' in page
    assert "card-picture" not in page  # no rules pack, no pictures (D-121)
    url = "/campaigns/made/create/player"
    refused = client.post(
        url, data={"csrf": token, "action": "choose", "step": "colour", "choice": "green"}
    )
    assert refused.status_code == 400 and "pick red or blue" in refused.text
    client.post(url, data={"csrf": token, "action": "choose", "step": "colour", "choice": "red"})
    # The draft is kept in the campaign file: a restarted server still has it.
    with TestClient(
        create_app(providers_factory=fake_providers), base_url="https://testserver"
    ) as again:
        token = login(again)
        page = again.get(f"{url}?step=motto").text
        # Picked options go by their name, never their id (#449).
        assert "<dt>Colour</dt><dd>Red</dd>" in page and "1 step left" in page
        # A tap on an option with details picks it and shows them (#470, D-174).
        colour = again.get(f"{url}?step=colour&pick=blue").text
        assert '<input type="hidden" name="show" value="1">' in colour
        assert 'value="red"' in colour and '<p class="chosen">' not in colour
        assert '<button class="option" name="choice" value="blue"' in colour
        tap = {"csrf": token, "action": "choose", "step": "colour", "choice": "red", "show": "1"}
        tapped = again.post(url, data=tap, follow_redirects=False)
        assert tapped.headers["location"].endswith("?step=colour&pick=red#detail")
        colour = again.get(f"{url}?step=colour").text  # the picked one shows by itself
        assert '<p class="lede">Warm.</p>' in colour and '<p class="chosen">Chosen</p>' in colour
        assert "Picked so far" in again.get(f"{url}?step=colour&pick=").text
        again.post(
            url, data={"csrf": token, "action": "choose", "step": "motto", "choice": "Hold fast"}
        )
        done = again.post(url, data={"csrf": token, "action": "finish"}, follow_redirects=False)
        assert done.headers["location"] == "/campaigns/made"
        nxt = again.get("/campaigns/made", follow_redirects=False)
        assert nxt.headers["location"] == "/campaigns/made/create/pc2"
        again.post("/campaigns/made/create/pc2", data={"csrf": token, "action": "roll_rest"})
        again.post("/campaigns/made/create/pc2", data={"csrf": token, "action": "finish"})
        assert again.get("/campaigns/made", follow_redirects=False).status_code == 200


def test_people_from_the_past_are_kept_saved_or_finished(
    client: TestClient, web_config: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from aigm.session import campaign as campaign_module

    real = campaign_module.load_ruleset
    monkeypatch.setattr(campaign_module, "load_ruleset", lambda *a, **k: _TwoSteps(real(*a, **k)))
    token = login(client)
    form = {"csrf": token, "name": "past", "ruleset": "simple_d6", "character": "Rowan"}
    client.post("/campaigns", data={**form, "build": "on"})
    url = "/campaigns/past/create/player"
    page = client.get(f"{url}?step=past_people").text
    assert page.count('name="past_name"') == 1  # one empty row, and Finish sends it along
    assert 'value="finish" form="past-form"' in page
    row = {"past_kind": "rival", "past_name": "Osk", "past_line": "Owes me a boat."}
    bad = client.post(url, data={"csrf": token, "action": "past", **row, "past_name": ""})
    assert bad.status_code == 400 and "Give your rival a name" in bad.text
    assert "Owes me a boat." in bad.text
    saved = client.post(url, data={"csrf": token, "action": "past", **row}, follow_redirects=False)
    assert saved.headers["location"] == f"{url}?step=past_people"
    page = client.get(saved.headers["location"]).text
    assert page.count('name="past_name"') == 2 and 'value="Osk"' in page
    client.post(url, data={"csrf": token, "action": "roll_rest"})
    two = {k: [v, ""] for k, v in row.items()}
    two["past_kind"][1], two["past_name"][1] = "companion", "Mara"
    done = client.post(url, data={"csrf": token, "action": "finish", **two}, follow_redirects=False)
    assert done.headers["location"] == "/campaigns/past"
    assert "Mara" in client.get("/campaigns/past").text


def test_a_d20_character_from_the_sample_pack(client: TestClient, tmp_path: Path) -> None:
    shutil.copytree(
        Path(__file__).parents[1] / "playtests" / "rules" / "sample",
        tmp_path / "campaigns" / "rules" / "sample",
    )
    token = login(client)
    form = {"csrf": token, "name": "made", "ruleset": "d20", "character": "Wren", "rules": "sample"}
    client.post("/campaigns", data={**form, "build": "on"})
    url = "/campaigns/made/create/player"
    page = client.get(url).text
    # Steps left, not picks; the name typed on the form fills the Name step (#564).
    assert "marsh-folk" in page and "11 steps left" in page and "Your hero" not in page
    assert "<title>Make Wren ·" in page
    assert "Age and name" in page and "Derived ratings" not in page
    assert "Second heroic ability" in page  # a party of one (D-108)
    # Each step on a panel is its own block, so a search filters only its own cards.
    who = client.get(f"{url}?step=name").text
    assert 'data-step="age"' in who and 'data-step="name"' in who
    # Starting over keeps the typed name; Roll the rest keeps it too.
    client.post(url, data={"csrf": token, "action": "start_over"})
    assert "11 steps left" in client.get(url).text
    client.post(url, data={"csrf": token, "action": "roll_rest"})
    assert "Ready" in client.get(url).text
    client.post(url, data={"csrf": token, "action": "finish"})
    assert client.get("/campaigns/made").status_code == 200
    assert client.get(url).status_code == 404


def test_names_typed_on_the_form_are_the_heroes_names(client: TestClient, tmp_path: Path) -> None:
    """Issue #564: "Ilsa, Brom" and Roll the rest give heroes named Ilsa and Brom."""
    shutil.copytree(
        Path(__file__).parents[1] / "playtests" / "rules" / "sample",
        tmp_path / "campaigns" / "rules" / "sample",
    )
    token = login(client)
    form = {"csrf": token, "name": "two", "ruleset": "d20", "rules": "sample", "build": "on"}
    client.post("/campaigns", data={**form, "character": "Ilsa, Brom"})
    for pc, name in (("player", "Ilsa"), ("pc2", "Brom")):
        url = f"/campaigns/two/create/{pc}"
        assert name in client.get(url).text
        client.post(url, data={"csrf": token, "action": "roll_rest"})
        client.post(url, data={"csrf": token, "action": "finish"})
    session = CampaignSession.open(
        tmp_path / "campaigns" / "two.sqlite3", providers_factory=fake_providers
    )
    assert [n for _, n, _ in session.summary().party] == ["Ilsa", "Brom"]


def test_the_form_asks_how_many_heroes_and_creation_names_them(
    client: TestClient, tmp_path: Path
) -> None:
    """Playtest (D-174): no names on the new campaign form; the Name step asks for each."""
    shutil.copytree(
        Path(__file__).parents[1] / "playtests" / "rules" / "sample",
        tmp_path / "campaigns" / "rules" / "sample",
    )
    token = login(client)
    page = client.get("/").text
    assert 'id="character"' not in page and '<option value="6">6</option>' in page
    form = {"csrf": token, "ruleset": "d20", "rules": "sample", "heroes": "2"}
    client.post("/campaigns", data={**form, "name": "two", "build": "on"})
    url = "/campaigns/two/create/player"
    assert "<title>Make Your hero ·" in client.get(url).text
    client.post(url, data={"csrf": token, "action": "finish"})
    assert client.get(url).status_code == 200  # refused: the name is still open
    pick = {"csrf": token, "action": "choose", "step": "profession", "choice": "ferryhand"}
    landed = client.post(url, data=pick, follow_redirects=False).headers["location"]
    assert landed.endswith("?step=profession&pick=ferryhand#picked")  # back at the picked card
    ability = client.get(f"{url}?step=ability").text
    client.post(url, data={"csrf": token, "action": "roll_rest"})
    assert '<summary class="group-head">other' in ability  # folded until asked (D-174)
    skills = client.get(f"{url}?step=skills").text
    assert re.search(r'<p class="lede">(\d)/\1</p>', skills)  # all of them, as "5/5"
    assert "Pick again" not in skills and "Choose one" not in skills  # tallies only
    assert re.search(r'group-head">profession <span>\d/\d</span>', skills)
    client.post(url, data={"csrf": token, "action": "finish"})
    session = CampaignSession.open(
        tmp_path / "campaigns" / "two.sqlite3", providers_factory=fake_providers
    )
    names = [n for _, n, _ in session.summary().party]
    assert len(names) == 2
    assert names[0] not in ("", "Hero", "player") and names[0][0].isupper()  # a rolled name
    plain_form = {"csrf": token, "name": "plain", "ruleset": "simple_d6", "heroes": "2"}
    client.post("/campaigns", data=plain_form)
    plain = CampaignSession.open(
        tmp_path / "campaigns" / "plain.sqlite3", providers_factory=fake_providers
    )
    assert [n for _, n, _ in plain.summary().party] == ["Hero", "Hero 2"]
    for count in ("0", "7", "1000000000", "9" * 30):  # bounded before any list is made
        none = client.post("/campaigns", data={**form, "name": "none", "heroes": count})
        assert none.status_code == 400


def test_the_creator_shows_pictures_from_the_rules_pack(client: TestClient, tmp_path: Path) -> None:
    """D-121: a rules pack's ``pictures`` folder, matched to options by name."""
    from aigm.session import picture_slug

    assert picture_slug("Hunting & Fishing") == "hunting-fishing"
    pack = tmp_path / "campaigns" / "rules" / "sample"
    shutil.copytree(Path(__file__).parents[1] / "playtests" / "rules" / "sample", pack)
    (pack / "pictures").mkdir()
    png = b"\x89PNG\r\n\x1a\n" + b"\0" * 16
    (pack / "pictures" / "marsh-folk.png").write_bytes(png)
    (pack / "pictures" / "Not Listed.png").write_bytes(png)  # not a pack picture name
    (pack / "pictures" / "broken.png").write_text("not a picture")
    token = login(client)
    form = {"csrf": token, "name": "made", "ruleset": "d20", "character": "Wren", "rules": "sample"}
    client.post("/campaigns", data={**form, "build": "on"})
    url = "/campaigns/made/create/player"
    picture = "/campaigns/made/rules/pictures/marsh-folk.png"
    page = client.get(f"{url}?step=kin&pick=marsh-folk").text
    # With no card picture, the card shows the large one, scaled down whole.
    assert f'<span class="card-picture"><img src="{picture}"' in page
    assert f'<img class="option-portrait" src="{picture}"' in page
    assert page.count("card-picture") == 1  # the other kin keep their initial
    shown = client.get(picture)
    assert shown.status_code == 200 and shown.headers["content-type"] == "image/png"
    for missing in ("broken.png", "nope.png", "Not%20Listed.png", "rules.toml"):
        assert client.get(f"/campaigns/made/rules/pictures/{missing}").status_code == 404
    (pack / "pictures" / "marsh-folk-card.png").write_bytes(png)
    page = client.get(f"{url}?step=kin").text
    assert (
        '<span class="card-picture"><img src="/campaigns/made/rules/pictures/marsh-folk-card.png"'
        in page
    )
    client.post("/logout", data={"csrf": token})
    assert client.get(picture, follow_redirects=False).status_code != 200


def test_card_pictures_keep_their_pack_sizes(client: TestClient, tmp_path: Path) -> None:
    """D-131: ``pictures/sizes.toml`` sets each card picture's size; the largest fills its frame."""
    pack = tmp_path / "campaigns" / "rules" / "sample"
    shutil.copytree(Path(__file__).parents[1] / "playtests" / "rules" / "sample", pack)
    (pack / "pictures").mkdir()
    for kin in ("marsh-folk", "hill-folk"):
        (pack / "pictures" / f"{kin}.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 16)
    (pack / "pictures" / "sizes.toml").write_text("marsh-folk = 0.8\nhill-folk = 1.1\n")
    token = login(client)
    form = {"csrf": token, "name": "made", "ruleset": "d20", "character": "Wren", "rules": "sample"}
    client.post("/campaigns", data={**form, "build": "on"})
    page = client.get("/campaigns/made/create/player?step=kin&pick=marsh-folk").text
    pictures = "/campaigns/made/rules/pictures"
    assert (
        f'<span class="card-picture" style="--scale: 0.727"><img src="{pictures}/marsh-folk' in page
    )
    assert (
        '<span class="card-picture"><img src="/campaigns/made/rules/pictures/hill-folk.png"' in page
    )
    assert "--scale" not in page.split('class="portrait-frame"')[1].split("</span>")[0]
    (pack / "pictures" / "sizes.toml").write_text("marsh-folk = ")  # unreadable: ignored
    page = client.get("/campaigns/made/create/player?step=kin").text
    assert "--scale" not in page


def test_the_creator_shows_variants_as_one_card(client: TestClient, tmp_path: Path) -> None:
    """D-126: professions in one group share a card; the facing page lists the variants."""
    pack = tmp_path / "campaigns" / "rules" / "sample"
    shutil.copytree(Path(__file__).parents[1] / "playtests" / "rules" / "sample", pack)
    rules = pack / "rules.toml"
    text = rules.read_text()
    for job in ("ferryhand", "tide-witch"):
        head = f"[creation.professions.{job}]\n"
        text = text.replace(head, head + 'group = "Tide"\n')
    rules.write_text(text)
    (pack / "pictures").mkdir()
    (pack / "pictures" / "tide.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0" * 16)
    token = login(client)
    form = {"csrf": token, "name": "made", "ruleset": "d20", "character": "Wren", "rules": "sample"}
    client.post("/campaigns", data={**form, "build": "on"})
    url = "/campaigns/made/create/player"
    page = client.get(f"{url}?step=profession").text
    assert '<span class="option-name">Tide</span>' in page
    assert '<span class="option-note">2 choices</span>' in page
    assert '<span class="option-name">Tide-witch</span>' not in page
    assert '<span class="option-name">drifter</span>' in page
    page = client.get(f"{url}?step=profession&pick=tide-witch").text
    assert "<h2>Tide</h2>" in page and "Tide: choose one" in page
    assert page.count('<li><a class="variant') == 2
    assert 'value="tide-witch">Choose witch</button>' in page
    assert 'value="ferryhand">' not in page  # only the variant shown has the button
    # The group's picture serves both variants.
    assert '<img class="option-portrait" src="/campaigns/made/rules/pictures/tide.png"' in page


class _LuckBar:
    """A made-up ruleset bar: the plate knows no d20 names (issue #282)."""

    def __init__(self, inner: object) -> None:
        self._inner = inner

    def __getattr__(self, name: str) -> object:
        return getattr(self._inner, name)

    def bars(self, character: dict) -> tuple:
        from aigm.ruleset import Bar

        return (Bar("Luck", 2, 5),)


def test_party_plates_show_the_rulesets_extra_bars(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from aigm.session import campaign as campaign_module

    token = login(client)
    create_campaign(client, token, "plain")
    assert "extra-bar" not in client.get("/campaigns/plain").text  # simple_d6 has none
    real = campaign_module.load_ruleset
    monkeypatch.setattr(campaign_module, "load_ruleset", lambda *a, **k: _LuckBar(real(*a, **k)))
    page = client.get("/campaigns/plain").text
    assert "<span>2/5 Luck</span>" in page and 'aria-label="Rowan Luck"' not in page
    assert 'Luck"></meter>' in page
    monkeypatch.setattr(campaign_module, "load_ruleset", real)
    shutil.copytree(
        Path(__file__).parents[1] / "playtests" / "rules" / "sample",
        tmp_path / "campaigns" / "rules" / "sample",
    )
    form = {"csrf": token, "name": "d20", "ruleset": "d20", "character": "Wren", "rules": "sample"}
    client.post("/campaigns", data=form)
    assert "<span>9/9 WP</span>" in client.get("/campaigns/d20").text


def test_wide_screens_dock_the_latest_rolls(client: TestClient) -> None:
    token = login(client)
    create_campaign(client, token)
    assert "dice-dock" not in client.get("/campaigns/first").text  # no rolls yet
    set_testing_mode(client, token, True)
    client.post("/campaigns/first/turn", data={"action": ACTION, "csrf": token})
    page = client.get("/campaigns/first").text
    assert 'class="dice-dock"' in page and "Latest rolls · turn 1" in page
    assert 'data-dice-turn="1" data-dice-card="0"' in page


def test_the_character_sheet_lists_items_with_usage_examples(
    client: TestClient, tmp_path: Path
) -> None:
    shutil.copytree(
        Path(__file__).parents[1] / "playtests" / "rules" / "sample",
        tmp_path / "campaigns" / "rules" / "sample",
    )
    token = login(client)
    form = {"csrf": token, "name": "bag", "ruleset": "d20", "character": "Wren", "rules": "sample"}
    client.post("/campaigns", data=form)
    path = tmp_path / "campaigns" / "bag.sqlite3"
    with closing(sqlite3.connect(path)) as db, db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["player"]["items"] = {"Flask of oil": 2, "Rope": 1}
        state["entities"]["player"]["coins"] = {"crown": 1, "penny": 4}
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    page = client.get("/campaigns/bag").text
    assert "<summary>Flask of oil × 2</summary>" in page
    assert "I throw the flask of oil at the wolf" in page
    assert "<span>Rope</span>" in page and "<dt>Items</dt>" not in page
    assert '<p class="coins">1 crown, 4 penny</p>' in page and "<dt>Coins</dt>" not in page
    # Items are a tab of the sheet (D-175).
    sheet = page.split('id="character-sheet"', 1)[1].split("</dialog>", 1)[0]
    items = sheet.split('<h3 class="sheet-title">Items</h3>', 1)[1].split('class="sheet-panel"')[0]
    assert "<span>Rope</span>" in items


def test_the_items_drawer_shows_gear_by_slot_and_moves_a_weapon(
    client: TestClient, tmp_path: Path
) -> None:
    """Issue #582: the load first, then one line per item under its slot; Take in hand and
    Put away go to the ruleset, and the drawer shows the new state."""
    shutil.copytree(
        Path(__file__).parents[1] / "playtests" / "rules" / "sample",
        tmp_path / "campaigns" / "rules" / "sample",
    )
    token = login(client)
    form = {
        "csrf": token,
        "name": "slots",
        "ruleset": "d20",
        "character": "Wren",
        "rules": "sample",
    }
    client.post("/campaigns", data=form)
    path = tmp_path / "campaigns" / "slots.sqlite3"
    with closing(sqlite3.connect(path)) as db, db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["player"].update(at_hand=["Spear"], items={"Rope": 1, "Greataxe": 1})
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))

    def drawer() -> str:
        page = client.get("/campaigns/slots").text
        sheet = page.split('id="character-sheet"', 1)[1]
        return sheet.split('<h3 class="sheet-title">Items</h3>', 1)[1].split('class="sheet-panel"')[
            0
        ]

    items = drawer()
    order = [items.index(w) for w in (" Load</span>", ">Worn<", ">In hand<", ">At hand<", ">Pack<")]
    assert order == sorted(order)
    assert 'value="gear:stow:"' in items and 'value="gear:draw:Spear"' in items
    assert "at_hand" not in items and "gear:take" not in items  # the hand is full
    client.post(
        "/campaigns/slots/press",
        data={"csrf": token, "button": "gear:stow:", "actor": "player"},
    )
    items = drawer()
    pack = items.split(">Pack<", 1)[1]
    # A pack weapon row keeps its button behind a tap, inside the row's details.
    assert "<details><summary>Greataxe</summary><form" in pack
    assert 'value="gear:take:Greataxe"' in pack
    page = client.get("/campaigns/slots").text
    assert "Put away: Sword" in page and "I put my weapon away" not in page
    client.post(
        "/campaigns/slots/press",
        data={"csrf": token, "button": "gear:draw:Spear", "actor": "player"},
    )
    items = drawer()
    hand = items.split(">In hand<", 1)[1].split(">At hand<", 1)[0]
    assert "Spear" in hand and "Sword" not in hand
    assert 'value="gear:draw:Sword"' in items


def test_item_changes_show_under_the_turn(client: TestClient, tmp_path: Path) -> None:
    shutil.copytree(
        Path(__file__).parents[1] / "playtests" / "rules" / "sample",
        tmp_path / "campaigns" / "rules" / "sample",
    )
    token = login(client)
    form = {"csrf": token, "name": "sip", "ruleset": "d20", "character": "Wren", "rules": "sample"}
    client.post("/campaigns", data=form)
    with closing(sqlite3.connect(tmp_path / "campaigns" / "sip.sqlite3")) as db, db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["player"]["items"] = {"Healing draught": 2}
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    set_testing_mode(client, token, True, "sip")
    action = '{"kind":"use_item","params":{"item":"Healing draught"}}'
    client.post("/campaigns/sip/turn", data={"action": action, "csrf": token})
    page = client.get("/campaigns/sip").text
    assert '<li class="loss">− 1 Healing draught <span class="muted">· Wren</span></li>' in page
    assert "item-notes" in client.get("/campaigns/sip/story").text


def test_the_jobs_list_shows_jobs_and_a_drop_button(client: TestClient, tmp_path: Path) -> None:
    token = login(client)
    client.post(
        "/campaigns",
        data={"csrf": token, "name": "work", "ruleset": "simple_d6", "character": "Wren"},
    )
    path = tmp_path / "campaigns" / "work.sqlite3"
    assert "open-jobs" not in client.get("/campaigns/work").text
    steps = [
        {"text": "Find the goat", "done_when": "the goat is found", "done": True},
        {"text": "Bring it back", "done_when": "it is in its pen", "done": False},
    ]
    job = {"giver": "osk", "asked": "Find my goat.", "goal": "Bring the goat home"}
    with closing(sqlite3.connect(path)) as db, db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["osk"] = {"kind": "character", "name": "Osk"}
        state["entities"]["job_1"] = {
            "kind": "job",
            **job,
            "steps": steps,
            "reward": "cheese",
            "status": "accepted",
        }
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    page = client.get("/campaigns/work").text
    assert 'id="open-jobs"' in page and "From Osk" in page
    assert '<li class="done"><span class="visually-hidden">Done: </span>Find the goat' in page
    assert 'value="I drop the job: Bring the goat home."' in page
    assert "Drop this job" in page


def test_a_pinned_job_stays_on_top_and_links_to_its_place_on_the_map(
    client: TestClient, mapped_campaign: Path
) -> None:
    token = csrf(client.get("/campaigns/mapped").text)
    steps = [
        {"text": "Find the goat", "done_when": "the goat is found", "done": True},
        {"text": "Bring it back", "done_when": "it is in its pen", "done": False},
    ]
    job = {"giver": "osk", "asked": "Help.", "steps": steps, "reward": "cheese"}
    with closing(sqlite3.connect(mapped_campaign)) as db, db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["osk"] = {"kind": "character", "name": "Osk"}
        state["entities"]["job_1"] = {**job, "kind": "job", "goal": "Mend the net"}
        state["entities"]["job_1"]["status"] = "accepted"
        state["entities"]["job_2"] = {**job, "kind": "job", "goal": "Bring the goat home"}
        state["entities"]["job_2"] |= {"status": "accepted", "place": "east_landing"}
        state["entities"]["job_3"] = {**job, "kind": "job", "goal": "Old work", "status": "done"}
        # A place made in play has no map position: the map marks the pack place it is in.
        shed = {"kind": "place", "name": "Net shed", "scale": "area", "inside": "east_landing"}
        state["entities"]["shed"] = shed
        state["entities"]["job_1"]["place"] = state["entities"]["job_3"]["place"] = "shed"
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))

    page = client.get("/campaigns/mapped").text
    link = '<a href="/campaigns/mapped/map?whole=true#map-place-east_landing">Show on the map</a>'
    assert "Leads to East Landing</p>" in page and link in page
    assert "Leads to Net shed</p>" in page
    assert page.count("Show on the map</a>") == 2  # the finished job's place is left out
    assert page.count("Pin on top") == 2 and "Finished jobs (1)" in page
    assert page.index("Mend the net") < page.index("Bring the goat home")

    response = client.post(
        "/campaigns/mapped/pin", data={"job": "job_2", "csrf": token}, follow_redirects=False
    )
    assert response.status_code == 303 and response.headers["location"] == "/campaigns/mapped#jobs"
    for _ in range(2):  # across a turn and a reload
        page = client.get("/campaigns/mapped").text
        assert "Pinned · 1 of 2<" in page and "Next: Bring it back" in page
        assert page.index("Bring the goat home") < page.index("Mend the net")
        assert page.count("Unpin") == 1 and page.count("Pin on top") == 1
        client.post("/campaigns/mapped/turn", data={"action": "I look around.", "csrf": token})

    for refused in ("job_3", "nobody"):
        response = client.post("/campaigns/mapped/pin", data={"job": refused, "csrf": token})
        assert response.status_code == 400 and "Only a job the party has accepted" in response.text
    assert "Pinned · " in client.get("/campaigns/mapped").text

    page = client.get("/campaigns/mapped/map").text
    assert re.findall(r'class="map-dot map-dot-job" href="#map-place-(\w+)"', page) == [
        "east_landing"
    ]
    assert "A ringed dot is a place a job leads to." in page
    assert 'aria-label="East Landing, job"' in page
    assert re.findall(r'class="map-job-goal">Job: ([\w ]+)<', page) == [
        "Mend the net",
        "Bring the goat home",
    ]

    client.post("/campaigns/mapped/pin", data={"job": "", "csrf": token})
    assert "Pinned · " not in client.get("/campaigns/mapped").text


def test_undo_takes_back_the_last_turn_once(client: TestClient) -> None:
    token = login(client)
    create_campaign(client, token)
    assert "Undo last turn" not in client.get("/campaigns/first").text
    for action in ("step 1", "step 2"):
        page = client.post("/campaigns/first/turn", data={"action": action, "csrf": token}).text
    assert "Yes, undo turn 2" in page
    page = client.post("/campaigns/first/undo", data={"turn": "2", "csrf": token}).text
    assert "You act: step 1" in page and "You act: step 2" not in page
    assert "Yes, undo turn 1" in page
    again = client.post("/campaigns/first/undo", data={"turn": "2", "csrf": token})
    assert again.status_code == 409 and "already undone" in again.text
    assert "You act: step 1" in again.text
    refused = client.post("/campaigns/first/undo", data={"turn": "1", "csrf": "bad"})
    assert refused.status_code in (400, 403)


def test_the_abilities_drawer_uses_an_ability(client: TestClient, tmp_path: Path) -> None:
    shutil.copytree(
        Path(__file__).parents[1] / "playtests" / "rules" / "sample",
        tmp_path / "campaigns" / "rules" / "sample",
    )
    token = login(client)
    form = {"csrf": token, "name": "gift", "ruleset": "d20", "character": "Wren", "rules": "sample"}
    client.post("/campaigns", data=form)
    assert 'id="open-abilities"' not in client.get("/campaigns/gift").text
    with closing(sqlite3.connect(tmp_path / "campaigns" / "gift.sqlite3")) as db, db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["player"]["abilities"] = ["Stout", "Reed-sense", "Scent of prey"]
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    page = client.get("/campaigns/gift").text
    assert 'id="open-abilities"' in page and "Always on." in page
    use = page.index('name="button" value="ability:Reed-sense"')
    other = page.index("Used another way (1)")
    assert use < other < page.index("Always on.") < page.index("Not possible now (1)")  # #584
    assert re.search(r'<details class="fight-locked">\s*<summary>Used another way', page)
    assert "<strong>Scent of prey</strong> · 1 WP: " in page and "Nobody here to mark." in page
    assert 'value="ability:Scent of prey"' not in page
    set_testing_mode(client, token, True, "gift")
    client.post(
        "/campaigns/gift/press",
        data={"csrf": token, "button": "ability:Reed-sense", "actor": "player"},
    )
    assert "I use Reed-sense" in client.get("/campaigns/gift/story").text


def test_bonds_are_set_on_the_sheet_or_suggested_by_the_ai(client: TestClient) -> None:
    token = login(client)
    data = {"csrf": token, "name": "pair", "ruleset": "simple_d6", "character": "Ash, Bram"}
    created = client.post("/campaigns", data=data, follow_redirects=False)
    page = client.get(created.headers["location"])
    assert "Toward Bram" in page.text and "Toward Ash" in page.text
    form = {"csrf": token, "pc": "player", "other": "pc2", "level": "Warm"}
    saved = client.post(
        "/campaigns/pair/bond", data={**form, "line": "Bram owes me", "action": "save"}
    )
    assert saved.status_code == 200 and 'value="Bram owes me"' in saved.text
    assert "<option selected>Warm</option>" in saved.text
    suggested = client.post("/campaigns/pair/bond", data={**form, "action": "suggest"})
    assert suggested.status_code == 200 and "Bram owes me" not in suggested.text
    bad = client.post("/campaigns/pair/bond", data={**form, "level": "Smitten", "line": ""})
    assert bad.status_code == 400


def _board_campaign(tmp_path: Path, picture: bool = False) -> Path:
    """A d20 campaign in the board-road setting, in a fight on the road's board (D-120)."""
    root = Path(__file__).parents[1] / "playtests"
    data = tmp_path / "campaigns"
    shutil.copytree(root / "rules" / "sample", data / "rules" / "sample")
    pack = shutil.copytree(root / "settings" / "board-road", data / "settings" / "board-road")
    if picture:
        (pack / "road.png").write_bytes(PNG)
        manifest = pack / "setting.toml"
        manifest.write_text(
            manifest.read_text().replace(
                'place = "forest_road"', 'place = "forest_road"\npicture = "road.png"'
            )
        )
    path = data / "road.sqlite3"
    CampaignSession.create(
        path,
        "d20",
        "Wren",
        3,
        providers_factory=fake_providers,
        rules_pack="sample",
        data_dir=data,
        setting_id="board-road",
    )
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        orc = {"kind": "character", "name": "Orc", "hp": 6, "max_hp": 6}
        state["entities"]["orc"] = orc
        state["scene"]["present"] = [*state["scene"]["present"], "orc"]
        board = load_setting_pack(pack).boards[0].to_json()
        state["fight"] = {
            "round": 1,
            "pcs": ["player"],
            "fighters": ["player", "orc"],
            "cards": {"player": 1, "orc": 2},
            "joining": [],
            "board": {**board, "size": 2, "at": {"player": [2, 2], "orc": [12, 2]}},
        }
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    return path


def test_the_play_page_shows_the_fight_board(client: TestClient, tmp_path: Path) -> None:
    _board_campaign(tmp_path)
    login(client)
    page = client.get("/campaigns/road")
    assert page.status_code == 200 and 'class="board-svg" style="--cols: 14"' in page.text
    assert "Board · The rutted road" in page.text
    assert "Wren at C3 (acting now)" in page.text and "Orc at M3" in page.text
    assert 'class="b-reach"' in page.text  # Wren may still move this turn
    assert '<i class="key tag"></i>cramped' in page.text
    assert client.get("/campaigns/road/board/rutted_road/picture").status_code == 404
    plain = client.get("/settings/board-road/boards/beech_glade.svg")
    assert plain.status_code == 200 and plain.headers["content-type"].startswith("image/svg")
    assert "<text" not in plain.text and 'class="b-wall"' in plain.text
    assert client.get("/settings/board-road/boards/nowhere.svg").status_code == 404


def test_a_board_with_floors_draws_each_with_its_own_fighters(
    client: TestClient, tmp_path: Path
) -> None:
    """Two fighters above each other are both seen, and so is all a map can hold (#933)."""
    path = _board_campaign(tmp_path)
    house = parse_board(
        "house",
        "The old house",
        "P.......\n......mF\n........",
        {"m": "deep_mud"},
        environment="house",
        heights="00000003\n00000000\n00000000",
        floors=[{"grid": "________\n_....___\n_....___", "heights": "44444444\n" * 3}],
        counts_as={"deep_mud": "rough", "low_wall": "half_wall", "crate": "half_wall"},
        edges={"low_wall": ["G3n"], "rail": ["B2/1n"], "rope": ["A3n"]},
        links={"ladder": [["B1", "B2/1"]]},
        objects=[{"at": "G1", "name": "crate", "hp": 10}, {"at": "H3", "name": "odd_idol"}],
    )
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        at = {"player": [2, 1, 1], "orc": [2, 1]}
        state["fight"]["board"] = {**house.to_json(), "size": 2, "at": at}
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    login(client)
    page = client.get("/campaigns/road").text
    upper, lowest = page.index("Floor 1 · height 4 · 1 here"), page.index("Lowest floor · 1 here")
    assert (
        upper < page.index("Wren at C2/1 (acting now)") < lowest < page.index("Orc at C2</title>")
    )
    assert 'class="b-reach"' in page[upper:lowest]
    # The upper floor is cropped to its squares, and they keep their names.
    assert "--cols: 4; --wide: 8" in page and "<title>B3/1: height 4</title>" in page
    assert "<title>G1: crate (10 HP)</title>" in page
    assert "<title>H1: height 3</title>" in page and "<title>B1: ladder to B2/1</title>" in page
    legend = page[page.index('class="board-legend"') : page.index("On this map (3)")]
    for words in ("deep mud", "low wall", "rail", "rope", "crate", "odd idol", "ladder", "ledge"):
        assert f"{words}</span>" in legend
    assert "height in half squares" in legend and "edge of the floor" in legend
    assert "<b>ladder</b>: B1 to B2/1" in page


def test_a_plain_board_has_nothing_new_in_its_legend(client: TestClient, tmp_path: Path) -> None:
    _board_campaign(tmp_path)
    login(client)
    page = client.get("/campaigns/road").text
    assert "Lowest floor" not in page and "On this map" not in page
    assert "key-mark" not in page and "key-number" not in page


def test_a_press_that_only_walked_goes_to_the_board(client: TestClient, tmp_path: Path) -> None:
    """The hero still acts, so the next step needs the board, not the story (D-244)."""
    _board_campaign(tmp_path)
    token = login(client)

    def press(**data: str) -> str:
        form = {"csrf": token, "actor": "player", **data}
        page = client.post("/campaigns/road/press", data=form, follow_redirects=False)
        assert page.status_code == 303
        return page.headers["location"]

    assert press(button="move_in", option="orc").endswith("#fight-board")
    assert press(button="hold").endswith("#latest-turn")


def test_a_board_with_artwork_draws_it_under_the_markers(
    client: TestClient, tmp_path: Path
) -> None:
    _board_campaign(tmp_path, picture=True)
    login(client)
    page = client.get("/campaigns/road")
    assert '<image href="/campaigns/road/board/rutted_road/picture"' in page.text
    # The picture alone shows the walls: no wall fill and no wall legend key.
    assert 'class="b-art-wall"' in page.text and 'class="b-wall"' not in page.text
    assert "key wall" not in page.text
    art = client.get("/campaigns/road/board/rutted_road/picture")
    assert art.status_code == 200 and art.content == PNG


def test_the_people_tab_groups_foes_and_marks_the_dead(client: TestClient, tmp_path: Path) -> None:
    """Issue #453: each person's role shows, foes have their own group and the dead are
    marked; a badge for "the innkeeper" shows "I", not "T"."""
    path = _board_campaign(tmp_path)
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        here = state["scene"]["location"]
        state["entities"]["orc"].update(last_place=here, dead=True)
        state["entities"]["keeper"] = {
            "kind": "character",
            "label": "the innkeeper",
            "role": "innkeeper",
            "last_place": here,
        }
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    login(client)
    people = client.get("/campaigns/road/people").text
    met, foes = people.split('<h2 class="people-group">Foes</h2>', 1)
    assert '<h2 class="people-group">People you met</h2>' in met
    assert 'id="person-keeper"' in met and 'id="person-orc"' not in met
    assert '<span class="face" aria-hidden="true">I</span>' in met
    assert '<p class="profile-meta"><span>innkeeper</span></p>' in met
    assert '<li class="person dead" id="person-orc">' in foes
    assert '<span class="down-word">Dead</span>' in foes


def test_a_foe_met_gets_a_portrait_from_the_people_tab_and_on_the_board(
    client: TestClient, tmp_path: Path
) -> None:
    """D-153: NPCs and foes the player has met can have an uploaded portrait."""
    path = _board_campaign(tmp_path)
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["orc"]["last_place"] = state["scene"]["location"]
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    token = login(client)
    people = client.get("/campaigns/road/people").text
    assert "<summary>Portrait</summary>" in people and "Portrait of Orc" in people
    assert 'action="/campaigns/road/portrait?back=people&amp;person=orc#person-orc"' in people
    assert 'class="b-outline"' not in client.get("/campaigns/road").text

    uploaded = client.post(
        "/campaigns/road/portrait?back=people",
        data={"csrf": token, "character": "orc"},
        files={"picture": ("orc.png", PNG, "image/png")},
        follow_redirects=False,
    )
    assert uploaded.status_code == 303
    assert uploaded.headers["location"] == "/campaigns/road/people#person-orc"
    people = client.get("/campaigns/road/people").text
    assert '<img class="plate-portrait" src="/campaigns/road/portrait/orc"' in people
    assert "Replace portrait" in people and "Remove portrait" in people
    assert client.get("/campaigns/road/portrait/orc").content == PNG

    # The portrait opens the person's profile: the picture and what the People tab shows.
    assert 'data-opens="profile-orc" aria-haspopup="dialog">' in people
    profile = people.split('<dialog class="drawer profile" id="profile-orc"', 1)[1]
    profile = profile.split("</dialog>", 1)[0]
    assert (
        '<img class="profile-picture" loading="lazy" src="/campaigns/road/portrait/orc"' in profile
    )
    assert '<h2 id="profile-name-orc">Orc</h2>' in profile and 'aria-label="Orc HP"' in profile
    assert "Upload portrait" not in profile and "Replace portrait" not in profile

    play = client.get("/campaigns/road").text
    # On the play page the foe's plate portrait opens the same profile; a hero's does not.
    assert 'data-opens="profile-orc" aria-haspopup="dialog" aria-label="About Orc">' in play
    assert (
        play.count("data-opens=") == 1 and '<dialog class="drawer profile" id="profile-orc"' in play
    )
    assert '<img class="plate-portrait" src="/campaigns/road/portrait/orc"' in play
    # A companion's card is a party card, but they have no Sheet: the portrait opens the profile.
    with sqlite3.connect(path) as db:
        state["entities"]["orc"]["companion"] = True
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    before = client.get("/campaigns/road").text.split('data-opens="profile-orc"', 1)[0]
    assert 'class="name-plate in-party' in before.rsplit("<li", 1)[1]
    with sqlite3.connect(path) as db:
        del state["entities"]["orc"]["companion"]
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    # The board marker shows the picture, clipped to the foe's square, with its mark on a badge.
    assert '<image href="/campaigns/road/portrait/orc"' in play
    assert 'class="b-foe b-outline"' in play and 'class="b-mark b-badge"' in play
    assert "Orc at M3" in play

    refused = client.post(
        "/campaigns/road/portrait?back=people",
        data={"csrf": token, "character": "orc"},
        files={"picture": ("orc.png", b"<svg></svg>", "image/png")},
    )
    assert refused.status_code == 400 and "Choose a PNG, JPEG or WebP picture." in refused.text
    assert '<details class="person-portrait" open>' in refused.text
    # Too big to read: the card comes from the address, so the error shows on it.
    big = b"\x89PNG\r\n\x1a\n" + b"0" * 2_100_000
    huge = client.post(
        "/campaigns/road/portrait?back=people&person=orc",
        data={"csrf": token, "character": "orc"},
        files={"picture": ("orc.png", big, "image/png")},
    )
    assert huge.status_code == 413 and "2 MB or smaller" in huge.text
    assert '<details class="person-portrait" open>' in huge.text

    # Once the orc is no longer on the People tab, its picture can still be removed.
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        del state["entities"]["orc"]["last_place"]
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    assert "Portrait of Orc" not in client.get("/campaigns/road/people").text
    removed = client.post(
        "/campaigns/road/portrait?back=people",
        data={"csrf": token, "character": "orc", "remove": "on"},
        follow_redirects=False,
    )
    assert removed.headers["location"] == "/campaigns/road/people#person-orc"
    assert client.get("/campaigns/road/portrait/orc").status_code == 404


def test_someone_never_met_gets_no_portrait(client: TestClient, tmp_path: Path) -> None:
    _board_campaign(tmp_path)  # the orc is in the scene but has no last known place yet
    token = login(client)
    refused = client.post(
        "/campaigns/road/portrait?back=people",
        data={"csrf": token, "character": "orc"},
        files={"picture": ("orc.png", PNG, "image/png")},
    )
    assert refused.status_code == 400 and "Unknown character." in refused.text
    assert client.get("/campaigns/road/portrait/orc").status_code == 404


def test_no_board_no_board_section(client: TestClient, tmp_path: Path) -> None:
    path = _board_campaign(tmp_path)
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        del state["fight"]["board"]
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    login(client)
    assert 'class="board-svg"' not in client.get("/campaigns/road").text


def _sea_campaign(tmp_path: Path) -> Path:
    root = Path(__file__).parents[1] / "playtests"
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
    return path


def test_the_play_page_draws_a_sea_fight_on_hexes(client: TestClient, tmp_path: Path) -> None:
    sea_fight(tmp_path / "campaigns", "sea", foes=2, broken=True, hp=9)
    login(client)
    page = client.get("/campaigns/sea")
    assert page.status_code == 200 and "stage at-sea" in page.text
    assert page.text.count('class="s-hex"') == 48  # the grid lies over the land too
    assert page.text.count("/static/ships/reef.webp") == 1
    assert page.text.count("/static/ships/rocks.webp") == 1
    coast = re.search(r'id="s-shore" d="([^"]*)"', page.text)
    assert coast and coast[1].count("M") == (12 + 8 + 12) * (1 + 12)  # on past three edges
    assert "<title>D5: reef</title>" in page.text and "<title>C3: rocks</title>" in page.text
    assert "North is up." in page.text and "Reef at D5. Rocks at C3." in page.text
    assert "The Gull at B4, facing north-east" in page.text
    assert "The Raven at F4, facing south-west" in page.text
    assert "Wind from the south (fair). Land lies to the south." in page.text
    drawn = re.findall(r'<g class="ship .*?/ships/([a-z0-9-]+)\.webp', page.text)
    assert drawn == ["brigantine-up-3", "brigantine-up-1", "brigantine-down-4"]  # far to near


def test_the_ships_in_a_sea_fight_stand_on_the_worlds_edges(
    client: TestClient, tmp_path: Path
) -> None:
    """Each hull once: the party's beside its crew, the enemies' in the strip (D-354)."""
    sea_fight(tmp_path / "campaigns", "sea", foes=2, broken=True, hp=9)
    login(client)
    page = unescape(client.get("/campaigns/sea").text)
    strip = page.split('aria-label="Enemy ships"')[1].split("</ol>")[0]
    assert [strip.count(f">{mark}</span>") for mark in "RHG"] == [1, 1, 0]
    assert "Surrendered</span>" in strip and "9 / 40 hull" in strip and "Gull" not in strip
    party = page.split('aria-label="Your party"')[1].split("</ul>")[0]
    assert "40/40 hull" in party and "Raven" not in party
    assert party.index("The Gull") < party.index("Wren")
    bar = re.findall(r'class="plate-line"><strong>([^<]*)<', page)
    assert bar == ["Broadside", "Close in", "Board", "Ram", "Repair", "Break away"]
    assert 'class="dial' not in page  # a press plays the whole round (D-295)


def test_a_refused_action_shows_the_rules_reason(client: TestClient, tmp_path: Path) -> None:
    """The rules' own reason, not "try rephrasing" (#559); a model slip stays generic."""
    data = tmp_path / "campaigns"
    shutil.copytree(
        Path(__file__).parents[1] / "playtests" / "rules" / "sample", data / "rules" / "sample"
    )
    path = data / "mage.sqlite3"
    CampaignSession.create(
        path, "d20", "Wren", 3, providers_factory=fake_providers, rules_pack="sample", data_dir=data
    )
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        wren = state["entities"]["player"]
        wren["skills"]["Tidecraft"] = 12
        wren.update(spells=["Read the tide"], prepared=["Read the tide"], at_hand=["Hookblade"])
        wren["items"] = {**wren.get("items", {}), "Hookblade": 1, "Spellbook": 1}
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    token = login(client)
    cast = '{"kind":"cast","params":{"spell":"Read the tide"}}'
    page = client.post("/campaigns/mage/turn", data={"action": cast, "csrf": token})
    text = unescape(page.text)
    assert "Not possible now. Wren: no magic with the Hookblade at hand." in text
    assert INTENT_ERROR_MESSAGE not in text

    slip = '{"kind":"test","params":{"skill":"Sneaking","helper":"goblin_9"}}'
    page = client.post("/campaigns/mage/turn", data={"action": slip, "csrf": token})
    text = unescape(page.text)
    notice = text.split('class="notice" role="alert">')[1].split("<")[0]
    assert notice == INTENT_ERROR_MESSAGE


def test_party_bar_keeps_names_whole_and_bars_full_width() -> None:
    """Issue #563: names break only between words; a hero's bars run under the portrait."""
    css = (Path(__file__).parents[1] / "src" / "aigm" / "web" / "static" / "theme.css").read_text()
    plate = css.split(".name-plate strong {", 1)[1].split("}", 1)[0]
    assert "overflow-wrap: anywhere" not in plate and "overflow-wrap: break-word" in plate
    assert ".name-plate.in-party > .cast-health { grid-column: 1 / -1; }" in css


def test_things_to_take_show_under_the_story_and_in_the_inventory(
    client: TestClient, tmp_path: Path
) -> None:
    """Issue #569: plain finds with Take all and Take one, a special find's card, and a
    carried special item marked in the inventory."""
    data = tmp_path / "campaigns"
    shutil.copytree(
        Path(__file__).parents[1] / "playtests" / "rules" / "sample", data / "rules" / "sample"
    )
    path = data / "loot.sqlite3"
    CampaignSession.create(
        path, "d20", "Wren", 3, providers_factory=fake_providers, rules_pack="sample", data_dir=data
    )
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["camp"] = {
            "kind": "place",
            "name": "Camp",
            "scale": "location",
            "items": {"Rope": 2, "unusual sword": 1},
        }
        state["scene"]["location"] = "camp"
        state["entities"]["player"]["items"] = {"Varga's Thorn": 1}
        thug = {"kind": "character", "name": "Thug", "hp": 0, "weapon": "Club"}
        state["entities"]["thug"] = thug
        state["scene"]["present"].append("thug")
        blade = {"category": "weapon", "item": "Sword", "effect": "damage_bonus"}
        state["campaign"] = {
            "finds": {
                "unusual sword": {**blade, "card": "a", "name": None, "history": None},
                "Varga's Thorn": {
                    **blade,
                    "card": "b",
                    "effect": "spell",
                    "spell": "Still water",
                    "name": "Varga's Thorn",
                    "history": "It broke the siege of the mill.",
                },
            }
        }
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    login(client)
    page = client.get("/campaigns/loot").text
    assert 'aria-label="Things to take"' in page
    assert "Found: Rope × 2" in page and "Loot from Thug: Club" in page
    assert 'value="I take everything here: 2 Rope, the Club from Thug."' in page
    assert 'value="I pick up 2 Rope."' in page
    assert "<select" not in page.split('aria-label="Things to take"')[1].split("</section>")[0]
    assert ">Take 2 Rope<" in page or ">Take Rope" in page
    assert "<strong>Unusual sword</strong>" in page and "Weapon · Sword" in page
    assert "+1 damage" in page and "Sword · damage" in page and "Leave it" in page
    # The carried find: its name, the Special mark, its kind, and a spell not yet known.
    assert 'Varga&#39;s Thorn <span class="roll-badge">Special</span>' in page
    assert "Holds a spell, not yet known" in page and "Still water" not in page
    assert "It broke the siege of the mill." in page


def test_the_loot_of_a_beaten_crew_folds_the_single_things(
    client: TestClient, tmp_path: Path
) -> None:
    """D-291: the lines list everything, so one button per thing would say it twice."""
    data = tmp_path / "campaigns"
    sample = Path(__file__).parents[1] / "playtests" / "rules" / "sample"
    shutil.copytree(sample, data / "rules" / "sample")
    path = data / "crew.sqlite3"
    CampaignSession.create(
        path, "d20", "Wren", 3, providers_factory=fake_providers, rules_pack="sample", data_dir=data
    )
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        for n in range(3):
            foe = {"kind": "character", "name": f"Thug {n}", "hp": 0, "weapon": "Club"}
            state["entities"][f"thug{n}"] = {**foe, "items": {"Rope": 1}}
            state["scene"]["present"].append(f"thug{n}")
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    login(client)
    things = client.get("/campaigns/crew").text.split('aria-label="Things to take"')[1]
    shown, folded = things.split("</section>")[0].split("<summary>Take one thing (6)</summary>")
    assert shown.count("Loot from Thug") == 3 and shown.count("<button") == 1
    assert folded.count("<button") == 6


def test_map_tab_lists_the_places_beyond_the_map(client: TestClient, mapped_campaign: Path) -> None:
    def place(pid: str, name: str, **more: object) -> StateDelta:
        value = {"kind": "place", "name": name, "description": f"{name} text.", **more}
        return StateDelta("create", pid, "", {"scale": "location", **value})

    with MemoryStore(mapped_campaign) as store:
        store.save_event(
            Event(
                1,
                1,
                extracted=[
                    place("hamlet", "Thornby", beyond=True),
                    place("temple", "Old Temple", beyond=True),
                    StateDelta("set", SCENE_TARGET, "location", "temple"),
                ],
            )
        )
    page = client.get("/campaigns/mapped/map").text
    assert "<h1>Beyond the map</h1>" in page and "You are here · Old Temple" in page
    assert "<img" not in page and 'class="map-marker"' not in page
    assert re.findall(r"<h2>(?:<span[^>]*></span> )?([\w ]+)</h2>", page) == [
        "Old Temple",
        "Thornby",
    ]
    assert '<a href="/campaigns/mapped/map?whole=true">Show the map of Brackenreach</a>' in page

    page = client.get("/campaigns/mapped/map?whole=true").text
    assert "<h1>Brackenreach</h1>" in page and 'class="map-marker"' not in page
    assert '<a href="/campaigns/mapped/map">Show the places beyond the map</a>' in page


def test_orders_send_one_order_per_hero_as_one_turn(
    client: TestClient, tmp_path: Path
) -> None:  # #181
    token = login(client)
    data = {"csrf": token, "name": "pair", "ruleset": "simple_d6", "character": "Ash, Bram"}
    created = client.post("/campaigns", data=data, follow_redirects=False)
    url = created.headers["location"]
    page = client.get(url).text
    assert 'id="open-orders"' in page and '<label class="field-label" for="order-pc2">Bram' in page
    empty = client.post(
        f"{url}/turn", data={"csrf": token, "who": ["player", "pc2"], "order": [" ", ""]}
    )
    assert empty.status_code == 400 and "Write an order for at least one hero." in empty.text
    sent = client.post(
        f"{url}/turn",
        data={
            "csrf": token,
            "who": ["player", "pc2", "nobody"],
            "order": ["", "I scout  ahead.", "I steal."],
        },
    )
    assert sent.status_code == 200
    story = client.get(f"{url}/story").text
    assert "Bram: I scout ahead." in story and "Ash:" not in story and "I steal." not in story
    solo = client.post("/campaigns", data={**data, "name": "solo", "character": "Ash"})
    assert 'id="open-orders"' not in client.get(solo.history[0].headers["location"]).text
    # In a fight, even in a ruleset without a turn order, each hero acts at their card.
    path = tmp_path / "campaigns" / "pair.sqlite3"
    with closing(sqlite3.connect(path)) as db, db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        db.execute(
            "UPDATE campaign SET initial_state = ?",
            (json.dumps({**json.loads(raw), "fight": {"round": 1}}),),
        )
    assert 'id="open-orders"' not in client.get(url).text
    fought = client.post(f"{url}/turn", data={"csrf": token, "who": ["pc2"], "order": ["I run."]})
    assert fought.status_code == 409 and "Orders are for turns outside a fight." in fought.text


def test_details_the_player_added_show_on_the_sheet(client: TestClient, tmp_path: Path) -> None:
    """D-201: the sheet's Details tab lists the hero's own details, then the places'."""
    token = login(client)
    form = {"csrf": token, "name": "told", "ruleset": "simple_d6", "character": "Wren"}
    client.post("/campaigns", data=form)
    page = client.get("/campaigns/told").text
    assert "Details you added" not in page and 'data-tab="Details"' not in page
    path = tmp_path / "campaigns" / "told.sqlite3"
    with closing(sqlite3.connect(path)) as db, db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["player"]["player_facts"] = ["Wren's father drowned at sea."]
        state["entities"]["mill"] = {
            "kind": "place",
            "name": "Mill",
            "player_facts": ["The mill was built on a giant's grave."],
        }
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    sheet = client.get("/campaigns/told").text.split('id="character-sheet"', 1)[1]
    sheet = sheet.split("</dialog>", 1)[0]
    assert 'data-tab="Details"' in sheet
    told = sheet.split('<h3 class="sheet-title">Details you added</h3>', 1)[1]
    told = told.split('class="sheet-panel"')[0]
    assert told.index("About Wren") < told.index("About Mill")
    assert "Wren&#39;s father drowned at sea." in told
    assert "a giant&#39;s grave" in told
    assert "player_facts" not in sheet


def test_an_open_question_gets_a_quiet_marker() -> None:
    """D-201: only the turn that asked, while the question is open."""
    from jinja2 import Environment, FileSystemLoader

    from aigm.web.markup import narration_blocks

    env = Environment(loader=FileSystemLoader(web.ASSETS / "templates"), autoescape=True)
    env.filters["narration_blocks"] = narration_blocks
    macro = env.get_template("_story_turn.html").module.story_turn
    turn = {"turn": 6, "player_input": "I sit", "narration": 'Olla: "Where were you born?"'}
    marked = str(macro(turn, "Wren", open_question=True))
    assert '<p class="invite-note"><span aria-hidden="true">❦ </span>Yours to add' in marked
    assert "invite-note" not in str(macro(turn, "Wren"))


def after_of(html: str) -> str:
    match = re.search(r'name="after" value="(\d+)"', html)
    assert match
    return match[1]


def test_a_resent_turn_form_plays_no_second_turn(client: TestClient) -> None:
    # issue #800: a retried or double-pressed form names the turn its page showed
    token = login(client)
    play_url = create_campaign(client, token).headers["location"]
    form = {"action": "I wait", "csrf": token, "after": after_of(client.get(play_url).text)}
    first = client.post(f"{play_url}/turn", data=form, follow_redirects=False)
    again = client.post(f"{play_url}/turn", data=form, follow_redirects=False)
    assert first.status_code == again.status_code == 303
    assert again.headers["location"].endswith("#latest-turn")
    page = client.get(play_url).text
    assert 'aria-label="Turn 1"' in page and 'aria-label="Turn 2"' not in page
    # the same words sent from the fresh page are a new turn
    fresh = {**form, "after": after_of(page)}
    assert client.post(f"{play_url}/turn", data=fresh).status_code == 200
    assert 'aria-label="Turn 2"' in client.get(play_url).text
    pressed = client.post(
        f"{play_url}/press", data={"button": "x", "csrf": token, "after": "0"},
        follow_redirects=False,
    )  # fmt: skip
    assert pressed.status_code == 303  # a stale fight button plays nothing either


def test_two_copies_of_one_turn_sent_at_once_play_one_turn(web_config: Path) -> None:
    entered, finish = ThreadEvent(), ThreadEvent()

    def providers(text: str) -> Providers:
        if text == "I wait":
            entered.set()
            assert finish.wait(10)
        return fake_providers(text)

    with TestClient(
        create_app(providers_factory=providers), base_url="https://testserver"
    ) as client:
        token = login(client)
        play_url = create_campaign(client, token).headers["location"]
        form = {"action": "I wait", "csrf": token, "after": after_of(client.get(play_url).text)}
        post = {"data": form, "follow_redirects": False}
        with ThreadPoolExecutor() as pool:
            one = pool.submit(client.post, f"{play_url}/turn", **post)
            try:
                assert entered.wait(5)
                two = pool.submit(client.post, f"{play_url}/turn", **post)
            finally:
                finish.set()
            assert one.result(timeout=10).status_code == 303
            assert two.result(timeout=10).status_code == 303
        page = client.get(play_url).text
        assert 'aria-label="Turn 1"' in page and 'aria-label="Turn 2"' not in page


def test_last_time_recap_is_ready_after_a_story_so_far(web_config: Path) -> None:
    """#868: once a story so far exists, the play page carries a hidden "Last time" card
    above the latest turn, which the page's script shows after a break (D-224)."""

    def providers(text: str) -> Providers:
        base = fake_providers(text)
        story = Completion("You crossed the river and met Brenna.", Usage(0, 0, 0.0))
        return replace(base, summary=FakeProvider([story]))

    with TestClient(
        create_app(providers_factory=providers), base_url="https://testserver"
    ) as client:
        token = login(client)
        create_campaign(client, token)
        client.post("/campaigns/first/turn", data={"action": "step 1", "csrf": token})
        early = client.get("/campaigns/first").text
        assert 'id="recap"' not in early  # no story yet
        assert 'data-recap-key="first"' in early  # visits are kept from the start
        for n in range(2, 6):
            client.post("/campaigns/first/turn", data={"action": f"step {n}", "csrf": token})
        page = client.get("/campaigns/first").text

    card = page.split('<aside class="recap"', 1)[1].split("</aside>", 1)[0]
    assert ' data-recap-turn="5" hidden>' in card
    assert "Last time" in card and "You crossed the river and met Brenna." in card
    assert "Play on" in card and "Your jobs" not in card  # no accepted job yet
    assert page.index('<aside class="recap"') < page.index('id="latest-turn"')


def test_ships_alongside_stand_on_the_worlds_edges(client: TestClient, tmp_path: Path) -> None:
    """D-354: as in a sea fight, with the choices on a card above the text field."""
    sea_fight(tmp_path / "campaigns", "sea", foes=2, peace=True, broken=True, hp=9)
    token = login(client)
    client.post("/campaigns/sea/turn", data={"action": "I look at them.", "csrf": token})
    page = unescape(client.get("/campaigns/sea").text)
    strip = page.split('aria-label="2 ships alongside"')[1].split("</ol>")[0]
    raven, heron = strip.split("The Raven")[0], strip.split("The Raven")[1]
    assert "Surrendered</span>" in raven and "brigantine-down-" in raven
    assert "brigantine-up-" in heron and "ship-mark" not in strip
    assert "40/40 hull" in page.split('aria-label="Your party"')[1].split("</ul>")[0]
    card = page.split('<section class="dock"', 1)[1].split("</section>", 1)[0]
    assert "2 ships alongside" in card and "hull" not in card
    assert re.findall(r'<input type="hidden" name="option" value="(\w+)">', card) == [
        "heron",  # to attack
        "raven",  # to board
    ]


def test_a_captured_ship_waits_beside_the_story_for_a_choice(
    client: TestClient, tmp_path: Path
) -> None:
    """D-255: no drawer to open, and what is hard to take back is asked first."""
    path = _sea_campaign(tmp_path)
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        hero = next(e for e in state["entities"].values() if e["kind"] == "character")
        hero["own_ship"] = "gull"
        ships = {"gull": {"boarded": "raven"}, "raven": {"boarded": "gull", "broken": True}}
        for sid, more in ships.items():
            ship = {"type": "cog", **more}
            state["entities"][sid] = {"kind": "place", "name": sid, "scale": "area", "ship": ship}
        state["scene"]["location"] = "gull"
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    token = login(client)
    client.post("/campaigns/sea/turn", data={"action": "I look at her.", "csrf": token})
    page = client.get("/campaigns/sea").text
    card = page.split('<section class="dock"', 1)[1].split("</section>", 1)[0]
    assert "Still aboard: " in card and "Yes, sink raven" in card
    can, cannot = card.split(' aria-disabled="true"', 1)  # what can't be done comes last
    assert "Capture crew" in can and "Nobody has seen her hold yet" in cannot
    assert 'id="open-rest"' not in page and "Ships alongside" not in page
    form = {"button": "prize:command", "option": "adrift", "after": "1", "csrf": token}
    client.post("/campaigns/sea/press", data=form)
    page = client.get("/campaigns/sea").text
    assert '<section class="dock"' not in page and "Turn 2" in page


def test_a_line_with_several_acts_is_asked_about_once_before_it_is_played(
    web_config: Path,
) -> None:
    usage = Usage(0, 0, 0.0)
    reading = {"kind": "freeform", "plays": "I sit", "later_acts": ["climb the wall"]}

    def scripted(_: str) -> Providers:
        return Providers(
            FakeProvider([Completion(json.dumps(reading), usage)]),
            FakeProvider([Completion("You sit.", usage)]),
            FakeProvider([Completion('{"deltas":[]}', usage)]),
        )

    with TestClient(
        create_app(providers_factory=scripted), base_url="https://testserver"
    ) as client:
        token = login(client)
        create_campaign(client, token)
        line = {"action": "I sit, then climb the wall", "csrf": token}
        page = client.post("/campaigns/first/turn", data=line).text
        assert 'id="ask-first"' in page and "<q>I sit</q>" in page
        assert ">I sit, then climb the wall</textarea>" in page and "You sit." not in page
        # A plain visit keeps the line and doesn't ask again.
        again = client.get("/campaigns/first").text
        assert 'id="ask-first"' not in again and "climb the wall</textarea>" in again
        played = client.post("/campaigns/first/turn", data={**line, "anyway": "1"}).text
        assert "You sit." in played and 'class="skipped"' in played
        assert 'id="ask-first"' not in played


def test_how_hard_the_plot_pushes_is_chosen_and_changed(client: TestClient) -> None:
    token = login(client)
    data = {"csrf": token, "name": "calm", "ruleset": "simple_d6", "plot": "gentle"}
    created = client.post("/campaigns", data=data, follow_redirects=False)
    page = client.get(created.headers["location"])
    assert "Plot: Gentle" in page.text
    changed = client.post("/campaigns/calm/plot", data={"csrf": token, "plot": "off"})
    assert changed.status_code == 200 and "Plot: Off" in changed.text
    bad = client.post("/campaigns/calm/plot", data={"csrf": token, "plot": "loud"})
    assert bad.status_code == 400
    bad = client.post("/campaigns", data={**data, "name": "loud", "plot": "loud"})
    assert bad.status_code == 400


def test_a_look_from_the_library_outlives_its_campaign(client: TestClient, tmp_path: Path) -> None:
    rules = Path(__file__).parents[1] / "playtests" / "rules" / "d20_dr-sample"
    shutil.copytree(rules, tmp_path / "campaigns" / "rules" / "sea")
    token = login(client)
    png = b"\x89PNG\r\n\x1a\n"

    def add(words: str, picture: bytes) -> Response:
        data = {"csrf": token, "ruleset": "d20_dr", "words": words, "group": "Women"}
        files = {"picture": ("a.png", picture, "image/png")}
        return client.post("/looks", data=data, files=files, follow_redirects=False)

    form = {"csrf": token, "ruleset": "d20_dr", "character": "Wren", "rules": "sea", "build": "on"}
    client.post("/campaigns", data={**form, "name": "one"})
    url = "/campaigns/one/create/player"
    assert "?step=library_look" not in client.get(url).text  # an empty library shows no page
    refused = add("", png)
    assert refused.status_code == 400 and "autofocus" in refused.text
    assert 'value="Women"' in refused.text  # what was typed stays
    assert add("Red coat", png).status_code == 303 and add("Blue coat", png + b"2").is_redirect
    assert client.post("/looks/remove", data={"look": "x"}).status_code == 403
    page = client.get(f"{url}?step=library_look").text
    assert "No figure" in page and "Figure 1: Red coat" in page and "Use this figure" in page
    look = re.search(r"look=([0-9a-f]{12})", page)[1]
    pick = {"csrf": token, "action": "library_look", "look": look}
    assert client.post(url, data={**pick, "look": "0" * 12}).status_code == 400
    done = client.post(url, data=pick, follow_redirects=False)
    assert done.headers["location"] == f"{url}?step=library_look&look={look}#detail"
    assert '<p class="chosen">Chosen</p>' in client.get(done.headers["location"]).text
    client.post(url, data={"csrf": token, "action": "roll_rest"})
    client.post(url, data={"csrf": token, "action": "finish"})
    play = client.get("/campaigns/one").text
    assert f"/looks/{look}/picture" in play and "Remove portrait" not in play
    # An uploaded portrait lies over the look; removing it brings the look back.
    own = {"csrf": token, "character": "player"}
    client.post("/campaigns/one/portrait", data=own, files={"picture": ("b.png", png, "image/png")})
    play = client.get("/campaigns/one").text
    assert f"/looks/{look}/picture" not in play and "Remove portrait" in play
    client.post("/campaigns/one/portrait", data={**own, "remove": "on"})
    assert f"/looks/{look}/picture" in client.get("/campaigns/one").text
    client.post("/campaigns/delete", data={"csrf": token, "name": "one", "confirmation": "one"})
    assert client.get(f"/looks/{look}/picture").content.startswith(png)
    client.post("/campaigns", data={**form, "name": "two"})
    assert "Figure 1: Red coat" in client.get("/campaigns/two/create/player?step=library_look").text
    gone = client.post("/looks/remove", data={"csrf": token, "look": look})
    assert "Figure removed." in gone.text
    assert client.get(f"/looks/{look}/picture").status_code == 404


def test_what_a_fight_starts_with_stands_before_the_turns_own_roll(
    client: TestClient, tmp_path: Path
) -> None:
    with sqlite3.connect(_sea_campaign(tmp_path)) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["player"]["features"] = ["bone dice"]
        state["entities"]["rat"] = {"kind": "character", "name": "Rat", "hp": 20, "max_hp": 20}
        state["scene"]["present"].append("rat")
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    swing = '{"kind":"attack","params":{"target":"rat"},"foes":[{"id":"rat"}]}'
    client.post("/campaigns/sea/turn", data={"action": swing, "csrf": login(client)})
    slip = client.get("/campaigns/sea").text.split('class="roll-slip"')[1].split("</dl>")[0]
    rows = re.findall(r"<dt>(.*?)</dt>", slip)
    assert len(rows) > 1 and rows[0].endswith("· bone dice")


def test_the_pirate_game_opens_on_its_own_play_screen(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _sea_campaign(tmp_path)
    token = login(client)
    create_campaign(client, token)

    def pick(screen: str, name: str = "sea") -> Response:
        data = {"csrf": token, "name": name, "screen": screen}
        return client.post("/screen", data=data, follow_redirects=False)

    # The Binnacle from the start (D-361). With one screen there is nothing to choose.
    page = client.get("/campaigns/sea").text
    assert 'data-look="binnacle"' in page and "binnacle.css" in page
    assert 'class="pane-fold"' in page and "scene-overview" not in page
    assert 'aria-label="Screen"' not in page
    # Everything the tabs and tool row open is still on the page.
    for part in ("data-open-sheet", "/people", "/story", 'id="open-help"', "/inventory"):
        assert part in page, part
    # Another game keeps the old page for now (#1152). A land fight stays on the screen, with no
    # board too, and the actions stand where the tools were.
    assert "data-look" not in client.get("/campaigns/first").text
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        fight = json.loads(raw)
        fight["entities"]["rat"] = {"kind": "character", "name": "Rat", "hp": 2, "max_hp": 2}
        fight["scene"]["present"].append("rat")
        fight["fight"] = {"round": 1, "foes": ["rat"], "acted": []}
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(fight),))
    page = client.get("/campaigns/sea").text
    assert 'data-look="binnacle"' in page and 'data-button="attack"' in page
    assert "action-bar" in page and 'class="tool-bar"' not in page and "world-board" not in page
    with sqlite3.connect(path) as db:
        db.execute("UPDATE campaign SET initial_state = ?", (raw,))

    # A second screen puts the choice in the menu; the pick is only a browser cookie.
    monkeypatch.setitem(web.SCREENS, "other", "The Other")
    monkeypatch.setattr(CampaignSession, "play_screens", ("binnacle", "other"))
    page = client.get("/campaigns/sea").text
    assert 'value="binnacle" aria-pressed="true">The Binnacle' in page
    assert 'value="other" aria-pressed="false">The Other' in page
    assert client.post("/screen", data={"screen": "other"}).status_code == 403
    picked = pick("other")
    assert picked.status_code == 303 and picked.headers["location"] == "/campaigns/sea"
    cookie = picked.headers["set-cookie"].lower()
    assert all(flag in cookie for flag in ("httponly", "secure", "samesite=lax", "max-age"))
    page = client.get("/campaigns/sea").text
    assert 'data-look="other"' in page
    assert 'value="other" aria-pressed="true">The Other' in page

    # A screen the game does not have is no pick.
    assert "max-age=0" in pick("no-such-screen").headers["set-cookie"].lower()
    assert 'data-look="binnacle"' in client.get("/campaigns/sea").text
    assert pick("binnacle", "../x").headers["location"] == "/"
