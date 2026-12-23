"""SQLite storage and retrieval for a single campaign."""

import copy
import json
import re
import sqlite3
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path
from types import TracebackType
from typing import Any, Self

from aigm.core import SCENE_TARGET, Entity, Event, GameState, NarratorInput, Scene
from aigm.memory.records import EntityRecord, EventRecord, RetrievedMemory, UsageTotals
from aigm.memory.schema import check_version, create_schema

# Words too common to say what a turn is about. Every turn's narration has them, so a
# query that keeps them finds every old turn, and a quiet turn fills its search slots
# with noise the narrator pays to read.
_COMMON_WORDS = frozenset(
    """a an and are as at be but by do for from go goes going has have he her him his i
    in into is it its me my of on or our she so that the their them then there they this
    to up was we were what when where who will with you your""".split()
)


class MemoryStore:
    """Open a campaign database. Use as a context manager to close it automatically."""

    def __init__(
        self, path: str | Path, *, require_campaign: bool = False, read_only: bool = False
    ) -> None:
        # Open without creating a file when resuming a campaign; ``read_only`` also never
        # writes, for a quick look at a campaign (issue #452).
        require_campaign = require_campaign or read_only
        mode = "ro" if read_only else "rw"
        database = Path(path).absolute().as_uri() + f"?mode={mode}" if require_campaign else path
        self._connection = sqlite3.connect(
            database, uri=require_campaign, autocommit=sqlite3.LEGACY_TRANSACTION_CONTROL
        )
        self._connection.row_factory = sqlite3.Row
        try:
            if require_campaign:
                check_version(self._connection)
                self._check_campaign()
            if not read_only:
                create_schema(self._connection)
        except BaseException:
            self._connection.close()
            raise

    def _check_campaign(self) -> None:
        # Validate before creating the schema can write to a file supplied by the player.
        table = self._connection.execute(
            "SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'campaign'"
        ).fetchone()
        if (
            table is None
            or self._connection.execute("SELECT 1 FROM campaign WHERE id = 1").fetchone() is None
        ):
            raise ValueError("File does not contain an initialized aigm campaign")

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

    def initialize_campaign(
        self,
        ruleset: str,
        seed: int,
        player_id: str,
        state: GameState,
        *,
        setting_id: str | None = None,
        rules_pack: str | None = None,
    ) -> None:
        """Save the starting state and index its entities in one transaction."""
        with self._connection:
            self._connection.execute(
                "INSERT INTO campaign "
                "(id, ruleset, seed, player_id, initial_state, setting_id, rules_pack) "
                "VALUES (1, ?, ?, ?, ?, ?, ?)",
                (
                    ruleset,
                    str(seed),
                    player_id,
                    json.dumps(state.to_json()),
                    setting_id,
                    rules_pack,
                ),
            )
            for entity in state.entities.values():
                self._write_entity(entity, state.turn)

    def replace_initial_state(self, state: GameState) -> None:
        """The starting state after character creation (issue #223): only before turn 1."""
        with self._connection:
            if self._connection.execute("SELECT 1 FROM events LIMIT 1").fetchone():
                raise ValueError("The campaign has already started.")
            self._connection.execute(
                "UPDATE campaign SET initial_state = ? WHERE id = 1",
                (json.dumps(state.to_json()),),
            )
            for entity in state.entities.values():
                self._write_entity(entity, state.turn)

    def entity_ids(self) -> dict[str, bool]:
        """The IDs of every record the campaign has written, including removed ones, each
        with whether it is a place beyond the setting's map (D-141)."""
        rows = self._connection.execute("SELECT id, attributes FROM entities")
        return {row[0]: json.loads(row[1]).get("beyond") is True for row in rows}

    def add_to_initial_state(self, entities: Sequence[Entity]) -> None:
        """Add new records to the starting state and index them, in one transaction:
        pack places that joined the setting after the campaign began (D-141)."""
        with self._connection:
            row = self._connection.execute(
                "SELECT initial_state FROM campaign WHERE id = 1"
            ).fetchone()
            state = GameState.from_json(json.loads(row["initial_state"]))
            for entity in entities:
                state.add(copy.deepcopy(entity))
                self._write_entity(entity, 0)
            self._connection.execute(
                "UPDATE campaign SET initial_state = ? WHERE id = 1",
                (json.dumps(state.to_json()),),
            )

    def successor_draft(self) -> dict[str, Any] | None:
        """The new player character being made after the party fell (issue #406), if any.
        Not game state: it joins the story as one recorded turn when finished."""
        self._successor_table()
        row = self._connection.execute("SELECT record FROM successor WHERE id = 1").fetchone()
        return None if row is None else json.loads(row["record"])

    def set_successor_draft(self, record: dict[str, Any] | None) -> None:
        with self._connection:
            self._successor_table()
            self._connection.execute("DELETE FROM successor")
            if record is not None:
                self._connection.execute(
                    "INSERT INTO successor (id, record) VALUES (1, ?)", (json.dumps(record),)
                )

    def _successor_table(self) -> None:
        # Made on first use, so files from before issue #406 still open (D-034).
        self._connection.execute(
            "CREATE TABLE IF NOT EXISTS successor "
            "(id INTEGER PRIMARY KEY CHECK (id = 1), record TEXT NOT NULL)"
        )

    def pinned_job(self) -> str | None:
        """The job the player pinned in the Jobs drawer (issue #585), if any. Not game state:
        nothing in a turn reads it, so replay and undo leave it alone (D-172)."""
        self._pin_table()
        row = self._connection.execute("SELECT job FROM pinned_job WHERE id = 1").fetchone()
        return None if row is None else row["job"]

    def set_pinned_job(self, job: str | None) -> None:
        with self._connection:
            self._pin_table()
            self._connection.execute("DELETE FROM pinned_job")
            if job is not None:
                self._connection.execute("INSERT INTO pinned_job (id, job) VALUES (1, ?)", (job,))

    def _pin_table(self) -> None:
        # Made on first use, like the successor table, so older files still open (D-034).
        self._connection.execute(
            "CREATE TABLE IF NOT EXISTS pinned_job "
            "(id INTEGER PRIMARY KEY CHECK (id = 1), job TEXT NOT NULL)"
        )

    def load_campaign(self) -> tuple[str, int, str, GameState]:
        row = self._connection.execute("SELECT * FROM campaign WHERE id = 1").fetchone()
        if row is None:
            raise ValueError("File does not contain an initialized aigm campaign")
        return (
            row["ruleset"],
            int(row["seed"]),
            row["player_id"],
            GameState.from_json(json.loads(row["initial_state"])),
        )

    def campaign_setting_id(self) -> str | None:
        row = self._connection.execute("SELECT setting_id FROM campaign WHERE id = 1").fetchone()
        return row["setting_id"] if row is not None else None

    def campaign_rules_pack(self) -> str | None:
        """The rules data pack the campaign was created with (D-024), if any."""
        row = self._connection.execute("SELECT rules_pack FROM campaign WHERE id = 1").fetchone()
        return row["rules_pack"] if row is not None else None

    def iter_events(self, after_turn: int = 0) -> Iterator[Event]:
        """Read recorded turns after ``after_turn`` in order, from a single database snapshot.
        Below 0, what was travelled before the first turn comes first (:meth:`opening`)."""
        if after_turn < 0 and (opening := self.opening()) is not None:
            yield opening
        rows = self._connection.execute(
            "SELECT * FROM events WHERE turn > ? ORDER BY turn", (after_turn,)
        )
        for row in rows:
            yield _read_event(row).event

    def opening(self) -> Event | None:
        """What was travelled before the first turn, as the legs of a turn 0 (D-238), if any."""
        self._opening_table()
        row = self._connection.execute("SELECT record FROM opening WHERE id = 1").fetchone()
        return None if row is None else Event.from_json(json.loads(row["record"]))

    def _opening_table(self) -> None:
        # Made on first use, like the successor table, so older files still open (D-034).
        self._connection.execute(
            "CREATE TABLE IF NOT EXISTS opening "
            "(id INTEGER PRIMARY KEY CHECK (id = 1), record TEXT NOT NULL)"
        )

    def recent_events(self, limit: int, offset: int = 0) -> list[Event]:
        """Up to ``limit`` recorded turns, newest first, skipping the newest ``offset``."""
        if limit < 0 or offset < 0:
            raise ValueError("limit and offset must be non-negative")
        rows = self._connection.execute(
            "SELECT * FROM events ORDER BY turn DESC LIMIT ? OFFSET ?", (limit, offset)
        )
        return [_read_event(row).event for row in rows]

    def save_event(self, event: Event, *, tokens: int = 0, cost: float = 0.0) -> None:
        """Write the event and its usage for a turn.

        Initialized campaigns only accept the next turn. Event updates are
        available in stores without campaign metadata.
        """
        with self._connection:
            self._write_event(event, tokens, cost, None)

    def save_entity(self, entity: Entity, *, last_seen_turn: int) -> None:
        """Store an entity and index its text name, label and description."""
        with self._connection:
            self._write_entity(entity, last_seen_turn)

    def save_turn(
        self,
        event: Event,
        entities: Iterable[Entity],
        *,
        tokens: int = 0,
        cost: float = 0.0,
        narrator_input: NarratorInput | None = None,
    ) -> None:
        """Save a turn's changed entities and its event in one transaction.

        ``narrator_input`` is stored beside the event for display only; it is
        not part of the replay record. If any write fails, none of them is kept.
        """
        with self._connection:
            for entity in entities:
                self._write_entity(entity, event.turn)
            self._write_event(event, tokens, cost, narrator_input)

    def save_legs(self, event: Event, entities: Iterable[Entity]) -> None:
        """Save what was travelled after the latest turn, ``event`` (D-238), and the
        records as they stand after it, in one transaction. Turn 0 is before the first."""
        with self._connection:
            latest = self._connection.execute("SELECT MAX(turn) FROM events").fetchone()[0] or 0
            if latest != event.turn:
                raise ValueError("Campaign turn is out of date. Reopen the campaign.")
            if event.turn == 0:
                self._opening_table()
                self._connection.execute("DELETE FROM opening")
                if event.legs:
                    self._connection.execute(
                        "INSERT INTO opening (id, record) VALUES (1, ?)",
                        (json.dumps(event.to_json()),),
                    )
            else:
                legs = json.dumps([leg.to_json() for leg in event.legs]) if event.legs else None
                self._connection.execute(
                    "UPDATE events SET legs = ? WHERE turn = ?", (legs, event.turn)
                )
            for entity in entities:
                self._write_entity(entity, event.turn)

    def written_on(self, turn: int) -> list[str]:
        """The IDs of the records last written on ``turn``."""
        rows = self._connection.execute(
            "SELECT id FROM entities WHERE last_seen_turn = ? ORDER BY id", (turn,)
        )
        return [row[0] for row in rows]

    def undo_turn(
        self, turn: int, restored: Iterable[tuple[Entity, int]], removed: Iterable[str]
    ) -> None:
        """Delete the latest turn and put back the records it wrote, in one transaction
        (D-085): ``restored`` with the turn each was last changed, and ``removed`` gone."""
        with self._connection:
            latest = self._connection.execute("SELECT MAX(turn) FROM events").fetchone()[0]
            if latest != turn:
                raise ValueError("Campaign turn is out of date. Reopen the campaign.")
            self._connection.execute("DELETE FROM events WHERE turn = ?", (turn,))
            for eid in removed:
                self._connection.execute("DELETE FROM entities WHERE id = ?", (eid,))
            for entity, last_seen_turn in restored:
                self._write_entity(entity, last_seen_turn)

    def narrator_input(self, turn: int) -> NarratorInput | None:
        """What the narrator was sent on ``turn``, or None if it wasn't recorded."""
        row = self._connection.execute(
            "SELECT narrator_input FROM events WHERE turn = ?", (turn,)
        ).fetchone()
        if row is None or row["narrator_input"] is None:
            return None
        return NarratorInput.from_json(json.loads(row["narrator_input"]))

    def usage_totals(self) -> UsageTotals:
        """Turn count, tokens and cost summed over every recorded turn."""
        row = self._connection.execute(
            "SELECT COUNT(*), COALESCE(SUM(tokens), 0), COALESCE(SUM(cost), 0.0) FROM events"
        ).fetchone()
        return UsageTotals(turns=row[0], tokens=row[1], cost=row[2])

    def place_now(self) -> str | None:
        """The name of the scene's place after the latest turn, read from the logged scene
        deltas without replaying the campaign (issue #452)."""
        row = self._connection.execute(
            "SELECT json_extract(initial_state, '$.scene.location') FROM campaign WHERE id = 1"
        ).fetchone()
        place = row[0] if row is not None else None
        for row in self._connection.execute(
            "SELECT resolution, extracted FROM events ORDER BY turn DESC"
        ):
            resolution = json.loads(row["resolution"]) or {}
            deltas = [*resolution.get("deltas", []), *json.loads(row["extracted"])]
            moves = [
                d["value"]
                for d in deltas
                if (d.get("target"), d.get("op"), d.get("path"))
                == (SCENE_TARGET, "set", "location")
            ]
            if moves:
                place = moves[-1]
                break
        if not isinstance(place, str):
            return None
        row = self._connection.execute(
            "SELECT name, label FROM entities WHERE id = ?", (place,)
        ).fetchone()
        return (row["name"] or row["label"] or None) if row is not None else None

    def _write_event(
        self, event: Event, tokens: int, cost: float, narrator_input: NarratorInput | None
    ) -> None:
        data = event.to_json()
        seed = event.seed
        # Use bytes outside SQLite's signed integer range to preserve every digit.
        stored_seed = seed if -(2**63) <= seed < 2**63 else str(seed).encode("ascii")
        self._connection.execute(
            """
            INSERT INTO events
                (turn, player_input, action, resolution, narration, seed, tokens, cost, rolls,
                 llm_calls, extracted, narrator_input, refused)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(turn) DO UPDATE SET
                player_input = excluded.player_input,
                action = excluded.action,
                resolution = excluded.resolution,
                narration = excluded.narration,
                seed = excluded.seed,
                tokens = excluded.tokens,
                cost = excluded.cost,
                rolls = excluded.rolls,
                llm_calls = excluded.llm_calls,
                extracted = excluded.extracted,
                narrator_input = excluded.narrator_input,
                refused = excluded.refused
            """,
            (
                event.turn,
                event.player_input,
                json.dumps(data["action"]),
                json.dumps(data["resolution"]),
                event.narration,
                stored_seed,
                tokens,
                cost,
                json.dumps(data["rolls"]),
                json.dumps(data["llm_calls"]),
                json.dumps(data["extracted"]),
                None if narrator_input is None else json.dumps(narrator_input.to_json()),
                json.dumps(event.refused) if event.refused else None,
            ),
        )

    def _write_entity(self, entity: Entity, last_seen_turn: int) -> None:
        name = entity.attrs.get("name")
        label = entity.attrs.get("label")
        description = entity.attrs.get("description")
        self._connection.execute(
            """
            INSERT INTO entities (id, kind, name, label, description, attributes, last_seen_turn)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                kind = excluded.kind,
                name = excluded.name,
                label = excluded.label,
                description = excluded.description,
                attributes = excluded.attributes,
                last_seen_turn = excluded.last_seen_turn
            """,
            (
                entity.id,
                entity.kind,
                name if isinstance(name, str) else "",
                label if isinstance(label, str) else "",
                description if isinstance(description, str) else "",
                json.dumps(entity.attrs),
                last_seen_turn,
            ),
        )

    def retrieve(self, scene: Scene, query: str, k: int) -> RetrievedMemory:
        """Return present entities and up to k ranked matches.

        Query terms match word forms ("goblins" finds "goblin"); common words such as
        "the" or "you" are left out. A present entity is not repeated as a search hit.
        """
        if k < 0:
            raise ValueError("k must be non-negative")
        words = re.findall(r"[^\W_]+", query)
        terms = dict.fromkeys(w for w in words if w.lower() not in _COMMON_WORDS)
        match = " OR ".join(f'"{term}"' for term in terms)

        entity_ids = set(scene.present)
        if scene.location is not None:
            entity_ids.add(scene.location)

        with self._connection:
            self._connection.execute("BEGIN")
            scene_entities = []
            for entity_id in sorted(entity_ids):
                row = self._connection.execute(
                    "SELECT * FROM entities WHERE id = ?", (entity_id,)
                ).fetchone()
                if row is not None:
                    scene_entities.append(_read_entity(row))

            # Records already present don't take a search slot (D-085).
            hits = self._search(match, k, entity_ids) if match and k else ()
            return RetrievedMemory(scene_entities=tuple(scene_entities), hits=hits)

    def _search(self, match: str, k: int, skip: set[str]) -> tuple[EventRecord | EntityRecord, ...]:
        # Equal ranks go to the newer turn (D-085).
        matches = self._connection.execute(
            """
            SELECT kind, source_id FROM memory_search
            WHERE memory_search MATCH ?
            ORDER BY rank, kind, source_id DESC LIMIT ?
            """,
            (match, k + len(skip)),
        )
        hits: list[EventRecord | EntityRecord] = []
        for kind, source_id in matches:
            if len(hits) == k:
                break
            if kind == "entity" and source_id in skip:
                continue
            if kind == "event":
                row = self._connection.execute(
                    "SELECT * FROM events WHERE turn = ?", (source_id,)
                ).fetchone()
                hits.append(_read_event(row))
            else:
                row = self._connection.execute(
                    "SELECT * FROM entities WHERE id = ?", (source_id,)
                ).fetchone()
                hits.append(_read_entity(row))
        return tuple(hits)


def _read_event(row: sqlite3.Row) -> EventRecord:
    data = dict(row)
    for field in ("action", "resolution", "rolls", "llm_calls", "extracted"):
        data[field] = json.loads(data[field])
    for field in ("refused", "legs"):
        data[field] = json.loads(data[field]) if data.get(field) else []
    return EventRecord(Event.from_json(data), tokens=row["tokens"], cost=row["cost"])


def _read_entity(row: sqlite3.Row) -> EntityRecord:
    attrs = json.loads(row["attributes"])
    entity = Entity(id=row["id"], kind=row["kind"], attrs=attrs)
    return EntityRecord(entity, last_seen_turn=row["last_seen_turn"])
