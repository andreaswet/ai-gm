"""Companions told to wait, go home or come along (D-282, #1009)."""

from __future__ import annotations

import json

from aigm import registry
from aigm.core import SCENE_TARGET, Entity, GameState, Scene
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.companions import stays_at
from aigm.pipeline.stays import TOLD, journeyed, order_deltas
from aigm.ruleset import STAYS, TRAVELLERS, Resolution, StateDelta

RS = registry.load("simple_d6")
BOND = {"agreed_by": "pc", "approves": "a", "disapproves": "b", "goal": "c", "step": 0}


def _state() -> GameState:
    places = {p: Entity(p, "place", {"name": p.title()}) for p in ("inn", "dock", "farm")}
    mara = {"name": "Mara", "companion": True, "companionship": BOND, "home": "farm"}
    people = {
        "pc": Entity("pc", "character", {"name": "Ash"}),
        "mara": Entity("mara", "character", mara),
    }
    return GameState(entities={**places, **people}, scene=Scene("inn", ["pc", "mara"]))


def _play(
    state: GameState,
    said: str,
    to: str | None = None,
    told: tuple = (),
    rules=RS,
    kind="freeform",
    **more: object,
):
    """One turn; the report always claims Mara came along, as a careless model would."""
    scene = {"came_along": ["mara"], "shown": [], **({"location": to} if to else {}), **more}
    report = {"deltas": [], "scene": scene, TOLD: list(told)}
    texts = (json.dumps({"kind": kind, "params": {}}), "It rains.", json.dumps(report))
    providers = Providers(*(FakeProvider([Completion(t, Usage(0, 0, 0.0))]) for t in texts))
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(rules, providers, memory, TurnPrompts.load(), "pc")
        result = pipeline.run(said, state, 1)
    return result.state, providers.narrator.calls[0].messages[-1]["content"]


def _order(order: str, quote: str) -> dict:
    return {"id": "mara", "order": order, "quote": quote}


def test_a_companion_told_to_wait_waits_until_told_to_come() -> None:
    state, _ = _play(_state(), "Mara, wait here.", "dock", (_order("wait", "wait here"),))
    assert state.scene.present == ["pc"] and stays_at(state, "mara") == "inn"
    state, brief = _play(state, "I look around.", "farm", arrived=["mara"])
    assert "mara" not in state.scene.present  # whatever the report says
    assert "Mara (mara) is a companion and stays at Inn" in brief
    state, _ = _play(state, "I go back to the inn.", "inn")
    assert "mara" in state.scene.present and stays_at(state, "mara") == "inn"
    state, _ = _play(state, "Come along, Mara.", "dock", (_order("come", "Come along"),))
    assert "mara" in state.scene.present and stays_at(state, "mara") is None


def test_they_wait_and_come_along_whatever_the_report_leaves_out() -> None:
    waiting = _state()
    waiting.entities["mara"].attrs[STAYS] = "inn"
    state, _ = _play(waiting, "I sit down.", came_along=[], left=["mara"])
    assert "mara" in state.scene.present  # the party is still where she waits
    come = (_order("come", "Come along"),)
    state, _ = _play(waiting, "Come along, Mara.", "dock", come, came_along=[])
    assert "mara" in state.scene.present and stays_at(state, "mara") is None
    waiting.entities["mara"].attrs["dead"] = True
    state, _ = _play(waiting, "Come along, Mara.", "dock", come, came_along=[])
    assert "mara" not in state.scene.present


def test_one_told_to_come_on_a_journey_the_rules_resolve_comes_too() -> None:
    class Journeys(type(RS)):
        def resolve(self, action, state, dice):
            arrive = StateDelta("set", SCENE_TARGET, "location", "dock")
            return Resolution(True, "They reach the dock.", [arrive])

    waiting = _state()
    waiting.entities["mara"].attrs[STAYS] = "inn"
    come = (_order("come", "Come along"),)
    state, _ = _play(
        waiting, "Come along, Mara. To the dock!", None, come, Journeys(), "rest", came_along=[]
    )
    assert state.scene.location == "dock" and "mara" in state.scene.present


def test_a_journey_the_rules_made_without_them_leaves_them_waiting() -> None:
    state = _state()
    state.entities["mara"].attrs[STAYS] = "inn"
    told = {TOLD: [_order("come", "Come along")]}
    for party, left in ((["pc"], True), (["pc", "mara"], False), (None, False)):
        trip = Resolution(True, "They ride.", [], {} if party is None else {TRAVELLERS: party})
        journey = journeyed([None, trip])
        deltas, bad = order_deltas(told, state, ["mara"], "inn", "Come along!", journey)
        assert (not deltas, len(bad) == 1) == (left, left)


def test_go_home_sends_them_home_and_without_a_home_they_wait() -> None:
    state, _ = _play(_state(), "Go home, Mara.", None, (_order("home", "Go home"),))
    assert "mara" not in state.scene.present
    assert state.entities["mara"].attrs["last_place"] == "farm"
    state, _ = _play(state, "I walk to the farm.", "farm")
    assert "mara" in state.scene.present
    homeless = _state()
    del homeless.entities["mara"].attrs["home"]
    state, _ = _play(homeless, "Go home, Mara.", None, (_order("home", "Go home"),))
    assert "mara" in state.scene.present and stays_at(state, "mara") == "inn"


def test_only_the_players_words_to_a_companion_here_and_never_in_a_fight() -> None:
    state = _state()
    for row in (
        _order("wait", "stay put"),
        _order("sit", "wait"),
        {**_order("wait", "wait"), "id": "pc"},
    ):
        deltas, bad = order_deltas({TOLD: [row]}, state, ["pc", "mara"], "inn", "Mara, wait.")
        assert deltas == [] and len(bad) == 1
    state.fight = {"round": 1}
    row = _order("wait", "wait")
    assert order_deltas({TOLD: [row]}, state, ["mara"], "inn", "Mara, wait.")[0] == []


def test_an_order_ends_when_they_leave_the_party() -> None:
    state = _state()
    state.entities["mara"].attrs.update({STAYS: "inn", "companion": False})
    state, _ = _play(state, "I walk on.")
    assert state.entities["mara"].attrs[STAYS] is None
