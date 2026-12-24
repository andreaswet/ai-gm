"""Places keep the map they were fought on (D-236, D-249).

When a fight on a board ends, the finished map is saved on its place, as the fight left it:
opened doors stay open, and who died there lies where they fell. A later fight there loads
it, whatever the map maker or the pack would make now. Where the living stood is dropped.
A whole region is too large to be one battlefield, so nothing is kept for it.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace

from aigm.core import GameState
from aigm.core.board import FALLEN, Board, Change, square_name
from aigm.core.delta import FIGHT_TARGET
from aigm.core.names import entity_title
from aigm.pipeline.curses import RISEN_FROM
from aigm.pipeline.extraction import LAST_PLACE
from aigm.ruleset import JSON, Resolution, StateDelta

FIGHT_MAPS = "fight_maps"
"""On a place: the maps it was fought on, by the kind of ground or a ready board's ID."""


def _key(board: Board) -> str:
    return board.environment or board.id


def _place(state: GameState, board: Board | None = None) -> str | None:
    """The place that keeps the map: the board's own, else where the party is."""
    pid = (board.place if board is not None else None) or state.scene.location
    place = state.entities.get(pid or "")
    if place is None or place.kind != "place":
        return None
    return place.id if board is not None and board.place else _unless_region(place.id, state)


def _unless_region(pid: str, state: GameState) -> str | None:
    return None if state.entities[pid].scale == "region" else pid


def kept_maps(state: GameState, own: str | None = None) -> dict[str, Board]:
    """The maps kept where the party is, the latest last, by their kind of ground; or those of
    the place ``own`` itself, by their ID.
    A body stays while its character is dead and was last seen where they fell, unless it got
    up again (D-336)."""
    pid = own or _place(state)
    saved = state.entities[pid].attrs.get(FIGHT_MAPS) if pid is not None else None

    up = {e.attrs.get(RISEN_FROM) for e in state.entities.values()}

    def lies(change: Change) -> bool:
        who = state.entities.get(change.who)
        if change.what != FALLEN or not change.who:
            return True
        return (
            who is not None
            and change.who not in up
            and who.attrs.get("dead") is True
            and who.attrs.get(LAST_PLACE) in (None, change.place or pid)
        )

    boards = [Board.from_json(data) for data in (saved or {}).values()]
    boards = [b for b in boards if (b.environment is None) == (own is not None)]
    return {_key(b): replace(b, changes=tuple(filter(lies, b.changes))) for b in boards}


def map_deltas(
    before: GameState, after: GameState, results: Iterable[Resolution | None]
) -> list[StateDelta]:
    """What saves the map of a fight that ended this turn on its place."""
    if after.fight:
        return []
    deltas = [d for done in results if done is not None for d in done.deltas]
    fights = [before.fight, *(d.value for d in deltas if d.target == FIGHT_TARGET)]
    # A sea fight's hex board has rows but no ID: it is cut from the chart each time (D-252).
    boards: list[JSON] = [
        f["board"] for f in fights if f and {"id", "rows"} <= (f.get("board") or {}).keys()
    ]
    if not boards:
        return []
    last = boards[-1]
    board = Board.from_json(last)
    pid = _place(before, board)
    if pid is None:
        return []
    here = before.scene.location or ""
    lying = {change.who for change in board.changes if change.what == FALLEN}
    fallen = [
        Change(
            *(FALLEN, square_name(tuple(spot)), eid, entity_title(who.attrs) or eid),
            place=str(who.attrs.get(LAST_PLACE) or here),
        )
        for eid, spot in last.get("at", {}).items()
        if eid not in lying
        and (who := after.entities.get(eid)) is not None
        and who.attrs.get("dead") is True
    ]
    changes = [
        replace(change, place=here) if change.what == FALLEN and not change.place else change
        for change in (*board.changes, *fallen)
    ]
    board = replace(board, changes=tuple(changes))
    kept = dict(after.entities[pid].attrs.get(FIGHT_MAPS) or {})
    kept.pop(_key(board), None)
    return [StateDelta("set", pid, FIGHT_MAPS, {**kept, _key(board): board.to_json()})]
