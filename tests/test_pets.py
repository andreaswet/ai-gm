"""A pet is a companion, never a thing in the bag (D-243, issue #940)."""

from __future__ import annotations

import shutil
from pathlib import Path

from aigm.session import CampaignSession, fake_providers

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "d20_dr-sample"
CAT = "three-legged cat"


def _game(tmp_path: Path, seed: int = 3) -> CampaignSession:
    shutil.copytree(SAMPLE, tmp_path / "rules" / SAMPLE.name, dirs_exist_ok=True)
    return CampaignSession.create(
        tmp_path / f"{seed}.sqlite3",
        "d20_dr",
        "Ann",
        seed,
        providers_factory=fake_providers,
        rules_pack=SAMPLE.name,
        data_dir=tmp_path,
        build=True,
    )


def test_a_starting_pet_stands_beside_its_owner(tmp_path: Path) -> None:
    for seed in range(30):
        game = _game(tmp_path, seed)
        game.create_step("player", "roll_rest")
        kit = game._state.entities["player"].attrs["creation"]["draft"]["kit"]["items"]
        if CAT in kit:
            break
    else:
        raise AssertionError("no seed gave the cat")
    game.create_step("player", "finish")
    game = CampaignSession.open(
        tmp_path / f"{seed}.sqlite3", providers_factory=fake_providers, data_dir=tmp_path
    )
    hero, cat = (game._state.entities[e].attrs for e in ("player", f"{CAT}-1".replace(" ", "-")))
    assert CAT not in hero["items"]
    assert cat["companion"] is True and cat["pet_of"] == "player"
    assert cat["label"] == f"{hero['name']}'s {CAT}" and "name" not in cat
    assert game._state.scene.present == ["player", "three-legged-cat-1"]


def test_a_pet_in_an_older_bag_comes_out_at_the_next_turn(tmp_path: Path) -> None:
    game = _game(tmp_path)
    game.create_step("player", "roll_rest")
    game.create_step("player", "finish")
    before = list(game._state.scene.present)
    game._state.entities["player"].attrs["items"] = {CAT: 2, "rope": 1}
    game.play_turn("I look around.")
    assert game._state.entities["player"].attrs["items"] == {"rope": 1}
    assert len(game._state.scene.present) == len(before) + 2
    game.play_turn("I look around.")
    assert len(game._state.scene.present) == len(before) + 2
