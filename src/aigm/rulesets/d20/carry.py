"""What a d20 character carries: the load in inventory rows and the capacity (issue #323).

The numbers come from the pack's ``[carry]`` table and each item's ``weight``, ``per_row``
and ``capacity`` in ``[items]``. Weapons at hand, worn armor, the helmet and the shield have
their own fields and never count. An unlisted item takes one row.
"""

from __future__ import annotations

from math import ceil
from typing import TYPE_CHECKING

from aigm.ruleset import JSON

if TYPE_CHECKING:
    from aigm.rulesets.d20.pack import ItemRule, RulesPack

CARRYING = "carrying"
"""The ID of the person a character carries: over-encumbered, and no fighting."""


def carried(char: JSON) -> dict[str, int]:
    """The items a character carries (kept by code, issue #271)."""
    held = char.get("items")
    if not isinstance(held, dict):
        return {}
    return {k: n for k, n in held.items() if isinstance(k, str) and type(n) is int and n > 0}


def _rule(pack: RulesPack, name: str) -> ItemRule | None:
    return next((r for k, r in pack.items.items() if k.lower() == name.lower()), None)


def _bag(pack: RulesPack, char: JSON) -> tuple[str | None, int]:
    """The carried item that adds the most rows (it is free), and the rows it adds."""
    best: tuple[str | None, int] = (None, 0)
    for name in carried(char):
        rule = _rule(pack, name)
        if rule and rule.capacity > best[1]:
            best = (name, rule.capacity)
    return best


def load(pack: RulesPack, char: JSON) -> int:
    """The inventory rows the character's items and coins take."""
    bag, _ = _bag(pack, char)
    rows = 0
    for name, count in carried(char).items():
        rule = _rule(pack, name)
        weight, per_row = (rule.weight, rule.per_row) if rule else (1, 1)
        rows += ceil((count - (name == bag)) / per_row) * weight
    coins = char.get("coins")
    if pack.carry and pack.carry.coins_per_row and isinstance(coins, dict):
        total = sum(n for n in coins.values() if type(n) is int and n > 0)
        rows += total // pack.carry.coins_per_row
    return rows


def capacity(pack: RulesPack, char: JSON) -> int | None:
    """The rows the character carries without trouble, or ``None`` without carry rules."""
    rules = pack.carry
    value = char.get(rules.attribute) if rules else None
    if rules is None or type(value) is not int:
        return None
    from aigm.rulesets.d20.journey import mount_carry
    from aigm.rulesets.d20.riding import bag_rows

    animals = mount_carry(pack.mounts, char) + bag_rows(pack, char)  # saddle bags (#413)
    return ceil(value / rules.divide) + _bag(pack, char)[1] + animals


def over(pack: RulesPack, char: JSON) -> bool:
    """Over-encumbered: more load than capacity, or carrying a person."""
    if char.get(CARRYING):
        return True
    room = capacity(pack, char)
    return room is not None and load(pack, char) > room


def item_effects(
    pack: RulesPack, char: JSON, skill: str, names: object, meters: object = None
) -> tuple[list[str], list[str], str | None]:
    """Boons and banes from the items the GM says matter for a roll of ``skill``, or why
    it can't be tried (issue #327). Code checks what the character carries."""
    boons: list[str] = []
    banes: list[str] = []
    held = {k.lower() for k in carried(char)}
    stands = {s.lower() for k in held if (r := _rule(pack, k)) for s in r.counts_as}
    for name in names if isinstance(names, list) else []:
        rule = _rule(pack, name) if isinstance(name, str) else None
        if rule is None:
            continue
        has = name.lower() in held
        if has and skill in rule.boon:
            boons.append(name)
        if has and skill in rule.bane:
            banes.append(name)
        covered = has or name.lower() in stands  # a stand-in meets a need, gives no boon
        if not covered and skill in rule.required:
            return [], [], f"without {name} this can't be tried"
        if not covered and skill in rule.needed:
            banes.append(f"no {name}")
        reach = char.get(rule.reach) if has and rule.reach else None
        if type(reach) is int and type(meters) is int and meters > reach:
            if meters > 2 * reach:
                return [], [], f"{name} reaches at most {2 * reach} m"
            banes.append(f"{name} past {reach} m")
    return boons, banes, None
