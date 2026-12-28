"""Foes that shoot (issue #339): a sheet foe with a ranged weapon shoots from where it stands,
only a shield parries its shot, a dragon parry gives no counterattack, and a thrower throws
once."""

from __future__ import annotations

from pathlib import Path

from aigm_d20 import D20
from aigm_d20 import fight as fights

from aigm import registry
from aigm.core import FIGHT_TARGET
from aigm.dice import Dice, Roll
from aigm.ruleset import Resolution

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


def _state(meters: int, weapon: str = "Sling", first: bool = False, **pc: object) -> dict:
    fight = fights.join(None, ["pc", "foe"], ["pc"], Dice(1))
    fight["cards"] = {"pc": 2, "foe": 1} if first else {"pc": 1, "foe": 2}
    fight = fights.with_distance(fight, "foe", meters)
    foe = {
        "kind": "character",
        "name": "Poacher",
        "foe_kind": "poacher",
        "creature": "humanoid",
        "hp": 8,
        "max_hp": 8,
        "skills": {"Slings": 13, "Evading": 11, "Blades": 12},
        "weapon": weapon,
        "armor": "Leather",
    }
    me = {"kind": "character", **RS.new_character({"name": "Wren"}), **pc}
    return {
        "scene": {"location": None, "present": ["pc", "foe"], "summary": ""},
        "fight": fight,
        "entities": {"pc": me, "foe": foe},
    }


def _hold(state: dict, dice: Dice, picks: list | None = None, phase: str = "after"):
    action = RS.press("pc", "hold", None, state)
    base = Resolution(True, "", [], {"picks": picks or []})
    return RS.resolve_attacks(action, base, state, dice, phase)


def _defences(state: dict) -> dict:
    action = RS.press("pc", "hold", None, state)
    return {c.id: c for c in RS.defence_choices(action, None, state, Scripted(4), "before")}


def _fight_after(result) -> dict:
    return [d.value for d in result.deltas if d.target == FIGHT_TARGET][-1]


def test_a_foe_with_a_sling_shoots_from_where_it_stands() -> None:
    # Slings 13: rolls 4 and hits; the d4 shows 3, the damage bonus none; Leather 1 vs
    # blunt adds 2, so 3 less 3.
    result = _hold(_state(15), Scripted(4, 3, 4))
    (row,) = result.details["attacks"]
    assert row["hit"] and row["shot"] == 15 and row["banes"] == []
    assert fights.distance(_fight_after(result), "foe") == 15  # it didn't move
    assert "a shot or throw from 15 m" in RS.narration_brief(result)


def test_a_foe_out_of_double_range_comes_only_as_close_as_its_range() -> None:
    result = _hold(_state(60), Scripted(4, 3, 4))
    assert fights.distance(_fight_after(result), "foe") == 50
    assert result.details["attacks"] == []
    near = _hold(_state(45), Scripted(4, 3, 4))  # moves to 35 and shoots with a bane
    (row,) = near.details["attacks"]
    assert row["shot"] == 35 and row["banes"] == ["beyond 20 m"]


def test_only_a_shield_parries_a_shot() -> None:
    choices = _defences(_state(15, first=True))
    assert not choices["parry"].enabled
    assert choices["parry"].reason == "Only a shield can parry Poacher's shot."
    assert choices["dodge"].enabled
    assert _defences(_state(15, first=True, shield="Club"))["parry"].enabled


def test_a_dragon_parry_with_a_shield_gives_no_counterattack() -> None:
    state = _state(15, first=True, shield="Club")
    picks = [{"choice": "parry", "option": "Club", "phase": "before"}]
    result = _hold(state, Scripted(4, 1), picks, "before")  # the parry rolls a 1
    (row,) = result.details["attacks"]
    assert row["defended"] and row["counter"] is None


def test_a_thrower_throws_once_and_its_weapon_lands_by_the_target() -> None:
    result = _hold(_state(10, "Javelin"), Scripted(4, 5))
    (row,) = result.details["attacks"]
    assert row["shot"] == 10
    sets = {d.path: d.value for d in result.deltas if d.target == "foe"}
    assert sets["weapon"] is None and sets["dropped_weapon"] == "Javelin"
    melee = _hold(_state(0, "Javelin"), Scripted(4, 5))
    assert "shot" not in melee.details["attacks"][0]  # in reach it strikes


def test_the_same_seed_gives_the_same_shots() -> None:
    assert _hold(_state(15), Dice(4)) == _hold(_state(15), Dice(4))
