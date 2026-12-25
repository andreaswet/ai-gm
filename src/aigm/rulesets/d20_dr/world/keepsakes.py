"""The one personal thing a beaten foe may carry: code says who has one, the GM what (D-291)."""

from __future__ import annotations

from string import Template

from aigm.core import DeltaError, GameState, apply_delta
from aigm.core.names import entity_title
from aigm.ruleset import (
    JSON,
    IntentError,
    StateDelta,
)
from aigm.rulesets.d20_dr.offers import (
    Keepsakes,
)

KEEPSAKES = "keepsakes"
KEEPSAKES_SCHEMA: JSON = {
    "type": "array",
    "description": "The one personal item of each beaten person listed under Personal items.",
    "items": {
        "type": "object",
        "required": ["from", "item"],
        "properties": {
            "from": {"type": "string", "description": "The beaten person's ID, as listed."},
            "item": {"type": "string", "description": "What it is, in one to six plain words."},
        },
    },
}


def keepsakes_text(state: GameState, ruleset: object, guide: str) -> str:
    """``guide`` with those whose personal thing is still to name, or nothing."""
    waits = ruleset.keepsakes(state.to_json()) if isinstance(ruleset, Keepsakes) else ()
    if not waits:
        return ""
    who = [f"- {eid}: {entity_title(state.entities[eid].attrs) or eid}" for eid in waits]
    return "\n\n" + Template(guide).substitute(who="\n".join(who))


def keepsake_deltas(
    report: object, state: GameState, ruleset: object
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """The personal things named this turn, and what was refused with why."""
    rows = report.get(KEEPSAKES) if isinstance(report, dict) else None
    if not isinstance(rows, list) or not isinstance(ruleset, Keepsakes):
        return [], []
    deltas: list[StateDelta] = []
    refused: list[tuple[object, str]] = []
    for row in rows:
        info = row if isinstance(row, dict) else {}
        try:
            named = ruleset.name_keepsake(info.get("from"), info.get("item"), state.to_json())
            for delta in named:  # so a second row for the same person finds it named
                state = apply_delta(state, delta)
        except (IntentError, DeltaError) as why:
            refused.append((row, str(why)))
        else:
            deltas += named
    return deltas, refused
