"""Sea-dwellers: diving lowers every DR, and too long without seawater kills (#488)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from aigm_d20_dr import D20DR, with_rules_pack
from aigm_d20_dr.sheet import DAY

from aigm.dice import Dice
from aigm.dice import Roll as DiceRoll
from aigm.ruleset import Action

SAMPLE = Path(__file__).resolve().parents[3] / "playtests" / "rules" / "d20_dr-sample"


class Script(Dice):
    def __init__(self, *values: int) -> None:
        super().__init__(0)
        self.values = list(values)

    def roll(
        self, count: int, sides: int, label: str = "", by: str | None = None
    ) -> tuple[int, ...]:
        if self.values:
            out = tuple(self.values.pop(0) for _ in range(count))
            assert all(1 <= v <= sides for v in out), (label, out, sides)
            self.log.append(DiceRoll(label, sides, out))
            return out
        return super().roll(count, sides, label)


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _state(rs: D20DR, clock: int = 10, **ann) -> dict:
    base = {**rs.new_character({"name": "Ann"}), "kind": "character", "agility": 0}
    base.update({"hp": 5, "max_hp": 10, "toughness": 1, "features": ["gills"], **ann})
    return {
        "entities": {"ann": base},
        "party": ["ann"],
        "scene": {"location": "deck", "present": ["ann"]},
        "clock": clock,
    }


def _sets(done) -> dict:
    return {d.path: d.value for d in done.deltas if d.target == "ann"}


def _power(rs, state, power):
    return rs.resolve(Action("use_power", "ann", {"power": power}), state, Dice(1))


def test_diving_soaks_and_makes_every_test_easier(rs):
    state = _state(rs, clock=DAY * 3 + 5)
    done = _power(rs, state, "Dive")
    sets = _sets(done)
    assert sets["conditions"] == ["underwater"] and sets["_soaked"] == 3
    state["entities"]["ann"]["conditions"] = ["underwater"]
    test = Action("test", "ann", {"ability": "agility", "difficulty": "usual"})
    assert rs.resolve(test, state, Script(8)).details["test"]["dr"] == 8  # 12 - 4


def test_surfacing_ends_it(rs):
    state = _state(rs, conditions=["underwater"])
    done = _power(rs, state, "Surface")
    assert _sets(done)["conditions"] == []
    assert "Ann is no longer underwater." in done.details["notes"]


def test_too_long_without_seawater_kills(rs):
    first = rs.upkeep(_state(rs), Dice(1))
    assert _sets(first)["_soaked"] == 0  # the first check counts as a day in the sea
    # Toughness +1: two whole days dry is the most. Soaked on day 0.
    warned = rs.upkeep(_state(rs, clock=DAY * 2 + 5, _dawn=1, _soaked=0), Dice(1))
    assert "Ann must be in seawater before the next dawn, or die." in warned.details["notes"]
    assert "dead" not in _sets(warned)
    dead = rs.upkeep(_state(rs, clock=DAY * 3 + 5, _dawn=2, _soaked=0), Dice(1))
    assert _sets(dead)["dead"] is True and _sets(dead)["hp"] == 0
    assert "Ann has gone 2 days without seawater and dies." in dead.details["notes"]


def test_low_toughness_still_gets_a_day(rs):
    state = _state(rs, clock=DAY + 5, _dawn=0, _soaked=0, toughness=-3)
    done = rs.upkeep(state, Dice(1))
    assert "Ann must be in seawater before the next dawn, or die." in done.details["notes"]
    state = _state(rs, clock=DAY * 2 + 5, _dawn=1, _soaked=0, toughness=-3)
    dead = rs.upkeep(state, Dice(1))
    assert _sets(dead)["dead"] is True
    assert "Ann has gone 1 day without seawater and dies." in dead.details["notes"]


def test_the_sheet_tells_when_seawater_is_needed(rs):
    sheet = _state(rs, _soaked=0)["entities"]["ann"]  # Toughness +1: two dry days
    assert ("Seawater", "Needed before dawn of day 4, or death") in rs.sheet_facts(sheet)


def test_a_lift_must_name_a_known_condition(tmp_path):
    shutil.copytree(SAMPLE, tmp_path / "p")
    toml = tmp_path / "p" / "rules.toml"
    text = toml.read_text().replace(
        'effect = "lift"\ncondition = "underwater"', 'effect = "lift"\ncondition = "damp"'
    )
    toml.write_text(text)
    with pytest.raises(Exception, match="unknown condition"):
        with_rules_pack(tmp_path / "p")


def test_days_spent_dead_are_not_dry_days(rs):
    # Soaked on day 5 and died that day; dead through day 8, revived on day 9.
    dead = _state(rs, clock=DAY * 8 + 5, _dawn=5, _soaked=5, died_at=DAY * 5 + 1, dead=True)
    assert _sets(rs.upkeep(dead, Dice(1)))["_soaked"] == 8
    state = _state(rs, clock=DAY * 9 + 5, _dawn=5, _soaked=8, died_at=DAY * 5 + 1)
    done = rs.upkeep(state, Dice(1))
    assert done is None or "dead" not in _sets(done)
    # Brought back in the same upkeep as the death: the death's day counts as wet.
    again = _state(rs, clock=DAY * 7 + 5, _dawn=6, _soaked=1, died_at=DAY * 6)
    assert "dead" not in _sets(rs.upkeep(again, Dice(1)))
    sheet = _state(rs, _soaked=5, died_at=DAY * 8)["entities"]["ann"]
    assert ("Seawater", "Needed before dawn of day 12, or death") in rs.sheet_facts(sheet)
