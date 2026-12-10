"""Light and ground where a fight is (book pp. 43 and 83, issue #411).

The AI as GM names the fight area's light (good, dim, dark) and ground (open, cramped,
rough) with a reason; code keeps it in the fight until the GM changes it, and applies the
rules: dim light is a bane on shots, darkness stops shots and dashes and calls for an
Awareness roll before each melee attack, cramped ground is a bane on melee except with
piercing and subtle weapons, and rough ground calls for a footing roll on each move.
Monsters see in the dark unless their sheet says ``dark_blind``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from aigm.ruleset import JSON
from aigm.rulesets.d20 import fight as fights

if TYPE_CHECKING:
    from aigm.rulesets.d20.pack import FoeSheet, Weapon

LIGHT = ("good", "dim", "dark")
GROUND = ("open", "cramped", "rough")
CLEAR = {"light": "good", "ground": "open"}


def schema() -> JSON:
    """The GM's params on an attack or a move."""
    return {
        "light": {
            "enum": list(LIGHT),
            "description": "As game master: the light where the fight is, kept for the "
            "whole fight until you name it again. Dim or dark when the scene is so.",
        },
        "light_reason": {"type": "string"},
        "ground": {
            "enum": list(GROUND),
            "description": "As game master: the ground where the fight is, kept for the "
            "whole fight until you name it again. Cramped in a narrow tunnel or a low cave, "
            "rough on scree, ice or deep mud.",
        },
        "ground_reason": {"type": "string"},
    }


def with_area(fight: JSON, params: JSON) -> JSON:
    """The fight with the light and ground the GM named; good light and open ground clear
    them. Values outside the lists are ignored."""
    out = dict(fight)
    for key, clear in CLEAR.items():
        value = params.get(key)
        if value not in (LIGHT if key == "light" else GROUND):
            continue
        if value == clear:
            out.pop(key, None)
        else:
            reason = params.get(f"{key}_reason")
            out[key] = {"is": value, "reason": reason.strip() if isinstance(reason, str) else ""}
    return out


def level(fight: JSON | None, key: str) -> str:
    entry = (fight or {}).get(key)
    return entry["is"] if isinstance(entry, dict) else CLEAR[key]


def reason(fight: JSON | None, key: str) -> str:
    entry = (fight or {}).get(key) or {}
    return entry.get("reason") or f"{entry.get('is', '')} {'light' if key == 'light' else 'ground'}"


def shot_params(fight: JSON | None) -> JSON:
    """The fight's light as a shot's params."""
    if level(fight, "light") == "good":
        return {}
    return {"light": level(fight, "light"), "light_reason": reason(fight, "light")}


def sees_in_dark(char: JSON, sheet: FoeSheet | None) -> bool:
    return char.get("creature") == "monster" and not (sheet is not None and sheet.dark_blind)


def in_dark(fight: JSON | None, char: JSON, sheet: FoeSheet | None) -> bool:
    """Whether this fighter can't see: a dark fight area, and no sight in the dark."""
    return level(fight, "light") == "dark" and not sees_in_dark(char, sheet)


def cramped(fight: JSON | None, weapon: Weapon | None, eid: str | None = None) -> list[str]:
    """The cramped ground's bane on a melee attack: the fight's ground, or on a board the
    attacker's square (D-120)."""
    if weapon is None or weapon.piercing or weapon.subtle:
        return []
    if level(fight, "ground") == "cramped":
        return [reason(fight, "ground")]
    return ["a cramped spot"] if fights.tag_at(fight, eid) == "cramped" else []


def rough(fight: JSON | None, eid: str | None = None) -> bool:
    """Rough ground: the fight's, or on a board the mover's square (D-120)."""
    return level(fight, "ground") == "rough" or fights.tag_at(fight, eid) == "rough"
