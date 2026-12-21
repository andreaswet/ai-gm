"""Learning magic and moving WP (D-101, issue #387)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm import registry
from aigm.dice import Dice, Roll
from aigm.ruleset import Action, IntentError, Resolution
from aigm.rulesets.d20 import D20, study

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


def _state(**pc: object) -> dict:
    sheet = RS.new_character({"name": "Wren"})
    mage = {
        **sheet,
        "kind": "character",
        "WIT": 14,
        "skills": {**sheet["skills"], "Tidecraft": 12},
        "spells": ["Still water"],
        "prepared": [],
        "items": {"Spellbook": 1},
        "marks": ["Tidecraft"],
        "wp": 10,
        "max_wp": 12,
        **pc,
    }
    teacher = {
        "kind": "character",
        "name": "Old Mags",
        "skills": {"Tidecraft": 15, "Emberlore": 14},
        "spells": ["Brine dart", "Long listening", "Drip"],
        "wp": 8,
        "max_wp": 12,
    }
    return {
        "scene": {"location": None, "present": ["pc", "mags"], "summary": ""},
        "entities": {"pc": mage, "mags": teacher},
        "party": ["pc"],
        "clock": 0,
    }


def _act(state: dict, kind: str, dice: Dice, **params: object) -> Resolution:
    return RS.resolve(Action(kind, "pc", params), state, dice)


def _sets(result: Resolution) -> dict:
    return {(d.target, d.path): d.value for d in result.deltas if d.op == "set"}


def test_a_trick_takes_a_stretch_and_no_roll() -> None:
    result = _act(_state(), "learn_spell", Dice(1), spell="Drip", source="teacher", teacher="mags")
    sets = _sets(result)
    assert result.success and sets[("pc", "spells")] == ["Still water", "Drip"]
    assert ("pc", study.UNRECORDED) not in sets and ("pc", "marks") not in sets


def test_a_spell_from_a_teacher_uses_the_mark_and_must_be_written_down() -> None:
    state = _state()
    learned = _act(
        state, "learn_spell", Scripted(16, 3), spell="Long listening", source="teacher",
        teacher="mags",
    )  # fmt: skip
    sets = _sets(learned)
    assert learned.success and "a teacher" in [b for k, b in learned.details["slip"] if k == "Boon"]
    assert sets[("pc", "marks")] == [] and sets[("pc", study.UNRECORDED)] == ["Long listening"]
    state["entities"]["pc"] = {
        **state["entities"]["pc"],
        "spells": sets[("pc", "spells")],
        study.UNRECORDED: ["Long listening"],
        "marks": [],
    }
    with pytest.raises(IntentError, match="isn't written"):
        _act(state, "prepare", Dice(1), spells=["Long listening"])
    written = _act(state, "record_spell", Dice(1), spell="Long listening")
    assert _sets(written)[("pc", study.UNRECORDED)] == []


def test_learning_checks_marks_teachers_and_prerequisites() -> None:
    with pytest.raises(IntentError, match="advancement mark"):
        _act(_state(marks=[]), "learn_spell", Dice(1), spell="Brine dart", source="teacher",
             teacher="mags")  # fmt: skip
    with pytest.raises(IntentError, match="doesn't know"):
        _act(_state(), "learn_spell", Dice(1), spell="Mend tide", source="teacher",
             teacher="mags")  # fmt: skip
    with pytest.raises(IntentError, match="needs one of"):
        _act(_state(spells=[]), "learn_spell", Dice(1), spell="Long listening",
             source="grimoire")  # fmt: skip
    with pytest.raises(IntentError, match="no school"):
        _act(_state(), "learn_spell", Dice(1), spell="Crackle", source="grimoire")


def test_a_found_grimoire_rolls_the_study_skill_without_a_boon() -> None:
    failed = _act(_state(), "learn_spell", Scripted(19), spell="Brine dart", source="grimoire")
    assert not failed.success and failed.details["skill"] == "Stories"
    assert _sets(failed)[("pc", "marks")] == []  # the mark is spent either way


def test_a_new_school_takes_the_ability_a_teacher_and_a_week() -> None:
    with pytest.raises(IntentError, match="ability"):
        _act(_state(), "learn_school", Dice(1), school="Emberlore", teacher="mags")
    state = _state(abilities=["Spark of the gift"])
    result = _act(state, "learn_school", Scripted(3), school="Emberlore", teacher="mags")
    assert _sets(result)[("pc", "skills")]["Emberlore"] == RS.pack.base(14)
    assert result.details["time_of_day"].startswith("Day 8")


def test_a_student_who_dies_during_the_week_learns_no_school() -> None:
    # issue #799: starving to death on day 3 of the week means no roll and no school
    state = _state(abilities=["Spark of the gift"], hp=2)
    rolled = Scripted(3)
    result = _act(state, "learn_school", rolled, school="Emberlore", teacher="mags")
    sets = _sets(result)
    assert not result.success and "dies before their study is done" in result.summary
    assert sets[("pc", "dead")] is True and ("pc", "skills") not in sets
    assert ("pc", study.TALENT_SCHOOLS) not in sets
    assert not any("roll" in roll.label for roll in rolled.log)
    assert result.details["hazard_lines"].count("Wren dies of hunger") == 1


def test_a_failed_school_roll_teaches_nothing_but_takes_the_week() -> None:
    state = _state(abilities=["Spark of the gift"], items={"Spellbook": 1, "Trail ration": 9})
    state["entities"]["pc"]["WIT"] = 3
    result = _act(state, "learn_school", Dice(2), school="Emberlore", teacher="mags")
    sets = _sets(result)
    assert not result.success and ("pc", "skills") not in sets
    assert ("pc", study.TALENT_SCHOOLS) not in sets and ("pc", "dead") not in sets


def test_a_student_who_dies_writing_a_spell_does_not_write_it() -> None:
    sick = {"disease": "Marsh ague", "next": 1, "ill": True, "dies": 1}
    state = _state(unrecorded=["Long listening"], sick=sick)
    result = _act(state, "record_spell", Dice(1), spell="Long listening")
    sets = _sets(result)
    assert not result.success and sets[("pc", "dead")] is True
    assert ("pc", study.UNRECORDED) not in sets


def test_wp_moves_between_caster_and_target() -> None:
    state = _state(spells=["Share strength"], prepared=["Share strength"])
    given = _act(state, "cast", Scripted(5, 4), spell="Share strength", target="mags")
    assert _sets(given)[("mags", "wp")] == 12 and _sets(given)[("pc", "wp")] == 10 - 2 - 4
    taken = _act(
        state, "cast", Scripted(5, 5, 3), spell="Share strength", target="mags",
        direction="take", unwilling=True,
    )  # fmt: skip
    assert "an unwilling target" in taken.details["banes"]
    assert _sets(taken)[("mags", "wp")] == 5
