import json
from pathlib import Path

import pytest

from aigm.llm import load_prompt

SNAPSHOTS = Path(__file__).with_name("snapshots")
SCENE = "Mira stands at the toll gate."
PLAYER_INPUT = "I offer Rowan ${amount} in silver."
MEMORY = "The gatekeeper is called Rowan."
RENDER_CASES = {
    "intent": {
        "scene": SCENE,
        "actor": "mira",
        "action_schema": json.dumps(
            {"properties": {"kind": {"const": "bargain"}, "params": {"type": "object"}}},
            indent=2,
        ),
        "player_input": PLAYER_INPUT,
    },
    "narrator": {
        "scene": SCENE,
        "player_input": PLAYER_INPUT,
        "brief": "The offer failed. Mira kept her silver.",
        "memory": MEMORY,
    },
    "extractor": {
        "scene": SCENE,
        "entities": json.dumps({"rowan": {"kind": "npc", "name": "Rowan"}}),
        "narration": "Rowan closes the gate. A copper bell hangs beside it.",
    },
}


@pytest.mark.parametrize("name", RENDER_CASES)
def test_rendered_prompt_snapshot(name: str) -> None:
    system, user = load_prompt(name, 1).render(**RENDER_CASES[name])
    assert (system["role"], user["role"]) == ("system", "user")
    rendered = f"{system['content']}\n\n---\n\n{user['content']}\n"
    assert rendered == (SNAPSHOTS / f"{name}.v1.md").read_text(encoding="utf-8")


def test_load_prompt_requires_known_revision() -> None:
    assert "$player_input" in load_prompt("intent", 1).user
    with pytest.raises(FileNotFoundError, match=r"intent\.v2\.md"):
        load_prompt("intent", 2)


def test_render_prompt_requires_all_slots() -> None:
    with pytest.raises(KeyError, match="brief"):
        load_prompt("narrator", 1).render(player_input=PLAYER_INPUT, scene=SCENE, memory=MEMORY)


def test_load_prompt_rejects_path_names() -> None:
    with pytest.raises(ValueError, match="prompt name"):
        load_prompt("../intent", 1)
