"""Spells on objects and food, and spells that spare a fall or the cold (issue #439)."""

from __future__ import annotations

from pathlib import Path

from aigm_d20 import D20, SHIFT, _Changes, crafts, lasting, needs

from aigm import registry
from aigm.dice import Dice, Roll
from aigm.ruleset import Action, Resolution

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


SPELLS = ["Crack", "Sizzle", "Featherfall", "Hearth glow"]


def _state(**pc: object) -> dict:
    sheet = RS.new_character({"name": "Wren"})
    mage = {
        **sheet,
        "kind": "character",
        "skills": {**sheet["skills"], "Emberlore": 15},
        "spells": SPELLS,
        "prepared": SPELLS,
        "items": {"Spellbook": 1, "Raw meat": 8},
        "wp": 15,
        "max_wp": 15,
        **pc,
    }
    return {
        "scene": {"location": "hall", "present": ["pc"], "summary": ""},
        "entities": {"pc": mage, "hall": {"kind": "place", "name": "Hall"}},
        "party": ["pc"],
        "clock": 0,
    }


def _cast(state: dict, dice: Dice, spell: str, **params: object) -> Resolution:
    return RS.resolve(Action("cast", "pc", {"spell": spell, **params}), state, dice)


def _sets(result: Resolution) -> dict:
    return {(d.target, d.path): d.value for d in result.deltas if d.op == "set"}


def _with(state: dict, result: Resolution) -> dict:
    pc = dict(state["entities"]["pc"])
    pc.update({p: v for (t, p), v in _sets(result).items() if t == "pc"})
    return {**state, "entities": {**state["entities"], "pc": pc}}


def test_a_shatter_spell_breaks_an_object_ignoring_armor() -> None:
    state = _state()
    # roll 5; power 2: three D8 of 4 against a box of armor 5 and 20 HP
    cracked = _cast(state, Scripted(5, 4, 4, 4), "Crack", object="the strongbox",
                    kind="iron-box", power=2)  # fmt: skip
    assert cracked.details["damage"] == 12 and not cracked.details["broken"]
    assert _sets(cracked)[("hall", crafts.OBJECTS)] == {"the strongbox": 12}
    assert "8 more to break it" in RS.narration_brief(cracked)
    state["entities"]["hall"][crafts.OBJECTS] = {"the strongbox": 12}
    broken = _cast(state, Scripted(5, 4, 4), "Crack", object="the strongbox", kind="iron-box")
    assert broken.details["broken"] and "breaks apart" in RS.narration_brief(broken)


def test_a_cooking_trick_cooks_at_once_without_a_roll() -> None:
    state = _state()
    result = _cast(state, Dice(1), "Sizzle")
    items = _sets(result)[("pc", "items")]
    assert items["Raw meat"] == 2 and items["Trail ration"] == 6  # the pack's most at once
    assert result.details["slip"][0][0] == "Spell" and "roll" not in result.details


def test_a_spell_spares_a_fall() -> None:
    state = _with(_state(), _cast(_state(), Dice(1), "Featherfall"))
    assert lasting.spared(state["entities"]["pc"], "fall") == "Featherfall"
    fell = RS.resolve(
        Action("fall", "pc", {"targets": ["pc"], "meters": 9, "reason": "the bridge gave way"}),
        state,
        Dice(1),
    )
    assert "drifts down gently" in fell.summary and ("pc", "hp") not in _sets(fell)


def test_a_spell_keeps_someone_warm() -> None:
    state = _with(_state(), _cast(_state(), Scripted(5), "Hearth glow"))
    called = RS.resolve(
        Action("cold", "pc", {"targets": ["pc"], "exposed": True, "reason": "a blizzard"}),
        state,
        Dice(1),
    )
    assert "kept warm by Hearth glow" in called.summary and ("pc", "cold") not in _sets(called)
    # already in the cold when the spell runs: no roll while it lasts
    pc = {**state["entities"]["pc"], "cold": {"every": SHIFT, "next": SHIFT}}
    changes = _Changes({**state, "entities": {**state["entities"], "pc": pc}})
    assert needs._cold(RS, changes, "pc", SHIFT, Scripted(20)) == []
    assert changes["pc"]["cold"]["next"] == 2 * SHIFT
