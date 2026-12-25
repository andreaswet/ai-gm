"""What people went through together with the heroes (D-375, issue #1210).

Code decides what is big enough: a fight that ended, a finished job, or the death of someone
they knew. Everybody with a name who was there and is no enemy keeps it, in the words of the
turn's own plain line of what happened. Nothing is forgotten; a prompt gets what fits.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable
from string import Template

from aigm.core import GameState, Scene
from aigm.core.delta import FIGHT_TARGET
from aigm.core.names import entity_name
from aigm.dice import Dice
from aigm.pipeline.deaths import dead
from aigm.pipeline.deeds import fitting
from aigm.pipeline.extraction import JOB
from aigm.pipeline.rounds import fighters
from aigm.ruleset import ALLY, JSON, Resolution, StateDelta

SHARED = "shared"
"""What a person went through with the heroes: ``{"what", "at", "turn", "place"}`` rows."""


def shared(state: GameState, eid: str) -> list[JSON]:
    rows = state.entities[eid].attrs.get(SHARED)
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def _fights(before: GameState, results: Iterable[Resolution | None]) -> list[JSON]:
    """The fight as it stood before and after each step, one won in its first round too."""
    deltas = (d for done in results if done is not None for d in done.deltas)
    seen = (before.fight, *(d.value for d in deltas if d.target == FIGHT_TARGET))
    return [fight for fight in seen if isinstance(fight, dict)]


def _big(before: GameState, told: Scene, state: GameState, foes: Collection[str]) -> bool:
    lost = any(
        e.kind == "character" and entity_name(e.attrs) and not dead(before, eid)
        for eid in (*before.scene.present, *told.present)
        if eid not in foes and (e := state.entities.get(eid)) is not None and dead(state, eid)
    )
    return lost or any(
        e.kind == JOB
        and e.attrs.get("status") == "done"
        and (old := before.entities.get(eid)) is not None
        and old.attrs.get("status") != "done"
        for eid, e in state.entities.items()
    )


def shared_deltas(
    before: GameState,
    told: Scene,
    state: GameState,
    pcs: Collection[str],
    happened: str | None,
    results: Iterable[Resolution | None] = (),
) -> list[StateDelta]:
    """The turn ``happened`` tells of, kept with everybody who went through it, when it was
    one to remember. ``told`` is the scene as the narrator had it, ``results`` what the rules
    did between ``before`` and ``state``.

    Who saw it keeps it, also when they left since. A fight was where the heroes set out
    from. Anything else may be where they arrived, so of those who were with them elsewhere
    only the ones who came along surely saw it."""
    fights = _fights(before, results)
    foes = {
        eid
        for fight in fights
        for eid in fighters(fight)
        if eid not in pcs
        and not any(
            eid in s.entities and s.entities[eid].attrs.get(mark) is True
            for s in (before, state)
            for mark in (ALLY, "companion")
        )
    }
    over = bool(fights) and not state.fight
    if not happened or not (over or _big(before, told, state, foes)):
        return []
    place = (before if over else state).scene.location
    witnesses = dict.fromkeys(
        eid
        for scene in (before.scene, told)
        for eid in scene.present
        if scene.location == place or (not over and eid in state.scene.present)
    )
    row: JSON = {"what": happened, "at": state.clock, "turn": state.turn}
    if place in state.entities:
        row["place"] = place
    return [
        StateDelta("set", eid, SHARED, [*shared(state, eid), row])
        for eid in witnesses
        if eid not in pcs
        and eid not in foes
        and (e := state.entities.get(eid)) is not None
        and e.kind == "character"
        and entity_name(e.attrs)
        and e.attrs.get("knows_player")
        and not dead(state, eid)
    ]


def shared_lines(state: GameState, eid: str) -> list[str]:
    """What the person went through with the heroes, for the narrator's people brief."""
    return [f'was there when: "{m["what"]}"' for m in fitting(state, shared(state, eid))]


def shared_back(state: GameState, eid: str, dice: Dice, line: str) -> str:
    """One thing they went through together, for somebody who comes back."""
    rows = shared(state, eid)
    if not rows:
        return ""
    (pick,) = dice.roll(1, len(rows), label="what they went through together")
    return " " + Template(line).safe_substitute(what=rows[pick - 1]["what"])
