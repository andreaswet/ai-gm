"""A setting pack's hidden plan that moves on the calendar (D-144, issue #638).

The plan lives in the pack, never in game state: who wants what and why, moves on set
days of the game clock, and clues at places. Code keeps only which moves are done, which
the party saw and which news it heard, on the campaign record under ``plan``.

- **Days, not turns.** Before each brief, every move whose day (counted from Day 1, in the
  ruleset's largest clock unit) has come is marked done. A move at the party's place, and
  the final move wherever the party is, comes "live": the narrator is offered it until the
  extractor reports it shown or the party leaves.
- **Elsewhere.** A done move leaves its trace on its place, which the narrator sees there,
  and becomes news a person present may tell; the extractor marks it heard.
- **Quiet scenes** (D-071) hold it back: the narrator is told to leave it out of a quiet
  scene unless the player raises it, and it stays offered.
- The narrator sees only what code released: clues where the party is, done moves, and
  who is behind them once a move is out. Never the whole plan.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from string import Template

from aigm.core import CAMPAIGN_TARGET, GameState, display_name, entity_title
from aigm.ruleset import JSON, ClockUnit, StateDelta

PLAN = "plan"


@dataclass(frozen=True)
class Move:
    id: str
    day: int
    place: str
    what: str
    trace: str
    final: bool = False


@dataclass(frozen=True)
class Clue:
    place: str
    text: str


@dataclass(frozen=True)
class Plan:
    who: str
    """Who wants what, and why."""
    moves: tuple[Move, ...]
    clues: tuple[Clue, ...] = ()


@dataclass(frozen=True)
class Offer:
    """What the brief released this turn, for the extractor's fields."""

    live: tuple[str, ...] = ()
    news: str | None = None


def _record(state: GameState) -> JSON:
    record = (state.campaign or {}).get(PLAN)
    record = record if isinstance(record, dict) else {}
    return {k: list(record.get(k, [])) for k in ("done", "live", "shown", "heard")}


def _set(state: GameState, record: JSON) -> StateDelta:
    return StateDelta("set", CAMPAIGN_TARGET, "", {**(state.campaign or {}), PLAN: record})


def _chain(state: GameState) -> set[str]:
    return {p.id for p in state.place_chain(state.scene.location)}


def today(state: GameState, units: tuple[ClockUnit, ...]) -> int:
    """The day number as the clock shows it: Day 1 at the start."""
    return state.clock // units[-1].size + 1


def plan_upkeep(
    state: GameState, plan: Plan | None, units: tuple[ClockUnit, ...]
) -> list[StateDelta]:
    """Mark the moves whose day has come as done: live when the party is there, or for the
    final move wherever the party is. A live move the party left is live no more."""
    if plan is None or not units:
        return []
    record, here, now = _record(state), _chain(state), today(state, units)
    by_id = {m.id: m for m in plan.moves}
    for move in plan.moves:
        if move.id not in record["done"] and move.day <= now:
            record["done"].append(move.id)
            if move.final or move.place in here:
                record["live"].append(move.id)
    record["live"] = [
        mid
        for mid in record["live"]
        if mid in by_id and (by_id[mid].final or by_id[mid].place in here)
    ]
    return [_set(state, record)] if record != _record(state) else []


def _name(state: GameState, pid: str) -> str:
    place = state.entities.get(pid)
    return display_name(pid, entity_title(place.attrs) if place else None)


def plan_brief(
    state: GameState, plan: Plan | None, tellers: Collection[str], guide: str
) -> tuple[str, Offer]:
    """Narrator context: the moves happening here, traces of done moves where the party is,
    one piece of news someone present may tell, and clues here; after ``guide``."""
    if plan is None:
        return "", Offer()
    record, here = _record(state), _chain(state)
    done = [m for m in plan.moves if m.id in record["done"]]
    live = [m for m in done if m.id in record["live"] and m.id not in record["shown"]]
    lines = []
    for move in live:
        line = f"- Happening now ({move.id}): {move.what}"
        if move.final:
            line += (
                " This is where it comes to a head, here or on the party's way. Give the "
                "player a hard choice; never decide it for them."
            )
        lines.append(line)
    lines += [
        f"- At {_name(state, m.place)}, left behind: {m.trace}"
        for m in done
        if m.place in here and m not in live
    ]
    news = next(
        (m for m in done if m.place not in here and m.id not in record["heard"] and m not in live),
        None,
    )
    if news is not None and (state.fight or not tellers):
        news = None
    if news is not None:
        lines.append(
            f"- News someone present may tell, if it fits ({news.id}): at "
            f"{_name(state, news.place)}, {news.trace}"
        )
    if lines:
        lines.insert(0, f"- Behind it: {plan.who}")
    lines += [f"- A clue here: {c.text}" for c in plan.clues if c.place in here]
    if not lines:
        return "", Offer()
    offer = Offer(tuple(m.id for m in live), news.id if news else None)
    return f"\n{Template(guide).safe_substitute()}\n" + "\n".join(lines), offer


def plan_schemas(offer: Offer, plan: Plan | None) -> JSON:
    """The extractor's fields for what the brief released this turn, each ID with its text
    so the extractor can tell which one the narration showed."""
    fields: JSON = {}
    moves = {m.id: m for m in plan.moves} if plan else {}
    if offer.live:
        shown = "; ".join(f"{mid}: {moves[mid].what}" for mid in offer.live if mid in moves)
        fields["plan_shown"] = {
            "type": "array",
            "description": f"Moves of the hidden plan the narration showed happening ({shown}).",
            "items": {"enum": list(offer.live)},
        }
    if offer.news and offer.news in moves:
        news = f"{offer.news}: {moves[offer.news].trace}"
        fields["plan_heard"] = {
            "type": "array",
            "description": f"News of the hidden plan a person present told the party ({news}).",
            "items": {"enum": [offer.news]},
        }
    return fields


def plan_deltas(
    report: object, state: GameState, offer: Offer
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """Moves shown and news heard, as the extractor reports them, checked against what the
    brief offered."""
    data = report if isinstance(report, dict) else {}
    record, bad = _record(state), []
    for key, allowed, into in (
        ("plan_shown", offer.live, "shown"),
        ("plan_heard", (offer.news,) if offer.news else (), "heard"),
    ):
        rows = data.get(key, [])
        for row in rows if isinstance(rows, list) else [rows]:
            if row not in allowed:
                bad.append((row, f"{key} names only what the brief offered this turn"))
            elif row not in record[into]:
                record[into].append(row)
    return ([_set(state, record)] if record != _record(state) else []), bad
