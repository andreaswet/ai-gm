"""What a setting pack can wait for: things that code already keeps (D-336)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from aigm.core import GameState
from aigm.core.state import LAST_PLACE
from aigm.pipeline.deaths import dead
from aigm.pipeline.plan import settled_moves
from aigm.pipeline.tasks import TASKS


@dataclass(frozen=True)
class When:
    """It has come about once any one of these is true."""

    dead: tuple[str, ...] = ()
    """One of these people is dead,"""
    moves: tuple[str, ...] = ()
    """one of these moves of the plan is over,"""
    tasks: tuple[str, ...] = ()
    """one of these tasks is done,"""
    at: Mapping[str, str] = field(default_factory=dict)
    """or one of these people, alive, is at their place."""

    def met(self, state: GameState) -> bool:
        done = {
            t.get("id")
            for place in state.entities.values()
            for t in place.attrs.get(TASKS) or ()
            if isinstance(t, dict) and t.get("status") == "done"
        }
        return (
            any(dead(state, who) for who in self.dead)
            or not settled_moves(state).isdisjoint(self.moves)
            or not done.isdisjoint(self.tasks)
            or any(
                not dead(state, who) and place in _around(state, who)
                for who, place in self.at.items()
            )
        )


def whereabouts(state: GameState, eid: str) -> str | None:
    """Where someone is: with the party while they are in the scene, dead or alive, else where
    they were last seen. A player character's last place isn't kept up (D-032)."""
    if eid in (*state.scene.present, *state.party):
        return state.scene.location
    person = state.entities.get(eid)
    return person.attrs.get(LAST_PLACE) if person else None


def _around(state: GameState, who: str) -> set[str]:
    return {p.id for p in state.place_chain(whereabouts(state, who))}
