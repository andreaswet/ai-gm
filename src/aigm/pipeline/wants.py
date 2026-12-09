"""People get a new want when theirs comes true or becomes impossible (D-089, issue #314).

The extractor reports ``want_resolved`` for a character whose sheet has ``wants``: the
``outcome`` (fulfilled or impossible), a short ``reason`` from the story, and the
required ``new_want``, within the sheet's word limit for ``wants`` (D-068). Code sets the
new want and moves the old one, with the turn and outcome, to the hidden ``past_wants``
list, as a group's ``past_goals`` (D-080). A row without a usable new want changes nothing.
"""

from __future__ import annotations

from collections.abc import Collection

from aigm.core import GameState
from aigm.pipeline.people import HIDDEN, SHEET
from aigm.ruleset import JSON, StateDelta

PAST_WANTS = "past_wants"
OUTCOMES = ("fulfilled", "impossible")
REASON_LIMIT = 25

WANT_RESOLVED_SCHEMA: JSON = {
    "type": "array",
    "description": "Characters whose want came true or became impossible this turn.",
    "items": {
        "type": "object",
        "required": ["id", "outcome", "reason", "new_want"],
        "properties": {
            "id": {"type": "string"},
            "outcome": {"enum": list(OUTCOMES)},
            "reason": {"type": "string"},
            "new_want": {"type": "string"},
        },
    },
}


def _line(value: object, limit: int) -> str | None:
    words = value.split() if isinstance(value, str) else []
    return " ".join(words) if words and len(words) <= limit else None


def want_deltas(
    report: object, state: GameState, pcs: Collection[str], turn: int
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """Code's changes from ``want_resolved``, and the rejected rows with why. A person's
    want changes at most once a turn."""
    data = report if isinstance(report, dict) else {}
    rows = data.get("want_resolved", [])
    if not isinstance(rows, list):
        return [], [(rows, "want_resolved must be a list")]
    deltas: list[StateDelta] = []
    bad: list[tuple[object, str]] = []
    done: set[str] = set()
    for row in rows:
        info = row if isinstance(row, dict) else {}
        eid = info.get("id")
        entity = state.entities.get(eid) if isinstance(eid, str) else None
        sheet = entity.attrs.get(SHEET) if entity is not None else None
        old = sheet.get("wants") if isinstance(sheet, dict) else None
        new = _line(info.get("new_want"), HIDDEN["wants"])
        reason = _line(info.get("reason"), REASON_LIMIT)
        if entity is None or entity.kind != "character" or eid in pcs or not isinstance(old, str):
            bad.append((row, "only a character whose sheet has wants can resolve one"))
        elif eid in done:
            bad.append((row, "their want already changed this turn"))
        elif info.get("outcome") not in OUTCOMES:
            bad.append((row, f"outcome must be one of {', '.join(OUTCOMES)}"))
        elif reason is None:
            bad.append((row, f"reason must be one line of at most {REASON_LIMIT} words"))
        elif new is None or new == old:
            bad.append((row, f"a new want of at most {HIDDEN['wants']} words is required"))
        else:
            assert isinstance(eid, str) and entity is not None
            done.add(eid)
            past = entity.attrs.get(PAST_WANTS)
            history = [*(past if isinstance(past, list) else [])]
            history.append(
                {"want": old, "turn": turn, "outcome": info["outcome"], "reason": reason}
            )
            deltas.append(StateDelta("set", eid, f"{SHEET}.wants", new))
            deltas.append(StateDelta("set", eid, PAST_WANTS, history))
    return deltas, bad
