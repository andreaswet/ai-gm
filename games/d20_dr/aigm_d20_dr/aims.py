"""Where those whom code moves in a land fight want to stand: foes by their aim, companions
and crew by the order they follow, with the same code (D-432, issue #1396). No dice, so the
same fight always gives the same moves.

The fight keeps a row for each foe in ``aims`` and for each ally with an order in ``orders``:
its ``aim`` and what goes with it. That is ``on`` (whom to attack), ``post`` (the spot it
holds), ``ward`` (whom it protects), ``by`` (who gave the order), or ``ran`` once a foe has run
for a turn.
"""

from __future__ import annotations

import copy
from collections.abc import Collection, Sequence

from aigm.ruleset import JSON
from aigm_d20_dr import fight
from aigm_d20_dr.ground import UNIT, Ground, Point, apart
from aigm_d20_dr.pack import RulesPack
from aigm_d20_dr.sheet import Changes

ATTACK, HOLD, PROTECT, KEEP_DISTANCE, RUN = ORDERS = (
    "attack",
    "hold",
    "protect",
    "keep_distance",
    "fall_back",
)
"""The five orders. ``RUN`` is also the aim of a foe who has lost heart."""
CLOSE_IN = "close_in"
LEASH = 5
"""Feet someone goes from the spot they hold, or from whom they protect, to strike."""


def usual(pack: RulesPack, ground: Ground, char: JSON, foe: bool) -> str:
    """The aim a weapon gives: who shoots keeps their distance."""
    if foe:
        shot = fight.shoots(pack, ground.move, fight.foe_attacks(char, pack)[0])
    else:
        shot = fight.hand_shoots(pack, char)
    return KEEP_DISTANCE if shot else CLOSE_IN


def settle(
    pack: RulesPack, changes: Changes, fight_now: JSON, ground: Ground, foes: Collection[str]
) -> JSON:
    """The fight with an aim for each foe still in it. When they have a leader, the nearest who
    would close in stays by them, one a fight. An order whose foe or hero is gone ends. The
    rows are copies, so the turns may change them."""
    aims: dict[str, JSON] = copy.deepcopy(fight_now.get("aims") or {})
    standing = ground.standing()
    up = [f for f in foes if f in standing]
    fresh = [f for f in up if f not in aims]
    for eid in fresh:
        aims[eid] = {"aim": usual(pack, ground, changes[eid], True)}
    leader = next((f for f in up if changes[f].get("leader") is True), None)
    if leader is not None and not any("ward" in row for row in aims.values()):
        free = [f for f in fresh if f != leader and aims[f]["aim"] == CLOSE_IN]
        if free:
            guard = min(free, key=lambda f: apart(ground.at[f], ground.at[leader]))
            aims[guard] = {"aim": PROTECT, "ward": leader}
    for eid in up:
        ward = aims[eid].get("ward")
        if ward and (ward not in up or aims[ward]["aim"] == RUN) and aims[eid]["aim"] == PROTECT:
            aims[eid] = {"aim": usual(pack, ground, changes[eid], True), "ward": ward}
    orders = {
        eid: dict(row)
        for eid, row in (fight_now.get("orders") or {}).items()
        if eid in (fight_now.get("allies") or ())
        and row.get("on", eid) in standing
        and row.get("ward", eid) in standing
    }
    out = {k: v for k, v in fight_now.items() if k != "orders"}
    return {**out, "aims": aims, **({"orders": orders} if orders else {})}


def running(fight_now: JSON, eid: str) -> bool:
    return ((fight_now.get("aims") or {}).get(eid) or {}).get("aim") == RUN


def get_away(changes: Changes, ground: Ground, fight_now: JSON) -> None:
    """Foes who ran on their last turn and have nobody beside them now are gone."""
    standing = ground.standing()
    for eid, row in fight_now["aims"].items():
        if row["aim"] == RUN and row.get("ran") and eid in standing:
            if all(ground.feet(eid, other) for other in standing if other in ground.party):
                changes.set(eid, "fled", True)
                changes.notes.append(f"{changes.name(eid)} gets away.")


def all_gone(changes: Changes, ground: Ground, fight_now: JSON) -> None:
    """When every foe left is running the fight ends: nobody has to be chased down."""
    left = [e for e in ground.standing() if e not in ground.party]
    if all(running(fight_now, eid) for eid in left):
        for eid in left:
            changes.set(eid, "fled", True)


def move(
    changes: Changes,
    ground: Ground,
    row: JSON,
    eid: str,
    wanted: Sequence[str],
    feet: Sequence[int | None],
    steps: int,
) -> str | None:
    """Walk ``eid`` as its row says. ``feet`` is how far each of its attacks goes. Returns whom
    it strikes from there, ``""`` for nobody, or ``None`` when it should close in on the first
    of ``wanted`` it gets at."""
    name, before = changes.name(eid), ground.at[eid]
    if row["aim"] == RUN:
        spot = ground.away(eid, steps)
        if spot is not None:
            ground.go(eid, spot, steps)
        row["ran"] = True
        return next((t for t in wanted if not ground.feet(eid, t)), "")
    if row["aim"] == KEEP_DISTANCE:
        near = ground.gap(before, eid)
        target = _shoot(ground, eid, wanted, _far(ground, feet), steps)
        if target and ground.at[eid] != before:
            changes.notes.append(
                f"{name} backs away."
                if ground.gap(ground.at[eid], eid) > near
                else f"{name} moves into range of {changes.name(target)}, "
                f"{ground.feet(eid, target)} {UNIT} away."
            )
        return target
    if row["aim"] not in (HOLD, PROTECT):
        return None
    ward = row.get("ward")
    x, y = ground.at[ward] if ward in ground.at else row["post"]
    post = (x, y)
    target = _strike_near(ground, eid, post, wanted, feet, steps)
    if target is None:
        _go_back(ground, eid, post, ward, steps)
        if ward is not None:
            changes.notes.append(f"{name} stays by {changes.name(ward)}.")
    return target or ""


def _far(ground: Ground, feet: Sequence[int | None]) -> list[int | None]:
    """Those of ``feet`` that go farther than a long weapon."""
    return [f for f in feet if f is None or f > ground.move.reach]


def _shoot(
    ground: Ground, eid: str, wanted: Sequence[str], feet: Sequence[int | None], steps: int
) -> str | None:
    """Walk to the nearest spot with a shot at the first of ``wanted`` it can get one at, half
    a round's walk from everyone on the other side or as near that as it gets, and behind
    cover when that is as far from them. Who can't shoot only gets that far away."""
    enough = ground.move.round / 2
    spots = ground.spots(eid, steps)
    against = ground.facing(eid)
    far = {s: min(enough, ground.gap(s, eid, against)) for s in spots}
    best_first = sorted(spots, key=lambda s: (-far[s], spots[s]))
    if not feet:
        ground.go(eid, best_first[0], steps)
        return ""
    behind = sorted(ground.covers(eid, steps).values(), key=spots.__getitem__)
    for target in wanted:

        def shot(spot: Point, target: str = target) -> bool:
            return any(ground.in_range(eid, target, f, spot) for f in feet)

        best = next((s for s in best_first if shot(s)), None)
        if best is not None:
            covered = (s for s in behind if far[s] >= far[best] and shot(s))
            ground.go(eid, next(covered, best), steps)
            return target
    return None


def _strike_near(
    ground: Ground,
    eid: str,
    post: Point,
    wanted: Sequence[str],
    feet: Sequence[int | None],
    steps: int,
) -> str | None:
    """Walk to where it can strike the first of ``wanted`` it gets at without going more than
    :data:`LEASH` feet from ``post``."""
    spots = [s for s in ground.spots(eid, steps) if apart(s, post) <= LEASH]
    for target in wanted:
        for spot in spots:
            if any(ground.in_range(eid, target, f, spot) for f in feet):
                ground.go(eid, spot, steps)
                return target
    return None


def _go_back(ground: Ground, eid: str, post: Point, ward: str | None, steps: int) -> None:
    """Walk to ``post``, or as near whom it protects as it gets."""
    if ward is not None and apart(ground.at[eid], post) <= LEASH:
        return
    spots = ground.spots(eid, steps)
    best = min(spots, key=lambda s: (apart(s, post), spots[s]))
    if ward is not None and apart(best, post) > LEASH:
        best = ground.toward(eid, ward, steps) or best
    ground.go(eid, best, steps)
