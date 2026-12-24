"""What kinds of play the player chose lately, for the prep step (#869, D-221).

A GM leans into what the player enjoys. Code counts the player's turns since the last
prep run by kind, from what every ruleset's turns already record, and the prep step reads
one plain line of it as a weight, not a limit. No model output is counted.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from aigm.core import SCENE_TARGET, Event
from aigm.pipeline.rounds import is_telling

PREP_ROLE = "prep"
MIX_TURNS = 60
"""The most recent turns counted when no prep run is found sooner."""
MIX_LEAST = 5
"""Fewer counted turns than this say nothing yet."""
KINDS = ("fighting", "moving on", "talking", "other things")
_SPEECH = re.compile(r'^[^\n:"]{1,60}:\s*"', re.MULTILINE)
"""A spoken line as the narrator writes it: ``Speaker (manner): "Words."`` (narrator v14)."""


def turn_kind(event: Event) -> str:
    """One turn's kind: a fight, a move to another place, a talk, or anything else."""
    if event.action is not None and event.action.foes:
        return "fighting"
    deltas = [*(event.resolution.deltas if event.resolution else ()), *event.extracted]
    if any(d.target == SCENE_TARGET and d.path == "location" for d in deltas):
        return "moving on"
    if _SPEECH.search(event.narration):
        return "talking"
    return "other things"


def play_mix(events: Sequence[Event]) -> str:
    """How the player spent the turns since the last prep run, newest ``events`` first,
    as one line; empty when too few turns were played to tell."""
    counted: dict[str, int] = dict.fromkeys(KINDS, 0)
    for event in events:
        if any(call.role == PREP_ROLE for call in event.llm_calls):
            break
        if not is_telling(event):  # its presses are counted already (D-253)
            counted[turn_kind(event)] += 1
    total = sum(counted.values())
    if total < MIX_LEAST:
        return ""
    parts = [f"{n} {kind}" for kind, n in counted.items() if n]
    return f"Of the last {total} turns: " + ", ".join(parts) + "."
