"""Things the story puts in the party's way, kept by code (D-192).

When the narration puts something between the party and a way on (a guard at a gate, a
locked door, a drop), the extractor reports it under ``in_the_way``: ``what`` it is, what
would get ``past`` it, the place it ``bars``, picked from the saved places nearby or ``new``
(D-301), and optionally ``who`` holds it. Code keeps it on the party's place under
``in_the_way``, which only code writes, beside the place's tasks, and refuses a move past
it as it does for a task that blocks the way on (D-179).

It opens only by code: the intent step names the obstacle the player works at and ``how``
the action meets it (``roll``, ``met`` or ``no``); a roll that succeeded opens it at once, a
met condition when the turn ends, unless code refused what was to change hands. One held
by someone opens when they are dead.
"""

from __future__ import annotations

import re
from collections.abc import Collection

from aigm.core import GameState, entity_title
from aigm.ruleset import JSON, StateDelta

BARRIERS = "in_the_way"
OBSTACLE = "obstacle"
OBSTACLE_ROLLED = "obstacle_roll"
"""Set on a resolution's details when the action that worked at an obstacle rolled dice."""
OPEN_MAX = 3
"""The most open obstacles a place keeps."""
KEPT = 8
"""The most rows a place keeps, open or dealt with; the oldest dealt with go first."""
WHAT_WORDS = 10
PAST_WORDS = 15
NEW = "new"
"""What an obstacle ``bars`` when the way it shuts leads to no saved place (D-301)."""
NEARBY_MAX = 20
"""The most saved places offered for ``bars``."""
HOWS = ("roll", "met", "no")

BARRIER_SCHEMA: JSON = {
    "type": "array",
    "description": "What the narration put between the party and a way on.",
    "items": {
        "type": "object",
        "required": ["what", "past"],
        "properties": {
            "what": {"type": "string"},
            "past": {"type": "string"},
            "bars": {"type": "string"},
            "who": {"type": "string"},
        },
    },
}


def nearby(state: GameState) -> list[str]:
    """The saved places an obstacle here may shut the way to, nearest first: those inside
    the party's place, those beside it, and so on out to the regions, then those inside one
    of these, for an obstacle met where the party arrives this turn."""
    chain = [p.id for p in state.place_chain(state.scene.location)]
    places = [e for e in state.entities.values() if e.kind == "place" and e.id not in chain]
    found = [e.id for around in (*chain, None) for e in places if e.attrs.get("inside") == around]
    found += [e.id for around in found for e in places if e.attrs.get("inside") == around]
    return list(dict.fromkeys(found))[:NEARBY_MAX]


def barrier_schema(state: GameState) -> JSON:
    """``BARRIER_SCHEMA`` for this turn: ``bars`` is asked for, as one of the places nearby."""
    item = BARRIER_SCHEMA["items"]
    bars = {"enum": [*nearby(state), NEW]}
    return {
        **BARRIER_SCHEMA,
        "items": {
            **item,
            "required": [*item["required"], "bars"],
            "properties": {**item["properties"], "bars": bars},
        },
    }


def _rows(state: GameState, place: str | None) -> list[JSON]:
    held = state.entities.get(place or "")
    rows = held.attrs.get(BARRIERS) if held is not None else None
    return [dict(r) for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def open_barriers(state: GameState) -> list[tuple[str, JSON]]:
    """The open obstacles at the party's place and the places it is inside."""
    return [
        (place.id, row)
        for place in state.place_chain(state.scene.location)
        for row in _rows(state, place.id)
        if row.get("status") == "open"
    ]


def obstacle_schema(state: GameState) -> JSON | None:
    """The intent's ``obstacle`` field while one is open here, else ``None``."""
    ids = [row["id"] for _, row in open_barriers(state)]
    if not ids:
        return None
    return {
        OBSTACLE: {
            "type": "object",
            "description": "Only when the player's action tries to get past one of the "
            "things in the way this turn.",
            "required": ["id", "how"],
            "properties": {"id": {"enum": ids}, "how": {"enum": list(HOWS)}},
        }
    }


def barrier_lines(state: GameState) -> str:
    """For the intent and the narrator: each open obstacle here."""
    lines = []
    for _, row in open_barriers(state):
        barred = state.entities.get(row.get("bars") or "")
        where = entity_title(barred.attrs) if barred is not None else None
        line = f"- {row['id']}: {row['what']}; it bars {where or 'the way to somewhere new'}"
        lines.append(f"{line}; what gets past it: {row['past']}")
    return "\n".join(lines)


def _line(value: object, limit: int) -> str | None:
    words = value.split() if isinstance(value, str) else []
    return " ".join(words) if words and len(words) <= limit else None


def barrier_deltas(
    report: object, state: GameState, pcs: Collection[str]
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """Code's changes from the extractor's ``in_the_way``, and the refused rows with why.
    Run after the scene's move, so an obstacle lies where the party ended the turn."""
    data = report if isinstance(report, dict) else {}
    found = data.get(BARRIERS, [])
    here = state.scene.location
    if not isinstance(found, list):
        return [], [(found, f"{BARRIERS} must be a list")]
    if not found:
        return [], []
    if here not in state.entities:
        return [], [(found, "the party is at no saved place")]
    rows = _rows(state, here)
    inside = {p.id for p in state.place_chain(here)}
    bad: list[tuple[object, str]] = []
    for row in found:
        info = row if isinstance(row, dict) else {}
        what, past = _line(info.get("what"), WHAT_WORDS), _line(info.get("past"), PAST_WORDS)
        bars, who = info.get("bars"), info.get("who")
        bars = None if bars == NEW else bars
        eid = re.sub(r"[^a-z0-9]+", "_", (what or "").lower()).strip("_")[:40]
        barred = state.entities.get(bars) if isinstance(bars, str) else None
        if what is None or not eid:
            bad.append((row, f"what must be one line of at most {WHAT_WORDS} words"))
        elif past is None:
            bad.append((row, f"past must be one line of at most {PAST_WORDS} words"))
        elif bars is not None and (barred is None or barred.kind != "place" or bars in inside):
            bad.append((row, "bars must be a saved place the party is not in"))
        elif who is not None and (who not in state.scene.present or who in pcs):
            bad.append((row, "who must be someone present who is not in the party"))
        elif any(r.get("id") == eid for r in rows):
            bad.append((row, "already kept here"))
        elif len([r for r in rows if r.get("status") == "open"]) >= OPEN_MAX:
            bad.append((row, f"a place keeps at most {OPEN_MAX} open obstacles"))
        else:
            new = {"id": eid, "what": what, "past": past, "status": "open"}
            rows.append(
                {**new, **({"bars": bars} if bars else {}), **({"who": who} if who else {})}
            )
    if rows == _rows(state, here):
        return [], bad
    done = [r for r in rows if r.get("status") != "open"]
    drop = {id(r) for r in done[: max(len(rows) - KEPT, 0)]}
    kept = [r for r in rows if id(r) not in drop]
    return [StateDelta("set", here, BARRIERS, kept)], bad


def _closed(state: GameState, place: str, eid: str) -> StateDelta:
    rows = [{**r, "status": "done"} if r.get("id") == eid else r for r in _rows(state, place)]
    return StateDelta("set", place, BARRIERS, rows)


def _answer(data: object, state: GameState) -> tuple[str, JSON, object] | None:
    answer = data.get(OBSTACLE) if isinstance(data, dict) else None
    if not isinstance(answer, dict):
        return None
    return next(
        ((p, r, answer.get("how")) for p, r in open_barriers(state) if r["id"] == answer.get("id")),
        None,
    )


def met_deltas(data: object, state: GameState, rolled: bool | None) -> tuple[list[StateDelta], str]:
    """The intent's ``obstacle`` answer, checked: the deltas that open the way and the
    narrator's line. ``rolled`` is the success of the action's own roll, or ``None`` when
    nothing was rolled: ``roll`` opens the way only after a roll that succeeded. ``met`` is
    only a claim here and opens nothing: see ``claimed_deltas``."""
    found = _answer(data, state)
    if found is None:
        return [], ""
    place, row, how = found
    if how == "roll" and rolled is True:
        line = f"\nThe party gets past what was in the way ({row['what']}): the way is open."
        return [_closed(state, place, row["id"])], line
    if how == "met":
        return [], (
            f"\nThe party does what it takes to get past what is in the way ({row['what']}): "
            "show it done and the way opening. They go on past it on their next turn, not "
            "this one."
        )
    return [], (
        f"\nThe party does not get past what is in the way ({row['what']}) this turn. "
        "Tell why, and what it would take."
    )


def claimed_deltas(data: object, state: GameState, refused: bool) -> list[StateDelta]:
    """An obstacle the intent said the action ``met``, opened when the turn's changes are
    in: never when code ``refused`` what the party was to hand over or take, so a toll
    that was not paid opens no gate."""
    found = _answer(data, state)
    if found is None or found[2] != "met" or refused:
        return []
    return [_closed(state, found[0], found[1]["id"])]


def gone_deltas(state: GameState) -> list[StateDelta]:
    """An obstacle someone holds opens when they are dead, at the party's place and the
    places it is inside."""
    deltas: list[StateDelta] = []
    for place in state.place_chain(state.scene.location):
        rows = _rows(state, place.id)
        changed = False
        for row in rows:
            who = state.entities.get(row.get("who") or "")
            if row.get("status") == "open" and "who" in row:
                if who is None or who.attrs.get("dead") is True:
                    row["status"], changed = "done", True
        if changed:
            deltas.append(StateDelta("set", place.id, BARRIERS, rows))
    return deltas


def barrier_refusal(before: GameState, now: GameState, to: str) -> str | None:
    """Why the party can't move to ``to``: an open obstacle where the turn began (D-192).
    ``now`` holds this turn's changes, so one dealt with this turn bars nothing. One that
    names a place bars that place and all inside it; another bars only the way to a place
    not saved when the turn began (D-301)."""
    if to not in now.entities:
        return None
    goes = {p.id for p in now.place_chain(to)}
    for place in before.place_chain(before.scene.location):
        for row in _rows(now, place.id):
            if row.get("status") != "open":
                continue
            unseen = to not in before.entities and place.id not in goes
            if row["bars"] in goes if "bars" in row else unseen:
                past = f"; what gets past it: {row['past']}" if row.get("past") else ""
                return f"something is in the way: {row['what']}{past}"
    return None
