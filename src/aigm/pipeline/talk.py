"""What each place says about the player (D-090, issue #311).

A place may keep one ``talk`` line about the player, at most ``LIMIT`` words, written only
by code. The extractor reports ``place_talk`` when the player did a big deed in a place, or
one became known there, or after a crime there (D-083): the place's ID, the whole new
``line``, and why: a short ``deed`` or the number of a saved ``crime`` at that place.
The narrator sees the line when the player is in that place or inside it; people there who
have heard of the player (D-070) act on it.
"""

from __future__ import annotations

from aigm.core import GameState
from aigm.core.names import entity_title
from aigm.pipeline.crimes import crimes
from aigm.ruleset import JSON, StateDelta

TALK = "talk"
LIMIT = 25
DEED_LIMIT = 15

TALK_SCHEMA: JSON = {
    "type": "array",
    "description": "What a place now says about the player, after a big deed or a crime.",
    "items": {
        "type": "object",
        "required": ["place", "line"],
        "properties": {
            "place": {"type": "string"},
            "line": {"type": "string"},
            "deed": {"type": "string"},
            "crime": {"type": "integer", "minimum": 1},
        },
    },
}


def _words(value: object) -> list[str]:
    return value.split() if isinstance(value, str) else []


def talk_deltas(
    report: object, state: GameState
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """Code's changes from ``place_talk``, and the rejected rows with why. Run after this
    turn's crimes are saved, so a row may name a crime reported in the same turn."""
    data = report if isinstance(report, dict) else {}
    rows = data.get("place_talk", [])
    if not isinstance(rows, list):
        return [], [(rows, "place_talk must be a list")]
    lines: dict[str, str] = {}
    bad: list[tuple[object, str]] = []
    for row in rows:
        info = row if isinstance(row, dict) else {}
        pid, line, deed, crime = (
            info.get("place"),
            info.get("line"),
            info.get("deed"),
            info.get("crime"),
        )
        place = state.entities.get(pid) if isinstance(pid, str) else None
        words = _words(line)
        if place is None or place.kind != "place":
            bad.append((row, "talk needs a saved place's ID"))
        elif not words or len(words) > LIMIT:
            bad.append((row, f"line must be one line of at most {LIMIT} words"))
        elif pid in lines:
            bad.append((row, "a place's talk changes once a turn"))
        elif crime is not None and not any(c.get("n") == crime for c in crimes(state, pid)):
            bad.append((row, "there is no such crime at that place"))
        elif crime is None and not 0 < len(_words(deed)) <= DEED_LIMIT:
            bad.append((row, f"give the deed in at most {DEED_LIMIT} words, or a crime number"))
        else:
            assert isinstance(pid, str)
            lines[pid] = " ".join(words)
    deltas = [
        StateDelta("set", pid, TALK, line)
        for pid, line in sorted(lines.items())
        if state.entities[pid].attrs.get(TALK) != line
    ]
    return deltas, bad


def talk_brief(state: GameState) -> str:
    """Narrator context: what the place the player is in, and the places around it, say
    about the player."""
    lines = [
        f"- In {entity_title(p.attrs) or p.id}: {p.attrs[TALK]}"
        for p in state.place_chain(state.scene.location)
        if isinstance(p.attrs.get(TALK), str)
    ]
    if not lines:
        return ""
    return (
        "\nWhat people here say about the player (those who have heard of them act on it):\n"
        + "\n".join(lines)
    )
