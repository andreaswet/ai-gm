"""Help behind the cogwheel, the first tour and the rules' own words (D-281)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from aigm import registry
from aigm.ruleset import SheetLayout, Terms
from aigm.session import CampaignSession, fake_providers
from aigm.web import create_app

RULES = Path(__file__).resolve().parent.parent / "playtests" / "rules"


def _page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ruleset: str, played: bool) -> str:
    monkeypatch.setenv("AIGM_PASSWORD", "pw")
    monkeypatch.setenv("AIGM_SECRET_KEY", "k")
    monkeypatch.setenv("AIGM_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("AIGM_CONFIG", str(tmp_path / "aigm.toml"))
    pack = {} if ruleset == "simple_d6" else {"rules_pack": f"{ruleset}-sample"}
    (tmp_path / "rules").symlink_to(RULES)
    session = CampaignSession.create(
        tmp_path / "new.sqlite3",
        ruleset,
        "Wren",
        5,
        providers_factory=fake_providers,
        data_dir=tmp_path,
        **pack,
    )
    if played:
        session.play_turn("I look around.")
    with TestClient(
        create_app(providers_factory=fake_providers), base_url="https://testserver"
    ) as client:
        token = re.search(r'name="csrf" value="([^"]+)"', client.get("/login").text)[1]
        client.post("/login", data={"password": "pw", "csrf": token})
        return client.get("/campaigns/new").text


def test_the_tour_is_offered_only_before_the_first_turn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = _page(tmp_path, monkeypatch, "simple_d6", played=False)
    assert 'id="first-visit"' in page and 'id="open-help"' in page
    assert 'class="term"' not in page and "Words of the rules" not in page  # it gives none


def test_after_a_turn_only_help_is_left(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    page = _page(tmp_path, monkeypatch, "simple_d6", played=True)
    assert 'id="first-visit"' not in page and 'id="open-help"' in page


def test_the_sheets_words_open_the_rulesets_own_lines(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = _page(tmp_path, monkeypatch, "d20_dr", played=False)
    ruleset = registry.load("d20_dr", RULES / "d20_dr-sample")
    assert isinstance(ruleset, Terms) and isinstance(ruleset, SheetLayout)
    words = ruleset.terms()
    assert "Words of the rules" in page
    assert f'data-means="Luck: {words["Luck"]}"' in page
    assert page.count('class="term"') == 6  # five boxes and one bar
