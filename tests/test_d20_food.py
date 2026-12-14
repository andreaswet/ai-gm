"""Food in the wild: hunting, fishing, gathering, cooking and slaughter (issue #375)."""

from __future__ import annotations

import pytest
from test_d20_journey import _state
from test_foe_morale import RS, Scripted

from aigm.core import CLOCK_TARGET
from aigm.dice import Dice
from aigm.ruleset import Action, IntentError
from aigm.rulesets.d20 import SHIFT, STRETCH


def _do(state: dict, dice: Dice, **params: object):
    return RS.resolve(Action("forage", "p", params), state, dice)


def _items(result) -> dict:
    return [d.value for d in result.deltas if d.target == "p" and d.path == "items"][-1]


def _time(result) -> int:
    return sum(d.value for d in result.deltas if d.target == CLOCK_TARGET)


def test_hunting_needs_a_ranged_weapon_or_a_trap() -> None:
    with pytest.raises(IntentError, match="ranged weapon or a trap"):
        _do(_state(), Dice(1), how="hunt")


def test_a_sling_hunt_tracks_then_kills_for_raw_meat() -> None:
    # Track (3), animal 3 hare, Slings kill (3), 2 rations.
    result = _do(_state(weapon="Sling"), Scripted(3, 3, 3, 2), how="hunt")
    assert result.success and _items(result) == {"Raw meat": 2}
    assert _time(result) == SHIFT


def test_a_snare_is_used_up_and_cannot_take_a_heron() -> None:
    caught = _do(_state(items={"Snare": 1}), Scripted(3, 1, 3, 1), how="hunt")
    assert _items(caught) == {"Raw meat": 1}
    heron = _do(_state(items={"Snare": 1}), Scripted(3, 2), how="hunt")
    assert not heron.success and "no trap can take it" in heron.summary
    kept = _do(_state(items={"Iron trap": 1}), Scripted(3, 1, 3, 1), how="hunt")
    assert _items(kept) == {"Iron trap": 1, "Raw meat": 1}


def test_a_tusker_turns_on_a_failed_hunter() -> None:
    result = _do(_state(weapon="Sling"), Scripted(3, 5, 20), how="hunt")
    assert not result.success and "turns and attacks" in result.summary


def test_fishing_catches_by_the_gear() -> None:
    with pytest.raises(IntentError, match="nothing to fish with"):
        _do(_state(), Dice(1), how="fish")
    net = _do(_state(items={"Net": 1}), Scripted(3, 5), how="fish")
    assert _items(net) == {"Net": 1, "Raw meat": 5}


def test_gathering_has_a_bane_in_frost_and_a_boon_at_leaf_fall() -> None:
    frost = _do(_state(), Scripted(3, 3, 2), how="gather", season="frost")
    assert ["Bane", "frost"] in frost.details["slip"] and _items(frost) == {"Marsh greens": 2}
    fall = _do(_state(), Scripted(3, 3, 1), how="gather", season="leaf-fall")
    assert ["Boon", "leaf-fall"] in fall.details["slip"]


def test_cooking_turns_at_most_the_limit_and_failure_leaves_it_raw() -> None:
    cooked = _do(_state(items={"Raw meat": 8}), Scripted(3), how="cook")
    assert _items(cooked) == {"Raw meat": 2, "Trail ration": 6}
    kitchen = _do(_state(items={"Raw meat": 8}), Scripted(3, 3), how="cook", kitchen=True)
    assert _items(kitchen) == {"Trail ration": 8}
    burnt = _do(_state(items={"Raw meat": 8}), Scripted(20), how="cook")
    assert not burnt.success and not any(d.path == "items" for d in burnt.deltas)


def test_a_goat_is_slaughtered_for_raw_meat_in_a_stretch() -> None:
    result = _do(_state(items={"Goat": 1}), Scripted(2, 3), how="slaughter", animal="goat")
    assert _items(result) == {"Raw meat": 5} and _time(result) == STRETCH


def test_the_same_seed_gives_the_same_hunt() -> None:
    assert _do(_state(weapon="Sling"), Dice(4), how="hunt") == _do(
        _state(weapon="Sling"), Dice(4), how="hunt"
    )


def test_each_activity_can_roll_its_own_skill() -> None:  # issue #456
    from dataclasses import replace

    from aigm.rulesets.d20 import D20

    food = replace(RS.pack.food, skills={"gather": "Noticing", "cook": "Noticing"})
    rs = D20(replace(RS.pack, food=food))

    def slip(**params: object) -> str:
        result = rs.resolve(Action("forage", "p", params), _state(**_gear(params)), Scripted(3, 3))
        return " ".join(line[1] for line in result.details["slip"])

    assert "Noticing" in slip(how="gather", season="frost")
    assert "Tracking" in slip(how="hunt", weapon="Sling")  # falls back to food.skill
    with pytest.raises(ValueError, match="food.skills"):
        from aigm.rulesets.d20.food import read

        read({**_RAW, "skills": {"gather": "Juggling"}}, RS.pack.skills)


_RAW = {
    "skill": "Tracking",
    "ration": "Trail ration",
    "raw_meat": "Raw meat",
    "plants": "Marsh greens",
    "animals": [{"name": "hare", "rations": [1, 2]}],
}


def _gear(params: dict) -> dict:
    weapon = params.pop("weapon", None)
    return {"weapon": weapon} if weapon else {}
