import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from aigm.core import Entity, Event, GameState, Scene
from aigm.dice import Dice
from aigm.memory import (
    EntityRecord,
    EventRecord,
    MemoryStore,
    OldCampaignError,
    RetrievedMemory,
    UsageTotals,
)
from aigm.memory.schema import SCHEMA_VERSION
from aigm.ruleset import Action, Resolution, StateDelta


def test_retrieve_persisted_campaign_memory(tmp_path: Path) -> None:
    path = tmp_path / "campaign.sqlite"
    present = Entity("keeper", "npc", {"description": "Guards the gate.", "awake": True})
    location = Entity("gate", "place", {"name": "Gate"})
    distant = Entity("crypt", "place", {"description": "Moonstone vault."})
    dice = Dice(seed=2**80 + 123)
    dice.roll(1, 6, "open gate")
    event = Event(
        turn=3,
        seed=dice.seed,
        player_input="Open the gate",
        action=Action("open", "player"),
        resolution=Resolution(True, "Opened", deltas=[StateDelta("set", "gate", "open", True)]),
        narration="Moonstone moonstone.",
        rolls=dice.log,
    )
    with MemoryStore(path) as store:
        store.save_entity(present, last_seen_turn=3)
        store.save_entity(location, last_seen_turn=3)
        store.save_entity(distant, last_seen_turn=1)
        store.save_event(event, tokens=40, cost=0.001)

    with MemoryStore(path) as store:
        scene = Scene(location="gate", present=["keeper", "missing", "keeper"])
        result = store.retrieve(scene, "moonstone", 2)
        assert result.scene_entities == (EntityRecord(location, 3), EntityRecord(present, 3))
        assert result.hits == (EventRecord(event, 40, 0.001), EntityRecord(distant, 1))
        assert store.retrieve(scene, "moonstone", 1).hits == (EventRecord(event, 40, 0.001),)
        assert store.retrieve(scene, "moonstone", 0).hits == ()
        with pytest.raises(ValueError, match="non-negative"):
            store.retrieve(scene, "moonstone", -1)


def test_search_tracks_edits_and_treats_query_as_text(tmp_path: Path) -> None:
    entity = Entity("archive", "place", {"description": "Hidden map"})
    event = Event(turn=1, seed=42, player_input="Find the archive", narration="Ancient scroll")
    with MemoryStore(tmp_path / "campaign.sqlite") as store:
        store.save_entity(entity, last_seen_turn=1)
        store.save_event(event)
        updated_entity = replace(entity, attrs={"description": "Silver map"})
        updated_event = replace(event, narration="Silver key")
        store.save_entity(updated_entity, last_seen_turn=2)
        store.save_event(updated_event)
        assert store.retrieve(Scene(), "hidden ancient", 10).hits == ()
        assert store.retrieve(Scene(), 'body:("silver" - *)', 10).hits == (
            EntityRecord(updated_entity, 2),
            EventRecord(updated_event),
        )
        assert store.retrieve(Scene(), '"(*)"', 10).hits == ()


def test_search_by_entity_name_tracks_renames(tmp_path: Path) -> None:
    guard = Entity("guard", "npc", {"name": "Bram the Guard", "description": "Sleepy sentry."})
    renamed = replace(guard, attrs={**guard.attrs, "name": "Ari the Guard"})
    with MemoryStore(tmp_path / "campaign.sqlite") as store:
        store.save_entity(guard, last_seen_turn=1)
        assert store.retrieve(Scene(), "Bram", 5).hits == (EntityRecord(guard, 1),)

        store.save_entity(renamed, last_seen_turn=2)
        assert store.retrieve(Scene(), "Bram", 5).hits == ()
        assert store.retrieve(Scene(), "Ari", 5).hits == (EntityRecord(renamed, 2),)
        assert store.retrieve(Scene(), "sleepy", 5).hits == (EntityRecord(renamed, 2),)


def test_schema_is_at_the_current_version(tmp_path: Path) -> None:
    path = tmp_path / "campaign.sqlite"
    with MemoryStore(path), closing(sqlite3.connect(path)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone() == (SCHEMA_VERSION,)
    with MemoryStore(path) as store:  # reopening keeps the schema
        assert store.usage_totals() == UsageTotals()


@pytest.mark.parametrize(
    ("version", "words"),
    [(v, "older version of aigm.*Delete it") for v in (1, 3, 6)]
    + [(SCHEMA_VERSION + n, "newer version of aigm.*Keep it") for n in (1, 2)],
)
@pytest.mark.parametrize("require_campaign", [False, True])
def test_a_save_from_another_version_is_refused_clearly(
    tmp_path: Path, version: int, words: str, require_campaign: bool
) -> None:
    path = tmp_path / "campaign.sqlite"
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("CREATE TABLE campaign (id INTEGER PRIMARY KEY)")
        connection.execute("INSERT INTO campaign VALUES (1)")
        connection.execute(f"PRAGMA user_version = {version}")
    with pytest.raises(OldCampaignError, match=words):
        MemoryStore(path, require_campaign=require_campaign)


def test_a_version_9_file_opens_and_then_stores_whose_heroes_acted(tmp_path: Path) -> None:
    """Saves from before D-410 keep their turns, read-only too, and gain the new column."""
    path = tmp_path / "campaign.sqlite"
    old = Event(turn=1, seed=1, narration="Before.")
    with MemoryStore(path) as store:
        store.initialize_campaign("simple_d6", 1, "player", GameState())
        store.save_event(old)
    with closing(sqlite3.connect(path)) as connection, connection:
        connection.execute("ALTER TABLE events DROP COLUMN heroes")
        connection.execute("PRAGMA user_version = 9")
    with MemoryStore(path, read_only=True) as store:
        assert list(store.iter_events()) == [old]
    new = Event(turn=2, seed=2, narration="After.", heroes=("player",))
    watched = Event(turn=3, seed=3, heroes=())
    with MemoryStore(path) as store:
        store.save_event(new)
        store.save_event(watched)
        assert list(store.iter_events()) == [old, new, watched]


@pytest.mark.parametrize(
    ("query", "stored"),
    [("goblins", "goblin"), ("goblin", "goblins"), ("fighting", "fought the fight")],
)
def test_search_finds_word_forms(tmp_path: Path, query: str, stored: str) -> None:
    entity = Entity("raider", "character", {"label": f"a {stored}"})
    event = Event(turn=1, seed=1, narration=f"You see {stored} by the road.")
    with MemoryStore(tmp_path / "campaign.sqlite") as store:
        store.save_entity(entity, last_seen_turn=1)
        store.save_event(event)
        hits = store.retrieve(Scene(), query, 5).hits
        assert len(hits) == 2 and EntityRecord(entity, 1) in hits and EventRecord(event) in hits


def test_save_turn_is_all_or_nothing(tmp_path: Path) -> None:
    keeper = Entity("keeper", "npc", {"name": "Keeper", "hp": 3})
    hurt = Entity("keeper", "npc", {"name": "Keeper", "hp": 1})
    broken = Entity("bad", "npc", {"name": "Bad", "unstorable": {1, 2}})
    event = Event(turn=2, seed=1, narration="The keeper staggers")
    with MemoryStore(tmp_path / "campaign.sqlite") as store:
        store.save_entity(keeper, last_seen_turn=1)
        with pytest.raises(TypeError):
            store.save_turn(event, [hurt, broken])
        assert store.retrieve(Scene(present=["keeper", "bad"]), "staggers", 5) == RetrievedMemory(
            (EntityRecord(keeper, 1),), ()
        )

        store.save_turn(event, [hurt], tokens=7, cost=0.5)
        result = store.retrieve(Scene(present=["keeper"]), "staggers", 5)
        assert result.scene_entities == (EntityRecord(hurt, 2),)
        assert result.hits == (EventRecord(event, 7, 0.5),)


def test_campaign_rejects_a_stale_turn_and_rolls_back_entities(tmp_path: Path) -> None:
    path = tmp_path / "campaign.sqlite"
    player = Entity("player", "character", {"hp": 10})
    scene = Scene(present=["player"])
    state = GameState(entities={"player": player}, scene=scene)
    with MemoryStore(path) as first, MemoryStore(path) as second:
        first.initialize_campaign("simple_d6", 2, player.id, state)
        first.save_turn(Event(turn=1, seed=1), [])
        with pytest.raises(sqlite3.IntegrityError, match="Campaign turn is out of date"):
            second.save_turn(
                Event(turn=1, seed=2),
                [Entity("player", "character", {"hp": 1})],
            )
        assert list(second.iter_events()) == [Event(turn=1, seed=1)]
        assert second.retrieve(scene, "", 0).scene_entities == (EntityRecord(player, 0),)


def test_iter_events_after_turn_skips_earlier_turns(tmp_path: Path) -> None:
    with MemoryStore(tmp_path / "events.sqlite") as store:
        for turn in (1, 2, 3):
            store.save_event(Event(turn=turn, seed=turn))

        assert [event.turn for event in store.iter_events()] == [1, 2, 3]
        assert [event.turn for event in store.iter_events(after_turn=1)] == [2, 3]
        assert list(store.iter_events(after_turn=3)) == []


def test_usage_totals_of_an_empty_store(tmp_path: Path) -> None:
    with MemoryStore(tmp_path / "campaign.sqlite") as store:
        assert store.usage_totals() == UsageTotals()
