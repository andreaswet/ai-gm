"""What people remember the player for (D-273, #991)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.core.delta import apply_deltas
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import EntityRecord, MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.deeds import (
    REMEMBERS,
    REPAID,
    RIPE,
    SHOWN,
    due,
    due_brief,
    memories,
    memory_deltas,
    memory_lines,
    repaid_deltas,
)
from aigm.pipeline.extraction import extractor_entities
from aigm.pipeline.minds import people_brief
from aigm.pipeline.moments import SHARED, shared, shared_deltas
from aigm.pipeline.relations import priced_acts
from aigm.pipeline.render import _entity_line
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


def test_no_deed_is_forgotten_and_a_prompt_gets_those_that_fit() -> None:
    rows = [_memory(n) for n in range(300)]
    rows[3]["place"] = "dock"
    rows[299]["repaid"] = True
    state = _after(_state(*rows), SAVED, turn=900)[0]
    assert len(memories(state, "tova")) == 301
    shown = memory_lines(state, "tova")
    assert len(shown) == SHOWN and '"Deed 3."' in shown[0]  # from this very place
    assert "You pulled me out." in shown[-1] and not any("repaid" in line for line in shown)
    owed = due(state, ["pc"], 900)
    assert owed is not None and owed[1]["what"] == "Deed 0."  # still a reason for a scene


def test_the_prompts_do_not_grow_with_what_people_remember() -> None:
    few, many = (_state(*(_memory(n) for n in range(count))) for count in (SHOWN, 300))
    for state in (few, many):
        state.entities["tova"].attrs[SHARED] = memories(state, "tova")
    sizes = [
        len(people_brief(s, ["pc"], {}))
        + len(json.dumps(extractor_entities(s, ())))
        + len(_entity_line(EntityRecord(s.entities["tova"], 0)))
        for s in (few, many)
    ]
    assert abs(sizes[0] - sizes[1]) < 100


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


def _fought(**more: object) -> tuple[GameState, GameState]:
    before = _state()
    tova = {"knows_player": {"how": "met"}, **more}
    before.entities["tova"].attrs |= tova
    before.add(Entity("ulf", "character", {"name": "Ulf", "knows_player": {"how": "met"}}))
    before.scene.present.append("ulf")
    before.fight = {"foes": ["ulf"]}
    after = before.copy()
    after.fight, after.turn = None, 4
    return before, after


def test_who_stood_there_when_a_fight_ended_keeps_it_and_the_foe_does_not() -> None:
    before, after = _fought()
    deltas = shared_deltas(before, before.scene, after, ["pc"], "You and Tova beat Ulf.")
    assert [d.target for d in deltas] == ["tova"]
    state = apply_deltas(after, deltas)
    (row,) = shared(state, "tova")
    assert row == {"what": "You and Tova beat Ulf.", "at": 7, "turn": 4, "place": "dock"}
    assert 'was there when: "You and Tova beat Ulf."' in people_brief(state, ["pc"], {})


def test_a_fight_won_in_its_first_round_counts_and_any_rules_foes_are_left_out() -> None:
    before, after = _fought(companion=True)
    # Dragonbane's fights list everybody with a card, friend and foe.
    fight = {"round": 1, "fighters": ["pc", "tova", "ulf"], "joining": [], "cards": {}}
    before.fight = None
    begun, over = (
        Resolution(True, "", [StateDelta("set", "@fight", "", f)]) for f in (fight, None)
    )
    rest = (["pc"], "Ulf gave up.")
    deltas = shared_deltas(before, before.scene, after, *rest, [begun, None, over])
    assert [d.target for d in deltas] == ["tova"]
    after.fight = fight  # still going on
    assert shared_deltas(before, before.scene, after, *rest, [begun]) == []
    # A hero who falls while another fights on is a loss they share, and no foe.
    for state in (before, after):
        state.add(Entity("kit", "character", {"name": "Kit"}))
        state.scene.present.append("kit")
    before.fight = after.fight = {**fight, "fighters": [*fight["fighters"], "kit"]}
    after.entities["kit"].attrs["dead"] = True
    lost = shared_deltas(before, before.scene, after, ["pc", "kit"], "Kit died.")
    assert [d.target for d in lost] == ["tova"]


def test_an_ordinary_turn_a_stranger_or_no_words_leaves_nothing() -> None:
    before, after = _fought()
    assert shared_deltas(before, before.scene, after, ["pc"], None) == []
    before.fight = None
    assert shared_deltas(before, before.scene, after, ["pc"], "You talk.") == []
    before, after = _fought(knows_player=None)
    assert shared_deltas(before, before.scene, after, ["pc"], "You win.") == []


def test_a_death_and_a_finished_job_are_shared_too() -> None:
    before, after = _fought()
    before.fight = None
    after.entities["ulf"].attrs["dead"] = True
    assert [d.target for d in shared_deltas(before, before.scene, after, ["pc"], "Ulf died.")] == [
        "tova"
    ]
    before, after = _fought()
    before.fight = None
    for state, status in ((before, "accepted"), (after, "done")):
        state.add(Entity("job_1", "job", {"status": status}))
    done = shared_deltas(before, before.scene, after, ["pc"], "The mill is safe.")
    assert [d.target for d in done] == ["tova", "ulf"]


def test_who_saw_it_and_left_or_stayed_behind_keeps_it_too() -> None:
    before, after = _fought()
    after.scene = Scene("mill", ["pc"])  # the heroes moved on when the fight was over
    (won,) = shared_deltas(before, before.scene, after, ["pc"], "You beat Ulf.")
    assert (won.target, won.value[0]["place"]) == ("tova", "dock")
    # A job may be done on arrival, so those left behind did not see it.
    before.fight = None
    for state, status in ((before, "accepted"), (after, "done")):
        state.add(Entity("job_1", "job", {"status": status}))
    assert shared_deltas(before, before.scene, after, ["pc"], "The mill is safe.") == []
    after.scene = Scene("dock", ["pc"])  # done where they all were, and Tova walked off
    done = shared_deltas(before, before.scene, after, ["pc"], "The dock is safe.")
    assert [d.target for d in done] == ["tova", "ulf"]
    # Who came in before it was told saw it as well, but no fight that was over by then.
    here, elsewhere = Scene("dock", ["pc", "tova"]), Scene("mill", ["pc", "tova"])
    before.scene = Scene("dock", ["pc"])
    came = shared_deltas(before, here, after, ["pc"], "The dock is safe.")
    assert [d.target for d in came] == ["tova"]
    before.fight, after.scene = {"foes": ["ulf"]}, elsewhere
    assert shared_deltas(before, elsewhere, after, ["pc"], "You beat Ulf.") == []


@pytest.mark.parametrize("arrives", [False, True])
def test_a_whole_turn_keeps_what_they_went_through(arrives: bool) -> None:
    ruleset = registry.load("d20_dr", Path(__file__).parents[1] / "playtests/rules/d20_dr-sample")
    state = GameState(scene=Scene(None, ["pc", "ulf"] if arrives else ["pc", "tova", "ulf"]))
    for eid, name in (("pc", "Ash"), ("tova", "Tova"), ("ulf", "Ulf")):
        sheet = {k: v for k, v in ruleset.new_character({"name": name}).items() if k != "kind"}
        state.add(Entity(eid, "character", {**sheet, "knows_player": {"how": "met"}}))
    report = {
        "deltas": [],
        "scene": {"came_along": [], "shown": [], "left": ["tova"]},
        "deaths": [{"id": "ulf", "cause": "a fever"}],
        "happened": "Ulf died of his fever while you and Tova sat with him.",
    }
    intent = {"kind": "freeform", **({"arrivals": [{"id": "tova"}]} if arrives else {})}
    replies = (json.dumps(intent), "Ulf breathes out, and is still.", json.dumps(report))
    providers = Providers(*(FakeProvider([Completion(t, Usage(0, 0, 0.0))]) for t in replies))
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(ruleset, providers, memory, TurnPrompts.load(), "pc")
        after = pipeline.run("I sit with him.", state, 1).state
    assert "tova" not in after.scene.present  # she left when it was over
    assert [m["what"] for m in shared(after, "tova")] == [report["happened"]]
    assert shared(after, "ulf") == []
