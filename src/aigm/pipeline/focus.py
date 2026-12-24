"""Scenes stay on the player's business (D-148, issue #643).

The extractor reports three habits it saw in the narration, each with a quote: someone
present cut in unaddressed and sidetracked the player's business (``cut_in``), a companion
listed the player's choices or asked what they do next (``listed``), and the question the
narration left the player with (``asked``). Code checks each quote, keeps a small record on
the campaign for the scene, and adds one line to the next narrator brief:

- someone who cut in two turns running goes back to their own business and stays out until
  the player's words name them;
- a companion who listed options says what they would do instead, or does it;
- a question the next player turn left unanswered (the intent says ``ignored``) is taken as
  answered and not raised again.

People whose home is the place (they run it or keep it) never count. The record is
dropped when the party's place changes.
"""

from __future__ import annotations

from collections.abc import Collection

from aigm.core import CAMPAIGN_TARGET, GameState
from aigm.core.names import entity_title
from aigm.pipeline.appointments import QUOTE_LIMIT, _quoted, _words
from aigm.pipeline.companions import bond
from aigm.pipeline.extraction import HOME
from aigm.pipeline.people import words
from aigm.ruleset import JSON, StateDelta

FOCUS = "focus"
"""The campaign key of the scene's record, kept by code."""
RUN = 2
"""Turns running that someone cuts in before they are sent back to their own business."""

_SAID = {
    "type": "object",
    "properties": {"who": {"type": "string"}, "quote": words(QUOTE_LIMIT)},
    "required": ["who", "quote"],
}
FOCUS_SCHEMA: JSON = {
    "type": "object",
    "properties": {
        "cut_in": {
            "type": "array",
            "items": _SAID,
            "description": "People present, not addressed, who spoke up while the player dealt "
            "with someone else and pulled the scene off the player's business.",
        },
        "listed": {
            "type": "array",
            "items": _SAID,
            "description": "Companions whose line listed the player's choices or asked what "
            "the player does next.",
        },
        "asked": {
            **_SAID,
            "description": "The question the narration ends on, put to the player.",
        },
    },
}


def _record(state: GameState) -> JSON:
    """This place's record, or an empty one once the party is somewhere else."""
    record = (state.campaign or {}).get(FOCUS)
    if not isinstance(record, dict) or record.get("at") != state.scene.location:
        return {}
    return record


def _name(state: GameState, eid: str) -> str:
    entity = state.entities.get(eid)
    return (entity_title(entity.attrs) if entity else None) or eid


_PLAIN = {"a", "an", "the", "old", "young", "of", "and", "little", "big"}
"""Words in a name too common to tell that the player meant that person."""


def _named(state: GameState, eid: str, player_input: str) -> bool:
    """Whether the player's words turn to ``eid``: its ID, or any telling word of its name
    ("Bram" for "Old Bram", "goblin" for "a goblin scout")."""
    text = set(_words(player_input))
    telling = {w for w in _words(_name(state, eid)) if w not in _PLAIN and len(w) > 2}
    return bool(text & telling) or eid.lower() in text


def ignored_schema(state: GameState) -> JSON | None:
    """The intent's ``ignored`` field while a question put to the player is open."""
    asked = _record(state).get("asked")
    if not isinstance(asked, str):
        return None
    return {
        "ignored": {
            "type": "boolean",
            "description": "True when the player's words leave this question unanswered: "
            f'"{asked}"',
        }
    }


def focus_brief(state: GameState, now: GameState, player_input: str, ignored: bool) -> str:
    """The narrator's lines from the record kept last turn (``state``, before this turn),
    for the scene as it is now (``now``): none once the party has moved on."""
    if now.scene.location != state.scene.location:
        return ""
    record = _record(state)
    lines = [
        f"{_name(state, eid)} goes back to their own business and stays out of the "
        "player's until the player turns to them."
        for eid in record.get("out", [])
        if eid in now.scene.present and not _named(state, eid, player_input)
    ]
    lines += [
        f"{_name(state, eid)} says what they would do, or does it, instead of listing the "
        "player's choices."
        for eid in record.get("listed", [])
        if eid in now.scene.present
    ]
    asked = record.get("asked")
    if ignored and isinstance(asked, str):
        lines.append(f'The player let "{asked}" pass: take it as answered; don\'t ask it again.')
    return "".join(f"\n{line}" for line in lines)


def sidelined(state: GameState) -> list[str]:
    """Who has been told to stay out of the player's business here until turned to."""
    return [e for e in _record(state).get("out", []) if isinstance(e, str)]


def focus_open(state: GameState, pcs: Collection[str]) -> bool:
    """Whether the extractor gets the field: someone other than the PCs is present."""
    return any(e not in pcs for e in state.scene.present)


def focus_deltas(
    output: object,
    before: GameState,
    state: GameState,
    pcs: Collection[str],
    player_input: str,
    narration: str,
) -> tuple[list[StateDelta], list[tuple[JSON, str]]]:
    """The scene's new record from this turn's report, and the rows code refused."""
    old = _record(before) if before.scene.location == state.scene.location else {}
    report = output.get(FOCUS) if isinstance(output, dict) else None
    report = report if isinstance(report, dict) else {}
    bad: list[tuple[JSON, str]] = []
    here = {p.id for p in state.place_chain(state.scene.location)}  # their home is here

    def good(key: str) -> list[str]:
        rows = report.get(key)
        who: list[str] = []
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict):
                continue
            eid = row.get("who")
            entity = state.entities.get(eid) if isinstance(eid, str) else None
            if entity is None or eid not in state.scene.present or eid in pcs:
                bad.append((row, "not someone present"))
            elif not _quoted(row.get("quote"), narration):
                bad.append((row, "quote not in the narration"))
            elif key == "cut_in" and entity.attrs.get(HOME) in here:
                bad.append((row, "they run this place"))
            elif key == "listed" and bond(state, eid) is None:
                bad.append((row, "not a companion"))
            elif eid not in who:
                who.append(eid)
        return who

    old_runs = old.get("runs", {})
    runs = {eid: old_runs.get(eid, 0) + 1 for eid in good("cut_in")}
    out = [
        eid
        for eid in old.get("out", [])
        if eid in state.scene.present and not _named(state, eid, player_input)
    ]
    out += [eid for eid, n in sorted(runs.items()) if n >= RUN and eid not in out]
    new: JSON = {"at": state.scene.location}
    if runs:
        new["runs"] = runs
    if out:
        new["out"] = out
    if listed := good("listed"):
        new["listed"] = listed
    asked = report.get("asked")
    if isinstance(asked, dict):
        if _quoted(asked.get("quote"), narration):
            new["asked"] = asked["quote"]
        else:
            bad.append((asked, "quote not in the narration"))
    if new == {"at": state.scene.location}:
        new = {}
    if new == ((state.campaign or {}).get(FOCUS) or {}):
        return [], bad
    record = {k: v for k, v in (state.campaign or {}).items() if k != FOCUS}
    if new:
        record[FOCUS] = new
    return [StateDelta("set", CAMPAIGN_TARGET, "", record)], bad
