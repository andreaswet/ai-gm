"""Jobs people offer during play, kept by code (D-064, issue #234)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from aigm import registry
from aigm.core import Entity, GameState, Scene, apply_delta
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.extraction import check_extracted, extractor_entities
from aigm.pipeline.jobs import MAX_ACCEPTED, job_deltas, jobs, jobs_brief, next_step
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


def test_an_offer_keeps_its_place_only_when_it_is_a_saved_place() -> None:
    rows = [{**OFFER, "place": "inn"}]
    state, bad = _apply(_state(), {"job_offers": rows})
    assert bad == [] and state.entities["job_1"].attrs["place"] == "inn"
    for place in ("nowhere", "osk", 7):
        state, bad = _apply(_state(), {"job_offers": [{**OFFER, "place": place}]})
        assert bad == [] and "place" not in state.entities["job_1"].attrs


def test_next_step_is_the_first_open_step() -> None:
    state = _state()
    _job(state, "job_1", "osk", "accepted", steps=3)
    job = state.entities["job_1"].attrs
    assert next_step(job) == "Step 0"
    job["steps"][0]["done"] = True
    assert next_step(job) == "Step 1"
    for step in job["steps"]:
        step["done"] = True
    assert next_step(job) is None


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
    state.turn = 12
    state, bad = _apply(state, report)
    assert bad == [] and state.entities["job_1"].attrs["status"] == "done"
    assert state.entities["job_1"].attrs["done_turn"] == 12  # for advancement (D-159)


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


def test_the_player_can_drop_or_turn_down_an_open_job_in_their_own_words() -> None:
    state = _state()
    _job(state, "job_1", "osk", "accepted")
    _job(state, "job_2", "tova", "offered")
    _job(state, "job_3", "tova", "done")
    said = "I drop the job: Help. And I turn it down, Tova."
    report = {
        "job_dropped": [
            {"job": "job_1", "quote": "I drop the job: Help"},
            {"job": "job_2", "quote": "I turn it down"},
            {"job": "job_3", "quote": "I drop the job"},
        ]
    }
    state, bad = _apply(state, report, said=said)
    assert [state.entities[j].attrs["status"] for j in ("job_1", "job_2", "job_3")] == [
        "dropped",
        "dropped",
        "done",
    ]
    assert bad[0][1] == "there is no such open job"
    _job(state, "job_4", "osk", "accepted")
    report = {"job_dropped": [{"job": "job_4", "quote": "Osk gives up on you"}]}
    state, bad = _apply(state, report, said="I wave.")
    assert state.entities["job_4"].attrs["status"] == "accepted" and "own words" in bad[0][1]


NEUTRAL = "find someone or something, bring something back, deliver something"


def test_the_narrator_gets_the_neutral_kinds_and_the_settings_examples() -> None:
    state = _player_state()
    _job(state, "job_1", "osk", "accepted")
    state.entities["job_1"].attrs["steps"][0]["done"] = True
    usage = Usage(0, 0, 0.0)
    narrator = FakeProvider([Completion("Osk nods.", usage)])
    providers = Providers(
        FakeProvider([Completion('{"kind":"freeform"}', usage)]),
        narrator,
        FakeProvider([Completion('{"deltas": []}', usage)]),
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
        pipeline.job_examples = ("hunt the pike that drags down ducks",)
        pipeline.run("I wait.", state, 1)
    sent = narrator.calls[0].messages[-1]["content"]
    assert NEUTRAL in sent
    assert "This setting also has: hunt the pike that drags down ducks." in sent
    assert "- Accepted, from Osk: Help. Reward promised: thanks." in sent
    assert "1. Step 0: done; 2. Step 1: open, done when done." in sent


def test_the_engine_job_list_has_no_genre_words() -> None:
    guide = TurnPrompts.load().jobs.casefold()
    for word in ("dragon", "dungeon", "lair", "ghost", "cult", "beast", "ship", "spell", "magic"):
        assert word not in guide


def test_no_job_guidance_when_nobody_could_offer_one() -> None:
    state = _state()
    state.scene.present = ["pc"]
    assert jobs_brief(state, ["pc"], "guide", ()) == ""
    state.scene.present = ["pc", "osk"]
    assert jobs_brief(state, ["pc"], "guide$examples", ("x",)) == (
        "\n\nguide This setting also has: x."
    )


def test_a_giver_who_leaves_in_the_same_turn_can_still_offer() -> None:
    state = _state()
    state.scene.present = ["pc"]  # Osk asked, then left
    deltas, bad = job_deltas({"job_offers": [OFFER]}, state, ["pc"], "", ["pc", "osk"])
    assert bad == [] and deltas[0].value["giver"] == "osk"


def test_a_bad_step_row_does_not_block_a_failure() -> None:
    state = _state()
    _job(state, "job_1", "osk", "accepted")
    report = {
        "job_steps": [{"job": "job_1", "step": 99, "reason": "No such step."}],
        "job_failed": [{"job": "job_1", "reason": "The goat died."}],
    }
    state, bad = _apply(state, report)
    assert state.entities["job_1"].attrs["status"] == "failed" and len(bad) == 1


def test_someone_who_thinks_little_of_the_party_offers_no_job() -> None:
    """D-219: a giver below Neutral is refused."""
    state = _state()
    state.entities["osk"].attrs["relationship"] = {"score": -45}
    state, bad = _apply(state, {"job_offers": [OFFER]})
    assert "job_1" not in state.entities and "think well enough" in bad[0][1]


def test_a_hostile_first_meeting_bars_a_join_and_a_job_the_same_turn(tmp_path: Path) -> None:
    """Codex on PR 862: the gates read standing as this turn's report leaves it (D-219)."""
    from aigm.session import CampaignSession

    sample = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
    data = tmp_path / "data"
    shutil.copytree(sample, data / "rules" / "sample")
    join = {"id": "osk", "agreed_by": "player", "approves": "honesty", "disapproves": "theft"}
    join["goal"] = "see the sea"

    def providers(text: str) -> Providers:
        usage = Usage(0, 0, 0)
        if text == "look":
            osk = {"kind": "character", "name": "Osk"}
            out = {
                "deltas": [{"op": "create", "target": "osk", "path": "", "value": osk}],
                "scene": {"came_along": [], "arrived": ["osk"]},
            }
        else:
            out = {
                "deltas": [],
                "knows": [{"id": "osk", "how": "met", "first_meeting": "hostile"}],
                "joins": [join],
                "job_offers": [OFFER],
            }
        return Providers(
            FakeProvider([Completion('{"kind":"freeform"}', usage)]),
            FakeProvider([Completion("Osk glares.", usage)]),
            FakeProvider([Completion(json.dumps(out), usage)]),
        )

    session = CampaignSession.create(
        tmp_path / "c.sqlite3",
        "d20",
        "Wren",
        4,
        providers_factory=providers,
        rules_pack="sample",
        data_dir=data,
    )
    session.play_turn("look")
    session.play_turn("I'll take the job")
    osk = session._state.entities["osk"].attrs
    assert osk["relationship"]["score"] < -19
    assert not osk.get("companion")
    assert not [e for e in session._state.entities.values() if e.kind == "job"]
