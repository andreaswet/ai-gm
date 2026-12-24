"""Promises, favours and debts kept by code (D-079, issue #302)."""

from __future__ import annotations

import json
from pathlib import Path

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.extraction import check_extracted
from aigm.pipeline.minds import people_brief
from aigm.pipeline.people import SHEET
from aigm.pipeline.promises import (
    PROMISES,
    intent_deltas,
    promise_deltas,
    promises,
    with_acts,
)
from aigm.ruleset import StateDelta

NARRATION = 'Osk nods. "Bring it back and I owe you a free crossing," he says.'


def _state(personality: str = "Worker") -> GameState:
    state = GameState(scene=Scene("dock", ["pc", "osk"]))
    state.add(Entity("dock", "place", {"name": "The Dock", "scale": "location"}))
    state.add(Entity("pc", "character", {"name": "Mira"}))
    sheet = {"personality": {"name": personality}}
    state.add(Entity("osk", "character", {"name": "Osk", SHEET: sheet}))
    state.add(Entity("tova", "character", {"name": "Tova"}))
    return state


def _run(report: dict, state: GameState, said: str = "", **kw: object) -> tuple:
    return promise_deltas(report, state, ["pc"], said, NARRATION, Dice(7), 5, **kw)


def _apply(state: GameState, deltas: list[StateDelta]) -> GameState:
    for delta in deltas:
        state.entities[delta.target].attrs[delta.path] = delta.value
    return state


def test_their_promise_needs_the_narrations_words_and_gets_a_hidden_intent() -> None:
    row = {"person": "osk", "by": "them", "what": "A free crossing", "quote": "I owe you"}
    deltas, acts, bad = _run({"promises_made": [row]}, _state())
    assert bad == [] and acts == []
    state = _apply(_state(), deltas)
    (made,) = state.entities["osk"].attrs[PROMISES]
    assert made["by"] == "them" and made["status"] == "open" and made["n"] == 1
    # The intent is rolled after people sheets are written (6e).
    assert "intent" not in made
    (rolled,) = _apply(state, intent_deltas(state, Dice(3))).entities["osk"].attrs[PROMISES]
    assert rolled["intent"] in ("mean it", "plan to pay less", "plan to renege")
    assert intent_deltas(state, Dice(3)) == []
    invented = {**row, "quote": "I swear on my boat"}
    assert _run({"promises_made": [invented]}, _state())[2][0][1].startswith("their promise")


def test_a_trusting_person_always_means_it() -> None:
    row = {"person": "osk", "by": "them", "what": "A free crossing", "quote": "I owe you"}
    deltas, _, _ = _run({"promises_made": [row]}, _state())
    for seed in range(20):
        # A sheet written this turn, after the promise, still sets the odds.
        state = _apply(_state("Innocent"), deltas)
        (rolled,) = intent_deltas(state, Dice(seed))[0].value
        assert rolled["intent"] == "mean it"


def test_the_players_promise_needs_their_own_words_and_someone_present() -> None:
    row = {"person": "osk", "by": "player", "what": "Bring his pole back", "quote": "I'll bring"}
    deltas, _, bad = _run({"promises_made": [row]}, _state(), "I'll bring your pole back.")
    assert bad == [] and "intent" not in deltas[0].value[0]
    assert _run({"promises_made": [row]}, _state(), "I look at the river.")[2]
    # The same words the other way round are a separate promise.
    owed = [{"n": 1, "by": "them", "what": "Bring his pole back", "status": "open"}]
    state = _state()
    state.entities["osk"].attrs[PROMISES] = owed
    deltas, _, bad = _run({"promises_made": [row]}, state, "I'll bring your pole back.")
    assert bad == [] and len(deltas[0].value) == 2
    away = {**row, "person": "tova"}
    assert "present" in _run({"promises_made": [away]}, _state(), "I'll bring it.")[2][0][1]


def test_breaking_the_players_promise_counts_as_a_lie_found_out() -> None:
    state = _state()
    open_row = {"n": 1, "by": "player", "what": "Bring his pole", "status": "open", "turn": 2}
    state.entities["osk"].attrs[PROMISES] = [open_row]
    broke = {"promises_broken": [{"person": "osk", "promise": 1, "reason": "Sold the pole"}]}
    deltas, acts, bad = _run(broke, state)
    assert bad == [] and deltas[0].value[0]["status"] == "broken"
    assert acts == [
        {
            "id": "osk",
            "kind": "lie or theft found out",
            "witness": "seen",
            "what": "You broke your promise: Bring his pole",
        }
    ]
    # The extractor's own act for that person stands.
    own = {"acts": [{"id": "osk", "kind": "real harm", "witness": "seen"}]}
    assert with_acts(own, acts) == own
    assert with_acts({}, acts) == {"acts": acts}
    # Twice in a turn, or a closed promise, is rejected.
    assert _run({"promises_broken": broke["promises_broken"] * 2}, state)[2]
    _apply(state, deltas)
    assert "open" in _run(broke, state)[2][0][1]


def test_a_done_jobs_reward_becomes_the_givers_promise() -> None:
    state = _state()
    job = {"giver": "osk", "reward": "Two silver", "status": "done"}
    state.add(Entity("job_1", "job", job))
    state.add(Entity("job_2", "job", {**job, "reward": "nothing said"}))
    full = [{"n": n, "by": "player", "what": f"Task {n}", "status": "open"} for n in range(1, 5)]
    state.entities["osk"].attrs[PROMISES] = full
    deltas, _, bad = _run({}, state, done_jobs=["job_1", "job_2"])
    assert bad == []
    # A reward owed is kept even past the open-promise limit.
    *_, owed = deltas[0].value
    assert owed["what"] == "Two silver" and owed["job"] == "job_1" and owed["by"] == "them"
    assert len(deltas[0].value) == 5
    # The same reward from a second job is a second debt.
    _apply(state, deltas)
    state.add(Entity("job_3", "job", job))
    deltas, _, _ = _run({}, state, done_jobs=["job_3"])
    assert [p.get("job") for p in deltas[0].value[-2:]] == ["job_1", "job_3"]


def test_intent_waits_for_the_persons_sheet() -> None:
    state = _state()
    del state.entities["osk"].attrs[SHEET]
    state.entities["osk"].attrs[PROMISES] = [
        {"n": 1, "by": "them", "what": "A crossing", "status": "open"}
    ]
    assert intent_deltas(state, Dice(3)) == []
    state.entities["osk"].attrs[SHEET] = {"personality": {"name": "Caretaker"}}
    assert intent_deltas(state, Dice(3))[0].value[0]["intent"] == "mean it"


def test_a_reward_paid_as_the_job_is_done_is_kept_not_owed() -> None:
    state = _state()
    state.add(Entity("job_1", "job", {"giver": "osk", "reward": "Two silver", "status": "done"}))
    paid = {"person": "osk", "job": "job_1", "reason": "He hands over two silver"}
    deltas, _, bad = _run({"promises_kept": [paid]}, state, done_jobs=["job_1"])
    assert bad == []
    (kept,) = deltas[0].value
    assert kept["status"] == "kept" and kept["job"] == "job_1" and kept["intent"] == "mean it"
    # A job named for a job not done this turn, or without a reason, is rejected.
    assert _run({"promises_kept": [paid]}, state)[2]
    bare = {**paid, "reason": ""}
    deltas, _, bad = _run({"promises_kept": [bare]}, state, done_jobs=["job_1"])
    assert bad and deltas[0].value[0]["status"] == "open"


def test_the_people_brief_lists_open_and_broken_promises_and_the_extractor_cant_write_them() -> (
    None
):
    state = _state()
    state.entities["osk"].attrs[PROMISES] = [
        {"n": 1, "by": "them", "what": "A crossing", "status": "open", "intent": "plan to renege"},
        {"n": 2, "by": "player", "what": "A pole", "status": "kept"},
        {"n": 3, "by": "player", "what": "Silence", "status": "broken"},
    ]
    brief = people_brief(state, ["pc"], {})
    assert "promise 1 (they promised the player): A crossing [open; they plan to renege]" in brief
    assert "promise 3 (the player promised them): Silence [broken]" in brief
    assert "A pole" not in brief
    made = StateDelta("create", "bob", "", {"kind": "character", PROMISES: []})
    assert "kept by code" in (check_extracted(made, state, ["pc"]) or "")


def test_a_turn_saves_a_promise_from_the_extractor(tmp_path: Path) -> None:
    state = _state()
    row = {"person": "osk", "by": "them", "what": "A free crossing", "quote": "I owe you"}
    extracted = {"deltas": [], "scene": {"came_along": []}, "promises_made": [row]}
    usage = Usage(0, 0, 0.0)
    providers = Providers(
        FakeProvider([Completion(json.dumps({"kind": "freeform", "foes": []}), usage)]),
        FakeProvider([Completion(NARRATION, usage)]),
        FakeProvider([Completion(json.dumps(extracted), usage)]),
    )
    with MemoryStore(tmp_path / "c.sqlite3") as store:
        result = TurnPipeline(
            registry.load("simple_d6"), providers, store, TurnPrompts.load(), "pc"
        ).run("I ask Osk about the pole.", state, 1)
    (saved,) = promises(result.state, "osk")
    assert saved["what"] == "A free crossing" and saved["turn"] == result.event.turn
    assert saved["intent"] in ("mean it", "plan to pay less", "plan to renege")
