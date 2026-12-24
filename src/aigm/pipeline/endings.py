"""How a setting pack's adventure can end: code sees which way it went, and the world shows
it (D-337)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from aigm.core import CAMPAIGN_TARGET, GameState
from aigm.core.standing import HIGH, LOW, RELATIONSHIP, STANDING, moved, standing
from aigm.pipeline.plan import PACK, PLAN, ended, finished, people_changed
from aigm.pipeline.when import When
from aigm.ruleset import StateDelta


@dataclass(frozen=True)
class Ending:
    id: str
    on: When
    """What brings it about."""
    text: str
    """How it ended, for the narrator and for whoever makes up the next adventure."""
    dies: tuple[str, ...] = ()
    goes: tuple[tuple[str, str], ...] = ()
    places: Mapping[str, str] = field(default_factory=dict)
    """Places that are not what they were, each with its new description."""
    standing: Mapping[str, int] = field(default_factory=dict)
    """Points each group, or person who knows the party, thinks better or worse of it."""


def ending_deltas(state: GameState, endings: Sequence[Ending]) -> list[StateDelta]:
    """The first ending that has come about, with all it changes, on the turn it does. The
    pack's adventure ends only once, so nothing more comes of the others. Run it after the
    plan's own upkeep: an ending says more than that the plan was beaten."""
    over = ended(state).get(PACK)
    if over is not None and finished(state).get(PACK) != state.turn:
        return []
    end = next((e for e in endings if e.on.met(state)), None)
    if end is None or any(over == e.text for e in endings):
        return []
    record = dict((state.campaign or {}).get(PLAN) or {})
    record["ended"] = {**ended(state), PACK: end.text}
    record["finished"] = {**finished(state), PACK: state.turn}
    campaign = {**(state.campaign or {}), PLAN: record}
    deltas = [StateDelta("set", CAMPAIGN_TARGET, "", campaign)]
    deltas += people_changed(state, end.dies, end.goes, end.text)
    deltas += [StateDelta("set", pid, "description", now) for pid, now in end.places.items()]
    for eid, points in end.standing.items():
        attrs = state.entities[eid].attrs
        if state.entities[eid].kind != "character":
            deltas.append(StateDelta("set", eid, STANDING, moved(attrs, points)))
        elif (score := standing(attrs)) is not None:
            score = max(LOW, min(HIGH, score + points))
            deltas.append(
                StateDelta("set", eid, RELATIONSHIP, {**attrs[RELATIONSHIP], "score": score})
            )
    return deltas
