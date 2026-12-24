"""Foes treat their wounds and drop attacks that don't work (D-283, #1010)."""

from __future__ import annotations

import pytest
from test_d20_dr_ground import SAMPLE
from test_d20_dr_targets import _struck, _two

from aigm.dice import Dice
from aigm.ruleset import Foe
from aigm.rulesets.d20_dr import D20DR, targets, with_rules_pack
from aigm.rulesets.d20_dr.gear import FoeAttack
from aigm.rulesets.d20_dr.sheet import Changes

BITE = {"name": "Bite", "damage": "d4"}
CLAW = {"name": "Claw", "damage": "d4"}


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


@pytest.mark.parametrize("board", [True, False], ids=["board", "no board"])
def test_a_badly_wounded_foe_uses_its_healing_once(rs, board):
    state = _two(rs, board)
    foe = state["entities"]["foe"]
    foe |= {"hp": 3, "max_hp": 12, "items": {"Bandages": 1}}
    struck, told = _struck(rs, state)
    assert struck == [] and any("instead of attacking" in n for n in told.details["notes"])
    changed = {d.path: d.value for d in told.deltas if d.target == "foe"}
    assert changed["hp"] > 3 and any(p.startswith("items") for p in changed)
    foe["items"] = {}
    assert _struck(rs, state)[0] == ["Hero"]
    foe |= {"hp": 5, "items": {"Bandages": 1}}  # hurt, but not badly
    assert _struck(rs, state)[0] == ["Hero"]


def test_an_attack_that_did_nothing_twice_gives_way_to_another(rs):
    bite, claw = (FoeAttack(row["name"], rs.pack.treatment.heal) for row in (BITE, CLAW))
    fight = targets.tried({}, [("foe", "Bite", False)])
    assert targets.worth_trying(fight, "foe", [bite, claw]) == [bite, claw]
    fight = targets.tried(fight, [("foe", "Bite", False)])
    assert targets.worth_trying(fight, "foe", [bite, claw]) == [claw]
    assert targets.worth_trying(fight, "foe", [bite]) == [bite]  # it has nothing else in reach
    fight = targets.tried(fight, [("foe", "Bite", True)])
    assert targets.worth_trying(fight, "foe", [bite, claw]) == [bite, claw]


def test_the_fight_keeps_what_each_attack_did(rs):
    state = _two(rs, False)
    state["entities"]["foe"]["attacks"] = [BITE, CLAW]
    state["fight"]["dull"] = {"foe": {"Bite": 2}}
    for seed in range(8):
        _, told = _struck(rs, state, seed=seed)
        (kept,) = [d.value["dull"]["foe"] for d in told.deltas if d.target == "@fight"]
        hit = any(row["damage"] for row in told.details["attacks"])
        assert kept == {"Bite": 2, "Claw": 0 if hit else 1}


def test_a_hit_that_was_shrugged_off_did_nothing(rs):
    sting = {"name": "Sting", "damage": "d1-1"}
    venom = {"ability": "toughness", "condition": "stunned", "rounds": "d6"}
    state = _two(rs, False)
    foe = state["entities"]["foe"]
    for dr, dull in ((-20, 1), (40, 0)):  # always shrugged off, and never
        foe["attacks"] = [{**sting, "on_hit": {**venom, "dr": dr}}, CLAW]
        state["fight"]["dull"] = {"foe": {"Claw": 2}}
        hits = 0
        for seed in range(20):
            _, told = _struck(rs, state, seed=seed)
            (kept,) = [d.value["dull"]["foe"] for d in told.deltas if d.target == "@fight"]
            (row,) = told.details["attacks"]
            hits += row["hit"]
            assert row["damage"] == 0 and kept["Sting"] == (dull if row["hit"] else 1)
        assert hits


def test_some_people_carry_healing_and_no_beast_does(rs):
    def carried(kind: str | None, seed: int, creature: str | None = None) -> bool:
        state = _two(rs, False)
        state["entities"]["foe"] = {"kind": "character", "label": "somebody"}
        changes = Changes(state)
        rs._first_fight(changes, Foe("foe", "normal", kind=kind, creature=creature), Dice(seed))
        return "bandages" in (changes["foe"].get("items") or {})

    for kind in ("freebooter", None):  # with a sheet in the pack, and without
        people = [carried(kind, seed) for seed in range(60)]
        assert 5 < sum(people) < 28 and people == [carried(kind, s) for s in range(60)]
    assert not any(carried(None, s, "animal") for s in range(60))
    assert not any(carried(kind, s) for kind in ("sea-beast", "bone-walker") for s in range(60))
