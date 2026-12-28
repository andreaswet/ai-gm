"""Monster attacks that hold, carry, possess, freeze, blind or chill (D-111, issue #422).
Uses the made-up sample gloom kite and bog wyrm only."""

from __future__ import annotations

from pathlib import Path

import pytest
from aigm_d20 import D20, STRETCH, _Changes, lasting, monsters
from aigm_d20 import fight as fights
from aigm_d20.pack import load_rules_pack

from aigm import registry
from aigm.dice import Dice, Roll
from aigm.ruleset import Action, IntentError, RulesPackError

SAMPLE = Path(__file__).resolve().parents[3] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)
WEB, SNATCH, DROP, STARE, FREEZE, RAKE = RS.pack.foes["gloom-kite"].attacks
COIL = RS.pack.foes["bog-wyrm"].attacks[5]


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


def _state() -> dict:
    kite = {
        "kind": "character",
        "name": "Kite",
        "foe_kind": "gloom-kite",
        "creature": "monster",
        "hp": 16,
        "max_hp": 16,
    }
    return {
        "scene": {"location": None, "present": ["pc", "bo", "kite"], "summary": ""},
        "entities": {
            "pc": {"kind": "character", **RS.new_character({"name": "Wren"})},
            "bo": {"kind": "character", **RS.new_character({"name": "Bo"})},
            "kite": kite,
        },
        "party": ["pc", "bo"],
        "fight": {
            **fights.join(None, ["pc", "bo", "kite"], ["pc", "bo"], Dice(1)),
            "cards": {"kite": 1, "pc": 2, "bo": 3},
        },
    }


def _effect(row, state: dict, dice: Dice) -> tuple[dict, dict, _Changes]:
    changes = _Changes(state)
    fight, out = RS._monster_effect(row, state, state["fight"], changes, "kite", "pc", dice, "pc")
    return fight, out, changes


def test_a_held_victim_cannot_move_and_breaks_free_with_a_roll() -> None:
    state = _state()
    _, out, changes = _effect(WEB, state, Scripted(20))  # the evade roll to avoid it fails
    hold = lasting.held(changes["pc"])
    assert hold["skill"] == "MIG" and hold["power"] == 3 and "held fast" in out["log"][0]
    state["entities"]["pc"] = changes["pc"]
    assert "held fast" in RS.cannot_act(Action("move", "pc", {}), state)
    dice = Scripted(1)
    free = RS.resolve(Action("break_free", "pc", {"helper": "bo"}), state, dice)
    assert free.success and ["Bane", "Kite's hold is strong"] in free.details["slip"]
    assert len(dice.log[-1].results) == 1  # Bo's help cancels the bane
    assert not lasting.held({**changes["pc"], **{d.path: d.value for d in free.deltas}})


def test_a_web_can_be_avoided_and_a_grip_hurts_a_failed_try() -> None:
    _, out, changes = _effect(WEB, _state(), Scripted(1))  # the evade roll succeeds
    assert "isn't caught" in out["log"][0] and not lasting.held(changes["pc"])
    state = _state()
    changes = _Changes(state)
    RS._monster_effect(COIL, state, state["fight"], changes, "kite", "pc", Dice(1), "pc")
    state["entities"]["pc"] = changes["pc"]
    stuck = RS.resolve(Action("break_free", "pc", {}), state, Scripted(20, 3))
    assert not stuck.success and "takes 3 damage" in stuck.summary


def test_a_downed_monster_lets_go() -> None:
    state = _state()
    _, _, changes = _effect(WEB, state, Scripted(20))
    state["entities"]["pc"] = changes["pc"]
    state["entities"]["kite"] = {**state["entities"]["kite"], "hp": 0}
    later = _Changes(state)
    assert "Wren is free" in monsters.let_go(RS, state, later, Dice(1), [])
    assert not lasting.held(later["pc"])


def test_a_carried_victim_is_dropped_on_the_monsters_next_turn() -> None:
    state = _state()
    _, out, changes = _effect(SNATCH, state, Scripted(4))
    assert changes["pc"]["carried"] == {"by": "kite", "meters": 6}
    state["entities"]["pc"] = changes["pc"]
    assert "carried aloft" in RS.cannot_act(Action("move", "pc", {}), state)
    later = _Changes(state)
    harm: list = []
    lines = monsters.drop(RS, state, later, "kite", Scripted(2, 2, 2), "pc", harm, {})
    assert lines and lines[0] == "Kite drops Wren" and later["pc"]["carried"] is None
    assert later["pc"]["hp"] < state["entities"]["pc"]["hp"]  # the fall hurts
    assert monsters.drop(RS, state, _Changes(_state()), "kite", Dice(1), "pc", [], {}) is None


def test_a_drop_now_row_drops_at_once() -> None:
    _, out, changes = _effect(DROP, _state(), Scripted(2))
    assert "lifted 5 m and dropped" in out["log"][0] and not changes["pc"].get("carried")


def test_possession_costs_the_next_turn_on_a_failed_roll() -> None:
    state = _state()
    fight, out, _ = _effect(STARE, state, Scripted(20, 20))  # a bane: two dice
    assert "is possessed" in out["log"][0] and "pc" in fight["reacted"]
    fight, out, _ = _effect(STARE, state, Scripted(1, 1))
    assert "fights off" in out["log"][0] and "pc" not in fight.get("reacted", [])


def test_frozen_rolls_to_act_and_chill_stops_healing() -> None:
    state = _state()
    _, out, changes = _effect(FREEZE, state, Scripted(2))
    assert changes["pc"]["frozen"] == {"stuck": False} and changes["pc"]["chilled"]
    state["entities"]["pc"] = changes["pc"]
    later = _Changes(state)
    assert monsters.thaw(RS, state, later, Scripted(20)) == ["Wren is too frozen to act this round"]
    state["entities"]["pc"] = later["pc"]
    assert "too frozen" in RS.cannot_act(Action("attack", "pc", {"target": "kite"}), state)
    again = _Changes(state)
    assert monsters.thaw(RS, state, again, Scripted(1)) == ["Wren shakes off the chill"]
    from aigm_d20 import needs

    assert needs.no_healing(changes["pc"]) == ("hp", "wp")
    warm = Action("cold", "pc", {"targets": ["pc"], "exposed": False, "reason": "by the fire"})
    result = RS.resolve(warm, state, Dice(1))
    assert any(d.path == "chilled" and d.value is None for d in result.deltas)


def test_a_blinded_character_fights_as_in_darkness() -> None:
    state = _state()
    _, _, changes = _effect(RAKE, state, Scripted(2))
    assert changes["pc"]["blind_until"] == STRETCH
    state["entities"]["pc"] = changes["pc"]
    state["fight"]["cards"] = {"pc": 1, "bo": 2, "kite": 3}
    swing = RS.resolve(Action("attack", "pc", {"target": "kite"}), state, Scripted(20))
    assert not swing.success and "swings at nothing" in swing.summary
    with pytest.raises(IntentError, match="can't dash"):
        RS.resolve(Action("move", "pc", {"dash": True, "toward": "kite"}), state, Dice(1))
    assert not monsters.blind(changes["pc"], STRETCH)  # it wears off after a stretch


@pytest.mark.parametrize(
    ("old", "new", "error"),
    [
        ('effect = "held", avoid = "Evading", escape = "MIG"', 'effect = "held"', "escape roll"),
        ('escape = "MIG", escape_bane', 'escape = "LUCK", escape_bane', "attribute or skill"),
        ('effect = "carry", lift = [1, 6],', 'effect = "carry",', "lift dice"),
    ],
)
def test_a_bad_row_is_refused(tmp_path: Path, old: str, new: str, error: str) -> None:
    text = (SAMPLE / "rules.toml").read_text()
    assert old in text
    (tmp_path / "rules.toml").write_text(text.replace(old, new, 1))
    with pytest.raises(RulesPackError, match=error):
        load_rules_pack(tmp_path)
