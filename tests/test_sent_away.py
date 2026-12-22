"""Someone the rules sent out of the scene stays out while the party is there (#877, D-228)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from aigm.core import Entity, GameState, Scene
from aigm.llm import Completion, FakeProvider, Usage
from aigm.pipeline import Providers
from aigm.pipeline.arrivals import arrival_deltas
from aigm.pipeline.sent_away import KEPT_AWAY, SENT_AWAY, sent_away_deltas
from aigm.ruleset import StateDelta
from aigm.session import CampaignSession

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"


def _state(present: list[str], location: str = "lane", **cutpurse: object) -> GameState:
    return GameState(
        entities={
            "player": Entity("player", "character", {"name": "Mira"}),
            "cutpurse": Entity("cutpurse", "character", {"label": "cutpurse", **cutpurse}),
            "lane": Entity("lane", "place", {"name": "Lane"}),
            "dock": Entity("dock", "place", {"name": "Dock"}),
        },
        scene=Scene(location=location, present=present),
    )


def test_the_rules_taking_someone_out_marks_them_and_another_place_clears_it() -> None:
    before = _state(["player", "cutpurse"])
    after = _state(["player"])
    assert sent_away_deltas(before, after, ["player"]) == [
        StateDelta("set", "cutpurse", SENT_AWAY, "lane")
    ]
    elsewhere = _state(["player"], "dock", sent_away="lane")
    assert sent_away_deltas(elsewhere, elsewhere, ["player"]) == [
        StateDelta("set", "cutpurse", SENT_AWAY, None)
    ]
    assert sent_away_deltas(after, after, ["player"]) == []  # nothing new, nothing cleared


def test_the_intent_step_cannot_cast_them_back() -> None:
    state = _state(["player"], sent_away="lane")
    deltas, bad, _ = arrival_deltas({"arrivals": [{"id": "cutpurse"}]}, state, ["player"])
    assert deltas == [] and bad == [({"id": "cutpurse"}, KEPT_AWAY)]


def test_the_extractor_cannot_write_them_back(tmp_path: Path) -> None:
    usage = Usage(0, 0, 0)

    def providers(text: str) -> Providers:
        brute = {"kind": "character", "label": "brute"}
        create = {"op": "create", "target": "brute", "path": "", "value": brute}
        extracted = {
            "deltas": [create] if text == "look" else [],
            "scene": {"came_along": [], "arrived": ["brute"], "left": []},
        }
        return Providers(
            FakeProvider([Completion("{}", usage)]),
            FakeProvider([Completion("The brute leans on the post.", usage)]),
            FakeProvider([Completion(json.dumps(extracted), usage)]),
        )

    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "rules" / "sample")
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
    state = session._state
    # As a robbery leaves it: the rules took the brute out of the scene here.
    state.entities["brute"].attrs[SENT_AWAY] = state.scene.location or ""
    state.scene.present.remove("brute")
    view = session.play_turn("wait")
    assert "brute" not in session._state.scene.present
    assert any(row.reason == KEPT_AWAY for row in view.rejected)
