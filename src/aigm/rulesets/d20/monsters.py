"""The shared effects of a monster's attack table that go beyond damage and a knock-down
(D-054, D-107): who a row aims at, weapon rows, throws, extra damage on the prone, draining,
and conditions a victim already has."""

from __future__ import annotations

from typing import TYPE_CHECKING

from aigm.dice import Dice
from aigm.ruleset import JSON
from aigm.rulesets.d20.pack import ANY_CONDITION, MonsterAttack

if TYPE_CHECKING:
    from aigm.rulesets.d20 import D20, _Changes


def has_weapon(rules: D20, char: JSON) -> bool:
    """Whether the monster still holds a weapon from the pack."""
    return char.get("weapon") in rules.pack.weapons


def aim(rules: D20, row: MonsterAttack, options: list[str], changes: _Changes) -> str | None:
    """The character a row with a ``target`` goes for: the highest value of an attribute, or
    the most metal worn. Ties go to the first in ``options``. ``None``: the GM picks."""
    if row.target is None or not options:
        return None

    def score(eid: str) -> int:
        char = changes[eid]
        if row.target == "metal":
            return sum(armor.metal for _, _, armor in rules._worn_armor(char))
        value = char.get(row.target)
        if isinstance(value, int):
            return value
        return rules._target(char, row.target, changes.name(eid), npc=True)[1]

    return max(options, key=score)


def blow(
    rules: D20,
    row: MonsterAttack,
    attacker: JSON,
    target: JSON,
    dice: Dice,
    name: str,
    prone: bool,
    fewer: int = 0,
) -> tuple[int, int]:
    """A row's damage, less armor unless it ignores armor, and the meters a ``thrown`` row
    hurls the victim (the damage is the same number). ``prone`` counts the row's own
    knock-down. A ``magic`` row rolls one damage die fewer for each power level of a ward
    on the target and of a counter-spell cast against it (``fewer``, issue #418)."""
    from aigm.rulesets.d20 import lasting

    meters = 0
    rolled = 0
    if row.thrown is not None:
        meters = sum(dice.roll(*row.thrown, label=f"{name} throw"))
        rolled = meters
    if row.weapon and has_weapon(rules, attacker):
        weapon = rules.pack.weapons[attacker["weapon"]]
        count, sides = weapon.damage
        rolled += sum(dice.roll(count * row.weapon_times, sides, label=f"{name} weapon damage"))
    if row.damage is not None:
        count, sides = row.damage
        count -= lasting.ward(target) + fewer if row.magic else 0
        if count > 0:
            rolled += sum(dice.roll(count, sides, label=f"{name} damage"))
    if row.prone_damage is not None and (prone or row.effect == "knock_down"):
        rolled += sum(dice.roll(*row.prone_damage, label=f"{name} damage on the prone"))
    if not rolled:
        return 0, meters
    kind = row.type
    if row.weapon and kind is None and has_weapon(rules, attacker):
        types = rules.pack.weapons[attacker["weapon"]].types
        kind = types[0] if types else None
    cut = 0 if row.ignore_armor else rules._armor(target, kind)
    return max(0, rolled - cut), meters


def suffer_condition(
    rules: D20, changes: _Changes, eid: str, condition: str, dice: Dice, harm: list[JSON]
) -> str:
    """A condition from a monster: one the victim has becomes the next they lack, in the
    pack's order; with all six, WP is lost instead, or HP at 0 WP (p. 51, D-107)."""
    char, name = changes[eid], changes.name(eid)
    have = list(char.get("conditions", []))
    order = list(rules.pack.conditions)
    if condition == ANY_CONDITION or condition in have:
        start = 0 if condition == ANY_CONDITION else order.index(condition)
        lacking = [c for c in order[start:] + order[:start] if c not in have]
        if lacking:
            condition = lacking[0]
        else:
            return _all_conditions(rules, changes, eid, dice, harm)
    changes.set(eid, "conditions", [*have, condition])
    return f"{name} is {condition}"


def _all_conditions(rules: D20, changes: _Changes, eid: str, dice: Dice, harm: list[JSON]) -> str:
    rest, name = rules.pack.rest, changes.name(eid)
    if rest is None:
        return f"{name} already suffers every condition"
    wp = changes[eid].get("wp", 0)
    if wp:
        (lost,) = dice.roll(1, rest.push_wp, label=f"{name} WP lost")
        changes.set(eid, "wp", max(0, wp - lost))
        return f"{name} already suffers every condition and loses {min(wp, lost)} WP"
    (lost,) = dice.roll(1, rest.push_hp, label=f"{name} HP lost")
    rules._hurt(changes, eid, lost, True, True, harm)
    return f"{name} already suffers every condition and takes {lost} damage"


def drain(changes: _Changes, eid: str, damage: int) -> str | None:
    """A draining row heals the monster by the damage it did, up to its max HP."""
    char = changes[eid]
    hp, top = char.get("hp", 0), char.get("max_hp", char.get("hp", 0))
    healed = min(damage, max(0, top - hp))
    if not healed:
        return None
    changes.set(eid, "hp", hp + healed)
    return f"{changes.name(eid)} heals {healed} HP"
