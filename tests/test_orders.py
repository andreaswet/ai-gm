"""Plain-word orders to companions (D-146, issue #641)."""

from __future__ import annotations

import json
from pathlib import Path

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.companions import BOND, COMPANION, LADDER
from aigm.pipeline.orders import (
    ORDERED,
    RISKY,
    TEST,
    order_marks,
    orders_brief,
    parse_orders,
    refusal,
)
from aigm.ruleset import Action, Orders, Resolution

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
POTION = "Healing draught"
DRINK = {"kind": "use_item", "actor": "brin", "params": {"item": POTION}}


def _state(step: int = 0) -> GameState:
    state = GameState(scene=Scene("camp", ["pc", "brin", "ox"]))
    state.add(Entity("camp", "place", {"name": "Camp", "scale": "location"}))
    state.add(Entity("pc", "character", RS.new_character({"name": "Wren"})))
    brin = RS.new_character({"name": "Brin"})
    brin.update(
        {
            "hp": 3,
            "items": {POTION: 1},
            COMPANION: True,
            BOND: {
                "agreed_by": "pc",
                "approves": "a",
                "disapproves": "b",
                "goal": "c",
                "step": step,
            },
        }
    )
    state.add(Entity("brin", "character", brin))
    state.add(Entity("ox", "character", {"name": "Ox", "hp": 5}))
    state.party = ["pc"]
    return state


def _turn(state: GameState, also: list[dict]) -> tuple[GameState, FakeProvider, object]:
    usage = Usage(0, 0, 0.0)
    intent = {"kind": "freeform", "foes": [], "surprise": [], "also": also}
    narrator = FakeProvider([Completion("Brin drinks.", usage)])
    providers = Providers(
        FakeProvider([Completion(json.dumps(intent), usage)]),
        narrator,
        FakeProvider([Completion(json.dumps({"deltas": []}), usage)]),
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
        result = pipeline.run("Brin, drink your potion.", state, 5)
    return result.state, narrator, result.event


def test_an_order_to_drink_a_potion_uses_it_and_heals() -> None:
    after, narrator, event = _turn(_state(), [DRINK])
    brin = after.entities["brin"].attrs
    assert brin.get("items", {}).get(POTION, 0) == 0 and brin["hp"] > 3
    again, _, _ = _turn(_state(), [DRINK])  # the same seed gives the same result
    assert again.entities["brin"].attrs["hp"] == brin["hp"]


def test_an_order_to_someone_not_a_companion_is_dropped() -> None:
    ox = {**DRINK, "actor": "ox"}
    after, _, _ = _turn(_state(), [ox])
    assert after.entities["ox"].attrs["hp"] == 5
    assert parse_orders({"also": [ox]}, _state(), ["pc"], "pc", RS, 1) == []


def test_a_companion_who_refuses_to_take_part_does_not_obey() -> None:
    state = _state(LADDER.index("refuses to take part"))
    assert refusal(state, "brin") == "refuses to take part"
    after, narrator, _ = _turn(state, [DRINK])
    assert after.entities["brin"].attrs["items"] == {POTION: 1}
    sent = narrator.calls[0].messages[-1]["content"]
    assert "Brin does not follow the order: refuses to take part." in sent


def test_a_risky_order_needs_a_persuasion_test_first() -> None:
    assert isinstance(RS, Orders)
    actions = parse_orders({"also": [{**DRINK, "risky": True}]}, _state(), ["pc"], "pc", RS, 1)
    test, order = actions
    assert test.actor == "pc" and test.params == {"skill": RS.pack.npc.persuasion, TEST: True}
    assert order.actor == "brin" and order.params[RISKY] is True
    after, _, event = _turn(_state(), [{**DRINK, "risky": True}])
    persuaded = any(
        r.get("actor") == "pc" and r["success"] for r in event.resolution.details.get("also", [])
    ) or (event.resolution.success and event.action and event.action.actor == "pc")
    drank = after.entities["brin"].attrs.get("items", {}).get(POTION, 0) == 0
    assert drank == persuaded


def test_in_a_fight_a_companion_follows_one_order_a_round() -> None:
    state = _state()
    state.fight = {"round": 2}
    state.entities["brin"].attrs[ORDERED] = 2
    assert refusal(state, "brin") == "already followed an order this round"
    state.fight = {"round": 3}
    assert refusal(state, "brin") is None
    assert len(parse_orders({"also": [DRINK]}, state, ["pc"], "pc", RS, 1)) == 1


def test_a_risky_order_goes_only_on_its_own_passed_test() -> None:
    pipeline = TurnPipeline(RS, Providers(None, None, None), None, TurnPrompts.load(), "pc")  # type: ignore[arg-type]
    order = Action("use_item", "brin", {"item": POTION, RISKY: True})
    lock = Resolution(True, "The lock opens.")  # a success, but not the persuasion test
    done = pipeline._resolve_also([order], _state(), [lock], Dice(seed=1), 1)
    assert done == []


def test_marks_use_the_round_the_order_was_given_in() -> None:
    state = _state()
    state.fight = {"round": 2}
    assert [d.value for d in order_marks(state, ["brin"])] == [2]
    assert ORDERED == "order_round"  # not d20's own tactician mark


def test_a_second_order_to_the_same_companion_is_told_as_refused() -> None:
    second = {"kind": "use_item", "actor": "brin", "params": {"item": "rope"}}
    line = orders_brief(_state(), {"also": [DRINK, second]}, ["pc"], ["brin"])
    assert "Brin does not follow the order: already following another order." in line


def test_in_a_fight_an_order_does_not_take_the_heros_place() -> None:
    usage = Usage(0, 0, 0.0)
    intent = {"kind": "freeform", "foes": [{"id": "ox"}], "surprise": [], "also": [DRINK]}
    providers = Providers(
        FakeProvider([Completion(json.dumps(intent), usage)] * 3),
        FakeProvider([Completion("Brin drinks as the ox charges.", usage)] * 3),
        FakeProvider([Completion(json.dumps({"deltas": []}), usage)] * 3),
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
        result = pipeline.run("Brin, drink your potion!", _state(), 5)
    after = getattr(result, "state", None)
    assert after is not None, "no defence pause expected here"
    assert after.entities["brin"].attrs.get("items", {}).get(POTION, 0) == 0
    assert result.event.action is None or result.event.action.actor == "pc"
