"""Monster curses, foes that come back, and weak spots high up (D-113, issue #430). Uses
the made-up sample hollow wisp and hill hulk only."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from aigm import registry
from aigm.dice import Dice, Roll
from aigm.ruleset import Action
from aigm.rulesets.d20 import D20, SHIFT, _Changes, casting, monsters
from aigm.rulesets.d20 import fight as fights
from aigm.rulesets.d20.lasting import _dispel

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)
CURSE = RS.pack.foes["hollow-wisp"].attacks[0]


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


def _sheet(kind: str, **extra: object) -> dict:
    state = {"entities": {"foe": {"kind": "character", "name": kind.title()}}}
    changes = _Changes(state)
    RS._copy_sheet(changes, "foe", kind, RS.pack.foes[kind])
    return {"kind": "character", "name": kind.title(), **changes["foe"], **extra}


def _state(foe: dict) -> dict:
    return {
        "scene": {"location": None, "present": ["pc", "foe"], "summary": ""},
        "entities": {"pc": {"kind": "character", **RS.new_character({"name": "Wren"})}, "foe": foe},
        "party": ["pc"],
        "fight": {
            **fights.join(None, ["pc", "foe"], ["pc"], Dice(1)),
            "cards": {"pc": 1, "foe": 2},
        },
    }


def _curse(roll: int) -> tuple[dict, _Changes]:
    state = _state(_sheet("hollow-wisp"))
    changes = _Changes(state)
    _, out = RS._monster_effect(
        CURSE, state, state["fight"], changes, "foe", "pc", Scripted(roll, 1), "pc"
    )
    return out, changes


def test_a_curse_row_rolls_its_own_list_and_dispel_lifts_it() -> None:
    out, changes = _curse(1)
    (curse,) = changes["pc"]["curses"]
    assert curse == {"text": "Your words come out backwards.", "ends": 4, "dispel": True}
    assert "Each morning a D4 roll of 1 ends it" in out["log"]
    assert not CURSE.dodge
    lifted = _dispel(changes, "pc", 1, replace(RS.pack.spells[next(iter(RS.pack.spells))]))
    assert lifted == {"dispelled": "Your words come out backwards."}
    assert changes["pc"]["curses"] == []


def test_a_lasting_curse_cant_be_dispelled() -> None:
    _, changes = _curse(4)
    assert not any(c.get("dispel") for c in changes["pc"].get("curses", []))


def test_a_blinding_curse_is_rolled_each_shift() -> None:
    _, changes = _curse(2)
    (curse,) = changes["pc"]["curses"]
    assert curse["blind"] and curse["every"] == "shift"
    assert monsters.blind(changes["pc"], 10**6)  # until the curse ends
    lines = casting.mornings(RS, changes, 0, SHIFT, Scripted(1))
    assert lines and "free of a curse" in lines[0]
    assert not monsters.blind(changes["pc"], 0)


def test_a_returning_foe_is_banished_and_comes_back() -> None:
    state = _state(_sheet("hollow-wisp"))
    changes = _Changes(state)
    harm: list = []
    RS._hurt(changes, "foe", 50, False, True, harm)
    wisp = changes["foe"]
    assert not wisp.get("dead") and wisp["hp"] == 0 and wisp["banished_until"] == SHIFT
    assert harm == [{"name": "Hollow-Wisp", "what": "is banished for a shift"}]
    (line,) = RS._death_lines({"harm": harm})  # what the narrator is told
    assert "isn't dead and will return" in line
    assert monsters.returning(state, changes, SHIFT - 1) == []
    (line,) = monsters.returning(state, changes, SHIFT)
    assert "returns" in line and changes["foe"]["hp"] == 10


def test_laid_to_rest_ends_it_for_good() -> None:
    state = _state(_sheet("hollow-wisp", hp=0, banished_until=SHIFT))
    call = Action("lay_to_rest", "pc", {"targets": ["foe"], "reason": "its bones are buried"})
    assert RS.cannot_act(call, state) is None
    result = RS.resolve(call, state, Dice(1))
    paths = {d.path: d.value for d in result.deltas}
    assert paths["dead"] and paths["laid_to_rest"] and paths["banished_until"] is None


def test_climbing_on_reaches_the_weak_spot_for_double_damage() -> None:
    state = _state(_sheet("hill-hulk"))
    climb = RS.resolve(Action("climb_on", "pc", {"target": "foe"}), state, Scripted(1, 1))
    assert climb.success and ("set", "pc", "climbed_on", "foe") in [
        (d.op, d.target, d.path, d.value) for d in climb.deltas
    ]
    pc = {**state["entities"]["pc"], "climbed_on": "foe"}
    assert monsters.high_hit(pc, "foe", state["entities"]["foe"], False, {})
    assert not monsters.high_hit(
        state["entities"]["pc"], "foe", state["entities"]["foe"], False, {}
    )
    assert monsters.high_hit({}, "foe", state["entities"]["foe"], True, {"from_above": True})
    state["entities"]["pc"] = pc
    # a hit: rolls 2 under Blades, sword d8 = 4, damage bonus d4 = 2: (4 + 2) * 2
    result = RS.resolve(Action("attack", "pc", {"target": "foe"}), state, Scripted(2, 4, 2))
    hp = [d.value for d in result.deltas if d.target == "foe" and d.path == "hp"]
    assert hp[0] == 40 - 12 and result.details["high_spot"]


def test_a_climber_must_hang_on_each_turn() -> None:
    state = _state(_sheet("hill-hulk"))
    state["entities"]["pc"] = {**state["entities"]["pc"], "climbed_on": "foe"}
    changes = _Changes(state)
    assert monsters.hang_on(RS, state, changes, Scripted(1), []) == []
    lines = monsters.hang_on(RS, state, changes, Scripted(20, 3, 4), [])
    assert lines == ["Wren falls off Hill-Hulk and takes 7 damage"]
    assert changes["pc"]["climbed_on"] is None
