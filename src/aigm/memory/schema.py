"""The SQLite schema for campaign memory.

There is one current schema. A file made under another schema version is
refused (D-034), except versions 8 and 9, which are upgraded in place (issue #12, D-409).
Bump :data:`SCHEMA_VERSION` whenever the schema changes.
"""

import sqlite3

SCHEMA_VERSION = 10
"""Versions 1–6 were the upgrade steps used before D-034. 8 adds ``rules_pack``.
9 keys search rows by rowid. 10 adds ``events.heroes``."""


class OldCampaignError(ValueError):
    """The save file was made by another version of aigm and can't be opened."""

    def __init__(self) -> None:
        super().__init__(
            "This campaign was saved by an older version of aigm and can't be opened. "
            "Delete it and start a new campaign."
        )


class NewerCampaignError(OldCampaignError):
    """The campaign file was made under a newer schema version, so it must be kept (D-398)."""

    def __init__(self) -> None:
        ValueError.__init__(
            self,
            "This campaign was saved by a newer version of aigm and can't be opened in this one. "
            "Keep it: it is unharmed, and the newer version can still open it.",
        )


# Each search row's rowid is found from its source row, so the triggers that
# update or delete it look it up by rowid instead of scanning the index.
# Events use their turn. Entities use the negated rowid of their row, which
# stays put as long as the entities table is never VACUUMed or rebuilt.
_SEARCH_SOURCES = {
    "events": ("event", "turn", "{row}.turn", ("narration",)),
    "entities": ("entity", "id", "-{row}.rowid", ("name", "label", "description")),
}


def _search_body(row: str, columns: tuple[str, ...]) -> str:
    return " || ' ' || ".join(f"{row}.{column}" for column in columns)


def _search_triggers(table: str) -> tuple[str, ...]:
    # Identifiers come from the fixed schema below.
    kind, key, rowid, columns = _SEARCH_SOURCES[table]
    old_rowid, new_rowid = rowid.format(row="OLD"), rowid.format(row="NEW")
    old_body, new_body = _search_body("OLD", columns), _search_body("NEW", columns)
    insert = (
        f"INSERT INTO memory_search (rowid, kind, source_id, body) "
        f"VALUES ({new_rowid}, '{kind}', NEW.{key}, {new_body});"
    )
    delete = f"DELETE FROM memory_search WHERE rowid = {old_rowid};"
    watched_columns = ", ".join((key, *columns))
    return (
        f"CREATE TRIGGER {table}_search_insert AFTER INSERT ON {table} BEGIN {insert} END",
        f"""
        CREATE TRIGGER {table}_search_update AFTER UPDATE OF {watched_columns} ON {table}
        WHEN OLD.{key} IS NOT NEW.{key} OR ({old_body}) IS NOT ({new_body})
        BEGIN {delete} {insert} END
        """,
        f"CREATE TRIGGER {table}_search_delete AFTER DELETE ON {table} BEGIN {delete} END",
    )


# The Porter stemmer lets a search for "goblins" find "goblin" (D-033).
_SEARCH = (
    """
    CREATE VIRTUAL TABLE memory_search USING fts5(
        kind UNINDEXED, source_id UNINDEXED, body, tokenize = 'porter unicode61'
    )
    """,
    *_search_triggers("events"),
    *_search_triggers("entities"),
    *(
        f"INSERT INTO memory_search (rowid, kind, source_id, body) "
        f"SELECT {rowid.format(row=table)}, '{kind}', {key}, {_search_body(table, columns)} "
        f"FROM {table}"
        for table, (kind, key, rowid, columns) in _SEARCH_SOURCES.items()
    ),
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
    # display only and may be NULL. heroes is NULL when the sender could act for everyone.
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
        narrator_input TEXT,
        heroes TEXT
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
    *_SEARCH,
    """
    CREATE TRIGGER campaign_event_append BEFORE INSERT ON events
    WHEN EXISTS (SELECT 1 FROM campaign)
        AND NEW.turn != COALESCE((SELECT MAX(turn) FROM events), 0) + 1
    BEGIN
        SELECT RAISE(ABORT, 'Campaign turn is out of date. Reopen the campaign.');
    END
    """,
)


_UPGRADABLE_VERSIONS = (8, 9)
"""Version 8 found search rows by a full index scan; its index is rebuilt (issue #12).
Version 9 didn't store which heroes a turn's sender could act for (D-409)."""


def _upgrade_search(connection: sqlite3.Connection) -> None:
    for table in _SEARCH_SOURCES:
        for event in ("insert", "update", "delete"):
            connection.execute(f"DROP TRIGGER {table}_search_{event}")
    connection.execute("DROP TABLE memory_search")
    for statement in _SEARCH:
        connection.execute(statement)


def check_version(connection: sqlite3.Connection) -> None:
    """Refuse a file made under another schema version. A new, empty file passes."""
    version = connection.execute("PRAGMA user_version").fetchone()[0]
    if version > SCHEMA_VERSION:
        raise NewerCampaignError
    if version not in (0, *_UPGRADABLE_VERSIONS, SCHEMA_VERSION):
        raise OldCampaignError


def create_schema(connection: sqlite3.Connection) -> None:
    """Create the schema in a new file or upgrade an older one; a current file is left alone."""
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        check_version(connection)
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version == SCHEMA_VERSION:
            return
        if version in _UPGRADABLE_VERSIONS:
            if version == 8:
                _upgrade_search(connection)
            connection.execute("ALTER TABLE events ADD COLUMN heroes TEXT")
        else:
            for statement in _SCHEMA:
                connection.execute(statement)
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
