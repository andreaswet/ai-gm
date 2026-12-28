"""The parts of ``tests/test_refused_fight.py`` that play with the d20_dr rules."""

from __future__ import annotations

import shutil
from pathlib import Path

from test_refused_fight import SAMPLE, _providers

from aigm.session import CampaignSession


def test_an_upkeep_result_does_not_turn_a_refusal_into_an_action(tmp_path: Path) -> None:
    """Upkeep that reports something (a dawn, a death roll) on a refused turn must not
    count as the action: the foes don't take a round and the fight doesn't end."""
    from aigm.ruleset import Resolution

    sample = SAMPLE.parent / "d20_dr-sample"
    data = tmp_path / "data"
    shutil.copytree(sample, data / "rules" / sample.name)
    session = CampaignSession.create(
        tmp_path / "c.sqlite3",
        "d20_dr",
        "Wren",
        4,
        providers_factory=_providers,
        rules_pack=sample.name,
        data_dir=data,
        build=True,
    )
    session.create_step("player", "roll_rest")
    session.create_step("player", "finish")
    session.play_turn("look")
    session.play_turn("fight")
    before = session._state.fight
    assert before is not None
    session.ruleset.upkeep = lambda state, dice: Resolution(True, "", [], {"notes": ["Dawn."]})

    assert session.play_turn("bad").intent_error
    assert session._state.fight == before
