"""Companions share the talking (D-274, #992).

Code keeps which companions spoke last, read from the spoken lines of each telling, and names
the one who has been quiet longest as the one to speak up. A companion the player turns to
answers, whoever's turn it is. In a calm moment, now and then, the same companion gets a
small moment of their own."""

from __future__ import annotations

from collections.abc import Collection
from string import Template

from aigm.core import CAMPAIGN_TARGET, GameState
from aigm.core.names import entity_title
from aigm.dice import BACKGROUND, Dice
from aigm.pipeline.companions import bond
from aigm.pipeline.deaths import dead
from aigm.pipeline.focus import _named, sidelined
from aigm.pipeline.habits import plain, speakers
from aigm.ruleset import JSON, StateDelta

VOICES = "voices"
"""The campaign key: ``spoke`` (companions, latest last) and ``moment`` (the turn of the last
small moment)."""
MOMENTS = ("joke", "complaint", "mind", "squabble")
"""What a small moment is, each a line in the prompt; a squabble needs two companions."""
MOMENT_ODDS = 5
"""One calm turn in this many brings a small moment."""
MOMENT_REST = 3
"""Turns from one small moment to the next, at least."""


def _record(state: GameState) -> JSON:
    record = (state.campaign or {}).get(VOICES)
    return record if isinstance(record, dict) else {}


def companions(state: GameState) -> list[str]:
    """The companions here who can talk, the one quiet longest first."""
    spoke = [e for e in _record(state).get("spoke", []) if isinstance(e, str)]
    here = [e for e in state.scene.present if bond(state, e) is not None and not dead(state, e)]
    return sorted(here, key=lambda e: spoke.index(e) if e in spoke else -1)


def _name(state: GameState, eid: str) -> str:
    return entity_title(state.entities[eid].attrs) or eid


def voices_brief(
    state: GameState,
    player_input: str,
    calm: bool,
    turn: int,
    dice: Dice,
    template: str,
    silent: Collection[str] = (),
) -> tuple[str, bool]:
    """The narrator's lines about whose turn it is to talk, and whether one is a small
    moment. ``calm`` is a turn with no fight, no roll and nothing else set up by code.
    ``silent`` are those who can't speak now, asleep or knocked out."""
    here = [e for e in companions(state) if e not in silent]
    if not here or state.fight:
        return "", False
    lines = dict(row.split(": ", 1) for row in template.splitlines() if row)
    if named := [e for e in here if _named(state, e, player_input)]:
        who = " and ".join(_name(state, e) for e in named)
        return "\n" + Template(lines["asked"]).substitute(name=who), False
    # Whoever kept cutting in stays out until the player turns to them (D-148).
    here = [e for e in here if e not in sidelined(state)]
    if not here:
        return "", False
    slots = {"name": _name(state, here[0])}
    last = _record(state).get("moment")
    if calm and (last is None or turn - last >= MOMENT_REST):
        (roll,) = dice.roll(1, MOMENT_ODDS, f"{BACKGROUND}a companion's moment")
        if roll == 1:
            kinds = MOMENTS if len(here) > 1 else MOMENTS[:-1]
            (pick,) = dice.roll(1, len(kinds), f"{BACKGROUND}which moment")
            other = _name(state, here[1]) if len(here) > 1 else ""
            text = Template(lines[kinds[pick - 1]]).substitute(**slots, other=other)
            return "\n" + text, True
    if len(here) < 2:
        return "", False
    return "\n" + Template(lines["turn"]).substitute(slots), False


def voices_deltas(state: GameState, narration: str, moment: int | None) -> list[StateDelta]:
    """Who spoke in this telling, kept for whose turn it is next; ``moment`` is this turn's
    number when it held a small moment."""
    old = _record(state)
    told = speakers(narration)
    spoke = [e for e in old.get("spoke", []) if e in state.entities]
    for eid in companions(state):
        name = plain(_name(state, eid))
        if " ".join(name) in told or name[0] in told:
            spoke = [*(e for e in spoke if e != eid), eid]
    new = {**({"spoke": spoke} if spoke else {}), **({"moment": m} if (m := moment) else {})}
    new = {**old, **new}
    if new == old:
        return []
    return [StateDelta("set", CAMPAIGN_TARGET, "", {**(state.campaign or {}), VOICES: new})]
