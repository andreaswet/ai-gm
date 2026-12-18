"""A stalled scene gets one move, from real game state (D-193).

Code counts the turns in a row that are not quiet (the intent step says, D-071) and have
no roll, no fight and no move to another place, in the campaign record's ``stall``. At
``STALL_AT`` the narrator's brief asks for one move this turn, chosen from a list code
builds out of what the game already holds, and the count starts again.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence

from aigm.core import CAMPAIGN_TARGET, GameState, entity_title
from aigm.ruleset import StateDelta

STALL = "stall"
STALL_AT = 3
"""Stalled turns in a row before the narrator is asked for a move; to be tuned in play."""
WANTS_SHOWN = 2

PRICE = "- An opportunity with a price: something the player would want, and what it costs."


def stalls(state: GameState) -> int:
    value = (state.campaign or {}).get(STALL)
    return value if type(value) is int and 0 <= value < STALL_AT else 0


def counted(before: GameState, calm: bool) -> tuple[int, bool]:
    """The count after this turn, and whether a move is due now. ``calm`` is a turn that
    is not quiet and had no roll and no fight; a move is checked after the narration."""
    count = stalls(before) + 1 if calm else 0
    return (0, True) if count >= STALL_AT else (count, False)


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
