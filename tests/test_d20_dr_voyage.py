"""Voyages, stores, crew skill and morale, repairs, upgrades and plunder (D-123, #485)."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest

from aigm.dice import Dice
from aigm.ruleset import Action, IntentError
from aigm.rulesets.d20_dr import D20DR, hold, ships, voyage, with_rules_pack, yard
from aigm.rulesets.d20_dr.sheet import DAY

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "d20_dr-sample"


PURSE = 50_000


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
    ann["coins"] = {"silver": PURSE}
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


def test_who_is_ashore_comes_aboard_when_the_ship_sails(rs):
    state = _state(rs, crew=9, ashore=3)
    after = _apply(state, _do(rs, state, "sail", to="Port Rot", hexes=5, heading="south"))
    assert (after["entities"]["gull"]["ship"]["ashore"], _ship(after)["crew"]) == (0, 9)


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


@pytest.mark.parametrize("to, dry", [("Port Rot", None), ("The sea", {"water": 2})])
def test_only_a_harbour_ends_the_thirst(rs, to, dry):
    state = _state(rs, food=5, water=0, rum=5, dry={"water": 1})
    after = _apply(state, _do(rs, state, "sail", to=to, hexes=1, heading="south"))
    assert after["entities"]["gull"]["ship"]["dry"] == dry


def test_stores_run_out_and_lower_crew_skill(rs):
    state = _state(rs, food=1, water=5, rum=1)
    day = _do(rs, state, "sail", to="Port Rot", hexes=9, heading="south")
    assert "The food has run out. The crew starts to die in 8 days." in day.details["notes"]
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


# --- repairs, careening, upgrades, cargo, plunder and spirits ---


def _ship(state: dict) -> dict:
    return state["entities"]["gull"]["ship"]


def _silver(state: dict) -> int:
    return state["entities"]["ann"]["coins"]["silver"]


def test_crew_repairs_reach_half_at_sea_and_whole_in_port(rs):
    state = _state(rs, hp=10)
    state["entities"]["gull"]["inside"] = "sea"
    done = _do(rs, state, "repair_ship", work="hull", by="crew", days=30)
    after = _apply(state, done)
    assert _ship(after)["hp"] == 20 and after["clock"] == 5 * DAY
    assert _silver(after) == PURSE - 10 * 25  # the work is paid for (D-292)
    assert any("at most 20 at sea" in n for n in done.details["notes"])
    with pytest.raises(IntentError, match="further at sea"):
        _do(rs, after, "repair_ship", work="hull", by="crew")
    with pytest.raises(IntentError, match="only in port"):
        _do(rs, after, "repair_ship", work="hull", by="shipwright")
    after["entities"]["gull"]["inside"] = "isle"
    yard_day = _apply(after, _do(rs, after, "repair_ship", work="hull", by="shipwright", days=9))
    assert _ship(yard_day)["hp"] == 40 and yard_day["clock"] == 7 * DAY
    assert _silver(yard_day) == _silver(after) - 20 * 50


def test_armor_and_careening_need_port_and_take_days(rs):
    state = _state(rs, armor=0, careened=0)
    done = _apply(state, _do(rs, state, "repair_ship", work="armor", by="shipwright"))
    assert _ship(done)["armor"] == 1 and done["clock"] == 7 * DAY
    with pytest.raises(IntentError, match="only a shipwright"):
        _do(rs, state, "repair_ship", work="armor", by="crew")
    clean = _apply(done, _do(rs, done, "repair_ship", work="careen", by="crew"))
    assert clean["clock"] == 11 * DAY and _ship(clean)["careened"] == 11 * DAY


def test_a_foul_hull_slows_the_ship_each_month_past_three(rs):
    sea = rs.pack.sea
    block = {"careened": 0}
    assert yard.fouled(sea.repair, block, 119 * DAY) == 0
    assert yard.fouled(sea.repair, block, 120 * DAY) == -1
    assert yard.fouled(sea.repair, block, 150 * DAY) == -2
    state = _state(rs, food=9, water=9, rum=9, careened=0)
    state["clock"] = 120 * DAY
    day = _do(rs, state, "sail", to="Port Rot", hexes=9, heading="south")
    assert any("sails 2 hex(es)" in n for n in day.details["notes"])


def test_spirits_sink_without_prizes_and_lift_with_them(rs):
    sea = rs.pack.sea
    state = _state(rs, prize_at=0, shared_at=0)
    state["clock"] = 30 * DAY
    block = {**_ship(state), "skill": 1, "hp": 40, "max_hp": 40, "crew": 20, "crew_min": 6}
    assert yard.spirits_now(sea.spirits, block, state["clock"]) == -7  # 4 weeks, 1 month
    assert voyage.skill_now(sea, block, state["clock"])[0] == -6
    leave = _apply(state, _do(rs, state, "crew_event", event="shore_leave"))
    assert _ship(leave)["spirits"] == 2
    prize = _apply(leave, _do(rs, leave, "crew_event", event="prize"))
    assert _ship(prize)["prize_at"] == 33 * DAY and _ship(prize)["spirits"] == 3  # capped
    state["entities"]["gull"]["inside"] = "sea"
    with pytest.raises(IntentError, match="in port"):
        _do(rs, state, "crew_event", event="shore_leave")


def test_dividing_the_plunder_pays_the_party_and_resets_spirits(rs):
    state = _state(rs, crew=8, prize_at=0, shared_at=0, spirits=2)
    state["entities"]["ann"]["captain"] = True
    state["clock"] = 40 * DAY
    done = _do(rs, state, "share_plunder", silver=1000, captain_shares=3)
    after = _apply(state, done)
    assert _silver(after) == PURSE - 1000 + 280  # 3 of 11 shares, and what is left over
    ship = _ship(after)
    assert ship["shared_at"] == ship["prize_at"] == 40 * DAY and ship["spirits"] == 0
    assert "90 silver to each of the 8 crew, 280 to the party" in done.details["notes"][-1]


def test_upgrades_change_the_ship_once_each_in_port(rs):
    state = _state(rs)
    big = _apply(state, _do(rs, state, "upgrade_ship", upgrade="big_guns"))
    assert _ship(big)["broadsides"] == "2d6+2" and _ship(big)["upgrades"] == ["big_guns"]
    assert _silver(big) == PURSE - 40 * 50
    with pytest.raises(IntentError, match="already has"):
        _do(rs, big, "upgrade_ship", upgrade="Heavier Cannon")  # by its name too
    schema = str(rs.action_schema())
    assert "big_guns: heavier cannon" in schema
    beak = _apply(big, _do(rs, big, "upgrade_ship", upgrade="beak"))
    plate = _apply(beak, _do(rs, beak, "upgrade_ship", upgrade="plating"))
    ship = _ship(plate)
    assert ship["ram"] == "2d8" and ship["armor_max"] == 2 and ship["speed"] == 2
    more = _apply(plate, _do(rs, plate, "upgrade_ship", upgrade="more_guns"))
    whole = {**rs.pack.ships["cog"].__dict__, **_ship(more)}
    assert yard.extra_attacks(rs.pack.sea.upgrades, whole, "broadsides") == 1
    state["entities"]["gull"]["inside"] = "sea"
    with pytest.raises(IntentError, match="only in port"):
        _do(rs, state, "upgrade_ship", upgrade="canvas")


def test_cargo_fills_slots_up_to_the_hold(rs):
    state = _state(rs)
    done = _apply(state, _do(rs, state, "stow_cargo", slots=5, what="sugar"))
    assert _ship(done)["cargo"] == 5
    with pytest.raises(IntentError, match="5 of 8"):
        _do(rs, done, "stow_cargo", slots=4)
    assert _ship(done)["hold"] == {"sugar": 5}
    out = _apply(done, _do(rs, done, "stow_cargo", slots=-5))
    assert _ship(out)["cargo"] == 0
    both = _apply(done, _do(rs, done, "stow_cargo", slots=2, what="rum"))
    with pytest.raises(IntentError, match="sugar 5, rum 2; say which"):
        _do(rs, both, "stow_cargo", slots=-1)
    with pytest.raises(IntentError, match="say which"):
        _do(rs, both, "stow_cargo", slots=-3, what="rum")
    less = _apply(both, _do(rs, both, "stow_cargo", slots=-2, what="Rum"))
    assert _ship(less)["hold"] == {"sugar": 5}


def test_a_hold_from_before_goods_had_names_still_counts(rs):
    state = _state(rs, cargo=3)
    block = ships.block(state["entities"]["gull"], rs.pack.ships)
    assert hold.facts(block) == (("Hold", "3 of 8 full · cargo 3"),)
    done = _apply(state, _do(rs, state, "stow_cargo", slots=2, what="rum"))
    assert _ship(done)["hold"] == {"cargo": 3, "rum": 2}


def test_specialists_join_and_leave_and_lift_morale(rs):
    state = _state(rs)
    joined = _apply(state, _do(rs, state, "crew_specialist", add="Shrewd Purser"))
    assert _ship(joined)["specialists"] == ["purser"]
    with pytest.raises(IntentError, match="already has"):
        _do(rs, joined, "crew_specialist", add="purser")
    test = _do(rs, joined, "crew_morale", Script(1, 1))  # 2 + skill 1 + 3 = 6: holds
    assert test.success and "specialists +3" in test.details["notes"][0]
    left = _apply(joined, _do(rs, joined, "crew_specialist", remove="purser"))
    assert _ship(left)["specialists"] == []
    assert not _do(rs, left, "crew_morale", Script(1, 1)).success


def test_the_maps_route_sets_the_voyage(rs):
    """A route worked out from the setting's map replaces the model's length (D-217)."""
    state = _state(rs, food=5, water=5, rum=5)
    route = {
        "to": "rot",
        "unit": "miles",
        "hex_size": 25.0,
        "water": {"hexes": 7, "length": 175.0, "heading": "north-west", "passes": []},
        "land": None,
    }
    action = Action("sail", "ann", {"to": "Port Rot", "hexes": 2, "heading": "south"}, route=route)
    day = rs.resolve(action, state, Script(2))
    assert any("north-west toward Port Rot; 4 hex(es) to go" in n for n in day.details["notes"])
