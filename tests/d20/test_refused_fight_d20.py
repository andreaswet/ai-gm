"""The parts of ``tests/test_refused_fight.py`` that play with the d20 rules."""

from __future__ import annotations

import shutil
from pathlib import Path

from test_refused_fight import SAMPLE, _providers

from aigm.session import CampaignSession


def test_a_refused_action_leaves_the_fight_as_it_was(tmp_path: Path) -> None:
    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "rules" / "sample")
    path = tmp_path / "c.sqlite3"
    session = CampaignSession.create(
        path, "d20", "Wren", 4, providers_factory=_providers, rules_pack="sample", data_dir=data
    )
    session.play_turn("look")
    session.play_turn("fight")
    before = session._state.fight
    assert before is not None

    refused = session.play_turn("juggle")
    assert refused.intent_error
    after = session._state.fight
    assert after is not None
    # Same round, cards and hero's turn. Foes whose card comes first still act (D-041).
    for key in ("round", "cards"):
        assert after.get(key) == before.get(key)
    assert "player" not in after.get("acted", [])
    assert not (after.get("turn") or {}).get("action")  # the hero has not acted yet
    assert session.turn_of() == "player"

    session.play_turn("wait")  # names no foes: the brute is still up, so the fight goes on
    assert session._state.fight is not None
