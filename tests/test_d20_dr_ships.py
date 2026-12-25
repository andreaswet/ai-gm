"""Ships as places for the d20_dr ruleset (D-123, issue #483)."""

from __future__ import annotations

import shutil
from dataclasses import replace
from pathlib import Path

import pytest

from aigm.dice import Dice
from aigm.ruleset import Action, RulesPackError, StateDelta
from aigm.rulesets.d20_dr import D20DR, ships, with_rules_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "d20_dr-sample"


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _state(rs: D20DR, ship: dict | None = None, location: str = "hold") -> dict:
    pcs = {
        pc: {"kind": "character", **rs.new_character({"name": pc.title()})} for pc in ("ann", "bo")
    }
    return {
        "entities": {
            **pcs,
            "sea": {"kind": "place", "name": "The sea", "scale": "region"},
            "gull": {
                "kind": "place",
                "name": "The Gull",
                "scale": "area",
                "inside": "sea",
                **({"ship": ship} if ship is not None else {}),
            },
            "hold": {"kind": "place", "name": "Hold", "scale": "area", "inside": "gull"},
        },
        "party": ["ann", "bo"],
        "scene": {"location": location, "present": ["ann", "bo"]},
    }


def test_the_pack_reads_ship_types(rs):
    cog = rs.pack.ships["cog"]
    assert (cog.hp, cog.armor, cog.speed, cog.crew_max, cog.cargo) == (40, 1, 3, 20, 8)
    assert str(cog.broadsides) == "2d6" and rs.pack.ships["skiff"].broadsides is None


def test_the_play_page_draws_a_ship_by_its_kind(rs):
    skiff = rs.pack.ships["skiff"]
    assert ships.look(skiff) == "small" and ships.look(rs.pack.ships["cog"]) == "large"
    assert ships.look(replace(skiff, traits=frozenset({"monster"}))) == "beast"
    assert ships.look(replace(skiff, speed=0)) == "fort"


def test_a_bad_ship_type_is_refused(tmp_path):
    folder = tmp_path / "pack"
    shutil.copytree(SAMPLE, folder)
    manifest = folder / "rules.toml"
    manifest.write_text(manifest.read_text().replace("crew_min = 6", "crew_min = 60"))
    with pytest.raises(RulesPackError, match="crew_min"):
        with_rules_pack(folder)


def test_a_block_takes_its_numbers_from_the_type(rs):
    block = ships.block({"ship": {"type": "cog", "hp": 30}}, rs.pack.ships)
    assert block["hp"] == 30 and block["max_hp"] == 40 and block["broadsides"] == "2d6"
    assert ships.block({"ship": {"type": "nope"}}, rs.pack.ships) is None
    assert ships.block({}, rs.pack.ships) is None


def test_a_model_may_name_only_the_type(rs):
    state = _state(rs)
    ok = rs.validate_delta
    assert ok(StateDelta("create", "gull", "ship", {"type": "cog"}), state)
    assert ok(StateDelta("create", "gull", "ship.type", "cog"), state)
    assert not ok(StateDelta("create", "gull", "ship", {"type": "galleon"}), state)
    assert not ok(StateDelta("create", "gull", "ship", {"type": "cog", "hp": 99}), state)
    assert not ok(StateDelta("create", "gull", "ship.hp", 99), state)
    assert not ok(StateDelta("create", "ann", "ship", {"type": "cog"}), state)
    assert not ok(StateDelta("remove", "gull", "ship", None), state)


def test_set_changes_are_checked_against_the_whole_ship(rs):
    state = _state(rs, {"type": "cog"})
    ok = rs.validate_delta
    assert ok(StateDelta("set", "gull", "ship.hp", 10), state)
    assert not ok(StateDelta("set", "gull", "ship.hp", 41), state)
    assert not ok(StateDelta("set", "gull", "ship.hp", -1), state)
    assert not ok(StateDelta("set", "gull", "ship.armor", 2), state)  # above the hull's tier
    assert ok(StateDelta("set", "gull", "ship.misfired", ["broadsides"]), state)
    assert not ok(StateDelta("set", "gull", "ship.misfired", ["sails"]), state)
    assert not ok(StateDelta("set", "gull", "ship.crew", 21), state)
    assert not ok(StateDelta("set", "gull", "ship.colour", "red"), state)
    assert ok(StateDelta("set", "gull", "ship", ships.new_block(rs.pack.ships["cog"])), state)
    bad = {**ships.new_block(rs.pack.ships["cog"]), "cargo": 9}
    assert not ok(StateDelta("set", "gull", "ship", bad), state)
    roomy = {**bad, "cargo_max": 9}  # the type sets the size of the hold (D-264)
    assert not ok(StateDelta("set", "gull", "ship", roomy), state)
    held = {"type": "cog", "cargo": 2, "hold": {"sugar": 2}}
    assert ok(StateDelta("set", "gull", "ship", held), state)
    assert not ok(StateDelta("set", "gull", "ship", {**held, "cargo": 1}), state)


def test_taking_command_makes_it_the_party_ship(rs):
    state = _state(rs, {"type": "skiff"})
    result = rs.resolve(Action("take_command", "bo", {}), state, Dice(1))
    assert result.success
    assert StateDelta("set", "ann", "own_ship", "gull") in result.deltas
    assert StateDelta("set", "bo", "captain", True) in result.deltas
    assert StateDelta("set", "ann", "captain", False) in result.deltas
    for delta in result.deltas:
        assert rs.validate_delta(delta, state)


def test_no_command_off_a_ship_or_mid_fight(rs):
    assert not rs.resolve(Action("take_command", "bo", {}), _state(rs), Dice(1)).success
    state = _state(rs, {"type": "skiff"}, location="sea")
    assert not rs.resolve(Action("take_command", "bo", {}), state, Dice(1)).success
    state = {**_state(rs, {"type": "skiff"}), "fight": {"round": 1}}
    assert not rs.resolve(Action("take_command", "bo", {}), state, Dice(1)).success


def test_own_ship_must_be_a_ship_and_is_code_only(rs):
    state = _state(rs, {"type": "skiff"})
    assert rs.validate_delta(StateDelta("set", "ann", "own_ship", "gull"), state)
    assert not rs.validate_delta(StateDelta("set", "ann", "own_ship", "hold"), state)
    assert not rs.validate_delta(StateDelta("create", "ann", "own_ship", "gull"), state)
    assert not rs.validate_delta(StateDelta("create", "ann", "captain", True), state)


@pytest.mark.parametrize("bad", [[], {}, None, 3])
def test_a_type_that_is_not_text_is_refused_not_raised(rs, bad):
    state = _state(rs)
    assert not rs.validate_delta(StateDelta("create", "gull", "ship", {"type": bad}), state)
    assert not rs.validate_delta(StateDelta("create", "gull", "ship.type", bad), state)
    assert not rs.validate_delta(StateDelta("set", "gull", "ship", {"type": bad}), state)
    assert ships.block({"ship": {"type": bad}}, rs.pack.ships) is None
