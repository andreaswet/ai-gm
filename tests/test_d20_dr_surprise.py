"""Attacks on foes who haven't noticed the hero in the d20_dr ruleset (D-357, issue #1164)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from aigm.dice import Dice
from aigm.ruleset import Action, Foe, Resolution, RulesPackError
from aigm.rulesets.d20_dr import D20DR, with_rules_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "d20_dr-sample"
TRICK = '\n[features."quiet knife"]\nsurprise = { dr = -2, damage = "d2" }\n'


def _pack(tmp_path: Path, text: str = TRICK) -> D20DR:
    shutil.copytree(SAMPLE, tmp_path / "p")
    toml = tmp_path / "p" / "rules.toml"
    toml.write_text(toml.read_text() + text)
    return with_rules_pack(tmp_path / "p")


def _state(rs: D20DR, *known: str) -> dict:
    hero = {**rs.new_character({"name": "Hero"}), "weapon": "Club", "features": list(known)}
    foe = {"kind": "character", "name": "Brute", "hp": 20, "max_hp": 20, "armor": 0}
    people = {"pc": {"kind": "character", **hero}, "foe": foe}
    return {"entities": people, "turn": 1, "scene": {"present": ["pc", "foe"]}}


def _strike(rs: D20DR, state: dict, seed: int, *unseen: str) -> Resolution:
    return rs.resolve(Action("attack", "pc", {"target": "foe"}, surprise=unseen), state, Dice(seed))


def test_a_feature_eases_and_sharpens_a_surprise_attack(tmp_path):
    rs = _pack(tmp_path)
    state = _state(rs, "quiet knife")
    for seed in range(30):
        open_, unseen = _strike(rs, state, seed), _strike(rs, state, seed, "pc")
        assert unseen.details["test"]["dr"] == open_.details["test"]["dr"] - 2
        assert ["quiet knife", "DR -2"] in unseen.details["slip"]
        if open_.success and open_.details["test"]["d20"] != 20:
            more = unseen.player_attack.damage - open_.player_attack.damage
            assert more in (1, 2)


def test_without_the_feature_a_surprise_attack_is_plain(tmp_path):
    rs = _pack(tmp_path)
    state = _state(rs)
    assert _strike(rs, state, 4, "pc").details == _strike(rs, state, 4).details


def test_a_feature_for_one_weapon_needs_it_in_hand(tmp_path):
    rs = _pack(tmp_path, TRICK + 'weapons = ["Club"]\n')
    state = _state(rs, "quiet knife")
    assert ["quiet knife", "DR -2"] in _strike(rs, state, 4, "pc").details["slip"]
    state["entities"]["pc"]["weapon"] = "Spear"
    assert _strike(rs, state, 4, "pc").details == _strike(rs, state, 4).details


@pytest.mark.parametrize(("who", "first"), [("pc", "pcs"), ("foe", "foes")])
def test_whoever_strikes_unseen_goes_first(tmp_path, who, first):
    rs = _pack(tmp_path)
    for seed in range(12):
        action = Action("freeform", "pc", foes=(Foe("foe"),), surprise=(who,))
        begun = rs.resolve_attacks(action, Resolution(True, ""), _state(rs), Dice(seed), "before")
        fights = [d.value for d in begun.deltas if d.target == "@fight" and d.value]
        assert fights[0]["first"] == first
        assert fights[0].get("unseen", []) == (["pc"] if who == "pc" else [])


def test_the_edge_lasts_for_the_first_round_only(tmp_path):
    rs = _pack(tmp_path)
    state = _state(rs, "quiet knife")
    state["fight"] = {"first": "pcs", "round": 1, "foes": ["foe"], "unseen": ["pc"]}
    first = _strike(rs, state, 3).details["test"]["dr"]
    state["fight"]["round"] = 2
    assert _strike(rs, state, 3).details["test"]["dr"] == first + 2


def test_every_attack_of_the_turn_keeps_the_edge(tmp_path):
    rs = _pack(tmp_path)
    state = _state(rs, "quiet knife")
    state["entities"]["pc"]["conditions"] = ["frantic"]  # two attacks a turn
    done = [r for seed in range(12) if (r := _strike(rs, state, seed, "pc")).details["more"]]
    assert done
    for r in done:
        assert f"vs DR {r.details['test']['dr']}," in r.details["more"][0]


def test_a_surprise_needs_a_whole_number(tmp_path):
    with pytest.raises((RulesPackError, ValueError), match="surprise"):
        _pack(tmp_path, TRICK.replace("-2", '"easy"'))
