"""Voyages by the day, stores, crew skill and morale for d20_dr (D-123, issue #485)."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest

from aigm.dice import Dice
from aigm.ruleset import Action, IntentError
from aigm.rulesets.d20_dr import D20DR, voyage, with_rules_pack
from aigm.rulesets.d20_dr.sheet import DAY

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "d20_dr-sample"


class Script(Dice):
    def __init__(self, *values: int) -> None:
        super().__init__(0)
        self.values = list(values)

    def roll(self, count: int, sides: int, label: str = "") -> tuple[int, ...]:
        if self.values:
            out = tuple(self.values.pop(0) for _ in range(count))
            assert all(1 <= v <= sides for v in out), (label, out)
            return out
        return super().roll(count, sides, label)


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _state(rs: D20DR, **ship: object) -> dict:
    ann = {"kind": "character", **rs.new_character({"name": "Ann"}), "own_ship": "gull"}
    return {
        "entities": {
            "ann": ann,
            "sea": {"kind": "place", "name": "The sea", "scale": "region"},
            "rot": {"kind": "place", "name": "Port Rot", "scale": "location", "inside": "sea"},
            "isle": {"kind": "place", "name": "Far Isle", "scale": "location", "inside": "sea"},
            "gull": {
                "kind": "place",
                "name": "The Gull",
                "scale": "area",
                "inside": "isle",
                "ship": {"type": "cog", **ship},
            },
            "hold": {"kind": "place", "name": "The hold", "scale": "area", "inside": "gull"},
        },
        "party": ["ann"],
        "scene": {"location": "gull", "present": ["ann"]},
        "clock": 0,
    }


def _apply(state: dict, result) -> dict:
    out = copy.deepcopy(state)
    for d in result.deltas:
        if d.target == "@clock":
            out["clock"] += d.value
        elif d.op == "set" and "." not in d.path:
            out["entities"][d.target][d.path] = d.value
    return out


def _do(rs, state, kind, dice=None, **params):
    return rs.resolve(Action(kind, "ann", params), state, dice or Script(2))


def test_a_voyage_runs_a_day_at_a_time_and_arrives(rs):
    state = _state(rs, food=5, water=5, rum=5)
    day = _do(rs, state, "sail", to="Port Rot", hexes=5, heading="south")
    assert (
        day.success
        and "The Gull sails 3 hex(es) south toward Port Rot; 2 hex(es) to go."
        in (day.details["notes"])
    )
    for delta in day.deltas:
        if delta.target != "@clock":
            assert rs.validate_delta(delta, state), delta
    state = _apply(state, day)
    assert state["clock"] == DAY and state["entities"]["gull"]["ship"]["food"] == 4
    assert state["entities"]["gull"]["ship"]["voyage"]["done"] == 3
    assert state["entities"]["gull"]["inside"] == "sea"  # out of Far Isle's harbour
    last = _do(rs, state, "sail", to="Port Rot")
    assert "The Gull reaches Port Rot." in last.details["notes"]
    after = _apply(state, last)["entities"]["gull"]
    assert after["ship"]["voyage"] is None and after["inside"] == "rot"


def test_slow_headings_cost_a_hex_a_day(rs):
    state = _state(rs, food=5, water=5, rum=5)
    day = _do(rs, state, "sail", to="Far Isle", hexes=9, heading="east")
    assert any("sails 2 hex(es) east" in n for n in day.details["notes"])


def test_a_voyage_needs_a_destination_length_and_heading(rs):
    state = _state(rs)
    with pytest.raises(IntentError, match="bound"):
        _do(rs, state, "sail")
    with pytest.raises(IntentError, match="hexes"):
        _do(rs, state, "sail", to="Port Rot", heading="south")
    with pytest.raises(IntentError, match="heading"):
        _do(rs, state, "sail", to="Port Rot", hexes=3, heading="up")
    with pytest.raises(IntentError, match="no known place"):
        _do(rs, state, "sail", to="Atlantis", hexes=3, heading="south")
    with pytest.raises(IntentError, match="no known place"):
        _do(rs, state, "sail", to="hold", hexes=3, heading="south")
    state["entities"]["dock"] = {"kind": "place", "name": "The dock", "scale": "area"}
    with pytest.raises(IntentError, match="no known place"):
        _do(rs, state, "sail", to="The dock", hexes=3, heading="south")


def test_the_encounter_die_tells_the_gm(rs):
    state = _state(rs, food=5, water=5, rum=5)
    met = _do(rs, state, "sail", Script(1), to="Port Rot", hexes=9, heading="south")
    assert "Something is met at sea today: the GM brings it in (D-119)." in met.details["notes"]


def test_stores_run_out_and_lower_crew_skill(rs):
    state = _state(rs, food=1, water=5, rum=1)
    day = _do(rs, state, "sail", to="Port Rot", hexes=9, heading="south")
    assert "The food has run out." in day.details["notes"]
    block = rs.pack.ships["cog"]
    held = {**_apply(state, day)["entities"]["gull"]["ship"]}
    from aigm.rulesets.d20_dr import ships

    whole = ships.block({"ship": held}, rs.pack.ships)
    skill, why = voyage.skill_now(rs.pack.sea, whole)
    assert skill == block.skill - 6 and why == ["out of food -1", "out of rum -5"]


def test_a_battered_short_handed_crew_is_less_skilled(rs):
    whole = {"skill": 1, "hp": 10, "max_hp": 40, "crew": 2, "crew_min": 6}
    skill, why = voyage.skill_now(rs.pack.sea, whole)
    assert skill == 1 - 5 - 2 and why == ["hull at 25% or less -5", "short-handed -2"]
    whole["hp"] = 20
    assert voyage.skill_now(rs.pack.sea, whole)[0] == 1 - 2 - 2


def test_crew_morale_holds_or_breaks(rs):
    state = _state(rs)
    held = _do(rs, state, "crew_morale", Script(1, 2))  # 3 + skill 1 = 4
    assert held.success and "they hold." in held.details["notes"][0]
    broke = _do(rs, state, "crew_morale", Script(1, 1))
    assert not broke.success and "surrender or mutiny" in broke.details["notes"][0]
    state = _apply(state, broke)
    assert state["entities"]["gull"]["ship"]["broken"] is True
    for delta in broke.deltas:
        assert rs.validate_delta(delta, _state(rs)), delta
    assert not _do(rs, state, "sail", to="Port Rot", hexes=3, heading="south").success
    mended = _do(rs, state, "crew_morale", Script(6, 6))
    assert _apply(state, mended)["entities"]["gull"]["ship"]["broken"] is False
    assert _do(rs, _state(rs), "crew_morale", Script(6, 6)).deltas == []


def test_stores_are_taken_on_in_port(rs):
    state = _state(rs)
    got = _do(rs, state, "provision", food=10, rum=3)
    after = _apply(state, got)["entities"]["gull"]["ship"]
    assert after["food"] == 10 and after["rum"] == 3 and "water" not in after
    for delta in got.deltas:
        assert rs.validate_delta(delta, state), delta
    state["entities"]["gull"]["ship"]["voyage"] = {
        "to": "rot",
        "hexes": 4,
        "done": 1,
        "heading": "south",
    }
    assert not _do(rs, state, "provision", food=1).success
    at_sea = _state(rs)
    at_sea["entities"]["gull"]["inside"] = "sea"
    assert not _do(rs, at_sea, "provision", food=1).success
    with pytest.raises(IntentError, match="days"):
        _do(rs, _state(rs), "provision")
