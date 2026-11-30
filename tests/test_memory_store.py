import sqlite3
from dataclasses import dataclass, replace
from pathlib import Path

import pytest

from aigm.memory import EntityRecord, EventRecord, MemoryStore, ThreadRecord


@dataclass(frozen=True)
class Scene:
    entity_ids: tuple[str, ...] = ()


def test_retrieve_persisted_campaign_memory(tmp_path: Path) -> None:
    path = tmp_path / "campaign.sqlite"
    present = EntityRecord("keeper", "npc", "Keeper", "Guards the gate.", {"awake": True}, 3)
    distant = EntityRecord("crypt", "place", "Crypt", "Moonstone vault.", {}, 1)
    event = EventRecord(
        3,
        "Open the gate",
        {"kind": "open"},
        {"success": True},
        "Moonstone moonstone.",
        seed=123,
        tokens=40,
        cost=0.001,
    )
    hook = ThreadRecord("debt", "The keeper is owed a favor.")
    with MemoryStore(path) as store:
        store.save_entity(present)
        store.save_entity(distant)
        store.save_event(event)
        store.save_thread(hook)
        store.save_thread(ThreadRecord("gate", "Open the gate."))
        store.save_thread(ThreadRecord("gate", "The gate is open.", status="closed"))

    with MemoryStore(path) as store:
        scene = Scene(("keeper", "missing", "keeper"))
        result = store.retrieve(scene, "moonstone", 2)
        assert result.scene_entities == (present,)
        assert result.hits == (event, distant)
        assert result.open_threads == (hook,)
        assert store.retrieve(scene, "moonstone", 1).hits == (event,)
        assert store.retrieve(scene, "moonstone", 0).hits == ()
        with pytest.raises(ValueError, match="non-negative"):
            store.retrieve(scene, "moonstone", -1)


def test_search_tracks_edits_and_treats_query_as_text(tmp_path: Path) -> None:
    entity = EntityRecord("archive", "place", "Archive", "Hidden map", {}, 1)
    event = EventRecord(1, "Find the archive", None, None, "Ancient scroll", seed=42)
    with MemoryStore(tmp_path / "campaign.sqlite") as store:
        store.save_entity(entity)
        store.save_event(event)
        updated_entity = replace(entity, description="Silver map")
        updated_event = replace(event, narration="Silver key")
        store.save_entity(updated_entity)
        store.save_event(updated_event)
        assert store.retrieve(Scene(), "hidden ancient", 10).hits == ()
        assert store.retrieve(Scene(), 'body:("silver" - *)', 10).hits == (
            updated_entity,
            updated_event,
        )
        assert store.retrieve(Scene(), '"(*)"', 10).hits == ()


def test_schema_is_versioned_and_rejects_future_versions(tmp_path: Path) -> None:
    path = tmp_path / "campaign.sqlite"
    with MemoryStore(path) as store:
        assert store.retrieve(Scene(), "", 5).hits == ()

    connection = sqlite3.connect(path)
    try:
        assert connection.execute("PRAGMA user_version").fetchone() == (1,)
        connection.execute("PRAGMA user_version = 999")
    finally:
        connection.close()
    with pytest.raises(ValueError, match="Unsupported campaign memory schema version: 999"):
        MemoryStore(path)
