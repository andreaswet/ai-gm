"""What the narrator is told about a fight: size words instead of damage numbers, the fight
rules, and the guards of D-035 and D-036 that are kept in the brief and the prompt."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from aigm_d20 import D20, FIGHT_RULES, SIZE_WORDS, _size
from aigm_d20 import fight as fights

from aigm import registry
from aigm.dice import Dice, Roll
from aigm.pipeline import TurnPrompts
from aigm.ruleset import Action, Foe, Resolution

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


def _state(**pc: object) -> dict:
    fight = fights.join(None, ["pc", "orc"], ["pc"], Dice(1))
    foe = {"kind": "character", "name": "Orc", "hp": 12, "max_hp": 12, "attack": 20, "damage": 4}
    return {
        "scene": {"location": None, "present": ["pc", "orc"], "summary": ""},
        "fight": fight,
        "entities": {
            "pc": {"kind": "character", **RS.new_character({"name": "Wren"}), **pc},
            "orc": foe,
        },
    }


@pytest.mark.parametrize(
    ("damage", "word"),
    [
        (0, "no harm"),
        (1, "a scratch"),  # 1 of 20 HP is 5%
        (2, "a scratch"),  # 10%
        (3, "a light wound"),
        (5, "a light wound"),  # 25%
        (6, "a solid wound"),
        (10, "a solid wound"),  # 50%
        (11, "a heavy wound"),
        (15, "a heavy wound"),  # 75%
        (16, "a terrible wound"),
        (40, "a terrible wound"),
    ],
)
def test_the_size_word_is_the_share_of_full_hp(damage: int, word: str) -> None:
    assert _size(damage, 20) == word
    assert [w for _, w in SIZE_WORDS][0] == "a scratch"


def test_the_player_s_hit_is_told_as_a_size_not_a_number() -> None:
    state = _state()
    result = RS.resolve(RS.press("pc", "attack", "orc", state), state, Scripted(5, 4, 3))
    assert result.details["attack"]["damage"] == 7  # the slip and the bars still have it
    brief = RS.narration_brief(result)
    assert "Wren hits Orc: a heavy wound." in brief  # 7 of 12 HP
    assert not re.search(r"\d+ damage|7", brief.replace("1 ", ""))
    miss = RS.resolve(RS.press("pc", "attack", "orc", state), state, Scripted(15))
    assert "Wren misses Orc." in RS.narration_brief(miss)


def test_a_blow_the_armor_stops_is_told_as_stopped() -> None:
    state = _state()
    state["entities"]["orc"]["armor"] = "Plate"
    result = RS.resolve(RS.press("pc", "attack", "orc", state), state, Scripted(5, 1, 1))
    assert "but the armor stops the blow" in RS.narration_brief(result)


def test_a_foes_hit_and_a_free_attack_are_told_as_sizes() -> None:
    state = _state()
    state["entities"]["orc"].update(attack=20, damage=8)
    action = Action("freeform", "pc", foes=(Foe("orc"),))
    result = RS.resolve_attacks(action, Resolution(True, ""), state, Scripted(5, 6))
    brief = RS.narration_brief(result)
    assert "Orc attacks Wren: hit, a solid wound" in brief  # 5 of 13 HP is 38%
    assert not re.search(r"hit for|\d+ damage", brief)
    moved = RS.resolve(Action("move", "pc", {}), state, Scripted(19, 5, 4))
    assert "free attack as they break away: hit, " in RS.narration_brief(moved)
    assert "damage" not in RS.narration_brief(moved).replace("free attack", "")


def test_the_fight_rules_come_with_a_fight_and_only_then() -> None:
    state = _state()
    fight_brief = RS.narration_brief(
        RS.resolve_attacks(
            Action("freeform", "pc", foes=(Foe("orc"),)), Resolution(True, ""), state, Scripted(20)
        )
    )
    assert FIGHT_RULES in fight_brief
    for rule in ("does nothing more", "keeps the weapon", "never landing", "never as numbers"):
        assert rule in FIGHT_RULES
    assert "no reason to start or prolong a fight" in FIGHT_RULES
    plain = RS.resolve(Action("test", "pc", {"skill": "Climbing"}), state, Scripted(5))
    assert FIGHT_RULES not in RS.narration_brief(plain)


def test_a_critical_pick_is_told_in_words() -> None:
    state = _state()
    state["entities"]["pc"]["weapon"] = "Spear"
    action = RS.press("pc", "attack", "orc", state)
    first = RS.resolve(action, state, Scripted(1, 5, 3, 2))
    from aigm.ruleset import Pick

    done = RS.choose(action, first, Pick("crit_armor"), state, Dice(1))
    assert "goes through the armor" in RS.narration_brief(done)
    assert not re.search(r"\d+ damage in all", RS.narration_brief(done))


def test_the_narrator_prompt_keeps_quoted_words_exact_and_never_scripts_a_pc() -> None:
    system = " ".join(TurnPrompts.load().narrator.system.split())
    assert "words in quotation marks are used exactly as written" in system
    assert "Never speak, decide or feel for the player." in system
    assert "don't quote them" not in system
