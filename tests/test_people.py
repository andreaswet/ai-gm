"""People kept by the extractor (D-032, issue #41): two texts per character, rewrites that
code checks, the last known place kept by code, no factions, and a trimmed extractor
input that still recognises returning characters."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from aigm.core import Entity, GameState, Scene
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPrompts, replay
from aigm.pipeline.extraction import (
    TEXT_LIMITS,
    check_extracted,
    extractor_entities,
    last_place_deltas,
)
from aigm.ruleset import StateDelta
from aigm.session import CampaignSession
from aigm.session.campaign import _for_player

FREE = '{"kind":"freeform"}'
USAGE = Usage(0, 0, 0.0)
SMITH = "A broad one-eyed smith with a scorched leather apron."


def create(target: str, value: dict) -> dict:
    return {"op": "create", "target": target, "path": "", "value": value}


def rewrite(target: str, path: str, text: str) -> dict:
    return {"op": "set", "target": target, "path": path, "value": text}


def place(eid: str, name: str) -> dict:
    return create(eid, {"kind": "place", "name": name, "scale": "location"})


class Script:
    """Player input → (narration, extractor output); every other input is a quiet turn."""

    def __init__(self, turns: dict[str, tuple[str, dict]]) -> None:
        self.turns = turns
        self.extractors: list[FakeProvider] = []

    def __call__(self, text: str) -> Providers:
        narration, extracted = self.turns.get(
            text, ("Rain drums on the road.", {"deltas": [], "scene": {"came_along": []}})
        )
        extractor = FakeProvider([Completion(json.dumps(extracted), USAGE)])
        self.extractors.append(extractor)
        return Providers(
            FakeProvider([Completion(FREE, USAGE)]),
            FakeProvider([Completion(narration, USAGE)]),
            extractor,
        )

    def last_entities(self) -> dict:
        user = self.extractors[-1].calls[0].messages[-1]["content"]
        return json.loads(user.split("## Existing entities\n", 1)[1].split("\n\n## ")[0])


def session(tmp_path: Path, script: Script) -> CampaignSession:
    return CampaignSession.create(
        tmp_path / "c.sqlite3", "simple_d6", "Ash", 3, providers_factory=script
    )


FORGE = {
    "I walk into the forge": (
        "Sparks fly. A one-eyed smith named Brannoc wipes his hands on his apron.",
        {
            "deltas": [
                place("forge", "The Forge"),
                create(
                    "brannoc",
                    {
                        "kind": "character",
                        "name": "Brannoc",
                        "label": "the smith",
                        "description": SMITH,
                    },
                ),
            ],
            "scene": {"location": "forge", "came_along": [], "arrived": ["brannoc"]},
        },
    ),
    "I head out to the marsh": (
        "Reeds hiss in the wind.",
        {"deltas": [place("marsh", "The Marsh")], "scene": {"location": "marsh", "came_along": []}},
    ),
}


def test_a_returning_character_is_recognised_after_fifty_turns(tmp_path: Path) -> None:
    back = (
        "A one-eyed smith in a scorched apron steps out of the fog, his left arm now bound "
        "in a sling.",
        {
            "deltas": [
                rewrite(
                    "brannoc", "description", SMITH + " His left arm hangs in a sling for good."
                )
            ],
            "scene": {"came_along": [], "arrived": ["brannoc"]},
        },
    )
    script = Script({**FORGE, "Who comes out of the fog?": back})
    game = session(tmp_path, script)
    game.play_turn("I walk into the forge")
    game.play_turn("I head out to the marsh")
    for n in range(50):
        game.play_turn(f"I wade on, step {n}")
    assert script.last_entities()["brannoc"] == "character: Brannoc"  # one short line
    game.play_turn("Who comes out of the fog?")
    seen = script.last_entities()["brannoc"]
    assert isinstance(seen, dict) and seen["description"] == SMITH  # found by memory search
    people = [e for e in game._state.entities.values() if e.kind == "character"]
    smiths = [e for e in people if "smith" in e.attrs.get("description", "")]
    assert [e.id for e in smiths] == ["brannoc"]
    assert smiths[0].attrs["description"].endswith("in a sling for good.")
    assert "brannoc" in game._state.scene.present
    assert smiths[0].attrs["last_place"] == "marsh"


def test_the_last_known_place_is_kept_by_code(tmp_path: Path) -> None:
    script = Script(FORGE)
    game = session(tmp_path, script)
    game.play_turn("I walk into the forge")
    assert game._state.entities["brannoc"].attrs["last_place"] == "forge"
    game.play_turn("I head out to the marsh")  # Brannoc stays behind
    assert "brannoc" not in game._state.scene.present
    assert game._state.entities["brannoc"].attrs["last_place"] == "forge"
    assert "last_place" not in game._state.entities[game._player_id].attrs


def _state() -> GameState:
    return GameState(
        entities={
            "pc": Entity("pc", "character", {"name": "Ash", "hp": 5}),
            "mira": Entity("mira", "character", {"name": "Mira", "description": "A ferrywoman."}),
            "far": Entity("far", "character", {"label": "a far-off hermit", "notes": "Hides."}),
            "dock": Entity("dock", "place", {"name": "The Dock", "scale": "location"}),
        },
        scene=Scene(location="dock", present=["pc", "mira"]),
    )


def test_code_allows_only_rewrites_of_the_two_texts() -> None:
    state, pcs = _state(), ["pc"]

    def why(op: str, target: str, path: str, value: object) -> str | None:
        return check_extracted(StateDelta(op, target, path, value), state, pcs)

    assert why("set", "mira", "description", "A ferrywoman, now hostile to Ash.") is None
    assert why("set", "mira", "notes", "Wants the ferry back.") is None
    assert why("set", "mira", "name", "Myra") is not None
    assert why("set", "mira", "hp", 1) is not None
    assert why("set", "pc", "description", "Tall.") is not None
    assert (
        why("set", "dock", "scale", "area") is not None
    )  # a place's description may change (D-086)
    assert why("set", "nobody", "notes", "x") is not None
    assert why("create", "mira", "last_place", "dock") is not None
    assert why("create", "x", "", {"kind": "character", "last_place": "dock"}) is not None
    long = " ".join(["word"] * (TEXT_LIMITS["description"] + 1))
    assert "word limit" in (why("set", "mira", "description", long) or "")
    assert "word limit" in (
        why("create", "y", "", {"kind": "character", "description": long}) or ""
    )
    assert why("create", "far", "description", "Bent and grey.") is None
    notes = " ".join(["word"] * TEXT_LIMITS["notes"])
    assert why("set", "mira", "notes", notes) is None


def test_rewrites_and_the_old_text_in_the_event_log(tmp_path: Path) -> None:
    hostile = "Brannoc, once friendly, now bars the forge door to Ash."
    long = " ".join(["word"] * 150)
    script = Script(
        {
            **FORGE,
            "I insult his mother": (
                "Brannoc's face hardens. He will not serve you again.",
                {
                    "deltas": [
                        rewrite("brannoc", "description", hostile),
                        rewrite("brannoc", "notes", long),  # notes allow 200 words
                        rewrite("brannoc", "name", "Bran"),
                    ],
                    "scene": {"came_along": []},
                },
            ),
            "I wave": (
                "He grunts.",
                {
                    "deltas": [rewrite("brannoc", "description", " ".join(["x"] * 101))],
                    "scene": {"came_along": []},
                },
            ),
        }
    )
    game = session(tmp_path, script)
    game.play_turn("I walk into the forge")
    game.play_turn("I insult his mother")
    smith = game._state.entities["brannoc"].attrs
    assert smith["description"] == hostile and smith["name"] == "Brannoc"
    assert smith["notes"] == long
    game.play_turn("I wave")  # over the limit: rejected, the old text stays
    assert game._state.entities["brannoc"].attrs["description"] == hostile
    with MemoryStore(game.path) as store:
        events = list(store.iter_events())
    created = [d for d in events[0].extracted if d.target == "brannoc"][0]
    assert created.value["description"] == SMITH  # the earlier text stays in history


def test_replay_reproduces_the_rewritten_records(tmp_path: Path) -> None:
    script = Script(
        {
            **FORGE,
            "I pay him": (
                "He nods, pleased.",
                {
                    "deltas": [
                        rewrite("brannoc", "notes", "Wants to buy back his father's anvil.")
                    ],
                    "scene": {"came_along": []},
                },
            ),
        }
    )
    game = session(tmp_path, script)
    game.play_turn("I walk into the forge")
    before = game._state.copy()
    shutil.copy(game.path, tmp_path / "replay.sqlite3")  # the campaign as it was before
    game.play_turn("I pay him")
    with MemoryStore(game.path) as store:
        event = list(store.iter_events())[-1]
    with MemoryStore(tmp_path / "replay.sqlite3") as scratch:
        again = replay(
            event,
            before,
            ruleset=game.ruleset,
            memory=scratch,
            prompts=TurnPrompts.load(),
            player_id=game._player_id,
        )
    assert again.state.entities["brannoc"] == game._state.entities["brannoc"]


def test_new_factions_are_rejected(tmp_path: Path) -> None:
    script = Script(
        {
            "I meet the guild": (
                "The Lantern Guild's banner hangs over the door.",
                {"deltas": [create("guild", {"kind": "faction", "name": "Lantern Guild"})]},
            )
        }
    )
    game = session(tmp_path, script)
    game.play_turn("I meet the guild")
    assert "guild" not in game._state.entities


def test_the_extractor_sees_full_records_only_for_the_scene_and_search_hits() -> None:
    shown = extractor_entities(_state(), found=[])
    assert shown["mira"]["description"] == "A ferrywoman."
    assert shown["dock"]["name"] == "The Dock"
    assert shown["far"] == "character: a far-off hermit"
    assert extractor_entities(_state(), found=["far"])["far"]["notes"] == "Hides."


def test_last_place_moves_only_with_the_player() -> None:
    deltas = last_place_deltas(_state(), ["pc"])
    assert [(d.target, d.value) for d in deltas] == [("mira", "dock")]


def test_hidden_notes_never_reach_the_player() -> None:
    attrs = {"name": "Ash", "description": "Tall.", "notes": "Secretly a prince."}
    assert _for_player(attrs) == {"name": "Ash", "description": "Tall."}


def test_the_prompt_keeps_lasting_changes_and_wants_but_not_passing_things() -> None:
    system = " ".join(TurnPrompts.load().extractor.system.split())
    for rule in (
        "Never invent events, a past, or secrets the story hasn't hinted at.",
        "only when it shows how things are now after a lasting change",
        "rewrite `notes` when play makes clear what a character wants",
        "Do not record moods, passing remarks, rumours or plans.",
        "never create a second record for the same person",
    ):
        assert rule in system


def region(eid: str, name: str) -> dict:
    return create(eid, {"kind": "place", "name": name, "scale": "region"})


def test_a_far_away_character_is_left_out_until_named_then_reused(tmp_path: Path) -> None:
    """D-207: someone left in another region drops off the extractor's list, and naming
    them brings their full record back, so the extractor reuses them."""
    script = Script(
        {
            "I walk into the forge": (
                "A one-eyed smith named Brannoc wipes his hands.",
                {
                    "deltas": [
                        region("north", "The North"),
                        create(
                            "forge",
                            {"kind": "place", "name": "The Forge", "inside": "north"},
                        ),
                        create("brannoc", {"kind": "character", "name": "Brannoc"}),
                    ],
                    "scene": {"location": "forge", "came_along": [], "arrived": ["brannoc"]},
                },
            ),
            "I ride south": (
                "The road runs south for days.",
                {
                    "deltas": [
                        region("south", "The South"),
                        create(
                            "ferry",
                            {"kind": "place", "name": "The Ferry", "inside": "south"},
                        ),
                    ],
                    "scene": {"location": "ferry", "came_along": []},
                },
            ),
        }
    )
    game = session(tmp_path, script)
    for text in ("I walk into the forge", "I ride south", "I wait"):
        game.play_turn(text)
    assert "brannoc" not in script.last_entities()
    game.play_turn("I ask the ferryman about Brannoc")
    assert script.last_entities()["brannoc"]["last_place"] == "forge"
