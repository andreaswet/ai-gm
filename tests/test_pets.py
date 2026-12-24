"""A pet is a companion, never a thing in the bag (D-243, issue #940)."""

from __future__ import annotations

import shutil
from pathlib import Path

from aigm.core import GameState
from aigm.core.delta import apply_deltas
from aigm.dice import Dice
from aigm.ruleset import Action
from aigm.rulesets.d20_dr import with_rules_pack
from aigm.rulesets.d20_dr.casting import SUMMONED
from aigm.rulesets.d20_dr.growth import GROWN, MOST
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


def _party(*animals: tuple[str, dict]) -> dict:
    rs = with_rules_pack(SAMPLE)
    beasts = {
        eid: {"kind": "character", "label": eid, "creature": "animal", "companion": True, **more}
        for eid, more in animals
    }
    ann = {"kind": "character", **rs.new_character({"name": "Ann"})}
    return {
        "entities": {"ann": ann, **beasts},
        "party": ["ann"],
        "scene": {"location": "deck", "present": ["ann", *(e for e in beasts if e != "far")]},
        "clock": 0,
    }


def _better(state: dict, seed: int = 4) -> tuple[dict, list]:
    rs = with_rules_pack(SAMPLE)
    params = {"milestone": rs.pack.levels.milestones[0], "reason": "they won"}
    done = rs.resolve(Action("level_up", "ann", params), state, Dice(seed))
    return apply_deltas(GameState.from_json(state), done.deltas).to_json(), done.details["slip"]


def test_an_animal_companion_grows_with_the_party_up_to_a_ceiling() -> None:
    state, tops = _party(("cat", {})), []
    for seed in range(MOST + 2):
        state, slip = _better(state, seed)
        tops.append(state["entities"]["cat"]["max_hp"])
        assert any(row[0] == "cat" for row in slip) is (seed < MOST)
    assert tops[:MOST] == sorted(set(tops[:MOST])) and tops[MOST - 1] == tops[-1]
    assert "attacks" in state["entities"]["cat"]  # it hits harder by now


def test_an_animals_first_numbers_come_without_a_persons_things() -> None:
    for seed in range(30):
        state, _ = _better(_party(("cat", {}), ("owl", {"creature": None, "pet_of": "ann"})), seed)
        for eid in ("cat", "owl"):
            beast = state["entities"][eid]
            assert beast["creature"] == "animal" and beast["hp"] >= 1
            assert not beast.get("items") and not beast.get("coins")


def test_only_a_living_animal_that_is_here_grows() -> None:
    state = _party(
        ("mate", {"creature": "humanoid"}),
        ("ghoul", {"creature": "monster"}),
        ("shade", {SUMMONED: {"by": "ann", "until": 9}}),
        ("stray", {"companion": False}),
        ("lost", {"dead": True}),
        ("far", {}),
    )
    assert [row[0] for row in _better(state)[1]] == ["Ann"]


def test_a_second_growth_puts_its_attack_up_one_die() -> None:
    venom = {"condition": "poisoned"}
    bite = [{"name": "Bite", "damage": "d6+1", "on_hit": venom}, {"name": "Glare"}]
    state = _party(("dog", {"hp": 5, "max_hp": 5, "attacks": bite, GROWN: 1}))
    state, slip = _better(state)
    assert state["entities"]["dog"]["attacks"] == [{**bite[0], "damage": "d8+1"}, bite[1]]
    assert slip[-1][1].endswith("hits harder")
