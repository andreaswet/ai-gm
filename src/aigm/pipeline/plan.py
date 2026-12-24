"""A setting pack's hidden plan that moves on the calendar (D-144, issue #638).

The plan lives in the pack, never in game state: who wants what and why, moves on set
days of the game clock, and clues at places. Code keeps only which moves are done, which
the party saw and which news it heard, on the campaign record under ``plan``.

- **Days, not turns.** Before each brief, every move whose day (counted from Day 1, in the
  ruleset's largest clock unit) has come is marked done. A move at the party's place, and
  the final move wherever the party is, comes "live": the narrator is offered it until the
  extractor reports it shown or the party leaves. One that is not the final move counts as
  shown after two turns on offer that were neither quiet nor in a fight, so a report that
  missed it can't have the narrator replay it again and again (#836, D-211).
- **Elsewhere.** A done move leaves its trace on its place, which the narrator sees there,
  and becomes news a person present may tell; the extractor marks it heard.
- **Quiet scenes** (D-071) hold it back: the narrator is told to leave it out of a quiet
  scene unless the player raises it, and it stays offered.
- The narrator sees only what code released: clues where the party is, done moves, and
  who is behind them once a move is out. Never the whole plan.

A move may change people (D-332): who dies in it and who goes where. Code does that when the
move happens without the party; when they are there, the story decides. A move that needs
someone who is dead, or follows one that never came, is stopped and never happens.

A campaign may run several plans at once (D-195): the pack's, and the plans the prep step
wrote, kept on the campaign record under ``plans``. Each is an ``adventure`` or a slower
``campaign`` threat. Code marks a plan ended when its foe is dead (beaten) or its final move
was shown (it came to a head). A written adventure plan whose final day passed without the
party moves up to the campaign layer instead of vanishing; a campaign plan whose final day
passed without the party ended with the other side winning.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import dataclass
from string import Template

from aigm.core import CAMPAIGN_TARGET, GameState, apply_delta, display_name, entity_title
from aigm.pipeline.deaths import dead, died_deltas
from aigm.pipeline.extraction import HOME, LAST_PLACE
from aigm.pipeline.pace import FULL, OFF, held_days, pace
from aigm.ruleset import JSON, STAYS, ClockUnit, StateDelta

PLAN = "plan"
PLANS = "plans"
"""The campaign record's key for plans the prep step wrote (D-195)."""
ADVENTURE = "adventure"
CAMPAIGN = "campaign"
LAYERS = (ADVENTURE, CAMPAIGN)
PACK = "pack"
"""The ID of a setting pack's own plan."""
BEATEN, HEAD, WON = "beaten", "came to a head", "won"
"""How a plan ended: its foe died or its final move was stopped, its final move was shown,
or its final day passed."""


@dataclass(frozen=True)
class Move:
    id: str
    day: int
    place: str
    what: str
    trace: str
    final: bool = False
    needs: tuple[str, ...] = ()
    """Who must be alive for it to happen, besides those in ``dies`` and ``goes`` (D-332)."""
    after: str | None = None
    """An earlier move it follows from: if that one was stopped, so is this."""
    dies: tuple[str, ...] = ()
    goes: tuple[tuple[str, str], ...] = ()
    """People and the place each is at from then on."""

    @property
    def changed(self) -> tuple[str, ...]:
        """The people it changes."""
        return (*self.dies, *(who for who, _ in self.goes))

    def to_json(self) -> JSON:
        row: JSON = {"id": self.id, "day": self.day, "place": self.place}
        row |= {"what": self.what, "trace": self.trace}
        return row | ({"final": True} if self.final else {})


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
    id: str = PACK
    layer: str = ADVENTURE
    foe: str | None = None
    """The character behind it, when the game holds one: the plan is beaten when they die."""
    grew_from: tuple[str, ...] = ()
    """IDs of what it grew out of: an earlier plan, an enemy made, a group hurt (D-195)."""
    kind: tuple[str, ...] = ()
    """An adventure's kind, one word per list in ``prep.KINDS``, for variety (D-195)."""

    def to_json(self) -> JSON:
        return {
            "id": self.id,
            "layer": self.layer,
            "who": self.who,
            "foe": self.foe,
            "grew_from": list(self.grew_from),
            "kind": list(self.kind),
            "moves": [m.to_json() for m in self.moves],
            "clues": [{"place": c.place, "text": c.text} for c in self.clues],
        }

    @classmethod
    def from_json(cls, data: JSON) -> Plan:
        return cls(
            str(data["who"]),
            tuple(
                Move(
                    m["id"], int(m["day"]), m["place"], m["what"], m["trace"], bool(m.get("final"))
                )
                for m in data.get("moves", [])
            ),
            tuple(Clue(c["place"], c["text"]) for c in data.get("clues", [])),
            str(data["id"]),
            data.get("layer", ADVENTURE),
            data.get("foe"),
            tuple(data.get("grew_from", [])),
            tuple(data.get("kind", [])),
        )


def written_plans(state: GameState) -> list[Plan]:
    """The plans the prep step wrote, as kept on the campaign record (D-195)."""
    rows = (state.campaign or {}).get(PLANS)
    return (
        [Plan.from_json(r) for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []
    )


def plans_of(state: GameState, pack: Plan | None) -> tuple[Plan, ...]:
    """Every plan the campaign runs: the pack's first, then the written ones.

    None is written while a pack's plan runs, so one that has not begun in a campaign with
    written plans came with a later version of the pack. It stays out, or every move
    whose day is long past, and every death in it, would come at once (D-332)."""
    written = tuple(written_plans(state))
    if pack is None:
        return written
    record = _record(state)
    begun = {m.id for m in pack.moves} & {*record["done"], *record["stopped"]}
    if written and not begun and pack.id not in record["ended"]:
        return written
    return (pack, *written)


def ended(state: GameState) -> dict[str, str]:
    """How each ended plan ended, by plan ID."""
    return dict(_record(state)["ended"])


def finished(state: GameState) -> dict[str, int]:
    """The turn each adventure ended on, by plan ID: a finished goal (D-159, D-195)."""
    return dict(_record(state)["finished"])


def done_moves(state: GameState) -> set[str]:
    """The IDs of every move whose day has come."""
    return set(_record(state)["done"])


def settled_moves(state: GameState) -> set[str]:
    """Moves that are over: done, and not still about to play out before the party."""
    record = _record(state)
    return {*record["done"]} - ({*record["live"]} - {*record["shown"]})


def live_plans(state: GameState, pack: Plan | None) -> list[Plan]:
    """The plans not yet ended."""
    gone = ended(state)
    return [p for p in plans_of(state, pack) if p.id not in gone]


@dataclass(frozen=True)
class Offer:
    """What the brief released this turn, for the extractor's fields."""

    live: tuple[str, ...] = ()
    news: str | None = None
    lapse: tuple[str, ...] = ()
    """Live moves that count as shown once offered on ``OFFERED_TURNS`` turns: not the
    final one, and only on a turn neither quiet nor in a fight (#836, D-211)."""


OFFERED_TURNS = 2
"""A live move that is not the final one is offered on at most this many turns with no
fight; then it counts as shown, so a missed report can't replay it for good (#836, D-211)."""


def _record(state: GameState) -> JSON:
    record = (state.campaign or {}).get(PLAN)
    record = record if isinstance(record, dict) else {}
    keys = ("done", "live", "shown", "heard", "offered", "stopped")
    kept: JSON = {k: list(record.get(k, [])) for k in keys}
    for key in ("ended", "finished"):
        value = record.get(key)
        kept[key] = dict(value) if isinstance(value, dict) else {}
    return kept


def _stored(record: JSON) -> JSON:
    """The record as saved: no ``ended`` or ``finished`` until a plan has ended, as before
    D-195, and no ``offered`` until a move was offered (#836, D-211) or ``stopped`` until
    one was."""
    late = ("ended", "finished", "offered", "stopped")
    return {k: v for k, v in record.items() if k not in late or v}


def _set(state: GameState, record: JSON, plans: list[JSON] | None = None) -> StateDelta:
    value = {**(state.campaign or {}), PLAN: _stored(record)}
    if plans is not None:
        value[PLANS] = plans
    return StateDelta("set", CAMPAIGN_TARGET, "", value)


def _chain(state: GameState) -> set[str]:
    return {p.id for p in state.place_chain(state.scene.location)}


def today(state: GameState, units: tuple[ClockUnit, ...]) -> int:
    """The day number as the clock shows it: Day 1 at the start."""
    return state.clock // units[-1].size + 1


def plan_day(state: GameState, units: tuple[ClockUnit, ...]) -> int:
    """The day the plans are at, behind the clock's while the plot was held back (D-277)."""
    return today(state, units) - held_days(state)


def _gone(state: GameState, who: str | None, unseen: Sequence[Move]) -> bool:
    """Whether someone is dead, or died in ``unseen`` just now."""
    return who is not None and (
        dead(state, who) or any(who in m.dies and who in _away(state, m.changed) for m in unseen)
    )


def _stopped(state: GameState, move: Move, record: JSON, unseen: Sequence[Move]) -> bool:
    """Whether ``move`` can no longer happen: it follows a stopped one, or needs the dead."""
    return move.after in record["stopped"] or any(
        _gone(state, who, unseen) for who in (*move.needs, *move.changed)
    )


def _away(state: GameState, changed: Iterable[str]) -> set[str]:
    """Those of ``changed`` who live and aren't with the party."""
    alive = {who for who in changed if who in state.entities and not dead(state, who)}
    return alive - {*state.scene.present}


def people_changed(
    state: GameState,
    dies: Sequence[str],
    goes: Sequence[tuple[str, str]],
    cause: str,
    place: str | None = None,
) -> list[StateDelta]:
    """What happened to people without the party: who ``dies``, at ``place`` or where they
    were, and who ``goes`` where. Whoever is with the party is spared."""
    away = _away(state, [*dies, *(who for who, _ in goes)])
    deltas: list[StateDelta] = []
    for who in dies:
        if who in away:
            deltas += died_deltas(state, who, cause, place)
    for who, there in goes:
        if who in away:
            # A companion told to wait (D-282) waits there from now on, not where they were.
            told = (STAYS,) if state.entities[who].attrs.get(STAYS) is not None else ()
            deltas += [StateDelta("set", who, key, there) for key in (HOME, LAST_PLACE, *told)]
    return deltas


def plan_upkeep(
    state: GameState,
    plans: Sequence[Plan],
    units: tuple[ClockUnit, ...],
    ending: Callable[[GameState], list[StateDelta]] | None = None,
) -> list[StateDelta]:
    """Mark the moves whose day has come as done: live when the party is there, or for the
    final move wherever the party is. A live move the party left is live no more, unless
    the plot is off, when it waits where it stood (D-277). Then end
    the plans that are beaten or came to a head, and move up a written adventure plan whose
    final day passed without the party (D-195). A move that happened without the party
    changes the people it names (D-332); while one of them is with the party elsewhere, it
    waits, and so does what follows from it. When the clock jumped, each day is settled
    before the next, so it makes no difference how often this runs. An adventure that has come
    to an ``ending`` (D-337) ends before anything more happens."""
    if not plans or not units:
        return []
    now = plan_day(state, units)
    days = {m.day + after for plan in plans for m in plan.moves for after in (0, 1)}
    out: list[StateDelta] = []
    for day in sorted({day for day in days if day < now} | {now}):
        found = _upkeep(state, plans, day)
        if found and ending is not None and (over := ending(state)):
            for delta in over:
                state = apply_delta(state, delta)
            out += over
            found = _upkeep(state, plans, day)
        for delta in found:
            state = apply_delta(state, delta)
        out += found
    return out


def end_plan(state: GameState, plan_id: str, moves: Sequence[Move], how: str) -> StateDelta:
    """An adventure is over, and ``how``. A move of it that was still about to play out before
    the party never happens."""
    record, mine = _record(state), {m.id for m in moves}
    never = [m for m in record["live"] if m in mine and m not in record["shown"]]
    record["live"] = [m for m in record["live"] if m not in mine]
    record["done"] = [m for m in record["done"] if m not in never]
    record["stopped"] = [*dict.fromkeys([*record["stopped"], *never])]
    record["ended"][plan_id] = how
    record["finished"][plan_id] = state.turn
    return _set(state, record)


def _upkeep(state: GameState, plans: Sequence[Plan], now: int) -> list[StateDelta]:
    """:func:`plan_upkeep` as it stands on day ``now``."""
    record, here, off = _record(state), _chain(state), pace(state) == OFF
    by_id = {m.id: m for plan in plans for m in plan.moves}
    unseen: list[Move] = []  # those that played out without the party
    for plan in plans:  # a dead foe ends the plan before any more of it happens
        if _gone(state, plan.foe, ()):
            record["ended"].setdefault(plan.id, BEATEN)
    record["live"] = [mid for mid in record["live"] if mid in by_id]
    unshown = [mid for mid in record["live"] if mid not in record["shown"]]
    if not off:  # still open: settled afresh below, as things stand today
        for key in ("live", "done"):
            record[key] = [mid for mid in record[key] if mid not in unshown]
        here_or_final = {m.id for m in by_id.values() if m.final or m.place in here}
        record["live"] = [mid for mid in record["live"] if mid in here_or_final]
    for plan, move in [] if off else [(p, m) for p in plans for m in p.moves]:
        over = (*record["done"], *record["stopped"])
        if plan.id in record["ended"] or move.id in over or move.day > now:
            continue
        if _gone(state, plan.foe, unseen):
            record["ended"][plan.id] = BEATEN
            continue
        still = move.after in record["live"] and move.after not in record["shown"]
        if move.after is not None and (still or move.after not in over):
            continue  # what it follows from waits or is still open, so it waits too
        met = move.final or move.place in here
        if _stopped(state, move, record, unseen):
            record["stopped"].append(move.id)
            if move.final:
                record["ended"][plan.id] = BEATEN
        elif met or not any(who in state.scene.present for who in move.changed):
            record["done"].append(move.id)
            if met:
                record["live"].append(move.id)
            else:
                unseen.append(move)
    written = [p.to_json() for p in written_plans(state)]
    for plan in plans:
        if plan.id in record["ended"]:
            continue
        final = next((m for m in plan.moves if m.final), None)
        if final is None or final.id not in record["done"]:
            continue
        elif final.id in record["shown"]:
            record["ended"][plan.id] = HEAD
        elif off:
            continue
        elif final.day < now and plan.layer == ADVENTURE and plan.id != PACK:
            # Left unfinished: it moves up to the campaign layer and waits for new moves.
            for row in written:
                if row["id"] == plan.id:
                    row["layer"] = CAMPAIGN
                    for move in row["moves"]:
                        move.pop("final", None)
            record["live"] = [mid for mid in record["live"] if mid != final.id]
        elif final.day < now and not any(who in state.scene.present for who in final.changed):
            if _stopped(state, final, record, unseen):
                record["ended"][plan.id] = BEATEN
                continue
            record["ended"][plan.id] = WON if plan.id != PACK else HEAD
            unseen.append(final)
    was = _record(state)["ended"]
    for plan in [p for p in plans if p.id in record["ended"] and p.id not in was]:
        if plan.layer == ADVENTURE:  # one that ended this turn is a finished goal (D-159)
            record["finished"][plan.id] = state.turn
        for move in plan.moves if record["ended"][plan.id] == BEATEN else ():
            if move.id in unshown or move.id in {*record["live"]} - {*record["shown"]}:
                # Still open and unseen: it never happened, so it leaves no trace.
                record["done"] = [mid for mid in record["done"] if mid != move.id]
                record["stopped"] = [*dict.fromkeys([*record["stopped"], move.id])]
    over = {m.id for plan in plans if plan.id in record["ended"] for m in plan.moves}
    record["live"] = [mid for mid in record["live"] if mid not in over]  # traces stay
    for key in ("live", "done"):  # those settled afresh keep their places
        old = _record(state)[key]
        record[key].sort(key=lambda mid, old=old: old.index(mid) if mid in old else len(old))
    moved = written != [p.to_json() for p in written_plans(state)]
    if record == _record(state) and not moved:
        return []
    changed = [
        d
        for move in unseen
        for d in people_changed(state, move.dies, move.goes, move.what, move.place)
    ]
    return [_set(state, record, written if moved else None), *changed]


def _name(state: GameState, pid: str) -> str:
    place = state.entities.get(pid)
    return display_name(pid, entity_title(place.attrs) if place else None)


def plan_brief(
    state: GameState,
    plans: Sequence[Plan],
    tellers: Collection[str],
    guide: str,
    *,
    quiet: bool = False,
) -> tuple[str, Offer]:
    """Narrator context: the moves happening here, traces of done moves where the party is,
    one piece of news someone present may tell, and clues here; after ``guide``. One block
    per plan, with at most one piece of news in all. On a ``quiet`` turn or in a fight a
    live move waits, so its turns on offer are not counted (#836, D-211)."""
    blocks: list[str] = []
    live_ids: list[str] = []
    news_id: str | None = None
    for plan in plans:
        lines, live, news = _plan_lines(state, plan, tellers, news_id is None)
        blocks += lines
        live_ids += live
        news_id = news_id or news
    if not blocks:
        return "", Offer()
    finals = {m.id for plan in plans for m in plan.moves if m.final}
    lapse = () if quiet or state.fight else tuple(m for m in live_ids if m not in finals)
    offer = Offer(tuple(live_ids), news_id, lapse)
    return f"\n{Template(guide).safe_substitute()}\n" + "\n".join(blocks), offer


def _plan_lines(
    state: GameState, plan: Plan, tellers: Collection[str], may_tell: bool
) -> tuple[list[str], list[str], str | None]:
    record, here = _record(state), _chain(state)
    done = [m for m in plan.moves if m.id in record["done"]]
    live = [m for m in done if m.id in record["live"] and m.id not in record["shown"]]
    if pace(state) == OFF:  # what already happened stays; nothing new plays out (D-277)
        done, live = [m for m in done if m not in live], []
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
    if news is not None and (state.fight or not tellers or not may_tell):
        news = None
    if news is not None:
        lines.append(
            f"- News someone present may tell, if it fits ({news.id}): at "
            f"{_name(state, news.place)}, {news.trace}"
        )
    if lines:
        lines.insert(0, f"- Behind it: {plan.who}")
    lines += [f"- A clue here: {c.text}" for c in plan.clues if c.place in here]
    return lines, [m.id for m in live], news.id if news else None


def plan_schemas(offer: Offer, plans: Sequence[Plan]) -> JSON:
    """The extractor's fields for what the brief released this turn, each ID with its text
    so the extractor can tell which one the narration showed."""
    fields: JSON = {}
    moves = {m.id: m for plan in plans for m in plan.moves}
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
    brief offered. A move the report missed counts as shown after ``OFFERED_TURNS`` turns
    on offer (#836, D-211)."""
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
    for mid in offer.lapse:
        if mid in record["shown"]:
            continue
        record["offered"].append(mid)
        if record["offered"].count(mid) >= OFFERED_TURNS:
            record["shown"].append(mid)
    return ([_set(state, record)] if record != _record(state) else []), bad


def hasten_deltas(
    state: GameState, setback: object, units: tuple[ClockUnit, ...]
) -> list[StateDelta]:
    """A failed roll (D-187's ``setback``: 1, or 2 at its worst) brings each live written
    adventure plan's moves still to come that many days closer, never before today, so the
    other side gains on a party that stumbles (#769). A pack's plan keeps its dates. Only
    while the plot pushes at full (D-277)."""
    if setback not in (1, 2) or not units or pace(state) != FULL:
        return []
    record, now = _record(state), plan_day(state, units)
    gone = record["ended"]
    written = [p.to_json() for p in written_plans(state)]
    for row in written:
        if row["layer"] != ADVENTURE or row["id"] in gone:
            continue
        for move in row["moves"]:
            if move["id"] not in record["done"]:
                move["day"] = max(now, move["day"] - int(setback))
    if written == [p.to_json() for p in written_plans(state)]:
        return []
    return [StateDelta("set", CAMPAIGN_TARGET, "", {**(state.campaign or {}), PLANS: written})]
