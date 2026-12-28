"""A refused action, or a turn naming no foes, doesn't end a fight (D-133, issue #566)."""

from __future__ import annotations

import json
from pathlib import Path

from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
INTENTS = {
    "fight": '{"kind":"freeform","foes":[{"id":"brute"}]}',
    "juggle": '{"kind":"test","params":{"skill":"Juggling"}}',  # refused by the rules
    "bad": '{"kind":"test","params":{"ability":"juggling"}}',  # refused by d20_dr
}


def _providers(text: str) -> Providers:
    usage = Usage(0, 0, 0)
    brute = {"kind": "character", "label": "brute"}
    create = {"op": "create", "target": "brute", "path": "", "value": brute}
    scene = {"came_along": [], "arrived": ["brute"]}
    extracted = {"deltas": [create], "scene": scene} if text == "look" else {"deltas": []}
    return Providers(
        FakeProvider([Completion(INTENTS.get(text, "{}"), usage)]),
        FakeProvider([Completion("The brute swings.", usage)]),
        FakeProvider([Completion(json.dumps(extracted), usage)]),
    )


def _fight(path: Path) -> dict | None:
    with MemoryStore(path) as store:
        return store.load_campaign()[3].fight
