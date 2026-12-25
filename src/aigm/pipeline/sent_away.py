"""Someone the rules sent out of the scene stays out while the party is there (#877, D-228).

A foe who robs a beaten party and leaves, or flees a fight, is taken out of the scene by the
ruleset. A model may not write them back in at that place: the extractor's report, the
narration's ``shown`` list and the intent step's arrivals are all refused for them until the
party has been somewhere else.
"""

from __future__ import annotations

from collections.abc import Collection

from aigm.core import SCENE_TARGET, GameState
from aigm.pipeline.extraction import DroppedDelta, retired
from aigm.ruleset import StateDelta

SENT_AWAY = "sent_away"
"""A character's attribute: the place the rules took them out of the scene at."""
KEPT_AWAY = "the rules sent them away from here, and they don't come back while the party stays"


def sent_away_deltas(before: GameState, after: GameState, pcs: Collection[str]) -> list[StateDelta]:
    """Code's marks once the rules have played, the foes' attacks included: anyone the
    rules took out of the scene at the party's place is marked with it; a mark for another
    place is cleared, since the party has been elsewhere since."""
    here = before.scene.location or ""  # a scene with no place yet is a place too
    deltas = [
        StateDelta("set", eid, SENT_AWAY, None)
        for eid, entity in after.entities.items()
        if entity.attrs.get(SENT_AWAY) not in (None, here)
    ]
    if (after.scene.location or "") == here:
        deltas += [
            StateDelta("set", eid, SENT_AWAY, here)
            for eid in before.scene.present
            if eid not in after.scene.present and eid in after.entities and eid not in pcs
        ]
    return deltas


def kept_away(state: GameState, eid: str) -> bool:
    """Whether ``eid`` was sent away by the rules from where the party now is, or has left
    for good."""
    entity = state.entities.get(eid)
    if entity is not None and retired(entity.attrs):
        return True
    place = entity.attrs.get(SENT_AWAY) if entity is not None else None
    return place is not None and place == (state.scene.location or "")


def keep_away(
    deltas: list[StateDelta], state: GameState, dropped: list[DroppedDelta]
) -> list[StateDelta]:
    """``deltas`` without any that put someone the rules sent away back in the scene."""
    kept = []
    for delta in deltas:
        back = delta.op == "add" and delta.target == SCENE_TARGET and delta.path == "present"
        if back and isinstance(delta.value, str) and kept_away(state, delta.value):
            dropped.append(DroppedDelta({"arrived": delta.value}, KEPT_AWAY))
            continue
        kept.append(delta)
    return kept
