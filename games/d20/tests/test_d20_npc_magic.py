"""Magical NPCs cast their spells on the GM's call (issue #331)."""

from __future__ import annotations

from pathlib import Path

import pytest
from aigm_d20 import D20, _Changes
from aigm_d20 import fight as fights

from aigm import registry
from aigm.core.delta import FIGHT_TARGET
from aigm.dice import Dice, Roll
from aigm.ruleset import Action, IntentError, Pick, Resolution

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


def _witch(state: dict) -> dict:
    changes = _Changes(state)
    RS._copy_sheet(changes, "witch", "marsh-witch", RS.pack.foes["marsh-witch"])
    return {**state["entities"]["witch"], **changes["witch"]}


def _state(fight: bool = True) -> dict:
    pc = {"kind": "character", **RS.new_character({"name": "Wren"})}
    state: dict = {
        "scene": {"location": None, "present": ["pc", "witch"], "summary": ""},
        "entities": {"pc": pc, "witch": {"kind": "character", "name": "Witch"}},
        "party": ["pc"],
        "clock": 0,
    }
    state["entities"]["witch"] = _witch(state)
    if fight:
        made = fights.join(None, ["pc", "witch"], ["pc"], Dice(1))
        state["fight"] = {**made, "cards": {"pc": 1, "witch": 2}, "distance": {"witch": 6}}
    return state


def _npc_cast(state: dict, dice: Dice, **params: object) -> Resolution:
    params = {"caster": "witch", "reason": "she hates trespassers", **params}
    return RS.resolve(Action("npc_cast", "pc", params), state, dice)


def _sets(result: Resolution) -> dict:
    return {(d.target, d.path): d.value for d in result.deltas if d.op == "set"}


def test_a_foe_sheet_brings_its_spells() -> None:
    witch = _state()["entities"]["witch"]
    assert witch["spells"] == ["Brine dart", "Lull"] and witch["skills"]["Tidecraft"] == 13


def test_an_npc_mage_casts_in_a_fight_paying_wp_and_using_its_turn() -> None:
    state = _state()
    result = _npc_cast(state, Scripted(5), spell="Brine dart", target="pc")
    action = Action("npc_cast", "pc", {"caster": "witch"})
    result = RS.choose(action, result, Pick("take"), state, Scripted(4, 4))  # Wren takes it
    sets = _sets(result)
    assert result.success and sets[("witch", "wp")] == 6 - result.details["spell"]["wp"]
    assert sets[("pc", "hp")] < state["entities"]["pc"]["hp"]
    fight = [d.value for d in result.deltas if d.target == FIGHT_TARGET][-1]
    assert "witch" in fight["reacted"]
    assert "Wren is hit" in RS.narration_brief(result)
    with pytest.raises(IntentError, match="had their turn"):
        _npc_cast({**state, "fight": fight}, Scripted(5), spell="Brine dart", target="pc")


def test_an_npc_without_wp_cannot_cast() -> None:
    state = _state()
    state["entities"]["witch"]["wp"] = 0
    with pytest.raises(IntentError, match="needs .* WP"):
        _npc_cast(state, Scripted(5), spell="Brine dart", target="pc")


def test_only_its_own_spells_and_only_npcs() -> None:
    with pytest.raises(IntentError, match="doesn't know"):
        _npc_cast(_state(), Scripted(5), spell="Tide shell", target="witch")
    with pytest.raises(IntentError, match="cast action"):
        _npc_cast(_state(), Scripted(5), caster="pc", spell="Brine dart", target="witch")


def test_a_person_record_casts_outside_a_fight() -> None:
    state = _state(fight=False)
    keeper = {
        "kind": "character",
        "name": "Keeper",
        "wp": 8,
        "max_wp": 8,
        "skills": {"Tidecraft": 12},
        "magic": {"school": "Tidecraft", "spells": ["Lull"]},
    }
    state["entities"]["keeper"] = keeper
    state["scene"]["present"].append("keeper")
    # her roll 4, then Wren's RES roll with a boon against power 1: both fail
    result = RS.resolve(
        Action("npc_cast", "pc", {"caster": "keeper", "spell": "Lull", "target": "pc",
                                  "reason": "a quiet night"}),
        state,
        Scripted(4, 20, 20),
    )  # fmt: skip
    assert _sets(result)[("pc", "asleep")]["spell"] == "Lull"


def test_the_people_schema_lists_the_packs_spells() -> None:
    schema = RS.person_stats_schema()
    assert "Brine dart" in schema["properties"]["magic"]["properties"]["spells"]["items"]["enum"]
    _, why = RS.person_stats(
        {"profession": "innkeeper", "skills": ["Noticing", "Pleading"],
         "magic": {"school": "Tidecraft", "spells": ["Ember fists"]}}
    )  # fmt: skip
    assert why and "their school" in why


def test_npc_cast_is_offered_to_the_gm() -> None:
    kinds = [a["properties"]["kind"]["const"] for a in RS.action_schema()["oneOf"]]
    assert "npc_cast" in kinds
