"""Poison and disease run by code (issue #363, D-094)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from aigm_d20 import D20, DAY, SHIFT, STRETCH, _Changes
from aigm_d20.pack import MonsterAttack, load_rules_pack

from aigm.core import GameState
from aigm.core.delta import apply_delta
from aigm.dice import Dice, Roll
from aigm.ruleset import JSON, Action, IntentError, Resolution, RulesPackError

SAMPLE = Path(__file__).resolve().parents[3] / "playtests" / "rules" / "sample"
PACK = load_rules_pack(SAMPLE)
RULES = D20(PACK)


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


def _state(**pc: object) -> JSON:
    """Wren (GRT 13, 13 HP), Ash, a guard NPC with no attributes and a monster."""
    entities = {
        "pc": {
            "kind": "character",
            **RULES.new_character({"name": "Wren"}),
            "items": {"Trail ration": 9},  # food and sleep are tested on their own (#365)
            "slept": {"at": 99 * DAY},
            **pc,
        },
        "ash": {
            "kind": "character",
            **RULES.new_character({"name": "Ash"}),
            "items": {"Trail ration": 9},
            "slept": {"at": 99 * DAY},
        },
        "guard": {
            "kind": "character",
            "name": "Guard",
            "hp": 12,
            "max_hp": 12,
            "abilities": ["Thick hide"],
        },
        "wyrm": {"kind": "character", "name": "Wyrm", "hp": 30, "creature": "monster"},
    }
    return GameState.from_json(
        {"scene": {"present": list(entities)}, "party": ["pc", "ash"], "entities": entities}
    ).to_json()


def _apply(state: JSON, result: Resolution | None) -> JSON:
    game = GameState.from_json(state)
    for delta in result.deltas if result else []:
        game = apply_delta(game, delta)
    return game.to_json()


def _poison(state: JSON, poison: str, *dice: int, target: str = "pc", **more: object) -> tuple:
    params = {"targets": [target], "poison": poison, "reason": "a bad drink", **more}
    result = RULES.resolve(Action("poison", "pc", params), state, Scripted(*dice))
    return _apply(state, result), result


def _upkeep(state: JSON, *dice: int) -> tuple[JSON, Resolution | None]:
    result = RULES.upkeep(state, Scripted(*dice))
    return _apply(state, result), result


def _elapse(state: JSON, rounds: int, *dice: int) -> tuple[JSON, JSON]:
    changes = _Changes(state)
    details = RULES._elapse(state, changes, rounds, Scripted(*dice), "pc")
    return _apply(state, Resolution(True, "", changes.deltas)), details


def test_full_lethal_poison_hurts_each_later_turn_until_an_antidote() -> None:
    state, result = _poison(_state(items={"Antidote": 1}), "Adder venom", 15, 5)
    assert result.details["exposed"][0]["resisted"] is False
    assert state["entities"]["pc"]["poisoned"]["kind"] == "lethal"
    state, _ = _upkeep(state)  # not on the turn it was taken
    assert state["entities"]["pc"]["hp"] == 13
    state, result = _upkeep(state, 3)
    assert state["entities"]["pc"]["hp"] == 10
    assert "The poison hurts Wren." in RULES.narration_brief(result)
    state, _ = _upkeep(state, 2)
    assert state["entities"]["pc"]["hp"] == 8
    cure = RULES.resolve(Action("use_item", "pc", {"item": "Antidote"}), state, Dice(1))
    state = _apply(state, cure)
    assert state["entities"]["pc"].get("poisoned") is None
    assert state["entities"]["pc"].get("items") == {}
    assert _upkeep(state)[1] is None or state["entities"]["pc"]["hp"] == 8


def test_resisted_lethal_poison_hurts_once() -> None:
    state, result = _poison(_state(), "Adder venom", 2, 15)
    assert result.details["exposed"][0]["resisted"] is True
    state, _ = _upkeep(state)
    state, _ = _upkeep(state, 4)
    state, _ = _upkeep(state, 4)
    assert state["entities"]["pc"]["hp"] == 9
    assert state["entities"]["pc"].get("poisoned") is None


def test_lethal_poison_at_0_hp_drops_a_player_character_into_death_rolls() -> None:
    state, _ = _poison(_state(hp=2), "Adder venom", 15, 5)
    state, _ = _upkeep(state)
    state, _ = _upkeep(state, 4)
    pc = state["entities"]["pc"]
    assert pc["hp"] == 0 and pc["death"] is not None and pc.get("poisoned") is None


def test_paralysing_poison_freezes_on_a_failed_roll_and_wears_off_after_a_stretch() -> None:
    state, _ = _poison(_state(), "Stiffroot", 15, 5)
    assert "worn" in state["entities"]["pc"]["conditions"]
    state, _ = _upkeep(state)
    state, _ = _upkeep(state, 20)
    assert RULES.cannot_act(Action("test", "pc", {"skill": "Climbing"}), state) == (
        "Wren is frozen by poison this round"
    )
    state, _ = _upkeep(state, 1)
    assert RULES.cannot_act(Action("test", "pc", {"skill": "Climbing"}), state) is None
    state, _ = _elapse(state, STRETCH)
    assert state["entities"]["pc"].get("poisoned") is None
    assert "worn" in state["entities"]["pc"]["conditions"]  # the condition heals as usual


def test_limited_paralysing_poison_gives_only_the_condition() -> None:
    state, _ = _poison(_state(), "Stiffroot", 1, 15)
    assert state["entities"]["pc"]["conditions"] == ["worn"]
    assert state["entities"]["pc"].get("poisoned") is None


def test_sleeping_poison_puts_to_sleep_and_a_blow_or_antidote_wakes() -> None:
    state, _ = _poison(_state(items={"Antidote": 1}), "Dream moss", 15, 5)
    assert "clumsy" in state["entities"]["pc"]["conditions"]
    state, _ = _upkeep(state)
    state, result = _upkeep(state, 20)
    assert state["entities"]["pc"]["asleep"]["until"] == SHIFT
    assert RULES.cannot_act(Action("test", "pc", {"skill": "Climbing"}), state) == (
        "Wren is asleep"
    )
    hurt = RULES.resolve(
        Action("hazard", "pc", {"source": "trap", "reason": "a trap"}), state, Dice(2)
    )
    assert _apply(state, hurt)["entities"]["pc"].get("asleep") is None
    cure = RULES.resolve(
        Action("use_item", "ash", {"item": "Antidote", "targets": ["pc"]}),
        {
            **state,
            "entities": {
                **state["entities"],
                "ash": {**state["entities"]["ash"], "items": {"Antidote": 1}},
            },
        },
        Dice(1),
    )
    assert "the poison stops working" in cure.summary
    state, details = _elapse(state, SHIFT)
    assert state["entities"]["pc"].get("asleep") is None
    assert "Wren wakes up" in details["hazard_lines"]


def test_monsters_shrug_off_poison_and_npcs_roll_against_max_hp() -> None:
    _, result = _poison(_state(), "Adder venom", target="wyrm")
    assert "poison has no effect" in result.summary
    _, result = _poison(_state(), "Adder venom", 9, 15, target="guard")
    assert result.details["exposed"][0]["roll"] == "9 against 9; poison 15 against 11"
    assert result.details["exposed"][0]["resisted"] is True


def test_a_dose_is_used_up_and_needed() -> None:
    state = _state(items={"Vial of adder venom": 1})
    state, result = _poison(state, "Adder venom", 15, 5, target="guard", dose=True)
    assert state["entities"]["pc"]["items"] == {}
    assert "Wren uses up a Vial of adder venom" in result.summary
    with pytest.raises(IntentError, match="carries no dose"):
        _poison(state, "Adder venom", target="guard", dose=True)


def test_a_monster_attack_row_can_poison() -> None:
    row = MonsterAttack("It bites.", effect="poison", poison="Adder venom")
    state = _state()
    changes = _Changes(state)
    _, out = RULES._monster_effect(row, state, None, changes, "wyrm", "pc", Scripted(15, 5), "pc")
    assert out["log"] == ["Wren suffers its full effect: Wren takes harm every turn until cured"]
    assert changes["pc"]["poisoned"]["pc"] is True


def _sick(*dice: int, **pc: object) -> JSON:
    params = {"targets": ["pc"], "disease": "Marsh ague", "reason": "foul water"}
    result = RULES.resolve(Action("disease", "pc", params), _state(**pc), Scripted(*dice))
    return _apply(_state(**pc), result)


def test_a_disease_sets_in_after_a_day_then_rolls_daily_until_won() -> None:
    assert _sick(1, 15)["entities"]["pc"].get("sick") is None
    state = _sick(15, 5)
    assert state["entities"]["pc"]["sick"] == {"disease": "Marsh ague", "next": DAY, "ill": False}
    state, details = _elapse(state, DAY, 3)
    pc = state["entities"]["pc"]
    assert pc["hp"] == 10 and "feverish" in pc["conditions"] and pc["sick"]["ill"]
    assert details["hazard_lines"] == ["Wren falls ill with the Marsh ague"]
    state, _ = _elapse(state, DAY, 15, 16, 5, 2)  # lost (a bane from the fever): worse
    assert state["entities"]["pc"]["hp"] == 8
    state, details = _elapse(state, DAY, 3, 4, 15)  # won: cured
    assert state["entities"]["pc"].get("sick") is None
    assert details["hazard_lines"] == ["Wren recovers from the Marsh ague"]


def test_no_healing_while_ill_and_death_a_day_after_0_hp() -> None:
    state = _sick(15, 5, hp=3)
    state, _ = _elapse(state, DAY, 4)
    assert state["entities"]["pc"]["hp"] == 0 and state["entities"]["pc"].get("death") is None
    rest = Action(
        "rest",
        "pc",
        {
            "unit": "shift",
            "safe": True,
            "safety_reason": "an inn",
            "interrupted": False,
            "reason": "quiet",
        },
    )
    rested = RULES.resolve(
        rest,
        {
            **state,
            "entities": {
                **state["entities"],
                "pc": {
                    **state["entities"]["pc"],
                    "hp": 5,
                    "sick": {**state["entities"]["pc"]["sick"], "dies": 9 * DAY},
                },
            },
        },
        Dice(3),
    )
    assert all(d.path != "hp" for d in rested.deltas)
    state, details = _elapse(state, DAY)
    assert state["entities"]["pc"]["dead"] is True
    assert "Wren dies of the Marsh ague" in details["hazard_lines"]


def test_a_carer_rolls_the_healing_skill_with_a_boon_from_herbs() -> None:
    state = _sick(15, 5)
    state, _ = _elapse(state, DAY, 3)
    state["entities"]["ash"]["items"] = {"Fever moss": 2}
    dice = Scripted(2, 18, 15)
    result = RULES.resolve(Action("tend_sick", "ash", {"target": "pc"}), state, dice)
    assert dice.log[0].label == "Ash tends against Marsh ague" and len(dice.log[0].results) == 2
    state = _apply(state, result)
    assert state["entities"]["pc"].get("sick") is None


def test_bad_poison_data_is_rejected(tmp_path: Path) -> None:
    text = (SAMPLE / "rules.toml").read_text()
    (tmp_path / "rules.toml").write_text(text.replace('kind = "lethal"', 'kind = "fiery"'))
    with pytest.raises(RulesPackError, match="kind"):
        load_rules_pack(tmp_path)
    (tmp_path / "rules.toml").write_text(text.replace('poison = "Adder venom"', 'poison = "Nope"'))
    with pytest.raises(RulesPackError, match="poison"):
        load_rules_pack(tmp_path)


def test_a_pack_without_poison_offers_no_poison_action() -> None:
    bare = D20(replace(PACK, poison=None, disease=None))
    kinds = {spec["properties"]["kind"]["const"] for spec in bare.action_schema()["oneOf"]}
    assert not {"poison", "disease", "tend_sick"} & kinds
    assert {"poison", "disease", "tend_sick"} <= {
        spec["properties"]["kind"]["const"] for spec in RULES.action_schema()["oneOf"]
    }
