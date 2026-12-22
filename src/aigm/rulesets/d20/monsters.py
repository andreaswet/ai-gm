"""The shared effects of a monster's attack table that go beyond damage and a knock-down
(D-054, D-107): who a row aims at, weapon rows, throws, extra damage on the prone, draining,
and conditions a victim already has."""

from __future__ import annotations

from typing import TYPE_CHECKING

from aigm.core.names import entity_title
from aigm.dice import Dice
from aigm.ruleset import FOE_BREAKS as BREAKS
from aigm.ruleset import JSON, Action, IntentError, Resolution
from aigm.rulesets.d20 import treasure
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
    from aigm.rulesets.d20 import _damage_roll, _penetrates, lasting

    meters = 0
    rolled = 0
    weapon = (
        rules.pack.weapons[attacker["weapon"]]
        if row.weapon and has_weapon(rules, attacker)
        else None
    )
    if row.thrown is not None:
        meters = sum(dice.roll(*row.thrown, label=f"{name} throw"))
        rolled = meters
    if weapon is not None and not weapon.harmless:  # the weapon's own rules (D-140)
        count, sides = weapon.damage
        net = weapon.damage_boon - _penetrates(weapon, row.type or next(iter(weapon.types), None))
        rolled += _damage_roll(
            (count * row.weapon_times, sides), net, dice, f"{name} weapon damage"
        )
    if row.damage is not None:
        count, sides = attacker.get("attack_dice") or row.damage  # arcana.ATTACK_DICE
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
    if row.ignore_armor:
        cut = 0
    elif weapon is not None:
        cut = rules._armor_against(target, kind, weapon, 0, 1)
    else:
        cut = rules._armor(target, kind)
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
FIELDS = (
    "fearless",
    "cowardly",
    "sunlight",
    "harmed_by",
    "flock_hp",
    "stone",
    SUN,
    "carried",
    "frozen",
    "blind_until",
    "chilled",
    "banished_until",
    "climbed_on",
    "laid_to_rest",
    "returns",
    "high_spot",
    "fly",
    "airborne",
    "swim",
)
"""Sheet entries code writes from a foe sheet or the GM's sunlight call."""


def valid(path: str, value: object) -> bool:
    if path == "sunlight":
        return value in ("bane", "stone")
    if path == "harmed_by":
        return isinstance(value, list) and all(isinstance(v, str) and v for v in value)
    if path == "climbed_on":
        return value is None or isinstance(value, str)
    if path == "fly":
        return value is None or (type(value) is int and value >= 1)
    if path in ("airborne", "swim"):
        return value in (None, True)
    if path == "high_spot":
        return isinstance(value, list) and len(value) == 2
    if path in ("flock_hp", "blind_until", "banished_until"):
        return value is None or (type(value) is int and value >= 0)
    if path in ("carried", "frozen"):
        return value is None or isinstance(value, dict)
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
    """A cowardly foe flees once it is down to half its HP (half its flock); a foe the
    setting gave a breaking point flees at that point (D-198)."""
    top, hp = char.get("max_hp", 0), char.get("hp", 0)
    if char.get(BREAKS) in ("never", "leader"):  # "leader": only when its leader falls
        return False
    if char.get(BREAKS) == "first_blood":  # the setting says when this foe breaks (D-198)
        return 0 < hp < top
    return (bool(char.get("cowardly")) or char.get(BREAKS) == "half") and 0 < hp * 2 <= top


def sun_banes(char: JSON) -> list[str]:
    """A bane on every roll for a foe that shuns the sun, while in it."""
    return ["direct sunlight"] if char.get(SUN) and char.get("sunlight") == "bane" else []


def action_specs(rules: D20) -> list[JSON]:
    from aigm.rulesets.d20.schema import _action_spec

    targets = {"type": "array", "items": {"type": "string"}, "description": "Exact IDs."}
    sheets = rules.pack.foes.values()
    specs = []
    if any(f.returns for f in sheets):
        specs.append(
            _action_spec(
                "lay_to_rest",
                "As GM, call this when a foe that returns (a ghost) is gone for good: Purge "
                "was cast on it, or what bound it to the world is settled.",
                {"targets": targets, "reason": {"type": "string"}},
                "targets",
                "reason",
            )
        )
    if any(f.high_spot for f in sheets):
        specs.append(
            _action_spec(
                "climb_on",
                "Climb onto a huge foe to reach its weak spot high up (an action in a fight).",
                {"target": {"type": "string"}},
                "target",
            )
        )
    if rules.pack.sunlight is None:
        return specs
    return specs + [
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

    if action.kind == "lay_to_rest":
        return lay_to_rest(rules, action, state)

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
    """Each turn (each round in a fight): a downed monster lets go, the frozen roll to act,
    and a foe that turns to stone burns in the sun."""
    lines = let_go(rules, state, changes, dice, harm) + thaw(rules, state, changes, dice)
    lines += hang_on(rules, state, changes, dice, harm)
    if rules.pack.sunlight is None or not state.get("fight"):
        return lines
    return lines + [_burn(rules, changes, e, dice, harm) for e in _burning(changes, state, "stone")]


def elapse(rules: D20, state: JSON, changes: _Changes, rounds: int, dice: Dice) -> list[str]:
    """Each stretch: a foe that shuns the sun burns in it; outside a fight, a foe that turns
    to stone burns too, once a stretch."""
    from aigm.rulesets.d20 import STRETCH

    lines = returning(state, changes, changes.clock + rounds)
    if rules.pack.sunlight is None:
        return lines
    start = changes.clock
    stretches = (start + rounds) // STRETCH - start // STRETCH
    harm: list[JSON] = []
    kinds = ("bane",) if state.get("fight") else ("bane", "stone")
    for _ in range(min(stretches, 4)):
        for kind in kinds:
            lines += [_burn(rules, changes, e, dice, harm) for e in _burning(changes, state, kind)]
    return lines


# Attacks that hold, carry, possess, freeze, blind or chill their victim (D-111).

CARRIED = "carried"
"""Kept on a victim a monster has lifted: who carries them and how high."""
FROZEN = "frozen"
"""Kept on a victim who must roll the pack's evade skill each turn to act at all."""
BLIND = "blind_until"
"""The game clock when a monster's blinding wears off."""
CHILLED = "chilled"
"""Kept on a victim who heals no HP or WP until the GM says they are warm."""


def blind(char: JSON, clock: int) -> bool:
    until = char.get(BLIND)
    return (isinstance(until, int) and clock < until) or cursed_blind(char)


def frozen_stuck(char: JSON) -> bool:
    return bool((char.get(FROZEN) or {}).get("stuck"))


def grip(
    rules: D20,
    row: MonsterAttack,
    state: JSON,
    fight: JSON | None,
    changes: _Changes,
    eid: str,
    target: str,
    dice: Dice,
    actor: str,
    out: JSON,
    harm: list[JSON],
) -> JSON | None:
    """Apply a ``held``, ``carry``, ``possess``, ``frozen`` or ``blind`` row to ``target``.
    Returns the fight, which losing a turn changes."""
    from aigm.rulesets.d20 import STRETCH, lasting, roll_under

    char, name, foe = changes[target], changes.name(target), changes.name(eid)
    pc = rules._party(fight, target, char)
    log = out.setdefault("log", [])
    if row.effect == "held":
        if row.avoid is not None:
            attribute, chance = rules._target(char, row.avoid, name, npc=not pc)
            banes = rules._condition_banes(char, attribute, row.avoid)
            boons = treasure.item_boons(char, row.avoid, changes.found)
            roll = roll_under(chance, boons, banes, dice, f"{name} {row.avoid} to avoid it")
            out.setdefault("slip", []).append([name, f"{row.avoid} {roll.kept} against {chance}"])
            if roll.success:
                log.append(f"{name} slips aside and isn't caught")
                return fight
        entry: JSON = {
            "spell": f"{foe}'s hold",
            "effect": "hold",
            "power": 3 if row.escape_bane else 2,
            "caster": eid,
            "until": None,
            "skill": row.escape,
            "escape": "action",
            "monster": True,
        }
        if row.hold_damage is not None:
            entry["damage"] = list(row.hold_damage)
        changes.set(target, lasting.LASTING, [*lasting.entries(char), entry])
        log.append(f"{name} is held fast and must roll {row.escape} to break free")
    elif row.effect == "carry" and row.lift is not None:
        meters = sum(dice.roll(*row.lift, label=f"{foe} lifts")) + row.lift_extra
        if row.drop_now:
            log.append(f"{name} is lifted {meters} m and dropped")
            log += _fall(rules, state, changes, target, meters, dice, actor, out, harm)
        else:
            changes.set(target, CARRIED, {"by": eid, "meters": meters})
            log.append(f"{name} is carried {meters} m into the air")
    elif row.effect == "possess":
        wp = rules.pack.wp_attribute
        attribute, chance = rules._target(char, wp, name, npc=not pc)
        banes = [*rules._condition_banes(char, attribute), "possession"]
        roll = roll_under(chance, [], banes, dice, f"{name} resists possession")
        out.setdefault("slip", []).append([name, f"{wp} {roll.kept} against {chance}"])
        if roll.success:
            log.append(f"{name} fights off {foe}'s will")
            return fight
        log.append(
            f"{name} is possessed: as GM, have them make one move and one action of {foe}'s "
            "choosing, spending no WP; they lose their next turn"
        )
        if fight is not None:
            stunned = lasting.STUNNED
            if target in fight.get("acted", []) or target in fight.get("reacted", []):
                fight = {**fight, stunned: [*fight.get(stunned, []), target]}
            else:
                fight = {**fight, "reacted": [*fight.get("reacted", []), target]}
    elif row.effect == "frozen":
        changes.set(target, FROZEN, {"stuck": False})
        log.append(f"{name} is frozen stiff and must roll {rules.pack.evade_skill} to act")
    elif row.effect == "blind":
        changes.set(target, BLIND, changes.clock + STRETCH)
        log.append(f"{name} is blinded for a stretch")
    elif row.effect == "curse":
        curse(rules, row, changes, eid, target, dice, out)
    return fight


def chill(changes: _Changes, target: str, out: JSON) -> None:
    changes.set(target, CHILLED, True)
    out.setdefault("log", []).append(f"{changes.name(target)} can't heal until warm again")


def _fall(
    rules: D20,
    state: JSON,
    changes: _Changes,
    eid: str,
    meters: int,
    dice: Dice,
    actor: str,
    out: JSON,
    harm: list[JSON],
) -> list[str]:
    from aigm.rulesets.d20 import perils

    if rules.pack.falling is None:
        return [f"As GM, narrate {changes.name(eid)}'s fall of {meters} m"]
    scratch = {**state, "entities": {e: changes[e] for e in state["entities"]}}
    row = perils.fall(rules, scratch, changes, eid, meters, dice, actor)
    out.setdefault("slip", []).extend(row["slip"])
    harm.extend(row["harm"])
    return [row["line"]]


def drop(
    rules: D20,
    state: JSON,
    changes: _Changes,
    eid: str,
    dice: Dice,
    actor: str,
    harm: list[JSON],
    out: JSON,
) -> list[str] | None:
    """On its next turn a monster drops whoever it carries, instead of attacking.
    ``None`` when it carries no one."""
    lines = []
    for victim in state["entities"]:
        carried = changes[victim].get(CARRIED)
        if not carried or carried.get("by") != eid:
            continue
        changes.set(victim, CARRIED, None)
        lines.append(f"{changes.name(eid)} drops {changes.name(victim)}")
        lines += _fall(rules, state, changes, victim, carried["meters"], dice, actor, out, harm)
    return lines or None


def let_go(rules: D20, state: JSON, changes: _Changes, dice: Dice, harm: list[JSON]) -> list[str]:
    """A monster that is down lets go: its holds end and whoever it carries falls."""
    from aigm.rulesets.d20 import lasting

    lines: list[str] = []

    def down(eid: str) -> bool:
        holder = state["entities"].get(eid)
        return (
            holder is None
            or changes[eid].get("dead")
            or not changes[eid].get("hp")
            or eid not in (state.get("scene") or {}).get("present", [eid])
        )

    for eid in state["entities"]:
        char = changes[eid]
        running = lasting.entries(char)
        kept = [e for e in running if not (e.get("monster") and down(e["caster"]))]
        if kept != running:
            changes.set(eid, lasting.LASTING, kept)
            lines.append(f"{changes.name(eid)} is free")
        carried = char.get(CARRIED)
        if carried and down(carried["by"]):
            changes.set(eid, CARRIED, None)
            lines.append(f"{changes.name(eid)} falls as {changes.name(carried['by'])} goes down")
            lines += _fall(rules, state, changes, eid, carried["meters"], dice, eid, {}, harm)
    return lines


def thaw(rules: D20, state: JSON, changes: _Changes, dice: Dice) -> list[str]:
    """Each turn in a fight a frozen character rolls the evade skill: free on a success,
    unable to act this round on a failure."""
    from aigm.rulesets.d20 import roll_under

    lines: list[str] = []
    skill = rules.pack.evade_skill
    for eid in state["entities"]:
        char = changes[eid]
        if not char.get(FROZEN) or char.get("dead"):
            continue
        if not state.get("fight") or skill is None:  # it wears off once the fight is over
            changes.set(eid, FROZEN, None)
            continue
        name = changes.name(eid)
        attribute, chance = rules._target(char, skill, name, npc=True)
        banes = rules._condition_banes(char, attribute, skill)
        boons = treasure.item_boons(char, skill, changes.found)  # D-137
        if roll_under(chance, boons, banes, dice, f"{name} {skill} to move").success:
            changes.set(eid, FROZEN, None)
            lines.append(f"{name} shakes off the chill")
        else:
            changes.set(eid, FROZEN, {"stuck": True})
            lines.append(f"{name} is too frozen to act this round")
    return lines


# Curses, foes that return, and a weak spot high up (D-113).

BANISHED = "banished_until"
"""The game clock when a beaten foe that returns comes back."""
CLIMBED = "climbed_on"
"""The foe a character has climbed onto, to reach its weak spot."""
LAID_TO_REST = "laid_to_rest"


def curse(
    rules: D20, row: MonsterAttack, changes: _Changes, eid: str, target: str, dice: Dice, out: JSON
) -> None:
    """A curse row rolls on its own curse list; Dispel lifts it unless it's lasting."""
    from aigm.rulesets.d20 import casting

    name = changes.name(eid)
    (n,) = dice.roll(1, len(row.curses), label=f"{name} curse")
    hit = casting.befall(rules, changes, target, row.curses[n - 1], name, 1, dice, True, True)
    out.setdefault("log", []).extend([row.curses[n - 1].text, *hit["lines"]])
    out.setdefault("slip", []).append(["Curse", f"{n}: {row.curses[n - 1].text}"])


def cursed_blind(char: JSON) -> bool:
    return any(c.get("blind") for c in char.get("curses", []) if isinstance(c, dict))


def banish(changes: _Changes, eid: str, harm: list[JSON]) -> bool:
    """A foe that returns, beaten to 0 HP, is banished for a shift instead of dying."""
    from aigm.rulesets.d20 import SHIFT

    char = changes[eid]
    if not char.get("returns") or char.get(LAID_TO_REST):
        return False
    changes.set(eid, "hp", 0)
    changes.set(eid, BANISHED, changes.clock + SHIFT)
    harm.append({"name": changes.name(eid), "what": "is banished for a shift"})
    return True


def returning(state: JSON, changes: _Changes, end: int) -> list[str]:
    """A banished foe whose shift is up comes back at full HP."""
    lines = []
    for eid in state["entities"]:
        char = changes[eid]
        until = char.get(BANISHED)
        if not isinstance(until, int) or until > end or char.get("dead"):
            continue
        changes.set(eid, BANISHED, None)
        changes.set(eid, "hp", char.get("max_hp", 1))
        lines.append(
            f"{changes.name(eid)} returns: as GM, bring it back to where it haunts, unless "
            "it is laid to rest"
        )
    return lines


def lay_to_rest(rules: D20, action: Action, state: JSON) -> Resolution:
    """The GM's call: a foe that returns is gone for good (Purge, or its problem solved)."""
    from aigm.rulesets.d20 import _Changes, _reason

    targets = action.params.get("targets")
    if not isinstance(targets, list) or not targets:
        raise IntentError("name the foes laid to rest")
    changes = _Changes(state)
    lines = [_reason(action.params, "reason")]
    for eid in dict.fromkeys(targets):
        if eid not in state["entities"] or not changes[eid].get("returns"):
            raise IntentError(f"{eid!r} isn't something that returns")
        changes.set(eid, LAID_TO_REST, True)
        changes.set(eid, BANISHED, None)
        if not changes[eid].get("hp"):
            changes.set(eid, "dead", True)
        lines.append(f"{changes.name(eid)} is laid to rest")
    return Resolution(True, ". ".join(lines), changes.deltas)


def climb(rules: D20, action: Action, state: JSON, dice: Dice) -> Resolution:
    """Climb onto a foe with a weak spot high up: the falling skill with a bane, as an
    action. Once up, attacks on it deal double damage."""
    from aigm.rulesets.d20 import _Changes, roll_under
    from aigm.rulesets.d20 import fight as fights

    fight = state.get("fight")
    falling = rules.pack.falling
    if not fight or falling is None:
        raise IntentError("climbing onto a foe needs a fight and the pack's falling rules")
    target = action.params.get("target")
    foe = state["entities"].get(target) if isinstance(target, str) else None
    if foe is None or not foe.get("high_spot") or target not in fight["fighters"]:
        raise IntentError("name a foe in the fight whose weak spot is high up")
    changes = _Changes(state)
    char, name = changes[action.actor], changes.name(action.actor)
    if fights.distance(fight, target, action.actor) > rules._reach(rules._wielded(char)):
        raise IntentError(f"{name} must be next to {changes.name(target)} to climb on")
    skill = falling.skill
    attribute, chance = rules._target(char, skill, name)
    banes = [*rules._condition_banes(char, attribute, skill), "climbing a moving foe"]
    boons = treasure.item_boons(char, skill, changes.found)
    roll = roll_under(chance, boons, banes, dice, f"{name} {skill} to climb on")
    if roll.success:
        changes.set(action.actor, CLIMBED, target)
    line = f"{skill} {roll.kept} against {chance}"
    word = "climbs onto" if roll.success else "fails to climb onto"
    return Resolution(
        roll.success,
        f"{name} {word} {changes.name(target)} ({line})",
        changes.deltas,
        {"slip": [["Roll", line], *(["Bane", b] for b in banes)]},
    )


def hang_on(rules: D20, state: JSON, changes: _Changes, dice: Dice, harm: list[JSON]) -> list[str]:
    """Each turn in a fight, someone up on a foe rolls the falling skill (not an action) or
    falls off and takes the foe's fall dice; armor doesn't help."""
    from aigm.rulesets.d20 import roll_under

    lines: list[str] = []
    falling = rules.pack.falling
    for eid in state["entities"]:
        char = changes[eid]
        on = char.get(CLIMBED)
        if not on:
            continue
        foe = changes[on] if on in state["entities"] else {}
        if not state.get("fight") or not foe.get("hp") or falling is None:
            changes.set(eid, CLIMBED, None)
            continue
        name = changes.name(eid)
        attribute, chance = rules._target(char, falling.skill, name)
        banes = rules._condition_banes(char, attribute, falling.skill)
        boons = treasure.item_boons(char, falling.skill, changes.found)
        if roll_under(chance, boons, banes, dice, f"{name} {falling.skill} to hang on").success:
            continue
        changes.set(eid, CLIMBED, None)
        damage = sum(dice.roll(*foe["high_spot"], label=f"{name} falls off"))
        rules._hurt(changes, eid, damage, True, True, harm)
        lines.append(f"{name} falls off {changes.name(on)} and takes {damage} damage")
    return lines


def high_hit(char: JSON, target: str, foe: JSON, ranged: bool, params: JSON) -> bool:
    """A blow on a foe's high weak spot: from on top of it, or a shot from above."""
    if not foe.get("high_spot"):
        return False
    if ranged:
        return params.get("from_above") is True
    return char.get(CLIMBED) == target


# Reach, flying and movement after an attack (D-115).


def row_reach(rules: D20, char: JSON) -> int:
    """The farthest any of a monster's rows reaches, or 0."""
    sheet = rules.pack.foes.get(char.get("foe_kind") or "")
    return max((a.reach for a in sheet.attacks), default=0) if sheet else 0


def back_off(
    rules: D20, fight: JSON, char: JSON, eid: str, row: MonsterAttack, start: int
) -> tuple[JSON, int]:
    """After its attack a monster moves on with the movement it has left: one in the air
    flies off, and one whose row reaches far backs off to that reach. A row that holds or
    carries its victim keeps it close. Returns the fight and the new distance, or 0."""
    from aigm.rulesets.d20 import fight as fights

    if row.effect in ("held", "carry"):
        return fight, 0
    apart = fights.distance(fight, eid)
    left = max(0, (rules._movement(char) or 0) - max(0, start - apart))
    if char.get("airborne"):
        goal = apart + left
    elif row.reach > rules.pack.reach:
        goal = min(apart + left, row.reach)
    else:
        return fight, 0
    if goal <= apart:
        return fight, 0
    return fights.with_distance(fight, eid, goal), goal
