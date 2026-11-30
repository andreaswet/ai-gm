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


def test_invalid_delta_rejected():
    from aigm.ruleset import StateDelta

    assert not RS.validate_delta(StateDelta("set", "pc", "hp", -1), _state())
    assert not RS.validate_delta(StateDelta("set", "pc", "body", 9), _state())
