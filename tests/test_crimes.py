"""Places remember the player's crimes (D-083, issue #306)."""

from __future__ import annotations

import json

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import EntityRecord, MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.crimes import CRIMES, crime_deltas, crimes_brief
from aigm.pipeline.minds import people_brief
from aigm.pipeline.render import _entity_line

RS = registry.load("simple_d6")
THEFT = {"what": "Stole a purse from the baker", "place": "market", "victim": "baker"}


def _state() -> GameState:
    state = GameState(scene=Scene("market", ["pc", "baker", "guard"]))
    state.add(Entity("town", "place", {"name": "Eastwick", "scale": "location"}))
    market = {"name": "The Market", "scale": "area", "inside": "town"}
    state.add(Entity("market", "place", market))
    state.add(Entity("road", "place", {"name": "The Road", "scale": "location"}))
    state.add(Entity("pc", "character", {"name": "Wren"}))
    state.add(Entity("baker", "character", {"name": "Hob"}))
    state.add(Entity("guard", "character", {"name": "Sergeant Ash"}))
    state.party = ["pc"]
    return state


def _apply(state: GameState, report: dict) -> GameState:
    deltas, bad = crime_deltas(report, state, ["pc"])
    assert bad == []
    for delta in deltas:
        state.entities[delta.target].attrs[delta.path] = delta.value
    return state


def _turn(report: dict, state: GameState, narrator: FakeProvider | None = None) -> GameState:
    usage = Usage(0, 0, 0.0)
    providers = Providers(
        FakeProvider([Completion('{"kind":"freeform"}', usage)]),
        narrator or FakeProvider([Completion("The market bustles.", usage)]),
        FakeProvider([Completion(json.dumps({"deltas": [], **report}), usage)]),
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
        return pipeline.run("I look around.", state, 1).state


def test_a_theft_a_guard_saw_is_wanted_and_listed_on_return() -> None:
    row = {**THEFT, "seen_by": ["guard"], "guard": True}
    state = _turn({"crimes": [row]}, _state())
    (crime,) = state.entities["market"].attrs[CRIMES]
    assert crime["status"] == "wanted" and crime["known_by"] == ["guard"] and crime["n"] == 1
    # Twenty turns later, elsewhere and then back: the brief lists it here only.
    state.turn = 21
    state.scene = Scene("road", ["pc"])
    assert crimes_brief(state) == ""
    state.scene = Scene("market", ["pc"])
    usage = Usage(0, 0, 0.0)
    narrator = FakeProvider([Completion("Heads turn.", usage)])
    _turn({}, state, narrator)
    sent = narrator.calls[0].messages[-1]["content"]
    assert "The player's crimes, known in this place" in sent
    assert "at The Market against Hob: Stole a purse from the baker [wanted]" in sent


def test_a_crime_seen_by_nobody_is_listed_under_nobody() -> None:
    state = _apply(_state(), {"crimes": [{**THEFT, "seen_by": "nobody"}]})
    assert state.entities["market"].attrs[CRIMES][0]["status"] == "suspected"
    assert crimes_brief(state) == ""
    assert "crime" not in people_brief(state, ["pc"], {})
    # Nor does the raw record reach the narrator through memory.
    line = _entity_line(EntityRecord(state.entities["market"], 1))
    assert "purse" not in line and "The Market" in line


def test_a_witness_knows_and_telling_a_guard_makes_it_wanted() -> None:
    state = _apply(_state(), {"crimes": [{**THEFT, "seen_by": ["baker"]}]})
    brief = people_brief(state, ["pc"], {})
    hob, ash = brief.split("- Sergeant Ash")
    assert "crime" in hob and "crime" not in ash
    assert crimes_brief(state) == ""
    state = _apply(
        state, {"crimes_told": [{"place": "market", "crime": 1, "to": "guard", "guard": True}]}
    )
    crime = state.entities["market"].attrs[CRIMES][0]
    assert crime["status"] == "wanted" and crime["known_by"] == ["baker", "guard"]
    # Common talk in the town reaches anyone there.
    state.entities["market"].attrs[CRIMES][0]["status"] = "suspected"
    state = _apply(
        state, {"crimes_told": [{"place": "market", "crime": 1, "to": "common in town"}]}
    )
    assert "[suspected]" in crimes_brief(state)


def test_a_settled_crime_leaves_the_brief() -> None:
    state = _apply(_state(), {"crimes": [{**THEFT, "seen_by": ["guard"], "guard": True}]})
    state = _apply(
        state, {"crimes_settled": [{"place": "market", "crime": 1, "reason": "Paid a fine"}]}
    )
    crime = state.entities["market"].attrs[CRIMES][0]
    assert crime["status"] == "settled" and crime["reason"] == "Paid a fine"
    assert crimes_brief(state) == "" and "crime" not in people_brief(state, ["pc"], {})
    again = {"crimes_settled": [{"place": "market", "crime": 1, "reason": "Pardoned"}]}
    assert "settled" in crime_deltas(again, state, ["pc"])[1][0][1]


def test_bad_rows_are_dropped_with_a_reason() -> None:
    rows = [
        {**THEFT, "place": "baker", "seen_by": "nobody"},
        {**THEFT, "what": "", "seen_by": "nobody"},
        {**THEFT, "victim": "pc", "seen_by": "nobody"},
        {**THEFT, "seen_by": ["ghost"]},
        {**THEFT, "seen_by": "nobody", "guard": True},
    ]
    told = [{"place": "market", "crime": 9, "to": "guard"}]
    deltas, bad = crime_deltas({"crimes": rows, "crimes_told": told}, _state(), ["pc"])
    assert deltas == [] and len(bad) == 6
    # A crime changes once a turn.
    report = {
        "crimes": [{**THEFT, "seen_by": "nobody"}],
        "crimes_told": [{"place": "market", "crime": 1, "to": "guard"}],
    }
    assert "already changed" in crime_deltas(report, _state(), ["pc"])[1][0][1]
