"""Whom a foe goes for, and why (D-271, #989). Code weighs what the foe can see; no dice, so
the same fight always gives the same targets."""

from __future__ import annotations

from collections.abc import Sequence

from aigm.core.acts import HURT as HURT_NOW
from aigm.ruleset import JSON, Action, Resolution
from aigm.rulesets.d20_dr import bouts, sheet
from aigm.rulesets.d20_dr.gear import FoeAttack
from aigm.rulesets.d20_dr.ground import Ground
from aigm.rulesets.d20_dr.sheet import Changes

MAGIC = frozenset({"cast_ritual", "cast_spell", "pray", "use_power", "use_relic"})

HURT, CAST, WOUNDED, BESIDE, ACTING = 4, 3, 2, 2, 1
"""What each reason weighs. Reasons add up, and a tie keeps the order asked in."""


DULL = 2
"""Tries in a row that did nothing before a foe turns to another attack (D-283)."""


def badly_wounded(char: JSON) -> bool:
    return 0 < (sheet.hp(char) or 0) * 3 <= (sheet.max_hp(char) or 0)


def hurt(state: JSON, changes: Changes, done: Resolution) -> list[str]:
    """Those outside the party with fewer HP than before the action; healing doesn't count."""
    party = state.get("party") or ()
    found = []
    for eid in dict.fromkeys(d.target for d in done.deltas if d.path == "hp"):
        before = sheet.hp(state["entities"].get(eid) or {})
        if before is None:  # a foe whose HP were rolled as the fight began
            before = sheet.max_hp(changes[eid]) or 0
        if eid not in party and (sheet.hp(changes[eid]) or 0) < before:
            found.append(eid)
    return found


def remember(
    fight: JSON,
    action: Action,
    base: Resolution,
    foes: Sequence[str],
    pcs: Sequence[str],
    down: Sequence[str] = (),
) -> JSON:
    """The fight with whom the action and the others' after it hurt or brought down (``down``
    are the foes who can't fight on), and who used magic just now. Only ``pcs``
    count: a foe never picks a companion, so what one did can't make it forget who else hurt
    it."""
    out = {k: v for k, v in fight.items() if k != "cast"}
    lead = {"actor": action.actor, "kind": action.kind, "success": base.success}
    lead[HURT_NOW] = base.details.get(HURT_NOW, ())
    casts, blows, now, felled = [], [], {}, {}
    for done in (lead, *base.details.get("also", ())):  # in the order they acted
        if done["actor"] not in pcs:
            continue
        if done["kind"] in MAGIC and done["success"]:
            casts.append(done["actor"])
        now |= {eid: done["actor"] for eid in done.get(HURT_NOW, ()) if eid in foes}
        felled |= {eid: done["actor"] for eid in done.get(HURT_NOW, ()) if eid in down}
        if done["kind"] in MAGIC:  # an attack with a weapon is written down as it is made
            blows += [(done["actor"], eid, False) for eid in done.get(HURT_NOW, ())]
    for foe, who in felled.items():
        out = bouts.killed(out, who, foe)
    out = bouts.set_on(out, blows)
    if casts:
        out["cast"] = casts
    if now:
        out["hurt"] = {**(fight.get("hurt") or {}), **now}
    return out


def struck_back(fight: JSON, changes: Changes) -> JSON:
    """The fight with whom a defender's free attack hurt or brought down."""
    if not changes.struck_back:
        return fight
    for foe, who in changes.struck_back.items():
        if not sheet.can_fight(changes[foe], changes.clock):
            fight = bouts.killed(fight, who, foe)
    return {**fight, "hurt": {**(fight.get("hurt") or {}), **changes.struck_back}}


def tried(fight: JSON, tries: Sequence[tuple[str, str, bool]]) -> JSON:
    """The fight with how often in a row each foe's attack did nothing (D-283)."""
    dull = {foe: dict(counts) for foe, counts in (fight.get("dull") or {}).items()}
    for foe, attack, worked in tries:
        counts = dull.setdefault(foe, {})
        counts[attack] = 0 if worked else counts.get(attack, 0) + 1
    return {**fight, "dull": dull} if tries else fight


def worth_trying(fight: JSON, foe: str, attacks: Sequence[FoeAttack]) -> list[FoeAttack]:
    """The attacks a foe hasn't given up on; all of them once each has got nowhere."""
    counts = (fight.get("dull") or {}).get(foe) or {}
    return [a for a in attacks if counts.get(a.name, 0) < DULL] or list(attacks)


def ranked(
    changes: Changes, fight: JSON, ground: Ground | None, foe: str, actor: str, pcs: Sequence[str]
) -> list[tuple[str, str]]:
    """``pcs`` with the one the foe would rather strike first, each with its best reason."""

    def weigh(pc: str) -> tuple[int, str]:
        beside = ground is not None and not ground.feet(foe, pc)
        reasons = [
            (HURT, "who hurt it last", (fight.get("hurt") or {}).get(foe) == pc),
            (CAST, "who just used magic", pc in fight.get("cast", ())),
            (WOUNDED, "who is badly wounded", badly_wounded(changes[pc])),
            (BESIDE, "who is right beside it", beside),
            (ACTING, "", pc == actor),
        ]
        held = [(weight, why) for weight, why, true in reasons if true]
        return sum(weight for weight, _ in held), held[0][1] if held else ""

    weighed = [(pc, *weigh(pc)) for pc in pcs]
    return [(pc, why) for pc, _, why in sorted(weighed, key=lambda row: -row[1])]
