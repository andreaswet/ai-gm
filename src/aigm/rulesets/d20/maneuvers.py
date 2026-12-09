"""State changes shared by opposed melee maneuvers and their pushed rolls."""

from __future__ import annotations

from aigm.core import FIGHT_TARGET
from aigm.ruleset import JSON, StateDelta
from aigm.rulesets.d20 import fight as fights

MANEUVERS = ("topple", "disarm", "grapple")
VERBS = {
    "topple": ("topples", "fails to topple"),
    "disarm": ("disarms", "fails to disarm"),
    "grapple": ("grapples", "fails to grapple"),
    "escape": ("breaks free from", "fails to break free from"),
}


def partner(state: JSON, eid: str) -> tuple[str | None, bool]:
    """Return the other fighter and whether they are holding this one."""
    fight = state.get("fight") or {}
    chars = state["entities"]
    for holder, held in fight.get("grapples", {}).items():
        if eid not in (holder, held):
            continue
        if all(fights.can_fight(fight, p, chars.get(p, {})) for p in (holder, held)):
            return (holder, True) if eid == held else (held, False)
    return None, False


def effect(move: str, fight: JSON, actor: str, target: str, foe: JSON) -> list[StateDelta]:
    updated = fight
    deltas = []
    if move in ("disarm", "grapple") and (weapon := foe.get("weapon")):
        deltas += [
            StateDelta("set", target, "dropped_weapon", weapon),
            StateDelta("set", target, "weapon", None),
        ]
    if move in ("topple", "grapple"):
        updated = fights.with_prone(fight, target, True)
    if move == "grapple":
        occupied = (actor, target)
        grapples = {
            who: held
            for who, held in updated.get("grapples", {}).items()
            if who not in occupied and held not in occupied
        }
        updated = fights.with_prone(updated, actor, True)
        updated = {**updated, "grapples": {**grapples, actor: target}}
    if move in ("escape", "release"):
        holder = target if move == "escape" else actor
        updated = {
            **fight,
            "grapples": {p: held for p, held in fight.get("grapples", {}).items() if p != holder},
        }
    if updated is not fight:
        deltas.append(StateDelta("set", FIGHT_TARGET, "", updated))
    return deltas
