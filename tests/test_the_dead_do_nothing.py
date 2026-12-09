"""Someone who is dead does nothing more in the records (issue #318)."""

from __future__ import annotations

import json
from pathlib import Path

from aigm.core import Entity, GameState, Scene
from aigm.llm import Completion, FakeProvider, Usage
from aigm.pipeline import Providers
from aigm.pipeline.companions import BOND, COMPANION, companion_deltas
from aigm.pipeline.jobs import job_deltas
from aigm.pipeline.relations import relation_deltas
from aigm.session import CampaignSession

USAGE = Usage(0, 0, 0.0)
JOIN = {
    "id": "olla",
    "agreed_by": "player",
    "approves": "kindness",
    "disapproves": "theft",
    "goal": "see the sea",
}


def _state() -> GameState:
    state = GameState(scene=Scene("inn", ["olla"]))
    state.add(Entity("olla", "character", {"name": "Olla", "dead": True}))
    return state


def test_the_dead_cant_join() -> None:
    deltas, bad = companion_deltas({"joins": [JOIN]}, _state(), ["player"])
    assert deltas == [] and bad == [(JOIN, "the dead can't join")]


def test_a_companion_who_died_is_a_companion_no_more() -> None:
    state = _state()
    record = {**{k: JOIN[k] for k in ("approves", "disapproves", "goal")}, "step": 0}
    state.entities["olla"].attrs.update({COMPANION: True, BOND: {"agreed_by": "player", **record}})
    deltas, bad = companion_deltas({}, state, ["player"])
    assert bad == [] and {(d.path, d.value) for d in deltas} == {(COMPANION, False), (BOND, None)}


def test_the_dead_meet_no_one_and_feel_nothing() -> None:
    report = {
        "knows": [{"id": "olla", "first_meeting": "friendly"}],
        "acts": [{"id": "olla", "kind": "help", "witness": "saw"}],
    }
    deltas, bad = relation_deltas(report, _state(), ["player"])
    assert deltas == [] and [why for _, why in bad] == [
        "the dead meet no one",
        "the dead feel nothing about it",
    ]


def test_the_dead_offer_no_jobs() -> None:
    offer = {
        "giver": "olla",
        "asked": "Find my ring.",
        "goal": "The ring is back.",
        "steps": [{"text": "Find the ring", "done_when": "it is found"}],
        "reward": "a bed",
        "quote": "Find my ring",
    }
    deltas, bad = job_deltas({"job_offers": [offer]}, _state(), ["player"], "", ["olla"])
    assert deltas == [] and any(why == "the dead give no jobs" for _, why in bad)


ENTER = {
    "deltas": [
        {
            "op": "create",
            "target": "olla",
            "path": "",
            "value": {"kind": "character", "name": "Olla", "label": "the innkeeper"},
        },
        {
            "op": "create",
            "target": "inn",
            "path": "",
            "value": {"kind": "place", "name": "The Inn", "scale": "location"},
        },
    ],
    "scene": {"location": "inn", "came_along": [], "arrived": ["olla"]},
}
SCRIPT = {
    "I walk into the inn": ENTER,
    "I wait": {"deltas": [], "scene": {"came_along": [], "left": ["olla"]}},
    "I wait again": {"deltas": [], "scene": {"came_along": [], "arrived": ["olla"]}},
}


def script(text: str) -> Providers:
    return Providers(
        FakeProvider([Completion('{"kind":"freeform","foes":[]}', USAGE)]),
        FakeProvider([Completion("Time passes.", USAGE)]),
        FakeProvider([Completion(json.dumps(SCRIPT.get(text, {"deltas": []})), USAGE)]),
    )


def test_the_dead_dont_arrive(tmp_path: Path) -> None:
    session = CampaignSession.create(
        tmp_path / "c.sqlite3", "simple_d6", "Ash", 3, providers_factory=script
    )
    session.play_turn("I walk into the inn")
    session.play_turn("I wait")
    assert "olla" not in session._state.scene.present
    session._state.entities["olla"].attrs["dead"] = True
    view = session.play_turn("I wait again")
    assert "olla" not in session._state.scene.present
    assert any("the dead don't arrive" in str(r) for r in view.rejected)
