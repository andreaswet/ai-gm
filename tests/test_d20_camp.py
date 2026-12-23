"""Making camp, tents and inn beds (issue #374)."""

from __future__ import annotations

from test_d20_recovery import RULES, _replayed, _rest, _state
from test_foe_morale import Scripted

from aigm.dice import Dice
from aigm.ruleset import Action
from aigm.rulesets.d20 import camp

SAFE = {"safe": True, "safety_reason": "nothing hunts here"}


def _sleep(state: dict, who: str, where: str, interval: dict, dice: Dice) -> str | None:
    return camp.sleep(RULES, who, state, where, interval, dice, [])


def _wild(**pc: object) -> dict:
    state = _state(**pc).to_json()
    state["party"] = ["pc", "ash"]
    return state


def test_a_wild_rest_needs_a_camp_roll_with_a_bane_without_bedding() -> None:
    slip: list = []
    why = camp.sleep(RULES, "pc", _wild(), "wild", {"start": 0}, Scripted(3, 3), slip)
    assert why is None and ["Bane", "no Bedroll"] in slip
    assert _sleep(_wild(items={"Bedroll": 1}), "pc", "wild", {"start": 0}, Scripted(20))
    assert _sleep(_wild(), "pc", "roof", {"start": 0}, Scripted(20)) is None


def test_a_pitched_tent_shelters_its_sleepers_and_a_failed_one_shelters_none() -> None:
    state = _wild(items={"Lean-to": 1, "Bedroll": 1})
    shared: dict = {"start": 0}
    assert _sleep(state, "pc", "wild", shared, Scripted(5, 5)) is None  # a boon: two dice
    assert shared["tent"]["room"] == 1
    assert _sleep(state, "ash", "wild", shared, Scripted(20, 20)) is None  # no roll needed
    assert shared["tent"]["room"] == 0
    failed: dict = {"start": 0}
    assert _sleep(state, "pc", "wild", failed, Scripted(20, 20))
    assert _sleep(state, "ash", "wild", failed, Scripted(3, 3)) is None  # rolls for themselves


def test_a_bunk_room_snores_once_a_shift_for_everyone() -> None:
    state = _wild(lodging={"day": 0, "snore": 4})
    shared: dict = {"start": 0}
    assert "snoring" in str(_sleep(state, "pc", "roof", shared, Scripted(1)))
    assert "snoring" in str(_sleep(state, "ash", "roof", shared, Scripted(4)))  # same die
    assert _sleep(state, "pc", "roof", {"start": 0}, Scripted(2)) is None
    private = _wild(lodging={"day": 0, "snore": 0})
    assert _sleep(private, "pc", "roof", {"start": 0}, Scripted(1)) is None


def test_buying_a_bed_records_the_lodging() -> None:
    state = _wild(coins={"crown": 1})
    state["entities"]["ash"]["kind"] = "character"
    buy = Action("buy", "pc", {"item": "Bunk room", "trader": "ash"})
    result = RULES.resolve(buy, state, Dice(1))
    assert any(d.path == camp.LODGING and d.value == {"day": 0, "snore": 4} for d in result.deltas)


def test_a_failed_camp_gives_no_shift_rest_and_replays() -> None:
    failed = _replayed(_state(hp=2), 1, action=_rest("shift", where="wild", **SAFE))
    assert "finds no good place to sleep" in failed.event.resolution.summary
    assert failed.event.resolution.details["setback"] in (1, 2)  # a mission's threat (D-187)
    # No rest, and the failed roll cost a stretch (D-197).
    assert failed.state.entities["pc"].attrs["hp"] == 2 and failed.state.clock == 90
    slept = _replayed(_state(hp=2), 2, action=_rest("shift", where="wild", **SAFE))
    sheet = slept.state.entities["pc"].attrs
    assert sheet["hp"] == sheet["max_hp"]


def test_a_wild_camp_rolls_once_for_an_encounter_for_everyone() -> None:
    rest = _rest("shift", where="wild", **SAFE)
    met = RULES.resolve(rest, _state(hp=2).to_json(), Scripted(1, 2, 2))
    assert met.details["encounter"] is True and "A random encounter at the camp" in met.summary
    assert met.details["rest_interval"]["encounter"] is True
    shared = {**met.details["rest_interval"]}
    ash = Action("rest", "ash", {**rest.params})
    again = RULES._rest(ash, _state().to_json(), Scripted(2, 2), interval=shared)
    assert (
        "encounter" not in again.summary
        and ["Encounter die", "2 on d6"] not in again.details["slip"]
    )
    roof = RULES.resolve(_rest("shift", where="roof", **SAFE), _state().to_json(), Scripted(1))
    assert "encounter" not in roof.details
