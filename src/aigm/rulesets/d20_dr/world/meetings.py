"""Captains met at sea in their own ship (D-374, issue #1215).

The game master sends one to meet the heroes ``at sea`` (see ``developments``). The ruleset
makes them what the party meets on its next day under sail, in a real ship of their size and
with their share of hands. The captain's record keeps that ship as ``vessel``. Once the party is
done with it, code settles what became of it: sunk, taken, or theirs still, with the hands left.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence

from aigm.core import GameState
from aigm.core.delta import apply_recorded_delta
from aigm.core.state import IN_SIGHT_OF
from aigm.pipeline import deeds
from aigm.ruleset import (
    JSON,
    Ruleset,
    StateDelta,
)
from aigm.rulesets.d20_dr.offers import (
    CaptainShips,
    Coming,
)
from aigm.rulesets.d20_dr.world.captains import (
    CAPTAIN,
    CREW,
    ENTRANCES,
    VESSEL,
    busy_captains,
    captains,
    keep_delta,
    light,
    lived,
    record_of,
)
from aigm.rulesets.d20_dr.world.developments import AT_SEA, FIGHT, come_deltas, stale


def waiting(
    state: GameState, pcs: Collection[str], day: int, day_size: int, lines: Mapping[str, str]
) -> tuple[JSON, Coming] | None:
    """Who waits for the party at sea, for the record and for the ruleset, or ``None``."""
    found = next((n for n in record_of(state).get(ENTRANCES, []) if n["place"] == AT_SEA), None)
    if found is None or stale(state, found, day):
        return None
    eid = found["id"]
    captain = captains(state).get(eid) or light(state).get(eid)
    if captain is None or eid in busy_captains(state, {*state.scene.present, *pcs}):
        return None
    size, vessel = captain["ship"], captain.get(VESSEL, {})
    fights = found["wants"] == FIGHT
    _, text = come_deltas(state, found, day_size, lines[found["wants"]])
    ship = vessel.get("id") if vessel.get("size") == size else None
    return found, Coming(text, size, captain["crew"] / CREW[size], fights, ship)


def met_deltas(
    state: GameState, found: JSON, ship: str, day: int, day_size: int, clock: int
) -> list[StateDelta]:
    """The captain of ``found`` is aboard ``ship``, in sight of the party since ``clock``."""
    out, _ = come_deltas(state, found, day_size, "")
    for delta in out:
        state = apply_recorded_delta(state, delta)
    eid, record = found["id"], record_of(state)
    captain = state.entities[eid].attrs[CAPTAIN]
    vessel = {"id": ship, "size": captain["ship"], "at": clock}
    rest = [n for n in record[ENTRANCES] if n != found]
    return [
        *out,
        StateDelta("set", eid, CAPTAIN, {**captain, VESSEL: vessel}),
        keep_delta(state, {**record, ENTRANCES: rest, "entered": day}),
    ]


def vessel_deltas(
    state: GameState, ruleset: Ruleset, day: int, lines: Mapping[str, str]
) -> list[StateDelta]:
    """What became of each captain's ship that the party has met and is done with."""
    if state.fight or not isinstance(ruleset, CaptainShips):
        return []
    out: list[StateDelta] = []
    for eid, captain in captains(state).items():
        vessel = captain.get(VESSEL, {})
        if "at" not in vessel:
            continue
        place = state.entities.get(vessel["id"])
        now = ruleset.vessel(state.to_json(), vessel["id"])
        lost = now.lost if now is not None else "sunk"
        if not lost and place is not None and IN_SIGHT_OF in place.attrs:
            continue
        captain = {**captain}
        if lost or now is None:
            captain |= {"ship": 0, "crew": 0}
            del captain[VESSEL]
            lived(captain, lines[lost], day)
            rows: Sequence[JSON] = deeds.memories(state, eid)
            if not any(not m.get("good") and m.get("at", -1) >= vessel["at"] for m in rows):
                new = {"what": lines[f"{lost}_deed"], "good": False}
                new |= {"at": state.clock, "turn": state.turn}
                out.append(StateDelta("set", eid, deeds.REMEMBERS, [*rows, new]))
        else:
            captain["crew"] = round(now.manned * CREW[vessel["size"]])
            captain[VESSEL] = {k: v for k, v in vessel.items() if k != "at"}
            lived(captain, lines["beaten" if now.beaten else "parted"], day)
        out.append(StateDelta("set", eid, CAPTAIN, captain))
    return out
