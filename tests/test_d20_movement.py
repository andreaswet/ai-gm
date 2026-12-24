"""Distances in meters: moving, dashing, leaving melee and foes closing in (D-035)."""

from __future__ import annotations

import shutil
from dataclasses import replace
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import FIGHT_TARGET
from aigm.dice import Dice, Roll
from aigm.ruleset import Action, Foe, IntentError, RulesPackError
from aigm.rulesets.d20 import D20
from aigm.rulesets.d20 import fight as fights
from aigm.rulesets.d20.pack import load_rules_pack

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


def _state(meters: int = 0) -> dict:
    fight = fights.join(None, ["pc", "orc"], ["pc"], Dice(1))
    fight = fights.with_distance(fight, "orc", meters)
    orc = {"kind": "character", "name": "Orc", "hp": 6, "max_hp": 6, "attack": 20, "damage": 2}
    return {
        "scene": {"location": None, "present": ["pc", "orc"], "summary": ""},
        "fight": fight,
        "entities": {"pc": {"kind": "character", **RS.new_character({"name": "Wren"})}, "orc": orc},
    }


def _move(button: str, state: dict, option: str | None = None, dice: Dice | None = None):
    action = RS.press("pc", button, option, state)
    return RS.resolve(action, state, dice or Dice(1))


def _orc_distance(result) -> int:
    (delta,) = [d for d in result.deltas if d.target == FIGHT_TARGET]
    return fights.distance(delta.value, "orc")


def test_moving_closer_and_dashing_use_the_packs_meters() -> None:
    assert _orc_distance(_move("move_in", _state(25), "orc")) == 15
    assert _orc_distance(_move("dash_in", _state(25), "orc")) == 5
    assert _orc_distance(_move("dash_in", _state(12), "orc")) == 0  # never past the foe


def test_leaving_melee_takes_an_evade_roll_and_a_failure_gives_a_free_attack() -> None:
    won = _move("move_away", _state(0), dice=Scripted(1))
    assert won.success and _orc_distance(won) == 10 and "moves away" in won.summary
    # A failed evade: the orc (attack 20, d2) hits for 2, less Leather's 1; Wren still moves.
    lost = _move("move_away", _state(0), dice=Scripted(20, 5, 2))
    assert not lost.success and _orc_distance(lost) == 10
    blow = {"attacker": "orc", "name": "Orc", "hit": True, "damage": 1}
    assert lost.details["free"] == [blow]
    assert [(d.target, d.path, d.value) for d in lost.deltas][0] == ("pc", "hp", 12)
    assert "free attack" in RS.narration_brief(lost)


def test_moving_away_from_a_foe_who_is_not_in_melee_needs_no_roll() -> None:
    dice = Scripted()
    result = _move("move_away", _state(3), dice=dice)
    assert _orc_distance(result) == 13 and dice.log == []


def test_a_foe_out_of_reach_closes_in_and_attacks_only_once_there() -> None:
    state = _state(25)
    action = Action("hold", "pc", foes=(Foe("orc"),))
    far = RS.resolve_attacks(action, None, state, Dice(1))
    assert far.details["attacks"] == [] and far.details["moves"] == [{"name": "Orc", "meters": 15}]
    state["fight"] = fights.with_distance(state["fight"], "orc", 5)
    near = RS.resolve_attacks(action, None, state, Dice(1))
    assert near.details["moves"] == [{"name": "Orc", "meters": 0}]
    assert len(near.details["attacks"]) == 1  # it got there and struck


def test_the_panel_shows_how_far_a_foe_is() -> None:
    rows = {row.id: row.detail for row in RS.panel("pc", _state(25)).rows}
    assert "25 m away" in rows["orc"] and "away" not in rows["pc"]


def test_a_pack_without_movement_greys_the_buttons_and_keeps_foes_in_melee() -> None:
    bare = D20(replace(load_rules_pack(SAMPLE), movement=None))
    state = _state(25)
    buttons = {b.id: b for b in bare.panel("pc", state).buttons}
    assert not buttons["move_in"].enabled and "no movement rules" in buttons["move_in"].reason
    with pytest.raises(IntentError):
        bare.press("pc", "move_in", "orc", state)
    action = Action("hold", "pc", foes=(Foe("orc"),))
    assert len(bare.resolve_attacks(action, None, state, Dice(1)).details["attacks"]) == 1


def test_only_a_foe_can_be_moved_toward() -> None:
    with pytest.raises(IntentError):
        RS.resolve(Action("move", "pc", {"toward": "pc"}), _state(5), Dice(1))
    with pytest.raises(IntentError):
        RS.press("pc", "move_in", "ghost", _state(5))


def test_the_packs_combat_table_is_checked(tmp_path: Path) -> None:
    text = (SAMPLE / "rules.toml").read_text()
    folder = tmp_path / "bad"
    folder.mkdir()
    for broken, error in [
        (text.replace("movement = 10", "movement = 0"), "movement"),
        (text.replace('evade_skill = "Evading"', 'evade_skill = "Juggling"'), "evade_skill"),
    ]:
        (folder / "rules.toml").write_text(broken)
        with pytest.raises(RulesPackError, match=error):
            load_rules_pack(folder)
    shutil.rmtree(folder)
    shutil.copytree(SAMPLE, folder)
    assert load_rules_pack(folder).movement == 10


def test_the_narrator_brief_tells_foe_moves_and_distances() -> None:
    action = Action("hold", "pc", foes=(Foe("orc"),))
    far = RS.resolve_attacks(action, None, _state(25), Dice(1))
    brief = RS.narration_brief(far)
    assert (
        "Orc closes in, 15 m away now." in brief and "Distance from the party: Orc 15 m." in brief
    )
    near = RS.resolve_attacks(action, None, _state(5), Dice(1))
    assert "Orc closes in and reaches melee." in RS.narration_brief(near)
    assert "Distance from the party" not in RS.narration_brief(near)


def test_typed_movement_is_in_the_action_schema_and_resolves_like_the_button() -> None:
    kinds = [a["properties"]["kind"]["const"] for a in RS.action_schema()["oneOf"]]
    assert {
        "test",
        "attack",
        "rally",
        "save_life",
        "pick_up",
        "hold",
        "crouch",
        "stand",
        "move",
    }.issubset(kinds)
    typed = Action("move", "pc", {"toward": "orc", "dash": True})
    assert _orc_distance(RS.resolve(typed, _state(25), Dice(1))) == 5


def test_a_character_who_cannot_fight_cannot_move_even_when_typed() -> None:
    typed = Action("move", "pc", {"dash": True})
    down = _state(25)
    down["entities"]["pc"]["hp"] = 0
    bound = _state(25)
    bound["fight"] = {**bound["fight"], "prisoners": ["pc"]}
    for state in (down, bound):
        with pytest.raises(IntentError, match="can't move now|can only try to rally"):
            RS.resolve(typed, state, Dice(1))


def _refusal(state: dict) -> str | None:
    return RS.departure_refusal(state, state, ["pc"], "mill")


def test_a_foe_in_reach_keeps_the_party_from_walking_off() -> None:
    """#821: only a foe who can fight and stands in reach holds the party in the scene."""
    assert "Orc is still within reach" in (_refusal(_state(0)) or "")
    assert _refusal(_state(25)) is None  # moved away out of its reach
    beaten = _state(0)
    beaten["entities"]["orc"]["hp"] = 0
    assert _refusal(beaten) is None
    assert _refusal({**_state(0), "fight": None}) is None


def test_a_flight_from_a_foe_in_reach_is_moving_away() -> None:
    """#837: a typed flight in a fight is the move away, with its evade roll in melee."""
    flight = RS.flight("pc", _state(0))
    assert flight is not None and (flight.kind, flight.params) == ("move", {"flee": True})
    assert RS.flight("pc", {**_state(0), "fight": None}) is None


def test_a_flight_that_ends_out_of_reach_gets_away() -> None:
    """D-227: moving away on a flight, out of every foe's reach, gets the party away."""
    state = _state(0)
    away = RS.resolve(RS.flight("pc", state), state, Dice(1))
    assert away.details["escaped"] is True and "gets away" in away.summary
    plain = RS.resolve(Action("move", "pc"), state, Dice(1))  # a step back, no flight
    assert "escaped" not in plain.details


def test_a_flight_toward_a_place_still_moves_away_from_the_foes() -> None:
    """Play-test 2026-12-23, turn 24: "run back toward the market" came with the market as
    the move's target; a flight moves away from every foe whatever it is aimed at."""
    state = _state(0)
    flight = RS.flight("pc", state)
    assert flight is not None
    toward = replace(flight, params={**flight.params, "toward": "reedcross"})
    away = RS.resolve(toward, state, Dice(1))
    assert away.details["escaped"] is True and "moves away from the foes" in away.summary
