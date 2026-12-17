"""The running story so far that the narrator reads (D-085).

Every ``STORY_EVERY`` turns the summary model rewrites it from the previous one and
the latest turns' narration. It is stored as that turn's logged ``summary`` call, so
it replays from the log and leaves with its turn when the turn is undone.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Protocol

from aigm.core import Event

STORY_EVERY = 5
"""How many turns pass between rewrites of the story so far."""
STORY_WORDS = 250
"""The most words code keeps of a story so far (golden rule 7)."""
ROLE = "summary"


class _Events(Protocol):
    def recent_events(self, limit: int, offset: int = 0) -> list[Event]: ...


def story_due(turn: int) -> bool:
    return turn > 0 and turn % STORY_EVERY == 0


def story_of(event: Event) -> str | None:
    """The story so far written on ``event``'s turn, if one was."""
    return next((c.text for c in reversed(event.llm_calls) if c.role == ROLE), None)


def latest_story(memory: _Events, last_turn: int) -> str:
    """The newest story so far written up to ``last_turn``, the latest saved turn."""
    return story_and_turn(memory, last_turn)[0]


def story_and_turn(memory: _Events, last_turn: int) -> tuple[str, int]:
    """The newest story so far up to ``last_turn`` and the turn it covers to; 0 if none."""
    due = last_turn - last_turn % STORY_EVERY
    while due > 0:
        found = memory.recent_events(1, last_turn - due)
        if found and found[0].turn == due and (story := story_of(found[0])):
            return story, due
        due -= STORY_EVERY  # that rewrite failed: the one before still stands
    return "", 0


def story_turns(earlier: Sequence[Event], turn: int, narration: str) -> str:
    """The latest turns' narration for the rewrite, oldest first, ending with this turn."""
    lines = [f"Turn {e.turn}: {e.narration}" for e in earlier]
    return "\n\n".join([*lines, f"Turn {turn}: {narration}"])


def capped(text: str, words: int = STORY_WORDS) -> str:
    """``text`` cut to at most ``words`` words, at the last sentence end that fits."""
    text = " ".join(text.split())
    parts = text.split(" ")
    if len(parts) <= words:
        return text
    cut = " ".join(parts[:words])
    ends = [m.end() for m in re.finditer(r"[.!?][\"')\]]?(?= |$)", cut)]
    return cut[: ends[-1]] if ends else cut
