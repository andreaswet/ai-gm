"""The new screens play a fight of this game to its end, with two players (#1336)."""

from pathlib import Path

import pytest

pytest.importorskip("playwright.sync_api")
from front_fight import play_a_fight  # noqa: E402
from test_front_browser import chromium, data  # noqa: E402, F401


def test_two_players_play_a_fight(chromium: object, data: Path) -> None:  # noqa: F811
    pressed = play_a_fight(chromium, data, "d20_dr", "d20_dr-sample")
    assert any(label.endswith("Throw the dice") for label in pressed)
    assert {label.split(":")[0] for label in pressed} == {"desktop", "phone"}
