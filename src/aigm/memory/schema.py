"""The SQLite schema for campaign memory.

There is one current schema, no upgrade steps. A file made under another
schema version is refused (D-034). Bump :data:`SCHEMA_VERSION` whenever the
schema changes.
"""

import sqlite3

SCHEMA_VERSION = 8
"""Versions 1–6 were the upgrade steps used before D-034. 8 adds ``rules_pack``."""


class OldCampaignError(ValueError):
    """The save file was made by another version of aigm and can't be opened."""

    def __init__(self) -> None:
        super().__init__(
            "This campaign was saved by an older version of aigm and can't be opened. "
            "Delete it and start a new campaign."
        )


def _search_triggers(table: str, kind: str, key: str, *columns: str) -> tuple[str, ...]:
    # Identifiers come from the fixed schema below.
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


_SCHEMA = (
    """
    CREATE TABLE campaign (
        id INTEGER PRIMARY KEY CHECK (id = 1),
        ruleset TEXT NOT NULL,
        seed TEXT NOT NULL,
        player_id TEXT NOT NULL,
        initial_state TEXT NOT NULL,
        setting_id TEXT,
        rules_pack TEXT
    )
    """,
    # Replay data is JSON: the action, resolution, rolls, every model call's output
    # and the applied extractor deltas. narrator_input (JSON NarratorInput) is for
    # display only and may be NULL.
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
        rolls TEXT NOT NULL,
        llm_calls TEXT NOT NULL,
        extracted TEXT NOT NULL,
        narrator_input TEXT
    )
    """,
    """
    CREATE TABLE entities (
        id TEXT PRIMARY KEY NOT NULL,
        kind TEXT NOT NULL,
        name TEXT NOT NULL,
        label TEXT NOT NULL,
        description TEXT NOT NULL,
        attributes TEXT NOT NULL,
        last_seen_turn INTEGER NOT NULL
    )
    """,
    # The Porter stemmer lets a search for "goblins" find "goblin" (D-033).
    """
    CREATE VIRTUAL TABLE memory_search USING fts5(
        kind UNINDEXED, source_id UNINDEXED, body, tokenize = 'porter unicode61'
    )
    """,
    *_search_triggers("events", "event", "turn", "narration"),
    *_search_triggers("entities", "entity", "id", "name", "label", "description"),
    """
    CREATE TRIGGER campaign_event_append BEFORE INSERT ON events
    WHEN EXISTS (SELECT 1 FROM campaign)
        AND NEW.turn != COALESCE((SELECT MAX(turn) FROM events), 0) + 1
    BEGIN
        SELECT RAISE(ABORT, 'Campaign turn is out of date. Reopen the campaign.');
    END
    """,
)


def check_version(connection: sqlite3.Connection) -> None:
    """Refuse a file made under another schema version. A new, empty file passes."""
    version = connection.execute("PRAGMA user_version").fetchone()[0]
    if version not in (0, SCHEMA_VERSION):
        raise OldCampaignError


def create_schema(connection: sqlite3.Connection) -> None:
    """Create the schema in a new file; a file that already has it is left alone."""
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        check_version(connection)
        if connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION:
            return
        for statement in _SCHEMA:
            connection.execute(statement)
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
