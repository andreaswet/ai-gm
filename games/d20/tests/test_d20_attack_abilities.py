"""Abilities named with an attack, and NPCs using theirs (D-093, issue #352)."""

from __future__ import annotations

from pathlib import Path

import pytest
from aigm_d20 import D20, DAY
from aigm_d20 import fight as fights

from aigm import registry
from aigm.dice import Dice, Roll
from aigm.ruleset import Action, Foe, IntentError

SAMPLE = Path(__file__).resolve().parents[3] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)


class Scripted(Dice):
    def __init__(self, *results: int) -> None:
        super().__init__(0)
        self._results = list(results)

    def roll(
        self, count: int, sides: int, label: str = "", by: str | None = None
    ) -> tuple[int, ...]:
        if not self._results:
            return super().roll(count, sides, label)
        rolled = tuple(self._results.pop(0) for _ in range(count))
        self.log.append(Roll(label, sides, rolled))
        return rolled


def _state(*names: str, ally: bool = False, **orc: object) -> dict:
    pcs = ["pc", "ally"] if ally else ["pc"]
    fight = fights.join(None, [*pcs, "orc"], pcs, Dice(1))
    fight = {**fight, "cards": {p: n for n, p in enumerate([*pcs, "orc"], 1)}}
    foe = {"kind": "character", "name": "Orc", "hp": 30, "max_hp": 30, "attack": 20, "damage": 4}
    pc = {"kind": "character", **RS.new_character({"name": "Wren"}), "abilities": list(names)}
    entities = {"pc": pc, "orc": {**foe, **orc}}
    if ally:
        entities["ally"] = {"kind": "character", **RS.new_character({"name": "Kerri"})}
    return {
        "scene": {"location": None, "present": list(entities), "summary": ""},
        "fight": fight,
        "entities": entities,
    }


HOLD = Action("hold", "pc", foes=(Foe("orc"),))


def _attack(state: dict, dice: Dice, *names: str, **params: object):
    action = Action("attack", "pc", {"target": "orc", "abilities": list(names), **params})
    return RS.resolve(action, state, dice)


def _set(result) -> dict:
    return {(d.target, d.path): d.value for d in result.deltas if d.op == "set"}


def test_extra_damage_against_a_monster_is_paid_on_a_hit() -> None:
    state = _state("Wyrm-bane", creature="monster")
    wp = state["entities"]["pc"]["wp"]
    # Roll 5 against Blades 12; sword d8 4, bonus d4 3, the ability's d8 6.
    hit = _attack(state, Scripted(5, 4, 3, 6), "Wyrm-bane")
    assert _set(hit)[("orc", "hp")] == 30 - 13 and _set(hit)[("pc", "wp")] == wp - 3
    assert hit.details["abilities"][0]["name"] == "Wyrm-bane"
    miss = _attack(state, Scripted(15), "Wyrm-bane")
    assert ("pc", "wp") not in _set(miss) and "abilities" not in miss.details
    with pytest.raises(IntentError, match="only against a monster"):
        _attack(_state("Wyrm-bane"), Dice(1), "Wyrm-bane")
    state["entities"]["pc"]["wp"] = 2
    with pytest.raises(IntentError, match="needs 3 WP"):
        _attack(state, Dice(1), "Wyrm-bane")


def test_a_two_handed_blow_needs_to_stand_still() -> None:
    state = _state("Heavy swing")
    state["entities"]["pc"]["weapon"] = "Hookblade"
    hit = _attack(state, Scripted(5, 2, 2, 3, 7), "Heavy swing", damage_type="slash")
    assert _set(hit)[("orc", "hp")] == 30 - (2 + 2 + 3 + 7)
    state["fight"] = fights.with_distance(state["fight"], "orc", 6)  # closes 2 m first
    with pytest.raises(IntentError, match="haven't moved"):
        _attack(state, Dice(1), "Heavy swing", damage_type="slash")
    with pytest.raises(IntentError, match="two-handed"):
        _attack(_state("Heavy swing"), Dice(1), "Heavy swing")


def test_a_sneak_attack_next_to_a_friend() -> None:
    state = _state("Stab in the back", "Knife in the dark", ally=True)
    state["entities"]["pc"]["weapon"] = "Dirk"
    wp = state["entities"]["pc"]["wp"]
    # Roll 5 and 9 (boon keeps 5); dirk d4 2, bonus d4 1, sneak d4 3, the ability's d8 5.
    hit = _attack(state, Scripted(5, 9, 2, 1, 3, 5), "Stab in the back", "Knife in the dark")
    assert hit.details["sneak"] and "sneak attack" in hit.details["boons"]
    assert "reaction" not in hit.details
    assert _set(hit)[("orc", "hp")] == 30 - 11 and _set(hit)[("pc", "wp")] == wp - 6
    alone = _state("Stab in the back")
    alone["entities"]["pc"]["weapon"] = "Dirk"
    with pytest.raises(IntentError, match="party next to the foe"):
        _attack(alone, Dice(1), "Stab in the back")
    with pytest.raises(IntentError, match="sneak attack"):
        _attack(state, Dice(1), "Knife in the dark")
    state["entities"]["pc"]["weapon"] = "Sword"
    with pytest.raises(IntentError, match="subtle"):
        _attack(state, Dice(1), "Stab in the back")


def test_an_unarmed_blow_with_harder_dice() -> None:
    state = _state("Stone fist")
    state["entities"]["pc"]["weapon"] = None
    hit = _attack(state, Scripted(5, 6, 5, 3), "Stone fist")
    assert _set(hit)[("orc", "hp")] == 30 - (6 + 5 + 3)
    with pytest.raises(IntentError, match="unarmed"):
        _attack(_state("Stone fist"), Dice(1), "Stone fist")


def test_boons_against_who_hurt_you_and_against_prey() -> None:
    state = _state("Old grudge", "Prey's bane")
    with pytest.raises(IntentError, match="hurt you"):
        _attack(state, Dice(1), "Old grudge")
    state["entities"]["pc"]["hurt_by"] = ["orc"]
    state["entities"]["pc"]["prey"] = {"id": "orc", "at": 0}
    both = _attack(state, Dice(3), "Old grudge", "Prey's bane")
    assert {"Old grudge", "Prey's bane"} <= set(both.details["boons"])
    state["clock"] = DAY + 1
    with pytest.raises(IntentError, match="more than a day"):
        _attack(state, Dice(1), "Prey's bane")


def test_a_grapple_takes_a_brawling_boon() -> None:
    state = _state("Firm grip")
    state["entities"]["pc"]["weapon"] = None
    result = _attack(state, Dice(2), "Firm grip", maneuver="grapple")
    assert "Firm grip" in result.details["boons"]
    with pytest.raises(IntentError, match="special attack"):
        _attack(_state("Wyrm-bane", creature="monster"), Dice(2), "Wyrm-bane", maneuver="grapple")


def test_who_hurt_a_grudge_holder_is_remembered() -> None:
    state = _state("Old grudge")
    result = RS.resolve_attacks(HOLD, None, state, Dice(4))
    assert _set(result)[("pc", "hurt_by")] == ["orc"]
    plain = RS.resolve_attacks(HOLD, None, _state(), Dice(4))
    assert ("pc", "hurt_by") not in _set(plain)


def test_an_npc_uses_its_attack_abilities_while_its_wp_lasts() -> None:
    sheet = {
        "attack": None,
        "damage": None,
        "weapon": "Hookblade",
        "skills": {"Blades": 20},
        "wp": 5,
        "max_wp": 5,
        "abilities": ["Old grudge", "Heavy swing"],
        "hurt_by": ["pc"],
        "foe_kind": "brute",
    }
    state = _state(**sheet)
    for key in ("attack", "damage"):
        del state["entities"]["orc"][key]
    result = RS.resolve_attacks(HOLD, None, state, Dice(4))
    row = result.details["attacks"][0]
    assert row["hit"] and row["abilities"] == ["Old grudge", "Heavy swing"]
    assert _set(result)[("orc", "wp")] == 1
    assert "Orc uses Old grudge, Heavy swing." in RS.narration_brief(result)
    state["entities"]["orc"]["wp"] = 0
    poor = RS.resolve_attacks(HOLD, None, state, Dice(4))
    assert "abilities" not in poor.details["attacks"][0]


def test_the_fight_panel_offers_attack_with_an_ability() -> None:
    state = _state("Wyrm-bane", "Old grudge", creature="monster")
    panel = RS.panel("pc", state)
    assert panel is not None
    buttons = {b.id: b for b in panel.buttons}
    bane = buttons["attack_ability:Wyrm-bane"]
    assert bane.enabled and bane.label == "Attack with Wyrm-bane" and bane.options
    grudge = buttons["attack_ability:Old grudge"]
    assert not grudge.enabled and "fits Old grudge" in grudge.reason
    action = RS.press("pc", "attack_ability:Wyrm-bane", bane.options[0][0], state)
    assert action.params["abilities"] == ["Wyrm-bane"] and action.params["target"] == "orc"
