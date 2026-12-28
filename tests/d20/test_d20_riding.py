"""Riding in a fight, mounts and saddle bags (issue #413)."""

from __future__ import annotations

import pytest
from test_d20_foe_moves import Scripted
from test_d20_sneak_attacks import RS
from test_d20_surroundings import _state as _fight_state

from aigm.dice import Dice
from aigm.ruleset import Action, IntentError, Resolution
from aigm.rulesets.d20 import _Changes, riding


def _state(ridden: str | None = "War pony", saddle: bool = True, **fight: object) -> dict:
    state = _fight_state(**fight)
    wren = state["entities"]["p"]
    wren["skills"]["Riding"] = 6
    wren["items"] = {"War pony": 1, "Pony": 1, **({"Saddle": 1} if saddle else {})}
    if ridden:
        wren[riding.RIDING] = ridden
    return state


def _act(state: dict, kind: str, dice: Dice | None = None, **params: object) -> Resolution:
    return RS.resolve(Action(kind, "p", params), state, dice or Dice(1))


def test_only_a_combat_trained_mount_is_ridden_in_a_fight() -> None:
    state = _state(None)
    with pytest.raises(IntentError, match="isn't trained"):
        _act(state, "ride", mount="Pony")
    on = _act(state, "ride", mount="War pony")
    assert [(d.path, d.value) for d in on.deltas] == [(riding.RIDING, "War pony")]
    with pytest.raises(IntentError, match="can be ridden"):
        _act(state, "ride", mount="Mule")
    off = _act(_state(), "ride", off=True)
    assert [(d.path, d.value) for d in off.deltas] == [(riding.RIDING, None)]


def test_a_rider_moves_with_the_mount_and_attacks_with_the_lower_skill() -> None:
    moved = _act(_state(apart=30), "move", toward="rook")
    assert moved.details["moved"] == 16
    hit = _act(_state(), "attack", target="rook")
    assert hit.details["chance"] == 6
    bare = _act(_state(saddle=False), "attack", target="rook")
    assert "riding without a saddle" in bare.details["banes"]


def test_a_lance_needs_a_trained_mount() -> None:
    state = _state(None)
    state["entities"]["p"]["weapon"] = "Lance"
    with pytest.raises(IntentError, match="lance"):
        _act(state, "attack", target="rook")
    mounted = _state()
    mounted["entities"]["p"]["weapon"] = "Lance"
    assert _act(mounted, "attack", target="rook").details["weapon"] == "Lance"


def test_a_rider_breaks_away_with_the_riding_skill() -> None:
    dice = Dice(1)
    _act(_state(apart=0), "move", dice)
    assert "Riding roll" in [r.label for r in dice.log]


def test_foes_may_strike_the_mount_which_dies_at_zero_and_throws_its_rider() -> None:
    state = _state()
    action = RS.press("p", "hold", None, state)
    turn = RS.foe_target(action, Resolution(True, ""), state, Dice(1))
    assert turn is not None and "mount:p" in [o for o, _ in turn.targets]
    changes = _Changes(state)
    log: list[str] = []
    fight = RS._foe_on_mount(changes, state["fight"], "rook", "p", Scripted(1, 8, 8), log)
    assert changes["p"][riding.MOUNT_HP]["War pony"] < 12 and "takes" in log[-1]
    fight, line = riding.hurt(RS, changes, fight, "p", 50)
    assert "dies" in line and changes["p"][riding.RIDING] is None
    assert "War pony" not in changes["p"]["items"] and "p" in fight["prone"]


def test_a_rider_is_harder_to_strike_from_the_ground() -> None:
    state = _state()
    assert riding.from_ground(RS, state["entities"]["p"], state["entities"]["rook"])
    assert not riding.from_ground(RS, state["entities"]["rook"], state["entities"]["p"])


def test_a_rest_heals_the_mounts() -> None:
    state = _state()
    state["entities"]["p"][riding.MOUNT_HP] = {"War pony": 3}
    changes = _Changes(state)
    riding.rest(RS, changes, "p", "stretch", 6, Scripted(4))
    assert changes["p"][riding.MOUNT_HP] == {"War pony": 7}
    riding.rest(RS, changes, "p", "shift", 6, Dice(1))
    assert changes["p"][riding.MOUNT_HP] is None


def test_saddle_bags_add_rows_two_to_an_animal() -> None:
    char = {"items": {"Pony": 1, "Saddle bags": 3}}
    assert riding.bag_rows(RS.pack, char) == 4
    assert riding.bag_rows(RS.pack, {"items": {"Saddle bags": 2}}) == 0
