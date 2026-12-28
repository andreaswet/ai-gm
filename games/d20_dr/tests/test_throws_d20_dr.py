"""Whole fights where the player throws every die of their heroes (D-412)."""

from pathlib import Path

import pytest
from play_both import START, new_campaign, play_both

LINES = [START, '{"kind": "test", "params": {"ability": "agility"}}', "I look around"]


@pytest.mark.parametrize("seed", (101, 104, 107))
def test_a_thrown_fight_is_the_same_fight(tmp_path: Path, seed: int) -> None:
    labels = play_both(
        lambda f, s: new_campaign(f, "d20_dr", "d20_dr-sample", s), tmp_path, seed, LINES
    )
    assert not [label for label in labels if label.startswith(("Orc", "Wolf "))]
    assert set(labels) & {"Wren defence", "initiative"}
