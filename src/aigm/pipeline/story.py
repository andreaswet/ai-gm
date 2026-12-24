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


def story_due(turn: int, untold: int = 0) -> bool:
    """Whether a rewrite is due on ``turn`` or on one of the ``untold`` fight presses just
    before it, which make no model call of their own (D-252)."""
    return turn > 0 and turn // STORY_EVERY > (turn - 1 - untold) // STORY_EVERY


def story_of(event: Event) -> str | None:
    """The story so far written on ``event``'s turn, if one was."""
    return next((c.text for c in reversed(event.llm_calls) if c.role == ROLE), None)


def latest_story(memory: _Events, last_turn: int) -> str:
    """The newest story so far written up to ``last_turn``, the latest saved turn."""
    return story_and_turn(memory, last_turn)[0]


def story_and_turn(memory: _Events, last_turn: int) -> tuple[str, int]:
    """The newest story so far up to ``last_turn`` and the turn it covers to; 0 if none."""
    offset, page = 0, 2 * STORY_EVERY
    while found := memory.recent_events(page, offset):
        for event in found:
            if event.turn <= last_turn and (story := story_of(event)):
                return story, event.turn
        offset += len(found)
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
