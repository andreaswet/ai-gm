"""How a setting pack's adventure and its side stories can end: code sees which way it went,
and the world shows it (D-337, D-344)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from aigm.core import CAMPAIGN_TARGET, GameState, apply_deltas
from aigm.core.standing import RELATIONSHIP, STANDING, moved, standing
from aigm.pipeline.deaths import dead, died_deltas
from aigm.pipeline.extraction import HOME
from aigm.pipeline.plan import PACK, Plan, end_plan, ended, finished, people_changed, plans_of
from aigm.pipeline.when import When
from aigm.ruleset import StateDelta

SIDE = "side_stories"
"""The campaign's record of side stories that are over."""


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
    needs: tuple[str, ...] = ()
    """Who must be alive for it to end this way."""

    def due(self, state: GameState) -> bool:
        return self.on.met(state) and not any(dead(state, who) for who in self.needs)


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
    end = next((e for e in endings if e.due(state)), None)
    if end is None or any(over == e.text for e in endings):
        return []
    return [end_plan(state, PACK, plan.moves, end.text), *_changed(state, end)]


def side_story_deltas(state: GameState, stories: Sequence[Ending]) -> list[StateDelta]:
    """The side stories that have come to their end and were not over yet, in the pack's
    order, each with all it changes. What one changes counts for the next. They are apart
    from the pack's adventure, which goes on or may be over already (D-344)."""
    deltas: list[StateDelta] = []
    for story in stories:
        over = _over(state)
        if story.id in over or not story.due(state):
            continue
        record = {**(state.campaign or {}), SIDE: {**over, story.id: state.turn}}
        new = [StateDelta("set", CAMPAIGN_TARGET, "", record), *_changed(state, story)]
        # The party is usually there to see it, so nobody is spared for being with them. Who
        # goes somewhere lives there from now on, and leaves the party in the story's own time.
        here = [who for who in state.scene.present if not dead(state, who)]
        new += [StateDelta("set", who, HOME, there) for who, there in story.goes if who in here]
        for who in story.dies:
            if who in here:
                new += died_deltas(state, who, story.text, state.scene.location)
        state = apply_deltas(state, new)
        deltas += new
    return deltas


def side_story_brief(state: GameState, stories: Sequence[Ending], guide: str) -> str:
    """Narrator context on the turn side stories ended, after ``guide``."""
    over = _over(state)
    lines = [f"- {s.text}" for s in stories if over.get(s.id) == state.turn]
    return "\n".join(["", guide, *lines]) if lines else ""


def _over(state: GameState) -> dict[str, int]:
    """The turn each side story ended on, by its ID."""
    record = (state.campaign or {}).get(SIDE)
    return dict(record) if isinstance(record, dict) else {}


def _changed(state: GameState, end: Ending) -> list[StateDelta]:
    """What ``end`` changes in the world: people, places and standing."""
    deltas = people_changed(state, end.dies, end.goes, end.text)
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
