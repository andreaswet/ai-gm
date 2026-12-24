"""Parts of the player's message that were not acted on (D-270, #988).

The intent step reports the words it left out: acts that need a turn of their own, and
what it could not make out, and code adds what it dropped itself:
another player character's action that did not go through. Only words the player really
wrote are kept. They are read from the turn's logged intent answer, so nothing else is
saved. The narrator is told not to tell them as done, and the turn shows them.
"""

from __future__ import annotations

import json
import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from string import Template
from typing import Any

from aigm.core import Event, GameState, LLMCall
from aigm.pipeline.people import words
from aigm.ruleset import JSON

NOT_READ = "not_read"
LATER = "later_acts"
PLAYS = "plays"
WORDS = "words"
PARTS = 3
"""Most parts shown for one turn."""
PART_WORDS = 40

ALSO_WORDS: JSON = {
    WORDS: {**words(PART_WORDS), "description": "The player's own words for it, copied exactly."}
}
NOT_READ_SCHEMA: JSON = {
    LATER: {
        "type": "array",
        "maxItems": PARTS,
        "items": words(PART_WORDS),
        "description": "Further acts by the same character that each need a roll or a rules "
        "action of their own, after the one you chose. Copy the player's words exactly. What "
        "belongs together in one go is one act: walking over and talking, or drawing a "
        "sword and striking. Leave out when there is one act.",
    },
    PLAYS: {
        **words(PART_WORDS),
        "description": f"Only with {LATER}: the player's exact words for the act you chose.",
    },
    NOT_READ: {
        "type": "array",
        "maxItems": PARTS,
        "items": words(PART_WORDS),
        "description": "Parts of the player's message that ask for an act you can't make "
        "out: what it is, or whom or what it means. Copy the player's words exactly. Never "
        "talk, manner, or an ordinary act the story can simply tell, such as walking over. "
        "Leave out when nothing is left out.",
    },
}


def _plain(text: str) -> str:
    return " ".join("".join(c.lower() if c.isalnum() else " " for c in text).split())


def unread_parts(
    data: Any,
    player_input: str,
    done: Collection[tuple[str, str]],
    pcs: Collection[str],
    fields: Sequence[str] = (LATER, NOT_READ),
) -> list[str]:
    """The parts left out this turn, in the player's words. ``done`` holds the actor and
    kind of every action that went through; ``fields`` are the answer's lists to read."""
    if not isinstance(data, dict):
        return []
    found = [p for f in fields if isinstance(data.get(f), list) for p in data[f]]
    left = list(done)
    also = data.get("also")
    for row in also if isinstance(also, list) else []:
        if not isinstance(row, dict) or row.get("kind") == "freeform":
            continue
        act = (row.get("actor"), row.get("kind"))
        if act in left:
            left.remove(act)
        elif act[0] in pcs:  # an order to a companion is answered in the story (D-146)
            found.append(row.get(WORDS))
    written = f" {_plain(player_input)} "
    kept: dict[str, str] = {}  # each part's plain words, and how the player wrote it
    for part in found:
        if isinstance(part, str):
            plain = _plain(part)
            if plain and f" {plain} " in written:
                kept.setdefault(plain, part.strip().strip('"“”.,;'))
    whole = [p for p in kept if not any(p != other and p in other for other in kept)]
    return [kept[p] for p in whole][:PARTS]


@dataclass(frozen=True)
class Overfull:
    """A typed message with more acts than one turn plays: read, but nothing rolled, told
    or saved. The player goes on with ``reading``, or edits the message."""

    player_input: str
    state: GameState
    actor: str | None
    reading: LLMCall
    """The intent step's answer, used again when the player goes on, so it is paid once."""
    plays: str
    """The player's words for the act this turn plays; empty when they aren't known."""
    later: tuple[str, ...]


def played_words(data: Any, player_input: str) -> str:
    part = data.get(PLAYS) if isinstance(data, dict) else None
    return next(iter(unread_parts({PLAYS: [part]}, player_input, (), (), (PLAYS,))), "")


def unread_in(event: Event, pcs: Collection[str]) -> list[str]:
    """The parts of a saved turn's message that were not acted on."""
    text = next((c.text for c in event.llm_calls if c.role == "intent"), None)
    try:
        data = json.loads(text) if text is not None else None
    except (json.JSONDecodeError, RecursionError):
        return []
    done = [(event.action.actor, event.action.kind)] if event.action else []
    rows = event.resolution.details.get("also", []) if event.resolution else []
    done += [(row["actor"], row["kind"]) for row in rows]
    return unread_parts(data, event.player_input, done, pcs)


def marked(player_input: str, parts: Sequence[str]) -> tuple[tuple[str, bool], ...]:
    """The message cut into pieces, each with whether it was left out, for the page."""
    if not parts:
        return ((player_input, False),)
    each = (r"[\W_]+".join(map(re.escape, _plain(part).split())) for part in parts)
    found = re.compile(rf"(?<![^\W_])({'|'.join(each)})(?![^\W_])", re.IGNORECASE)
    pieces = found.split(player_input)
    return tuple((text, i % 2 == 1) for i, text in enumerate(pieces) if text)


def unread_brief(parts: Sequence[str], template: str) -> str:
    if not parts:
        return ""
    quoted = "; ".join(f'"{p}"' for p in parts)
    return "\n" + Template(template).safe_substitute(parts=quoted)
