"""Versioned SQLite migrations for campaign memory."""

import sqlite3


def _search_triggers(table: str, kind: str, key: str, *columns: str) -> tuple[str, ...]:
    # Identifiers come from the fixed migration definitions below.
    watched_columns = ", ".join((key, *columns))
    old_body = " || ' ' || ".join(f"OLD.{column}" for column in columns)
    new_body = " || ' ' || ".join(f"NEW.{column}" for column in columns)
    return (
        f"""
        CREATE TRIGGER {table}_search_insert AFTER INSERT ON {table} BEGIN
            INSERT INTO memory_search VALUES ('{kind}', NEW.{key}, {new_body});
        END
        """,
        f"""
        CREATE TRIGGER {table}_search_update AFTER UPDATE OF {watched_columns} ON {table}
        WHEN OLD.{key} IS NOT NEW.{key} OR ({old_body}) IS NOT ({new_body}) BEGIN
            DELETE FROM memory_search WHERE kind = '{kind}' AND source_id = OLD.{key};
            INSERT INTO memory_search VALUES ('{kind}', NEW.{key}, {new_body});
        END
        """,
        f"""
        CREATE TRIGGER {table}_search_delete AFTER DELETE ON {table} BEGIN
            DELETE FROM memory_search WHERE kind = '{kind}' AND source_id = OLD.{key};
        END
        """,
    )


# Each entry upgrades the database from its index to index + 1.
_MIGRATIONS = (
    (
        """
        CREATE TABLE events (
            turn INTEGER PRIMARY KEY,
            player_input TEXT NOT NULL,
            action TEXT NOT NULL,
            resolution TEXT NOT NULL,
            narration TEXT NOT NULL,
            seed INTEGER NOT NULL,
            tokens INTEGER NOT NULL,
            cost REAL NOT NULL,
            rolls TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE entities (
            id TEXT PRIMARY KEY NOT NULL,
            kind TEXT NOT NULL,
            name TEXT NOT NULL,
            description TEXT NOT NULL,
            attributes TEXT NOT NULL,
            last_seen_turn INTEGER NOT NULL
        )
        """,
        """
        CREATE TABLE threads (
            id TEXT PRIMARY KEY NOT NULL,
            description TEXT NOT NULL,
            status TEXT NOT NULL
        )
        """,
        """
        CREATE VIRTUAL TABLE memory_search USING fts5(
            kind UNINDEXED, source_id UNINDEXED, body
        )
        """,
        *_search_triggers("events", "event", "turn", "narration"),
        *_search_triggers("entities", "entity", "id", "name", "description"),
    ),
    (
        # Replay data: LLM outputs and applied extractor deltas (JSON lists).
        "ALTER TABLE events ADD COLUMN llm_calls TEXT NOT NULL DEFAULT '[]'",
        "ALTER TABLE events ADD COLUMN extracted TEXT NOT NULL DEFAULT '[]'",
    ),
    (
        """
        CREATE TABLE campaign (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            ruleset TEXT NOT NULL,
            seed TEXT NOT NULL,
            player_id TEXT NOT NULL,
            initial_state TEXT NOT NULL
        )
        """,
        """
        CREATE TRIGGER campaign_event_append BEFORE INSERT ON events
        WHEN EXISTS (SELECT 1 FROM campaign)
            AND NEW.turn != COALESCE((SELECT MAX(turn) FROM events), 0) + 1
        BEGIN
            SELECT RAISE(ABORT, 'Campaign turn is out of date. Reopen the campaign.');
        END
        """,
    ),
    (
        # What the narrator was sent (JSON NarratorInput). NULL for older turns.
        "ALTER TABLE events ADD COLUMN narrator_input TEXT",
    ),
    (
        # Entity labels ("the smith") are searchable like names (D-025).
        "ALTER TABLE entities ADD COLUMN label TEXT NOT NULL DEFAULT ''",
        """
        UPDATE entities SET label = json_extract(attributes, '$.label')
        WHERE json_type(attributes, '$.label') = 'text'
        """,
        "DROP TRIGGER entities_search_insert",
        "DROP TRIGGER entities_search_update",
        "DROP TRIGGER entities_search_delete",
        *_search_triggers("entities", "entity", "id", "name", "label", "description"),
        "DELETE FROM memory_search WHERE kind = 'entity'",
        """
        INSERT INTO memory_search
        SELECT 'entity', id, name || ' ' || label || ' ' || description FROM entities
        """,
    ),
    ("ALTER TABLE campaign ADD COLUMN setting_id TEXT",),
)


def migrate(connection: sqlite3.Connection) -> None:
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if not 0 <= version <= len(_MIGRATIONS):
            raise ValueError(f"Unsupported campaign memory schema version: {version}")
        for next_version, statements in enumerate(_MIGRATIONS[version:], start=version + 1):
            for statement in statements:
                connection.execute(statement)
            connection.execute(f"PRAGMA user_version = {next_version}")
