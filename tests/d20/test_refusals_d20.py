"""The parts of ``tests/test_refusals.py`` that play with the d20 rules."""

import shutil
from pathlib import Path

from aigm.session import CampaignSession, fake_providers

SAMPLE = Path(__file__).resolve().parents[2] / "playtests" / "rules" / "sample"


def test_an_undone_refusal_is_forgotten(tmp_path: Path) -> None:
    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "rules" / "sample")
    session = CampaignSession.create(
        tmp_path / "c.sqlite3",
        "d20",
        "Wren",
        3,
        providers_factory=fake_providers,
        rules_pack="sample",
        data_dir=data,
    )
    session.play_turn('{"kind":"test","params":{"skill":"Juggling"}}')
    assert session.refusal(1) == "Not possible now. Unknown skill 'Juggling'."
    session.undo_turn(1)
    assert session.refusal(1) is None
    session.play_turn('{"kind":"test","params":{"skill":"Sneaking","helper":"nobody"}}')
    assert session.refusal(1) is None


def test_an_action_that_is_no_rules_matter_is_told_as_story(tmp_path: Path) -> None:
    """Using an item with no rule effect, outside a fight, is not refused: the turn goes on
    as story with no red line under it (D-176)."""
    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "rules" / "sample")
    session = CampaignSession.create(
        tmp_path / "c.sqlite3",
        "d20",
        "Wren",
        3,
        providers_factory=fake_providers,
        rules_pack="sample",
        data_dir=data,
    )
    view = session.play_turn('{"kind":"use_item","params":{"item":"Feather"}}')
    assert not view.intent_error and session.refusal(1) is None
