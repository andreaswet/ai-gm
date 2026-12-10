"""Summons, bringing back the dead and magic items (D-101, issue #387)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm import registry
from aigm.dice import Dice, Roll
from aigm.ruleset import Action, IntentError, Resolution
from aigm.rulesets.d20 import D20, ROUND, _Changes, arcana, lasting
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


SPELLS = [
    "Call the hound", "Turn back the tide", "Knot the current", "Fill the shell",
    "Set in stone", "Brine dart", "Tide shell",
]  # fmt: skip


def _state(fight: bool = False, **pc: object) -> dict:
    sheet = RS.new_character({"name": "Wren"})
    mage = {
        **sheet,
        "kind": "character",
        "RES": 12,
        "skills": {**sheet["skills"], "Tidecraft": 15},
        "spells": SPELLS,
        "prepared": SPELLS,
        "items": {"Spellbook": 1, "Sea glass": 1},
        "wp": 15,
        "max_wp": 15,
        **pc,
    }
    friend = {
        "kind": "character",
        "name": "Kerri",
        "hp": 0,
        "max_hp": 10,
        "dead": True,
        "died_at": 0,
        "skills": {"Blades": 12, "Sneaking": 5},
    }
    state: dict = {
        "scene": {"location": None, "present": ["pc", "kerri"], "summary": ""},
        "entities": {"pc": mage, "kerri": friend},
        "party": ["pc"],
        "clock": 0,
    }
    if fight:
        state["fight"] = {**fights.join(None, ["pc"], ["pc"], Dice(1)), "cards": {"pc": 1}}
    return state


def _cast(state: dict, dice: Dice, spell: str, **params: object) -> Resolution:
    return RS.resolve(Action("cast", "pc", {"spell": spell, **params}), state, dice)


def _sets(result: Resolution) -> dict:
    return {(d.target, d.path): d.value for d in result.deltas if d.op == "set"}


def test_a_summoned_helper_joins_and_leaves_with_concentration() -> None:
    result = _cast(_state(fight=True), Scripted(5), "Call the hound", power=2)
    created = next(d for d in result.deltas if d.op == "create")
    assert created.target == "marsh-hound-1"
    assert created.value["companion"] and created.value["hp"] == 8
    assert created.value["foe_kind"] == "marsh-hound"
    fight = [d.value for d in result.deltas if d.target == "@fight"][-1]
    assert "marsh-hound-1" in fight["joining"]
    assert "A Marsh hound answers the call" in RS.narration_brief(result)
    state = _state()
    state["entities"]["marsh-hound-1"] = {**created.value, "id": "marsh-hound-1"}
    changes = _Changes(state)
    lines = lasting.end_concentration(changes, "pc")
    assert lines == ["Marsh hound fades away"]
    assert any(d.op == "remove" and d.value == "marsh-hound-1" for d in changes.deltas)


def test_bringing_back_the_dead_once_in_time() -> None:
    state = _state()
    result = _cast(state, Scripted(5), "Turn back the tide", target="kerri")
    sets = _sets(result)
    assert sets[("kerri", "dead")] is None and sets[("kerri", "hp")] == 1
    assert sets[("kerri", "skills")] == {"Blades": 11, "Sneaking": 4}
    assert sets[("pc", "RES")] == 11
    state["entities"]["kerri"]["raised"] = True
    again = _cast(state, Scripted(5), "Turn back the tide", target="kerri")
    assert "one try" in again.details["spell_rows"][0]["note"]


def test_too_long_dead() -> None:
    state = _state()
    state["clock"] = 10 * ROUND
    result = _cast(state, Scripted(5), "Turn back the tide", target="kerri")
    assert "too long" in result.details["spell_rows"][0]["note"]
    assert _sets(result)[("kerri", "raised")] is True  # the one try is spent


def test_death_is_timed() -> None:
    changes = _Changes({**_state(), "clock": 7})
    changes.set("pc", "dead", True)
    assert changes["pc"]["died_at"] == 7


def test_a_spell_bound_into_an_item_is_cast_with_the_users_wp_and_no_roll() -> None:
    state = _state()
    knot = _cast(state, Scripted(5), "Knot the current", item="Sea glass", bound_spell="Tide shell",
                 power=2)  # fmt: skip
    table = _sets(knot)[("pc", arcana.BOUND)]
    assert table == {"Sea glass": {"spell": "Tide shell", "power": 2}}
    state["entities"]["pc"] = {**state["entities"]["pc"], arcana.BOUND: table, "wp": 0}
    with pytest.raises(IntentError, match="needs 4 WP"):  # the user pays (issue #419)
        _cast(state, Dice(1), "Tide shell", from_item="Sea glass")
    state["entities"]["pc"]["wp"] = 5
    used = _cast(state, Dice(1), "Tide shell", from_item="Sea glass")
    sets = _sets(used)
    assert used.success and sets[("pc", arcana.BOUND)] == {} and sets[("pc", "wp")] == 1
    assert sets[("pc", lasting.LASTING)][0]["power"] == 2
    with pytest.raises(IntentError):
        _cast(state, Dice(1), "Knot the current", item="Rope", bound_spell="Tide shell")


def test_wp_stored_in_an_item_pays_for_a_spell() -> None:
    state = _state()
    filled = _cast(state, Scripted(5), "Fill the shell", item="Sea glass", amount=9)
    sets = _sets(filled)
    assert sets[("pc", arcana.STORES)] == {"Sea glass": 5}
    state["entities"]["pc"] = {**state["entities"]["pc"], arcana.STORES: {"Sea glass": 5}, "wp": 1}
    paid = _cast(state, Scripted(5), "Tide shell", wp_from="Sea glass")
    assert _sets(paid)[("pc", arcana.STORES)] == {"Sea glass": 3}


def test_permanence_keeps_a_running_spell() -> None:
    state = _state()
    state["entities"]["kerri"] = {"kind": "character", "name": "Kerri", "hp": 5, "max_hp": 5,
        lasting.LASTING: [{"spell": "Tide shell", "effect": "boost", "power": 1, "caster": "pc",
                           "until": 99, "boost": "armor", "amount": 1, "boosts": []}]}  # fmt: skip
    result = _cast(state, Scripted(5), "Set in stone", target="kerri", keep="Tide shell")
    (entry,) = _sets(result)[("kerri", lasting.LASTING)]
    assert entry["until"] is None
