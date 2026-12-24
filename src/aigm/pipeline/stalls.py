"""A stalled scene gets one move, from real game state (D-193).

Code counts the turns in a row that are not quiet (the intent step says, D-071) and have
no roll, no fight, no talk with someone present and no move to another place, in the
campaign record's ``stall``. At
``STALL_AT`` the narrator's brief asks for one move this turn, chosen from a list code
builds out of what the game already holds, and the count starts again.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Sequence

from aigm.core import CAMPAIGN_TARGET, GameState, entity_title
from aigm.pipeline.pace import FULL, GENTLE, pace
from aigm.ruleset import JSON, StateDelta

TALKING = "talking"
TALKING_SCHEMA: JSON = {
    TALKING: {
        "type": "boolean",
        "description": "True when the player's character speaks with someone present this "
        "turn: asks, answers, bargains or talks; false otherwise.",
    }
}
_QUOTED = re.compile(r'"[^"]*\w[^"]*"|“[^”]*\w[^”]*”')

STALL = "stall"
STALL_AT = 3
"""Stalled turns in a row before the narrator is asked for a move; to be tuned in play."""
_AT = {FULL: STALL_AT, GENTLE: 2 * STALL_AT}
"""By how hard the plot pushes; with it off, no move is asked for (D-277)."""
WANTS_SHOWN = 2

PRICE = "- An opportunity with a price: something the player would want, and what it costs."


def stalls(state: GameState) -> int:
    value = (state.campaign or {}).get(STALL)
    return value if type(value) is int and value > 0 else 0


def talking(data: object, player_input: str, state: GameState, pcs: Collection[str]) -> bool:
    """Whether the player's character talked with someone present this turn: a turn of
    conversation is never a stalled one. The intent step's answer, or quoted words, count
    only while a living character who is not a player character is in the scene."""
    listeners = [
        e
        for e in state.scene.present
        if e not in pcs
        and (entity := state.entities.get(e)) is not None
        and entity.kind == "character"
        and entity.attrs.get("dead") is not True
    ]
    said = isinstance(data, dict) and data.get(TALKING) is True
    return bool(listeners) and (said or bool(_QUOTED.search(player_input)))


def counted(before: GameState, calm: bool) -> tuple[int, bool]:
    """The count after this turn, and whether a move is due now. ``calm`` is a turn that
    is not quiet and had no roll and no fight; a move is checked after the narration."""
    due = _AT.get(pace(before))
    if due is None or not calm:
        return 0, False
    count = stalls(before) + 1
    return (0, True) if count >= due else (count, False)


def stall_deltas(before: GameState, after: GameState, count: int) -> list[StateDelta]:
    """The count saved, set back to nothing when the party moved this turn."""
    if after.scene.location != before.scene.location:
        count = 0
    if count == (after.campaign or {}).get(STALL, 0):
        return []
    return [StateDelta("set", CAMPAIGN_TARGET, "", {**(after.campaign or {}), STALL: count})]


def want_lines(state: GameState, pcs: Collection[str]) -> list[str]:
    """Someone present who wants something, for the list of moves."""
    lines = []
    for eid in state.scene.present:
        entity = state.entities.get(eid)
        sheet = entity.attrs.get("sheet") if entity is not None and eid not in pcs else None
        if isinstance(sheet, dict) and isinstance(sheet.get("wants"), str) and entity is not None:
            if entity.attrs.get("dead") is not True:
                name = entity_title(entity.attrs) or eid
                lines.append(f"- {name} acts on what they want: {sheet['wants']}")
    return lines[:WANTS_SHOWN]


def moves_brief(guide: str, lines: Sequence[str]) -> str:
    """The narrator's ask for one move, with the list code built."""
    return "\n" + guide + "\n" + "\n".join([*lines, PRICE])
