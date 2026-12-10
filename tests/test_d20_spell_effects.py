"""Attack, healing and area spells (D-101, issue #385)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm import registry
from aigm.core.delta import FIGHT_TARGET
from aigm.dice import Dice, Roll
from aigm.ruleset import Action, IntentError, Pick, Resolution
from aigm.rulesets.d20 import D20
from aigm.rulesets.d20 import fight as fights
from aigm.rulesets.d20.npc_combat import DefendedAttack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)


class Scripted(Dice):
    """Rolls in order; after the script, seeded rolls."""

    def __init__(self, *results: int) -> None:
        super().__init__(0)
        self._results = list(results)

    def roll(self, count: int, sides: int, label: str = "") -> tuple[int, ...]:
        if not self._results:
            return super().roll(count, sides, label)
        rolled = tuple(self._results.pop(0) for _ in range(count))
        self.log.append(Roll(label, sides, rolled))
        return rolled


SPELLS = ["Brine dart", "Mend tide", "Breaker", "Undertow", "Crackle", "Grave hush"]


def _foe(name: str, **extra: object) -> dict:
    sheet = {
        "kind": "character",
        "name": name,
        "foe_kind": "cutpurse",
        "creature": "humanoid",
        "hp": 10,
        "max_hp": 10,
        "skills": {"Evading": 12, "Swimming": 8},
        "armor": "Leather",
    }
    return {**sheet, **extra}


def _state(fight: bool = True, foes: int = 1, **pc: object) -> dict:
    sheet = RS.new_character({"name": "Wren"})
    mage = {
        **sheet,
        "kind": "character",
        "skills": {**sheet["skills"], "Tidecraft": 12, "Emberlore": 12},
        "spells": SPELLS,
        "prepared": SPELLS,
        "items": {"Spellbook": 1},
        "wp": 12,
        "max_wp": 12,
        **pc,
    }
    ids = [f"foe{i}" for i in range(1, foes + 1)]
    entities = {"pc": mage, **{eid: _foe(eid.title()) for eid in ids}}
    state: dict = {
        "scene": {"location": None, "present": list(entities), "summary": ""},
        "entities": entities,
        "party": ["pc"],
        "clock": 0,
    }
    if fight:
        made = fights.join(None, ["pc", *ids], ["pc"], Dice(1))
        cards = {"pc": 1, **{eid: n for n, eid in enumerate(ids, 2)}}
        state["fight"] = {**made, "cards": cards, "distance": dict.fromkeys(ids, 4)}
    return state


def _cast(state: dict, dice: Dice, spell: str, defence: str = "", **params: object) -> Resolution:
    action = Action("cast", "pc", {"spell": spell, **params})
    if defence:
        action = RS.with_action_choice(action, defence)
    return RS.resolve(action, state, dice)


def _sets(result: Resolution) -> dict:
    return {(d.target, d.path): d.value for d in result.deltas if d.op == "set"}


def test_an_attack_spell_rolls_its_dice_less_armor() -> None:
    # casting roll 5, then 2D6 + 1 die for power level 2
    result = _cast(_state(), Scripted(5, 4, 4, 3), "Brine dart", target="foe1", power=2)
    row = result.details["spell_rows"][0]
    armor = RS._armor(_state()["entities"]["foe1"], None)
    assert row["raw"] == 11 and row["damage"] == 11 - armor
    assert _sets(result)[("foe1", "hp")] == 10 - (11 - armor)
    assert "Foe1 is hit" in RS.narration_brief(result)


def test_a_failed_casting_does_nothing_to_the_target() -> None:
    result = _cast(_state(), Scripted(18), "Brine dart", target="foe1")
    assert not result.success and "spell_rows" not in result.details
    assert ("foe1", "hp") not in _sets(result)


def test_the_gm_picks_how_a_foe_meets_a_ranged_spell() -> None:
    state = _state()
    turn = RS.action_choice(Action("cast", "pc", {"spell": "Brine dart", "target": "foe1"}), state)
    assert turn is not None and dict(turn.targets).keys() == {"take", "dodge"}
    # casting 5, the foe's dodge 3 against Evading 12: no harm, and its card is used
    result = _cast(state, Scripted(5, 3), "Brine dart", defence="dodge", target="foe1")
    row = result.details["spell_rows"][0]
    assert row["defended"] and ("foe1", "hp") not in _sets(result)
    fight = next(d.value for d in result.deltas if d.target == FIGHT_TARGET)
    assert "foe1" in fight["reacted"]
    # a spell nobody can dodge asks nothing
    assert not RS.action_choice(
        Action("cast", "pc", {"spell": "Grave hush", "target": "foe1"}), state
    )
    assert not RS.action_choice(
        Action("cast", "pc", {"spell": "Undertow", "target": "foe1"}), state
    )


def test_a_dragon_casting_is_stopped_only_by_a_dragon_dodge() -> None:
    action = DefendedAttack(
        "cast", "pc", {"spell": "Brine dart", "target": "foe1"}, (), (), "dodge"
    )
    result = RS.resolve(action, _state(), Scripted(1, 3, 4, 4))
    assert not result.details["spell_rows"][0].get("defended")
    assert ("foe1", "hp") in _sets(result)


def test_double_damage_on_a_natural_1() -> None:
    state = _state()
    first = _cast(state, Scripted(1, 6, 6), "Brine dart", target="foe1")
    armor = RS._armor(state["entities"]["foe1"], None)
    doubled = RS.choose(
        Action("cast", "pc", {"spell": "Brine dart", "target": "foe1"}),
        first,
        Pick("dragon_double"),
        state,
        Dice(1),
    )
    row = doubled.details["spell_rows"][0]
    assert row["damage"] == (12 - armor) + 12


def test_healing_restores_hp_and_a_healing_injury() -> None:
    injury = {"text": "a cracked rib", "days": 3, "bane": []}
    state = _state(fight=False, hp=2, injuries=[injury])
    result = _cast(state, Scripted(5, 4), "Mend tide")
    sets = _sets(result)
    assert sets[("pc", "hp")] == 6 and sets[("pc", "injuries")] == []
    assert result.details["spell_rows"][0]["injury"] == "a cracked rib"


def test_healing_never_goes_past_max_hp() -> None:
    state = _state(fight=False)
    state["entities"]["pc"]["hp"] = state["entities"]["pc"]["max_hp"] - 1
    result = _cast(state, Scripted(5, 6), "Mend tide")
    assert result.details["spell_rows"][0]["healed"] == 1


def test_an_area_push_throws_and_knocks_down_who_the_gm_names() -> None:
    state = _state(foes=2)
    result = _cast(state, Scripted(5, 3, 2, 2), "Breaker", targets=["foe1", "foe2"])
    fight = next(d.value for d in result.deltas if d.target == FIGHT_TARGET)
    assert fight["distance"] == {"foe1": 7, "foe2": 6}
    assert set(fight["prone"]) == {"foe1", "foe2"}
    rows = result.details["spell_rows"]
    assert [r["meters"] for r in rows] == [3, 2]


def test_an_area_dodge_and_sizes_it_does_not_move() -> None:
    state = _state(foes=2)
    state["entities"]["foe2"]["size"] = "huge"
    result = _cast(state, Scripted(5, 2, 3), "Breaker", targets=["foe1", "foe2"], dodging=["foe1"])
    rows = {r["id"]: r for r in result.details["spell_rows"]}
    assert rows["foe1"]["defended"] and "no effect" in rows["foe2"]["note"]


def test_indoors_costs_double() -> None:
    result = _cast(_state(), Scripted(5, 1, 1), "Breaker", targets=["foe1"], indoors=True)
    from aigm.rulesets.d20 import magic

    assert RS.pack.magic is not None
    single = magic.cost(RS.pack.magic, RS.pack.spells["Breaker"], 1)
    assert 12 - _sets(result)[("pc", "wp")] == result.details["spell"]["wp"] == 2 * single


def test_test_or_harm_hurts_only_on_a_failed_roll() -> None:
    kept = _cast(_state(), Scripted(5, 3), "Undertow", target="foe1")
    assert kept.details["spell_rows"][0]["test"]["roll"] == 3
    assert ("foe1", "hp") not in _sets(kept)
    hurt = _cast(_state(), Scripted(5, 15, 4), "Undertow", target="foe1")
    assert hurt.details["spell_rows"][0]["raw"] == 4


def test_a_chain_jumps_to_near_foes() -> None:
    state = _state(foes=3)
    state["fight"]["distance"]["foe3"] = 20
    # cast 5, 2D6 on foe1, jump pick 1 of [foe2], 1D6 on foe2; foe3 is too far
    result = _cast(state, Scripted(5, 3, 3, 1, 4), "Crackle", target="foe1")
    rows = result.details["spell_rows"]
    assert [r["id"] for r in rows] == ["foe1", "foe2"]
    assert rows[1]["chain"] and rows[1]["raw"] == 4


def test_ignore_metal_and_ignore_armor() -> None:
    state = _state()
    state["entities"]["foe1"]["armor"] = "Plate"
    assert RS.pack.armor["Plate"].metal
    result = _cast(state, Scripted(5, 3, 3), "Crackle", target="foe1")
    assert result.details["spell_rows"][0]["armor"] == 0


def test_a_spell_for_the_undead_does_nothing_to_the_living() -> None:
    state = _state()
    result = _cast(state, Scripted(5), "Grave hush", target="foe1")
    assert "works only on undead" in result.details["spell_rows"][0]["note"]
    state["entities"]["foe1"]["nature"] = ["undead"]
    result = _cast(state, Scripted(5, 7), "Grave hush", target="foe1")
    assert result.details["spell_rows"][0]["damage"] == 7  # armor doesn't help


def test_an_attack_spell_needs_a_target() -> None:
    with pytest.raises(IntentError, match="needs a target"):
        _cast(_state(), Scripted(5), "Brine dart")
    with pytest.raises(IntentError, match="isn't here"):
        _cast(_state(), Scripted(5), "Breaker", targets=["nobody"])


def test_spell_dice_are_checked_in_the_pack() -> None:
    from aigm.rulesets.d20 import magic

    with pytest.raises(ValueError, match="needs dice"):
        magic._numbers({}, "spells.X", "damage", {}, {})
    with pytest.raises(ValueError, match="test_harm needs a skill"):
        magic._numbers({"dice": [1, 6]}, "spells.X", "test_harm", {}, {})


def test_cast_buttons_aim_at_foes_in_range() -> None:
    from aigm.rulesets.d20 import casting

    state = _state(foes=2)
    state["fight"]["distance"]["foe2"] = 30
    buttons = {r[0]: r[3] for r in casting.rows(RS, "pc", state)}
    assert dict(buttons["Brine dart"].options) == {"foe1": "Foe1"}
    assert dict(buttons["Crackle"].options) == {"foe1": "Foe1"}
    assert dict(buttons["Mend tide"].options) == {"pc": "Wren"}
    action = RS.press("pc", "cast:Brine dart", "foe1", state)
    assert action.params == {"spell": "Brine dart", "target": "foe1"}
    action = RS.press("pc", "cast:Breaker", None, state)
    assert action.params["targets"] == ["foe1", "foe2"]
    calm = {r[0]: r[3] for r in casting.rows(RS, "pc", _state(fight=False))}
    assert not calm["Breaker"].enabled and "who it catches" in calm["Breaker"].reason
