"""What a captured ship carries: the GM picks it, code counts it (D-264, issue #896).

While a captured ship's cargo is unknown, the narrator is asked to show what is in the hold and
the extractor reports it in ``cargo_found``. The ruleset checks the goods against the ship's
own number of slots.
"""

from __future__ import annotations

from string import Template

from aigm.core import GameState
from aigm.ruleset import JSON, CargoHolds, StateDelta

CARGO = "cargo_found"
CARGO_SCHEMA: JSON = {
    "type": "array",
    "description": "Every kind of goods in the captured ship's hold, as the narration shows "
    "it. Where it shows too little, pick goods that suit the ship, whose she is and where she "
    "was bound. Goods only, never people. An empty list when her hold is empty.",
    "items": {
        "type": "object",
        "required": ["goods", "slots"],
        "properties": {
            "goods": {"type": "string", "description": "What it is, in one to four plain words."},
            "slots": {"type": "integer", "description": "How many cargo slots it fills."},
        },
    },
}


def hold_prompt(state: GameState, ruleset: object, guide: str) -> str:
    """``guide`` for the captured ship whose cargo is still unknown, or nothing."""
    waits = ruleset.hold_to_fill(state.to_json()) if isinstance(ruleset, CargoHolds) else None
    if waits is None:
        return ""
    return "\n" + Template(guide).substitute(name=waits.name, kind=waits.kind, slots=waits.slots)


def cargo_deltas(
    report: object, state: GameState, ruleset: object
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """The goods reported this turn, laid in the captured ship's hold, and what was refused."""
    rows = report.get(CARGO) if isinstance(report, dict) else None
    if not isinstance(rows, list) or not isinstance(ruleset, CargoHolds):
        return [], []
    deltas, refused = ruleset.fill_hold(state.to_json(), rows)
    return deltas, [(rows, why) for why in refused]
