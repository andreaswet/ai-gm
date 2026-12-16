"""Crimes the player did, remembered by the place where they happened (D-083, issue #306).

Each crime is kept on its place's record under ``attrs["crimes"]``, which only code
writes (golden rule 7). A crime has a number, ``what`` was done, the ``victim`` when
saved, ``known_by`` (character IDs or ``common in <place ID>``, as D-070's secrets) and a
``status``: suspected, wanted, owed (a fine still owed to the law, D-143) or settled.
Each has a ``kind`` from :data:`KINDS`, which code maps to a size for the law (D-143).
The extractor reports three lists:

- ``crimes``: the player did something unlawful this turn. ``seen_by`` names the saved
  characters who saw it, or ``nobody``; ``guard`` says a guard was among them. One act
  may be two crimes.
- ``crimes_told``: someone was told about a crime, or it became common talk in a place.
  Told to a guard (``guard``), the crime becomes wanted.
- ``crimes_settled``: a fine paid, a pardon, a sentence served. It leaves the brief.

The narrator sees the wanted and commonly known crimes of the place the player is in (or
inside), and under each present person the crimes they know about (D-070).
"""

from __future__ import annotations

from collections.abc import Collection

from aigm.core import GameState
from aigm.core.names import entity_title
from aigm.ruleset import JSON, StateDelta

CRIMES = "crimes"
COMMON = "common in "
"""Who knows: character IDs or common talk in a place, as for secrets (D-070)."""
STATUSES = ("suspected", "wanted", "owed", "settled")
KINDS = {
    "theft": "minor",
    "damage": "minor",
    "other": "minor",
    "fraud": "serious",
    "bribery": "serious",
    "assault": "serious",
    "kidnapping": "grave",
    "killing": "grave",
}
"""Each kind of crime and its size, which the ruleset prices (D-143)."""
LIMITS = {"what": 15, "reason": 25}
SHOWN = 5
"""The most crimes listed for a place or a person: the newest."""
NOBODY = "nobody"

_TEXT: JSON = {"type": "string"}
_REF: JSON = {"place": _TEXT, "crime": {"type": "integer", "minimum": 1}}
CRIME_SCHEMAS: JSON = {
    "crimes": {
        "type": "array",
        "description": "Crimes the player did this turn.",
        "items": {
            "type": "object",
            "required": ["what", "kind", "place", "seen_by"],
            "properties": {
                "what": _TEXT,
                "kind": {"enum": list(KINDS)},
                "place": _TEXT,
                "victim": _TEXT,
                "seen_by": {"anyOf": [{"const": NOBODY}, {"type": "array", "items": _TEXT}]},
                "guard": {"type": "boolean"},
            },
        },
    },
    "crimes_told": {
        "type": "array",
        "description": "Someone told about a saved crime, or it became common talk.",
        "items": {
            "type": "object",
            "required": ["place", "crime", "to"],
            "properties": {**_REF, "to": _TEXT, "guard": {"type": "boolean"}},
        },
    },
    "crimes_settled": {
        "type": "array",
        "description": "Saved crimes settled this turn: a fine paid, a pardon.",
        "items": {
            "type": "object",
            "required": ["place", "crime", "reason"],
            "properties": {**_REF, "reason": _TEXT},
        },
    },
}


def common_in(known: object, places: Collection[str]) -> bool:
    """Whether a ``known_by`` list says it is common talk in one of ``places``."""
    return isinstance(known, list) and any(
        isinstance(k, str) and k.startswith(COMMON) and k.removeprefix(COMMON) in places
        for k in known
    )


def size(crime: JSON) -> str:
    """How bad a crime is: minor, serious or grave. Saved before kinds were kept: minor."""
    return KINDS.get(str(crime.get("kind")), "minor")


def crimes(state: GameState, pid: str) -> list[JSON]:
    value = state.entities[pid].attrs.get(CRIMES) if pid in state.entities else None
    return [c for c in value if isinstance(c, dict)] if isinstance(value, list) else []


def _text(value: object, key: str) -> str | None:
    if not isinstance(value, str):
        return None
    words = value.split()
    return " ".join(words) if words and len(words) <= LIMITS[key] else None


def _character(state: GameState, eid: object, pcs: Collection[str]) -> bool:
    entity = state.entities.get(eid) if isinstance(eid, str) else None
    return entity is not None and entity.kind == "character" and eid not in pcs


def _rows(data: JSON, key: str, bad: list[tuple[object, str]]) -> list[object]:
    rows = data.get(key, [])
    if isinstance(rows, list):
        return rows
    bad.append((rows, f"{key} must be a list"))
    return []


def crime_deltas(
    report: object, state: GameState, pcs: Collection[str], today: int | None = None
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """Code's changes from the extractor's crime lists, and the rejected rows with why.
    A saved crime changes at most once a turn. ``today`` is the game day a new crime
    happened on, from which code rolls whether it comes to light (D-143)."""
    data = report if isinstance(report, dict) else {}
    bad: list[tuple[object, str]] = []
    changed: dict[str, list[JSON]] = {}
    touched: set[tuple[str, int]] = set()

    def place_crimes(pid: object) -> list[JSON] | None:
        entity = state.entities.get(pid) if isinstance(pid, str) else None
        if entity is None or entity.kind != "place":
            return None
        assert isinstance(pid, str)
        return changed.setdefault(pid, [dict(c) for c in crimes(state, pid)])

    for row in _rows(data, "crimes", bad):
        info = row if isinstance(row, dict) else {}
        rows = place_crimes(info.get("place"))
        what, seen, victim = (
            _text(info.get("what"), "what"),
            info.get("seen_by"),
            info.get("victim"),
        )
        seen = [] if seen == NOBODY else seen
        kind = info.get("kind", "other")
        if rows is None:
            bad.append((row, "a crime needs the ID of a saved place"))
        elif what is None:
            bad.append((row, f"what must be one line of at most {LIMITS['what']} words"))
        elif kind not in KINDS:
            bad.append((row, f"kind must be one of {', '.join(KINDS)}"))
        elif victim is not None and not _character(state, victim, pcs):
            bad.append((row, "the victim must be a saved non-player character"))
        elif not isinstance(seen, list) or not all(_character(state, s, pcs) for s in seen):
            bad.append((row, "seen_by must be saved non-player characters or 'nobody'"))
        elif info.get("guard") is True and not seen:
            bad.append((row, "a guard who saw it must be in seen_by"))
        else:
            record: JSON = {
                "n": len(rows) + 1,
                "what": what,
                "kind": kind,
                "known_by": list(dict.fromkeys(seen)),
                "status": "wanted" if info.get("guard") is True else "suspected",
            }
            if victim is not None:
                record["victim"] = victim
            if today is not None and not seen:
                record["checked"] = today
            rows.append(record)
            touched.add((info["place"], record["n"]))

    def crime(row: object) -> JSON | str:
        info = row if isinstance(row, dict) else {}
        rows, n = place_crimes(info.get("place")), info.get("crime")
        found = next((c for c in rows or [] if c.get("n") == n), None)
        if found is None:
            return "there is no such crime at that place"
        if (info["place"], n) in touched:
            return "the crime already changed this turn"
        if found.get("status") == "settled":
            return "the crime is settled"
        touched.add((info["place"], n))
        return found

    for row in _rows(data, "crimes_told", bad):
        info = row if isinstance(row, dict) else {}
        to = info.get("to")
        where = to.removeprefix(COMMON) if isinstance(to, str) and to.startswith(COMMON) else None
        place = state.entities.get(where) if where else None
        if not (_character(state, to, pcs) or (place is not None and place.kind == "place")):
            bad.append((row, "to must be a non-player character's ID or 'common in <place ID>'"))
        elif info.get("guard") is True and where is not None:
            bad.append((row, "a guard told is a character's ID"))
        elif isinstance(found := crime(row), str):
            bad.append((row, found))
        else:
            if to not in found["known_by"]:
                found["known_by"] = [*found["known_by"], to]
            if info.get("guard") is True and found.get("status") == "suspected":
                found["status"] = "wanted"

    for row in _rows(data, "crimes_settled", bad):
        info = row if isinstance(row, dict) else {}
        if (reason := _text(info.get("reason"), "reason")) is None:
            bad.append((row, f"reason must be one line of at most {LIMITS['reason']} words"))
        elif isinstance(found := crime(row), str):
            bad.append((row, found))
        else:
            found["status"], found["reason"] = "settled", reason

    deltas = [
        StateDelta("set", pid, CRIMES, rows)
        for pid, rows in sorted(changed.items())
        if rows != crimes(state, pid)
    ]
    return deltas, bad


def _line(state: GameState, pid: str, crime: JSON) -> str:
    place = entity_title(state.entities[pid].attrs) or pid
    victim = crime.get("victim")
    against = (
        f" against {entity_title(state.entities[victim].attrs) or victim}"
        if isinstance(victim, str) and victim in state.entities
        else ""
    )
    return f"at {place}{against}: {crime.get('what')} [{crime.get('status')}]"


def _open(state: GameState) -> list[tuple[str, JSON]]:
    return [
        (pid, c)
        for pid, e in sorted(state.entities.items())
        if e.kind == "place"
        for c in crimes(state, pid)
        if c.get("status") != "settled"
    ]


def crimes_brief(state: GameState) -> str:
    """Narrator context: the player's crimes the place they are in, or inside, holds
    against them: wanted ones, and ones that are common talk there."""
    chain = [p.id for p in state.place_chain(state.scene.location)]
    lines = [
        f"- {_line(state, pid, c)}"
        for pid, c in _open(state)
        if pid in chain
        and (
            c.get("status") == "wanted"
            or any(
                k.removeprefix(COMMON) in chain
                for k in c.get("known_by", [])
                if k.startswith(COMMON)
            )
        )
    ][-SHOWN:]
    if not lines:
        return ""
    return (
        "\nThe player's crimes, known in this place (guards and townsfolk act on them):\n"
        + "\n".join(lines)
    )


def crime_lines(state: GameState, eid: str, places: Collection[str]) -> list[str]:
    """Under a present person: the player's open crimes they know about, by name or as
    common talk where they are (``places``)."""
    return [
        f"knows the player's crime {_line(state, pid, c)}"
        for pid, c in _open(state)
        if eid in c.get("known_by", [])
        or any(
            k.startswith(COMMON) and k.removeprefix(COMMON) in places for k in c.get("known_by", [])
        )
    ][-SHOWN:]
