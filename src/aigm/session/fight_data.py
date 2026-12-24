"""A fight on a square board as plain data, for a view that draws and replays it (D-236, D-254).

Everything a view needs to know is here and nothing it could decide: the ruleset gives the
squares in reach and the chances, and the acts were written down as the dice fell. Squares
are named like ``D8``. Whoever the party hasn't noticed is left out by the ruleset.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping

from aigm.core import Event, GameState
from aigm.core.acts import acts_in
from aigm.core.board import FOES, OPEN, PARTY, Square, square_name, steps
from aigm.core.names import entity_title
from aigm.pipeline.intent import FREEFORM
from aigm.ruleset import JSON, Action, FightBoards, HitChances, Ruleset

_GROUND = str.maketrans({PARTY: OPEN, FOES: OPEN})
_NOT_MAP = ("starts", "picture", "party", "reach", "left", "lying")
"""What a board holds besides the map. Where foes may start could give a hidden one away."""


def fight_data(
    ruleset: Ruleset, state: GameState, pcs: list[str], events: Iterable[Event], actor: str | None
) -> JSON:
    """The fight now, and what happened in ``events``, oldest first. ``actor`` is who acts
    next, where the rules leave that to the player. ``map`` is ``None`` when no fight is on,
    or one without a square board; what happened up to the end is still there."""
    raw = state.to_json()
    out: JSON = {
        "turn": state.turn,
        "map": None,
        "figures": [],
        "actor": None,
        "reach": [],
        "targets": {},
        "events": [
            {"turn": event.turn, **act}
            for event in events
            if event.resolution is not None
            for act in acts_in(event.resolution.details)
        ],
    }
    if state.fight is None or not isinstance(ruleset, FightBoards):
        return out
    due = ruleset.turn_of(raw)
    able = [pc for pc in pcs if ruleset.cannot_act(Action(FREEFORM, pc), raw) is None]
    who = due or (actor if actor in able else next(iter(able), None))
    found = ruleset.fight_board(raw, who)
    if found is None:
        return out
    board, standing = found
    walks, size = board.get("reach", {}).get(who, {}), int(board.get("size", 1))
    left = board.get("left", {}).get(who, 0)
    out |= {
        "map": _map(board),
        "figures": _figures(ruleset, state, board, standing),
        "actor": who,
        "reach": [
            {
                "at": square_name(sq),
                "cost": walk.steps * size,
                "left": left - walk.steps * size,
                "path": [square_name(s) for s in walk.way],
            }
            for sq, walk in walks.items()
        ],
        "targets": _targets(ruleset, who, raw) if who is not None else {},
    }
    return out


def _map(board: JSON) -> JSON:
    data = {key: value for key, value in board.items() if key not in _NOT_MAP}
    data["rows"] = [row.translate(_GROUND) for row in data["rows"]]
    if data.get("floors"):
        data["floors"] = [
            {**floor, "rows": [row.translate(_GROUND) for row in floor["rows"]]}
            for floor in data["floors"]
        ]
    return {"unit": "m", **data}


def _figures(
    ruleset: Ruleset, state: GameState, board: JSON, standing: Mapping[str, Square]
) -> list[JSON]:
    lying = board.get("lying", {})
    at = {**{eid: square for eid, (square, _) in lying.items()}, **standing}
    party = set(board.get("party", ()))
    out = []
    for eid, square in at.items():
        if eid not in state.entities:
            continue
        attrs = state.entities[eid].attrs
        foes = [sq for e, sq in at.items() if (e in party) != (eid in party) and e not in lying]
        out.append(
            {
                "id": eid,
                "name": entity_title(attrs) or eid,
                "party": eid in party,
                "at": square_name(square),
                "facing": _facing(square, foes),
                "hp": ruleset.health(attrs),
                "lying": lying[eid][1] if eid in lying else None,
            }
        )
    return out


def _facing(square: Square, foes: list[Square]) -> int:
    """Degrees clockwise from the top of the map, toward the nearest foe on their feet. The
    rules know no facing, so it only says how a figure at rest is drawn."""
    if not foes:
        return 0
    foe = min(foes, key=lambda sq: steps(square, sq))
    return round(math.degrees(math.atan2(foe[0] - square[0], square[1] - foe[1]))) % 360


def _targets(ruleset: Ruleset, actor: str, state: JSON) -> dict[str, list[JSON]]:
    """By target, each press that attacks it, with its chance to hit."""
    panel = ruleset.panel(actor, state)
    if panel is None or not isinstance(ruleset, HitChances):
        return {}
    out: dict[str, list[JSON]] = {}
    for button in panel.buttons:
        for option, label in button.options if button.enabled else ():
            chance = ruleset.hit_chance(actor, button.id, option, state)
            if chance is not None:
                row = {"button": button.id, "option": option, "label": button.label}
                row |= {"target": label, "chance": chance.percent, "reasons": list(chance.reasons)}
                out.setdefault(chance.target, []).append(row)
    return out
