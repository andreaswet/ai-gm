"""A place's details change after a lasting change (D-086, issue #308)."""

from __future__ import annotations

import json

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.extraction import check_extracted
from aigm.ruleset import StateDelta

RS = registry.load("simple_d6")


def _state() -> GameState:
    state = GameState(scene=Scene("bank", ["pc"]))
    state.add(Entity("town", "place", {"name": "Eastwick", "scale": "location"}))
    bank = {
        "name": "The Bank",
        "scale": "area",
        "inside": "town",
        "description": "A squat stone counting house.",
        "vault_door": "the vault door is locked",
    }
    state.add(Entity("bank", "place", bank))
    state.add(Entity("pc", "character", {"name": "Wren"}))
    state.party = ["pc"]
    return state


def _turn(deltas: list[dict], state: GameState) -> GameState:
    usage = Usage(0, 0, 0.0)
    report = {"deltas": deltas, "scene": {"came_along": []}}
    providers = Providers(
        FakeProvider([Completion('{"kind":"freeform"}', usage)]),
        FakeProvider(
            [Completion("The lock gives with a click; the vault door swings open.", usage)]
        ),
        FakeProvider([Completion(json.dumps(report), usage)]),
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
        return pipeline.run("I pick the lock.", state, 1).state


def test_a_picked_lock_rewrites_the_detail_instead_of_adding_one() -> None:
    opened = {
        "op": "set",
        "target": "bank",
        "path": "vault_door",
        "value": "the vault door is open",
    }
    state = _turn([opened], _state())
    attrs = state.entities["bank"].attrs
    assert attrs["vault_door"] == "the vault door is open"
    assert [v for v in attrs.values() if isinstance(v, str) and "vault" in v] == [
        "the vault door is open"
    ]
    burned = {"op": "set", "target": "bank", "path": "description", "value": "A burned-out shell."}
    state = _turn([burned], state)
    assert state.entities["bank"].attrs["description"] == "A burned-out shell."


def test_where_a_place_is_and_its_names_still_cannot_be_rewritten() -> None:
    state = _state()

    def why(path: str, value: object) -> str | None:
        return check_extracted(StateDelta("set", "bank", path, value), state, ["pc"])

    assert why("scale", "location") and why("inside", "bank") and why("name", "The Vault")
    assert why("crimes", []) and why("new_detail", "a hole in the wall")
    assert why("vault_door", "") and why("vault_door", 3)
    assert "word limit" in (why("description", " ".join(["word"] * 61)) or "")
    assert why("vault_door", "the vault door is open") is None
