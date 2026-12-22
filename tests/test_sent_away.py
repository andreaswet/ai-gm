"""Someone the rules sent out of the scene stays out while the party is there (#877, D-228)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from aigm.core import FIGHT_TARGET, SCENE_TARGET, Entity, GameState, Scene
from aigm.llm import Completion, FakeProvider, Usage
from aigm.pipeline import Providers
from aigm.pipeline.arrivals import arrival_deltas
from aigm.pipeline.sent_away import KEPT_AWAY, SENT_AWAY, sent_away_deltas
from aigm.ruleset import Resolution, StateDelta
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


def _session(tmp_path: Path) -> CampaignSession:
    usage = Usage(0, 0, 0)

    def providers(text: str) -> Providers:
        brute = {"kind": "character", "label": "brute"}
        create = {"op": "create", "target": "brute", "path": "", "value": brute}
        extracted = {
            "deltas": [create] if text == "look" else [],
            "scene": {"came_along": [], "arrived": ["brute"], "left": []},
        }
        intent = '{"kind":"freeform","foes":[{"id":"brute"}]}' if text == "fight" else "{}"
        return Providers(
            FakeProvider([Completion(intent, usage)]),
            FakeProvider([Completion("The brute leans on the post.", usage)]),
            FakeProvider([Completion(json.dumps(extracted), usage)]),
        )

    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "rules" / "sample")
    return CampaignSession.create(
        tmp_path / "c.sqlite3",
        "d20",
        "Wren",
        4,
        providers_factory=providers,
        rules_pack="sample",
        data_dir=data,
    )


def test_a_foe_the_foes_turn_sends_off_cannot_be_written_back(tmp_path: Path) -> None:
    """A robbery or a flight happens in the foes' attacks, after the action: it is marked
    too, and the next turn's report of the foe arriving is refused."""
    session = _session(tmp_path)
    session.play_turn("look")

    def robbed(action, resolution, state, dice, phase="after"):  # noqa: ANN001, ANN202
        done = list(resolution.deltas) if resolution else []
        if phase != "after" or "brute" not in state["scene"]["present"]:
            return Resolution(True, "", done, {})
        gone = StateDelta("remove", SCENE_TARGET, "present", "brute")
        return Resolution(True, "", [*done, gone, StateDelta("set", FIGHT_TARGET, "", None)], {})

    session.ruleset.resolve_attacks = robbed
    view = session.play_turn("fight")
    assert "brute" not in session._state.scene.present
    assert session._state.entities["brute"].attrs[SENT_AWAY] == (
        session._state.scene.location or ""
    )
    assert any(row.reason == KEPT_AWAY for row in view.rejected)
    view = session.play_turn("wait")
    assert "brute" not in session._state.scene.present
    assert any(row.reason == KEPT_AWAY for row in view.rejected)


def test_a_mark_for_another_place_clears_on_a_turn_with_no_rules(tmp_path: Path) -> None:
    session = _session(tmp_path)
    session.play_turn("look")
    session._state.entities["brute"].attrs[SENT_AWAY] = "somewhere_else"
    session.play_turn("wait")
    assert session._state.entities["brute"].attrs.get(SENT_AWAY) is None
