"""Browser flows over real campaigns with offline model providers."""

import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from httpx import Response

from aigm.llm import CompletionError, Usage
from aigm.pipeline import Providers
from aigm.session import fake_providers
from aigm.web import create_app

PASSWORD = "test-password"
COOKIE = "aigm_session"
ACTION = '{"kind":"test","params":{"attribute":"body","difficulty":1}}'


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("AIGM_PASSWORD", PASSWORD)
    monkeypatch.setenv("AIGM_SECRET_KEY", "a-test-signing-key")
    monkeypatch.setenv("AIGM_DATA_DIR", str(tmp_path / "campaigns"))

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
    for path in ("/", "/campaigns/first", "/static/play.js", "/docs"):
        response = client.get(path, follow_redirects=False)
        assert response.status_code == 303
        assert response.headers["location"].endswith("/login")
    assert create_campaign(client, "").status_code == 303
    login(client)
    assert client.get("/static/play.js").status_code == 200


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


def test_create_play_rolls_and_resume(client: TestClient) -> None:
    token = login(client)
    created = create_campaign(client, token)
    assert created.status_code == 303
    assert create_campaign(client, token).status_code == 409
    play_url = created.headers["location"]
    page = client.get(play_url)
    assert "Your adventure begins" in page.text
    assert "&lt;Rowan&gt;" in page.text
    assert client.post(f"{play_url}/turn", data={"action": ACTION}).status_code == 403

    played = client.post(f"{play_url}/turn", data={"action": ACTION, "csrf": token})
    assert played.status_code == 200
    assert played.history[0].status_code == 303
    assert "Turn 1 cost $0.000000" in played.text
    assert "<summary>Dice</summary>" in played.text
    assert "body test (2d6)" in played.text
    assert "You make your move." in played.text

    resumed = client.get(play_url)
    assert "body test (2d6)" in resumed.text
    assert "You make your move." in resumed.text
    assert 'href="/campaigns/first"' in client.get("/").text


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
    assert "Turn 0" in failed.text

    retried = client.post(url, data={"action": "Look around <script>", "csrf": token})
    assert "Turn 1" in retried.text
    assert "You act: Look around &lt;script&gt;" in retried.text


def test_intent_error_is_friendly(client: TestClient) -> None:
    token = login(client)
    create_campaign(client, token)
    response = client.post(
        "/campaigns/first/turn", data={"action": '{"kind":"unknown"}', "csrf": token}
    )
    assert response.status_code == 200
    assert "Try rephrasing or naming your target." in response.text
