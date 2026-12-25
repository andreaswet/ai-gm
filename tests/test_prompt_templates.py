import json
from pathlib import Path

import pytest

from aigm.llm import load_prompt
from aigm.pipeline import TurnPrompts
from aigm.rulesets.d20_dr import prompts as pirate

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
        "player_input": PLAYER_INPUT,
        "scene": SCENE,
        "clock": "Now: Day 1, shift 2. Units: shift (the smallest); 1 day = 4 shift.",
        "entities": json.dumps({"rowan": {"kind": "npc", "name": "Rowan"}}),
        "narration": "Rowan closes the gate. A copper bell hangs beside it.",
    },
}


SNAPSHOT_CASES = [
    (
        "intent",
        14,
        {
            **RENDER_CASES["intent"],
            "entities": INTENT_ENTITIES,
            "recent": "- turn 3: Rowan lowers the bar across the road.",
            "people": "People here. Each acts only on what is listed under them:\n- Rowan (rowan)",
        },
    ),
    ("narrator", 14, {**RENDER_CASES["narrator"], "people": "(none)", "sheets": "(none)"}),
    ("extractor", 30, RENDER_CASES["extractor"]),
    (
        "foe",
        3,
        {
            "scene": SCENE,
            "foe": "Orc",
            "targets": "player: Rowan\npc2: Mira",
            "waits": "wait:pc2: Mira",
            "log": "Rowan hits Orc for 4 damage",
        },
    ),
    (
        "foe_choice",
        3,
        {
            "scene": SCENE,
            "question": "Choose a critical effect against Rowan.",
            "foe": "Orc",
            "options": "double: Double the weapon dice\narmor: Ignore armor",
            "log": "Rowan hits Orc for 4 damage",
        },
    ),
    (
        "sheet",
        4,
        {
            "person": json.dumps({"id": "rowan", "name": "Rowan", "label": "the gatekeeper"}),
            "seed": json.dumps({"personality": {"name": "Gossip"}, "kin": "hill-folk"}),
            "setting": json.dumps({"places": [], "people_and_groups": {}}),
            "narration": "Rowan closes the gate.",
        },
    ),
    (
        "sheet_more",
        3,
        {
            "person": json.dumps({"id": "rowan", "name": "Rowan"}),
            "characters": json.dumps({"mira": "Mira"}),
            "narration": "Rowan opens the gate again.",
        },
    ),
    (
        "summary",
        1,
        {
            "story": "You came to Brightwater and took Olla's job.",
            "turns": "Turn 5: Olla hands you the cellar key.",
        },
    ),
    (
        "prep",
        8,
        {
            "today": "3",
            "party": "Wren",
            "here": "Mill",
            "places": "- mill: Mill",
            "people": "- miller: Hob",
            "threats": "(none yet)",
            "story": "(none yet)",
            "changes": "Mill (mill):\n- Day 2: Hob died",
            "groups": "- guild: The Guild, standing -2 (Unfriendly); wants: the mill by day 9",
            "recent_kinds": "- threat: cult, ruin: faith, site: holy place, role: fanatic",
            "campaign_wanted": "2",
            "more_moves": "none",
            "site_roll": "Natural cave (Damp walls)",
            "play_mix": "Of the last 20 turns: 4 fighting, 10 talking, 6 other things.",
            "player_facts": "- wren (Wren): Wren's father drowned in the mill race.",
        },
    ),
]
PIRATE_CASES = [
    (
        "captain",
        2,
        {
            "count": "37",
            "ports": "- beach: Beach (Northern)",
            "living": "Ann, Bob",
            "story": "(just begun)",
        },
    ),
    (
        "developments",
        1,
        {
            "days": "3",
            "most": "3",
            "far": "1",
            "story": "They came by sea.",
            "near": "- beach: Beach, a place they use",
            "places": "beach, hills",
            "sea": "And `at sea`, for `comes` alone: the heroes have a ship.",
            "mood": "- They are in beach.",
            "faces": "- cook: Hob, the cook",
            "coming": "(nobody)",
            "world": "(no nations)",
            "works": "(nothing)",
            "crowns": "(nothing: no wars, prices or letters yet)",
            "player": '- p1: cook remembers Wren for a wrong, 100 days ago: "You burned my boat."',
            "deeds": "(nothing yet: these are the first)",
            "captains": "- cat: Cat, of hills",
        },
    ),
]
"""The pirate game's own prompts (D-383)."""


def test_only_the_loaded_prompt_versions_are_kept() -> None:
    kept = {path.name for path in Path(__file__).parents[1].joinpath("prompts").glob("*.v*.md")}
    loaded = TurnPrompts.load()
    assert kept == {
        "intent.v14.md",
        "narrator.v14.md",
        "extractor.v30.md",
        "foe.v3.md",
        "foe_choice.v3.md",
        "sheet.v4.md",
        "sheet_more.v3.md",
        "summary.v1.md",
        "prep.v8.md",
        "changed.v1.md",
        "round.v2.md",
        "business.v1.md",
        "ending.v1.md",
        "secrets.v1.md",
        "side_story.v1.md",
        "secrets_report.v2.md",
        "anthropic-respond.v1.md",
        "jobs.v1.md",
        "open_only.v1.md",
        "open_fields.v1.md",
        "bonds.v1.md",
        "bond_line.v1.md",
        "gm_notes.v1.md",
        "lore.v1.md",
        "lore_change.v1.md",
        "rumors.v1.md",
        "leads.v1.md",
        "map.v1.md",
        "false_leads.v1.md",
        "sparks.v2.md",
        "torn_maps.v1.md",
        "hold.v2.md",
        "hold_seen.v1.md",
        "hold_aboard.v1.md",
        "hold_report.v2.md",
        "papers.v1.md",
        "captured.v1.md",
        "keepsakes.v1.md",
        "keepsakes_report.v1.md",
        "let_go.v1.md",
        "spark_examples.v1.md",
        "piece.v1.md",
        "shut.v1.md",
        "find.v1.md",
        "named.v1.md",
        "clue.v1.md",
        "trap.v1.md",
        "tell.v1.md",
        "threat_sign.v1.md",
        "foes_near.v1.md",
        "risen.v1.md",
        "dead_here.v1.md",
        "rooms.v1.md",
        "curse_lifted.v1.md",
        "cost.v1.md",
        "foe_purpose.v1.md",
        "foe_purpose_end.v1.md",
        "grimoire.v1.md",
        "encounter.v2.md",
        "encounter_own.v1.md",
        "company.v1.md",
        "walk.v1.md",
        "hour.v1.md",
        "omen.v1.md",
        "new_place.v1.md",
        "law.v1.md",
        "plan.v1.md",
        "task.v1.md",
        "way.v1.md",
        "path.v1.md",
        "move.v1.md",
        "detail.v2.md",
        "obstacle.v1.md",
        "barred.v1.md",
        "task_trap.v1.md",
        "asked.v1.md",
        "order.v1.md",
        "plan_report.v1.md",
        "focus.v1.md",
        "errand.v1.md",
        "question.v1.md",
        "later.v1.md",
        "weeks.v1.md",
        "refused.v1.md",
        "sailed.v4.md",
        "ruled.v1.md",
        "habit.v1.md",
        "errand_twists.v1.md",
        "unread.v1.md",
        "repay.v1.md",
        "deed_back.v1.md",
        "shared_back.v1.md",
        "voices.v1.md",
        "undone.v1.md",
        "undone_report.v1.md",
        "watch_comes.v1.md",
        "watch_goes.v1.md",
    }
    assert loaded == TurnPrompts(
        *(load_prompt(name, version) for name, version, _ in SNAPSHOT_CASES)
    )


def test_only_the_pirate_prompt_versions_that_are_loaded_are_kept() -> None:
    kept = {path.name for path in Path(pirate.__file__).parent.glob("*.v*.md")}
    assert kept == {
        "captain.v2.md",
        "captains.v1.md",
        "developments.v1.md",
        "crown.v1.md",
        "crowns.v1.md",
        "serve.v1.md",
        "service.v1.md",
        "work.v1.md",
        "works.v1.md",
    }


@pytest.mark.parametrize(
    ("load", "name", "version", "slots"),
    [(load_prompt, *case) for case in SNAPSHOT_CASES]
    + [(pirate.load_prompt, *case) for case in PIRATE_CASES],
)
def test_rendered_prompt_snapshot(load, name: str, version: int, slots: dict[str, str]) -> None:
    system, *users = load(name, version).render(**slots)
    assert [m["role"] for m in (system, *users)] == ["system"] + ["user"] * len(users)
    user = "\n\n=== cache ===\n\n".join(m["content"] for m in users)
    rendered = f"{system['content']}\n\n---\n\n{user}\n"
    assert rendered == (SNAPSHOTS / f"{name}.v{version}.md").read_text(encoding="utf-8")


def test_default_narrator_prompt_forbids_a_closing_question() -> None:
    assert "or with a question to the player." in TurnPrompts.load().narrator.system


def test_default_narrator_prompt_has_people_decide() -> None:
    system = " ".join(TurnPrompts.load().narrator.system.split())  # issue #230
    assert "they settle it this turn" in system
    assert "A task someone agreed to is started this turn." in system
    assert "traveller" not in system and "tapestry" not in system  # D-189


def test_default_extractor_prompt_offers_three_entity_kinds() -> None:
    system = " ".join(TurnPrompts.load().extractor.system.split())
    assert (
        "only these three kinds: `character` (people and creatures), `place`, and `item`" in system
    )
    assert "Create a faction, group or organisation only as Factions below says." in system  # D-080


def test_default_intent_prompt_lists_foes_with_danger_words() -> None:
    intent = TurnPrompts.load().intent
    assert intent == load_prompt("intent", 14)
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
    with pytest.raises(FileNotFoundError, match=r"intent\.v3\.md"):
        load_prompt("intent", 3)


def test_render_prompt_requires_all_slots() -> None:
    with pytest.raises(KeyError, match="brief"):
        load_prompt("narrator", 14).render(
            player_input=PLAYER_INPUT, scene=SCENE, memory=MEMORY, sheets="(none)"
        )
    with pytest.raises(KeyError, match="recent"):
        load_prompt("intent", 14).render(**RENDER_CASES["intent"], entities=INTENT_ENTITIES)


def test_load_prompt_rejects_path_names() -> None:
    with pytest.raises(ValueError, match="prompt name"):
        load_prompt("../intent", 1)
