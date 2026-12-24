"""Where a foe wants to stand on a fight board: its aim (D-310, #917). Whom it strikes is
:mod:`targets`. No dice, so the same fight always gives the same moves.

The fight keeps ``aims``: for each foe its ``aim`` and what goes with it, the ``post`` it holds,
the ``ward`` it protects, or ``ran`` once it has run for a turn."""

from __future__ import annotations

import copy
from collections.abc import Collection, Sequence

from aigm.core.board import Square, apart
from aigm.ruleset import FOE_AIM, FOE_AIMS, FOE_BREAKS, JSON
from aigm.rulesets.d20_dr import fight, sheet
from aigm.rulesets.d20_dr.ground import UNIT, Ground
from aigm.rulesets.d20_dr.pack import RulesPack
from aigm.rulesets.d20_dr.sheet import Changes

CLOSE_IN, KEEP_DISTANCE, HOLD, PROTECT = FOE_AIMS
RUN = "run"
"""Set only by a broken nerve, never by a setting."""

LEASH = 2
"""Squares a foe goes from the post it holds, or from the one it protects, to strike."""


def far(ground: Ground, feet: Sequence[int | None]) -> list[int | None]:
    """Those of ``feet`` that go farther than a long weapon."""
    return [f for f in feet if f is None or f > ground.move.reach]


def _own(pack: RulesPack, changes: Changes, ground: Ground, eid: str) -> str:
    """The aim its weapon gives it: a foe whose first attack is a shot keeps its distance."""
    first = fight.foe_attacks(changes[eid], pack)[0]
    shoots = not first.area and far(ground, [fight.attack_feet(pack, ground.move, first)])
    return KEEP_DISTANCE if shoots else CLOSE_IN


def settle(
    pack: RulesPack, changes: Changes, fight_now: JSON, ground: Ground, foes: Collection[str]
) -> JSON:
    """The fight with an aim for each of ``foes`` still in it, and a new one for a foe whose
    ward is gone. The rows are copies, so the foes' turns may change them."""
    aims: dict[str, JSON] = copy.deepcopy(fight_now.get("aims") or {})
    up = [f for f in foes if f in ground.standing()]
    leader = next((f for f in up if changes[f].get("leader") is True), None)
    fresh = [f for f in up if f not in aims]
    for eid in fresh:
        aim = changes[eid].get(FOE_AIM) or _own(pack, changes, ground, eid)
        aims[eid] = {"aim": aim}
        if aim == HOLD:
            aims[eid]["post"] = list(ground.at[eid])
        elif aim == PROTECT and leader != eid:
            aims[eid]["ward"] = leader
    if leader is not None and not any(r.get("ward") == leader for r in aims.values()):
        free = [
            f
            for f in fresh
            if f != leader and aims[f]["aim"] == CLOSE_IN and not changes[f].get(FOE_AIM)
        ]
        if free:  # the nearest stays by the leader
            guard = min(free, key=lambda f: apart(ground.board, ground.at[f], ground.at[leader]))
            aims[guard] = {"aim": PROTECT, "ward": leader}
    for eid in up:
        row = aims[eid]
        if row["aim"] == PROTECT:
            ward = row.get("ward")
            if ward not in up or aims.get(ward, {}).get("aim") == RUN:
                aims[eid] = {"aim": _own(pack, changes, ground, eid)}
    return {**fight_now, "aims": aims}


def broken(char: JSON, leader_down: bool) -> bool:
    """Whether a foe has reached the breaking point its setting gave it (D-198, D-208)."""
    hp, most = sheet.hp(char) or 0, sheet.max_hp(char) or 0
    return {
        "first_blood": hp < most,
        "half": hp * 2 <= most,
        "leader": leader_down and char.get("leader") is not True,
    }.get(str(char.get(FOE_BREAKS)), False)


def running(fight_now: JSON, eid: str) -> bool:
    return ((fight_now.get("aims") or {}).get(eid) or {}).get("aim") == RUN


def get_away(changes: Changes, ground: Ground, fight_now: JSON) -> None:
    """Foes who ran on their last turn and have nobody beside them now are gone."""
    for eid, row in fight_now["aims"].items():
        if row["aim"] == RUN and row.get("ran") and eid in ground.standing():
            heroes = [e for e in ground.standing() if e in ground.party]
            if all(ground.feet(eid, hero) for hero in heroes):  # a wall between counts as apart
                changes.set(eid, "fled", True)
                changes.notes.append(f"{changes.name(eid)} gets away.")


def all_gone(changes: Changes, ground: Ground, fight_now: JSON) -> None:
    """When every foe left is running, the fight ends there: nobody has to be chased down."""
    left = [e for e in ground.standing() if e in fight_now["aims"]]
    if all(running(fight_now, eid) for eid in left):
        for eid in left:
            changes.set(eid, "fled", True)


def move(
    changes: Changes,
    ground: Ground,
    fight_now: JSON,
    foe: str,
    wanted: Sequence[str],
    feet: Sequence[int | None],
    steps: int,
) -> str | None:
    """Walk ``foe`` as its aim says. Returns whom it strikes from there, ``""`` for nobody,
    or ``None`` when it should close in on whom it wants to strike."""
    row, name = fight_now["aims"][foe], changes.name(foe)
    before = ground.at[foe]
    if row["aim"] == RUN:
        ground.back_off(foe, steps)
        row["ran"] = True
        cornered = next((t for t in wanted if not ground.feet(foe, t)), "")
        if cornered:
            changes.notes.append(f"{name} is cornered.")
        return cornered
    if row["aim"] == KEEP_DISTANCE:
        near = _nearest(ground, before)
        target = _shoot(ground, foe, wanted, far(ground, feet), steps)
        if target is not None and ground.at[foe] != before:
            whom, away = changes.name(target), ground.feet(foe, target)
            changes.notes.append(
                f"{name} backs away."
                if _nearest(ground, ground.at[foe]) > near
                else f"{name} moves into range of {whom}, {away} {UNIT} away."
            )
        return target
    if row["aim"] == HOLD:
        post: Square = tuple(row["post"])
        told = f"{name} holds the spot."
    elif row["aim"] == PROTECT:
        post = ground.at[row["ward"]]
        told = f"{name} stays by {changes.name(row['ward'])}."
    else:
        return None
    target = _strike_near(ground, foe, post, wanted, feet, steps)
    if target is not None:
        if ground.at[foe] != before:
            changes.notes.append(f"{name} closes in on {changes.name(target)}.")
        return target
    if row["aim"] == HOLD and foe in (fight_now.get("hurt") or {}):
        fight_now["aims"][foe] = {"aim": CLOSE_IN}  # hurt by someone it can't get at from here
        return None
    _go_back(ground, foe, post, wanted, steps)
    if told not in changes.notes:
        changes.notes.append(told)
    return ""


def _nearest(ground: Ground, square: Square) -> int:
    """Squares from ``square`` to the nearest hero still up."""
    heroes = (sq for e, sq in ground.standing().items() if e in ground.party)
    return min((apart(ground.board, square, sq) for sq in heroes), default=99)


def _shoot(
    ground: Ground, eid: str, wanted: Sequence[str], feet: Sequence[int | None], steps: int
) -> str | None:
    """Walk to the nearest square with a shot at the first of ``wanted`` it can get one at,
    half a round's walk from every hero, or as near that as it gets."""
    spots = ground.spots(eid, steps)
    enough = ground.move.steps // 2
    for target in wanted:
        shots = [s for s in spots if any(ground.in_range(eid, target, f, s) for f in feet)]
        if shots:
            best = max(shots, key=lambda s: (min(enough, _nearest(ground, s)), -spots[s]))
            if best != ground.at[eid]:
                ground.walk_to(eid, best, steps)
            return target
    return None


def _strike_near(
    ground: Ground,
    eid: str,
    post: Square,
    wanted: Sequence[str],
    feet: Sequence[int | None],
    steps: int,
) -> str | None:
    """Walk to where it can strike the first of ``wanted`` it gets at without going more than
    :data:`LEASH` squares from ``post``."""
    spots = [s for s in ground.spots(eid, steps) if apart(ground.board, s, post) <= LEASH]
    for target in wanted:
        for square in spots:
            if any(ground.in_range(eid, target, f, square) for f in feet):
                if square != ground.at[eid]:
                    ground.walk_to(eid, square, steps)
                return target
    return None


def _go_back(ground: Ground, eid: str, post: Square, wanted: Sequence[str], steps: int) -> None:
    """Walk to ``post``, or next to whoever stands there on the side of the first of
    ``wanted``."""
    spots = ground.spots(eid, steps)
    foe = ground.at[wanted[0]] if wanted else post

    def off(square: Square) -> tuple[int, int, int]:
        away = apart(ground.board, square, post)
        return away, apart(ground.board, square, foe), spots[square]

    best = min(spots, key=off)
    if best != ground.at[eid]:
        ground.walk_to(eid, best, steps)
