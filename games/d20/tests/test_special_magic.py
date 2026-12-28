"""Spells, stored willpower and boons in special finds (D-137, issue #589)."""

from __future__ import annotations

from pathlib import Path

import pytest
from aigm_d20 import D20
from aigm_d20 import treasure as deck
from aigm_d20.finds import FINDS

from aigm import registry
from aigm.core import CAMPAIGN_TARGET
from aigm.dice import Dice, Roll
from aigm.ruleset import Action, IntentError, Pick, Resolution

SAMPLE = Path(__file__).resolve().parents[3] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)
RING = {"category": "worn", "item": "Ring", "effect": "spell", "spell": "Read the tide"}
SCROLL = {"category": "carried", "item": "Scroll", "effect": "scroll", "spell": "Read the tide"}
STONE = {"category": "worn", "item": "Amulet", "effect": "store_wp"}
CHARM = {"category": "worn", "item": "Charm", "effect": "skill_boon", "skill": "Noticing"}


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


def _state(**finds: dict) -> dict:
    wren = {"kind": "character", **RS.new_character({"name": "Wren"}), "wp": 10}
    wren["items"] = {name: 1 for name in finds}
    return {
        "scene": {"location": None, "present": ["pc"], "summary": ""},
        "party": ["pc"],
        "entities": {"pc": wren},
        "campaign": {FINDS: {k: {**v, "name": k, "history": "Old."} for k, v in finds.items()}},
    }


def _do(state: dict, kind: str, dice: Dice, **params: object) -> Resolution:
    return RS.resolve(Action(kind, "pc", params), state, dice)


def _sets(result: Resolution) -> dict:
    return {(d.target, d.path): d.value for d in result.deltas}


def _record(result: Resolution) -> dict:
    return _sets(result)[(CAMPAIGN_TARGET, "")][FINDS]


def test_a_held_spell_is_identified_by_a_roll_and_kept_for_good() -> None:
    state = _state(**{"Tide ring": RING})
    failed = _do(state, "identify", Scripted(20), item="tide ring")
    assert not failed.success and (CAMPAIGN_TARGET, "") not in _sets(failed)
    known = _do(state, "identify", Scripted(1), item="tide ring")
    assert known.success and known.details["skill"] == "Stories"
    assert _record(known)["Tide ring"][deck.IDENTIFIED] is True
    state["campaign"] = _sets(known)[(CAMPAIGN_TARGET, "")]
    with pytest.raises(IntentError, match="already identified"):
        _do(state, "identify", Scripted(1), item="Tide ring")


def test_an_unknown_spell_cannot_be_cast_from_the_find() -> None:
    state = _state(**{"Tide ring": RING})
    with pytest.raises(IntentError, match="identified first"):
        _do(state, "cast", Dice(1), spell="Read the tide", from_item="Tide ring")


def test_casting_from_a_find_costs_wp_without_a_roll_and_keeps_the_ring() -> None:
    state = _state(**{"Tide ring": {**RING, deck.IDENTIFIED: True}})
    cast = _do(state, "cast", Dice(1), spell="Read the tide", from_item="Tide ring", power=2)
    assert cast.success and "from the item" in cast.summary
    sets = _sets(cast)
    assert sets[("pc", "wp")] == 6 and ("pc", "items") not in sets


def test_a_scroll_is_spent_after_one_use() -> None:
    state = _state(**{"Old scroll": {**SCROLL, deck.IDENTIFIED: True}})
    cast = _do(state, "cast", Dice(1), spell="Read the tide", from_item="Old scroll")
    assert _sets(cast)[("pc", "items")] == {}


def test_a_find_that_stores_wp_pays_for_a_spell_and_is_charged_again() -> None:
    finds = {"Tide ring": {**RING, deck.IDENTIFIED: True}, "Moonstone": STONE}
    state = _state(**finds)
    cast = _do(
        state, "cast", Dice(1), spell="Read the tide", from_item="Tide ring", wp_from="Moonstone"
    )
    assert _record(cast)["Moonstone"][deck.STORED] == deck.STORE - 2
    assert _sets(cast)[("pc", "wp")] == 10  # all from the stone
    assert deck.lines(RS.pack, _record(cast)["Moonstone"], {}).effect.endswith("8 of 10 WP")
    state["campaign"] = _sets(cast)[(CAMPAIGN_TARGET, "")]
    wren = state["entities"]["pc"]
    wren.update(spells=["Fill the shell"], skills={**wren["skills"], "Tidecraft": 15})
    filled = _do(state, "cast", Scripted(5), spell="Fill the shell", item="Moonstone", amount=5)
    assert _record(filled)["Moonstone"][deck.STORED] == deck.STORE  # room for 2 only
    assert _sets(filled)[("pc", "wp")] == 10 - 2 - 2  # the spell's 2 WP, then 2 stored


def test_a_boon_find_helps_its_skill_while_held() -> None:
    state = _state(**{"Owl charm": CHARM})
    roll = _do(state, "test", Dice(3), skill="Noticing")
    assert "Owl charm" in roll.details["boons"]
    other = _do(state, "test", Dice(3), skill="Climbing")
    assert "Owl charm" not in other.details["boons"]


def test_the_player_sees_an_identified_spell_by_name() -> None:
    assert deck.lines(RS.pack, RING, {}).effect == "Holds a spell, not yet known"
    named = deck.lines(RS.pack, {**RING, deck.IDENTIFIED: True}, {})
    assert named.effect == "Holds the spell Read the tide"


def test_a_spell_held_by_a_find_needs_no_ingredient() -> None:
    salt = {**SCROLL, "spell": "Salt circle", deck.IDENTIFIED: True}
    state = _state(**{"Salt scroll": salt})
    cast = _do(state, "cast", Dice(1), spell="Salt circle", from_item="Salt scroll")
    assert cast.success and _sets(cast)[("pc", "items")] == {}


def test_a_boon_find_helps_identify_and_cast_with_its_skill() -> None:
    state = _state(**{"Tide ring": RING, "Story charm": {**CHARM, "skill": "Stories"}})
    known = _do(state, "identify", Scripted(1, 1), item="Tide ring")
    assert ["Boon", "Story charm"] in known.details["slip"]
    wren = state["entities"]["pc"]
    wren.update(spells=["Read the tide"], skills={**wren["skills"], "Tidecraft": 15})
    state["campaign"][FINDS]["Tide charm"] = {**CHARM, "skill": "Tidecraft", "name": "Tide charm"}
    wren["items"]["Tide charm"] = 1
    cast = _do(state, "cast", Scripted(5, 5), spell="Read the tide")
    assert "Tide charm" in cast.details["boons"]


def test_a_boon_find_helps_a_dodge() -> None:
    state = _state(**{"Fox charm": {**CHARM, "skill": RS.pack.evade_skill}})
    wren = state["entities"]["pc"]
    rolled = RS._defend("dodge", wren, "Wren", Dice(1), found=state["campaign"][FINDS])
    assert rolled is not None and len(rolled.dice) == 2
    plain = RS._defend("dodge", wren, "Wren", Dice(1))
    assert plain is not None and len(plain.dice) == 1


def test_charging_a_find_keeps_the_wp_drawn_from_another() -> None:
    state = _state(**{"Moonstone": STONE, "Sunstone": {**STONE, deck.STORED: 0}})
    wren = state["entities"]["pc"]
    wren.update(spells=["Fill the shell"], skills={**wren["skills"], "Tidecraft": 15})
    filled = _do(
        state, "cast", Scripted(5), spell="Fill the shell", item="Sunstone",
        wp_from="Moonstone", amount=2,
    )  # fmt: skip
    assert _record(filled)["Moonstone"][deck.STORED] == deck.STORE - 2  # paid the spell
    assert _record(filled)["Sunstone"][deck.STORED] == 2
    assert _sets(filled)[("pc", "wp")] == 8


def test_no_wp_cost_gives_back_the_wp_drawn_from_a_find() -> None:
    state = _state(**{"Moonstone": STONE})
    wren = state["entities"]["pc"]
    wren.update(spells=["Read the tide"], skills={**wren["skills"], "Tidecraft": 15})
    action = Action("cast", "pc", {"spell": "Read the tide", "wp_from": "Moonstone"})
    dragon = RS.resolve(action, state, Scripted(1))
    assert _record(dragon)["Moonstone"][deck.STORED] == deck.STORE - 2
    free = RS.choose(action, dragon, Pick("dragon_free"), state, Dice(1))
    rows = [d.value for d in free.deltas if d.target == CAMPAIGN_TARGET]
    assert rows[-1][FINDS]["Moonstone"][deck.STORED] == deck.STORE


def test_a_find_cannot_pay_to_charge_itself() -> None:
    state = _state(**{"Moonstone": STONE})
    wren = state["entities"]["pc"]
    wren.update(spells=["Fill the shell"], skills={**wren["skills"], "Tidecraft": 15})
    with pytest.raises(IntentError, match="charge itself"):
        _do(
            state, "cast", Scripted(5), spell="Fill the shell", item="Moonstone",
            wp_from="Moonstone", amount=2,
        )  # fmt: skip


def test_an_npc_casts_from_an_identified_find() -> None:
    state = _state()
    watcher = {"kind": "character", **RS.new_character({"name": "Watcher"}), "wp": 10}
    watcher["items"] = {"Tide ring": 1}
    state["entities"]["npc"] = watcher
    state["scene"]["present"].append("npc")
    state["campaign"][FINDS] = {
        "Tide ring": {**RING, deck.IDENTIFIED: True, "name": "Tide ring", "history": "Old."}
    }
    params = {"caster": "npc", "spell": "Read the tide", "from_item": "Tide ring", "reason": "x"}
    cast = RS.resolve(Action("npc_cast", "npc", params), state, Dice(1))
    assert cast.success and "from the item" in cast.summary
