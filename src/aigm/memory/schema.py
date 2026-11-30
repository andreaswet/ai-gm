"""Versioned SQLite migrations for campaign memory."""

import sqlite3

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
            cost REAL NOT NULL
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
        *(
            statement
            for table, kind, key, body in (
                ("events", "event", "turn", "narration"),
                ("entities", "entity", "id", "description"),
            )
            for statement in (
                f"""
                CREATE TRIGGER {table}_search_insert AFTER INSERT ON {table} BEGIN
                    INSERT INTO memory_search VALUES ('{kind}', NEW.{key}, NEW.{body});
                END
                """,
                f"""
                CREATE TRIGGER {table}_search_update AFTER UPDATE OF {key}, {body} ON {table}
                WHEN OLD.{key} IS NOT NEW.{key} OR OLD.{body} IS NOT NEW.{body} BEGIN
                    DELETE FROM memory_search WHERE kind = '{kind}' AND source_id = OLD.{key};
                    INSERT INTO memory_search VALUES ('{kind}', NEW.{key}, NEW.{body});
                END
                """,
                f"""
                CREATE TRIGGER {table}_search_delete AFTER DELETE ON {table} BEGIN
                    DELETE FROM memory_search WHERE kind = '{kind}' AND source_id = OLD.{key};
                END
                """,
            )
        ),
    ),
    ("ALTER TABLE events ADD COLUMN rolls TEXT NOT NULL DEFAULT '[]'",),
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
