"""What people remember the player for (D-273, #991).

A big act toward someone (a real help or harm, a betrayal) is kept with that person: the deed
in a few plain words, where and when. The score from D-067 stays underneath; what the player
meets is the memory. The narrator may let someone act on each memory once, and code marks it."""

from __future__ import annotations

from collections.abc import Collection
from string import Template

from aigm.core import GameState
from aigm.core.names import entity_title
from aigm.pipeline.appointments import QUOTE_LIMIT, _quoted
from aigm.pipeline.deaths import dead
from aigm.pipeline.relations import ACTS, BIG, WHAT_WORDS, price, relationship, start
from aigm.ruleset import JSON, StateDelta

REMEMBERS = "remembers"
"""A person's memories of the player: ``{"what", "good", "place", "at", "turn", "repaid"}``."""
KEPT = 6
"""The most memories a person keeps. A repaid one goes first, then the oldest."""
RIPE = 5
"""Turns before a memory comes back, so nobody pays back what just happened."""

REPAID = "repaid"
REPAID_SCHEMA: JSON = {
    "type": "array",
    "description": "People who this turn paid the player back for the deed the brief said they "
    f"remember, with a quote of at most {QUOTE_LIMIT} words from the narration that shows it.",
    "items": {
        "type": "object",
        "required": ["id", "quote"],
        "properties": {"id": {"type": "string"}, "quote": {"type": "string"}},
    },
}


def memories(state: GameState, eid: str) -> list[JSON]:
    rows = state.entities[eid].attrs.get(REMEMBERS)
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def memory_deltas(
    report: object, state: GameState, felt: Collection[StateDelta], turn: int
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """A memory for each big act this turn that counted, and big acts reported without
    words. ``felt`` are the relationship changes code made from the same acts."""
    rows = report.get("acts") if isinstance(report, dict) else None
    deltas: list[StateDelta] = []
    bad: list[tuple[object, str]] = []
    moved = {d.target for d in felt}
    for row in rows if isinstance(rows, list) else []:
        info = row if isinstance(row, dict) else {}
        eid, kind = info.get("id"), info.get("kind")
        if kind not in BIG or info.get("witness") != "seen" or eid not in moved:
            continue
        moved.discard(eid)  # only their first act this turn counted
        rel = relationship(state, eid) or start("curious") or {}
        if not price(rel, kind, "seen")[0]:
            continue  # the same kindness again
        what = " ".join(str(info.get("what") or "").split())
        if not what or len(what.split()) > WHAT_WORDS:
            bad.append((row, f"a big act needs what was done, in at most {WHAT_WORDS} words"))
            continue
        place = state.scene.location
        new = {"what": what, "good": ACTS[kind] > 0, "at": state.clock, "turn": turn}
        if place in state.entities:
            new["place"] = place
        old = memories(state, eid)
        if len(old) >= KEPT:
            old.remove(next((m for m in old if m.get("repaid")), old[0]))
        deltas.append(StateDelta("set", eid, REMEMBERS, [*old, new]))
    return deltas, bad


def due(state: GameState, pcs: Collection[str], turn: int) -> tuple[str, JSON] | None:
    """The one memory that may be repaid this turn: the oldest ripe one of anybody present."""
    ripe = [
        (m.get("turn", 0), eid, m)
        for eid in state.scene.present
        if eid in state.entities and eid not in pcs and not dead(state, eid)
        for m in memories(state, eid)
        if not m.get("repaid") and turn - m.get("turn", 0) >= RIPE
    ]
    found = min(ripe, key=lambda r: r[:2], default=None)
    return (found[1], found[2]) if found else None


def due_brief(state: GameState, found: tuple[str, JSON] | None, template: str) -> str:
    if found is None:
        return ""
    eid, memory = found
    how = "a good turn" if memory.get("good") else "a wrong"
    return "\n" + Template(template).safe_substitute(
        name=entity_title(state.entities[eid].attrs) or eid, id=eid, what=memory["what"], how=how
    )


def repaid_deltas(
    report: object, state: GameState, found: tuple[str, JSON] | None, narration: str
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """The offered memory marked repaid, when the narration's own words show it."""
    rows = report.get(REPAID) if isinstance(report, dict) else None
    bad: list[tuple[object, str]] = []
    for row in rows if isinstance(rows, list) else []:
        info = row if isinstance(row, dict) else {}
        if found is None or info.get("id") != found[0]:
            bad.append((row, f"{REPAID} names only the person the brief offered"))
        elif not _quoted(info.get("quote"), narration):
            bad.append((row, "the quote must be words from the narration"))
        else:
            eid, memory = found
            kept = [{**m, "repaid": True} if m == memory else m for m in memories(state, eid)]
            return [StateDelta("set", eid, REMEMBERS, kept)], bad
    return [], bad


def memory_lines(state: GameState, eid: str) -> list[str]:
    """What the person remembers, for the narrator's people brief."""
    lines = []
    for m in memories(state, eid):
        place = state.entities.get(m.get("place") or "")
        where = f" (at {entity_title(place.attrs)})" if place is not None else ""
        lines.append(f'remembers: "{m["what"]}"{where}' + (", repaid" if m.get("repaid") else ""))
    return lines
