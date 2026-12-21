"""Things set for a later time on the game clock (D-084, issue #307).

When the story sets something for later (a fair in 3 days, a ship at dawn, a ransom
deadline), the extractor reports an ``appointments`` row: ``what``, an optional ``where``
and ``who``, ``when`` as an amount of the ruleset's clock units from now, and ``quote``,
the words in the narration that set it. Only the GM side sets one (D-077): the quote must
be in the narration, never only the player's words. Code turns ``when`` into a clock time
and keeps the appointment as an entity of kind ``appointment``, which only code writes.

The narrator brief lists open appointments due within ``SOON`` (one of the ruleset's
largest clock unit), and, once, those whose time passed, which code then marks missed.
The extractor may close one as done or called off.
"""

from __future__ import annotations

from collections.abc import Collection

from aigm.core import GameState
from aigm.core.clock import clock_label
from aigm.core.names import entity_title
from aigm.pipeline.people import words
from aigm.ruleset import JSON, ClockUnit, StateDelta

APPOINTMENT = "appointment"
CLOSED = ("done", "called off")
LIMITS = {"what": 15, "reason": 25}
QUOTE_LIMIT = 30
MAX_OPEN = 8
"""The most open appointments kept at once."""
SOON = 1
"""How far ahead the brief looks: this many of the ruleset's largest clock unit."""

_TEXT: JSON = {"type": "string"}

APPOINTMENT_SCHEMAS: JSON = {
    "appointments": {
        "type": "array",
        "description": "Things the story set for a later time this turn.",
        "items": {
            "type": "object",
            "required": ["what", "when", "quote"],
            "properties": {
                "what": words(LIMITS["what"]),
                "where": _TEXT,
                "who": {"type": "array", "items": _TEXT},
                "when": {
                    "type": "object",
                    "required": ["amount", "unit"],
                    "properties": {"amount": {"type": "integer", "minimum": 1}, "unit": _TEXT},
                },
                "quote": words(QUOTE_LIMIT),
            },
        },
    },
    "appointments_closed": {
        "type": "array",
        "description": "Open appointments that happened or were called off this turn.",
        "items": {
            "type": "object",
            "required": ["appointment", "status", "reason"],
            "properties": {
                "appointment": _TEXT,
                "status": {"enum": list(CLOSED)},
                "reason": words(LIMITS["reason"]),
            },
        },
    },
}


def appointments(state: GameState, status: str = "open") -> dict[str, JSON]:
    return {
        eid: e.attrs
        for eid, e in sorted(state.entities.items())
        if e.kind == APPOINTMENT and e.attrs.get("status") == status
    }


def _text(value: object, key: str) -> str | None:
    if not isinstance(value, str):
        return None
    words = value.split()
    return " ".join(words) if words and len(words) <= LIMITS[key] else None


def _words(text: str) -> list[str]:
    return "".join(c.lower() if c.isalnum() else " " for c in text).split()


def _quoted(quote: object, narration: str) -> bool:
    if not isinstance(quote, str) or len(quote.split()) > QUOTE_LIMIT:
        return False
    said, text = _words(quote), _words(narration)
    return bool(said) and any(text[i : i + len(said)] == said for i in range(len(text)))


def _new_id(state: GameState, taken: Collection[str]) -> str:
    n = 1
    while f"{APPOINTMENT}_{n}" in state.entities or f"{APPOINTMENT}_{n}" in taken:
        n += 1
    return f"{APPOINTMENT}_{n}"


def _rows(data: JSON, key: str, bad: list[tuple[object, str]]) -> list[object]:
    rows = data.get(key, [])
    if isinstance(rows, list):
        return rows
    bad.append((rows, f"{key} must be a list"))
    return []


def _record(
    row: JSON, state: GameState, units: tuple[ClockUnit, ...], narration: str
) -> JSON | str:
    what = _text(row.get("what"), "what")
    when = row.get("when") if isinstance(row.get("when"), dict) else {}
    amount, name = when.get("amount"), when.get("unit")
    unit = next((u for u in units if u.name == name), None)
    where, who = row.get("where"), row.get("who", [])
    if what is None:
        return f"what must be one line of at most {LIMITS['what']} words"
    if unit is None or not isinstance(amount, int) or isinstance(amount, bool) or amount < 1:
        named = ", ".join(u.name for u in units) or "none: this game has no clock"
        return f"when needs a whole amount of at least 1 of a clock unit ({named})"
    if not _quoted(row.get("quote"), narration):
        return "an appointment is set only by words in the narration"
    place = state.entities.get(where) if isinstance(where, str) else None
    if where is not None and (place is None or place.kind != "place"):
        return "where must be a saved place's ID"
    if not isinstance(who, list) or not all(
        isinstance(w, str) and w in state.entities and state.entities[w].kind == "character"
        for w in who
    ):
        return "who must be saved characters' IDs"
    record: JSON = {
        "kind": APPOINTMENT,
        "what": what,
        "at": state.clock + amount * unit.size,
        "status": "open",
    }
    if where is not None:
        record["where"] = where
    if who:
        record["who"] = list(dict.fromkeys(who))
    return record


def appointment_deltas(
    report: object, state: GameState, units: tuple[ClockUnit, ...], narration: str
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """Code's changes from the extractor's appointment lists, and the rejected rows."""
    data = report if isinstance(report, dict) else {}
    bad: list[tuple[object, str]] = []
    deltas: list[StateDelta] = []
    made: dict[str, JSON] = {}
    open_now = appointments(state)
    for row in _rows(data, "appointments", bad):
        record = _record(row if isinstance(row, dict) else {}, state, units, narration)
        if isinstance(record, str):
            bad.append((row, record))
        elif len(open_now) + len(made) >= MAX_OPEN:
            bad.append((row, f"there are already {MAX_OPEN} open appointments"))
        elif any(r["what"] == record["what"] for r in (*open_now.values(), *made.values())):
            bad.append((row, "that appointment is already kept"))
        else:
            made[_new_id(state, made)] = record
    deltas += [StateDelta("create", aid, "", record) for aid, record in made.items()]
    closed: set[str] = set()
    for row in _rows(data, "appointments_closed", bad):
        info = row if isinstance(row, dict) else {}
        aid, status = info.get("appointment"), info.get("status")
        reason = _text(info.get("reason"), "reason")
        if not isinstance(aid, str) or aid not in open_now or aid in closed:
            bad.append((row, "there is no such open appointment"))
        elif status not in CLOSED or reason is None:
            bad.append((row, "give a status (done or called off) and a one-line reason"))
        else:
            closed.add(aid)
            deltas.append(StateDelta("set", aid, "status", status))
            deltas.append(StateDelta("set", aid, "reason", reason))
    return deltas, bad


def _line(state: GameState, aid: str, record: JSON, units: tuple[ClockUnit, ...]) -> str:
    where = record.get("where")
    who = [
        entity_title(state.entities[w].attrs) or w
        for w in record.get("who", [])
        if w in state.entities
    ]
    line = f"- {aid}: {record['what']}"
    if isinstance(where, str) and where in state.entities:
        line += f", at {entity_title(state.entities[where].attrs) or where}"
    if who:
        line += f", with {', '.join(who)}"
    return f"{line} ({clock_label(record['at'], units)})"


def clock_text(clock: int, units: tuple[ClockUnit, ...]) -> str:
    """The time now and the clock units with their sizes, for the extractor to turn "at
    dawn" or "on day 4" into an amount from now; ``(none)`` in a game with no clock."""
    if not units:
        return "(none)"
    sizes = [f"{units[0].name} (the smallest)"]
    sizes += [
        f"1 {big.name} = {big.size // small.size} {small.name}"
        + (f" ({', '.join(small.names)})" if small.names else "")
        for small, big in zip(units, units[1:], strict=False)
    ]
    return f"Now: {clock_label(clock, units)}. Units: {'; '.join(sizes)}."


def appointments_brief(state: GameState, units: tuple[ClockUnit, ...]) -> str:
    """Narrator context: open appointments due soon, and those whose time has passed."""
    if not units:
        return ""
    soon = state.clock + SOON * units[-1].size
    due = appointments(state)
    coming = [_line(state, a, r, units) for a, r in due.items() if state.clock < r["at"] <= soon]
    passed = [_line(state, a, r, units) for a, r in due.items() if r["at"] <= state.clock]
    parts = []
    if coming:
        parts.append(f"Coming up (now {clock_label(state.clock, units)}):\n" + "\n".join(coming))
    if passed:
        parts.append(
            "Their time has passed; it happened without the player unless the story shows "
            "otherwise:\n" + "\n".join(passed)
        )
    return "\n\nThings set for a time on the clock:\n" + "\n".join(parts) if parts else ""


def missed_deltas(state: GameState) -> list[StateDelta]:
    """Open appointments whose time passed are marked missed, after the brief showed them."""
    return [
        StateDelta("set", aid, "status", "missed")
        for aid, record in appointments(state).items()
        if record["at"] <= state.clock
    ]
