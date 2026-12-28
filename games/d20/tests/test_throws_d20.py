"""Whole fights where the player throws every die of their heroes (D-412)."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from play_both import FOES, START, new_campaign, play_both
from test_prep import PROPOSAL
from test_tasks import WHEEL

from aigm.llm import Completion, FakeProvider, Usage
from aigm.pipeline import Providers
from aigm.session import CampaignSession, WaitingView
from aigm.session import campaign as campaign_module

LINES = [START, '{"kind": "test", "params": {"skill": "Sneaking"}}', "I look around"]


@pytest.mark.parametrize("seed", (101, 104, 107))
def test_a_thrown_fight_is_the_same_fight(tmp_path: Path, seed: int) -> None:
    labels = play_both(lambda f, s: new_campaign(f, "d20", "sample", s), tmp_path, seed, LINES)
    assert not [label for label in labels if label.startswith(("Orc", "Wolf "))]
    assert set(labels) & {"Evading roll", "Wren dodge"}


def test_a_throw_after_the_next_adventure_is_written_survives_a_restart(tmp_path: Path) -> None:
    """Every AI role that was on when the turn began must count when it is brought back."""
    asked: list[str] = []

    class One(FakeProvider):
        def __init__(self, role: str, text: str) -> None:
            super().__init__([Completion(text, Usage(0, 0, 0.0))])
            self.role = role

        def complete(self, messages, *, json_schema=None):  # type: ignore[no-untyped-def]
            asked.append(self.role)
            return super().complete(messages, json_schema=json_schema)

    def providers(line: str) -> Providers:
        return Providers(
            One("intent", '{"kind": "freeform", "task": "wheel"}'),
            One("narrator", "It happens."),
            One("extractor", '{"deltas": []}'),
            prep=One("prep", json.dumps(PROPOSAL)),
        )

    def reopen() -> CampaignSession:
        campaign_module._waiting.clear()
        return CampaignSession.open(path, providers_factory=providers, data_dir=tmp_path)

    path = new_campaign(tmp_path, "d20", "sample", 4).path
    task = {k: v for k, v in WHEEL.items() if k not in ("time", "points", "item")}
    task |= {"roll": "Sneaking", "trap": {"skill": "Evading", "damage": [2, 6]}}
    with closing(sqlite3.connect(path)) as db, db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["mill"] = {
            "kind": "place",
            "name": "Mill",
            "scale": "location",
            "tasks": [task],
        }
        state["scene"]["location"] = "mill"
        state["scene"]["present"] = [p for p in state["scene"]["present"] if p not in FOES]
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    session = reopen()
    view = session.start_turn("I free the wheel", throwing=True)
    while isinstance(view, WaitingView) and "prep" not in asked:
        view = session.throw(view.throw.number)[0] if view.throw else session.choose(None)
    assert isinstance(view, WaitingView) and "prep" in asked
    before = list(asked)
    again = reopen()
    assert again.waiting() == view and again.dropped() is None
    assert asked == before
