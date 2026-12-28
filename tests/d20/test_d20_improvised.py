"""Improvised weapons from the scene and cheap ammo that counts armor twice (issue #372)."""

from __future__ import annotations

import pytest
from test_d20_ranged import RS, Scripted, _set, _shoot, _state

from aigm.dice import Dice
from aigm.ruleset import Action, IntentError


def test_a_light_object_from_the_scene_is_grabbed_and_thrown_and_lands_by_the_target() -> None:
    state = _state(None, meters=8)
    grab = RS.resolve(Action("pick_up", "pc", {"item": "Light junk"}), state, Dice(1))
    assert _set(grab, "pc", "weapon") == "Light junk"
    state["entities"]["pc"]["weapon"] = "Light junk"
    thrown = _shoot(state, Scripted(3, 4))  # MIG 11 m with Brawling
    assert thrown.details["skill"] == "Brawling"
    assert _set(thrown, "pc", "dropped_weapon") == "Light junk"
    assert "grabbed as one of: Light junk, Heavy junk" in str(RS.action_schema())


def test_a_heavy_object_cannot_be_thrown_and_needs_free_hands() -> None:
    state = _state("Heavy junk", meters=8)
    with pytest.raises(IntentError, match="can't shoot or throw"):
        _shoot(state, Scripted(3))
    with pytest.raises(IntentError, match="no free hand"):
        RS.resolve(Action("pick_up", "pc", {"item": "Heavy junk"}), _state("Sword"), Dice(1))


def test_an_ordinary_weapon_is_not_found_in_the_scene() -> None:
    with pytest.raises(IntentError, match="no Sword"):
        RS.resolve(Action("pick_up", "pc", {"item": "Sword"}), _state(None), Dice(1))


def test_cheap_ammo_counts_armor_twice() -> None:
    # Crossbow 2d5 = 4 + 5 = 9 against plate 3: 6 with a Quiver, 3 with a Reed quiver.
    armored = {"armor": "Plate"}
    good = _state("Crossbow", items={"Quiver": 1})
    good["entities"]["orc"].update(armored)
    assert _set(_shoot(good, Scripted(3, 4, 5)), "orc", "hp") == 12 - 6
    cheap = _state("Crossbow", items={"Reed quiver": 1})
    cheap["entities"]["orc"].update(armored)
    result = _shoot(cheap, Scripted(3, 4, 5))
    assert _set(result, "orc", "hp") == 12 - 3 and result.details["armor"] == 6
    both = _state("Crossbow", items={"Reed quiver": 1, "Quiver": 1})
    both["entities"]["orc"].update(armored)
    assert _set(_shoot(both, Scripted(3, 4, 5)), "orc", "hp") == 12 - 6
