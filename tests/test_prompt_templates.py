import json
from pathlib import Path

import pytest

from aigm.llm import load_prompt
from aigm.pipeline import TurnPrompts

SNAPSHOTS = Path(__file__).with_name("snapshots")
SCENE = "Mira stands at the toll gate."
PLAYER_INPUT = "I offer Rowan ${amount} in silver."
MEMORY = "The gatekeeper is called Rowan."
INTENT_ENTITIES = json.dumps(
    [{"id": "rowan", "kind": "npc", "name": "Rowan", "description": "Keeps the toll gate."}],
    indent=1,
)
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


SNAPSHOT_CASES = [
    ("intent", 1, RENDER_CASES["intent"]),
    ("intent", 2, {**RENDER_CASES["intent"], "entities": INTENT_ENTITIES}),
    (
        "intent",
        4,
        {
            **RENDER_CASES["intent"],
            "entities": INTENT_ENTITIES,
            "recent": "- turn 3: Rowan lowers the bar across the road.",
        },
    ),
    ("narrator", 1, RENDER_CASES["narrator"]),
    ("narrator", 2, RENDER_CASES["narrator"]),
    ("extractor", 1, RENDER_CASES["extractor"]),
    ("extractor", 2, RENDER_CASES["extractor"]),
    ("extractor", 3, RENDER_CASES["extractor"]),
    ("extractor", 4, RENDER_CASES["extractor"]),
    ("extractor", 5, RENDER_CASES["extractor"]),
    ("extractor", 6, RENDER_CASES["extractor"]),
    ("extractor", 7, RENDER_CASES["extractor"]),
    ("narrator", 3, RENDER_CASES["narrator"]),
    ("narrator", 4, RENDER_CASES["narrator"]),
]


@pytest.mark.parametrize(("name", "version", "slots"), SNAPSHOT_CASES)
def test_rendered_prompt_snapshot(name: str, version: int, slots: dict[str, str]) -> None:
    system, user = load_prompt(name, version).render(**slots)
    assert (system["role"], user["role"]) == ("system", "user")
    rendered = f"{system['content']}\n\n---\n\n{user['content']}\n"
    assert rendered == (SNAPSHOTS / f"{name}.v{version}.md").read_text(encoding="utf-8")


def test_default_narrator_prompt_forbids_a_closing_question() -> None:
    narrator = TurnPrompts.load().narrator
    assert narrator == load_prompt("narrator", 4)
    assert "never with a question to the player." in narrator.system
    assert load_prompt("narrator", 3).user == narrator.user  # same slots as v3


def test_default_extractor_prompt_is_v7() -> None:
    assert TurnPrompts.load().extractor == load_prompt("extractor", 7)
    assert TurnPrompts.load(extractor=6).extractor == load_prompt("extractor", 6)
    assert TurnPrompts.load(extractor=5).extractor == load_prompt("extractor", 5)
    assert TurnPrompts.load(extractor=4).extractor == load_prompt("extractor", 4)


def test_intent_v3_requests_tests_for_risky_attempts() -> None:
    intent = load_prompt("intent", 3)
    assert intent.user == load_prompt("intent", 2).user
    for instruction in (
        "risky or uncertain attempt whose outcome matters",
        "Use `normal` when unsure.",
        'are `{"kind": "freeform"}`.',
        "never its name or a description",
        "Never choose numeric difficulties or modifiers.",
    ):
        assert instruction in intent.system


def test_default_intent_prompt_lists_foes_with_danger_words() -> None:
    intent = TurnPrompts.load().intent
    assert intent == load_prompt("intent", 4)
    assert "## Last turn\n$recent" in intent.user
    for instruction in (
        "risky or uncertain attempt whose outcome matters",
        "`foes` lists every present character who fights the player this turn",
        "`danger`: `weak`, `normal`, or `tough`",
        "Use an empty list when nobody fights the player.",
        "never its name or a description",
        "Never choose numbers",
    ):
        assert instruction in intent.system


def test_load_prompt_requires_known_revision() -> None:
    assert "$player_input" in load_prompt("intent", 1).user
    assert "$entities" in load_prompt("intent", 2).user
    with pytest.raises(FileNotFoundError, match=r"intent\.v99\.md"):
        load_prompt("intent", 99)


def test_intent_v2_requires_entities() -> None:
    with pytest.raises(KeyError, match="entities"):
        load_prompt("intent", 2).render(**RENDER_CASES["intent"])


def test_render_prompt_requires_all_slots() -> None:
    with pytest.raises(KeyError, match="brief"):
        load_prompt("narrator", 1).render(player_input=PLAYER_INPUT, scene=SCENE, memory=MEMORY)


def test_load_prompt_rejects_path_names() -> None:
    with pytest.raises(ValueError, match="prompt name"):
        load_prompt("../intent", 1)
