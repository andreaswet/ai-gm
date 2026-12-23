"""Special arrows, oils and fittings for weapons and armor (D-140, issue #600). The pack
names the items and their numbers; this module knows only the kinds of effect."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from aigm.core.delta import FIGHT_TARGET
from aigm.core.names import entity_title
from aigm.ruleset import JSON, Action, IntentError, Resolution, StateDelta

if TYPE_CHECKING:
    from aigm.dice import Dice
    from aigm.rulesets.d20 import D20, _Changes
    from aigm.rulesets.d20.pack import ItemRule, Weapon

SHOT_FEATURES = ("penetrating", "wounding")
OILED = "oiled"
"""Armor oils working on what the character wears: ``[{"item", "until"}]``."""
FLAMING = "flaming"
"""A weapon on fire: ``{"weapon", "type", "left"}``, rounds left."""
BURNING = "burning"
"""The character set themselves alight: ``{"type", "left"}``, rounds left."""
FITTED = "fitted"
"""Fittings put on weapons and shields: ``{weapon name: [fitting items]}``."""
BARBED = "barbed"
"""The shooter whose barbed shot sticks in this character."""
UNFITTED = "unfitted"
"""Carried armor made for another body: it must be refitted before it is worn."""
FIELDS = (OILED, FLAMING, BURNING, FITTED, BARBED, UNFITTED)


@dataclass(frozen=True)
class Shot:
    """A special arrow or bolt, used up one by one."""

    holder: str | None = None
    """The item it must be carried in, such as a quiver for special arrows."""
    features: tuple[str, ...] = ()
    """Weapon features the shot has: ``SHOT_FEATURES``."""
    type: str | None = None
    """The damage type it deals."""
    hit: int = 0
    """+1 for a boon on the attack roll, -1 for a bane."""
    harm: int = 0
    """+1 for a boon on the damage roll, -1 for a bane."""
    stun: bool = False
    """It stuns rather than harms: its damage is rolled against the target's HP attribute."""
    barbed: bool = False
    """A hit that harms sticks: moving hurts until it is pulled out, and the line reels."""
    lit: bool = False
    """It must be lit from a fire at hand."""


@dataclass(frozen=True)
class Oil:
    """An oil worked into worn armor for a stretch, or onto a weapon to set it alight."""

    armor: int = 0
    """More armor while it works."""
    against: str | None = None
    """Only against this damage type."""
    nonmetal: bool = False
    """Only on armor that isn't metal."""
    clears: str | None = None
    """A skill the worn armor gives no bane on while it works."""
    weapon: str | None = None
    """For a weapon oil: the damage type the burning weapon deals."""
    rounds: tuple[int, int] | None = None
    """For a weapon oil: dice of rounds it burns."""


@dataclass(frozen=True)
class Fitting:
    """Something fixed to a weapon or shield, such as a spike or a chain."""

    on: str
    """``weapon`` or ``shield``."""
    requires: int = 0
    """More strength needed."""
    damage: int = 0
    """More damage on its hits."""
    chain: bool = False
    """A disarmed weapon falls at the wielder's feet, and it can't be thrown."""


def _dice(raw: object, where: str) -> tuple[int, int]:
    if not isinstance(raw, list) or len(raw) != 2 or any(type(n) is not int or n < 1 for n in raw):
        raise ValueError(f"{where} must be [count, sides]")
    return raw[0], raw[1]


def _flag(row: dict[str, Any], key: str, where: str) -> bool:
    value = row.get(key, False)
    if not isinstance(value, bool):
        raise ValueError(f"{where}.{key} must be true or false")
    return value


def _word(row: dict[str, Any], key: str, where: str) -> str | None:
    value = row.get(key)
    if value is not None and not (isinstance(value, str) and value.strip()):
        raise ValueError(f"{where}.{key} must be a word")
    return value


def read_shot(name: str, raw: object) -> Shot | None:
    if raw is None:
        return None
    where = f"items.{name}.shot"
    if not isinstance(raw, dict):
        raise ValueError(f"{where} must be a table")
    features = raw.get("features", [])
    if not isinstance(features, list) or any(f not in SHOT_FEATURES for f in features):
        raise ValueError(f"{where}.features must come from {', '.join(SHOT_FEATURES)}")
    hit, harm = raw.get("hit", 0), raw.get("harm", 0)
    if hit not in (-1, 0, 1) or harm not in (-1, 0, 1) or type(hit) is bool or type(harm) is bool:
        raise ValueError(f"{where}.hit and harm must be -1, 0 or 1")
    return Shot(
        holder=_word(raw, "holder", where),
        features=tuple(features),
        type=_word(raw, "type", where),
        hit=hit,
        harm=harm,
        stun=_flag(raw, "stun", where),
        barbed=_flag(raw, "barbed", where),
        lit=_flag(raw, "lit", where),
    )


def read_oil(name: str, raw: object) -> Oil | None:
    if raw is None:
        return None
    where = f"items.{name}.oil"
    if not isinstance(raw, dict):
        raise ValueError(f"{where} must be a table")
    armor = raw.get("armor", 0)
    if type(armor) is not int or armor < 0:
        raise ValueError(f"{where}.armor must be a whole number")
    oil = Oil(
        armor=armor,
        against=_word(raw, "against", where),
        nonmetal=_flag(raw, "nonmetal", where),
        clears=_word(raw, "clears", where),
        weapon=_word(raw, "weapon", where),
        rounds=_dice(raw["rounds"], f"{where}.rounds") if "rounds" in raw else None,
    )
    if (oil.weapon is None) != (oil.rounds is None):
        raise ValueError(f"{where}: a weapon oil needs both weapon and rounds")
    if oil.weapon is None and not (oil.armor or oil.clears):
        raise ValueError(f"{where} must give armor, clear a bane or set a weapon alight")
    return oil


def read_fitting(name: str, raw: object) -> Fitting | None:
    if raw is None:
        return None
    where = f"items.{name}.fitting"
    if not isinstance(raw, dict) or raw.get("on") not in ("weapon", "shield"):
        raise ValueError(f"{where} must be a table with on = weapon or shield")
    numbers = [raw.get("requires", 0), raw.get("damage", 0)]
    if any(type(n) is not int or n < 0 for n in numbers):
        raise ValueError(f"{where}.requires and damage must be whole numbers")
    return Fitting(raw["on"], *numbers, chain=_flag(raw, "chain", where))


def _rule(rules: D20, key: str) -> ItemRule | None:
    return next((r for k, r in rules.pack.items.items() if k.lower() == key.lower()), None)


def _items(char: JSON) -> dict[str, int]:
    return {k: n for k, n in (char.get("items") or {}).items() if n}


def has_fire(rules: D20, char: JSON, params: JSON) -> bool:
    """A fire at hand: a fire-starter carried, a lit light held, or the GM says one is near."""
    from aigm.rulesets.d20 import lights

    near = params.get("fire_near") is True
    return near or lights._fire(rules, char) is not None or lights.held(char) is not None


def overfull(rules: D20, items: dict[str, int]) -> str | None:
    """Special shots past what their holders hold, as a reason; ``None`` when they fit."""
    held: dict[str, int] = {}
    for key, count in items.items():
        rule = _rule(rules, key)
        if rule is not None and rule.shot is not None and rule.shot.holder:
            held[rule.shot.holder] = held.get(rule.shot.holder, 0) + count
    for holder, count in held.items():
        rule = _rule(rules, holder)
        room = (rule.holds if rule else 0) * sum(
            n for k, n in items.items() if k.lower() == holder.lower()
        )
        if count > room:
            return f"{holder} holds only {room} of them"
    return None


def special_shot(
    rules: D20, char: JSON, weapon: Weapon, params: JSON, name: str
) -> tuple[str, Shot] | None:
    """The special shot named for this attack, checked: carried, fit for the weapon, in
    its holder, and lit when it must be. ``None`` when none is named."""
    wanted = params.get("ammo")
    if not wanted:
        return None
    items = _items(char)
    key = next((k for k in items if k.lower() == str(wanted).lower()), None)
    rule = _rule(rules, key) if key else None
    if key is None or rule is None or rule.shot is None:
        raise IntentError(f"{name} carries no {wanted} to shoot")
    if not weapon.ammo or (rule.ammo or "").lower() != weapon.ammo.lower():
        raise IntentError(f"the {wanted} can't be shot with this weapon")
    shot = rule.shot
    if shot.holder and not any(k.lower() == shot.holder.lower() for k in items):
        raise IntentError(f"the {key} must be carried in a {shot.holder}")
    # Shots past the holder's room count as packed away: the hero shoots from those that
    # fit, and there is always one that fits while one is carried (issue #621).
    if shot.lit and not has_fire(rules, char, params):
        raise IntentError(f"lighting the {key} needs a fire at hand")
    return key, shot


def shot_weapon(weapon: Weapon, shot: Shot | None, armor_plus: int) -> Weapon:
    """The weapon as this shot makes it: the shot's features, damage type and damage roll,
    and more armor counted against cheap ammo."""
    if shot is None and not armor_plus:
        return weapon
    if shot is None:
        return replace(weapon, armor_plus=weapon.armor_plus + armor_plus)
    return replace(
        weapon,
        types=(shot.type,) if shot.type else weapon.types,
        wounding=weapon.wounding or "wounding" in shot.features,
        penetrating=() if "penetrating" in shot.features else weapon.penetrating,
        damage_boon=weapon.damage_boon + shot.harm,
        armor_plus=weapon.armor_plus + armor_plus,
    )


def spend(char: JSON, deltas: list[StateDelta], actor: str, key: str) -> StateDelta:
    """One special shot used up, from the items as this resolution leaves them."""
    latest = next(
        (d.value for d in reversed(deltas) if d.target == actor and d.path == "items"),
        char.get("items") or {},
    )
    items = dict(latest)
    items[key] = items.get(key, 0) - 1
    return StateDelta("set", actor, "items", {k: n for k, n in items.items() if n > 0})


def _oils(rules: D20, char: JSON) -> list[Oil]:
    """The oils working on the armor worn now: an oil stays with the armor it was worked
    into, not with the character."""
    worn = rules.pack.armor.get(char.get("armor") or "")
    if worn is None:
        return []
    return [
        oil
        for entry in char.get(OILED) or []
        if entry.get("armor") == char.get("armor")
        and (oil := (rule := _rule(rules, entry.get("item", ""))) and rule.oil)
        and not (oil.nonmetal and worn.metal)
    ]


def oil_armor(rules: D20, char: JSON, kind: str | None) -> int:
    """More armor from oils working on the worn armor, against this damage type."""
    return sum(o.armor for o in _oils(rules, char) if o.against is None or o.against == kind)


def cleared(rules: D20, char: JSON) -> set[str]:
    """Skills the worn armor gives no bane on while an oil works."""
    return {o.clears for o in _oils(rules, char) if o.clears}


def flame_type(char: JSON, held: object) -> str | None:
    """The damage type the held weapon deals while it burns."""
    flame = char.get(FLAMING)
    if isinstance(flame, dict) and flame.get("weapon") == held:
        return flame.get("type")
    return None


def fitted(rules: D20, char: JSON, key: object, weapon: Weapon) -> tuple[Weapon, int]:
    """The weapon or shield with its fittings: more strength needed, and more damage."""
    fits = [
        f
        for item in (char.get(FITTED) or {}).get(key, []) if isinstance(key, str)
        if (rule := _rule(rules, item)) and (f := rule.fitting)
    ]  # fmt: skip
    need, more = sum(f.requires for f in fits), sum(f.damage for f in fits)
    return (replace(weapon, requires=weapon.requires + need) if need else weapon), more


def tidy(char: JSON, actor: str) -> list[StateDelta]:
    """Fittings and misfits are kept by item name: once the item is gone from the
    character (sold, dropped, given), they no longer apply."""
    from aigm.rulesets.d20 import gear

    have = {*_items(char), *gear.ready(char)}
    have |= {char.get(s) for s in ("weapon", "shield", "armor", "helmet")}
    out = []
    fits = char.get(FITTED) or {}
    if kept := {k: v for k, v in fits.items() if k in have}:
        if kept != fits:
            out.append(StateDelta("set", actor, FITTED, kept))
    elif fits:
        out.append(StateDelta("set", actor, FITTED, None))
    misfits = char.get(UNFITTED) or []
    if (left := [k for k in misfits if k in have]) != misfits:
        out.append(StateDelta("set", actor, UNFITTED, left or None))
    return out


def chained(rules: D20, char: JSON, key: object) -> bool:
    """Whether a chain ties this weapon to its wielder."""
    if not isinstance(key, str):
        return False
    items = (char.get(FITTED) or {}).get(key, [])
    return any((rule := _rule(rules, i)) and rule.fitting and rule.fitting.chain for i in items)


def use(
    rules: D20, action: Action, state: JSON, dice: Dice, key: str, rule: ItemRule
) -> Resolution:
    """Work an oil into worn armor or onto the weapon in hand, or fix a fitting to the
    weapon or shield in hand. The item is used up."""
    from aigm.rulesets.d20 import STRETCH

    char = state["entities"][action.actor]
    who = entity_title(char) or action.actor
    items = _items(char)
    left = {**items, key: items[key] - 1}
    left = {k: n for k, n in left.items() if n}
    sets: JSON = {"items": left}
    if rule.fitting is not None:
        slot = rule.fitting.on
        held = char.get(slot)
        if not isinstance(held, str) or held not in rules.pack.weapons:
            raise IntentError(f"{who} holds no {slot} to fix the {key} to")
        fits = dict(char.get(FITTED) or {})
        if key in fits.get(held, []):
            raise IntentError(f"the {held} already has a {key}")
        fits[held] = [*fits.get(held, []), key]
        sets[FITTED] = fits
        summary = f"{who} fixes the {key} to the {held}"
    elif rule.oil is not None and rule.oil.weapon is not None:
        held = char.get("weapon")
        if not isinstance(held, str) or rules._weapon(char) is None:
            raise IntentError(f"{who} holds no weapon to oil")
        if not has_fire(rules, char, action.params):
            raise IntentError(f"setting the {key} alight needs a fire at hand")
        assert rule.oil.rounds is not None
        rounds = sum(dice.roll(*rule.oil.rounds, label=f"{key} burns"))
        sets[FLAMING] = {"weapon": held, "type": rule.oil.weapon, "left": rounds}
        summary = f"{who} sets the {held} alight with the {key} for {rounds} rounds"
    elif rule.oil is not None:
        worn = rules.pack.armor.get(char.get("armor") or "")
        if worn is None:
            raise IntentError(f"{who} wears no armor to oil")
        if rule.oil.nonmetal and worn.metal:
            raise IntentError(f"the {key} works only on armor that isn't metal")
        until = state.get("clock", 0) + STRETCH
        kept = [e for e in char.get(OILED) or [] if e.get("item") != key]
        sets[OILED] = [*kept, {"item": key, "until": until, "armor": char["armor"]}]
        summary = f"{who} works the {key} into the {char['armor']}, good for a stretch"
    else:
        raise IntentError(f"the rules give {key} no effect to use")
    deltas = [StateDelta("set", action.actor, k, v) for k, v in sets.items()]
    return Resolution(True, summary, deltas, {"item": key})


def expire(rules: D20, changes: _Changes, end: int) -> list[str]:
    """Armor oils whose stretch is over stop working."""
    lines = []
    for eid in list(changes._entities):
        char = changes[eid]
        running = char.get(OILED)
        if not running:
            continue
        kept = [e for e in running if e.get("until", 0) > end]
        if kept != running:
            changes.set(eid, OILED, kept or None)
            done = [e["item"] for e in running if e not in kept]
            verb = "wears" if len(done) == 1 else "wear"
            lines.append(f"The {' and '.join(done)} on {changes.name(eid)} {verb} off")
    return lines


def upkeep(rules: D20, state: JSON, changes: _Changes, dice: Dice, harm: list[JSON]) -> list[str]:
    """Each round: a burning wielder takes a die of fire damage; a weapon's flames burn
    down, and a weapon that isn't metal is left damaged until repaired."""
    lines = []
    for eid, char in state["entities"].items():
        if char.get("dead"):
            continue
        name = changes.name(eid)
        burning = char.get(BURNING)
        if isinstance(burning, dict) and burning.get("left", 0) > 0:
            (rolled,) = dice.roll(1, 6, label=f"{name} burns")
            damage = rules._resisted(changes[eid], burning.get("type"), rolled)
            pc = eid in state.get("party", []) or char.get("companion") is True
            rules._hurt(changes, eid, damage, pc, True, harm)
            left = burning["left"] - 1
            changes.set(eid, BURNING, {**burning, "left": left} if left > 0 else None)
            lines.append(f"{name} burns for {damage} damage")
        flame = char.get(FLAMING)
        if not isinstance(flame, dict):
            continue
        left = flame.get("left", 0) - 1
        if left > 0:
            changes.set(eid, FLAMING, {**flame, "left": left})
            continue
        changes.set(eid, FLAMING, None)
        weapon = rules.pack.weapons.get(flame.get("weapon") or "")
        lines.append(f"The flames on {name}'s {flame.get('weapon')} die out")
        broken = changes[eid].get("broken_weapons", [])
        if weapon is not None and not weapon.metal and flame["weapon"] not in broken:
            changes.set(eid, "broken_weapons", [*broken, flame["weapon"]])
            lines[-1] += ", leaving it charred until repaired"
    return lines


def ignite(char: JSON, actor: str) -> list[StateDelta]:
    """A demon with a burning weapon sets the wielder alight for the flames' time."""
    flame = char.get(FLAMING)
    if not isinstance(flame, dict) or flame.get("weapon") != char.get("weapon"):
        return []
    burn = {"type": flame.get("type"), "left": flame.get("left", 1)}
    return [StateDelta("set", actor, BURNING, burn)]


def barb_hurt(rules: D20, changes: _Changes, eid: str, pc: bool, harm: list[JSON]) -> str | None:
    """Moving with a barbed shot stuck in costs 1 HP, armor no help."""
    if not changes[eid].get(BARBED):
        return None
    rules._hurt(changes, eid, 1, pc, True, harm)
    return f"the barb tears at {changes.name(eid)} for 1 damage"


def pull_barb(action: Action, state: JSON) -> Resolution:
    char = state["entities"][action.actor]
    who = entity_title(char) or action.actor
    if not char.get(BARBED):
        raise IntentError(f"no barb is stuck in {who}")
    return Resolution(
        True, f"{who} pulls the barb out", [StateDelta("set", action.actor, BARBED, None)]
    )


def reel(rules: D20, action: Action, state: JSON, dice: Dice) -> Resolution:
    """Haul on the line of a barbed shot: strength against strength; winning drags the
    target half its movement closer, which costs it its move and hurts. Not monsters."""
    from aigm.rulesets.d20 import _Changes, _wins, roll_under
    from aigm.rulesets.d20 import fight as fights

    fight, chars = state.get("fight"), state["entities"]
    target = action.params.get("target")
    char = chars[action.actor]
    who = entity_title(char) or action.actor
    if (
        not fight
        or target not in rules._foes_up(state)
        or chars[target].get(BARBED) != action.actor
    ):
        raise IntentError(f"{who} has no barbed line in that foe")
    foe = chars[target]
    foe_name = entity_title(foe) or target
    if foe.get("creature") == "monster":
        raise IntentError(f"{foe_name} is too strong to reel in")
    strength = rules.pack.strength
    if not strength:
        raise IntentError("this rules pack has no strength attribute")
    _, mine = rules._target(char, strength, who, npc=strength not in char)
    _, theirs = rules._target(foe, strength, foe_name, npc=strength not in foe)
    pull = roll_under(mine, [], [], dice, f"{who} {strength}")
    hold = roll_under(theirs, [], [], dice, f"{foe_name} {strength}")
    slip = [[who, f"{pull.kept} against {mine}"], [foe_name, f"{hold.kept} against {theirs}"]]
    if not _wins(pull, hold):
        return Resolution(
            False, f"{who} hauls on the line, but {foe_name} holds", [], {"slip": slip}
        )
    meters = (rules._movement(foe) or 0) // 2
    apart = fights.distance(fight, target)
    moved = fights.with_distance(fight, target, max(0, apart - meters))
    changes, harm = _Changes(state), []
    line = barb_hurt(rules, changes, target, False, harm)
    deltas = [StateDelta("set", FIGHT_TARGET, "", moved), *changes.deltas]
    summary = f"{who} reels {foe_name} in {meters} m; {line}"
    return Resolution(True, summary, deltas, {"slip": slip, "harm": harm, "reeled": target})


def is_shot(rules: D20, key: str) -> bool:
    """Whether the item is a special shot."""
    rule = _rule(rules, key)
    return rule is not None and rule.shot is not None


def is_lit(rules: D20, key: str) -> bool:
    """Whether the item is a special shot that must be lit to shoot."""
    rule = _rule(rules, key)
    return rule is not None and rule.shot is not None and rule.shot.lit


def ammo_plus(rules: D20, key: str | None) -> int:
    """How much more armor counts against shots of this ammo, such as stone heads."""
    rule = _rule(rules, key) if key else None
    return rule.armor_plus if rule else 0


FIRE_NEAR = {
    "type": "boolean",
    "description": "As game master: true only when a fire is at hand to light a shot or an "
    "oil from.",
}


def attack_fields(rules: D20) -> JSON:
    """Attack fields for special shots, when the pack has any."""
    shots = sorted(k for k, r in rules.pack.items.items() if r.shot is not None)
    if not shots:
        return {}
    return {
        "ammo": {
            "enum": shots,
            "description": "A special arrow or bolt to shoot, used up; leave out for plain ammo.",
        },
        "fire_near": FIRE_NEAR,
    }


def specs(rules: D20) -> list[JSON]:
    """Actions for a barbed shot's line, when the pack has one."""
    from aigm.rulesets.d20.schema import _action_spec

    if not any(r.shot is not None and r.shot.barbed for r in rules.pack.items.values()):
        return []
    target = {"target": {"type": "string", "description": "The foe's exact ID."}}
    return [
        _action_spec("pull_barb", "Pull out a barbed shot stuck in the actor: an action.", {}),
        _action_spec(
            "reel",
            "In a fight, haul on the line of a barbed shot stuck in a foe: strength against "
            "strength drags it closer and hurts it. An action; not against monsters.",
            target,
            "target",
        ),
    ]
