"""How a setting pack's adventure can end: code sees which way it went, and the world shows
it (D-337)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from aigm.core import GameState
from aigm.core.standing import RELATIONSHIP, STANDING, moved, standing
from aigm.pipeline.plan import PACK, Plan, end_plan, ended, finished, people_changed, plans_of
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


def ending_deltas(
    state: GameState, plan: Plan | None, endings: Sequence[Ending]
) -> list[StateDelta]:
    """The first ending that has come about, with all it changes, on the turn it does. The
    pack's adventure, its ``plan``, ends only once, so nothing more comes of the others. Run
    it after the plan's own upkeep too: an ending says more than that the plan was beaten."""
    if plan is None or plan not in plans_of(state, plan):  # it never ran in this campaign
        return []
    over = ended(state).get(PACK)
    if over is not None and finished(state).get(PACK) != state.turn:
        return []
    end = next((e for e in endings if e.on.met(state)), None)
    if end is None or any(over == e.text for e in endings):
        return []
    deltas = [end_plan(state, PACK, plan.moves, end.text)]
    deltas += people_changed(state, end.dies, end.goes, end.text)
    known = state.entities  # one added to the pack later may not be there
    deltas += [
        StateDelta("set", pid, "description", now)
        for pid, now in end.places.items()
        if pid in known
    ]
    for eid, points in end.standing.items():
        person = eid in known and known[eid].kind == "character"
        if eid not in known or (person and standing(known[eid].attrs) is None):
            continue  # nobody who knows the party
        key = RELATIONSHIP if person else STANDING
        deltas.append(StateDelta("set", eid, key, moved(known[eid].attrs, points, key)))
    return deltas
