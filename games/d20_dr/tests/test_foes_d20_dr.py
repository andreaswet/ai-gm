"""Who counts as an enemy on the screens."""

from pathlib import Path

from play_both import FOES, START, new_campaign


def test_those_fighting_the_party_are_its_foes(tmp_path: Path) -> None:
    session = new_campaign(tmp_path, "d20_dr", "d20_dr-sample", 101)
    session.play_turn(START)
    assert session.in_fight()
    assert {being.id for being in session.scene_snapshot().present if being.foe} == set(FOES)
