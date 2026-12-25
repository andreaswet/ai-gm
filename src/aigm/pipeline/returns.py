"""Old acquaintances come back on their own (D-147, issue #642).

Code keeps the game day each named character was last with the party (``last_day``, next to
D-032's ``last_place``). Once a game day, outside fights and quiet scenes (the intent says
``quiet``, D-071), code rolls with the turn's dice whether someone the player knows, alive
and away long enough, comes back, and how:

- **meeting**: they cross paths where the party is, on their own business (their last place
  or home is in the same wider place as the party);
- **visit**: they come looking for the player with a reason of their own (a friendly score);
- **word**: a letter or a traveller brings news from them and one small ask;
- **grudge**: someone hostile, or holding a promise the player broke, is here and has not
  forgotten. No fight unless the player starts one.

Code moves them into the scene for a meeting, a visit or a grudge; word moves nobody. The
narrator gets one line and only tells it.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence

from aigm.core import CAMPAIGN_TARGET, SCENE_TARGET, GameState
from aigm.core.names import entity_title
from aigm.dice import Dice
from aigm.pipeline.companions import stays_at
from aigm.pipeline.deaths import dead
from aigm.pipeline.errands import ERRAND
from aigm.pipeline.extraction import HOME, LAST_PLACE, retired
from aigm.pipeline.promises import promises
from aigm.pipeline.relations import relationship, step
from aigm.ruleset import JSON, ClockUnit, StateDelta

LAST_DAY = "last_day"
"""The game day a character was last with the party, kept by code."""
DAYS_APART = 7
"""Days away before someone may come back: about a week of game time."""
CHANCE = 3
"""One chance in this many, once a game day, that someone comes back."""
HOSTILE = ("Hostile", "Unfriendly")
FRIENDLY = ("Warm", "Friendly", "Close")
QUIET_SCHEMA: JSON = {
    "quiet": {
        "type": "boolean",
        "description": "True when this turn is a quiet moment: rest, a meal, sleep, training, "
        "easy travel or a tender scene; false otherwise.",
    }
}


def today(state: GameState, units: Sequence[ClockUnit]) -> int | None:
    return state.clock // units[-1].size if units else None


def parted_deltas(
    state: GameState, was_here: Collection[str], pcs: Collection[str], units: Sequence[ClockUnit]
) -> list[StateDelta]:
    """Everyone who was with the party this turn and is not now parted from it today."""
    day = today(state, units)
    if day is None:
        return []
    return [
        StateDelta("set", eid, LAST_DAY, day)
        for eid in was_here
        if eid not in pcs
        and eid not in state.scene.present
        and (e := state.entities.get(eid)) is not None
        and e.kind == "character"
        and e.attrs.get(LAST_DAY) != day
    ]


def return_open(state: GameState, units: Sequence[ClockUnit]) -> bool:
    """Whether today's roll is still to come: a clock, no fight, not rolled today."""
    day = today(state, units)
    return day is not None and not state.fight and (state.campaign or {}).get("return_day") != day


def local(state: GameState, pid: object) -> set[str]:
    """A place and those around it, up to its nearest region: not the wider world beyond."""
    ids: set[str] = set()
    for place in state.place_chain(pid if isinstance(pid, str) else None):
        ids.add(place.id)
        if place.scale == "region":
            break
    return ids


def _near(state: GameState, eid: str) -> bool:
    """Whether ``eid``'s last place or home shares the party's nearest region."""
    here = local(state, state.scene.location)
    attrs = state.entities[eid].attrs
    return any(here & local(state, attrs.get(key)) for key in (LAST_PLACE, HOME))


def _kind(state: GameState, eid: str, pcs: Collection[str], roll: int) -> str | None:
    felt = relationship(state, eid)
    mood = step(felt["score"]) if felt else "Neutral"
    broken = any(
        p.get("status") == "broken" and p.get("by") == "player" for p in promises(state, eid)
    )
    if mood in HOSTILE or broken:
        return "grudge"
    kinds = ["word"]
    if mood in FRIENDLY:
        kinds.append("visit")
    if _near(state, eid):
        kinds.append("meeting")
    return kinds[roll % len(kinds)]


def candidates(state: GameState, pcs: Collection[str], units: Sequence[ClockUnit]) -> list[str]:
    """Known, living, absent people away at least :data:`DAYS_APART` days."""
    day = today(state, units)
    if day is None:
        return []
    return [
        eid
        for eid, e in sorted(state.entities.items())
        if e.kind == "character"
        and eid not in pcs
        and eid not in state.scene.present
        and not dead(state, eid)
        and not retired(e.attrs)
        and e.attrs.get("knows_player")
        and e.attrs.get(ERRAND) is None  # away on an errand, or held (D-149)
        and stays_at(state, eid) is None  # told to stay where they are (D-282)
        and type(e.attrs.get(LAST_DAY)) is int
        and day - e.attrs[LAST_DAY] >= DAYS_APART
    ]


def return_deltas(
    state: GameState,
    pcs: Collection[str],
    units: Sequence[ClockUnit],
    dice: Dice,
    quiet: bool,
) -> tuple[list[StateDelta], str]:
    """Today's roll for someone to come back, and the brief's line. A quiet turn waits."""
    if quiet or not return_open(state, units):
        return [], ""
    day = today(state, units)
    who = candidates(state, pcs, units)
    if not who:
        return [], ""
    record = {**(state.campaign or {}), "return_day": day}
    deltas = [StateDelta("set", CAMPAIGN_TARGET, "", record)]
    (hit,) = dice.roll(1, CHANCE, label="an old acquaintance comes back")
    if hit != 1:
        return deltas, ""
    (pick,) = dice.roll(1, len(who), label="who comes back")
    eid = who[pick - 1]
    (way,) = dice.roll(1, 6, label="how they come back")
    kind = _kind(state, eid, pcs, way)
    if kind is None:
        return deltas, ""
    attrs = state.entities[eid].attrs
    name = entity_title(attrs) or eid
    last = state.entities.get(attrs.get(LAST_PLACE))
    where = f" at {entity_title(last.attrs) or last.id}" if last else ""
    apart = day - attrs[LAST_DAY]
    if kind != "word":
        deltas.append(StateDelta("add", SCENE_TARGET, "present", eid))
    lines = {
        "meeting": "crosses the party's path here, on their own business",
        "visit": "has come looking for the player, with a reason of their own",
        "word": "sends word by letter or a traveller: their news and one small ask",
        "grudge": "is here and has not forgotten what the player did; no fight unless the "
        "player starts one",
    }
    return deltas, (
        f"\nAn old acquaintance returns (code chose this; tell it): {name}, last with the party "
        f"{apart} days ago{where}, {lines[kind]}."
    )
