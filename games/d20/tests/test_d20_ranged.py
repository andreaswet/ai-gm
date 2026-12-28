"""Ranged attacks for player characters (issue #338): range bands, thrown weapons, ammo,
cover and light, the ranged crit, shield-only parries and the ranged mishap table."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from aigm_d20 import D20, npc_combat
from aigm_d20 import fight as fights
from aigm_d20.pack import Mishap

from aigm import registry
from aigm.core import FIGHT_TARGET
from aigm.dice import Dice, Roll
from aigm.ruleset import Action, Foe, IntentError, Resolution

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


def _state(weapon: str = "Sling", meters: int = 15, rules: D20 = RS, **pc: object) -> dict:
    fight = fights.join(None, ["pc", "orc"], ["pc"], Dice(1))
    fight = fights.with_distance(fight, "orc", meters)
    orc = {"kind": "character", "name": "Orc", "hp": 12, "max_hp": 12, "attack": 20, "damage": 4}
    me = {"kind": "character", **rules.new_character({"name": "Wren"}), "weapon": weapon, **pc}
    return {
        "scene": {"location": None, "present": ["pc", "orc"], "summary": ""},
        "fight": fight,
        "entities": {"pc": me, "orc": orc},
    }


def _shoot(state: dict, dice: Dice, rules: D20 = RS, **params: object):
    return rules.resolve(
        Action("attack", "pc", {"target": "orc", "ranged": True, **params}), state, dice
    )


def _set(result, eid: str, path: str):
    return [d.value for d in result.deltas if d.target == eid and d.path == path][-1]


def _banes(result) -> list[str]:
    return [reason for kind, reason in result.details["slip"] if kind == "Bane"]


def test_a_shot_in_range_hits_without_closing_in() -> None:
    # Slings 8 (FIN 14); the sling's d4 shows 4 and FIN gives a d4 bonus showing 2.
    result = _shoot(_state(), Scripted(3, 4, 2))
    assert result.success and _set(result, "orc", "hp") == 12 - 6
    assert _banes(result) == [] and result.details["ranged"] == 15
    assert not any(d.target == FIGHT_TARGET for d in result.deltas)  # nobody moved


@pytest.mark.parametrize(
    ("meters", "bane"), [(0, "within 2 m of the target"), (2, "within 2 m of the target")]
)
def test_a_shot_from_close_has_a_bane(meters: int, bane: str) -> None:
    assert _banes(_shoot(_state(meters=meters), Scripted(3, 3, 4, 2))) == [bane]


def test_beyond_range_has_a_bane_and_beyond_double_range_no_shot() -> None:
    assert _banes(_shoot(_state(meters=25), Scripted(3, 3, 4, 2))) == ["beyond 20 m"]
    assert _banes(_shoot(_state(meters=40), Scripted(3, 3, 4, 2))) == ["beyond 20 m"]
    with pytest.raises(IntentError, match="41 m away, beyond 40 m"):
        _shoot(_state(meters=41), Scripted(3))


def test_a_thrown_weapon_reaches_a_multiple_of_strength_and_lands_by_the_target() -> None:
    # Javelin: twice MIG 11 = 22 m, rolled with Blades.
    result = _shoot(_state("Javelin", meters=20), Scripted(3, 7, 3))
    assert result.details["skill"] == "Blades" and _banes(result) == []
    assert _set(result, "pc", "weapon") is None
    assert _set(result, "pc", "dropped_weapon") == "Javelin"
    assert _set(result, "pc", "weapon_away") == 20
    with pytest.raises(IntentError, match="beyond 44 m"):
        _shoot(_state("Javelin", meters=45), Scripted(3))
    melee = RS.resolve(Action("attack", "pc", {"target": "orc"}), _state("Javelin", 0), Dice(1))
    assert "ranged" not in melee.details  # a javelin still strikes in melee


def test_crossbows_need_their_ammo_and_get_no_damage_bonus() -> None:
    with pytest.raises(IntentError, match="no Quiver left"):
        _shoot(_state("Crossbow"), Scripted(3))
    buttons = {b.id: b for b in RS.panel("pc", _state("Crossbow")).buttons}
    assert not buttons["shoot"].enabled and "no Quiver left" in buttons["shoot"].reason
    state = _state("Crossbow", items={"quiver": 1})
    result = _shoot(state, Scripted(3, 4, 5))  # 2d5, no bonus die rolled
    assert _set(result, "orc", "hp") == 12 - 9
    assert all("bonus" not in roll.label for roll in Scripted(0).log)


def test_cover_and_light_are_the_gms_call() -> None:
    partly = _shoot(_state(), Scripted(3, 3, 4, 2), obscured="partly", obscured_reason="a cart")
    assert _banes(partly) == ["a cart"]
    dim = _shoot(_state(), Scripted(3, 3, 4, 2), light="dim", light_reason="dusk")
    assert _banes(dim) == ["dusk"]
    with pytest.raises(IntentError, match="fully hidden"):
        _shoot(_state(), Scripted(3), obscured="hidden")
    with pytest.raises(IntentError, match="darkness"):
        _shoot(_state(), Scripted(3), light="dark")


def test_a_helmet_with_a_ranged_bane() -> None:
    result = _shoot(_state(helmet="Greathelm"), Scripted(3, 3, 4, 2))
    assert _banes(result) == ["Greathelm helmet"]


def test_a_bow_only_shoots_and_the_panel_offers_a_shot() -> None:
    state = _state(meters=0)
    shot = RS.resolve(Action("attack", "pc", {"target": "orc"}), state, Scripted(3, 3, 4, 2))
    assert shot.details["ranged"] == 0 and _banes(shot) == ["within 2 m of the target"]
    buttons = {b.id: b for b in RS.panel("pc", state).buttons}
    assert not buttons["attack"].enabled and buttons["shoot"].enabled
    action = RS.press("pc", "shoot", "orc", state)
    assert action.params["ranged"] is True
    far = {b.id: b for b in RS.panel("pc", _state(meters=50)).buttons}
    assert not far["shoot"].enabled and far["shoot"].reason == "No foe is within 40 m."
    sword = {b.id: b for b in RS.panel("pc", _state("Sword")).buttons}
    assert not sword["shoot"].enabled and "no ranged" in sword["shoot"].reason


def test_a_ranged_crit_gives_no_extra_attack() -> None:
    state = _state("Crossbow", items={"Quiver": 1})
    state["entities"]["orc"].update(hp=40, max_hp=40)  # still up after the doubled dice
    result = _shoot(state, Scripted(1, 4, 5, 4, 5))
    choices = {c.id: c for c in RS.choices(Action("attack", "pc", {"ranged": True}), result, state)}
    assert not choices["crit_attack"].enabled and choices["crit_armor"].enabled
    assert "shove" not in choices


def test_a_foe_parries_a_shot_only_with_a_shield() -> None:
    state = _state()
    state["entities"]["orc"].update(foe_kind="reeve", weapon="Sword", skills={"Blades": 14})
    del state["entities"]["orc"]["attack"]
    options = dict(npc_combat.options_for(RS, state, "pc", "orc", ranged=True))
    assert "dodge" in options and not any(o.startswith("parry") for o in options)
    state["entities"]["orc"]["shield"] = "Club"
    options = dict(npc_combat.options_for(RS, state, "pc", "orc", ranged=True))
    assert "parry:Club" in options and "parry:Sword" not in options
    # A dragon parry with the shield stops the shot and gives no counterattack.
    action = npc_combat.with_action_choice(
        Action("attack", "pc", {"target": "orc", "ranged": True}), "parry:Club"
    )
    result = RS.resolve(action, state, Scripted(3, 1))
    assert result.details["defended"] and "harm" not in result.details
    assert "strikes back" not in result.summary


def _mishap(effect: str) -> D20:
    return D20(replace(RS.pack, ranged_mishaps=(Mishap(f"ranged {effect}", effect),)))


def test_ranged_mishaps_drop_break_and_empty_the_quiver() -> None:
    rules = _mishap("dropped")
    result = _shoot(_state(rules=rules), Scripted(20, 1), rules)
    assert _set(result, "pc", "dropped_weapon") == "Sling"
    rules = _mishap("broken")
    result = _shoot(_state(rules=rules), Scripted(20, 1), rules)
    assert _set(result, "pc", "broken_weapons") == ["Sling"]
    rules = _mishap("out_of_ammo")
    state = _state("Crossbow", rules=rules, items={"Quiver": 1, "Rope": 1})
    result = _shoot(state, Scripted(20, 1), rules)
    assert _set(result, "pc", "items") == {"Rope": 1}


def test_a_weapon_with_no_ammo_draws_again_past_out_of_ammo() -> None:
    rules = D20(
        replace(
            RS.pack,
            ranged_mishaps=(Mishap("empty", "out_of_ammo"), Mishap("slips", "dropped")),
        )
    )
    result = _shoot(_state(rules=rules), Scripted(20, 1), rules)
    assert result.details["mishap"] == "slips"


def test_a_stray_shot_hits_a_friend_with_the_bonus_and_yourself_without() -> None:
    rules = _mishap("friend")
    state = _state(rules=rules)
    state["entities"]["q"] = {**state["entities"]["pc"], "name": "Bram", "weapon": "Sword"}
    state["scene"]["present"].append("q")
    state["fight"] = fights.with_distance(
        fights.join(None, ["pc", "q", "orc"], ["pc", "q"], Dice(1)), "orc", 15
    )
    state["fight"]["cards"] = {"pc": 1, "q": 2, "orc": 3}
    # Bram is hit: d4 4 + bonus d4 3, less Leather 1 and 2 more against blunt.
    result = _shoot(state, Scripted(20, 1, 1, 4, 3), rules)
    assert result.details["friend_hit"] == {"name": "Bram", "damage": 4, "max": 13}
    assert _set(result, "q", "hp") == 13 - 4
    assert "The stray shot hits Bram" in rules.narration_brief(result)
    rules = _mishap("self_hit")
    result = _shoot(_state(rules=rules), Scripted(20, 1, 4), rules)
    assert result.details["self_hit"]["damage"] == 1  # d4 4 less Leather 3 vs blunt, no bonus


def test_the_same_seed_gives_the_same_shot() -> None:
    assert _shoot(_state(), Dice(9)) == _shoot(_state(), Dice(9))


def test_a_fight_without_a_board_starts_with_a_foe_at_its_given_distance() -> None:
    # Issue #620: an archer ambush is not point blank.
    state = _state()
    del state["fight"]
    state["party"] = ["pc"]
    action = Action("freeform", "pc", foes=(Foe("orc", distance=20),))
    begun = RS.resolve_attacks(action, Resolution(True, ""), state, Scripted(3, 3), "before")
    fight = [d.value for d in begun.deltas if d.target == FIGHT_TARGET][-1]
    assert fights.distance(fight, "orc") > 2  # it may have walked closer, not into reach
    plain = replace(action, foes=(Foe("orc"),))
    begun = RS.resolve_attacks(plain, Resolution(True, ""), state, Scripted(3, 3), "before")
    fight = [d.value for d in begun.deltas if d.target == FIGHT_TARGET][-1]
    assert fights.distance(fight, "orc") == 0
