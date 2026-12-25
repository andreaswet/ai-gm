"""Fight presses settled at once, and the round told in one passage (D-236, D-253).

A button press in a fight is saved as a turn of its own with no model call and no
narration. The next turn that is told tells every such press before it too, so what is
still to be told is read from the saved turns and nothing else has to be kept.
"""

from __future__ import annotations

from collections.abc import Sequence
from string import Template
from typing import Protocol

from aigm.core import Event, GameState
from aigm.core.names import display_name, entity_title
from aigm.ruleset import JSON, FightTelling, Resolution, Ruleset


class _Events(Protocol):
    def recent_events(self, limit: int, offset: int = 0) -> list[Event]: ...


def fighters(fight: JSON | None) -> list[str]:
    """Everyone in ``fight``, joiners too. Rules without a card for each fighter keep only
    the ``foes``."""
    return [eid for key in ("fighters", "joining", "foes") for eid in (fight or {}).get(key) or ()]


def was_told(event: Event) -> bool:
    """Whether the story has words for ``event``: narrated by the GM, or written by code."""
    return bool(event.narration) or any(call.role == "narrator" for call in event.llm_calls)


def untold(event: Event) -> bool:
    """Whether ``event`` is a settled press the GM has still to tell. A change made on the
    sheet has no words either, but nothing happened in the story."""
    return event.resolution is not None and not was_told(event)


def is_telling(event: Event) -> bool:
    """Whether ``event`` only told the presses before it: the GM's words, no words or
    action of the player's."""
    return (
        was_told(event)
        and bool(event.llm_calls)
        and event.action is None
        and not event.player_input
    )


def told_and_untold(memory: _Events, limit: int) -> tuple[list[Event], list[Event]]:
    """The latest ``limit`` told turns, and the presses made since the last of them, both
    oldest first."""
    seen: list[Event] = []
    waiting: list[Event] = []
    offset, page = 0, limit + 6
    while len(seen) < limit and (events := memory.recent_events(page, offset)):
        for event in events:
            if was_told(event):
                seen.append(event)
            elif not seen and untold(event):
                waiting.append(event)
        offset += len(events)
    return seen[:limit][::-1], waiting[::-1]


def settles(ruleset: Ruleset, before: GameState, done: Resolution | None) -> bool:
    """Whether a pressed button is settled by the rules alone, to be told later: any press in
    a fight (D-253), and outside one what the ruleset calls ``settled`` (D-294)."""
    if before.fight:
        return isinstance(ruleset, FightTelling)
    return _settled(done)


def _settled(done: Resolution | None) -> bool:
    return done is not None and done.success and done.details.get("settled") is True


def is_business(done: Resolution | None) -> bool:
    """Whether the ruleset calls ``done`` plain business that needs no words of the GM's own.
    The next told turn only mentions it: nothing else of that turn looks back at it (D-294).
    What is settled but ``to_tell`` is told in full by that turn, as a fight's presses are,
    and asks for no telling of its own (D-305)."""
    return done is not None and _settled(done) and done.details.get("to_tell") is not True


def tells_now(
    ruleset: Ruleset, before: GameState, now: GameState, results: Sequence[Resolution]
) -> bool:
    """Whether the GM tells the presses since ``before`` now: the ruleset says when a round
    has ended or something big happened. A fight that is over is always told; what was
    settled outside one waits for the next told turn (D-305)."""
    if not results or before.fight is None and all(map(_settled, results)):
        return False
    if now.fight is None or not isinstance(ruleset, FightTelling):
        return True
    return ruleset.tells_now(before.to_json(), now.to_json(), list(results))


def round_starts(
    event: Event, before: GameState, start: GameState | None, *, copy: bool = False
) -> GameState | None:
    """The state before the first press still to be told, after ``event`` was played on
    ``before``; ``start`` is the one until then. ``copy`` when ``before`` will change. Plain
    business has nothing to look back at, so it never makes a telling due (D-294)."""
    if was_told(event):
        return None
    if start is None and untold(event) and not is_business(event.resolution):
        return before.copy() if copy else before
    return start


def actor_of(event: Event) -> str | None:
    """Who acted on ``event``."""
    named = event.resolution.details.get("actor") if event.resolution else None
    return named if isinstance(named, str) else event.action.actor if event.action else None


def _who(event: Event, state: GameState) -> str:
    eid = actor_of(event)
    entity = state.entities.get(eid or "")
    return display_name(eid, entity_title(entity.attrs)) if eid and entity else "The party"


def round_brief(events: Sequence[Event], state: GameState, ruleset: Ruleset, template: str) -> str:
    """The narrator's list of everything the untold presses brought, in order."""
    rows = []
    for n, event in enumerate(events, 1):
        assert event.resolution is not None
        text = ruleset.narration_brief(event.resolution)
        what = text or "nothing else happened."
        rows.append(f"{n}. {_who(event, state)} ({event.player_input}): {what}")
    return Template(template.strip()).safe_substitute(events="\n".join(rows))


def business_brief(events: Sequence[Event], template: str) -> str:
    """The narrator's line on plain business done since the last told turn. It names no sums:
    a price repeated in the story would be noted down as paid again."""
    done = dict.fromkeys(e.resolution.summary for e in events if e.resolution is not None)
    return Template(template.strip()).safe_substitute(done="; ".join(done)) if done else ""
