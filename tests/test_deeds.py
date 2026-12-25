"""What people remember the player for (D-273, #991)."""

from __future__ import annotations

from pathlib import Path

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.core.delta import apply_deltas
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.deeds import (
    KEPT,
    REMEMBERS,
    REPAID,
    RIPE,
    due,
    due_brief,
    memories,
    memory_deltas,
    memory_lines,
    repaid_deltas,
)
from aigm.pipeline.minds import people_brief
from aigm.pipeline.relations import priced_acts
from aigm.ruleset import Resolution, StateDelta

SAVED = {"id": "tova", "kind": "defining act", "witness": "seen", "what": "You pulled me out."}


def _state(*rows: dict) -> GameState:
    tova = {"name": "Tova", **({REMEMBERS: list(rows)} if rows else {})}
    return GameState(
        entities={
            "pc": Entity("pc", "character", {"name": "Ash"}),
            "tova": Entity("tova", "character", tova),
            "dock": Entity("dock", "place", {"name": "The Dock"}),
        },
        scene=Scene(location="dock", present=["pc", "tova"]),
        clock=7,
    )


def _after(
    state: GameState, *acts: dict, turn: int = 1, knows: object = None
) -> tuple[GameState, list]:
    felt, _, counted = priced_acts({"acts": list(acts), "knows": knows}, state, ["pc"])
    deeds, bad = memory_deltas(counted, state, turn)
    return apply_deltas(state, [*felt, *deeds]), bad


def test_in_a_party_of_several_the_memory_names_the_hero() -> None:
    _, _, counted = priced_acts({"acts": [SAVED]}, _state(), ["pc"])
    (delta,), _ = memory_deltas(counted, _state(), 1, hero="pc")
    state = apply_deltas(_state(), [delta])
    assert memories(state, "tova")[0]["hero"] == "pc"
    assert memory_lines(state, "tova")[0].startswith('remembers of Ash: "You pulled me out."')


def test_a_big_deed_is_kept_with_its_place_and_time() -> None:
    state, bad = _after(_state(), SAVED)
    assert bad == []
    assert memories(state, "tova") == [
        {"what": "You pulled me out.", "good": True, "at": 7, "turn": 1, "place": "dock"}
    ]
    assert 'remembers: "You pulled me out." (at The Dock)' in people_brief(state, ["pc"], {})


def test_small_acts_hearsay_and_the_same_kindness_again_leave_none() -> None:
    for act in ({**SAVED, "kind": "small help"}, {**SAVED, "witness": "heard"}):
        assert memories(_after(_state(), act)[0], "tova") == []
    helped = {**SAVED, "kind": "real help"}
    state = _after(_after(_state(), helped)[0], helped, turn=2)[0]
    assert len(memories(state, "tova")) == 1


def test_only_the_act_that_changed_their_feelings_is_remembered() -> None:
    betrayed = {**SAVED, "kind": "betrayal", "what": "You sold me out."}
    state = _after(_state(), {**SAVED, "kind": "small help"}, betrayed)[0]
    assert memories(state, "tova") == []  # code turned the second act down
    met = [{"id": "tova", "first_meeting": "hostile"}]
    assert memories(_after(_state(), SAVED, knows=met)[0], "tova") == []


def test_a_big_act_needs_its_words() -> None:
    for what in (None, "", "word " * 16):
        state, bad = _after(_state(), {**SAVED, "what": what})
        assert memories(state, "tova") == [] and len(bad) == 1


def _memory(n: int, **more: object) -> dict:
    return {"what": f"Deed {n}.", "good": False, "at": 0, "turn": n, **more}


def test_a_full_memory_drops_a_repaid_one_first_then_the_oldest() -> None:
    rows = [_memory(n) for n in range(KEPT)]
    state = _after(_state(*rows), SAVED, turn=9)[0]
    assert [m["what"] for m in memories(state, "tova")][0] == "Deed 1."
    rows[3]["repaid"] = True
    kept = [m["what"] for m in memories(_after(_state(*rows), SAVED, turn=9)[0], "tova")]
    assert "Deed 3." not in kept and "Deed 0." in kept and len(kept) == KEPT


def test_a_memory_is_offered_when_ripe_and_repaid_only_once() -> None:
    state = _state(_memory(1))
    assert due(state, ["pc"], RIPE) is None
    owed = due(state, ["pc"], 1 + RIPE)
    assert owed is not None and owed[0] == "tova"
    assert due_brief(state, owed, "$name/$how/$what") == "\nTova/a wrong/Deed 1."
    told = "Tova cuts your rope and smiles."
    row = {"id": "tova", "quote": "cuts your rope"}
    for wrong in ({**row, "quote": "kisses you"}, {**row, "id": "pc"}):
        assert repaid_deltas({REPAID: [wrong]}, state, owed, told)[0] == []
    paid, bad = repaid_deltas({REPAID: [row]}, state, owed, told)
    state = apply_deltas(state, paid)
    assert bad == [] and due(state, ["pc"], 99) is None
    assert memory_lines(state, "tova") == ['remembers: "Deed 1.", repaid']
    assert repaid_deltas({REPAID: [row]}, state, None, told)[0] == []


def test_someone_away_or_dead_is_not_offered() -> None:
    state = _state(_memory(1))
    state.entities["tova"].attrs["dead"] = True
    assert due(state, ["pc"], 9) is None
    state = _state(_memory(1))
    state.scene.present.remove("tova")
    assert due(state, ["pc"], 9) is None


def test_a_turn_whose_rules_take_coins_is_saved(monkeypatch) -> None:
    ruleset = registry.load("d20_dr", Path(__file__).parents[1] / "playtests/rules/d20_dr-sample")
    spend = StateDelta("set", "pc", "coins", {"silver": 4})
    monkeypatch.setattr(ruleset, "resolve", lambda *_: Resolution(True, "pays", [spend]))
    state = GameState(scene=Scene(None, ["pc"]))
    attrs = {k: v for k, v in ruleset.new_character({"name": "Wren"}).items() if k != "kind"}
    state.add(Entity("pc", "character", {**attrs, "coins": {"silver": 5}}))
    replies = ('{"kind":"test","params":{"ability":"presence"}}', "You pay.", '{"deltas":[]}')
    providers = Providers(*(FakeProvider([Completion(t, Usage(0, 0, 0.0))]) for t in replies))
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(ruleset, providers, memory, TurnPrompts.load(), "pc")
        after = pipeline.run("I pay the ferryman.", state, 1).state
    assert after.entities["pc"].attrs["coins"] == {"silver": 4}
