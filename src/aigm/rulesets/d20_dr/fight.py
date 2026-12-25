"""Attacks and defence for d20_dr (D-122, issue #482).

Only player characters roll. An attack is Strength (close) or Presence (ranged) against
the target's DR; a defence is Agility against the attacker's DR. A natural 20 attacking
doubles the damage and drops the target's armor a tier; defending, it gives a free attack.
A natural 1 attacking breaks or loses the weapon (a gun rolls the misfire table instead);
defending, it doubles the damage and drops the defender's armor a tier. Armor rolls its die
off each hit, except against guns; a hat takes its soak off after that.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass, field, replace

from aigm.dice import Dice
from aigm.dice import Roll as DiceRoll
from aigm.ruleset import ALLY, ITEM_WEAR, JSON
from aigm.rulesets.d20_dr import effects, features, luck, sheet
from aigm.rulesets.d20_dr.bouts import Bout
from aigm.rulesets.d20_dr.effects import Condition, OnHit
from aigm.rulesets.d20_dr.gear import Armor, FoeAttack, FoeSheet, Hat, Weapon
from aigm.rulesets.d20_dr.ground import Movement
from aigm.rulesets.d20_dr.pack import RulesPack
from aigm.rulesets.d20_dr.rolls import Roll, roll_of
from aigm.rulesets.d20_dr.sheet import Changes, break_fragile

ARMOR_DIE = {0: 0, 1: 2, 2: 4, 3: 6}
"""The die an armor tier rolls off each hit."""
WEARS = "wears"
"""On a foe: which of the things it carries is the armor it has on (D-291)."""
LUCK_DR = 4
"""How much a point of luck lowers a test's DR."""
DAMAGE = " damage"
"""How a row ends that says what made up the damage of a hit."""
LUCK_CUT = 6
"""The die a point of luck takes off the damage of a hit."""


@dataclass
class Overrides:
    """What a spent point of luck changes when an action is resolved again."""

    d20: int | None = None
    """Keep this d20 instead of rolling."""
    dr_shift: int = 0
    max_damage: bool = False
    no_fumble: bool = False
    inspired: bool = False
    """Add what a leader's words gave them (D-366)."""
    helped: tuple[list, ...] = ()
    """Prayers said for this roll: the name, what it adds and what it does to the DR (D-370)."""


@dataclass
class Strike:
    """One attack roll and what came of it."""

    d20: int
    modifier: int
    dr: int
    hit: bool
    crit: bool = False
    fumble: bool = False
    damage: int = 0
    soak: int = 0
    rows: list[list[str]] = field(default_factory=list)
    ranged: bool = False
    sure: bool = False
    """It hit without a roll."""
    added: int = 0
    """How much of the modifier a leader's words gave."""
    helped: tuple[list, ...] = ()
    """The prayers in this roll, as in :class:`Overrides`."""
    crit_from: int = 20
    fumbles: bool = True
    ability: str = "strength"
    thrown: bool = False
    harmless: bool = False
    """What hit deals no damage at all, such as a net."""
    befell: list[str] = field(default_factory=list)
    """What the hit did besides damage, for the roll card."""
    ambush: tuple[str, int, int] | None = None
    """The skill that was tried first, from the shadows, with its modifier and DR."""
    tried: str = ""
    """What that test came to when it failed, for the roll card."""


def weapon_in_hand(pack: RulesPack, char: JSON) -> Weapon | None:
    name = char.get("weapon")
    return pack.gear.weapons.get(name) if isinstance(name, str) else None


def worn_armor(pack: RulesPack, char: JSON) -> Armor | None:
    name = char.get("armor_item")
    return pack.gear.armor.get(name) if isinstance(name, str) else None


def worn_hat(pack: RulesPack, char: JSON) -> Hat | None:
    name = char.get("hat")
    if not isinstance(name, str) or char.get("hat_broken") is True:
        return None
    return pack.gear.hats.get(name)


def tier(char: JSON) -> int:
    if isinstance(char.get(WEARS), str) and sheet.carried_key(char, (char[WEARS],)) is None:
        return 0  # a foe's armor was taken off it
    value = char.get("armor", 0)
    return value if type(value) is int and value in ARMOR_DIE else 0


def drop_tier(changes: Changes, eid: str) -> None:
    """Armor drops a tier; below tier 1 it is ruined."""
    now = tier(changes[eid])
    if now <= 0:
        return
    changes.set(eid, "armor", now - 1)
    if isinstance(changes[eid].get(WEARS), str):  # so it leaves no better than it wore
        key = sheet.carried_key(changes[eid], (changes[eid][WEARS],))
        if key is not None and now > 1:
            changes.set(eid, ITEM_WEAR, {**(changes[eid].get(ITEM_WEAR) or {}), key: [now - 1]})
        elif key is not None:
            sheet.use_item(changes, eid, key)
            changes.set(eid, WEARS, None)
    if now == 1 and isinstance(changes[eid].get("armor_item"), str):
        changes.set(eid, "armor_item", None)
        changes.notes.append(f"{changes.name(eid)}'s armor is ruined.")
    else:
        changes.notes.append(f"{changes.name(eid)}'s armor drops a tier.")


def soak(pack: RulesPack, changes: Changes, eid: str, dice: Dice, pierce: int = 0) -> int:
    """What armor takes off a hit. ``pierce``: how many tiers lower it counts."""
    char = changes[eid]
    worn = max(tier(char), features.armor(pack.features, char))
    worn += boost(pack, char, changes.clock, "armor") - pierce
    sides, name = ARMOR_DIE[min(max(worn, 0), max(ARMOR_DIE))], changes.name(eid)
    off = dice.roll(1, sides, label=f"{name} armor")[0] if sides else 0
    for skill, spec in features.soaks(pack.features, char):
        off += max(0, sheet.roll(dice, spec, f"{name} {skill}"))
    return off


def dr_for(
    pack: RulesPack,
    char: JSON,
    ability: str,
    dr: int,
    clock: int,
    rows: list[list[str]],
    situation: str = "",
) -> int:
    """The DR after bleeding, armor, carrying and class features. ``situation`` is
    ``melee`` or ``ranged`` for an attack."""
    bleeding = sheet.bleeding_dr(char, clock)
    if bleeding > dr:
        rows.append(["Bleeding", f"DR {bleeding}"])
        dr = bleeding
    for name in effects.active(char, clock):
        condition = pack.gear.conditions.get(name)
        if condition is not None and condition.dr:
            dr += condition.dr
            rows.append([name, f"DR {condition.dr:+d}"])
    armor = worn_armor(pack, char)
    if armor is not None and ability in ("agility", "defence"):
        extra = (
            armor.defence_dr
            if ability == "defence" and armor.defence_dr is not None
            else (armor.agility_dr)
        )
        if extra:
            dr += extra
            rows.append([armor.name, f"DR +{extra}"])
    if ability in ("strength", "agility", "defence") and over_carry(pack, char, clock):
        dr += pack.carry.over_dr
        rows.append(["Carrying too much", f"DR +{pack.carry.over_dr}"])
    situations = (ability, situation) if situation else (ability,)
    weapon = weapon_in_hand(pack, char)
    for name, shift in features.dr_shifts(
        pack.features, char, situations, weapon.name if weapon else None
    ):
        dr += shift
        rows.append([name, f"DR {shift:+d}"])
    return dr


def load(pack: RulesPack, char: JSON, clock: int) -> tuple[int, int]:
    """How many things weigh the character down, and how many they carry with ease. Hats,
    clothing and a gun's shot weigh nothing (D-250)."""
    held = char.get("items")
    free = {n.lower() for n in (*pack.gear.hats, *pack.gear.armor, pack.gear.shot)}
    count = sum(
        n
        for item, n in (held.items() if isinstance(held, dict) else ())
        if type(n) is int and item.lower() not in free
    )
    return count, max(0, pack.carry.base + sheet.ability(char, "strength", clock))


def over_carry(pack: RulesPack, char: JSON, clock: int) -> bool:
    count, ease = load(pack, char, clock)
    return count > ease


def _now(pack: RulesPack, char: JSON, clock: int) -> list[Condition]:
    found = (pack.gear.conditions.get(n) for n in effects.active(char, clock))
    return [c for c in found if c is not None]


def boost(pack: RulesPack, char: JSON, clock: int, what: str) -> int:
    """The sum of a condition number (``attack_dr``, ``hard_to_hit``, ``damage``) over
    the conditions the character has now."""
    return sum(getattr(c, what) for c in _now(pack, char, clock))


def _fixed(pack: RulesPack, changes: Changes, own: str) -> tuple[str, int] | None:
    """The lowest DR a condition sets for their attacks and defence, if any."""
    found = [(c.name, c.fixed_dr) for c in _now(pack, changes[own], changes.clock) if c.fixed_dr]
    return min(found, key=lambda f: f[1]) if found else None


def _fight_shifts(
    pack: RulesPack, changes: Changes, own: str, other: str, attacking: bool, melee: bool = False
) -> list[tuple[str, int]]:
    """Condition shifts to an attack (``own`` attacks ``other``) or a defence (``own``
    defends against ``other``)."""
    clock = changes.clock
    mine, theirs = (
        [c for c in _now(pack, changes[e], clock) if not c.around] for e in (own, other)
    )
    out = [
        (c.name, c.attack_dr + c.melee_dr * melee if attacking else -c.hard_to_hit) for c in mine
    ]
    shed = {  # a light one of them carries falls on all, once
        c.name: c.attack_dr
        for e in {own, other, *changes.present}
        if e in changes
        for c in _now(pack, changes[e], clock)
        if c.around
    }
    out += [(name, shift if attacking else -shift) for name, shift in sorted(shed.items())]
    if attacking:
        out += [(c.name, c.hard_to_hit) for c in theirs]
    else:  # a foe whose attacks are eased is harder to defend against
        out += [(c.name, -c.attack_dr) for c in theirs]
    return out


def _shake_off(pack: RulesPack, changes: Changes, who: Collection[str], dice: Dice) -> None:
    """A natural 1 ends what can't bear one, such as a spirit in a body (D-368)."""
    for eid in who:
        for condition in _now(pack, changes[eid], changes.clock):
            if condition.fumble_ends:
                sheet.lift_condition(changes, eid, condition.name)
                changes.notes.append(f"{changes.name(eid)} is no longer {condition.name}.")
                give_condition(changes, eid, condition.fumble_ends, Roll(0, 1, 1), dice)


def _merge(rows: list[list[str]]) -> list[list[str]]:
    """One ``DR ±n`` row per name: a condition that shifts a DR twice shows the sum."""
    out: list[list[str]] = []
    for row in rows:
        same = next((r for r in out if r[0] == row[0]), None)
        before, now = (_shift(same[1]) if same else None), _shift(row[1])
        if same and before is not None and now is not None:
            same[1] = f"DR {before + now:+d}"
        else:
            out.append(list(row))
    return [r for r in out if r[1] != "DR +0"]  # shifts that cancel out say nothing


def _shift(text: str) -> int | None:
    word = text.removeprefix("DR ")
    return int(word) if word != text and word[:1] in "+-" and word[1:].isdigit() else None


def magic_soak(pack: RulesPack, changes: Changes, eid: str, dice: Dice) -> int:
    """Dice a condition takes off a hit, on top of armor."""
    total = 0
    for condition in _now(pack, changes[eid], changes.clock):
        if condition.soak is not None:
            total += max(
                0, sheet.roll(dice, condition.soak, f"{changes.name(eid)} {condition.name}")
            )
    return total


def skipping(pack: RulesPack, char: JSON, clock: int) -> str | None:
    """The active condition that costs the character their turn, if any."""
    for condition in effects.active(char, clock):
        rule = pack.gear.conditions.get(condition)
        if rule is not None and rule.skip_turn:
            return condition
    return None


def suffer(pack: RulesPack, changes: Changes, eid: str, dice: Dice, *, pc: bool) -> None:
    """The start of a turn: conditions that hurt take their HP (D-363)."""
    for condition in _now(pack, changes[eid], changes.clock):
        if condition.hurts is None or sheet.is_dead(changes[eid]):
            continue
        name = changes.name(eid)
        lost = max(0, sheet.roll(dice, condition.hurts, f"{name} {condition.name}"))
        changes.notes.append(f"{name} is {condition.name} and loses {lost} HP.")
        said = len(changes.notes)
        sheet.take_damage(changes, eid, lost, dice, pack, pc=pc, spec=condition.hurts)
        changes.cards.append(
            {
                "title": f"{name} · {condition.name}",
                "outcome": f"−{lost} HP",
                "good": not pc,
                "lost": [str(condition.hurts), str(lost)],
                "notes": changes.notes[said:],
                "slip": True,
            }
        )


def _dies(
    changes: Changes, eid: str, cause: str, told: str, good: bool, outcome: str = "Dies"
) -> None:
    """A card for a death, or one that is near, that no roll on the screen explains (D-367)."""
    card = {"title": f"{changes.name(eid)} · {cause}", "outcome": outcome, "good": good}
    changes.cards.append({**card, "notes": [told], "slip": True})


def perish(
    pack: RulesPack,
    changes: Changes,
    who: Collection[str],
    later: int = 0,
    heroes: Collection[str] | None = None,
) -> None:
    """Those whose deadly condition has run its rounds die (D-367); ``later`` looks that many
    rounds ahead, for a round about to end. With the ``heroes`` named, each death has a card."""
    for eid in who:
        timed = changes[eid].get("effects") if eid in changes else None
        if not isinstance(timed, dict) or sheet.is_dead(changes[eid]):
            continue
        for name, until in timed.items():
            rule = pack.gear.conditions.get(name)
            if rule is None or not rule.kills or type(until) is not int:
                continue
            if changes.clock + later >= until:
                slay(changes, eid)
                sheet.lift_condition(changes, eid, name)
                changes.notes.append(f"{changes.name(eid)} was {name} and dies.")
                if heroes is not None:
                    _dies(changes, eid, name, "No cure came in time.", eid not in heroes)
                break


def slay(changes: Changes, eid: str) -> None:
    """Dead at once, whatever HP are left."""
    changes.set(eid, "hp", 0)
    sheet.kill(changes, eid)


def held(pack: RulesPack, char: JSON, clock: int) -> str | None:
    """The active condition that keeps the character from walking, if any."""
    return next((c.name for c in _now(pack, char, clock) if c.no_move), None)


def weapon_feet(move: Movement, weapon: Weapon | None) -> int | None:
    """How many feet a weapon (or a bare hand) goes on a fight board; ``None`` is any."""
    if weapon is not None and weapon.ranged:
        return weapon.range or None
    return move.reach if weapon is not None and weapon.reach else move.square


def attack_feet(pack: RulesPack, move: Movement, attack: FoeAttack) -> int | None:
    """The same for a row of a foe's sheet: its own range, else that of the weapon it names."""
    weapon = pack.gear.weapons.get(attack.name)
    if attack.range or weapon is not None:
        return attack.range or weapon_feet(move, weapon)
    return None if attack.gun or attack.area else move.square


def hand_feet(pack: RulesPack, move: Movement, char: JSON) -> int | None:
    """The same for what a character has in hand; a creature uses its sheet's first attack."""
    weapon = weapon_in_hand(pack, char)
    if weapon is None and char.get("attacks"):
        return attack_feet(pack, move, foe_attacks(char, pack)[0])
    return weapon_feet(move, weapon)


def test(
    pack: RulesPack,
    changes: Changes,
    eid: str,
    ability: str,
    dr: int,
    dice: Dice,
    rows: list[list[str]],
    over: Overrides | None = None,
    situation: str = "",
    other: str = "",
    bout: Bout | None = None,
) -> Strike:
    """d20 plus the ability against the DR. ``defence`` tests Agility with armor's
    defence DR. ``other`` is who they attack or defend against: conditions on both
    count, and a condition's fixed DR (such as being unseen) replaces the rest. ``bout`` is
    how the fight has gone, for an attack."""
    over = over or Overrides()
    char = changes[eid]
    base = "agility" if ability == "defence" else ability
    modifier = sheet.ability(char, base, changes.clock)
    fixed = _fixed(pack, changes, eid) if other else None
    if fixed is not None:
        rows.append([fixed[0], f"DR {fixed[1]}"])
        dr = fixed[1]
    else:
        start = len(rows)
        dr = dr_for(pack, char, ability, dr, changes.clock, rows, situation)
        if other:
            attacking, melee = ability != "defence", situation == "melee"
            for name, shift in _fight_shifts(pack, changes, eid, other, attacking, melee):
                if shift:
                    dr += shift
                    rows.append([name, f"DR {shift:+d}"])
        if bout is not None:
            weapon = weapon_in_hand(pack, char)
            named = weapon.name if weapon else None
            for name, shift in features.bout_shifts(pack.features, char, named, bout):
                dr += shift
                rows.append([name, f"DR {shift:+d}"])
        rows[start:] = _merge(rows[start:])
    if over.dr_shift:
        dr -= over.dr_shift
        rows.append(["Luck", f"DR -{over.dr_shift}"])
    for name, plus, shift in over.helped:
        modifier, dr = modifier + plus, dr + shift
        if plus or shift:
            rows.append([name, f"+{plus}" if plus else f"DR {shift:+d}"])
    heart = sheet.inspired(char)
    added = heart if over.inspired else 0
    if over.d20 is None:
        label = "defence" if ability == "defence" else pack.abilities[base].name
        (d20,) = dice.roll(1, 20, label=f"{changes.name(eid)} {label}")
    else:
        d20 = over.d20
    fumble = d20 == 1 and not over.no_fumble
    if fumble and other:
        _shake_off(pack, changes, (eid, other), dice)
    crit_from = features.crit_from(pack.features, char) if other else 20
    crit = d20 >= crit_from
    hit = hits(d20, modifier + added, dr, not over.no_fumble, crit_from)
    # An ally the player doesn't steer uses it on the first roll in the fight that it saves.
    if other and heart and not hit and not fumble and char.get(ALLY) is True:
        if d20 + modifier + heart >= dr:
            added, hit = heart, True
            changes.notes.append(f"{changes.name(eid)} takes heart from what was said.")
    if added:
        rows.append(["Inspired", f"+{added}"])
        changes.set(eid, sheet.INSPIRED, 0)
    modifier += added
    strike = Strike(d20, modifier, dr, hit, crit, fumble, rows=rows, crit_from=crit_from)
    strike.added, strike.helped = added, over.helped
    return strike


def hits(d20: int, modifier: int, dr: int, fumbles: bool = True, crit_from: int = 20) -> bool:
    """Whether a d20 makes the test: a critical hit always does, and a natural 1 never unless
    luck cancels the fumble."""
    return d20 >= crit_from or (not (fumbles and d20 == 1) and d20 + modifier >= dr)


def odds(modifier: int, dr: int, fumbles: bool = True, crit_from: int = 20) -> int:
    """The chance in percent that :func:`hits`."""
    return 5 * sum(hits(d20, modifier, dr, fumbles, crit_from) for d20 in range(1, 21))


def damage_roll(dice: Dice, spec: Roll, label: str, most: bool) -> int:
    return spec.most if most else max(0, sheet.roll(dice, spec, label))


def player_attack(
    pack: RulesPack,
    changes: Changes,
    actor: str,
    target: str,
    dice: Dice,
    *,
    target_is_pc: bool,
    close: bool = False,
    over: Overrides | None = None,
    unseen: bool = False,
    bout: Bout | None = None,
    sure: bool = False,
    thrown: bool = False,
    leap: tuple[str, features.Knack] | None = None,
    stab: Roll | None = None,
) -> Strike:
    """A player character attacks with the weapon in hand, or bare-handed. A creature with
    no weapon, such as a summoned one or an ally of the moment, uses its sheet's first attack.
    ``unseen``: the target hasn't noticed them, which some features make more of (D-357);
    ``bout`` is how the fight has gone so far; a ``sure`` attack hits without a roll; one
    ``thrown`` flies and leaves the hand; one out of a ``leap`` rolls what that skill says; a
    ``stab`` is made with the blade on a gun, which deals these dice."""
    over, bout = over or Overrides(), bout or Bout()
    char = changes[actor]
    weapon = weapon_in_hand(pack, char)
    own = (
        foe_attacks(char, pack)[:1]
        if weapon is None and (char.get("attacks") or char.get(ALLY))
        else []
    )
    if stab is not None:
        weapon, own = None, [FoeAttack("Bayonet", stab)]
    gun = weapon.gun if weapon is not None else bool(own) and own[0].gun
    throw = weapon.throw if weapon is not None and thrown else None
    ranged = weapon.ranged or throw is not None if weapon is not None else gun
    ability = weapon.ability if weapon is not None else "presence" if ranged else "strength"
    rows = [["Weapon", weapon.name if weapon else own[0].name if own else "bare hands"]]
    dr = changes[target].get("dr_to_hit")
    dr = dr if type(dr) is int else pack.normal_dr
    if throw is not None:
        ability = throw.ability
        dr += throw.dr - pack.normal_dr
        rows.append(["Thrown", f"DR {throw.dr - pack.normal_dr:+d}"])
    elif weapon is not None and weapon.close_dr and close:
        dr += weapon.close_dr - pack.normal_dr
        rows.append(["Up close", f"DR {weapon.close_dr - pack.normal_dr:+d}"])
    if leap is not None:
        ability, dr = leap[1].ability, leap[1].dr
    kind = "ranged" if ranged else "melee"
    armed = weapon.name if weapon else None
    tricks = features.by_surprise(pack.features, char, armed) if unseen else []
    for name, shift, _ in tricks:
        dr += shift
        rows.append([name, f"DR {shift:+d}"])
    fists = features.unarmed(pack.features, char) if weapon is None and not own else None
    if fists is not None:
        over = replace(over, no_fumble=True)
    ambush = features.ambush(pack.features, char) if unseen and leap is None else None
    first = None
    if ambush is not None:
        skill, knack = ambush
        own_rows: list[list[str]] = []
        first = test(pack, changes, actor, knack.ability, knack.dr, dice, own_rows)
    if sure:
        strike = Strike(0, 0, dr, True, rows=rows, sure=True)
    elif first is not None and first.hit:
        strike, ability = first, knack.ability
        strike.rows, strike.crit = [rows[0], *own_rows], True
    else:
        strike = test(pack, changes, actor, ability, dr, dice, rows, over, kind, target, bout)
    if first is not None:
        strike.ambush = (skill, first.modifier, first.dr)
        strike.tried = (
            f"{skill}: a sure critical hit."
            if first.hit
            else f"{skill}: d20 {first.d20} {first.modifier:+d} vs DR {first.dr}, seen."
        )
    strike.ranged, strike.fumbles, strike.ability = ranged, fists is None, ability
    strike.thrown = throw is not None
    bonus = boost(pack, char, changes.clock, "damage")  # before a fragile one ends
    break_fragile(pack, changes, actor)
    if weapon is not None and weapon.gun:
        _fire(changes, actor, weapon, pack)
    if strike.fumble:
        _fumble(pack, changes, actor, weapon, dice)
        return strike
    if weapon is not None and throw is not None:
        _let_go(changes, actor, weapon)
    if not strike.hit:
        return strike
    alive = not sheet.is_dead(changes[target])
    spec = weapon.damage if weapon else own[0].damage if own else fists or pack.unarmed
    if weapon is not None and weapon.close is not None and close:
        spec = weapon.close
    low = False
    if spec.count or spec.bonus:  # a net deals none of its own, so nothing adds to it
        extra = [(name, more) for name, _, more in tricks if more is not None]
        if leap is not None and leap[1].damage:
            extra.append((leap[0], Roll(0, 1, leap[1].damage)))
        named = weapon.name if weapon else None
        extra += features.bout_damage(pack.features, char, named, bout)
        bonus += features.damage_bonus(pack.features, char, named)
        low = _wound(
            pack, changes, actor, target, strike, spec, weapon, extra, bonus, gun, dice, over
        )
        sheet.take_damage(changes, target, strike.damage, dice, pack, pc=target_is_pc, spec=spec)
    else:
        strike.harmless = True
    on_hit = weapon.on_hit if weapon is not None else own[0].on_hit if own else None
    on_low = weapon.on_low if weapon is not None and low else None
    for more in (on_hit, on_low):
        if more is None:
            continue
        said = len(changes.notes)
        befall(pack, changes, target, more, dice, pc=target_is_pc)
        rule = f"{changes.name(target)}: {more.text}" if more.condition else ""
        strike.befell += [n for n in changes.notes[said:] if n != rule]
    if not strike.harmless and not ranged:
        _brewed(pack, changes, actor, target, strike, dice, target_is_pc)
    if alive and _avenge(pack, changes, target, actor) is not None:
        strike.befell.append(changes.notes[-1])
    return strike


def _brewed(
    pack: RulesPack,
    changes: Changes,
    actor: str,
    target: str,
    strike: Strike,
    dice: Dice,
    pc: bool,
) -> None:
    """A serving of what the attacker brews goes into the wound, which only matters to a
    target that still stands."""
    brew = features.brew(pack.features, changes[actor])
    if brew is None or not sheet.carries(changes[actor], brew.item):
        return
    sheet.use_item(changes, actor, brew.item)
    if not sheet.can_fight(changes[target], changes.clock):
        return
    before, said = sheet.hp(changes[target]), len(changes.notes)
    hit = OnHit(brew.ability, brew.dr, damage=brew.damage)
    if befall(pack, changes, target, hit, dice, pc=pc):
        lost = before - sheet.hp(changes[target])
        told = f"{brew.item} in the wound: {changes.name(target)} loses {lost} HP."
        changes.notes.insert(said, told)
    else:
        changes.notes[said:] = [f"{changes.name(target)} shrugs off the {brew.item}."]
    strike.befell += changes.notes[said:]


def _wound(
    pack: RulesPack,
    changes: Changes,
    actor: str,
    target: str,
    strike: Strike,
    spec: Roll,
    weapon: Weapon | None,
    extra: list[tuple[str, Roll]],
    bonus: int,
    gun: bool,
    dice: Dice,
    over: Overrides,
) -> bool:
    """Roll what a hit deals, with ``extra`` dice by name, and what the target's armor takes
    off it, into ``strike``. Returns whether the damage die showed its lowest number."""
    name, rows = changes.name(actor), strike.rows
    rolled = damage = damage_roll(dice, spec, f"{name} damage", over.max_damage)
    rows.append([str(spec), f"{damage}{DAMAGE}"])
    if bonus:
        rows.append(["Bonus", f"{bonus:+d}{DAMAGE}"])

    def add(what: str, more: Roll, label: str) -> int:
        got = damage_roll(dice, more, f"{name} {label}", over.max_damage)
        rows.append([what, f"+{got}{DAMAGE}"])
        return got

    damage += sum(add(what, more, what) for what, more in extra)
    damage = max(0, damage + bonus)
    if strike.crit:
        damage *= 2
        rows.append(["Critical", f"×2{DAMAGE}"])
        if weapon is not None and weapon.crit_damage is not None:
            damage += add(weapon.name, weapon.crit_damage, "critical")
    pierce = weapon.pierce if weapon is not None else 0
    strike.soak = 0 if gun else soak(pack, changes, target, dice, pierce)
    strike.soak += magic_soak(pack, changes, target, dice)
    if strike.soak:
        rows.append(["Armor, a tier lower" if pierce else "Armor", f"-{strike.soak}{DAMAGE}"])
    strike.damage = max(0, damage - strike.soak)
    if strike.crit:
        drop_tier(changes, target)
    return spec.count > 0 and rolled == spec.count + spec.bonus


def befall(
    pack: RulesPack, changes: Changes, eid: str, hit: OnHit, dice: Dice, *, pc: bool
) -> bool:
    """What a hit does besides damage: a test to shrug it off, then a condition or more
    damage. A player character adds the ability; a creature rolls a plain d20. Returns
    whether it did anything."""
    char = changes[eid]
    if sheet.is_dead(char):
        return False
    name = changes.name(eid)
    rule = pack.gear.conditions.get(hit.condition)
    deadly = rule is not None and rule.kills
    if deadly and hit.condition in effects.active(char, changes.clock):
        if hit.damage is None:
            return False  # no second bite puts it off
        hit, deadly = replace(hit, condition=""), False  # what else it does still counts
    if hit.one_in > 1:
        label = f"{name}: {hit.condition or 'more'} on a 1 in {hit.one_in}"
        if dice.roll(1, hit.one_in, label=label)[0] > 1:
            return False
    if hit.condition and features.immune(pack.features, char, hit.condition):
        changes.notes.append(f"{name} can't be {hit.condition}.")
        if hit.damage is None:
            return False
        hit = replace(hit, condition="")
    if hit.ability:
        modifier = sheet.ability(char, hit.ability, changes.clock) if pc else 0
        # A player character's own penalties (bleeding, conditions, armor) count here too.
        dr = dr_for(pack, char, hit.ability, hit.dr, changes.clock, []) if pc else hit.dr
        (d20,) = dice.roll(1, 20, label=f"{name} {pack.abilities[hit.ability].name} test")
        if d20 + modifier >= dr:
            changes.notes.append(f"{name} shrugs it off.")
            return False
    did = not hit.condition and hit.damage is None  # the text is all there is to it
    if hit.text:
        changes.notes.append(f"{name}: {hit.text}")
    if hit.condition:
        did = hit.rounds is not None or hit.condition not in (char.get("conditions") or ())
        lasts = "and dies in" if deadly else "for"
        left = give_condition(changes, eid, hit.condition, hit.rounds, dice, lasts)
        if deadly and left and rule is not None:
            _dies(changes, eid, rule.name, rule.text, not pc, f"Dies in {left}")
    if hit.damage is not None:
        extra = max(0, sheet.roll(dice, hit.damage, f"{name} extra damage"))
        sheet.take_damage(changes, eid, extra, dice, pack, pc=pc, spec=hit.damage)
        did = did or extra > 0
    return did


def end_fight_conditions(pack: RulesPack, changes: Changes, ids: list[str]) -> None:
    """Conditions that last only for the fight end with it."""
    conditions = pack.gear.conditions
    for eid in ids:
        if eid in changes and sheet.inspired(changes[eid]):
            changes.set(eid, sheet.INSPIRED, 0)
        held = changes[eid].get("conditions") if eid in changes else None
        if not isinstance(held, list):
            continue
        kept = [c for c in held if not (c in conditions and conditions[c].fight_only)]
        if kept != held:
            changes.set(eid, "conditions", kept)
            for gone in (c for c in held if c not in kept):
                changes.notes.append(f"{changes.name(eid)} is no longer {gone}.")


def attacks_a_turn(pack: RulesPack, char: JSON, clock: int) -> int:
    """How many attacks the character makes in a turn: one, unless a condition says more, or a
    feature does with the weapon in hand and others like it."""
    conditions = pack.gear.conditions
    most = [conditions[c].attacks for c in effects.active(char, clock) if c in conditions]
    weapon = weapon_in_hand(pack, char)
    if weapon and (feature := features.attacks(pack.features, char, weapon.name)):
        most.append(min(feature.attacks, 1 + sheet.carries(char, weapon.name)))
    return max([1, *most])


def give_condition(
    changes: Changes,
    eid: str,
    condition: str,
    rounds: Roll | None,
    dice: Dice,
    lasts: str = "for",
) -> str:
    """Give a lasting condition, or a timed one for some rounds. Returns how long, if timed."""
    name = changes.name(eid)
    if rounds is None:
        held = [c for c in changes[eid].get("conditions") or () if c != condition]
        changes.set(eid, "conditions", [*held, condition])
        changes.notes.append(f"{name} is {condition}.")
        return ""
    count = max(1, sheet.roll(dice, rounds, f"{name} {condition} rounds"))
    timed = dict(changes[eid].get("effects") or {})
    late = 1 if eid in changes.acted else 0
    timed[condition] = max(changes.clock + count + late, timed.get(condition, 0))
    changes.set(eid, "effects", timed)
    long = f"{count} round{'s' * (count > 1)}"
    changes.notes.append(f"{name} is {condition} {lasts} {long}.")
    return long


def _fire(changes: Changes, eid: str, weapon: Weapon, pack: RulesPack) -> None:
    loaded = [w for w in changes[eid].get("loaded") or () if w != weapon.name]
    changes.set(eid, "loaded", loaded)
    if sheet.carries(changes[eid], pack.gear.shot):
        sheet.use_item(changes, eid, pack.gear.shot)


def _fumble(pack: RulesPack, changes: Changes, eid: str, weapon: Weapon | None, dice: Dice) -> None:
    name = changes.name(eid)
    if weapon is None:
        changes.notes.append(f"{name} fumbles.")
        return
    if weapon.gun:
        (rolled,) = dice.roll(1, 6, label=f"{name} misfire")
        row = next((r for r in pack.gear.misfire if rolled <= r.up_to), pack.gear.misfire[-1])
        changes.notes.append(f"{name}'s {weapon.name} misfires: {row.text}")
        if row.backfire is not None:
            hurt = max(0, sheet.roll(dice, row.backfire, f"{name} backfire"))
            sheet.take_damage(changes, eid, hurt, dice, pack, pc=True, spec=row.backfire)
        if row.broken:
            break_weapon(changes, eid, weapon.name)
        return
    if features.keeps_weapon(pack.features, changes[eid], weapon.name):
        _let_go(changes, eid, weapon)
        changes.notes.append(f"{name} drops the {weapon.name}; it can be picked up again.")
        return
    break_weapon(changes, eid, weapon.name)
    changes.notes.append(f"{name}'s {weapon.name} breaks or is lost.")


def _let_go(changes: Changes, eid: str, weapon: Weapon) -> None:
    """The weapon leaves the hand, and can be taken up again like any other they carry."""
    if changes[eid].get("weapon") == weapon.name:
        changes.set(eid, "weapon", None)
        items = dict(changes[eid].get("items") or {})
        items[weapon.name] = items.get(weapon.name, 0) + 1
        changes.set(eid, "items", items)


def break_weapon(changes: Changes, eid: str, name: str) -> None:
    broken = [*(changes[eid].get("broken_weapons") or []), name]
    changes.set(eid, "broken_weapons", broken)
    if changes[eid].get("weapon") == name:
        changes.set(eid, "weapon", None)


def foe_attacks(foe: JSON, pack: RulesPack | None = None) -> list[FoeAttack]:
    """The attacks a foe's sheet lists, but for a weapon taken from it (D-291), or one with
    its plain damage dice."""
    rows = foe.get("attacks")
    out = []
    for row in rows if isinstance(rows, list) else ():
        if isinstance(row, dict) and "item" in row and not sheet.carries(foe, row["item"]):
            continue
        try:
            conditions = pack.gear.conditions if pack is not None else {}
            out.append(
                FoeAttack(
                    str(row.get("name", "attack")),
                    roll_of(row.get("damage"), "attack"),
                    row.get("gun") is True,
                    area=row.get("area") is True,
                    on_hit=effects.on_hit_from(row.get("on_hit"), conditions),
                    range=row.get("range") if type(row.get("range")) is int else 0,
                )
            )
        except (AttributeError, ValueError):
            continue
    if out:
        return out
    try:
        damage = roll_of(foe.get("damage") or "d4", "damage")
    except ValueError:
        damage = Roll(1, 4)
    return [FoeAttack("attack", damage)]


def per_round(foe: JSON) -> int:
    value = foe.get("per_round", 1)
    return value if type(value) is int and value >= 1 else 1


@dataclass
class Defence:
    """What the defender spends when a hit lands: luck to cut it, or the hat to stop it."""

    luck: bool = False
    hat: bool = False
    inspired: bool = False
    d20: int | None = None
    """The roll a prayer was said for, already made."""
    helped: tuple[list, ...] = ()


def defend(
    pack: RulesPack,
    changes: Changes,
    defender: str,
    foe: str,
    attack: FoeAttack,
    dice: Dice,
    spend: Defence | None,
    *,
    pc: bool = True,
) -> tuple[JSON, Strike]:
    """The defender rolls Agility against the foe's DR. A failure lets the attack hit."""
    rows: list[list[str]] = []
    dr = changes[foe].get("dr_to_defend")
    dr = dr if type(dr) is int else pack.normal_dr
    spend = spend or Defence()
    over = Overrides(d20=spend.d20, inspired=spend.inspired, helped=spend.helped)
    strike = test(pack, changes, defender, "defence", dr, dice, rows, over, other=foe)
    bonus = boost(pack, changes[foe], changes.clock, "damage")  # before a fragile one ends
    break_fragile(pack, changes, foe)  # attacking ends it, hit or miss
    row: JSON = {
        "attacker": foe,
        "name": changes.name(foe),
        "with": attack.name,
        "hit": not strike.hit,
        "damage": 0,
        "defence": {"d20": strike.d20, "modifier": strike.modifier, "dr": strike.dr},
    }
    if strike.added:
        row["defence"]["inspired"] = strike.added
    if strike.helped:
        row["defence"]["helped"] = list(strike.helped)
    if strike.hit:
        return row, strike
    name = changes.name(defender)
    damage = max(0, sheet.roll(dice, attack.damage, f"{changes.name(foe)} damage"))
    damage = max(0, damage + bonus)
    if strike.fumble:
        damage *= 2
        changes.notes.append(f"{name} fumbles the defence: double damage.")
    taken_off = 0 if attack.gun else soak(pack, changes, defender, dice)
    taken_off += magic_soak(pack, changes, defender, dice)
    damage = max(0, damage - taken_off)
    hat = worn_hat(pack, changes[defender])
    if hat is not None and hat.soak:
        damage = max(0, damage - hat.soak)
    ignored = spend.hat and hat is not None and hat.breakable
    if ignored and hat is not None:
        damage = 0
        changes.set(defender, "hat_broken", True)
        changes.notes.append(f"{name}'s {hat.name} takes the blow and breaks.")
    if spend.luck and luck.of(changes[defender]) > 0:
        (cut,) = dice.roll(1, LUCK_CUT, label=f"{name} luck")
        damage = max(0, damage - cut)
        changes.notes.append(f"{name} spends luck to take {cut} off the hit.")
        luck.spend(pack, changes, defender, dice)
    if strike.fumble:
        drop_tier(changes, defender)
    row["damage"] = damage
    row["soak"] = taken_off
    sheet.take_damage(changes, defender, damage, dice, pack, pc=pc, spec=attack.damage)
    if attack.on_hit is not None and not ignored:  # a hat that takes the blow takes it all
        if befall(pack, changes, defender, attack.on_hit, dice, pc=pc):
            row["effect"] = True
    ghost = _avenge(pack, changes, defender, foe)
    if ghost is not None:
        _dies(changes, foe, f"{name}'s {ghost.name}", ghost.avenged, True)
    return row, strike


def _avenge(pack: RulesPack, changes: Changes, victim: str, killer: str) -> features.Feature | None:
    """The feature of the dead ``victim`` that takes the killer along, if it does (D-367)."""
    ghost = features.avenged(pack.features, changes[victim])
    if ghost is None or not sheet.is_dead(changes[victim]) or sheet.is_dead(changes[killer]):
        return None
    slay(changes, killer)
    changes.notes.append(
        f"{changes.name(victim)}'s {ghost.name}: {ghost.avenged} {changes.name(killer)} dies."
    )
    return ghost


class KeptDice(Dice):
    """Dice that give back an earlier resolution's rolls, matched by label in order, and
    roll anew only for what that resolution never rolled. A luck choice that changes one
    thing (the DR, the damage, a fumble) keeps every other roll as it fell."""

    def __init__(self, inner: Dice, kept: list[JSON]) -> None:
        super().__init__(inner.seed, inner.log)
        self._inner = inner
        self._kept = [r for r in kept if isinstance(r, dict)]

    def roll(self, count: int, sides: int, label: str = "") -> tuple[int, ...]:
        for i, row in enumerate(self._kept):
            results = row.get("results")
            if (
                row.get("label") == label
                and row.get("sides") == sides
                and (isinstance(results, list) and len(results) == count)
            ):
                del self._kept[i]
                out = tuple(results)
                self.log.append(DiceRoll(label=label, sides=sides, results=out))
                return out
        return self._inner.roll(count, sides, label)

    def unused(self) -> list[JSON]:
        """The kept rolls this resolution never asked for."""
        return list(self._kept)


class Labelled(Dice):
    """Dice that add a word to every label, so a turn's later attack keeps its own rolls
    apart from the first's when a luck spend gives them back."""

    def __init__(self, inner: Dice, suffix: str) -> None:
        super().__init__(inner.seed, inner.log)
        self._inner, self._suffix = inner, suffix

    def roll(self, count: int, sides: int, label: str = "") -> tuple[int, ...]:
        return self._inner.roll(count, sides, f"{label} {self._suffix}")


def rolls_since(dice: Dice, start: int) -> list[JSON]:
    """The rolls made since ``start``, as JSON for a resolution's details."""
    return [
        {"label": r.label, "sides": r.sides, "results": list(r.results)} for r in dice.log[start:]
    ]


def foe_values(kind: FoeSheet, hp: int) -> JSON:
    """The fight numbers a foe of this kind gets on its sheet, with ``hp`` rolled."""
    values: JSON = {
        "hp": hp,
        "max_hp": hp,
        "morale": kind.morale,
        "armor": kind.armor,
        "attacks": [attack_json(a) for a in kind.attacks],
        "per_round": kind.per_round,
        "foe_kind": kind.kind,
        "creature": kind.creature,
    }
    if kind.dr_to_hit is not None:
        values["dr_to_hit"] = kind.dr_to_hit
    if kind.dr_to_defend is not None:
        values["dr_to_defend"] = kind.dr_to_defend
    if kind.leader:
        values["leader"] = True
    if kind.rise is not None:
        values["rise"] = {
            "chance": kind.rise.chance,
            "sides": kind.rise.sides,
            "hp": str(kind.rise.hp),
            **({"text": kind.rise.text} if kind.rise.text else {}),
        }
    if kind.terrify is not None:
        values["terrify"] = effects.on_hit_json(kind.terrify)
    return values


def attack_json(attack: FoeAttack) -> JSON:
    row: JSON = {"name": attack.name, "damage": str(attack.damage)}
    if attack.gun:
        row["gun"] = True
    if attack.area:
        row["area"] = True
    if attack.range:
        row["range"] = attack.range
    if attack.on_hit is not None:
        row["on_hit"] = effects.on_hit_json(attack.on_hit)
    return row
