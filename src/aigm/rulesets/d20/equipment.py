"""Weapon use, parrying equipment, and repairs."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from aigm.core.names import entity_title
from aigm.ruleset import JSON, Action, IntentError, Resolution, StateDelta
from aigm.rulesets.d20 import kit

if TYPE_CHECKING:
    from aigm.dice import Dice
    from aigm.rulesets.d20 import D20
    from aigm.rulesets.d20.pack import Armor, Weapon


@dataclass(frozen=True)
class GearRules:
    """Numbers for the finer weapon rules, from the pack's optional ``[gear]`` (issue #408)."""

    two_hands: int = 0
    """How much less strength a one-handed weapon needs held in both hands."""
    disarm_away: int = 0
    """Sides of the die of meters a disarmed weapon lands away, or 0 to drop it close."""
    many_legs: str | None = None
    """A foe nature that makes toppling it harder (a bane)."""
    mastercrafted: tuple[int, int, int] | None = None
    """Price times, strength need less and durability more for a mastercrafted weapon."""
    marbles: str | None = None
    """An item thrown to make a humanoid's next move need an evade roll."""
    marbles_range: int = 0
    """Meters the marbles reach."""
    defence_rolls: bool = False
    """A dragon on a dodge moves twice as far; a demon on a dodge knocks the dodger down
    (D-140)."""
    armor_wear: bool = False
    """A demon on a parry or dodge costs worn armor a point until mended (D-140)."""
    don_time: bool = False
    """In a fight, armor takes a round per point to put on or off, half with help (D-140)."""
    mount_armor: bool = False
    """Armor can be put on a mount: it slows the mount by its armor value (D-140)."""
    special_attacks: bool = False
    """Aim, drop strike, knock out, mounted charge, sacrifice a shield and a shield's
    tactical retreat (D-140, issue #598)."""
    blunt: str | None = None
    """The damage type a knock-out blow counts as against armor."""
    refit: bool = False
    """Armor made for another body must be refitted before it is worn (D-140, #600)."""


def read_gear(raw: Any) -> GearRules:
    if raw is None:
        return GearRules()
    if not isinstance(raw, dict):
        raise ValueError("gear must be a table")
    numbers = [raw.get(k, 0) for k in ("two_hands", "disarm_away", "marbles_range")]
    if any(type(n) is not int or n < 0 for n in numbers):
        raise ValueError("gear.two_hands, disarm_away and marbles_range must be whole numbers")
    made = raw.get("mastercrafted")
    if made is not None:
        keys = ("price", "requires", "durability")
        if not isinstance(made, dict) or any(type(made.get(k)) is not int for k in keys):
            raise ValueError("gear.mastercrafted needs whole-number price, requires, durability")
        made = tuple(made[k] for k in keys)
    words = [raw.get("many_legs"), raw.get("marbles"), raw.get("blunt")]
    if any(w is not None and not (isinstance(w, str) and w.strip()) for w in words):
        raise ValueError("gear.many_legs, gear.marbles and gear.blunt must be words")
    keys = ("defence_rolls", "armor_wear", "don_time", "mount_armor", "special_attacks", "refit")
    switches = {k: raw.get(k, False) for k in keys}
    if any(type(v) is not bool for v in switches.values()):
        raise ValueError("gear: its rule switches must be booleans")
    return GearRules(
        numbers[0], numbers[1], words[0], made, words[1], numbers[2], **switches, blunt=words[2]
    )


DENTS = "armor_dents"
"""Sheet entry: armor points lost by slot until mended, ``{"armor": 1}`` (D-140)."""
DONNING = "donning"
"""Sheet entry: ``{"slot", "left", "on"}``, rounds still spent putting armor on or off (D-140)."""
VISOR = "visor_down"
"""Sheet entry: true while a two-mode helmet's visor is lowered (D-140)."""
MOUNT_ARMOR = "mount_armor"
"""Sheet entry: armor worn by each of the character's mounts, by mount (D-140)."""
AIMING = "aiming"
"""Sheet entry: the foe a shooter aims at, for a boon on the next shot at it (D-140)."""
UNLOADED = "unloaded"
"""Sheet entry: weapons that must be reloaded (an action) before the next shot (D-140)."""
BLEEDING = "bleeding"
"""Sheet entry: rounds left of bleeding from a wounding weapon (D-140)."""
FINERY = "finery"
"""Mark in the session record: a decorated piece's boon was used this session (D-140)."""
ARMOR_EFFECTS = ("reinforced", "remove_bane", "spiky", "decorated")
"""What an armor property may do (D-140, issue #595): more armor with a bane on initiative,
one of the piece's banes gone, an extra unarmed damage die, or a boon once a session on a
skill of one attribute."""


@dataclass(frozen=True)
class ArmorProperty:
    """A way armor or a helmet can be made, from the pack's ``[armor_properties]``."""

    effect: str
    price: int
    """The base piece's price times this."""
    armor: int = 0
    """``reinforced``: armor added."""
    die: int = 0
    """``spiky``: sides of the unarmed damage die added."""
    attribute: str | None = None
    """``decorated``: the attribute whose skills get the boon."""
    helmets: bool = True
    """Whether a helmet can be made this way."""


def read_properties(raw: Any, attributes: Any) -> dict[str, ArmorProperty]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError("armor_properties must be a table")
    out: dict[str, ArmorProperty] = {}
    for name, row in raw.items():
        where = f"armor_properties.{name}"
        if not isinstance(row, dict) or row.get("effect") not in ARMOR_EFFECTS:
            raise ValueError(f"{where}.effect must be one of {', '.join(ARMOR_EFFECTS)}")
        effect, price = row["effect"], row.get("price")
        numbers = {k: row.get(k, 0) for k in ("armor", "die")}
        if type(price) is not int or price < 1:
            raise ValueError(f"{where}.price must be a positive whole number")
        if any(type(n) is not int or n < 0 for n in numbers.values()):
            raise ValueError(f"{where}: armor and die must be whole numbers")
        if (effect == "reinforced") != (numbers["armor"] > 0):
            raise ValueError(f"{where}: armor is for a reinforced property, and it needs one")
        if (effect == "spiky") != (numbers["die"] > 0):
            raise ValueError(f"{where}: die is for a spiky property, and it needs one")
        attribute = row.get("attribute")
        if (effect == "decorated") != (attribute in attributes):
            raise ValueError(f"{where}: attribute is for a decorated property and must be one")
        helmets = row.get("helmets", True)
        if type(helmets) is not bool:
            raise ValueError(f"{where}.helmets must be a boolean")
        out[name] = ArmorProperty(
            effect, price, numbers["armor"], numbers["die"], attribute, helmets
        )
    return out


def made_armor(
    properties: dict[str, ArmorProperty], table: dict[str, Armor], helmets: bool
) -> dict[str, tuple[str, int, Armor]]:
    """Every piece made with one property (D-140): its name ("Reinforced Chainmail", or
    "Mastercrafted Chainmail (Sneaking)" for a bane removed), with the base piece's name, the
    price multiplier and the piece as made."""
    made: dict[str, tuple[str, int, Armor]] = {}
    for word, prop in properties.items():
        if helmets and not prop.helmets:
            continue
        for name, piece in table.items():
            if prop.effect == "remove_bane":
                for skill in piece.bane:
                    left = tuple(s for s in piece.bane if s != skill)
                    made[f"{word} {name} ({skill})"] = (name, prop.price, replace(piece, bane=left))
                continue
            changed = {
                "reinforced": {"value": piece.value + prop.armor, "slow": True},
                "spiky": {"unarmed_die": prop.die},
                "decorated": {"boon": prop.attribute},
            }[prop.effect]
            made[f"{word} {name}"] = (name, prop.price, replace(piece, **changed))
    return made


@dataclass(frozen=True)
class Material:
    """What a pack's ``[weapon_materials]`` row makes of the weapons it lists (D-140, #596):
    stone, wood, a rare metal."""

    weapons: tuple[str, ...]
    price: float
    """The base weapon's price times this, rounded up."""
    supply: str | None = None
    requires: int = 0
    """Strength needed, more (or less, negative)."""
    durability: int = 0
    """Durability more (or less, negative), at least 1."""
    half_durability: bool = False
    armor_plus: int = 0
    armor_times: int = 1
    metal: bool | None = None
    """Whether it is metal; ``None`` keeps the base weapon's."""
    damage_boon: int = 0


def read_materials(raw: Any, weapons: dict[str, Weapon], supplies: Any) -> dict[str, Material]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError("weapon_materials must be a table")
    out: dict[str, Material] = {}
    for name, row in raw.items():
        where = f"weapon_materials.{name}"
        listed = row.get("weapons") if isinstance(row, dict) else None
        if not isinstance(listed, list) or not listed or any(w not in weapons for w in listed):
            raise ValueError(f"{where}.weapons must list the pack's weapons")
        price = row.get("price")
        if type(price) not in (int, float) or price <= 0:
            raise ValueError(f"{where}.price must be a positive number")
        ints = {
            k: row.get(k, d)
            for k, d in (
                ("requires", 0),
                ("durability", 0),
                ("armor_plus", 0),
                ("armor_times", 1),
                ("damage_boon", 0),
            )
        }
        if any(type(v) is not int for v in ints.values()) or ints["armor_plus"] < 0:
            raise ValueError(f"{where}: its numbers must be whole numbers")
        if ints["armor_times"] < 1 or ints["damage_boon"] not in (-1, 0, 1):
            raise ValueError(f"{where}: armor_times at least 1, damage_boon -1, 0 or 1")
        half, metal, supply = row.get("half_durability", False), row.get("metal"), row.get("supply")
        if type(half) is not bool or (metal is not None and type(metal) is not bool):
            raise ValueError(f"{where}: half_durability and metal must be booleans")
        if supply is not None and supply not in supplies:
            raise ValueError(f"{where}.supply must be one of {', '.join(supplies)}")
        out[name] = Material(
            tuple(listed), float(price), supply, half_durability=half, metal=metal, **ints
        )
    return out


def made_weapons(
    materials: dict[str, Material], weapons: dict[str, Weapon]
) -> dict[str, tuple[str, str, Weapon]]:
    """Each listed weapon made of each material: "Stone Knife", with its base weapon's name
    and the material's."""
    made: dict[str, tuple[str, str, Weapon]] = {}
    for word, m in materials.items():
        for name in m.weapons:
            w = weapons[name]
            durability = w.durability
            if durability is not None:
                durability = -(-durability // 2) if m.half_durability else durability
                durability = max(1, durability + m.durability)
            made[f"{word} {name}"] = (
                name,
                word,
                replace(
                    w,
                    requires=max(0, w.requires + m.requires),
                    durability=durability,
                    armor_plus=w.armor_plus + m.armor_plus,
                    armor_times=w.armor_times * m.armor_times,
                    metal=w.metal if m.metal is None else m.metal,
                    damage_boon=max(-1, min(1, w.damage_boon + m.damage_boon)),
                ),
            )
    return made


MASTERCRAFTED = "Mastercrafted "
"""The name prefix of a weapon made with care: the pack's base weapon, improved."""


def mastercrafted(rules: GearRules, weapons: dict[str, Weapon]) -> dict[str, Weapon]:
    """A mastercrafted version of every carried weapon (issue #408)."""
    if rules.mastercrafted is None:
        return {}
    _, less, more = rules.mastercrafted
    return {
        MASTERCRAFTED + name: replace(
            w,
            requires=max(0, w.requires - less),
            durability=None if w.durability is None else w.durability + more,
        )
        for name, w in weapons.items()
        if not w.improvised and not w.brawl and not name.startswith(MASTERCRAFTED)
    }


def requires(rules: D20, char: JSON, weapon: Weapon) -> int:
    """The strength a weapon needs: less for a one-handed weapon held in both hands, when the
    other hand is free (no shield, no second weapon drawn, no injured arm)."""
    two = (
        weapon.grip == 1
        and weapon.range is None
        and weapon is rules._weapon(char)
        and not char.get("shield")
        and not rules._one_hand(char)
    )
    return max(0, weapon.requires - (rules.pack.gear.two_hands if two else 0))


def unusable(char: JSON, weapon: Weapon, name: str | None) -> str:
    if name in char.get("broken_weapons", []):
        return f"The {name} is broken."
    if weapon.grip == 2 and char.get("shield"):
        return f"The {name} needs both hands. The shield occupies one hand."
    return ""


def parries(rules: D20, char: JSON) -> dict[str, Weapon]:
    return {
        name: weapon
        for name in (char.get("weapon"), char.get("shield"))
        if name != rules.pack.unarmed
        and (weapon := rules.pack.weapons.get(name)) is not None
        and not weapon.no_parry
        and not unusable(char, weapon, name)
        and not rules._too_weak(char, weapon)
    }


def break_parry(eid: str, char: JSON, name: str, weapon: Weapon, force: int) -> StateDelta | None:
    if weapon.durability is None or force <= weapon.durability:
        return None
    return StateDelta("set", eid, "broken_weapons", [*char.get("broken_weapons", []), name])


def repair(rules: D20, action: Action, state: JSON, dice: Dice) -> Resolution:
    rules._outside_fight(action, state)
    chars = state["entities"]
    char = chars[action.actor]
    name = entity_title(char) or action.actor
    item = action.params.get("item")
    dents = char.get(DENTS) or {}
    carried = item in (char.get("items") or {}) or item in (char.get("armor"), char.get("helmet"))
    if isinstance(item, str) and carried and dents.get(item):  # worn or carried (D-140)
        slot = "helmet" if item in rules.pack.helmets else "armor"
        return _mend_armor(rules, action, state, dice, slot, item)
    if carried and item in (char.get(kit.UNFITTED) or []):  # refitting armor for a new body (D-140)
        slot = "armor" if item in rules.pack.armor else "helmet"
        return _mend_armor(rules, action, state, dice, slot, item, refit=True)
    if not isinstance(item, str) or item not in (char.get("weapon"), char.get("shield")):
        raise IntentError("choose a weapon or shield in hand, or dented armor worn, to repair")
    broken = char.get("broken_weapons", [])
    if item in broken:
        skill = rules.pack.crafting_skill
        if not skill or char.get("crafting_tools") is not True:
            raise IntentError("repairing a broken item requires Crafting and tools")
        result = rules.resolve(
            Action(
                "test",
                action.actor,
                {"skill": skill, "time": {"unit": "shift", "reason": f"repairing the {item}"}},
            ),
            state,
            dice,
        )
        if not result.success:
            return result
        delta = StateDelta("set", action.actor, "broken_weapons", [w for w in broken if w != item])
        return replace(
            result,
            summary=f"{name} repairs the {item} over a shift",
            deltas=[*result.deltas, delta],
        )
    if item == char.get("weapon") and char.get("weapon_damaged"):
        artisan = rules._present(state, action.params.get("artisan"), "artisan", (action.actor,))
        if chars[artisan].get("artisan") is not True or chars[artisan].get("dead"):
            raise IntentError("a working artisan must repair mishap damage")
        who = entity_title(chars[artisan]) or artisan
        return Resolution(
            True,
            f"{who} repairs {name}'s {item}",
            [StateDelta("set", action.actor, "weapon_damaged", False)],
        )
    raise IntentError(f"the {item} does not need repair")


def _mend_armor(
    rules: D20, action: Action, state: JSON, dice: Dice, slot: str, item: str, refit: bool = False
) -> Resolution:
    """Dented armor is mended, or armor made for another body refitted, with tools and a
    crafting roll over a shift, or a stretch for someone whose crafting ability works that
    kind (metal, or hides) (D-140)."""
    from aigm.rulesets.d20 import abilities

    char = state["entities"][action.actor]
    name = entity_title(char) or action.actor
    skill = rules.pack.crafting_skill
    table = rules.pack.armor if slot == "armor" else rules.pack.helmets
    metal = table[item].metal
    crafts = [a.craft for a in abilities.held(rules.pack.abilities, char) if a.craft]
    items = char.get("items") or {}
    tools = char.get("crafting_tools") is True or any(c.tools in items for c in crafts)
    verb = "refit" if refit else "mend"
    if not skill or not tools:
        raise IntentError(f"{verb}ing armor requires Crafting and tools")
    fast = any((c.metal if metal else bool(c.tanned)) and c.tools in items for c in crafts)
    unit = "stretch" if fast else "shift"
    test = {"skill": skill, "time": {"unit": unit, "reason": f"{verb}ing the {item}"}}
    result = rules.resolve(Action("test", action.actor, test), state, dice)
    if not result.success:
        return result
    if refit:
        rest = list(char.get(kit.UNFITTED) or [])
        rest.remove(item)
        delta = StateDelta("set", action.actor, kit.UNFITTED, rest or None)
        summary = f"{name} refits the {item} over a {unit}"
        return replace(result, summary=summary, deltas=[*result.deltas, delta])
    left = {k: v for k, v in (char.get(DENTS) or {}).items() if k != item}
    delta = StateDelta("set", action.actor, DENTS, left or None)
    summary = f"{name} mends the {item} over a {unit}"
    return replace(result, summary=summary, deltas=[*result.deltas, delta])


MARBLED = "marbled"
"""A foe with marbles under its feet: its next move takes an evade roll (issue #408)."""


def marbles_spec(rules: D20) -> list[JSON]:
    from aigm.rulesets.d20.schema import _action_spec

    gear = rules.pack.gear
    if not gear.marbles:
        return []
    return [
        _action_spec(
            "marbles",
            f"In a fight, throw {gear.marbles} under a humanoid foe within "
            f"{gear.marbles_range} m: an action. On its next move it must keep its feet.",
            {"target": {"type": "string", "description": "The foe's exact ID."}},
            "target",
        )
    ]


def marbles(rules: D20, action: Action, state: JSON) -> Resolution:
    from aigm.rulesets.d20 import fight as fights

    gear, fight, chars = rules.pack.gear, state.get("fight"), state["entities"]
    char, target = chars[action.actor], action.params.get("target")
    name = entity_title(char) or action.actor
    if not gear.marbles or not fight:
        raise IntentError("marbles are thrown in a fight")
    if target not in rules._foes_up(state):
        raise IntentError(f"{target!r} is not a foe to throw at")
    foe_name = entity_title(chars[target]) or target
    if chars[target].get("creature") != "humanoid":
        raise IntentError(f"{gear.marbles} only trip humanoids")
    if fights.distance(fight, target, action.actor) > gear.marbles_range:
        raise IntentError(f"{foe_name} is more than {gear.marbles_range} m away")
    items = dict(char.get("items") or {})
    key = next((k for k in items if k.lower() == gear.marbles.lower() and items[k] > 0), None)
    if key is None:
        raise IntentError(f"{name} has no {gear.marbles}")
    items[key] -= 1
    if not items[key]:
        del items[key]
    return Resolution(
        True,
        f"{name} scatters {gear.marbles} under {foe_name}'s feet",
        [StateDelta("set", action.actor, "items", items), StateDelta("set", target, MARBLED, True)],
    )


def bleed(rules: D20, state: JSON, changes: Any, harm: list[JSON]) -> list[str]:
    """Each turn (each round in a fight): a bleeding character loses 1 HP, armor no help,
    until the rounds run out (D-140)."""
    lines = []
    for eid, char in state["entities"].items():
        rounds = char.get(BLEEDING)
        if type(rounds) is not int or rounds < 1 or char.get("dead"):
            continue
        pc = eid in state.get("party", []) or char.get("companion") is True
        rules._hurt(changes, eid, 1, pc, True, harm)
        changes.set(eid, BLEEDING, rounds - 1 or None)
        lines.append(f"{changes.name(eid)} bleeds for 1 damage")
    return lines


def don_tick(state: JSON, changes: Any) -> None:
    """A round passes for those busy putting armor on or off (D-140)."""
    for eid, char in state["entities"].items():
        busy = char.get(DONNING)
        if isinstance(busy, dict):
            left = busy.get("left", 0) - 1
            changes.set(eid, DONNING, {**busy, "left": left} if left > 0 else None)
