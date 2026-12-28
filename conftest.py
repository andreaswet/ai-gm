"""The web app over a temporary data directory, for every test that opens a page."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aigm.llm import CompletionError, Usage
from aigm.pipeline import Providers
from aigm.session import fake_providers
from aigm.web import create_app
from aigm.web import storage as web_storage

PASSWORD = "test-password"
MB = 1_000_000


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
