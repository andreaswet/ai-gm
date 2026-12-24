"""Whom a foe goes for, and why (D-271, #989). Code weighs what the foe can see; no dice, so
the same fight always gives the same targets."""

from __future__ import annotations

from collections.abc import Sequence

from aigm.ruleset import JSON, Action, Resolution
from aigm.rulesets.d20_dr import sheet
from aigm.rulesets.d20_dr.ground import Ground
from aigm.rulesets.d20_dr.sheet import Changes

MAGIC = frozenset({"cast_ritual", "cast_spell", "pray", "use_power", "use_relic"})

HURT, CAST, WOUNDED, BESIDE, ACTING = 4, 3, 2, 2, 1
"""What each reason weighs. Reasons add up, and a tie keeps the order asked in."""


def remember(fight: JSON, action: Action, base: Resolution, foes: Sequence[str]) -> JSON:
    """The fight with whom the action hurt, and who used magic just now."""
    out = {k: v for k, v in fight.items() if k != "cast"}
    if action.kind in MAGIC and base.success:
        out["cast"] = action.actor
    if action.kind == "attack" or action.kind in MAGIC:
        hurt = {d.target: action.actor for d in base.deltas if d.path == "hp" and d.target in foes}
        if hurt:
            out["hurt"] = {**(fight.get("hurt") or {}), **hurt}
    return out


def ranked(
    changes: Changes, fight: JSON, ground: Ground | None, foe: str, actor: str, pcs: Sequence[str]
) -> list[tuple[str, str]]:
    """``pcs`` with the one the foe would rather strike first, each with its best reason."""

    def weigh(pc: str) -> tuple[int, str]:
        hp, most = sheet.hp(changes[pc]) or 0, sheet.max_hp(changes[pc]) or 0
        beside = ground is not None and not ground.feet(foe, pc)
        reasons = [
            (HURT, "who hurt it last", (fight.get("hurt") or {}).get(foe) == pc),
            (CAST, "who just used magic", fight.get("cast") == pc),
            (WOUNDED, "who is badly wounded", 0 < hp * 3 <= most),
            (BESIDE, "who is right beside it", beside),
            (ACTING, "", pc == actor),
        ]
        held = [(weight, why) for weight, why, true in reasons if true]
        return sum(weight for weight, _ in held), held[0][1] if held else ""

    weighed = [(pc, *weigh(pc)) for pc in pcs]
    return [(pc, why) for pc, _, why in sorted(weighed, key=lambda row: -row[1])]
