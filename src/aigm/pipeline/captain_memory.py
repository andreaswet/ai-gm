"""What a captain remembers of the others, and the life behind them (D-369, issue #1202).

A captain's record keeps ``remembers``, in the form people remember the player in (D-273):
the deed in a few words, ``by`` whom, whether it was ``good``, the ``day`` and whether it is
``repaid``. The number in ``feels`` stays underneath; the memory is the reason for it. ``life``
holds the latest big events in full, and ``past`` counts the kinds of older ones.

Only those who know of a deed remember it. ``talk``, on the captains' campaign record, holds the
deeds that still travel, and ``knows`` who has heard. A ``secret`` one stays where it is.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence

from aigm.pipeline.deeds import with_memory
from aigm.ruleset import JSON

REMEMBERS = "remembers"
LIFE, PAST = "life", "past"
LIFE_KEPT = 4
TALK = "talk"
TALK_KEPT = 12
TALK_DAYS = 45
"""After this long nobody tells an open deed any more. A secret is kept for good."""
RIPE_DAYS = 5
"""Days before anyone acts on a deed, for good or ill."""
CLOSE, HATED = 40, -35
"""What a captain feels for a friend, from here up, and for an enemy, from here down."""


def remember(captain: JSON, what: str, by: str, good: bool, day: int, repaid: bool = False) -> None:
    row: JSON = {"what": what, "by": by, "good": good, "day": day}
    if repaid:  # a reason for what they feel, with nothing left to settle
        row["repaid"] = True
    captain[REMEMBERS] = with_memory(captain.get(REMEMBERS, []), row)


def open_memory(captain: JSON, others: Collection[str], day: int, good: bool) -> JSON | None:
    """The oldest deed this captain may still act on, by one of ``others``."""
    rows = [
        m
        for m in captain.get(REMEMBERS, [])
        if m["good"] is good
        and not m.get("repaid")
        and m["by"] in others
        and day - m["day"] >= RIPE_DAYS
    ]
    return min(rows, key=lambda m: m["day"], default=None)


def reason(captain: JSON, by: str, good: bool) -> str:
    """Why this captain trusts or hates ``by``: the latest such deed, or empty."""
    rows = [m for m in captain.get(REMEMBERS, []) if m["by"] == by and m["good"] is good]
    return rows[-1]["what"] if rows else ""


def lived(captain: JSON, line: str, text: str, day: int) -> None:
    """One more big event in a life. The oldest shrinks to a count of its kind."""
    life = [*captain.get(LIFE, []), {"day": day, "line": line, "text": text}]
    if len(life) > LIFE_KEPT:
        old = life.pop(0)["line"]
        past = captain.get(PAST, {})
        captain[PAST] = {**past, old: past.get(old, 0) + 1}
    captain[LIFE] = life


def life_story(captain: JSON, lines: Mapping[str, str]) -> str:
    """The life in a few words for the narrator, the newest event last."""
    old = [lines[f"was_{line}"] for line in captain.get(PAST, {})]
    story = [f"long ago {', '.join(old)}"] if old else []
    return "; ".join([*story, *(event["text"] for event in captain.get(LIFE, []))])


def still_told(talk: Sequence[JSON], day: int) -> list[JSON]:
    """The deeds that can still reach somebody: the oldest open ones go first."""
    rows = [t for t in talk if t.get("secret") or day - t["day"] <= TALK_DAYS]
    while len(rows) > TALK_KEPT:
        rows.remove(next((t for t in rows if not t.get("secret")), rows[0]))
    return rows


def weight(ship: int, manned: float, silver: int, name: int) -> int:
    """What somebody counts for among captains: ship (0 to 3), how well it is manned (0 to 1),
    silver and name (0 to 100). The same for the player's party and for a captain."""
    crew = 15 * min(1.0, manned) if ship else 0
    return round(20 * ship + crew + min(20, silver // 250) + min(100, name) / 4)


def renown(captain: JSON) -> int:
    """A captain's name, from what is known of their life."""
    return min(100, 10 * (len(captain.get(LIFE, [])) + sum(captain.get(PAST, {}).values())))
