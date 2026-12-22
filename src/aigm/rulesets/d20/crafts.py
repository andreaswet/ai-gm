"""Striking objects and the crafting abilities (issue #416, D-110).

Objects: the GM names what is struck, a pack ``[objects]`` kind or its armor and HP. A blow
hits without a roll; armor is taken off the damage, and the object's damage is kept on the
place until it breaks. A tool item with ``object_damage`` deals those dice instead of the
weapon. An ability with smash dice deals them per WP spent, ignoring armor.

Crafting: an ability's ``[abilities.<name>.craft]`` table says what it can do with its tools:
make listed items (or any metal weapon or armor) for WP equal to the price in a coin, spread
over shifts; sharpen a weapon for a stretch and the ability's WP (the target's armor counts
lower until after a fight it was used in); tan a dead beast's hide into the pack armor for
half its natural armor, rounded up and at least 1, for that much WP.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from math import ceil
from typing import TYPE_CHECKING, Any

from aigm.core.names import entity_title
from aigm.ruleset import JSON, Action, IntentError, Resolution

if TYPE_CHECKING:
    from aigm.dice import Dice
    from aigm.rulesets.d20 import D20, _Changes
    from aigm.rulesets.d20.abilities import Ability
    from aigm.rulesets.d20.pack import RulesPack

OBJECTS = "objects"
"""Place entry: ``{label: damage taken}`` for objects struck there."""
WORK = "crafting"
"""Sheet entry: ``{"item", "ability", "left"}``: an item being made, with the WP still owed."""
SHARP = "sharpened"
"""Sheet entry: ``{"weapon", "by", "used"}``: a sharpened weapon until a fight it was used in."""
HOW = ("make", "sharpen", "tan")


@dataclass(frozen=True)
class Thing:
    """An object kind: armor and the damage it takes before it breaks."""

    armor: int
    hp: int


@dataclass(frozen=True)
class Craft:
    """What a crafting ability can do."""

    tools: str | None = None
    """The item it needs."""
    material: str | None = None
    """An item used up to make something."""
    items: tuple[str, ...] = ()
    metal: bool = False
    """Any pack weapon or armor marked metal can be made too."""
    coin: str | None = None
    """The coin whose count of an item's price, rounded up, is the WP to make it."""
    sharpen: int = 0
    """Armor points a sharpened weapon's target loses; 0 when it can't sharpen."""
    types: tuple[str, ...] = ()
    """The damage types a weapon needs one of to be sharpened."""
    smash: tuple[int, int] | None = None
    """Dice per WP against an object, ignoring its armor."""
    tanned: dict[int, str] = field(default_factory=dict)
    """Armor rating to the pack armor tanning makes at that rating."""


def read_objects(raw: object) -> dict[str, Thing]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError("objects must be a table")
    out = {}
    for name, row in raw.items():
        armor, hp = (row.get(k) if isinstance(row, dict) else None for k in ("armor", "hp"))
        if type(armor) is not int or type(hp) is not int or armor < 0 or hp < 1:
            raise ValueError(f"objects.{name} needs whole-number armor and hp")
        out[str(name)] = Thing(armor, hp)
    return out


def read_craft(raw: object, where: str) -> Craft | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError(f"{where}.craft must be a table")
    texts: dict[str, Any] = {}
    for key in ("tools", "material", "coin"):
        value = raw.get(key)
        if value is not None and not (isinstance(value, str) and value.strip()):
            raise ValueError(f"{where}.craft.{key} must name something")
        texts[key] = value
    lists = {}
    for key in ("items", "types"):
        value = raw.get(key, [])
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ValueError(f"{where}.craft.{key} must be a list of names")
        lists[key] = tuple(value)
    sharpen, metal = raw.get("sharpen", 0), raw.get("metal", False)
    if type(sharpen) is not int or sharpen < 0 or not isinstance(metal, bool):
        raise ValueError(f"{where}.craft: sharpen is a whole number and metal true or false")
    smash = raw.get("smash")
    if smash is not None and not (
        isinstance(smash, list) and len(smash) == 2 and all(type(n) is int and n > 0 for n in smash)
    ):
        raise ValueError(f"{where}.craft.smash must be [count, sides]")
    tanned = raw.get("tanned", {})
    if not isinstance(tanned, dict) or not all(
        str(k).isdigit() and isinstance(v, str) for k, v in tanned.items()
    ):
        raise ValueError(f"{where}.craft.tanned must map armor ratings to armor names")
    if (lists["items"] or metal) and texts["coin"] is None:
        raise ValueError(f"{where}.craft needs the coin its WP cost counts in")
    return Craft(
        texts["tools"],
        texts["material"],
        lists["items"],
        metal,
        texts["coin"],
        sharpen,
        lists["types"],
        None if smash is None else (smash[0], smash[1]),
        {int(k): v for k, v in tanned.items()},
    )


def check(pack: RulesPack) -> None:
    """Crafting abilities name items, coins and armor the pack has."""
    for ability in pack.abilities.values():
        craft = ability.craft
        if craft is None:
            continue
        where = f"abilities.{ability.name}.craft"
        for item in (craft.tools, craft.material, *craft.items):
            if item is not None and item not in pack.items and item not in _gear(pack):
                raise ValueError(f"{where}: {item!r} is not a pack item")
        if craft.coin is not None and craft.coin not in pack.money:
            raise ValueError(f"{where}.coin must be a coin from [money]")
        if any(a not in pack.armor for a in craft.tanned.values()):
            raise ValueError(f"{where}.tanned must name pack armor")


def _gear(pack: RulesPack) -> dict[str, Any]:
    return {**pack.weapons, **pack.armor, **pack.helmets}


def smash_dice(ability: Ability) -> tuple[int, int] | None:
    if ability.effect == "smash_object":
        return ability.dice or (1, 12)
    return ability.craft.smash if ability.craft else None


def _items(char: JSON) -> dict[str, int]:
    held = char.get("items")
    return {k: n for k, n in held.items() if type(n) is int and n > 0} if held else {}


def _has(char: JSON, item: str | None) -> bool:
    return item is None or any(k.lower() == item.lower() for k in _items(char))


def strike(rules: D20, action: Action, state: JSON, dice: Dice) -> Resolution:
    """Strike an object: no roll; tool, weapon or ability damage less its armor."""
    from aigm.rulesets.d20 import _Changes, abilities

    params, actor = action.params, action.actor
    changes = _Changes(state)
    char, name = changes[actor], changes.name(actor)
    label, thing = target(rules, params)
    slip: list[list[str]] = [["Object", f"{label}: armor {thing.armor}, {thing.hp} HP"]]
    used = abilities.pick(rules.pack.abilities, char, params.get("abilities"), name)
    smasher = next((a for a in used if smash_dice(a)), None)
    if used and smasher is None:
        raise IntentError(f"{used[0].name} doesn't break objects")
    details: JSON = {"slip": slip}
    if smasher is not None:
        wp = params.get("wp", 1)
        if type(wp) is not int or wp < 1:
            raise IntentError("say how much WP to spend, 1 or more")
        if short := abilities.wp_short(char, wp, smasher.name):
            raise IntentError(short)
        if smasher.craft and smasher.craft.tools and not _has(char, smasher.craft.tools):
            raise IntentError(f"{smasher.name} needs {smasher.craft.tools}")
        count, sides = smash_dice(smasher) or (1, 12)
        damage = sum(dice.roll(count * wp, sides, label=f"{name} {smasher.name}"))
        changes.set(actor, "wp", char["wp"] - wp)
        slip.append(["Ability", f"{smasher.name}: {wp} WP, armor ignored"])
        details.update(abilities=abilities.record([smasher]), ability_user=name)
    else:
        tool = params.get("tool")
        rule = rules.pack.items.get(tool) if isinstance(tool, str) else None
        if tool is not None:
            if rule is None or not (rule.object_damage or rule.cuts) or not _has(char, tool):
                raise IntentError(f"{name} has no {tool} to break things with")
            if rule.cuts:  # a saw cuts through in a stretch, no roll (issue #412)
                return _saw(rules, action, state, changes, label, thing, dice, details)
            assert rule.object_damage is not None
            rolled = sum(dice.roll(*rule.object_damage, label=f"{name} {tool}"))
            slip.append(["Tool", f"{tool}: {rolled}"])
        else:
            weapon = rules._wielded(char) or rules.pack.weapons.get(rules.pack.unarmed or "")
            if weapon is None:
                raise IntentError(f"{name} has nothing to strike with")
            base, _, extra = rules._weapon_damage(char, weapon, dice, name, False, False)
            rolled = base + extra
            slip.append(["Blow", str(rolled)])
        damage = max(0, rolled - thing.armor)
    broken, left = hit(state, changes, label, thing, damage)
    details.update(object=label, damage=damage, broken=broken)
    summary = f"{name} strikes {label} for {damage} damage" + (
        f": {label} breaks" if broken else f" ({left} more to break it)"
    )
    return Resolution(broken, summary, changes.deltas, details)


def _saw(
    rules: D20,
    action: Action,
    state: JSON,
    changes: _Changes,
    label: str,
    thing: Thing,
    dice: Dice,
    details: JSON,
) -> Resolution:
    """Saw through a wooden object: a stretch outside a fight, and it is cut."""
    from aigm.rulesets.d20 import STRETCH

    rules._outside_fight(action, state)
    details.update(rules._elapse(state, changes, STRETCH, dice, action.actor))
    hit(state, changes, label, thing, thing.hp)
    details.update(object=label, damage=thing.hp, broken=True)
    name = changes.name(action.actor)
    return Resolution(True, f"{name} saws through {label} in a stretch", changes.deltas, details)


def target(rules: D20, params: JSON) -> tuple[str, Thing]:
    """The object named in ``params``: its label, and its kind from the pack or the GM's
    armor and HP with a reason."""
    from aigm.rulesets.d20 import _reason

    label = params.get("object")
    if not isinstance(label, str) or not label.strip():
        raise IntentError("name the object struck")
    kind = params.get("kind")
    if kind is not None:
        if kind not in rules.pack.objects:
            raise IntentError(f"there is no object kind {kind!r}")
        return label.strip(), rules.pack.objects[kind]
    armor, hp = params.get("armor"), params.get("hp")
    if type(armor) is not int or type(hp) is not int or armor < 0 or hp < 1:
        raise IntentError("give the object's kind, or its armor and hp")
    _reason(params, "reason")
    return label.strip(), Thing(armor, hp)


def hit(state: JSON, changes: _Changes, label: str, thing: Thing, damage: int) -> tuple[bool, int]:
    """Keep ``damage`` on the object at this place; whether it breaks, and what is left."""
    place = (state.get("scene") or {}).get("location")
    kept = state["entities"].get(place, {}).get(OBJECTS, {}) if place else {}
    total = kept.get(label, 0) + damage
    if place in state["entities"]:
        changes.set(place, OBJECTS, {**kept, label: total})
    return total >= thing.hp, max(0, thing.hp - total)


def _craft(rules: D20, char: JSON, params: JSON, name: str) -> tuple[Ability, Craft]:
    from aigm.rulesets.d20 import abilities

    (ability,) = abilities.pick(rules.pack.abilities, char, [params.get("ability")], name)
    if ability.craft is None:
        raise IntentError(f"{ability.name} isn't a crafting ability")
    if not _has(char, ability.craft.tools):
        raise IntentError(f"{ability.name} needs {ability.craft.tools}")
    return ability, ability.craft


def craft(rules: D20, action: Action, state: JSON, dice: Dice) -> Resolution:
    """Make an item over shifts, sharpen a weapon, or tan a hide (outside a fight)."""
    from aigm.rulesets.d20 import SHIFT, STRETCH, _Changes, abilities

    rules._outside_fight(action, state)
    params, actor = action.params, action.actor
    how = params.get("how")
    if how not in HOW:
        raise IntentError(f"say how: {', '.join(HOW)}")
    changes = _Changes(state)
    char, name = changes[actor], changes.name(actor)
    ability, kit = _craft(rules, char, params, name)
    items = _items(char)
    wp = char.get("wp", 0)
    slip: list[list[str]] = [["Ability", ability.name]]
    if how == "sharpen":
        if not kit.sharpen:
            raise IntentError(f"{ability.name} doesn't sharpen weapons")
        weapon_name = params.get("weapon") or char.get("weapon")
        weapon = rules.pack.weapons.get(weapon_name) if isinstance(weapon_name, str) else None
        mine = weapon_name == char.get("weapon") or weapon_name in items
        if weapon is None or not mine:
            raise IntentError(f"{name} has no weapon {weapon_name!r} to sharpen")
        if kit.types and not set(weapon.types) & set(kit.types):
            raise IntentError(f"only a {' or '.join(kit.types)} weapon can be sharpened")
        if short := abilities.wp_short(char, ability.wp, ability.name):
            raise IntentError(short)
        changes.set(actor, "wp", wp - ability.wp)
        changes.set(actor, SHARP, {"weapon": weapon_name, "by": kit.sharpen, "used": False})
        summary, time = f"{name} sharpens the {weapon_name}", STRETCH
    elif how == "tan":
        beast_id = params.get("beast")
        beast = state["entities"].get(beast_id) if isinstance(beast_id, str) else None
        here = (state.get("scene") or {}).get("present", [])
        if beast is None or beast_id not in here or not beast.get("dead"):
            raise IntentError("name a dead beast that is here")
        natural = beast.get("natural_armor", 0)
        if (
            type(natural) is not int
            or natural < 1
            or beast.get("creature")
            not in (
                "animal",
                "monster",
            )
        ):
            raise IntentError(f"{entity_title(beast) or 'It'} has no hide worth tanning")
        if beast.get("tanned"):
            raise IntentError("that hide is already used")
        rating = max(1, ceil(natural / 2))
        made = kit.tanned.get(rating) or kit.tanned.get(max((r for r in kit.tanned), default=0))
        if made is None:
            raise IntentError(f"{ability.name} doesn't tan hides")
        if wp < rating:
            raise IntentError(f"{ability.name} needs {rating} WP; {name} has {wp}.")
        changes.set(actor, "wp", wp - rating)
        changes.set(beast_id, "tanned", True)
        items[made] = items.get(made, 0) + 1
        changes.set(actor, "items", items)
        slip.append(["Hide", f"armor {natural}: {made}, {rating} WP"])
        summary, time = f"{name} tans the hide into {made}", SHIFT
    else:
        summary = _make(rules, changes, actor, ability, kit, params, items, slip)
        time = SHIFT
    details: JSON = {"slip": slip, "abilities": abilities.record([ability]), "ability_user": name}
    details.update(rules._elapse(state, changes, time, dice, actor))
    return Resolution(True, summary, changes.deltas, details)


def _make(
    rules: D20,
    changes: Any,
    actor: str,
    ability: Ability,
    kit: Craft,
    params: JSON,
    items: dict[str, int],
    slip: list[list[str]],
) -> str:
    """A shift's work on an item: start it (the material is used up), pay what WP the maker
    has towards its cost, and finish it once paid."""
    from aigm.rulesets.d20 import _reason

    char, name = changes[actor], changes.name(actor)
    work = char.get(WORK)
    item = params.get("item")
    if work and (item is None or item == work["item"]):
        item, left = work["item"], work["left"]
    else:
        if work:
            raise IntentError(f"{name} is still making {work['item']}")
        if not isinstance(item, str) or not item.strip():
            raise IntentError("name the item to make")
        left = _cost(rules, kit, item, params)
        if kit.material is not None:
            key = next((k for k in items if k.lower() == kit.material.lower()), None)
            if key is None:
                raise IntentError(f"{name} needs {kit.material} to make it")
            items[key] -= 1
            slip.append(["Used", kit.material])
        if params.get("cost") is not None:
            _reason(params, "reason")
    wp = char.get("wp", 0)
    if wp < 1:
        raise IntentError(f"{ability.name} needs WP; {name} has none.")
    paid = min(wp, left)
    changes.set(actor, "wp", wp - paid)
    left -= paid
    slip.append(["WP", f"{paid} toward {item} ({left} still to pay)"])
    if left:
        changes.set(actor, WORK, {"item": item, "ability": ability.name, "left": left})
        changes.set(actor, "items", {k: n for k, n in items.items() if n > 0})
        return f"{name} works a shift on {item}; it needs more work"
    if work:
        changes.set(actor, WORK, None)
    items[item] = items.get(item, 0) + 1
    changes.set(actor, "items", {k: n for k, n in items.items() if n > 0})
    return f"{name} finishes {item}"


def _cost(rules: D20, kit: Craft, item: str, params: JSON) -> int:
    """WP to make ``item``: its price in the ability's coin, rounded up; the GM names the
    cost of an item the pack has no price for."""
    pack = rules.pack
    gear = _gear(pack).get(item)
    listed = item in kit.items or (kit.metal and getattr(gear, "metal", False))
    if not listed:
        raise IntentError(f"that ability can't make {item}")
    rule = pack.items.get(item)
    if rule is not None and rule.price is not None and kit.coin is not None:
        return max(1, ceil(rule.price / pack.money[kit.coin]))
    cost = params.get("cost")
    if type(cost) is not int or cost < 1:
        raise IntentError(f"{item} has no price: the GM names its WP cost")
    return cost


def sharp_cut(char: JSON, weapon: str | None) -> int:
    """Armor a sharpened weapon takes off its target."""
    sharp = char.get(SHARP)
    return sharp["by"] if isinstance(sharp, dict) and weapon == sharp.get("weapon") else 0


def action_specs(rules: D20) -> list[JSON]:
    from aigm.rulesets.d20.schema import _action_spec

    pack = rules.pack
    smashers = [n for n, a in pack.abilities.items() if smash_dice(a)]
    crafters = [n for n, a in pack.abilities.items() if a.craft is not None]
    out = [
        _action_spec(
            "strike_object",
            "Strike or break an object (a door, a lock, a chest): no roll, code deals the "
            "damage. Give the object's kind, or its armor and HP with a reason.",
            {
                "object": {"type": "string", "description": "What is struck, in a few words."},
                **({"kind": {"enum": list(pack.objects)}} if pack.objects else {}),
                "armor": {"type": "integer"},
                "hp": {"type": "integer"},
                "reason": {"type": "string"},
                "tool": {
                    "type": "string",
                    "description": "A tool item used, if any. A saw cuts through a wooden "
                    "object in a stretch, outside a fight.",
                },
                **(
                    {
                        "abilities": {"type": "array", "items": {"enum": smashers}},
                        "wp": {"type": "integer", "description": "WP spent on the ability."},
                    }
                    if smashers
                    else {}
                ),
            },
            "object",
        )
    ]
    if crafters:
        out.append(
            _action_spec(
                "craft",
                "Outside a fight, with a crafting ability: make an item (a shift of work), "
                "sharpen a weapon (a stretch), or tan a dead beast's hide (a shift).",
                {
                    "how": {"enum": list(HOW)},
                    "ability": {"enum": crafters},
                    "item": {"type": "string", "description": "The item to make."},
                    "weapon": {"type": "string", "description": "The weapon to sharpen."},
                    "beast": {"type": "string", "description": "The dead beast's exact ID."},
                    "cost": {
                        "type": "integer",
                        "description": "Only for an item with no price: the WP it costs.",
                    },
                    "reason": {"type": "string"},
                },
                "how",
                "ability",
            )
        )
    return out
