"""Brawls: fistfights knock out instead of kill (issue #226)."""

from __future__ import annotations

from pathlib import Path

from aigm import registry
from aigm.core import FIGHT_TARGET
from aigm.dice import Dice, Roll
from aigm.ruleset import Action, Foe, Resolution, StateDelta
from aigm.rulesets.d20 import D20, _Changes
from aigm.rulesets.d20 import fight as fights

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)


class Scripted(Dice):
    def __init__(self, *results: int) -> None:
        super().__init__(0)
        self._results = list(results)

    def roll(self, count: int, sides: int, label: str = "") -> tuple[int, ...]:
        if not self._results:
            return super().roll(count, sides, label)
        rolled = tuple(self._results.pop(0) for _ in range(count))
        self.log.append(Roll(label, sides, rolled))
        return rolled


def _bare(char: dict) -> dict:
    """The starting character without the sword in hand: fists only."""
    return {k: v for k, v in char.items() if k != "weapon"}


def _state(brawl: bool = True, **orc: object) -> dict:
    fight = {**fights.join(None, ["pc", "orc"], ["pc"], Dice(1)), "brawl": brawl}
    foe = {"kind": "character", "name": "Orc", "hp": 2, "max_hp": 2, "attack": 20, "damage": 4}
    return {
        "scene": {"location": None, "present": ["pc", "orc"], "summary": ""},
        "fight": fight,
        "entities": {
            "pc": {"kind": "character", **_bare(RS.new_character({"name": "Wren"}))},
            "orc": {**foe, **orc},
        },
    }


def _punch(state: dict, dice: Dice) -> Resolution:
    return RS.resolve(Action("attack", "pc", {"target": "orc"}), state, dice)


def test_a_fist_that_would_kill_knocks_out_in_a_brawl() -> None:
    # Fists d3 plus a d4 bonus: 3 + 3 = 6 against 2 HP, enough to kill outright otherwise.
    knocked = _punch(_state(), Scripted(5, 3, 3))
    paths = {d.path: d.value for d in knocked.deltas if d.target == "orc"}
    assert paths == {"hp": 0, fights.KNOCKED_OUT: True}
    assert knocked.details["harm"] == [{"name": "Orc", "what": "is knocked out"}]
    killed = _punch(_state(brawl=False), Scripted(5, 3, 3))
    assert any(d.path == "dead" for d in killed.deltas)


def test_drawing_a_blade_ends_the_brawl() -> None:
    state = _state()
    state["entities"]["pc"]["weapon"] = "Sword"
    result = _punch(state, Scripted(5, 8, 4))
    fight = next(d.value for d in result.deltas if d.target == FIGHT_TARGET)
    assert fight["brawl"] is False
    assert result.details["brawl_turned"] == ["Wren draws a weapon: the brawl turns deadly"]
    assert any(d.path == "dead" for d in result.deltas)  # the blade's blow counts in full


def test_a_player_character_is_knocked_out_and_makes_no_death_rolls() -> None:
    for brawl, word in ((True, "is knocked out"), (False, "falls")):
        state = _state()
        state["entities"]["pc"]["hp"] = 3
        changes, harm = _Changes(state), []
        RS._hurt(changes, "pc", 4, True, True, harm, brawl)
        assert harm == [{"name": "Wren", "what": word}]
        assert ("death" in changes["pc"]) is not brawl
        assert fights.state_word(None, "pc", changes["pc"]) == (
            "knocked out" if brawl else "at 0 HP and making death rolls"
        )


def test_who_starts_a_brawl() -> None:
    state = _state()
    changes = _Changes(state)
    punch, wait = Action("attack", "pc", {"target": "orc"}), Action("hold", "pc")
    assert RS._starts_brawl(punch, changes, [Foe("orc")])
    state["entities"]["pc"]["weapon"] = "Sword"
    assert not RS._starts_brawl(punch, _Changes(state), [Foe("orc")])
    assert not RS._starts_brawl(wait, changes, [Foe("orc")])  # a foe with no weapon in hand
    state["entities"]["orc"]["weapon"] = "Club"
    assert RS._starts_brawl(wait, _Changes(state), [Foe("orc")])
    state["entities"]["orc"]["creature"] = "monster"  # monsters never brawl
    assert not RS._starts_brawl(wait, _Changes(state), [Foe("orc")])


def _orc_turn(state: dict) -> Resolution:
    state["fight"] = {**state["fight"], "cards": {"pc": 2, "orc": 1}}
    take = Resolution(True, "", details={"picks": [{"choice": "take", "phase": "before"}]})
    action = Action("hold", "pc", foes=(Foe("orc"),))
    dice = Scripted(5, 4, 1, 1, 1, 1)
    return RS.resolve_attacks(action, take, state, dice, phase="before")


def test_a_foe_with_a_blade_turns_the_brawl_and_a_monster_does_not() -> None:
    state = _state(hp=8, max_hp=8, weapon="Sword")
    turned = _orc_turn(state)
    fight = [d for d in turned.deltas if d.target == FIGHT_TARGET][-1].value
    assert fight["brawl"] is False and turned.details["brawl_turned"]
    assert "the brawl turns deadly" in RS.narration_brief(turned)
    beast = _state(hp=8, max_hp=8, creature="monster")
    calm = _orc_turn(beast)
    fight = [d for d in calm.deltas if d.target == FIGHT_TARGET][-1].value
    assert fight.get("brawl") is True and "brawl_turned" not in calm.details


def test_the_knocked_out_come_to_when_the_fight_ends() -> None:
    state = _state()
    state["entities"]["orc"].update(hp=0, knocked_out=True)
    result = RS.resolve_attacks(Action("hold", "pc"), Resolution(True, ""), state, Dice(1))
    orc = {d.path: d.value for d in result.deltas if d.target == "orc"}
    assert orc == {fights.KNOCKED_OUT: False, "hp": 1}
    assert result.details["outcome"] == "ended"


def test_a_peacekeeper_captures_until_struck_with_a_weapon() -> None:
    for deadly, word in (([], "is knocked out"), (["pc"], "falls")):
        state = _state(brawl=False, hp=8, max_hp=8, weapon="Sword", peacekeeper=True)
        state["fight"] = {**state["fight"], "deadly": deadly}
        state["entities"]["pc"]["hp"] = 1
        result = _orc_turn(state)
        assert result.details["harm"] == [{"name": "Wren", "what": word}]
        assert "brawl_turned" not in result.details


def test_a_weapon_against_a_person_marks_the_attacker_and_a_reeve_is_a_peacekeeper() -> None:
    state = _state(brawl=False, hp=30, max_hp=30, peacekeeper=True)
    state["entities"]["pc"]["weapon"] = "Sword"
    result = _punch(state, Scripted(5, 1, 1))
    fight = next(d.value for d in result.deltas if d.target == FIGHT_TARGET)
    assert fight["deadly"] == ["pc"]
    assert RS.pack.foes["reeve"].peacekeeper and not RS.pack.foes["cutpurse"].peacekeeper


def test_companions_brawl_bare_handed_unless_sent_in_armed() -> None:
    state = _state(hp=30, max_hp=30)
    state["entities"]["pc"].update(weapon="Sword", companion=True)
    bare = _punch(state, Scripted(5, 1, 1))
    assert bare.details["weapon"] == RS.pack.unarmed and bare.details["unarmed"]
    assert not any(d.target == FIGHT_TARGET for d in bare.deltas)  # still a brawl
    armed = RS.resolve(Action("attack", "pc", {"target": "orc", "armed": True}), state, Dice(1))
    assert armed.details["brawl_turned"]


def test_a_blade_against_a_monster_keeps_the_brawl_and_can_kill() -> None:
    state = _state(hp=2, max_hp=2, creature="monster")
    state["entities"]["pc"]["weapon"] = "Sword"
    result = _punch(state, Scripted(5, 8, 4))
    assert "brawl_turned" not in result.details
    assert any(d.path == "dead" for d in result.deltas)


def _crit(state: dict, deltas: list, damage: int) -> Resolution:
    details = {"foe": "orc", "weapon_dice": damage, "extra": 0, "attack": {}, "weak_spot": True}
    return Resolution(True, "hit", deltas, details)


def test_a_smaller_critical_blow_takes_back_the_knockout() -> None:
    state = _state(hp=6, max_hp=6)
    first = [
        _orc("hp", 0),
        _orc(fights.KNOCKED_OUT, True),
    ]
    fist = RS.pack.weapons[RS.pack.unarmed]
    again = RS._single(fist, _crit(state, first, 4), state)
    paths = {d.path: d.value for d in again.deltas if d.target == "orc"}
    assert paths == {"hp": 2}


def test_a_critical_choice_uses_the_fight_after_the_attack() -> None:
    state = _state(hp=2, max_hp=2)
    ended = {**state["fight"], "brawl": False}
    deltas = [StateDelta("set", FIGHT_TARGET, "", ended), _orc("hp", 0)]
    sword = RS.pack.weapons["Sword"]
    again = RS._single(sword, _crit(state, deltas, 8), state)
    paths = {d.path: d.value for d in again.deltas if d.target == "orc"}
    assert paths.get("dead") is True and fights.KNOCKED_OUT not in paths


def _orc(path: str, value: object) -> StateDelta:
    return StateDelta("set", "orc", path, value)


def test_a_beaten_party_comes_to_after_a_while() -> None:
    # D-302, #840: a hero knocked out in a lost brawl walked on as if nothing had happened.
    state = _state(hp=20, max_hp=20, attack=19)
    state["entities"]["pc"]["hp"] = 1
    for seed in range(60):
        action = Action("freeform", "pc", foes=(Foe("orc"),))
        result = RS.resolve_attacks(action, Resolution(True, ""), state, Dice(seed))
        if result.details.get("came_to"):
            break
    assert result.details["came_to"] == ["Wren"]
    assert StateDelta("add", "@clock", "", 90) in result.deltas
    assert "only now came to" in RS.narration_brief(result)
    paths = {d.path: d.value for d in result.deltas if d.target == "pc"}
    assert paths["hp"] == 1 and paths[fights.KNOCKED_OUT] is False
