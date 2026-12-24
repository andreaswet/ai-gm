"""A setting's curse: the dead of a region rise again at sunset, until it is lifted (D-336).

Code counts the sunsets since each death. The person stays dead in the records, so their jobs,
plans and secrets are over; what gets up is a new foe, there once the party is at the place.
A named one the pack lists comes back as themselves, at their own place. Whoever rose once
and falls again stays down."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field

from aigm.core import CAMPAIGN_TARGET, SCENE_TARGET, GameState, entity_title
from aigm.core.state import LAST_PLACE, WAS_HERO
from aigm.pipeline.deaths import dead
from aigm.pipeline.extraction import HOME
from aigm.pipeline.intent import WAITING_FOE
from aigm.pipeline.when import When
from aigm.ruleset import JSON, START_FOE, ClockUnit, Rises, Ruleset, StateDelta

CURSE = "curse"
"""The campaign record: ``died``, the sunsets there had been at each death; ``lifted``, the
turn it ended, and ``told`` once the narrator had it."""
RISEN_FROM = "risen_from"
"""On a foe that got up: whose body it is."""


@dataclass(frozen=True)
class Curse:
    region: str
    rises_as: str
    """The foe sheet of whoever gets up."""
    lifted: str
    """What the party sees when it ends, for the narrator."""
    returns: Mapping[str, str] = field(default_factory=dict)
    """People who come back as themselves, each with the place they come back at."""
    ends: When = field(default_factory=When)
    """What lifts it for good."""


def sunsets(clock: int, units: tuple[ClockUnit, ...]) -> int:
    """How many times the sun has set; on a clock without dark hours, how many days began."""
    part = units[-2] if len(units) > 1 else None
    dusk = part.names.index(part.dark[0]) * part.size if part and part.dark else 0
    return (clock - dusk) // units[-1].size + 1


def _lies_at(state: GameState, eid: str) -> str | None:
    """Where a body is: with the party while it is in the scene, else where it was last."""
    if eid in state.scene.present:
        return state.scene.location
    return state.entities[eid].attrs.get(LAST_PLACE)


def is_lifted(state: GameState) -> bool:
    return "lifted" in _record(state)


def _fallen(
    state: GameState,
    curse: Curse | None,
    ruleset: Ruleset,
    units: tuple[ClockUnit, ...],
    pcs: Collection[str],
) -> dict[str, int]:
    """Who may rise, each with the sunsets there had been when they died."""
    if curse is None or not units or is_lifted(state) or not isinstance(ruleset, Rises):
        return {}
    was, now = _record(state).get("died", {}), sunsets(state.clock, units)
    up = {e.attrs.get(RISEN_FROM) for e in state.entities.values()}  # nobody rises twice
    return {
        eid: was.get(eid, now)
        for eid, who in state.entities.items()
        if who.kind == "character"
        and dead(state, eid)
        and eid not in up.union(pcs)
        and WAS_HERO not in who.attrs
        and curse.region in {p.id for p in state.place_chain(_lies_at(state, eid))}
        and (eid in curse.returns or (RISEN_FROM not in who.attrs and ruleset.can_rise(who.attrs)))
    }


def death_notes(
    state: GameState,
    curse: Curse | None,
    ruleset: Ruleset,
    units: tuple[ClockUnit, ...],
    pcs: Collection[str],
) -> list[StateDelta]:
    """Keep by which sunset each of the dead fell. Run it before time moves on."""
    return _noted(state, _fallen(state, curse, ruleset, units, pcs))


def _noted(state: GameState, died: dict[str, int]) -> list[StateDelta]:
    if is_lifted(state) or died == _record(state).get("died", {}):
        return []
    return [_set(state, {"died": died} if died else {})]


def curse_deltas(
    state: GameState,
    curse: Curse | None,
    ruleset: Ruleset,
    units: tuple[ClockUnit, ...],
    pcs: Collection[str],
) -> tuple[list[StateDelta], list[str]]:
    """Raise the dead whose sunset has come, or end the curse; with the names of those who
    got up before the party. A fight is fought out first, and a body waits for the party."""
    if curse is None or is_lifted(state) or not isinstance(ruleset, Rises):
        return [], []
    if curse.ends.met(state):
        return [_set(state, {"lifted": state.turn})], []
    died = _fallen(state, curse, ruleset, units, pcs)
    here, deltas, names = state.scene.location, [], []
    for eid, fell in list(died.items()):
        attrs, back = state.entities[eid].attrs, curse.returns.get(eid)
        if state.fight or fell >= sunsets(state.clock, units):
            continue
        if back is None and _lies_at(state, eid) != here:
            continue
        del died[eid]
        name, up = entity_title(attrs) or eid, eid
        if back is not None:
            deltas += [StateDelta("set", eid, k, v) for k, v in ruleset.stand_up(attrs).items()]
            deltas += [StateDelta("set", eid, key, back) for key in (HOME, LAST_PLACE)]
        else:
            up = f"{eid}_risen"
            while up in state.entities:
                up += "_"
            foe = {"kind": "character", **_risen(eid, name, curse.rises_as, here)}
            if LAST_PLACE in attrs:
                deltas.append(StateDelta("remove", eid, LAST_PLACE))
            deltas.append(StateDelta("create", up, "", foe))
        lies, stands = eid in state.scene.present, back in (None, here)
        if lies and not (stands and up == eid):  # no body lies there now
            deltas.append(StateDelta("remove", SCENE_TARGET, "present", eid))
        if stands:
            names.append(name)
            if not (lies and up == eid):
                deltas.append(StateDelta("add", SCENE_TARGET, "present", up))
    return [*_noted(state, died), *deltas], names


def _risen(eid: str, name: str, kind: str, place: str | None) -> JSON:
    plain = name[4:] if name.lower().startswith("the ") else name
    return {
        "name": f"The risen {plain}",
        "description": f"{name}, who died here and got up again after sunset. Nothing of who "
        "they were is left.",
        START_FOE: kind,
        WAITING_FOE: place,
        RISEN_FROM: eid,
    }


def _record(state: GameState) -> JSON:
    record = (state.campaign or {}).get(CURSE)
    return record if isinstance(record, dict) else {}


def _set(state: GameState, record: JSON) -> StateDelta:
    campaign = {k: v for k, v in (state.campaign or {}).items() if k != CURSE}
    return StateDelta(
        "set", CAMPAIGN_TARGET, "", {**campaign, **({CURSE: record} if record else {})}
    )


def curse_told(state: GameState) -> list[StateDelta]:
    """Mark the end of the curse as told; nothing when it isn't due."""
    record = _record(state)
    if "lifted" not in record or record.get("told"):
        return []
    return [_set(state, {**record, "told": True})]
