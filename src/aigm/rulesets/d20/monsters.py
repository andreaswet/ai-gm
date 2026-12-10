"""The shared effects of a monster's attack table that go beyond damage and a knock-down
(D-054, D-107): who a row aims at, weapon rows, throws, extra damage on the prone, draining,
and conditions a victim already has."""

from __future__ import annotations

from typing import TYPE_CHECKING

from aigm.core.names import entity_title
from aigm.dice import Dice
from aigm.ruleset import JSON, Action, IntentError, Resolution
from aigm.rulesets.d20.pack import ANY_CONDITION, FoeSheet, MonsterAttack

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


# Foe sheet rules beyond the attack table (D-109).

SUN = "in_sun"
"""Kept on a character the GM put in direct sunlight."""
FIELDS = ("fearless", "cowardly", "sunlight", "harmed_by", "flock_hp", "stone", SUN)
"""Sheet entries code writes from a foe sheet or the GM's sunlight call."""


def valid(path: str, value: object) -> bool:
    if path == "sunlight":
        return value in ("bane", "stone")
    if path == "harmed_by":
        return isinstance(value, list) and all(isinstance(v, str) and v for v in value)
    if path == "flock_hp":
        return type(value) is int and value >= 1
    return value is None or isinstance(value, bool)


def sheet(rules: D20, char: JSON) -> FoeSheet | None:
    return rules.pack.foes.get(char.get("foe_kind") or "")


def persuasion_bane(rules: D20, skill: str, other: JSON) -> str | None:
    """A bane for persuading a monster whose sheet says it can be, with one."""
    npc = rules.pack.npc
    if npc is None or skill != npc.persuasion or other.get("persuadable") != "bane":
        return None
    return f"{entity_title(other) or 'it'} is hard to persuade"


def resisted(char: JSON, kind: str | None, damage: int, magic: bool) -> int:
    """Damage after immunity (none) or resistance (half, rounded up). ``all`` and
    ``weapons`` stand for every type and every non-magic weapon; ``harmed_by`` names the
    types, or ``magic``, that get past them (D-109)."""
    past = kind in char.get("harmed_by", []) or (magic and "magic" in char.get("harmed_by", []))
    immune, resist = char.get("immune", []), char.get("resist", [])
    if (kind is not None and kind in immune) or ("all" in immune and not past):
        return 0
    if (kind is not None and kind in resist) or ("weapons" in resist and not magic and not past):
        return (damage + 1) // 2
    return damage


def regenerate(rules: D20, changes: _Changes, eid: str, dice: Dice) -> str | None:
    """A foe that regenerates heals on each of its turns, up to its max HP."""
    found = sheet(rules, changes[eid])
    char = changes[eid]
    if found is None or found.regenerate is None or not char.get("hp"):
        return None
    name = changes.name(eid)
    healed = sum(dice.roll(*found.regenerate, label=f"{name} regenerates"))
    healed = min(healed, max(0, char.get("max_hp", 0) - char["hp"]))
    if not healed:
        return None
    changes.set(eid, "hp", char["hp"] + healed)
    return f"{name} regenerates {healed} HP"


def members(char: JSON) -> int:
    """How many of a flock are still up: its HP over each member's, rounded up."""
    per = char.get("flock_hp") or 1
    return -(-max(0, char.get("hp", 0)) // per)


def flock_cards(fight: JSON, changes: _Changes) -> JSON:
    """Before the cards are dealt again, a flock's Ferocity follows its members still up."""
    ferocity = dict(fight.get("ferocity", {}))
    for eid in fight["fighters"]:
        if changes[eid].get("flock_hp"):
            left = members(changes[eid])
            changes.set(eid, "ferocity", max(1, left))
            if left > 1:
                ferocity[eid] = left
            else:
                ferocity.pop(eid, None)
    return {**fight, "ferocity": ferocity} if ferocity or "ferocity" in fight else fight


def cowardly(char: JSON) -> bool:
    """A cowardly foe flees once it is down to half its HP (half its flock)."""
    top = char.get("max_hp", 0)
    return bool(char.get("cowardly")) and 0 < char.get("hp", 0) * 2 <= top


def sun_banes(char: JSON) -> list[str]:
    """A bane on every roll for a foe that shuns the sun, while in it."""
    return ["direct sunlight"] if char.get(SUN) and char.get("sunlight") == "bane" else []


def action_specs(rules: D20) -> list[JSON]:
    from aigm.rulesets.d20 import _action_spec

    if rules.pack.sunlight is None:
        return []
    targets = {"type": "array", "items": {"type": "string"}, "description": "Exact IDs."}
    return [
        _action_spec(
            "sunlight",
            "As GM, call this when characters step into direct sunlight (in) or leave it, "
            "under thick cloud, indoors or fully covered (out).",
            {"targets": targets, "where": {"enum": ["in", "out"]}, "reason": {"type": "string"}},
            "targets",
            "where",
            "reason",
        )
    ]


def resolve(rules: D20, action: Action, state: JSON, dice: Dice) -> Resolution:
    from aigm.rulesets.d20 import _Changes, _reason

    targets = action.params.get("targets")
    where = action.params.get("where")
    if not isinstance(targets, list) or not targets or where not in ("in", "out"):
        raise IntentError("name the characters and whether they are in or out of the sun")
    reason = _reason(action.params, "reason")
    changes = _Changes(state)
    lines = [reason]
    for eid in dict.fromkeys(rules._present(state, t, "target", ()) for t in targets):
        changes.set(eid, SUN, True if where == "in" else None)
        lines.append(f"{changes.name(eid)} is {'in' if where == 'in' else 'out of'} the sun")
    return Resolution(True, ". ".join(lines), changes.deltas)


def _burn(rules: D20, changes: _Changes, eid: str, dice: Dice, harm: list[JSON]) -> str:
    assert rules.pack.sunlight is not None
    char, name = changes[eid], changes.name(eid)
    damage = sum(dice.roll(*rules.pack.sunlight, label=f"{name} sunlight"))
    rules._hurt(changes, eid, damage, False, True, harm)
    if char.get("sunlight") == "stone" and changes[eid].get("hp") == 0:
        changes.set(eid, "dead", True)
        changes.set(eid, "stone", True)
        return f"{name} takes {damage} damage from the sun and turns to stone"
    return f"{name} takes {damage} damage from the sun"


def _burning(changes: _Changes, state: JSON, kind: str) -> list[str]:
    return [
        eid
        for eid in state["entities"]
        if changes[eid].get(SUN)
        and changes[eid].get("sunlight") == kind
        and not changes[eid].get("dead")
        and changes[eid].get("hp")
    ]


def upkeep(rules: D20, state: JSON, changes: _Changes, dice: Dice, harm: list[JSON]) -> list[str]:
    """Each round in a fight: a foe that turns to stone burns in the sun."""
    if rules.pack.sunlight is None or not state.get("fight"):
        return []
    return [_burn(rules, changes, e, dice, harm) for e in _burning(changes, state, "stone")]


def elapse(rules: D20, state: JSON, changes: _Changes, rounds: int, dice: Dice) -> list[str]:
    """Each stretch: a foe that shuns the sun burns in it; outside a fight, a foe that turns
    to stone burns too, once a stretch."""
    from aigm.rulesets.d20 import STRETCH

    if rules.pack.sunlight is None:
        return []
    start = changes.clock
    stretches = (start + rounds) // STRETCH - start // STRETCH
    harm: list[JSON] = []
    lines = []
    kinds = ("bane",) if state.get("fight") else ("bane", "stone")
    for _ in range(min(stretches, 4)):
        for kind in kinds:
            lines += [_burn(rules, changes, e, dice, harm) for e in _burning(changes, state, kind)]
    return lines
