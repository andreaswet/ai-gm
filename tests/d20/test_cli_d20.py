"""The parts of ``tests/test_cli.py`` that play with the d20 rules."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

from aigm.cli import create_campaign
from aigm.cli.play import play


def test_play_on_an_ended_campaign_says_so_and_keeps_the_story_readable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    import json
    import shutil

    sample = Path(__file__).resolve().parents[2] / "playtests" / "rules" / "sample"
    data = tmp_path / "data"
    shutil.copytree(sample, data / "rules" / "sample")
    path = tmp_path / "over.sqlite3"
    monkeypatch.setenv("AIGM_DATA_DIR", str(data))
    create_campaign(path, "d20", "Wren", 2, rules_pack="sample")
    with closing(sqlite3.connect(path)) as db, db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["player"].update(hp=0, dead=True)
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    inputs = iter(("I wake", "/rolls", "/quit"))
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))

    play(path, fake=True, config=None)

    output = capsys.readouterr().out
    assert "The campaign has ended" in output and "No turns played yet." in output
