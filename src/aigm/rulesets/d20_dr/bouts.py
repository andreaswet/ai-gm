"""What a fight remembers that class features read (D-360): whom someone has shot at, whom
they brought down, and who was struck at this round. It is kept in the fight itself, so it
ends with it."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from aigm.ruleset import JSON

QUIET = 10
"""Rounds without a foe brought down after which a frenzy is over."""


@dataclass(frozen=True)
class Bout:
    """What matters to one attack, beyond the two in it."""

    shot_before: bool = False
    """The attacker has shot at the target in this fight."""
    set_on: bool = False
    """Someone else on their side has struck at the target since their last turn."""
    kills: int = 0
    """How many foes the attacker has brought down in this fight."""
    duel: bool = False
    """One against one."""


def bout(fight: JSON | None, actor: str, target: str, duel: bool, party: int = 1) -> Bout:
    """The bout of ``actor`` against ``target``. Each of the ``party`` heroes' turns moves the
    round on, so an ally's blow counts for that many."""
    fight = fight or {}
    now = fight.get("round", 1)
    struck = ((fight.get("set_on") or {}).get(target) or {}).items()
    killed = (fight.get("kills") or {}).get(actor) or {"foes": (), "round": now}
    return Bout(
        target in ((fight.get("shots") or {}).get(actor) or ()),
        any(
            who != actor and actor not in s["seen"] and now - s["round"] <= party
            for who, s in struck
        ),
        len(killed["foes"]) if now - killed["round"] <= QUIET else 0,
        duel,
    )


def shot(fight: JSON, actor: str, target: str) -> JSON:
    """The fight once ``actor`` has shot at ``target``."""
    shots = fight.get("shots") or {}
    at = shots.get(actor) or []
    return fight if target in at else {**fight, "shots": {**shots, actor: [*at, target]}}


def killed(fight: JSON, actor: str, foe: str) -> JSON:
    """The fight once ``actor`` has brought down ``foe``; said twice, it counts once."""
    kills, now = fight.get("kills") or {}, fight.get("round", 1)
    mine = kills.get(actor) or {"foes": [], "round": now}
    if foe in mine["foes"]:
        return fight
    before = mine["foes"] if now - mine["round"] <= QUIET else []
    return {**fight, "kills": {**kills, actor: {"foes": [*before, foe], "round": now}}}


def set_on(fight: JSON, blows: Iterable[tuple[str, str, bool]]) -> JSON:
    """The fight after ``blows``: who struck, at whom, and whether it was a shot."""
    struck, now = dict(fight.get("set_on") or {}), fight.get("round", 1)
    for who, target, flew in blows:
        if flew:
            fight = shot(fight, who, target)
        struck[target] = {**struck.get(target, {}), who: {"round": now, "seen": []}}
    return {**fight, "set_on": struck} if struck else fight


def seen(fight: JSON, actor: str) -> JSON:
    """The fight once ``actor`` has attacked: the blows before it don't help them again."""
    struck = {
        target: {who: {**s, "seen": [*s["seen"], actor]} for who, s in blows.items()}
        for target, blows in (fight.get("set_on") or {}).items()
    }
    return {**fight, "set_on": struck} if struck else fight
