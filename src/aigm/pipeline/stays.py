"""Companions told to wait, go home or come along (D-282, #1009).

The extractor reports an order with the player's own words; code keeps it on the companion
and holds them to it: they are at the place they were told to be whenever the party is, and
nowhere else, whatever a report says, until the player tells them to come along."""

from __future__ import annotations

from collections.abc import Collection, Iterable
from dataclasses import replace

from aigm.core import SCENE_TARGET, GameState
from aigm.pipeline.companions import _travels, stays_at, travelling_companions
from aigm.pipeline.extraction import HOME, LAST_PLACE
from aigm.pipeline.jobs import _said
from aigm.ruleset import JSON, STAYS, TRAVELLERS, Resolution, Ruleset, StateDelta

TOLD = "companions_told"
ORDERS = ("wait", "home", "come")
STAYS_SCHEMA: JSON = {
    "type": "array",
    "description": "Companions the player told, this turn and in so many words, to wait here "
    "(wait), to go to their home (home) or to come along again (come). Not for an errand.",
    "items": {
        "type": "object",
        "required": ["id", "order", "quote"],
        "properties": {
            "id": {"type": "string"},
            "order": {"type": "string", "enum": list(ORDERS)},
            "quote": {"type": "string", "description": "The player's words, copied exactly."},
        },
    },
}


def stays_open(state: GameState, before: Collection[str]) -> bool:
    """Whether a companion is here to be told, or was ``before`` the rules moved the party."""
    return any(_travels(state, eid) for eid in {*before, *state.scene.present})


def journeyed(results: Iterable[Resolution | None]) -> list[str] | None:
    """Who made the journeys the rules resolved this turn, or ``None`` without one."""
    made = [r.details[TRAVELLERS] for r in results if r is not None and TRAVELLERS in r.details]
    return [eid for party in made for eid in party] if made else None


def order_deltas(
    report: object,
    state: GameState,
    here: Collection[str],
    place: str | None,
    said: str,
    journey: Collection[str] | None = None,
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """The orders given this turn to companions who were ``here``, at ``place``, before
    anybody moved, and the refused ones with why. ``journey`` lists who made the one the
    rules resolved this turn, if any: whoever it left out stays."""
    deltas: list[StateDelta] = []
    bad: list[tuple[object, str]] = []
    rows = report.get(TOLD) if isinstance(report, dict) else None
    for row in rows if isinstance(rows, list) else []:
        info = row if isinstance(row, dict) else {}
        eid, order = info.get("id"), info.get("order")
        if not isinstance(eid, str) or eid not in here or not _travels(state, eid):
            bad.append((row, "only a companion present can be told to wait or come"))
        elif order not in ORDERS:
            bad.append((row, f"order must be one of {', '.join(ORDERS)}"))
        elif not _said(info.get("quote"), said):
            bad.append((row, "the quote must be the player's own words this turn"))
        elif state.fight:
            bad.append((row, "nobody is left behind in a fight"))
        elif order == "come":
            if stays_at(state, eid) is None:
                continue
            if journey is not None and eid not in journey:
                bad.append((row, "the journey was made without them"))
            else:
                deltas.append(StateDelta("set", eid, STAYS, None))
        else:
            home = state.entities[eid].attrs.get(HOME)
            goes = home if order == "home" and home in state.entities else place
            if goes in state.entities:
                deltas.append(StateDelta("set", eid, STAYS, goes))
                deltas.append(StateDelta("set", eid, LAST_PLACE, goes))
            else:
                bad.append((row, "nobody can wait where there is no saved place"))
    return deltas, bad


def called_deltas(
    ruleset: Ruleset, state: GameState, orders: Collection[StateDelta], report: object
) -> list[StateDelta]:
    """Those told to come along this turn, back with the party when the move left them
    behind: they still stayed when it was worked out. ``state`` is after ``orders``. Not
    someone who can't walk, as on any move."""
    came = [d.target for d in orders if d.path == STAYS and d.value is None]
    absent = [eid for eid in came if eid not in state.scene.present]
    there = replace(state, scene=replace(state.scene, present=[*state.scene.present, *absent]))
    follow = travelling_companions(ruleset, there, report)
    return [StateDelta("add", SCENE_TARGET, "present", eid) for eid in absent if eid in follow]


def held_deltas(state: GameState) -> list[StateDelta]:
    """Everyone with an order where it says: out of the scene when the party is elsewhere,
    and in it when the party is where they stay. Never during a fight.
    An order ends when the companion leaves for good, dies or goes on an errand."""
    if state.fight:
        return []
    here = state.scene.location
    deltas: list[StateDelta] = []
    for eid, entity in sorted(state.entities.items()):
        if entity.attrs.get(STAYS) is None:
            continue
        if (place := stays_at(state, eid)) is None:
            deltas.append(StateDelta("set", eid, STAYS, None))
            continue
        if eid in state.scene.present and place != here:
            deltas.append(StateDelta("remove", SCENE_TARGET, "present", eid))
        elif eid not in state.scene.present and place == here:
            deltas.append(StateDelta("add", SCENE_TARGET, "present", eid))
    return deltas
