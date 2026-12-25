"""What the ruleset alone does between two turns, kept with the latest one (D-238, D-250)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace

from aigm.core import GameState, Leg
from aigm.dice import Roll
from aigm.pipeline.apply import _apply_checked, _committed_delta
from aigm.pipeline.pasts import past_deltas
from aigm.ruleset import Resolution, Ruleset


def as_leg(
    ruleset: Ruleset,
    state: GameState,
    resolution: Resolution,
    rolls: Sequence[Roll] = (),
    *,
    gear: bool = False,
) -> tuple[GameState, Leg, list[str]]:
    """The state after a resolution, the record to keep, and the entities it changed."""
    after, committed = state.copy(), []
    for delta in resolution.deltas:
        after = _apply_checked(ruleset, after, delta)
        committed.append(_committed_delta(after, delta))
    if gear:  # what a thing went through goes along with it (D-380)
        for delta in past_deltas(ruleset, state, after, after.party):
            after = _apply_checked(ruleset, after, delta)
            committed.append(delta)
    touched = dict.fromkeys(d.target for d in committed if d.target in after.entities)
    leg = Leg(replace(resolution, deltas=committed), tuple(rolls), gear)
    return after, leg, list(touched)
