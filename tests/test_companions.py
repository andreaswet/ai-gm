"""Companions who join by agreement and leave when pushed too far (D-067, issue #243)."""

from __future__ import annotations

import json
from pathlib import Path

from aigm.core import Entity, GameState, Scene
from aigm.llm import Completion, FakeProvider, Usage
from aigm.pipeline import Providers
from aigm.pipeline.companions import BOND, COMPANION, LADDER, companion_deltas
from aigm.pipeline.extraction import LAST_PLACE, check_extracted
from aigm.pipeline.minds import people_brief
from aigm.ruleset import StateDelta
from aigm.session import CampaignSession

USAGE = Usage(0, 0, 0.0)
JOIN = {
    "id": "brannoc",
    "agreed_by": "player",
    "approves": "keeping promises",
    "disapproves": "cruelty to animals",
    "goal": "find his lost brother",
}


def _state() -> GameState:
    state = GameState(scene=Scene("forge", ["brannoc"]))
    state.add(Entity("brannoc", "character", {"name": "Brannoc"}))
    state.add(Entity("tova", "character", {"name": "Tova"}))
    return state


def test_a_join_needs_presence_an_agreeing_pc_and_short_lines() -> None:
    state = _state()
    report = {
        "joins": [
            {**JOIN, "id": "tova"},  # not here
            {**JOIN, "agreed_by": "brannoc"},  # not a player character
            {**JOIN, "goal": "word " * 21},  # too long
            {**JOIN, "goal": ""},
        ]
    }
    deltas, bad = companion_deltas(report, state, ["player"])
    assert deltas == [] and len(bad) == 4


def test_the_extractor_cannot_write_the_companion_fields() -> None:
    state = _state()
    for path in (COMPANION, BOND):
        delta = StateDelta("set", "brannoc", path, True)
        assert check_extracted(delta, state, ["player"], "") is not None


def test_the_ladder_walks_up_and_parts_ends_it_at_once() -> None:
    state = _state()
    (bond, flag), _ = companion_deltas({"joins": [JOIN]}, state, ["player"])
    for delta in (bond, flag):
        state.entities["brannoc"].attrs[delta.path] = delta.value
    assert "now content" in people_brief(state, ["player"], {})
    deltas, bad = companion_deltas(
        {"disapproved": [{"id": "brannoc"}, {"id": "brannoc"}, {"id": "tova"}]}, state, ["player"]
    )
    assert [d.value["step"] for d in deltas] == [1] and len(bad) == 2
    deltas, _ = companion_deltas({"parts": [{"id": "brannoc"}]}, state, ["player"])
    assert {(d.path, d.value) for d in deltas} == {
        (COMPANION, False),
        (BOND, None),
        ("present", "brannoc"),
    }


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
}
NOTHING = {"deltas": [], "scene": {"came_along": []}}
SCRIPT = {
    "I walk into the forge": ENTER,
    # A job is not joining: the extractor reports no join, so nothing is added.
    "I hire him to mend my sword": NOTHING,
    "I ask him to travel with me": {**NOTHING, "joins": [JOIN]},
    "I kick the dog": {**NOTHING, "disapproved": [{"id": "brannoc"}]},
}


def script(text: str) -> Providers:
    return Providers(
        FakeProvider([Completion('{"kind":"freeform","foes":[]}', USAGE)]),
        FakeProvider([Completion("Sparks fly.", USAGE)]),
        FakeProvider([Completion(json.dumps(SCRIPT.get(text, NOTHING)), USAGE)]),
    )


def test_a_companion_joins_walks_the_ladder_and_stays_where_they_left(tmp_path: Path) -> None:
    session = CampaignSession.create(
        tmp_path / "c.sqlite3", "simple_d6", "Ash", 3, providers_factory=script
    )
    session.play_turn("I walk into the forge")
    session.play_turn("I hire him to mend my sword")
    assert COMPANION not in session._state.entities["brannoc"].attrs
    session.play_turn("I ask him to travel with me")
    attrs = session._state.entities["brannoc"].attrs
    assert attrs[COMPANION] is True
    assert {k: attrs[BOND][k] for k in ("approves", "disapproves", "goal")} == {
        k: JOIN[k] for k in ("approves", "disapproves", "goal")
    }
    steps = []
    for _ in range(len(LADDER) - 1):
        session.play_turn("I kick the dog")
        bond = session._state.entities["brannoc"].attrs[BOND]
        steps.append(bond["step"] if bond else None)
    assert steps == [1, 2, 3, None]
    brannoc = session._state.entities["brannoc"]
    assert brannoc.attrs[COMPANION] is False
    assert "brannoc" not in session._state.scene.present
    assert brannoc.attrs[LAST_PLACE] == "forge"


def test_someone_who_thinks_little_of_the_party_wont_join() -> None:
    """D-219: below Neutral, no join; no score yet counts as Neutral."""
    state = _state()
    state.entities["brannoc"].attrs["relationship"] = {"score": -30}
    deltas, bad = companion_deltas({"joins": [JOIN]}, state, ["player"])
    assert deltas == [] and "think well enough" in bad[0][1]
    state.entities["brannoc"].attrs["relationship"] = {"score": -19}
    deltas, bad = companion_deltas({"joins": [JOIN]}, state, ["player"])
    assert bad == [] and deltas
