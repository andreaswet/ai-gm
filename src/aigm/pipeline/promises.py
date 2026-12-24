"""Promises, favours and debts between the player and the people they meet (D-079, #302).

A promise is kept on the other person's record, under ``attrs["promises"]``, which only
code writes (golden rule 7). It is a reminder for the GM, not a guarantee: nobody is made
to keep it. Each one says who promised (``them`` or ``player``), ``what``, and its
``status``: open, kept or broken. When the person promised, code also rolls their hidden
``intent`` with the turn's dice: they mean it, plan to pay less, or plan to renege.

The extractor reports three lists, and code checks each row:

- ``promises_made``: someone present promised something, or the player promised them.
  The ``quote`` must be the player's own words this turn for a player's promise, or words
  in the narration for theirs. A favour or a debt owed is a promise too.
- ``promises_kept`` and ``promises_broken``: an open promise was kept or broken, by number.

A done job with a promised reward becomes the giver's open promise (D-064). When the reward
is paid the same turn, the extractor names the ``job`` in ``promises_kept`` instead of a
number, and the promise is recorded as kept. A promise the
player breaks counts as a lie found out toward that person (D-067), unless the extractor
already reported an act for them this turn.
"""

from __future__ import annotations

from collections.abc import Collection

from aigm.core import GameState
from aigm.dice import BACKGROUND, Dice
from aigm.pipeline.extraction import _names
from aigm.pipeline.people import SHEET, words
from aigm.ruleset import JSON, StateDelta

PROMISES = "promises"
BY = ("them", "player")
STATUSES = ("open", "kept", "broken")
LIMITS = {"what": 20, "reason": 25}
QUOTE_LIMIT = 30
MAX_OPEN = 4
"""The most open promises one person keeps with the player."""
INTENTS = (("mean it", 80), ("plan to pay less", 92), ("plan to renege", 100))
"""A d100 roll up to each number picks the intent of someone who promised."""
TRUSTY = ("Innocent", "Caretaker", "Penitent")
SLIPPERY = (("mean it", 40), ("plan to pay less", 70), ("plan to renege", 100))
"""Intent odds for a Schemer (D-068's personality types)."""
SHOWN = 5
"""The most promises listed under a person: the open ones first, then the broken."""
BROKEN_ACT = "lie or theft found out"
NOTHING = ("nothing said", "nothing")

_TEXT: JSON = {"type": "string"}
PROMISE_SCHEMAS: JSON = {
    "promises_made": {
        "type": "array",
        "description": "Promises, favours or debts made this turn between the player and "
        "someone present.",
        "items": {
            "type": "object",
            "required": ["person", "by", "what", "quote"],
            "properties": {
                "person": _TEXT,
                "by": {"enum": list(BY)},
                "what": words(LIMITS["what"]),
                "quote": words(QUOTE_LIMIT),
            },
        },
    },
    **{
        key: {
            "type": "array",
            "description": f"Open promises {how} this turn.",
            "items": {
                "type": "object",
                "required": ["person", "reason"],
                "properties": {
                    "person": _TEXT,
                    "promise": {"type": "integer", "minimum": 1},
                    "job": _TEXT,
                    "reason": words(LIMITS["reason"]),
                },
            },
        }
        for key, how in (("promises_kept", "kept"), ("promises_broken", "broken"))
    },
}


def promises(state: GameState, eid: str) -> list[JSON]:
    value = state.entities[eid].attrs.get(PROMISES) if eid in state.entities else None
    return [p for p in value if isinstance(p, dict)] if isinstance(value, list) else []


def _text(value: object, key: str) -> str | None:
    if not isinstance(value, str):
        return None
    words = value.split()
    return " ".join(words) if words and len(words) <= LIMITS[key] else None


def _quoted(quote: object, text: str) -> bool:
    return isinstance(quote, str) and len(quote.split()) <= QUOTE_LIMIT and _names(quote, text)


def intent_deltas(state: GameState, dice: Dice) -> list[StateDelta]:
    """Roll the hidden intent of each open promise someone made that has none yet. Run
    after people sheets are written, and wait for a person's sheet, so their personality
    sets the odds."""
    deltas = []
    for eid in sorted(state.entities):
        if _personality(state, eid) is None:
            continue  # their sheet is still to come; roll once it is written
        mine = promises(state, eid)
        if any(p.get("by") == "them" and "intent" not in p for p in mine):
            rolled = [
                {**p, "intent": intent(dice, state, eid)}
                if p.get("by") == "them" and "intent" not in p
                else p
                for p in mine
            ]
            deltas.append(StateDelta("set", eid, PROMISES, rolled))
    return deltas


def _personality(state: GameState, eid: str) -> str | None:
    sheet = state.entities[eid].attrs.get(SHEET)
    kind = sheet.get("personality") if isinstance(sheet, dict) else None
    name = kind.get("name") if isinstance(kind, dict) else None
    return name if isinstance(name, str) else None


def intent(dice: Dice, state: GameState, eid: str) -> str:
    """The hidden intent of someone who promised, rolled with the turn's dice."""
    kind = _personality(state, eid)
    if kind in TRUSTY:
        return "mean it"
    (roll,) = dice.roll(1, 100, f"{BACKGROUND}promise intent")
    table = SLIPPERY if kind == "Schemer" else INTENTS
    return next(name for name, top in table if roll <= top)


def promise_deltas(
    report: object,
    state: GameState,
    pcs: Collection[str],
    player_input: str,
    narration: str,
    dice: Dice,
    turn: int,
    *,
    done_jobs: Collection[str] = (),
    was_here: Collection[str] = (),
) -> tuple[list[StateDelta], list[JSON], list[tuple[object, str]]]:
    """Code's changes from the extractor's promise lists: the deltas, the acts to add for
    promises the player broke, and the rejected rows with why. ``done_jobs`` are jobs
    finished this turn; a promised reward becomes the giver's open promise."""
    data = report if isinstance(report, dict) else {}
    bad: list[tuple[object, str]] = []
    lists: dict[str, list[JSON]] = {}
    changed: set[tuple[str, int]] = set()
    here = {*state.scene.present, *was_here}

    def person(eid: object) -> str | None:
        entity = state.entities.get(eid) if isinstance(eid, str) else None
        if entity is None or entity.kind != "character" or eid in pcs:
            return None
        return eid if isinstance(eid, str) else None

    def own(eid: str) -> list[JSON]:
        if eid not in lists:
            lists[eid] = [dict(p) for p in promises(state, eid)]
        return lists[eid]

    def add(eid: str, by: str, what: str, *, owed: bool = False, **extra: str) -> str | None:
        """Add an open promise. A job's reward (``owed``) is never refused for the limit,
        and is the same promise only for the same job; another promise already open with
        the same text is the same promise."""
        mine = own(eid)
        if owed:
            same = [p for p in mine if p.get("job") == extra.get("job")]
        else:
            same = [p for p in mine if p.get("status") == "open" and "job" not in p]
        if any(p.get("what") == what and p.get("by") == by for p in same):
            return "that promise is already open"
        if not owed and sum(p.get("status") == "open" for p in mine) >= MAX_OPEN:
            return f"{eid} already has {MAX_OPEN} open promises"
        row: JSON = {"n": len(mine) + 1, "by": by, "what": what, "status": "open", "turn": turn}
        mine.append({**row, **extra})
        return None

    kept_rows = data.get("promises_kept", [])
    kept_rows = kept_rows if isinstance(kept_rows, list) else []
    paid = {
        (row.get("person"), row.get("job")): _text(row.get("reason"), "reason")
        for row in kept_rows
        if isinstance(row, dict) and "job" in row
    }
    for jid in done_jobs:
        job = state.entities[jid].attrs if jid in state.entities else {}
        reward, giver = job.get("reward"), person(job.get("giver"))
        if giver and isinstance(reward, str) and reward.strip().lower() not in NOTHING:
            fresh = add(giver, "them", reward, owed=True, job=jid) is None
            if fresh and paid.get((giver, jid)):  # paid as the job was done
                row = own(giver)[-1]
                row.update(status="kept", reason=paid.pop((giver, jid)), intent="mean it")
                changed.add((giver, row["n"]))
    bad += [
        (row, "a job is named only, with a reason, for a reward paid as the job is done")
        for row in kept_rows
        if isinstance(row, dict) and "job" in row and (row.get("person"), row.get("job")) in paid
    ]

    rows = data.get("promises_made", [])
    for row in rows if isinstance(rows, list) else []:
        info = row if isinstance(row, dict) else {}
        eid, by, what = person(info.get("person")), info.get("by"), _text(info.get("what"), "what")
        if eid is None or eid not in here:
            reason = "a promise is made with a character present who is not a player character"
        elif by not in BY:
            reason = "by must be them or player"
        elif what is None:
            reason = f"what must be one line of at most {LIMITS['what']} words"
        elif by == "player" and not _quoted(info.get("quote"), player_input):
            reason = "the player promises only in their own words this turn"
        elif by == "them" and not _quoted(info.get("quote"), narration):
            reason = "their promise must be quoted from the narration"
        else:
            reason = add(eid, by, what)
        if reason:
            bad.append((row, reason))

    acts: list[JSON] = []
    for key, status in (("promises_kept", "kept"), ("promises_broken", "broken")):
        rows = data.get(key, [])
        for row in rows if isinstance(rows, list) else []:
            info = row if isinstance(row, dict) else {}
            if status == "kept" and "job" in info:
                continue  # a reward paid as its job was done, handled above
            eid, n = person(info.get("person")), info.get("promise")
            mine = own(eid) if eid else []
            found = next((p for p in mine if p.get("n") == n), None) if type(n) is int else None
            reason = _text(info.get("reason"), "reason")
            if eid is None or found is None:
                bad.append((row, "there is no such promise"))
            elif found.get("status") != "open" or (eid, n) in changed:
                bad.append((row, "only an open promise that hasn't changed this turn"))
            elif reason is None:
                bad.append((row, "a kept or broken promise needs a one-line reason"))
            else:
                found.update(status=status, reason=reason)
                changed.add((eid, n))
                if status == "broken" and found.get("by") == "player":
                    said = found["what"].split()
                    word = " ".join(said[:10]) + ("…" if len(said) > 10 else "")
                    what = f"You broke your promise: {word}"
                    acts.append({"id": eid, "kind": BROKEN_ACT, "witness": "seen", "what": what})

    deltas = [
        StateDelta("set", eid, PROMISES, mine)
        for eid, mine in lists.items()
        if mine != promises(state, eid)
    ]
    return deltas, acts, bad


def with_acts(report: object, acts: list[JSON]) -> object:
    """``report`` with ``acts`` added for people who have no act of their own this turn."""
    if not acts or not isinstance(report, dict):
        return report
    current = report.get("acts")
    rows = current if isinstance(current, list) else []
    taken = {row.get("id") for row in rows if isinstance(row, dict)}
    extra = [act for act in acts if act["id"] not in taken]
    return {**report, "acts": [*rows, *extra]} if extra else report


def promise_lines(state: GameState, eid: str) -> list[str]:
    """Lines for the people brief: the open promises, then the broken, with the hidden
    intent of whoever promised (D-079)."""
    mine = promises(state, eid)
    shown = [p for p in mine if p.get("status") == "open"]
    shown += [p for p in mine if p.get("status") == "broken"]
    lines = []
    for p in shown[:SHOWN]:
        who = "they promised the player" if p.get("by") == "them" else "the player promised them"
        state_words = p.get("status", "open")
        if p.get("status") == "open" and p.get("intent"):
            state_words += f"; they {p['intent']}"
        lines.append(f"promise {p.get('n')} ({who}): {p.get('what')} [{state_words}]")
    return lines
