"""Ships that won't let the party's go, until the story settles it (D-298).

Code keeps which ships those are. While one lies alongside, the extractor is asked in
``let_go`` whether it gave up on the party in the story, and the ruleset takes note.
"""

from __future__ import annotations

from string import Template

from aigm.core import GameState
from aigm.core.names import entity_title
from aigm.ruleset import (
    JSON,
    StateDelta,
)
from aigm.rulesets.d20_dr.offers import (
    Pursuers,
)

LET_GO = "let_go"
LET_GO_SCHEMA: JSON = {
    "type": "array",
    "description": "The IDs of the ships listed under Ships that hunt the party that let the "
    "party's ship go in this narration. Empty when none did.",
    "items": {"type": "string"},
}


def hunting(state: GameState, ruleset: object) -> tuple[str, ...]:
    """The place IDs of the ships that won't let the party's go now."""
    return ruleset.pursuers(state.to_json()) if isinstance(ruleset, Pursuers) else ()


def pursuers_text(state: GameState, ruleset: object, guide: str) -> str:
    """The extractor's part on them, or nothing."""
    ships = [
        f"- {eid}: {entity_title(state.entities[eid].attrs) or eid}"
        for eid in hunting(state, ruleset)
    ]
    return "\n\n" + Template(guide).substitute(ships="\n".join(ships)) if ships else ""


def let_go_deltas(
    report: object, state: GameState, ruleset: object
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """The ships that gave up on the party this turn, and what was refused with why."""
    named = report.get(LET_GO) if isinstance(report, dict) else None
    if not isinstance(named, list) or not isinstance(ruleset, Pursuers):
        return [], []
    held = hunting(state, ruleset)
    gone = [eid for eid in held if eid in named]
    deltas = [delta for eid in gone for delta in ruleset.let_go(eid, state.to_json())]
    return deltas, [(eid, "no ship that hunts the party") for eid in named if eid not in held]
