"""Monster reach, flying, swimming and moving after an attack (D-115, issue #423). Uses the
made-up sample reed drake and eel hound only."""

from __future__ import annotations

from pathlib import Path

import pytest
from aigm_d20 import D20, _Changes, monsters, perils
from aigm_d20 import fight as fights
from aigm_d20.pack import load_rules_pack

from aigm import registry
from aigm.dice import Dice, Roll
from aigm.ruleset import Action, Foe, IntentError, Resolution, RulesPackError

SAMPLE = Path(__file__).resolve().parents[3] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)
DIVE, TAIL, *_ = RS.pack.foes["reed-drake"].attacks
WYRM_HOLD = next(a for a in RS.pack.foes["bog-wyrm"].attacks if a.effect == "held")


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


def _sheet(kind: str, **extra: object) -> dict:
    state = {"entities": {"foe": {"kind": "character", "name": kind.title()}}}
    changes = _Changes(state)
    RS._copy_sheet(changes, "foe", kind, RS.pack.foes[kind])
    return {"kind": "character", "name": kind.title(), **changes["foe"], **extra}


def _state(foe: dict, apart: int = 0) -> dict:
    pc = {"kind": "character", **RS.new_character({"name": "Wren"}), "hp": 30, "max_hp": 30}
    fight = {
        "round": 1,
        "pcs": ["pc"],
        "fighters": ["pc", "foe"],
        "joining": [],
        "cards": {"foe": 1, "pc": 5},
    }
    return {
        "scene": {"location": None, "present": ["pc", "foe"], "summary": ""},
        "entities": {"pc": pc, "foe": foe},
        "party": ["pc"],
        "fight": fights.with_distance(fight, "foe", apart),
    }


def _foe_turn(state: dict, *rolls: int) -> Resolution:
    done = Resolution(True, "", details={"picks": [], "targets": []})
    action = Action("freeform", "pc", foes=(Foe("foe"),))
    return RS.resolve_attacks(action, done, state, Scripted(*rolls), "before")


def test_a_long_reach_row_attacks_from_afar_and_the_flier_flies_off() -> None:
    state = _state(_sheet("reed-drake"), apart=20)
    result = _foe_turn(state, 1, 2, 5)  # row 1 can't reach 8 m: rolled again, row 2
    (attack,) = result.details["attacks"]
    assert attack["move"] == TAIL.text and attack["hit"] and attack["hp_after"] < 30
    # It flew 12 m in to its tail's 8 m reach, then off with the 4 m left.
    assert [m["meters"] for m in result.details["moves"]] == [8, 12]
    assert fights.distance(result.deltas[-1].value, "foe") == 12


def test_a_flier_moves_at_its_fly_rate_and_a_swimmer_isnt_slowed() -> None:
    assert RS._movement(_sheet("reed-drake")) == 16
    eel = _sheet("eel-hound", in_water=True)
    assert RS._movement(eel) == 10
    assert perils.melee_banes(eel) == [] and not perils.no_shooting(eel)
    wet = {**RS.new_character({"name": "Wren"}), "in_water": True}
    assert perils.melee_banes(wet) and RS._movement(wet) < RS._movement({})


def test_only_a_shot_or_a_long_weapon_reaches_a_foe_in_the_air() -> None:
    state = _state(_sheet("reed-drake"))
    with pytest.raises(IntentError, match="in the air"):
        RS.resolve(Action("attack", "pc", {"target": "foe"}), state, Dice(1))
    state["entities"]["pc"]["weapon"] = "Hookblade"
    state["entities"]["pc"]["MIG"] = 16
    assert RS.resolve(
        Action("attack", "pc", {"target": "foe", "damage_type": "slash"}), state, Dice(1)
    ).summary


def test_a_reach_row_backs_off_to_its_reach_and_a_hold_stays_close() -> None:
    ground = _sheet("reed-drake", airborne=None)
    fight = fights.with_distance(_state(ground)["fight"], "foe", 0)
    moved, off = monsters.back_off(RS, fight, ground, "foe", TAIL, 0)
    assert off == 8 and fights.distance(moved, "foe") == 8
    assert monsters.back_off(RS, fight, ground, "foe", DIVE, 0) == (fight, 0)
    flier = _sheet("reed-drake")
    assert monsters.back_off(RS, fight, flier, "foe", WYRM_HOLD, 0) == (fight, 0)


@pytest.mark.parametrize(
    ("old", "new", "error"),
    [
        ("fly = 16\n", "", "airborne foe needs fly"),
        ("reach = 8 }", "reach = -1 }", "reach must be a whole number"),
    ],
)
def test_a_bad_sheet_is_refused(tmp_path: Path, old: str, new: str, error: str) -> None:
    text = (SAMPLE / "rules.toml").read_text()
    start = text.index("[foes.reed-drake]")
    head, drake = text[:start], text[start:]
    assert old in drake
    (tmp_path / "rules.toml").write_text(head + drake.replace(old, new, 1))
    with pytest.raises(RulesPackError, match=error):
        load_rules_pack(tmp_path)
