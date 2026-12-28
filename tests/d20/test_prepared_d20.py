"""The parts of ``tests/test_prepared.py`` that play with the d20 rules."""

from __future__ import annotations

import shutil
from pathlib import Path

from test_prepared import SAMPLE, _goal_pack

from aigm.pipeline.items import carried
from aigm.session import CampaignSession, fake_providers


def test_finishing_a_character_keeps_only_the_settings_pieces(tmp_path: Path) -> None:
    # The finished sheet replaces the provisional one; only the pieces the setting gave
    # are carried over, not the rules pack's default items (D-127).
    _goal_pack(tmp_path)
    rules = tmp_path / "data" / "rules" / "sample"
    shutil.copytree(SAMPLE.parents[1] / "rules" / "sample", rules)
    game = CampaignSession.create(
        tmp_path / "c.sqlite3",
        "d20",
        "Ash",
        3,
        providers_factory=fake_providers,
        rules_pack="sample",
        setting_id="brackenreach",
        data_dir=tmp_path / "data",
        build=True,
    )
    provisional = game._state.entities["player"].attrs
    assert carried(provisional) == {"crown piece": 1}
    provisional["items"]["Rope"] = 1  # as a pack's default item would be
    game.create_step("player", "roll_rest")
    game.create_step("player", "finish")
    items = carried(game._state.entities["player"].attrs)
    assert items["crown piece"] == 1 and "Rope" not in items
