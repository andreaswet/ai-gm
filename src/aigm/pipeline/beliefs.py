"""What people believe after the player lies to them (D-088, issue #310).

The extractor reports ``lied_to`` when the player tells a present character something
about themselves or events that the narration shows isn't true, such as a false name.
Code keeps the claim on that person's ``believes`` list (code-only, at most ``MOST``,
oldest dropped), which is listed only under them in People here (D-070), so they act on
it. When they find out (the act "lie or theft found out", D-067), code clears the list:
once caught, they stop believing the player's other stories too.

An NPC lying to the player stays in their hidden notes and promise intent (D-079).
"""

from __future__ import annotations

from collections.abc import Collection

from aigm.core import GameState
from aigm.ruleset import JSON, StateDelta

BELIEVES = "believes"
MOST = 5
CLAIM_LIMIT = 15
FOUND_OUT = "lie or theft found out"

LIED_TO_SCHEMA: JSON = {
    "type": "array",
    "description": "Untrue things the player told a present character this turn.",
    "items": {
        "type": "object",
        "required": ["id", "claim"],
        "properties": {"id": {"type": "string"}, "claim": {"type": "string"}},
    },
}


def beliefs(state: GameState, eid: str) -> list[JSON]:
    value = state.entities[eid].attrs.get(BELIEVES) if eid in state.entities else None
    return [b for b in value if isinstance(b, dict)] if isinstance(value, list) else []


def belief_deltas(
    report: object, acts: object, state: GameState, pcs: Collection[str], turn: int
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """Code's changes to what people believe: claims cleared by a lie found out in ``acts``
    (the turn's checked acts report), then this turn's new claims. Rejected rows with why."""
    data = report if isinstance(report, dict) else {}
    rows = data.get("lied_to", [])
    bad: list[tuple[object, str]] = []
    if not isinstance(rows, list):
        bad.append((rows, "lied_to must be a list"))
        rows = []
    found = acts.get("acts") if isinstance(acts, dict) else None
    lists: dict[str, list[JSON]] = {
        str(act["id"]): []
        for act in (found if isinstance(found, list) else [])
        if isinstance(act, dict)
        and act.get("kind") == FOUND_OUT
        and isinstance(act.get("id"), str)
        and beliefs(state, act["id"])
    }
    here = set(state.scene.present)
    for row in rows:
        info = row if isinstance(row, dict) else {}
        eid, claim = info.get("id"), info.get("claim")
        entity = state.entities.get(eid) if isinstance(eid, str) else None
        words = claim.split() if isinstance(claim, str) else []
        if entity is None or entity.kind != "character" or eid in pcs or eid not in here:
            bad.append((row, "a lie is told to a non-player character present"))
        elif entity.attrs.get("dead") is True:
            bad.append((row, "the dead believe nothing"))
        elif not words or len(words) > CLAIM_LIMIT:
            bad.append((row, f"claim must be one line of at most {CLAIM_LIMIT} words"))
        else:
            assert isinstance(eid, str)
            held = lists.setdefault(eid, beliefs(state, eid))
            text = " ".join(words)
            held[:] = [b for b in held if b.get("claim") != text]
            held.append({"claim": text, "turn": turn})
            del held[:-MOST]
    deltas = [
        StateDelta("set", eid, BELIEVES, held)
        for eid, held in sorted(lists.items())
        if held != beliefs(state, eid)
    ]
    return deltas, bad


def belief_lines(state: GameState, eid: str) -> list[str]:
    """Under a present person: the player's untrue claims they still believe."""
    return [
        f"believes what the player told them (untrue): {b['claim']}" for b in beliefs(state, eid)
    ]
