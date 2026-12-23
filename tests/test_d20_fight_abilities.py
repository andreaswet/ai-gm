"""Abilities that are their own action or change an attack in a fight (D-093, issue #354)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm import registry
from aigm.core import FIGHT_TARGET
from aigm.dice import Dice, Roll
from aigm.ruleset import Action, Foe, IntentError, Resolution
from aigm.rulesets.d20 import D20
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


def _foe(name: str) -> dict:
    return {"kind": "character", "name": name, "hp": 30, "max_hp": 30, "attack": 20, "damage": 4}


def _state(*names: str, kerri: bool = False) -> dict:
    pcs = ["pc", "kerri"] if kerri else ["pc"]
    fight = fights.join(None, [*pcs, "orc", "imp"], pcs, Dice(1))
    order = [*pcs, "orc", "imp"]
    fight = {**fight, "cards": {e: n for n, e in enumerate(order, 1)}}
    pc = {"kind": "character", **RS.new_character({"name": "Wren"}), "abilities": list(names)}
    entities = {"pc": pc, "orc": _foe("Orc"), "imp": _foe("Imp")}
    if kerri:
        entities["kerri"] = {"kind": "character", **RS.new_character({"name": "Kerri"})}
    return {
        "scene": {"location": None, "present": list(entities), "summary": ""},
        "fight": fight,
        "entities": entities,
        "party": pcs,
    }


def _attack(state: dict, dice: Dice, *names: str, **params: object) -> Resolution:
    action = Action("attack", "pc", {"target": "orc", "abilities": list(names), **params})
    return RS.resolve(action, state, dice)


def _sets(result: Resolution) -> dict:
    return {(d.target, d.path): d.value for d in result.deltas if d.op == "set"}


def _hp(result: Resolution, eid: str) -> int:
    return [d.value for d in result.deltas if d.target == eid and d.path == "hp"][-1]


def test_one_roll_hits_two_foes() -> None:
    state = _state("Double cut")
    wp = state["entities"]["pc"]["wp"]
    # Roll 5; orc: sword 4 + bonus 3; imp: sword 6 + bonus 2 on the same roll.
    result = _attack(state, Scripted(5, 4, 3, 6, 2), "Double cut", also="imp")
    assert _hp(result, "orc") == 30 - 7 and _hp(result, "imp") == 30 - 8
    assert _sets(result)[("pc", "wp")] == wp - 3
    assert result.details["ability_attack"]["target"] == "Imp"
    assert "With Double cut, Wren also attacks Imp: hit" in RS.narration_brief(result)
    assert RS.choices(Action("attack", "pc", {}), result, state) == []
    with pytest.raises(IntentError, match="second foe"):
        _attack(state, Dice(1), "Double cut")
    state["entities"]["pc"]["weapon"] = "Club"
    with pytest.raises(IntentError, match="slashing"):
        _attack(state, Dice(1), "Double cut", also="imp")


def test_two_shots_in_one_roll_with_a_bane() -> None:
    state = _state("Two stones")
    state["entities"]["pc"]["weapon"] = "Sling"
    state["entities"]["pc"]["skills"]["Slings"] = 14
    state["fight"] = fights.with_distance(state["fight"], "orc", 10)
    result = _attack(state, Dice(3), "Two stones", ranged=True)
    assert "Two stones" in result.details["banes"]
    assert result.details["ability_attack"]["target"] == "Orc"
    with pytest.raises(IntentError, match="only with Slings"):
        _attack(_state("Two stones"), Dice(1), "Two stones", also="imp")


def test_a_second_weapon_strikes_with_a_bane() -> None:
    state = _state("Both hands")
    state["entities"]["pc"]["at_hand"] = ["Dirk"]
    result = _attack(state, Dice(5), "Both hands", also="imp")
    assert result.details["ability_attack"]["target"] == "Imp"
    assert ["Bane", "Both hands"] in result.details["slip"]
    state["entities"]["pc"]["at_hand"] = []
    with pytest.raises(IntentError, match="second one-handed"):
        _attack(state, Dice(1), "Both hands")


def test_a_melee_weapon_thrown_lands_by_the_foe() -> None:
    state = _state("Hurl")
    state["fight"] = fights.with_distance(state["fight"], "orc", 6)
    result = _attack(state, Dice(2), "Hurl")
    assert result.details["ranged"] == 6
    assert _sets(result)[("pc", "weapon")] is None
    assert _sets(result)[("pc", "dropped_weapon")] == "Sword"


def test_a_war_cry_heals_a_condition_of_each_other_friend() -> None:
    state = _state("War cry", kerri=True)
    state["entities"]["kerri"]["conditions"] = ["worn", "glum"]
    state["entities"]["pc"]["conditions"] = ["worn"]
    result = RS.resolve(Action("ability", "pc", {"name": "War cry"}), state, Dice(1))
    removed = [(d.target, d.value) for d in result.deltas if d.op == "remove"]
    assert removed == [("kerri", "worn")]
    with pytest.raises(IntentError, match="only in a fight"):
        RS.resolve(Action("ability", "pc", {"name": "War cry"}), {**state, "fight": None}, Dice(1))


def test_a_song_gives_allies_a_boon_until_the_singer_acts_again() -> None:
    state = _state("Marching song", kerri=True)
    sung = RS.resolve(
        Action("ability", "pc", {"name": "Marching song", "target": "allies"}), state, Dice(1)
    )
    fight = [d.value for d in sung.deltas if d.target == FIGHT_TARGET][-1]
    assert fight["song"]["on"] == "allies"
    later = {**state, "fight": fight}
    action = Action("attack", "kerri", {"target": "orc"})
    later["fight"] = {**fight, "cards": {"kerri": 1, "pc": 2, "orc": 3, "imp": 4}}
    hit = RS.resolve(action, later, Dice(2))
    assert "Marching song" in hit.details["boons"]
    over = {**later, "fight": {**later["fight"], "round": fight["round"] + 1, "acted": ["pc"]}}
    assert "Marching song" not in RS.resolve(action, over, Dice(2)).details["boons"]


def test_a_song_against_foes_banes_their_attacks() -> None:
    state = _state()
    state["fight"] = {
        **state["fight"],
        "song": {"by": "pc", "on": "foes", "round": state["fight"]["round"], "name": "Hum"},
        "cards": {"orc": 1, "imp": 2, "pc": 3},
    }
    result = RS.resolve_attacks(
        Action("hold", "pc", foes=(Foe("orc"),)), None, state, Dice(4), phase="before"
    )
    assert result.details["attacks"][0]["banes"] == ["Hum"]


def test_a_frenzy_boons_melee_forbids_defence_and_ends_worn() -> None:
    state = _state("Red mist")
    start = RS.resolve(Action("ability", "pc", {"name": "Red mist"}), state, Dice(1))
    assert _sets(start)[("pc", "frenzy")] == "Red mist"
    assert any(d.op == "add" and d.value == "muddled" for d in start.deltas)
    state["entities"]["pc"]["frenzy"] = "Red mist"
    state["fight"] = {**state["fight"], "cards": {"pc": 3, "orc": 1, "imp": 2}}
    assert "frenzy" in RS.cannot_act(Action("test", "pc", {"skill": "Stories"}), state)
    hit = _attack(
        {**state, "fight": {**state["fight"], "cards": {"pc": 1, "orc": 2, "imp": 3}}}, Dice(2)
    )
    assert "Red mist" in hit.details["boons"]
    hold = Action("hold", "pc", foes=(Foe("orc"),))
    assert RS.defence_choices(hold, Resolution(True, ""), state, Dice(4), phase="before") == []


def test_the_fight_panel_offers_two_foe_strikes() -> None:
    state = _state("Double cut", "Both hands")
    panel = RS.panel("pc", state)
    assert panel is not None
    buttons = {b.id: b for b in panel.buttons}
    cut = buttons["attack_ability:Double cut"]
    assert cut.enabled and cut.options == (("orc|imp", "Orc and Imp"),)
    action = RS.press("pc", "attack_ability:Double cut", "orc|imp", state)
    assert action.params == {
        "target": "orc",
        "topple": False,
        "weak_spot": False,
        "abilities": ["Double cut"],
        "also": "imp",
    }
    assert not buttons["attack_ability:Both hands"].enabled


def test_a_frenzy_ends_worn_when_the_party_gets_away() -> None:
    """D-227: a flight that gets away ends the fight, and what ends with it wears off."""
    state = _state("Red mist")
    state["entities"]["pc"]["frenzy"] = "Red mist"
    state["fight"] = fights.with_distance(state["fight"], "imp", 30)
    flight = RS.flight("pc", state)
    away = RS.resolve(flight, state, Dice(1))
    assert away.details["escaped"] is True
    after = RS.resolve_attacks(flight, away, state, Dice(1))
    sets = {(d.target, d.path): d.value for d in after.deltas if d.op == "set"}
    assert sets[("pc", "frenzy")] is None and sets[(FIGHT_TARGET, "")] is None
    assert after.details["outcome"] == "escaped"
