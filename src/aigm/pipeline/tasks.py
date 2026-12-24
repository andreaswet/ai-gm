"""Hard tasks with steps at a place (D-145, issue #640).

A setting pack place may list ``tasks``: a ritual, a cursed mechanism, a trap's works. Each
names the roll (a skill or attribute in the ruleset's words), the successes it needs, an
optional limit of failures, the cost of each try (time on the clock, points such as HP or
WP, an item) and what happens when it is done or failed. The task lives on the place's
record, under ``tasks``, which only code writes; code adds ``progress``, ``fails`` and a
``status`` of open, done or failed.

While the party is at a place with an open task, the intent model may name it as ``task``.
Code then asks the ruleset (:class:`~aigm.ruleset.Tasks`) for its own action for that roll,
so the roll is an ordinary resolution with the turn's dice. After it, code counts the try,
charges its cost and closes the task once; the narrator is told the count and only
describes it. With the task's ``key`` at hand it is done at once. What a task ``opens``, such
as a chest's contents, lies at its place from then on, and nobody can take it before (D-338).

A task may ``block`` the way on (D-179): while it is open, a party that began the turn at its
place (or inside it) can't move on to a new place or to another place beside it; it can go
deeper into the place, back out, or somewhere else entirely, such as back to a mission's hub.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from string import Template

from aigm.core import GameState, apply_delta, entity_title
from aigm.dice import Dice
from aigm.pipeline.companions import COMPANION
from aigm.pipeline.items import ITEMS, _key, carried
from aigm.ruleset import JSON, Action, ClockUnit, Ruleset, StateDelta, Tasks, Traps

TASKS = "tasks"
TASK_ROLLED = "task_roll"
"""The resolution detail the pipeline sets when a task's own roll resolved: its success."""
TASK_TRIED = "task_tried"
"""The resolution detail beside it: the ID of the task that was tried."""
TASK_LOST = "task_lost"
"""The resolution detail set when the rules took the turn, so the task was never tried."""
KEYS = (
    "id",
    "name",
    "roll",
    "successes",
    "failures",
    "time",
    "points",
    "item",
    "done",
    "failed",
    "blocks",
    "trap",
    "key",
    "opens",
)
"""What a pack may write for a task; code adds progress, fails and status."""


@dataclass(frozen=True)
class Try:
    """A try at an open task this turn: where, which, and who rolls."""

    place: str
    task: JSON
    actor: str
    keyed: bool = False
    """They have the task's ``key``, so it is done without a roll, time or cost (D-338)."""


def open_tasks(state: GameState) -> list[tuple[str, JSON]]:
    """The open tasks at the party's place and the places it is inside."""
    return [
        (place.id, t)
        for place in state.place_chain(state.scene.location)
        for t in place.attrs.get(TASKS) or []
        if isinstance(t, dict) and t.get("status", "open") == "open"
    ]


def task_schema(state: GameState) -> JSON | None:
    """The intent's ``task`` field while a task is open here, else ``None``."""
    ids = [t["id"] for _, t in open_tasks(state)]
    if not ids:
        return None
    return {
        "task": {
            "enum": ids,
            "description": "Only when the player works at one of the open tasks this turn.",
        }
    }


def task_lines(state: GameState) -> str:
    """For the intent and the narrator: each open task here and how far along it is."""
    lines = []
    for _, t in open_tasks(state):
        line = f"- {t['id']}: {t['name']}, rolled with {t['roll']}: {t.get('progress', 0)} of "
        line += f"{t['successes']} successes"
        if t.get("failures"):
            line += f", {t.get('fails', 0)} of {t['failures']} failures allowed"
        if t.get("key"):
            line += f"; with the {t['key']} it is done without a roll"
        if t.get("blocks"):
            line += "; it blocks the way on until it is done"
        lines.append(line)
    return "\n".join(lines)


def way_refusal(before: GameState, now: GameState, to: str) -> str | None:
    """Why the party can't move to ``to`` this turn: an open task that blocks the way at the
    place it began the turn at, or a place that one is inside (D-179). ``before`` is the
    state as the turn began; ``now`` holds this turn's new places and task counts, so a task
    done this turn opens the way at once. ``None`` when the way is open."""
    if to not in now.entities:
        return None  # not a place yet: other checks refuse it
    goes = {p.id for p in now.place_chain(to)}
    for place in before.place_chain(before.scene.location):
        held = now.entities.get(place.id)
        rows = held.attrs.get(TASKS) if held is not None else None
        shut = [
            t
            for t in rows or []
            if isinstance(t, dict) and t.get("blocks") and t.get("status", "open") == "open"
        ]
        if not shut or place.id in goes:
            continue  # nothing blocks here, or the move stays inside the place
        around = place.attrs.get("inside")
        if to not in before.entities or (around in goes and to != around):
            name = entity_title(place.attrs) or place.id
            return f"the way on from {name} is shut until this is done: {shut[0]['name']}"
    return None


def counted_try(state: GameState, tid: object, success: bool, start: GameState) -> GameState:
    """``state`` with a try at the open task ``tid`` counted, only so later steps of the same
    turn see whether it is done (D-179). The task is found where the turn began, ``start``,
    whatever moved since. Costs and saving stay with ``task_deltas``."""
    found = next(((p, t) for p, t in open_tasks(start) if t.get("id") == tid), None)
    if found is None or not success or found[0] not in state.entities:
        return state
    rows = [dict(t) for t in state.entities[found[0]].attrs.get(TASKS) or []]
    t = next(r for r in rows if r.get("id") == tid)
    t["progress"] = t.get("progress", 0) + 1
    if t["progress"] >= t["successes"]:
        t["status"] = "done"
    counted = state.copy()
    counted.entities[found[0]].attrs[TASKS] = rows
    return counted


def _time(t: JSON, units: Sequence[ClockUnit]) -> int | str:
    """The try's time in the smallest clock unit, or why this clock can't count it."""
    time = t.get("time")
    if not isinstance(time, dict):
        return 0
    unit = next((u for u in units if u.name == time.get("unit")), None)
    if unit is None:
        return f"this game's clock has no {time.get('unit')!r}"
    return time["amount"] * unit.size


def _cost(
    state: GameState, t: JSON, actor: str, ruleset: Ruleset, most: bool = False
) -> list[StateDelta] | str:
    """The deltas that charge one try's points and item, or why it can't be paid. With
    ``most``, after the roll: whatever is left is taken, never nothing."""
    deltas: list[StateDelta] = []
    if isinstance(points := t.get("points"), dict):
        json_ = state.to_json()
        paid = ruleset.task_points(actor, points, json_, most)  # type: ignore[attr-defined]
        if paid is None:
            return f"{actor} can't pay {points}"
        deltas += paid
    if isinstance(item := t.get("item"), str):
        held = carried(state.entities[actor].attrs)
        name = _key(held, item)  # matched without case, as items are elsewhere
        if held.get(name, 0) < 1 and not most:
            return f"{actor} has no {item}"
        if held.get(name, 0) >= 1:
            held[name] -= 1
            deltas.append(StateDelta("set", actor, ITEMS, {k: n for k, n in held.items() if n}))
    return deltas


def task_try(
    data: object, state: GameState, actor: str, ruleset: Ruleset, units: Sequence[ClockUnit]
) -> tuple[Try, Action | None] | str | None:
    """The try the intent named and the ruleset's action that rolls it, none when they have
    the key; why it is refused; or ``None`` when no task was named."""
    tid = data.get("task") if isinstance(data, dict) else None
    if tid is None:
        return None
    found = next(((p, t) for p, t in open_tasks(state) if t.get("id") == tid), None)
    if found is None:
        return f"there is no open task {tid!r} here"
    if _has_key(state, found[1], actor):
        return Try(found[0], found[1], actor, keyed=True), None
    if not isinstance(ruleset, Tasks):
        return "these rules have no task rolls"
    action = ruleset.task_action(actor, found[1]["roll"])
    if action is None:
        return f"these rules have no roll {found[1]['roll']!r}"
    if isinstance(time := _time(found[1], units), str):
        return time
    if isinstance(cost := _cost(state, found[1], actor, ruleset), str):
        return cost
    return Try(found[0], found[1], actor), action


def _has_key(state: GameState, t: JSON, actor: str) -> bool:
    """Whether ``actor``, or another of the party or its companions here, carries what opens
    the task at once. A guard who stands here with the key is no help."""
    key = t.get("key")
    if not isinstance(key, str):
        return False
    bags = [
        carried(who.attrs)
        for eid in {actor, *state.scene.present}
        if (who := state.entities.get(eid)) is not None
        and (eid in (actor, *state.party) or who.attrs.get(COMPANION) is True)
    ]
    return any(bag.get(_key(bag, key), 0) > 0 for bag in bags)


def pays_its_own(data: object, state: GameState) -> bool:
    """Whether the task the intent named sets a price of its own on a failed try: time,
    points, an item, a trap or a limit on failures. One that sets none takes the
    ruleset's cost for a failed roll (D-197)."""
    tid = data.get("task") if isinstance(data, dict) else None
    task = next((t for _, t in open_tasks(state) if t.get("id") == tid), None)
    return task is not None and any(
        task.get(k) for k in ("time", "points", "item", "trap", "failures")
    )


def task_deltas(
    tried: Try,
    success: bool,
    state: GameState,
    ruleset: Ruleset,
    units: Sequence[ClockUnit],
    dice: Dice,
) -> tuple[list[StateDelta], str]:
    """Count a try, charge its cost and close the task once; with the brief's line. The try
    was affordable when it began (``task_try``); what the roll or a blow spent since is not
    a reason to skip the cost, so what is left is taken. Time runs through the ruleset.
    What the task ``opens`` then lies at its place (D-338)."""
    if tried.keyed:
        rows = [dict(t) for t in state.entities[tried.place].attrs.get(TASKS) or []]
        t = next(r for r in rows if r.get("id") == tried.task["id"])
        line = f"{t['name']}: they have the {t['key']}, so it is done at once: {t['done']}"
        deltas, found = _done(state, tried.place, rows, t)
        return deltas, f"\nA task (code settled it; describe only this): {line}{found}"
    cost = _cost(state, tried.task, tried.actor, ruleset, most=True)
    deltas = [] if isinstance(cost, str) else cost
    time = _time(tried.task, units)
    notes: list[str] = []
    if isinstance(time, int) and time > 0 and isinstance(ruleset, Tasks):
        paid = state  # time runs on the paid state, so its own changes don't undo the cost
        for delta in deltas:
            paid = apply_delta(paid, delta)
        passed, notes = ruleset.task_time(tried.actor, time, paid.to_json(), dice)
        deltas += passed
    rows = [dict(t) for t in state.entities[tried.place].attrs.get(TASKS) or []]
    t = next(r for r in rows if r.get("id") == tried.task["id"])
    t["progress" if success else "fails"] = t.get("progress" if success else "fails", 0) + 1
    line = f"{t['name']}: {'a success' if success else 'a failure'}, "
    line += f"{t.get('progress', 0)} of {t['successes']} successes"
    if t.get("progress", 0) >= t["successes"]:
        laid, found = _done(state, tried.place, rows, t)
        deltas += laid
        line += f". The task is done: {t['done']}{found}"
    elif t.get("failures") and t.get("fails", 0) >= t["failures"]:
        t["status"] = "failed"
        line += f". The task has failed: {t.get('failed') or 'it can no longer be done'}"
    if t.get("status") != "done":
        deltas.append(StateDelta("set", tried.place, TASKS, rows))
    return deltas, (
        f"\nA try at a task (code counted it; describe only this): {line}. The try cost "
        f"{_spent(tried.task)}." + "".join(f" {n}." for n in notes)
    )


def _done(state: GameState, place: str, rows: list[JSON], t: JSON) -> tuple[list[StateDelta], str]:
    """The task ``t`` among ``rows`` done, and what it opens laid at its place, once; with
    the words for the narrator."""
    t["status"] = "done"
    opens = t.pop("opens", None) or {}
    deltas = [StateDelta("set", place, TASKS, rows)]
    if not opens:
        return deltas, ""
    items = carried(state.entities[place].attrs)
    for name, count in opens.items():
        key = _key(items, name)
        items[key] = items.get(key, 0) + count
    deltas.append(StateDelta("set", place, ITEMS, items))
    return deltas, " It opens on: " + ", ".join(f"{n} {name}" for name, n in opens.items())


def task_trap(
    tried: Try, state: GameState, ruleset: Ruleset, dice: Dice, guide: str
) -> tuple[list[StateDelta], str, JSON | None]:
    """A failed try's harm (D-183): the task's ``trap`` springs on whoever tried, who rolls
    to avoid it as with a treasure's trap (issue #593). The deltas, the brief's line and the
    row for the turn's outcome; nothing when the task has no trap or the rules can't roll it.
    ``guide`` is the task_trap prompt."""
    trap = tried.task.get("trap")
    if not isinstance(trap, dict) or not isinstance(ruleset, (Traps)):
        return [], "", None
    if not isinstance(ruleset, Tasks) or ruleset.task_action(tried.actor, trap["skill"]) is None:
        return [], "", None
    if tried.actor not in state.entities:
        return [], "", None
    tier = None
    if isinstance(rows := trap.get("severity"), list):  # how bad, rolled first (D-185)
        (rolled,) = dice.roll(1, rows[-1][0], label="trap severity")
        tier = next(r for r in rows if rolled <= r[0])
        trap = {"skill": trap["skill"], "damage": tier[2]}
    result = ruleset.spring_trap(trap, tried.actor, state.to_json(), dice)
    summary = result.summary
    if tier is not None and not result.success:
        summary += f" ({tier[1]} harm)"
    line = "\n" + Template(guide).safe_substitute(what=summary)
    return result.deltas, line, {**result.details, "line": summary}


def _spent(t: JSON) -> str:
    parts = []
    if isinstance(time := t.get("time"), dict):
        parts.append(f"{time['amount']} {time['unit']}")
    if isinstance(points := t.get("points"), dict):
        parts += [f"{n} {k}" for k, n in points.items()]
    if isinstance(t.get("item"), str):
        parts.append(f"one {t['item']}")
    return ", ".join(parts) or "nothing but effort"
