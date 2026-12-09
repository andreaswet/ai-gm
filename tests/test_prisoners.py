"""Prisoners and what foes do with a beaten party (D-035, issue #370)."""

from __future__ import annotations

import pytest
from test_foe_morale import RS, Scripted, _state

from aigm.dice import Dice
from aigm.ruleset import Action, IntentError, Resolution
from aigm.rulesets.d20 import fight as fights
from aigm.rulesets.d20 import prisoners

TAKE = [{"choice": "take", "option": None, "phase": "after"}]


def _calm(state: dict) -> dict:
    """The same scene after the fight."""
    return {**state, "fight": None}


def _beaten(pick: str | None, dice: Dice, **wren: object):
    state = _state(hp=8, aim="rob")
    state["entities"]["p"].update(hp=1, items={"Rope": 1}, coins={"mark": 3}, **wren)
    targets = [{"foe": "rook", "target": pick, "reason": "why", "phase": "after"}] if pick else []
    action = RS.press("p", "hold", None, state)
    resolution = Resolution(True, "", [], {"picks": TAKE, "targets": targets})
    return state, action, RS.resolve_attacks(action, resolution, state, dice)


def _set(result: Resolution, target: str, path: str) -> object:
    return [d.value for d in result.deltas if d.target == target and d.path == path][-1]


def test_a_surrendered_foe_taken_prisoner_stays_one_and_cannot_attack() -> None:
    state = _calm(_state(hp=8, surrendered=True))
    taken = RS.resolve(Action("take_prisoner", "p", {"target": "rook"}), state, Dice(1))
    assert _set(taken, "rook", prisoners.PRISONER_OF) == "p"
    state["entities"]["rook"].update(prisoner_of="p", surrendered=None)
    fight = _state(hp=8)
    fight["entities"]["rook"].update(prisoner_of="p")
    action = RS.press("p", "hold", None, fight)
    result = RS.resolve_attacks(action, Resolution(True, ""), fight, Dice(1))
    assert result.details["attacks"] == []
    assert fights.state_word(None, "rook", fight["entities"]["rook"]) == "a prisoner"


def test_only_the_beaten_or_surrendered_can_be_taken() -> None:
    with pytest.raises(IntentError, match="hasn't surrendered"):
        RS.resolve(Action("take_prisoner", "p", {"target": "rook"}), _calm(_state(8)), Dice(1))
    with pytest.raises(IntentError, match="outside a fight"):
        RS.resolve(Action("take_prisoner", "p", {"target": "rook"}), _state(0), Dice(1))


def test_a_guarded_prisoner_cannot_simply_be_freed_but_can_slip_free() -> None:
    state = _calm(_state(hp=8))
    state["entities"]["jay"] = {"kind": "character", "name": "Jay", "prisoner_of": "rook"}
    state["scene"]["present"].append("jay")
    with pytest.raises(IntentError, match="still guards"):
        RS.resolve(Action("free_prisoner", "p", {"target": "jay"}), state, Dice(1))
    state["entities"]["rook"]["hp"] = 0
    freed = RS.resolve(Action("free_prisoner", "p", {"target": "jay"}), state, Dice(1))
    assert _set(freed, "jay", prisoners.PRISONER_OF) is None
    state["entities"]["p"]["prisoner_of"] = "rook"
    slip = RS.resolve(
        Action("free_prisoner", "p", {"target": "p", "skill": "Sneaking"}), state, Scripted(1)
    )
    assert slip.success and _set(slip, "p", prisoners.PRISONER_OF) is None
    stuck = RS.resolve(
        Action("free_prisoner", "p", {"target": "p", "skill": "Sneaking"}), state, Scripted(20)
    )
    assert not stuck.success and not stuck.deltas


def test_a_bound_character_cannot_attack() -> None:
    state = _state(hp=8)
    state["entities"]["p"]["prisoner_of"] = "rook"
    assert "prisoner" in str(RS.cannot_act(Action("attack", "p", {"target": "rook"}), state))


def test_the_gm_is_asked_what_foes_do_with_a_beaten_party() -> None:
    state, action, _ = _beaten(None, Dice(1))
    turn = RS.foe_target(action, Resolution(True, "", [], {"picks": TAKE}), state, Dice(1))
    assert turn is not None and turn.foe == "rook" and "usually wants to rob" in turn.question
    assert [o for o, _ in turn.targets] == ["rob", "capture", "kill", "leave"]


def test_robbers_take_everything_and_leave() -> None:
    _, _, result = _beaten("rob", Dice(1))
    assert result.details["outcome"] == "lost"
    assert _set(result, "p", "items") == {} and _set(result, "rook", "items") == {"Rope": 1}
    assert _set(result, "rook", "coins") == {"mark": 3}
    assert any(d.op == "remove" and d.value == "rook" for d in result.deltas)
    assert "Wren is robbed." in RS.narration_brief(result)


def test_captors_must_keep_a_dying_character_alive() -> None:
    # Rook hits (2) for 6, Wren falls; Rook's Mending (npc 5) rolls 3: saved, 4 HP back,
    # and the injury check (1) passes.
    _, _, kept = _beaten("capture", Scripted(2, 6, 3, 4, 1))
    assert _set(kept, "p", prisoners.PRISONER_OF) == "rook" and _set(kept, "p", "hp") == 4
    _, _, lost = _beaten("capture", Scripted(2, 6, 18))
    assert not any(d.path == prisoners.PRISONER_OF for d in lost.deltas)
    assert "fails to keep Wren alive" in RS.narration_brief(lost)


def test_killers_finish_the_party_and_leavers_go() -> None:
    _, _, killed = _beaten("kill", Dice(1))
    assert _set(killed, "p", "dead") is True
    _, _, left = _beaten("leave", Dice(1))
    assert not any(d.target == "p" and d.path == "dead" for d in left.deltas)
    assert any(d.op == "remove" and d.value == "rook" for d in left.deltas)


def test_each_pick_replays_from_the_seed() -> None:
    for pick in ("rob", "capture", "kill", "leave"):
        assert _beaten(pick, Dice(7))[2] == _beaten(pick, Dice(7))[2]


def test_a_foe_whose_leader_is_down_is_asked_once_and_a_steady_one_never() -> None:
    state = _state(hp=8)
    boss = {**state["entities"]["rook"], "name": "Boss", "hp": 0, "leader": True}
    state["entities"]["boss"] = boss
    state["scene"]["present"].append("boss")
    state["fight"]["fighters"].append("boss")
    state["fight"]["cards"]["boss"] = 3
    action = RS.press("p", "hold", None, state)
    turn = RS.foe_target(action, Resolution(True, ""), state, Dice(1))
    assert turn is not None and "its leader is down" in turn.question
    asked = {**state, "fight": {**state["fight"], "morale": {"rook": ["its leader is down"]}}}
    assert RS.foe_target(action, Resolution(True, ""), asked, Dice(1)) is None
    state["entities"]["rook"]["never_breaks"] = True
    assert RS.foe_target(action, Resolution(True, ""), state, Dice(1)) is None
