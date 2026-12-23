"""Setting lore (D-014, D-173): read-only entries in a setting pack, the most relevant few
given to the narrator each turn, with a campaign's own version of an entry winning.

A pack keeps its lore in a ``lore`` folder, one TOML file per entry. Loading never writes to
the pack. A campaign's changed version of an entry is kept in the campaign record under
``lore``, by entry ID, and only code writes it (with :func:`lore_change_deltas`), so replay
gives the same versions.
"""

from __future__ import annotations

import copy
import re
import tomllib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from aigm.core import GameState
from aigm.core.delta import CAMPAIGN_TARGET
from aigm.core.names import entity_title
from aigm.ruleset import JSON, StateDelta

LORE = "lore"
"""The lore folder in a pack, and the campaign record's key for changed entries."""
SUMMARY_LIMIT = 40
BODY_LIMIT = 250
"""Words in an entry's summary and body, so five entries stay a small part of a turn."""
MAX_ENTRIES = 5
"""Entries the narrator sees per turn at most (``lore_max_entries``, D-014)."""
FIELDS = {"id", "title", "tags", "summary", "body"}
ID = re.compile(r"[a-z0-9][a-z0-9_-]*")
WORD = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")
# Common words that would match every entry; three letters or fewer never count.
STOP = frozenset(
    "about after again also back been before being from have here into just like more most "
    "much only other over said same some such than that their them then there these they "
    "this those through very want were what when where which while will with would your "
    "you the and for are but not all can her his its one our out who how".split()
)


@dataclass(frozen=True)
class LoreEntry:
    id: str
    title: str
    tags: tuple[str, ...]
    summary: str
    body: str


def load_lore(folder: Path, errors: list[str]) -> tuple[LoreEntry, ...]:
    """The entries in ``folder/lore``, sorted by file name; problems go to ``errors``."""
    directory = folder / LORE
    if not directory.is_dir() or directory.is_symlink():
        if directory.is_symlink():
            errors.append("the lore folder must not be a symbolic link")
        return ()
    entries: list[LoreEntry] = []
    for path in sorted(directory.glob("*.toml")):
        where = f"lore/{path.name}"
        if path.is_symlink():
            errors.append(f"{where} must not be a symbolic link")
            continue
        try:
            with path.open("rb") as file:
                data = tomllib.load(file)
        except (OSError, ValueError) as exc:
            errors.append(f"{where}: {exc}")
            continue
        if (entry := _entry(data, where, errors)) is not None:
            entries.append(entry)
    seen: set[str] = set()
    for entry in entries:
        if entry.id in seen:
            errors.append(f"lore entry {entry.id!r} is listed twice")
        seen.add(entry.id)
    return tuple(entries)


def _entry(data: dict[str, object], where: str, errors: list[str]) -> LoreEntry | None:
    before = len(errors)
    if unknown := data.keys() - FIELDS:
        errors.append(f"{where}: unknown fields {', '.join(sorted(unknown))}")
    eid, title = data.get("id"), data.get("title")
    if not isinstance(eid, str) or not ID.fullmatch(eid):
        errors.append(f"{where}: id must be lowercase letters, digits, - or _")
    if not isinstance(title, str) or not title.strip():
        errors.append(f"{where}: title must be text")
    tags = data.get("tags", [])
    if not isinstance(tags, list) or not all(isinstance(t, str) and t.strip() for t in tags):
        errors.append(f"{where}: tags must be a list of words")
    texts = []
    for key, limit in (("summary", SUMMARY_LIMIT), ("body", BODY_LIMIT)):
        value = data.get(key)
        if not isinstance(value, str) or not value.strip():
            errors.append(f"{where}: {key} must be text")
        elif len(value.split()) > limit:
            errors.append(f"{where}: {key} is over {limit} words")
        texts.append(" ".join(value.split()) if isinstance(value, str) else "")
    if len(errors) > before:
        return None
    assert isinstance(eid, str) and isinstance(title, str) and isinstance(tags, list)
    return LoreEntry(eid, title.strip(), tuple(t.strip() for t in tags), *texts)


def _words(text: str) -> set[str]:
    return {w for w in WORD.findall(text.lower()) if len(w) > 3 and w not in STOP}


def current(entry: LoreEntry, state: GameState) -> LoreEntry:
    """``entry`` as this campaign knows it: its changed version where it has one."""
    changed = ((state.campaign or {}).get(LORE) or {}).get(entry.id)
    if not isinstance(changed, dict):
        return entry
    summary, body = changed.get("summary"), changed.get("body")
    return LoreEntry(
        entry.id,
        entry.title,
        entry.tags,
        summary if isinstance(summary, str) else entry.summary,
        body if isinstance(body, str) else entry.body,
    )


def pick_lore(
    entries: Sequence[LoreEntry], state: GameState, texts: Iterable[str], limit: int = MAX_ENTRIES
) -> list[LoreEntry]:
    """The ``limit`` entries most relevant to ``texts`` (such as the player's input and the
    last narration) and the scene: its summary, the places around and the people present.
    A word in an entry's title or tags counts three times one in its summary or body; an
    entry matching nothing is left out; ties keep the pack's order."""
    scene = [state.scene.summary, *texts]
    ids = [*state.scene.present, *(p.id for p in state.place_chain(state.scene.location))]
    for eid in ids:
        if eid in state.entities:
            scene.append(entity_title(state.entities[eid].attrs) or "")
    wanted = _words(" ".join(scene))
    scored = []
    for n, pack_entry in enumerate(entries):
        entry = current(pack_entry, state)
        head = _words(" ".join([entry.title, *entry.tags]))
        rest = _words(f"{entry.summary} {entry.body}") - head
        score = 3 * len(wanted & head) + len(wanted & rest)
        if score:
            scored.append((-score, n, entry))
    return [entry for _, _, entry in sorted(scored)[: max(limit, 0)]]


def lore_brief(entries: Sequence[LoreEntry], guide: str) -> str:
    """Brief text: the picked entries after ``guide``, the lore prompt."""
    if not entries:
        return ""
    lines = [f"- {e.title} ({e.id}): {e.summary} {e.body}" for e in entries]
    return f"\n{guide}\n" + "\n".join(lines)


LORE_CHANGES = "lore_changes"
LORE_CHANGE_SCHEMA: JSON = {
    "type": "array",
    "description": "Lore entries given this turn that play changed for good.",
    "items": {
        "type": "object",
        "required": ["entry", "summary", "body"],
        "properties": {
            "entry": {"type": "string"},
            "summary": {"type": "string"},
            "body": {"type": "string"},
        },
    },
}


def lore_change_deltas(
    report: object, picked: Sequence[LoreEntry], state: GameState, turn: int
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """Code's changes from the extractor's ``lore_changes`` (#43): the whole new summary and
    body of an entry the narrator was given this turn, within the word limits, at most once
    per entry. Returns one delta for the campaign record, and the rejected rows with why."""
    rows = report.get(LORE_CHANGES, []) if isinstance(report, dict) else []
    if not isinstance(rows, list):
        return [], [(rows, f"{LORE_CHANGES} must be a list")]
    given = {e.id: e for e in picked}
    record = copy.deepcopy(state.campaign or {})
    changed: dict[str, object] = dict(record.get(LORE) or {})
    bad: list[tuple[object, str]] = []
    done: set[str] = set()
    for row in rows:
        eid = row.get("entry") if isinstance(row, dict) else None
        entry = given.get(eid) if isinstance(eid, str) else None
        if entry is None or not isinstance(row, dict):
            bad.append((row, "names no lore entry given this turn"))
            continue
        if entry.id in done:
            bad.append((row, f"changes {entry.id} twice"))
            continue
        texts = []
        for key, limit in (("summary", SUMMARY_LIMIT), ("body", BODY_LIMIT)):
            value = row.get(key)
            if not isinstance(value, str) or not value.strip():
                bad.append((row, f"{key} must be text"))
                break
            if len(value.split()) > limit:
                bad.append((row, f"{key} is over {limit} words"))
                break
            texts.append(" ".join(value.split()))
        else:
            done.add(entry.id)
            changed[entry.id] = {"summary": texts[0], "body": texts[1], "turn": turn}
    if not done:
        return [], bad
    return [StateDelta("set", CAMPAIGN_TARGET, "", {**record, LORE: changed})], bad
