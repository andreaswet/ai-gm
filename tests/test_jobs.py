"""Jobs people offer during play, kept by code (D-064, issue #234)."""

from __future__ import annotations

import json

from aigm import registry
from aigm.core import Entity, GameState, Scene, apply_delta
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.extraction import check_extracted, extractor_entities
from aigm.pipeline.jobs import MAX_ACCEPTED, job_deltas, jobs
from aigm.ruleset import StateDelta

RS = registry.load("simple_d6")
OFFER = {
    "giver": "osk",
    "asked": "Find my lost goat before the wolves do.",
    "goal": "Bring the goat home",
    "steps": [
        {"step": "Find the goat", "done_when": "the goat is found"},
        {"step": "Bring it back", "done_when": "the goat is in its pen"},
    ],
    "reward": "a wheel of cheese",
}


def _state() -> GameState:
    state = GameState(scene=Scene("inn", ["pc", "osk"]))
    state.add(Entity("pc", "character", {"name": "Wren"}))
    state.add(Entity("osk", "character", {"name": "Osk"}))
    state.add(Entity("tova", "character", {"name": "Tova"}))  # not here
    state.add(Entity("inn", "place", {"name": "Inn"}))
    return state


def _job(state: GameState, jid: str, giver: str, status: str, steps: int = 2) -> None:
    marks = [{"text": f"Step {n}", "done_when": "done", "done": False} for n in range(steps)]
    attrs = {"giver": giver, "asked": "Help", "goal": "Help", "steps": marks, "reward": "thanks"}
    state.add(Entity(jid, "job", {**attrs, "status": status}))


def _apply(state: GameState, report: dict, said: str = "") -> tuple[GameState, list]:
    deltas, bad = job_deltas(report, state, ["pc"], said)
    for delta in deltas:
        state = apply_delta(state, delta)
    return state, bad


def test_an_offer_from_a_present_character_becomes_an_offered_job() -> None:
    state, bad = _apply(_state(), {"job_offers": [OFFER]})
    assert bad == []
    job = state.entities["job_1"]
    assert job.kind == "job" and job.attrs["status"] == "offered"
    assert job.attrs["giver"] == "osk" and len(job.attrs["steps"]) == 2
    assert job.attrs["steps"][0] == {
        "text": "Find the goat",
        "done_when": "the goat is found",
        "done": False,
    }


def test_offers_from_someone_absent_a_player_or_with_bad_steps_are_refused() -> None:
    rows = [
        {**OFFER, "giver": "tova"},
        {**OFFER, "giver": "pc"},
        {**OFFER, "giver": "ghost"},
        {**OFFER, "steps": []},
        {**OFFER, "steps": [OFFER["steps"][0]] * 5},
        {**OFFER, "goal": "word " * 30},
        {**OFFER, "steps": [{"step": "Find it"}]},
    ]
    state, bad = _apply(_state(), {"job_offers": rows})
    assert jobs(state) == {}
    assert [reason for _, reason in bad][:2] == [
        "a job's giver must be present",
        "a job's giver must be a known character who is not a player character",
    ]
    assert len(bad) == 7


def test_a_giver_has_one_open_job() -> None:
    state, bad = _apply(_state(), {"job_offers": [OFFER, OFFER]})
    assert list(jobs(state)) == ["job_1"]
    assert bad[0][1] == "the giver already has an open job"


def test_acceptance_needs_the_players_own_words() -> None:
    state = _state()
    _job(state, "job_1", "osk", "offered")
    report = {"job_accepted": [{"job": "job_1", "quote": "I'll find your goat"}]}
    same, bad = _apply(state, report, said="I shrug and order a drink.")
    assert same.entities["job_1"].attrs["status"] == "offered"
    assert "player's own words" in bad[0][1]
    done, bad = _apply(state, report, said="Fine, I'll find your goat, old man.")
    assert bad == [] and done.entities["job_1"].attrs["status"] == "accepted"


def test_an_offer_can_be_accepted_in_the_same_turn() -> None:
    offer = {**OFFER, "quote": "yes, I'll do it"}
    state, bad = _apply(_state(), {"job_offers": [offer]}, said="Yes, I'll do it.")
    assert bad == [] and state.entities["job_1"].attrs["status"] == "accepted"
    state, bad = _apply(_state(), {"job_offers": [offer]}, said="Hmm.")
    assert state.entities["job_1"].attrs["status"] == "offered"
    assert bad[0][1].endswith("the job stays offered")


def test_at_most_three_jobs_are_accepted() -> None:
    state = _state()
    for n in range(MAX_ACCEPTED):
        _job(state, f"job_{n + 1}", f"g{n}", "accepted")
    _job(state, "job_9", "osk", "offered")
    report = {"job_accepted": [{"job": "job_9", "quote": "deal"}]}
    state, bad = _apply(state, report, said="Deal.")
    assert state.entities["job_9"].attrs["status"] == "offered"
    assert bad[0][1] == f"the party already has {MAX_ACCEPTED} accepted jobs"


def test_steps_of_accepted_jobs_are_done_once_and_finish_the_job() -> None:
    state = _state()
    _job(state, "job_1", "osk", "accepted")
    _job(state, "job_2", "tova", "offered")
    report = {
        "job_steps": [
            {"job": "job_1", "step": 1, "reason": "The goat was in the barn."},
            {"job": "job_1", "step": 1, "reason": "Again."},
            {"job": "job_1", "step": 3, "reason": "No such step."},
            {"job": "job_1", "step": 2, "reason": ""},
            {"job": "job_2", "step": 1, "reason": "Not accepted."},
        ]
    }
    state, bad = _apply(state, report)
    marks = [s["done"] for s in state.entities["job_1"].attrs["steps"]]
    assert marks == [True, False] and state.entities["job_1"].attrs["status"] == "accepted"
    assert [reason for _, reason in bad] == [
        "that step is already done",
        "step must be a step number of job_1",
        "a done step needs a one-line reason",
        "only an accepted job that hasn't changed this turn has steps done",
    ]
    report = {"job_steps": [{"job": "job_1", "step": 2, "reason": "Back in its pen."}]}
    state, bad = _apply(state, report)
    assert bad == [] and state.entities["job_1"].attrs["status"] == "done"


def test_a_job_fails_with_a_reason_and_only_when_accepted() -> None:
    state = _state()
    _job(state, "job_1", "osk", "accepted")
    _job(state, "job_2", "tova", "offered")
    report = {
        "job_failed": [
            {"job": "job_2", "reason": "Too late."},
            {"job": "job_1", "reason": ""},
            {"job": "job_1", "reason": "The wolves got the goat."},
        ]
    }
    state, bad = _apply(state, report)
    assert state.entities["job_1"].attrs["status"] == "failed"
    assert state.entities["job_1"].attrs["reason"] == "The wolves got the goat."
    assert state.entities["job_2"].attrs["status"] == "offered"
    assert len(bad) == 2


def test_the_extractor_cannot_write_jobs_itself() -> None:
    state = _state()
    _job(state, "job_1", "osk", "accepted")
    made = StateDelta("create", "job_2", "", {"kind": "job", "giver": "osk"})
    edit = StateDelta("set", "job_1", "status", "done")
    assert check_extracted(made, state, ["pc"]) == check_extracted(edit, state, ["pc"])
    assert "kept by code" in (check_extracted(edit, state, ["pc"]) or "")


def test_the_extractor_sees_open_jobs_only() -> None:
    state = _state()
    _job(state, "job_1", "osk", "accepted")
    _job(state, "job_2", "tova", "done")
    seen = extractor_entities(state, ())
    assert seen["job_1"]["status"] == "accepted" and "job_2" not in seen


def _turn(extracted: dict, said: str, state: GameState) -> GameState:
    usage = Usage(0, 0, 0.0)
    providers = Providers(
        FakeProvider([Completion('{"kind":"freeform"}', usage)]),
        FakeProvider([Completion("Osk wrings his hands about his goat.", usage)]),
        FakeProvider([Completion(json.dumps({"deltas": [], **extracted}), usage)]),
    )
    with MemoryStore(":memory:") as memory:
        return (
            TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc").run(said, state, 1).state
        )


def _player_state() -> GameState:
    state = _state()
    state.party = ["pc"]
    return state


def test_a_turn_records_an_offer_and_the_players_yes() -> None:
    state = _turn({"job_offers": [OFFER]}, "What's wrong, Osk?", _player_state())
    assert state.entities["job_1"].attrs["status"] == "offered"
    # Narration alone never accepts: the quote is not the player's words.
    report = {"job_accepted": [{"job": "job_1", "quote": "the stranger agrees"}]}
    state = _turn(report, "I look at the door.", state)
    assert state.entities["job_1"].attrs["status"] == "offered"
    report = {"job_accepted": [{"job": "job_1", "quote": "I'll bring your goat home"}]}
    state = _turn(report, "Don't worry, I'll bring your goat home.", state)
    assert state.entities["job_1"].attrs["status"] == "accepted"


def test_a_turn_refuses_a_job_from_someone_not_here() -> None:
    state = _turn({"job_offers": [{**OFFER, "giver": "tova"}]}, "Hello?", _player_state())
    assert jobs(state) == {}
