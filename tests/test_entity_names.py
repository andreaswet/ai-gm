"""An entity's proper name is kept apart from its label (issue #67, D-025)."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from aigm import registry
from aigm.core import Entity, Scene, display_name, entity_title
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import EntityRecord, MemoryStore
from aigm.memory.schema import _MIGRATIONS
from aigm.pipeline import Providers, TurnPrompts
from aigm.pipeline.turn import _entity_line
from aigm.session import CampaignSession

RS = registry.load("simple_d6")
FREE = '{"kind":"freeform"}'


def create(target: str, value: object, path: str = "") -> dict:
    return {"op": "create", "target": target, "path": path, "value": value}


# Player input -> (narration, extractor output).
SCRIPT: dict[str, tuple[str, dict]] = {
    "I enter the tavern": (
        "A smoky tavern. A smith in a scorched apron nods at you.",
        {
            "deltas": [
                create("blacksmith_tavern", {"kind": "place", "label": "the tavern"}),
                create("village_smith", {"kind": "character", "label": "the smith"}),
            ],
            "scene": {
                "location": "blacksmith_tavern",
                "came_along": [],
                "arrived": ["village_smith"],
            },
        },
    ),
    "What is your name, and what is this place?": (
        "'Brannoc,' he says. 'And this is The Cold Anvil.'",
        {
            "deltas": [
                create("village_smith", "Brannoc", "name"),
                create("blacksmith_tavern", "The Cold Anvil", "name"),
            ],
            "scene": {"came_along": []},
        },
    ),
    "I look around": ("Nothing changes.", {"deltas": [], "scene": {"came_along": []}}),
}


def scripted(text: str) -> Providers:
    narration, extracted = SCRIPT[text]
    usage = Usage(0, 0, 0.0)
    return Providers(
        FakeProvider([Completion(FREE, usage)]),
        FakeProvider([Completion(narration, usage)]),
        FakeProvider([Completion(json.dumps(extracted), usage)]),
    )


def new_session(tmp_path: Path) -> CampaignSession:
    return CampaignSession.create(
        tmp_path / "c.sqlite3", "simple_d6", "Ash", 3, providers_factory=scripted
    )


def test_label_shows_until_the_story_gives_a_name(tmp_path: Path) -> None:
    session = new_session(tmp_path)
    session.play_turn("I enter the tavern")
    now = session.scene_now()
    assert now.location == "the tavern (blacksmith_tavern)"
    assert "the smith (village_smith)" in now.present

    session.play_turn("What is your name, and what is this place?")
    now = session.scene_now()
    assert now.location == "The Cold Anvil (blacksmith_tavern)"
    assert "Brannoc (village_smith)" in now.present
    smith = session._state.entities["village_smith"].attrs
    assert smith == {"label": "the smith", "name": "Brannoc"}

    session.play_turn("I look around")
    seen = session.narrator_input()
    assert seen is not None
    assert seen.location == "The Cold Anvil (blacksmith_tavern)"
    assert "Brannoc (village_smith)" in seen.present


def test_narrator_saw_the_label_before_the_name(tmp_path: Path) -> None:
    session = new_session(tmp_path)
    session.play_turn("I enter the tavern")
    session.play_turn("What is your name, and what is this place?")
    seen = session.narrator_input()
    assert seen is not None
    assert seen.location == "the tavern (blacksmith_tavern)"
    assert "the smith (village_smith)" in seen.present


def test_entity_with_only_a_name_shows_as_before() -> None:
    assert entity_title({"name": "Rowan"}) == "Rowan"
    assert display_name("rowan", entity_title({"name": "Rowan"})) == "Rowan (rowan)"
    assert display_name("rowan", entity_title({"name": "", "hp": 3})) == "rowan"
    assert display_name("gate", entity_title({"name": "gate"})) == "gate"
    record = EntityRecord(Entity("rowan", "npc", {"name": "Rowan", "hp": 3}), 1)
    assert _entity_line(record) == 'rowan (npc) [name: Rowan]: {"hp": 3}'


def test_narrator_sees_name_and_label_marked() -> None:
    unnamed = EntityRecord(Entity("village_smith", "npc", {"label": "the smith"}), 1)
    assert _entity_line(unnamed) == "village_smith (npc) [name: none yet; label: the smith]: {}"
    named = EntityRecord(
        Entity("village_smith", "npc", {"label": "the smith", "name": "Brannoc"}), 2
    )
    assert _entity_line(named) == "village_smith (npc) [name: Brannoc; label: the smith]: {}"
    bare = EntityRecord(Entity("rock", "thing", {"heavy": True}), 1)
    assert _entity_line(bare) == 'rock (thing): {"heavy": true}'


def test_default_prompts_separate_name_from_label() -> None:
    prompts = TurnPrompts.load()
    extractor = " ".join(prompts.extractor.system.split())
    narrator = " ".join(prompts.narrator.system.split())
    assert "must have a `label`" in extractor
    assert "Never use a description as the `name`." in extractor
    assert '"name: none yet"' in narrator
    assert "Never present the label as a name." in narrator


def test_memory_search_finds_an_entity_by_its_label(tmp_path: Path) -> None:
    smith = Entity("village_smith", "npc", {"label": "the burly smith"})
    with MemoryStore(tmp_path / "campaign.sqlite") as store:
        store.save_entity(smith, last_seen_turn=1)
        assert store.retrieve(Scene(), "burly", 5).hits == (EntityRecord(smith, 1),)


def test_version_four_database_indexes_existing_labels(tmp_path: Path) -> None:
    path = tmp_path / "campaign.sqlite"
    attrs = json.dumps({"label": "the burly smith"})
    with closing(sqlite3.connect(path)) as connection:
        with connection:
            for statements in _MIGRATIONS[:4]:
                for statement in statements:
                    connection.execute(statement)
            connection.execute("PRAGMA user_version = 4")
            connection.execute(
                "INSERT INTO entities VALUES ('village_smith', 'npc', '', 'Hammers.', ?, 2)",
                (attrs,),
            )
            connection.execute(
                "INSERT INTO entities VALUES ('rowan', 'npc', 'Rowan', '', '{\"hp\": 3}', 1)"
            )
    smith = Entity("village_smith", "npc", {"label": "the burly smith"})
    rowan = Entity("rowan", "npc", {"hp": 3})
    with MemoryStore(path) as store:
        assert store.retrieve(Scene(), "burly", 5).hits == (EntityRecord(smith, 2),)
        assert store.retrieve(Scene(), "hammers", 5).hits == (EntityRecord(smith, 2),)
        assert store.retrieve(Scene(), "Rowan", 5).hits == (EntityRecord(rowan, 1),)
