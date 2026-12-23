"""Questions to the GM: asked outside the story, answered from facts code gives (D-223).

A question is not a turn. Nothing is rolled, no time passes, nothing is saved; the answer
comes from what the character could know: their sheet and gear, the scene, the map's
distances, open jobs, the story so far and the last turns the player read. People's
minds, secrets and hidden notes are never given to the model.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from typing import Any

from aigm.core import Event, GameState, entity_title
from aigm.pipeline.jobs import OPEN, jobs

QUESTION_MARK = "?"
RECENT_ASKED = 3
"""How many of the latest turns' narration the answer may draw on."""


def question_text(line: str) -> str | None:
    """The question in a player's line that starts with ``?``, or ``None`` for an action."""
    text = line.strip()
    if not text.startswith(QUESTION_MARK):
        return None
    return text[len(QUESTION_MARK) :].strip()


Shown = Callable[[dict[str, Any]], dict[str, Any]]
"""A character's attributes as the player may see them on the Sheet page."""


def _sheet(state: GameState, pcs: Sequence[str], shown: Shown) -> str:
    rows = []
    for eid in pcs:
        entity = state.entities.get(eid)
        if entity is not None:
            seen = shown(entity.attrs)
            rows.append(json.dumps({"id": eid, **seen}, sort_keys=True, default=str))
    return "\n".join(rows) or "(none)"


def _scene(state: GameState) -> str:
    chain = [entity_title(p.attrs) or p.id for p in state.place_chain(state.scene.location)]
    here = ", in ".join(chain) or "(nowhere yet)"
    who = []
    for eid in state.scene.present:
        entity = state.entities.get(eid)
        if entity is None:
            continue
        name, label = entity.attrs.get("name"), entity.attrs.get("label")
        who.append(" ".join(str(part) for part in (name, f"({label})" if label else "") if part))
    return f"At {here}. Present: {', '.join(who) or 'nobody'}."


def _jobs(state: GameState) -> str:
    """Open jobs as the Jobs drawer shows them: who asked, what, the steps, the reward."""
    rows = []
    for job in jobs(state, OPEN).values():
        steps = "; ".join(
            f"{s.get('text', '')}{' (done)' if s.get('done') else ''}"
            for s in job.get("steps", [])
            if isinstance(s, dict)
        )
        giver = state.entities.get(str(job.get("giver", "")))
        who = (entity_title(giver.attrs) if giver else None) or job.get("giver", "")
        rows.append(
            f"- {job.get('goal', '')} ({job.get('status', '')}, from {who}): "
            f"{job.get('asked', '')} Steps: {steps or '(none)'}. "
            f"Reward promised: {job.get('reward', '')}"
        )
    return "\n".join(rows) or "(none)"


def question_slots(
    state: GameState,
    pcs: Sequence[str],
    question: str,
    *,
    shown: Shown,
    carried: str,
    map_text: str,
    story: str,
    recent: Sequence[Event],
) -> dict[str, str]:
    """What the question prompt is filled with: only what the character could know.
    ``shown`` is the Sheet page's filter, so a taken-over companion's hidden notes and
    people sheet stay out (D-032, D-068)."""
    lines = [f"Turn {e.turn}: {e.narration}" for e in recent if e.narration]
    return {
        "question": question,
        "character": _sheet(state, pcs, shown),
        "carried": carried.strip() or "(nothing)",
        "scene": _scene(state),
        "map": map_text.strip() or "(no map)",
        "jobs": _jobs(state),
        "story": story or "(none yet)",
        "recent": "\n\n".join(lines) or "(none yet)",
    }
