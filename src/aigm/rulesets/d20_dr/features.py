"""Class features with numbers code applies (D-122, issue #482).

A feature's words are the pack's; code only reads what it changes. ``[features.<name>]``:

- ``text``: what the feature says.
- ``dr``: DR shifts by situation: ``melee``, ``ranged``, ``defence`` or an ability id, such
  as ``{ melee = -2 }``.
- ``weapons``: the weapons the DR and damage changes need in hand (none = any).
- ``damage``: added to each hit the character deals.
- ``reload``: the actions a gun takes to reload with this feature.
- ``keeps_weapon``: a fumble drops the weapon instead of breaking it.
- ``most``: how many times the feature may be taken (default 1); each time stacks.
- ``powers``: names from ``[powers]`` the character may use as actions.
- ``no_rest_heal``: resting and treatment heal no HP (treatment still stops bleeding).
- ``hunger``: dice of HP lost at each dawn after a day without a power that ``feeds``.
- ``daily_luck``: dice rolled at each dawn for the character's luck.
- ``reform``: when damage kills the character, those damage dice are rolled again; at or
  under this number they come back with 1 HP instead.

A character's ``features`` list names them; a name listed twice counts twice.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from aigm.ruleset import JSON
from aigm.rulesets.d20_dr.rolls import Roll, roll_of

SITUATIONS = (
    "melee",
    "ranged",
    "defence",
    "strength",
    "agility",
    "presence",
    "toughness",
    "spirit",
)


@dataclass(frozen=True)
class Feature:
    name: str
    text: str = ""
    dr: dict[str, int] = field(default_factory=dict)
    weapons: tuple[str, ...] = ()
    damage: int = 0
    reload: int = 0
    keeps_weapon: bool = False
    most: int = 1
    powers: tuple[str, ...] = ()
    no_rest_heal: bool = False
    hunger: Roll | None = None
    daily_luck: Roll | None = None
    reform: int = 0


def read(data: dict[str, Any], weapons: set[str]) -> dict[str, Feature]:
    out = {}
    for name, row in data.get("features", {}).items():
        where = f"features.{name}"
        dr = row.get("dr", {})
        if not isinstance(dr, dict) or any(
            k not in SITUATIONS or type(v) is not int for k, v in dr.items()
        ):
            raise ValueError(f"{where}.dr must give whole numbers for {', '.join(SITUATIONS)}")
        named = tuple(row.get("weapons", ()))
        unknown = [w for w in named if w not in weapons]
        if unknown:
            raise ValueError(f"{where}.weapons: unknown {unknown}")
        numbers = {k: row.get(k, 0) for k in ("damage", "reload")}
        most = row.get("most", 1)
        if any(type(v) is not int or v < 0 for v in numbers.values()) or type(most) is not int:
            raise ValueError(f"{where}: damage, reload and most are whole numbers")
        out[name] = Feature(
            name,
            str(row.get("text", "")),
            dict(dr),
            named,
            numbers["damage"],
            numbers["reload"],
            row.get("keeps_weapon") is True,
            max(1, most),
            tuple(str(p) for p in row.get("powers", ())),
            row.get("no_rest_heal") is True,
            roll_of(row["hunger"], f"{where}.hunger") if "hunger" in row else None,
            roll_of(row["daily_luck"], f"{where}.daily_luck") if "daily_luck" in row else None,
            int(row.get("reform", 0)),
        )
    return out


def held(known: dict[str, Feature], char: JSON) -> list[tuple[Feature, int]]:
    """The character's features with how many times each counts."""
    names = char.get("features")
    counts = Counter(n for n in names if isinstance(n, str)) if isinstance(names, list) else {}
    return [(known[n], min(c, known[n].most)) for n, c in counts.items() if n in known]


def _fits(feature: Feature, weapon: str | None) -> bool:
    return not feature.weapons or weapon in feature.weapons


def dr_shifts(
    known: dict[str, Feature], char: JSON, situations: tuple[str, ...], weapon: str | None
) -> list[tuple[str, int]]:
    out = []
    for feature, times in held(known, char):
        shift = sum(feature.dr.get(s, 0) for s in situations) * times
        if shift and _fits(feature, weapon):
            out.append((feature.name, shift))
    return out


def damage_bonus(known: dict[str, Feature], char: JSON, weapon: str | None) -> int:
    return sum(f.damage * t for f, t in held(known, char) if _fits(f, weapon))


def reload_actions(known: dict[str, Feature], char: JSON) -> int:
    """The fewest actions a feature lets a gun reload in, or 0 for the gun's own."""
    found = [f.reload for f, _ in held(known, char) if f.reload]
    return min(found) if found else 0


def powers(known: dict[str, Feature], char: JSON) -> list[str]:
    return [p for f, _ in held(known, char) for p in f.powers]


def reform(known: dict[str, Feature], char: JSON) -> Feature | None:
    """The feature that lets the character reform, if any (the highest number)."""
    found = [f for f, _ in held(known, char) if f.reform]
    return max(found, key=lambda f: f.reform) if found else None


def no_rest_heal(known: dict[str, Feature], char: JSON) -> bool:
    return any(f.no_rest_heal for f, _ in held(known, char))


def keeps_weapon(known: dict[str, Feature], char: JSON, weapon: str) -> bool:
    return any(f.keeps_weapon and _fits(f, weapon) for f, _ in held(known, char))
