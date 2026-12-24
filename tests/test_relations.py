"""Relationships priced by code (D-032, D-067, issue #242)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from aigm.core import Entity, GameState, Scene
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPrompts, replay
from aigm.pipeline.extraction import check_extracted
from aigm.pipeline.minds import people_brief
from aigm.pipeline.relations import (
    RELATIONSHIP,
    TURN_LIMIT,
    price,
    relation_deltas,
    start,
    step,
)
from aigm.ruleset import StateDelta
from aigm.session import CampaignSession

USAGE = Usage(0, 0, 0.0)


def rel(score: int, **more: object) -> dict:
    return {"score": score, "lost": 0, "last_help": None, "defining": False, **more}


def test_steps_follow_d032() -> None:
    cases = {-100: "Hostile", -70: "Hostile", -69: "Unfriendly", -40: "Unfriendly"}
    cases |= {-39: "Wary", -20: "Wary", -19: "Neutral", 19: "Neutral", 20: "Warm"}
    cases |= {39: "Warm", 40: "Friendly", 69: "Friendly", 70: "Close", 100: "Close"}
    assert {s: step(s) for s in cases} == cases


def test_first_meetings_set_the_start() -> None:
    starts = {m: start(m)["score"] for m in ("afraid", "hostile", "wary", "curious", "welcoming")}
    assert starts == {"afraid": -35, "hostile": -55, "wary": -15, "curious": 0, "welcoming": 10}
    assert start("smitten") is None


def test_harm_is_about_double_help_and_witness_scales_it() -> None:
    assert price(rel(0), "small help", "seen")[0] == 3
    assert price(rel(0), "small harm", "seen")[0] == -6
    assert price(rel(0), "real harm", "seen")[0] == -12
    assert price(rel(0), "real harm", "their people")[0] == -6
    assert price(rel(0), "real harm", "heard")[0] == -3


def test_the_same_kindness_again_counts_nothing() -> None:
    moved, after = price(rel(0), "real help", "seen")
    assert moved == 6
    assert price(after, "real help", "seen")[0] == 0
    assert price(after, "small help", "seen")[0] == 3  # a different kindness still counts
    _, harmed = price(after, "small harm", "seen")
    assert price(harmed, "real help", "seen")[0] == 6  # something new happened in between


def test_gains_shrink_the_closer_they_are() -> None:
    assert [price(rel(s), "real help", "seen")[0] for s in (0, 25, 50, 80)] == [6, 4, 3, 2]
    assert price(rel(80), "real harm", "seen")[0] == -12  # losses don't shrink


def test_betrayal_can_drop_through_neutral_to_hostile() -> None:
    moved, after = price(rel(0), "betrayal", "seen")
    assert moved == -75 and step(after["score"]) == "Hostile"
    assert price(rel(0), "real harm", "seen")[0] >= -TURN_LIMIT


def test_a_defining_act_needs_neutral_and_counts_once() -> None:
    assert price(rel(-30), "defining act", "seen")[0] == 0
    moved, after = price(rel(0), "defining act", "seen")
    assert moved == 25 and after["defining"]
    assert price(after, "defining act", "seen")[0] == 0


def test_repair_is_slower_than_damage() -> None:
    _, hurt = price(rel(10), "real harm", "seen")
    assert hurt["score"] == -2 and hurt["lost"] == 12
    moved, mended = price(hurt, "amends", "seen")
    assert moved == 6 and mended["lost"] == 0  # at most half of the 12 lost
    _, small = price(rel(10), "small harm", "heard")  # lost 2 (rounded)
    assert price(small, "amends", "seen")[0] == 1
    assert price(mended, "amends", "seen")[0] == 0  # nothing recent left to repair


def _state() -> GameState:
    state = GameState(scene=Scene("forge", ["brannoc"]))
    state.add(Entity("brannoc", "character", {"name": "Brannoc", RELATIONSHIP: rel(0)}))
    state.add(Entity("tova", "character", {"name": "Tova"}))
    return state


def test_one_change_per_character_and_bad_rows_are_dropped() -> None:
    state = _state()
    report = {
        "knows": [{"id": "tova", "how": "met", "first_meeting": "wary"}],
        "acts": [
            {"id": "brannoc", "kind": "real help", "witness": "seen"},
            {"id": "brannoc", "kind": "real harm", "witness": "seen"},
            {"id": "tova", "kind": "small help", "witness": "seen"},
            {"id": "pc", "kind": "small help", "witness": "seen"},
            {"id": "tova", "kind": "kiss", "witness": "seen"},
        ],
    }
    deltas, bad = relation_deltas(report, state, ["pc"])
    scores = {d.target: d.value["score"] for d in deltas}
    assert scores == {"brannoc": 6, "tova": -15 + 3}
    assert len(bad) == 3
    for delta in (
        StateDelta("set", "brannoc", RELATIONSHIP, rel(90)),
        StateDelta("create", "tova", RELATIONSHIP, rel(90)),
    ):
        assert check_extracted(delta, state, ["pc"], "") is not None


def test_the_brief_says_how_they_feel() -> None:
    assert "feels toward the player: Neutral" in people_brief(_state(), ["pc"], {})


ENTER = {
    "deltas": [
        {
            "op": "create",
            "target": "brannoc",
            "path": "",
            "value": {"kind": "character", "name": "Brannoc", "label": "the smith"},
        },
        {
            "op": "create",
            "target": "forge",
            "path": "",
            "value": {"kind": "place", "name": "The Forge", "scale": "location"},
        },
    ],
    "scene": {"location": "forge", "came_along": [], "arrived": ["brannoc"]},
    "knows": [{"id": "brannoc", "how": "met", "first_meeting": "curious"}],
}
HELP = {
    "deltas": [],
    "scene": {"came_along": []},
    "acts": [
        {"id": "brannoc", "kind": "real help", "witness": "seen", "what": "You fixed my bellows."}
    ],
}


def script(text: str) -> Providers:
    out = {"I walk into the forge": ENTER, "I fix his bellows": HELP}.get(
        text, {"deltas": [], "scene": {"came_along": []}}
    )
    return Providers(
        FakeProvider([Completion('{"kind":"freeform","foes":[]}', USAGE)]),
        FakeProvider([Completion("Sparks fly.", USAGE)]),
        FakeProvider([Completion(json.dumps(out), USAGE)]),
    )


def test_a_turn_changes_the_score_the_people_tab_shows_it_and_replay_matches(
    tmp_path: Path,
) -> None:
    session = CampaignSession.create(
        tmp_path / "c.sqlite3", "simple_d6", "Ash", 3, providers_factory=script
    )
    session.play_turn("I walk into the forge")
    before = session._state.copy()
    shutil.copy(session.path, tmp_path / "scratch.sqlite3")
    session.play_turn("I fix his bellows")
    assert session._state.entities["brannoc"].attrs[RELATIONSHIP]["score"] == 6
    (person,) = session.people()
    # The score stays underneath; the player meets the deed (D-273).
    assert person.name == "Brannoc"
    assert [what for what, _ in person.remembers] == ["You fixed my bellows."]
    assert person.remembers[0][1].startswith("The Forge")
    assert person.place == "The Forge"
    with MemoryStore(session.path) as store:
        event = list(store.iter_events())[-1]
    with MemoryStore(tmp_path / "scratch.sqlite3") as scratch:
        result = replay(
            event,
            before,
            ruleset=session.ruleset,
            memory=scratch,
            prompts=TurnPrompts.load(),
            player_id=session._player_id,
        )
    assert result.state.entities["brannoc"].attrs == session._state.entities["brannoc"].attrs


def test_the_rules_thresholds_sit_on_step_edges() -> None:
    """D-219's lines match the steps the player sees."""
    from aigm.core.standing import DISLIKES, LIKES
    from aigm.core.standing import NEUTRAL as LOWEST_NEUTRAL

    assert step(LIKES) == "Friendly" and step(LIKES - 1) == "Warm"
    assert step(DISLIKES) == "Unfriendly" and step(DISLIKES + 1) == "Wary"
    assert step(LOWEST_NEUTRAL) == "Neutral" and step(LOWEST_NEUTRAL - 1) == "Wary"
