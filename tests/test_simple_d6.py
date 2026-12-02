import pytest

from aigm import registry
from aigm.dice import Dice
from aigm.ruleset import Action

RS = registry.load("simple_d6")


def _state():
    return {
        "entities": {
            "pc": RS.new_character({"name": "Ash", "reflex": 5}),
            "npc": RS.new_character({"name": "Guard", "body": 1}),
        }
    }


def test_attack_is_replayable():
    a = RS.resolve(Action("attack", "pc", {"target": "npc"}), _state(), Dice(7))
    b = RS.resolve(Action("attack", "pc", {"target": "npc"}), _state(), Dice(7))
    assert a == b


def test_attack_damage_respects_hp_floor():
    for seed in range(50):
        res = RS.resolve(Action("attack", "pc", {"target": "npc"}), _state(), Dice(seed))
        for d in res.deltas:
            assert RS.validate_delta(d, _state())


def test_test_action_schema_requires_attribute_and_accepts_optional_odds() -> None:
    test_action, _ = RS.action_schema()["oneOf"]
    params = test_action["properties"]["params"]
    assert params["required"] == ["attribute"]
    assert set(params["properties"]) == {"attribute", "odds"}
    assert params["properties"]["odds"] == {
        "enum": ["easier", "normal", "harder"],
        "default": "normal",
    }


@pytest.mark.parametrize(
    ("charm", "odds", "pool", "hits"),
    [
        (2, None, 2, 1),
        (2, "normal", 2, 1),
        (2, "easier", 3, 1),
        (2, "harder", 1, 0),
        (1, "harder", 1, 0),
    ],
)
def test_odds_change_pool_and_one_hit_succeeds(
    charm: int, odds: str | None, pool: int, hits: int
) -> None:
    state = _state()
    state["entities"]["pc"]["charm"] = charm
    params = {"attribute": "charm"}
    if odds is not None:
        params["odds"] = odds
    dice = Dice(1)  # 2, 5, 1
    result = RS.resolve(Action("test", "pc", params), state, dice)

    assert len(dice.log) == 1 and len(dice.log[0].results) == pool
    assert result.success == (hits > 0)
    assert result.details["hits"] == hits
    assert f"{odds or 'normal'} odds" in result.summary


def test_invalid_delta_rejected():
    from aigm.ruleset import StateDelta

    assert not RS.validate_delta(StateDelta("set", "pc", "hp", -1), _state())
    assert not RS.validate_delta(StateDelta("set", "pc", "body", 9), _state())
