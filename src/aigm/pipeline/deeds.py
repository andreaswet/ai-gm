"""What people remember the player for (D-273, #991).

A big act toward someone (a real help or harm, a betrayal) is kept with that person: the deed
in a few plain words, where and when. The score from D-067 stays underneath; what the player
meets is the memory. The narrator may let someone act on each memory once, and code marks it."""

from __future__ import annotations

from collections.abc import Collection, Iterable
from string import Template

from aigm.core import GameState
from aigm.core.names import entity_title
from aigm.pipeline.appointments import QUOTE_LIMIT, _quoted
from aigm.pipeline.deaths import dead
from aigm.pipeline.relations import ACTS, BIG, WHAT_WORDS
from aigm.ruleset import JSON, StateDelta

REMEMBERS = "remembers"
"""A person's memories of the player: ``{"what", "good", "place", "at", "turn", "repaid"}``, and
in a party of several heroes ``hero``, who did it."""
SHOWN = 6
"""The most memories of one person a prompt gets. All are kept (D-375)."""
KEPT = 6
"""The most memories captains keep of each other. A repaid one goes first, then the oldest."""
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


def fitting(state: GameState, rows: list[JSON], limit: int = SHOWN) -> list[JSON]:
    """The ``limit`` memories that fit the moment, oldest first: those not settled, then those
    from the place the party is at, then the newest."""
    here = {p.id for p in state.place_chain(state.scene.location)}
    order = sorted(
        range(len(rows)),
        key=lambda n: (bool(rows[n].get("repaid")), rows[n].get("place") not in here, -n),
    )
    return [rows[n] for n in sorted(order[:limit])]


def with_memory(old: Iterable[JSON], new: JSON) -> list[JSON]:
    """``old`` and ``new``, at most :data:`KEPT`."""
    rows = [*old]
    if len(rows) >= KEPT:
        rows.remove(next((m for m in rows if m.get("repaid")), rows[0]))
    return [*rows, new]


def memory_deltas(
    counted: Iterable[JSON], state: GameState, turn: int, hero: str | None = None
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """A memory for each big act among ``counted``, the acts ``priced_acts`` accepted (one a
    person at most), and the big acts reported without words. ``hero`` is who acted, when
    the party has more than one."""
    deltas: list[StateDelta] = []
    bad: list[tuple[object, str]] = []
    for row in counted:
        eid, kind = row["id"], row["kind"]
        if kind not in BIG or row["witness"] != "seen":
            continue
        what = " ".join(str(row.get("what") or "").split())
        if not what or len(what.split()) > WHAT_WORDS:
            bad.append((row, f"a big act needs what was done, in at most {WHAT_WORDS} words"))
            continue
        place = state.scene.location
        new = {"what": what, "good": ACTS[kind] > 0, "at": state.clock, "turn": turn}
        if place in state.entities:
            new["place"] = place
        if hero in state.entities:
            new["hero"] = hero
        kept = [*memories(state, eid), new]
        deltas.append(StateDelta("set", eid, REMEMBERS, kept))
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


def hero_name(state: GameState, memory: JSON) -> str:
    """Which of several heroes the memory is of, or "the player"."""
    hero = state.entities.get(memory.get("hero") or "")
    return (entity_title(hero.attrs) if hero is not None else None) or "the player"


def memory_lines(state: GameState, eid: str) -> list[str]:
    """What the person remembers, for the narrator's people brief."""
    lines = []
    for m in fitting(state, memories(state, eid)):
        place = state.entities.get(m.get("place") or "")
        where = f" (at {entity_title(place.attrs)})" if place is not None else ""
        whom = f" of {hero_name(state, m)}" if m.get("hero") else ""
        lines.append(
            f'remembers{whom}: "{m["what"]}"{where}' + (", repaid" if m.get("repaid") else "")
        )
    return lines
