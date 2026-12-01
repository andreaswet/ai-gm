import sqlite3
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from aigm.core import Entity, Event, GameState, LLMCall, NarratorInput, Scene
from aigm.dice import Dice
from aigm.memory import (
    EntityRecord,
    EventRecord,
    MemoryStore,
    RetrievedMemory,
    ThreadRecord,
    UsageTotals,
)
from aigm.memory.schema import _MIGRATIONS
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
    hook = ThreadRecord("debt", "The keeper is owed a favor.")
    with MemoryStore(path) as store:
        store.save_entity(present, last_seen_turn=3)
        store.save_entity(location, last_seen_turn=3)
        store.save_entity(distant, last_seen_turn=1)
        store.save_event(event, tokens=40, cost=0.001)
        store.save_thread(hook)
        store.save_thread(ThreadRecord("gate", "Open the gate."))
        store.save_thread(ThreadRecord("gate", "The gate is open.", status="closed"))

    with MemoryStore(path) as store:
        scene = Scene(location="gate", present=["keeper", "missing", "keeper"])
        result = store.retrieve(scene, "moonstone", 2)
        assert result.scene_entities == (EntityRecord(location, 3), EntityRecord(present, 3))
        assert result.hits == (EventRecord(event, 40, 0.001), EntityRecord(distant, 1))
        assert result.open_threads == (hook,)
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


def test_schema_is_at_latest_version(tmp_path: Path) -> None:
    path = tmp_path / "campaign.sqlite"
    with MemoryStore(path), closing(sqlite3.connect(path)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone() == (len(_MIGRATIONS),)


def test_version_one_database_upgrades_and_keeps_events(tmp_path: Path) -> None:
    path = tmp_path / "campaign.sqlite"
    old = Event(turn=1, seed=7, player_input="Look", narration="Dust motes")
    with closing(sqlite3.connect(path)) as connection:
        with connection:
            for statement in _MIGRATIONS[0]:
                connection.execute(statement)
            connection.execute("PRAGMA user_version = 1")
            connection.execute(
                "INSERT INTO events VALUES (1, 'Look', 'null', 'null', 'Dust motes', 7, 0, 0, '[]')"
            )
    with MemoryStore(path) as store:
        assert store.retrieve(Scene(), "dust", 1).hits == (EventRecord(old),)
        replayable = replace(
            old,
            llm_calls=[LLMCall("narrator", "Dust motes", 5, 2, 0.01)],
            extracted=[StateDelta("create", "mote", "", {"name": "Mote"})],
        )
        store.save_event(replayable)
        assert store.retrieve(Scene(), "dust", 1).hits == (EventRecord(replayable),)


def test_schema_rejects_future_versions(tmp_path: Path) -> None:
    path = tmp_path / "campaign.sqlite"
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("PRAGMA user_version = 999")
    with pytest.raises(ValueError, match="Unsupported campaign memory schema version: 999"):
        MemoryStore(path)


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
            (EntityRecord(keeper, 1),), (), ()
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


def test_version_three_database_upgrades_without_narrator_input(tmp_path: Path) -> None:
    path = tmp_path / "campaign.sqlite"
    with closing(sqlite3.connect(path)) as connection:
        with connection:
            for statements in _MIGRATIONS[:3]:
                for statement in statements:
                    connection.execute(statement)
            connection.execute("PRAGMA user_version = 3")
            connection.execute(
                "INSERT INTO events (turn, player_input, action, resolution, narration,"
                " seed, tokens, cost, rolls)"
                " VALUES (1, 'Look', 'null', 'null', 'Dust', 7, 30, 0.25, '[]')"
            )
    with MemoryStore(path) as store:
        assert store.narrator_input(1) is None
        assert store.usage_totals() == UsageTotals(turns=1, tokens=30, cost=0.25)
        seen = NarratorInput({"scene": 4}, location="gate", present=("keeper",))
        store.save_turn(Event(turn=2, seed=1), [], tokens=10, cost=0.5, narrator_input=seen)
        assert store.narrator_input(2) == seen
        assert store.narrator_input(3) is None
        assert store.usage_totals() == UsageTotals(turns=2, tokens=40, cost=0.75)


def test_usage_totals_of_an_empty_store(tmp_path: Path) -> None:
    with MemoryStore(tmp_path / "campaign.sqlite") as store:
        assert store.usage_totals() == UsageTotals()
