"""SQLite storage and retrieval for a single campaign."""

import json
import re
import sqlite3
from pathlib import Path
from types import TracebackType
from typing import Self

from aigm.memory.records import EntityRecord, EventRecord, RetrievedMemory, Scene, ThreadRecord
from aigm.memory.schema import migrate


class MemoryStore:
    """Open a campaign database. Use as a context manager to close it automatically."""

    def __init__(self, path: str | Path) -> None:
        self._connection = sqlite3.connect(path, autocommit=sqlite3.LEGACY_TRANSACTION_CONTROL)
        self._connection.row_factory = sqlite3.Row
        try:
            migrate(self._connection)
        except BaseException:
            self._connection.close()
            raise

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def close(self) -> None:
        self._connection.close()

    def save_event(self, event: EventRecord) -> None:
        """Write or update the event for a turn."""
        with self._connection:
            self._connection.execute(
                """
                INSERT INTO events
                    (turn, player_input, action, resolution, narration, seed, tokens, cost)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(turn) DO UPDATE SET
                    player_input = excluded.player_input,
                    action = excluded.action,
                    resolution = excluded.resolution,
                    narration = excluded.narration,
                    seed = excluded.seed,
                    tokens = excluded.tokens,
                    cost = excluded.cost
                """,
                (
                    event.turn,
                    event.player_input,
                    json.dumps(event.action),
                    json.dumps(event.resolution),
                    event.narration,
                    event.seed,
                    event.tokens,
                    event.cost,
                ),
            )

    def save_entity(self, entity: EntityRecord) -> None:
        with self._connection:
            self._connection.execute(
                """
                INSERT INTO entities (id, kind, name, description, attributes, last_seen_turn)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    kind = excluded.kind,
                    name = excluded.name,
                    description = excluded.description,
                    attributes = excluded.attributes,
                    last_seen_turn = excluded.last_seen_turn
                """,
                (
                    entity.id,
                    entity.kind,
                    entity.name,
                    entity.description,
                    json.dumps(entity.attributes),
                    entity.last_seen_turn,
                ),
            )

    def save_thread(self, thread: ThreadRecord) -> None:
        with self._connection:
            self._connection.execute(
                """
                INSERT INTO threads (id, description, status)
                VALUES (?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    description = excluded.description,
                    status = excluded.status
                """,
                (thread.id, thread.description, thread.status),
            )

    def retrieve(self, scene: Scene, query: str, k: int) -> RetrievedMemory:
        """Return present entities, up to k ranked matches, and all open threads.

        Query terms are matched literally. A record can also appear as both a
        present entity and a search hit.
        """
        if k < 0:
            raise ValueError("k must be non-negative")
        terms = dict.fromkeys(re.findall(r"[^\W_]+", query))
        match = " OR ".join(f'"{term}"' for term in terms)

        with self._connection:
            self._connection.execute("BEGIN")
            scene_entities = []
            for entity_id in sorted(set(scene.entity_ids)):
                row = self._connection.execute(
                    "SELECT * FROM entities WHERE id = ?", (entity_id,)
                ).fetchone()
                if row is not None:
                    scene_entities.append(_read_entity(row))

            hits = self._search(match, k) if match and k else ()
            threads = self._connection.execute(
                "SELECT id, description, status FROM threads WHERE status = 'open' ORDER BY id"
            )
            return RetrievedMemory(
                scene_entities=tuple(scene_entities),
                hits=hits,
                open_threads=tuple(ThreadRecord(**row) for row in threads),
            )

    def _search(self, match: str, k: int) -> tuple[EventRecord | EntityRecord, ...]:
        matches = self._connection.execute(
            """
            SELECT kind, source_id FROM memory_search
            WHERE memory_search MATCH ?
            ORDER BY rank, kind, source_id LIMIT ?
            """,
            (match, k),
        )
        hits: list[EventRecord | EntityRecord] = []
        for kind, source_id in matches:
            if kind == "event":
                row = self._connection.execute(
                    "SELECT * FROM events WHERE turn = ?", (source_id,)
                ).fetchone()
                values = dict(row)
                values["action"] = json.loads(values["action"])
                values["resolution"] = json.loads(values["resolution"])
                hits.append(EventRecord(**values))
            else:
                row = self._connection.execute(
                    "SELECT * FROM entities WHERE id = ?", (source_id,)
                ).fetchone()
                hits.append(_read_entity(row))
        return tuple(hits)


def _read_entity(row: sqlite3.Row) -> EntityRecord:
    values = dict(row)
    values["attributes"] = json.loads(values["attributes"])
    return EntityRecord(**values)
