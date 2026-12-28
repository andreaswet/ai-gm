"""The search index finds the row to change by rowid, not by scanning (issue #12)."""

import sqlite3
from contextlib import closing
from pathlib import Path

from aigm.core import Entity, Event, Scene
from aigm.memory import EntityRecord, EventRecord, MemoryStore
from aigm.memory.schema import SCHEMA_VERSION


def _fill(path: Path, count: int) -> None:
    with MemoryStore(path) as store:
        for turn in range(1, count + 1):
            store.save_event(Event(turn=turn, seed=turn, narration=f"A goblin scouts, day {turn}."))
            store.save_entity(
                Entity(f"npc{turn}", "npc", {"name": f"Scout {turn}"}), last_seen_turn=1
            )


def _vm_steps_to_change_one_row(path: Path) -> int:
    with closing(sqlite3.connect(path)) as connection:
        steps = 0

        def count() -> int:
            nonlocal steps
            steps += 1
            return 0

        connection.set_progress_handler(count, 1)
        connection.execute("UPDATE events SET narration = 'Rain.' WHERE turn = 1")
        connection.execute("UPDATE entities SET description = 'Rain.' WHERE id = 'npc1'")
        connection.execute("DELETE FROM events WHERE turn = 2")
        connection.execute("DELETE FROM entities WHERE id = 'npc2'")
        connection.rollback()
        return steps


def test_changing_a_row_does_not_scan_the_index(tmp_path: Path) -> None:
    _fill(small := tmp_path / "small.sqlite", 10)
    _fill(large := tmp_path / "large.sqlite", 300)
    # A full scan grows with the campaign; a rowid lookup costs the same.
    assert _vm_steps_to_change_one_row(large) == _vm_steps_to_change_one_row(small)


def test_updates_and_deletes_keep_ranked_search_right(tmp_path: Path) -> None:
    path = tmp_path / "campaign.sqlite"
    first = Event(turn=1, seed=1, narration="A goblin steals bread.")
    second = Event(turn=2, seed=2, narration="Goblin goblin goblin at the gate.")
    scout = Entity("scout", "npc", {"name": "Scout", "description": "Hunts the goblin."})
    with MemoryStore(path) as store:
        store.save_event(first)
        store.save_event(second)
        store.save_entity(scout, last_seen_turn=1)
        assert store.retrieve(Scene(), "goblin", 5).hits[0] == EventRecord(second)

        moved = Entity("scout", "npc", {"name": "Scout", "description": "Sleeps by the fire."})
        store.save_entity(moved, last_seen_turn=2)
        assert store.retrieve(Scene(), "goblin", 5).hits == (
            EventRecord(second),
            EventRecord(first),
        )
        assert store.retrieve(Scene(), "fire", 5).hits == (EntityRecord(moved, 2),)

        store.undo_turn(2, (), ())
        assert store.retrieve(Scene(), "goblin", 5).hits == (EventRecord(first),)

    with closing(sqlite3.connect(path)) as connection:
        connection.execute("DELETE FROM entities WHERE id = 'scout'")
        rows = connection.execute("SELECT rowid, kind, source_id FROM memory_search").fetchall()
        assert rows == [(1, "event", 1)]


def test_a_version_8_file_gets_its_search_index_rebuilt(tmp_path: Path) -> None:
    path = tmp_path / "campaign.sqlite"
    event = Event(turn=1, seed=1, narration="The goblin flees.")
    scout = Entity("scout", "npc", {"name": "Scout", "description": "Chases goblins."})
    with MemoryStore(path) as store:
        store.save_event(event)
        store.save_entity(scout, last_seen_turn=1)
    with closing(sqlite3.connect(path)) as connection, connection:
        # Version 8 stored rows under rowids the triggers can't find.
        connection.execute("DELETE FROM memory_search")
        connection.execute(
            "INSERT INTO memory_search (rowid, kind, source_id, body) VALUES "
            "(7, 'event', 1, 'The goblin flees.'), (8, 'entity', 'scout', 'Scout  Chases goblins.')"
        )
        connection.execute("ALTER TABLE events DROP COLUMN heroes")
        connection.execute("PRAGMA user_version = 8")

    with MemoryStore(path) as store:
        hits = store.retrieve(Scene(), "goblin", 5).hits
        assert len(hits) == 2 and EventRecord(event) in hits and EntityRecord(scout, 1) in hits
        store.undo_turn(1, (), ())
    with closing(sqlite3.connect(path)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone() == (SCHEMA_VERSION,)
        assert connection.execute("SELECT rowid, kind FROM memory_search").fetchall() == [
            (-1, "entity")
        ]
