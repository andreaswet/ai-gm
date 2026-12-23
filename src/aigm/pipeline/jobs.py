"""Jobs that people offer during play, kept by code (D-064, issue #234).

A job is an entity of kind ``job`` that only code writes (golden rule 7). The extractor
reports what happened in four lists, and code checks each row before it changes anything:

- ``job_offers``: a present character asked the party to do something. The giver must be an
  existing non-player character in the scene with no other open job.
- ``job_accepted``: the player agreed. The ``quote`` must be the player's own words this
  turn (as with factions, D-059), and at most ``MAX_ACCEPTED`` jobs are accepted at a time.
- ``job_steps``: a step of an accepted job is done. The job is done when every step is.
- ``job_failed``: an accepted job can no longer be done.
- ``job_dropped``: the player gave up or turned down an open job, in their own words.

Jobs never change dice and live in the core, not in a ruleset (golden rule 2).
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from string import Template

from aigm.core import GameState
from aigm.core.names import entity_title
from aigm.core.standing import COLD, cold
from aigm.pipeline.extraction import JOB, _names
from aigm.ruleset import JSON, StateDelta

STATUSES = ("offered", "accepted", "done", "failed", "dropped")
OPEN = ("offered", "accepted")
MAX_ACCEPTED = 3
"""The most jobs the party may have accepted at a time (D-064)."""
MAX_STEPS = 4
LIMITS = {"asked": 40, "goal": 20, "step": 20, "done_when": 20, "reward": 20, "reason": 25}
"""Word limits of a job's texts. Tuned here after play-tests."""
QUOTE_LIMIT = 30

_TEXT: JSON = {"type": "string"}
JOB_OFFERS_SCHEMA: JSON = {
    "type": "array",
    "description": "Jobs a present character asked the party to do this turn.",
    "items": {
        "type": "object",
        "required": ["giver", "asked", "goal", "steps", "reward"],
        "properties": {
            "giver": _TEXT,
            "asked": _TEXT,
            "goal": _TEXT,
            "steps": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["step", "done_when"],
                    "properties": {"step": _TEXT, "done_when": _TEXT},
                },
            },
            "reward": _TEXT,
            "place": _TEXT,
            "quote": _TEXT,
        },
    },
}
JOB_ACCEPTED_SCHEMA: JSON = {
    "type": "array",
    "description": "Offered jobs the player agreed to in their own words this turn.",
    "items": {
        "type": "object",
        "required": ["job", "quote"],
        "properties": {"job": _TEXT, "quote": _TEXT},
    },
}
JOB_STEPS_SCHEMA: JSON = {
    "type": "array",
    "description": "Steps of accepted jobs that are done this turn.",
    "items": {
        "type": "object",
        "required": ["job", "step", "reason"],
        "properties": {"job": _TEXT, "step": {"type": "integer", "minimum": 1}, "reason": _TEXT},
    },
}
JOB_FAILED_SCHEMA: JSON = {
    "type": "array",
    "description": "Accepted jobs that can no longer be done.",
    "items": {
        "type": "object",
        "required": ["job", "reason"],
        "properties": {"job": _TEXT, "reason": _TEXT},
    },
}
JOB_DROPPED_SCHEMA: JSON = {
    **JOB_ACCEPTED_SCHEMA,
    "description": "Open jobs the player gave up or turned down in their own words this turn.",
}
JOB_SCHEMAS: JSON = {
    "job_offers": JOB_OFFERS_SCHEMA,
    "job_accepted": JOB_ACCEPTED_SCHEMA,
    "job_steps": JOB_STEPS_SCHEMA,
    "job_failed": JOB_FAILED_SCHEMA,
    "job_dropped": JOB_DROPPED_SCHEMA,
}


def jobs(state: GameState, statuses: Collection[str] = STATUSES) -> dict[str, JSON]:
    """The jobs in ``state`` with one of ``statuses``, by ID, in the order they were made."""
    return {
        eid: e.attrs
        for eid, e in state.entities.items()
        if e.kind == JOB and e.attrs.get("status") in statuses
    }


def _text(value: object, key: str) -> str | None:
    """``value`` as one tidy line, or ``None`` when it is empty or over its word limit."""
    if not isinstance(value, str):
        return None
    words = value.split()
    return " ".join(words) if words and len(words) <= LIMITS[key] else None


def _said(quote: object, player_input: str) -> bool:
    """Whether ``quote`` is the player's own words this turn (D-059's pattern)."""
    return (
        isinstance(quote, str) and len(quote.split()) <= QUOTE_LIMIT and _names(quote, player_input)
    )


def _offer(
    row: JSON, state: GameState, pcs: Collection[str], givers: set[str], here: Collection[str]
) -> JSON | str:
    """A new job record from an offer row, or why it is rejected."""
    giver = row.get("giver")
    person = state.entities.get(giver) if isinstance(giver, str) else None
    if person is None or person.kind != "character" or giver in pcs:
        return "a job's giver must be a known character who is not a player character"
    if person.attrs.get("dead") is True:
        return "the dead give no jobs"
    if giver not in here:
        return "a job's giver must be present"
    if giver in givers:
        return "the giver already has an open job"
    if cold(person.attrs):  # standing counts (D-219)
        return COLD
    texts = {key: _text(row.get(key), key) for key in ("asked", "goal", "reward")}
    if bad := [key for key, text in texts.items() if text is None]:
        return f"{', '.join(bad)} must be text within {JOB} word limits"
    steps = row.get("steps")
    if not isinstance(steps, list) or not 1 <= len(steps) <= MAX_STEPS:
        return f"a job has 1 to {MAX_STEPS} steps"
    made = []
    for step in steps:
        data = step if isinstance(step, dict) else {}
        text, done_when = _text(data.get("step"), "step"), _text(data.get("done_when"), "done_when")
        if text is None or done_when is None:
            return "each step needs a short step and done_when line"
        made.append({"text": text, "done_when": done_when, "done": False})
    record = {"kind": JOB, "giver": giver, **texts, "steps": made, "status": "offered"}
    place = row.get("place")
    if isinstance(place, str) and (found := state.entities.get(place)) and found.kind == "place":
        record["place"] = place  # only a saved place, so the Map can mark it (issue #585)
    return record


def next_step(job: JSON) -> str | None:
    """The first step of ``job`` that is not done, or ``None`` when all are."""
    return next((s["text"] for s in job["steps"] if not s["done"]), None)


def _new_id(state: GameState, taken: Collection[str]) -> str:
    n = 1
    while f"{JOB}_{n}" in state.entities or f"{JOB}_{n}" in taken:
        n += 1
    return f"{JOB}_{n}"


def _rows(data: JSON, key: str, bad: list[tuple[object, str]]) -> list:
    rows = data.get(key, [])
    if isinstance(rows, list):
        return rows
    bad.append((rows, f"{key} must be a list"))
    return []


def job_deltas(
    report: object,
    state: GameState,
    pcs: Collection[str],
    player_input: str,
    was_here: Collection[str] = (),
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """Code's changes from the extractor's job lists, and the rejected rows with why.

    A giver must be present now or have been before anyone left this turn (``was_here``).

    Each job changes status at most once a turn and each step at most once."""
    data = report if isinstance(report, dict) else {}
    bad: list[tuple[object, str]] = []
    made: dict[str, JSON] = {}
    open_jobs = jobs(state, OPEN)
    givers = {job["giver"] for job in open_jobs.values()}
    accepted = sum(job["status"] == "accepted" for job in open_jobs.values())
    status: dict[str, str] = {}
    steps: dict[str, list[JSON]] = {}

    def accept(row: JSON) -> str | None:
        nonlocal accepted
        if not _said(row.get("quote"), player_input):
            return "a job is accepted only in the player's own words this turn"
        if accepted >= MAX_ACCEPTED:
            return f"the party already has {MAX_ACCEPTED} accepted jobs"
        accepted += 1
        return None

    here = {*state.scene.present, *was_here}
    for row in _rows(data, "job_offers", bad):
        record = _offer(row if isinstance(row, dict) else {}, state, pcs, givers, here)
        if isinstance(record, str):
            bad.append((row, record))
            continue
        givers.add(record["giver"])
        if "quote" in row:
            if reason := accept(row):
                bad.append((row, f"{reason}; the job stays offered"))
            else:
                record["status"] = "accepted"
        made[_new_id(state, made)] = record

    def job(row: object, *want: str) -> tuple[str, JSON] | str:
        jid = row.get("job") if isinstance(row, dict) else None
        current = open_jobs.get(jid) if isinstance(jid, str) else None
        if current is None:
            return "there is no such open job"
        if jid in status:
            return "the job already changed this turn"
        if current["status"] not in want:
            return f"the job is {current['status']}, not {' or '.join(want)}"
        return jid, current

    for row in _rows(data, "job_accepted", bad):
        found = job(row, "offered")
        reason = found if isinstance(found, str) else accept(row)
        if reason is not None:
            bad.append((row, reason))
        elif not isinstance(found, str):
            status[found[0]] = "accepted"

    for row in _rows(data, "job_steps", bad):
        jid = row.get("job") if isinstance(row, dict) else None
        current = open_jobs.get(jid) if isinstance(jid, str) else None
        if current is None or current["status"] != "accepted" or jid in status:
            bad.append((row, "only an accepted job that hasn't changed this turn has steps done"))
            continue
        number = row.get("step")
        marks = steps.get(jid) or [dict(s) for s in current["steps"]]
        if type(number) is not int or not 1 <= number <= len(marks):
            bad.append((row, f"step must be a step number of {jid}"))
        elif marks[number - 1]["done"]:
            bad.append((row, "that step is already done"))
        elif _text(row.get("reason"), "reason") is None:
            bad.append((row, "a done step needs a one-line reason"))
        else:
            marks[number - 1]["done"] = True
            steps[jid] = marks
    for jid, marks in steps.items():
        if all(s["done"] for s in marks):
            status[jid] = "done"

    reasons: dict[str, str] = {}
    for row in _rows(data, "job_failed", bad):
        found = job(row, "accepted")
        reason = _text(row.get("reason"), "reason") if isinstance(row, dict) else None
        if isinstance(found, str):
            bad.append((row, found))
        elif found[0] in steps:
            bad.append((row, "a job with a step done this turn hasn't failed"))
        elif reason is None:
            bad.append((row, "a failed job needs a one-line reason"))
        else:
            status[found[0]] = "failed"
            reasons[found[0]] = reason

    for row in _rows(data, "job_dropped", bad):
        found = job(row, *OPEN)
        if isinstance(found, str):
            bad.append((row, found))
        elif found[0] in steps:
            bad.append((row, "a job with a step done this turn stays"))
        elif not _said(row.get("quote"), player_input):
            bad.append((row, "a job is dropped only in the player's own words this turn"))
        else:
            status[found[0]] = "dropped"

    deltas = [StateDelta("create", jid, "", record) for jid, record in made.items()]
    deltas += [StateDelta("set", jid, "steps", marks) for jid, marks in steps.items()]
    deltas += [StateDelta("set", jid, "status", new) for jid, new in status.items()]
    deltas += [StateDelta("set", jid, "reason", why) for jid, why in reasons.items()]
    # When a job was finished, for advancement (D-159).
    deltas += [
        StateDelta("set", j, "done_turn", state.turn) for j, s in status.items() if s == "done"
    ]
    return deltas, bad


def jobs_brief(state: GameState, pcs: Collection[str], guide: str, examples: Sequence[str]) -> str:
    """Narrator context: the open jobs as code keeps them, and how to make up a good job
    (``guide``, the jobs prompt with the setting's ``examples``) when someone present could
    offer one or a job is open. Nothing during a fight. Story only, no dice (D-064)."""
    if state.fight:
        return ""
    open_jobs = jobs(state, OPEN)
    givers = [
        eid
        for eid in state.scene.present
        if eid not in pcs and (e := state.entities.get(eid)) is not None and e.kind == "character"
    ]
    if not open_jobs and not givers:
        return ""
    lines = []
    for job in open_jobs.values():
        giver = state.entities.get(job["giver"])
        who = (entity_title(giver.attrs) if giver else None) or job["giver"]
        head = "Accepted" if job["status"] == "accepted" else "Offered, not yet accepted"
        steps = "; ".join(
            f"{n}. {s['text']}: " + ("done" if s["done"] else f"open, done when {s['done_when']}")
            for n, s in enumerate(job["steps"], 1)
        )
        lines.append(
            f"- {head}, from {who}: {job['goal']}. Reward promised: {job['reward']}. "
            f"Steps: {steps}."
        )
    kinds = f" This setting also has: {', '.join(examples)}." if examples else ""
    text = "\n\n" + Template(guide).safe_substitute(examples=kinds)
    if lines:
        text += "\nThe party's jobs, kept by code; only the player takes or drops one:\n"
        text += "\n".join(lines)
    return text
