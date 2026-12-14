"""Magic (D-101): schools, spells, preparing and casting.

The rules pack names each spell and picks one of the effects below; code knows only the
effects. A character's sheet keeps the spells it knows in ``spells`` and the ones ready in
``prepared``; tricks are always ready. Casting costs WP and, except for tricks, a roll of the
spell's school.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from aigm.ruleset import JSON, IntentError

if TYPE_CHECKING:
    from aigm.rulesets.d20.pack import Armor, Weapon

GENERAL = "general"
"""The school word for spells any school can cast."""
EFFECTS = (
    "gm",
    "damage",
    "heal",
    "push",
    "test_harm",
    "hold",
    "resist",
    "boost",
    "ward",
    "protect",
    "counter",
    "dispel",
    "transfer",
    "summon",
    "resurrect",
    "bind",
    "charge",
    "permanence",
    "shatter",
    "cook",
)
BUILT = (
    "gm", "damage", "heal", "push", "test_harm", "hold", "resist", "boost", "ward", "protect",
    "counter", "dispel", "transfer", "summon", "resurrect", "bind", "charge", "permanence",
    "shatter", "cook",
)  # fmt: skip
"""Effects code runs today; the others wait on later magic issues (D-101)."""
TIMES = ("action", "reaction", "stretch", "shift")
RITUALS = ("stretch", "shift")
REACTIONS = ("protect", "counter")
"""Effects cast as a reaction to an attack or a spell: ``protect`` cuts a blow's damage by
dice, ``counter`` cuts an enemy spell's power, or a magical monster attack's dice, by its own
power level."""
DEFENCES = ("none", "dodge", "ranged")
BOOSTS = ("armor", "movement", "boon", "unarmed", "dragon", "spare")
SPARES = ("fall", "cold")
"""What a ``spare`` boost keeps its target safe from (issue #439)."""
RESISTS = ("sleep", "control")
ESCAPES = ("action", "turn")
DURATIONS = ("instant", "round", "stretch", "shift", "concentration", "permanent")
REQUIREMENTS = ("word", "gesture", "focus", "ingredient")
AREAS = ("sphere", "cone")
PERSONAL, TOUCH = "personal", "touch"
BODY_DICE = (4, 6, 8, 10, 12, 20)
"""The dice a caster at 0 WP may pick to draw power from the body."""

WITHIN = ("round", "stretch", "shift", "day", "week")
"""How long the dead may have been dead for a ``resurrect`` spell's power level."""


@dataclass(frozen=True)
class Spell:
    name: str
    school: str
    """A school from ``[magic] schools``, or :data:`GENERAL`."""
    effect: str
    rank: int = 1
    trick: bool = False
    text: str = ""
    time: str = "action"
    range: int | str = PERSONAL
    """Meters, :data:`TOUCH` or :data:`PERSONAL`."""
    area: str | None = None
    duration: str = "instant"
    power: bool = True
    """Whether the caster picks a power level; tricks never do."""
    requires: tuple[str, ...] = ()
    focus: str | None = None
    """An item that must be carried, when the focus is an item."""
    ingredient: str | None = None
    """An item used up by the casting, when the ingredient is an item."""
    prerequisite: tuple[str, ...] = ()
    """Spells or schools, any one of which must be known to learn it."""
    dice: tuple[int, int] | None = None
    """Damage, healing or push dice at power level 1; each level beyond adds a die."""
    chain: tuple[tuple[int, int], ...] = ()
    """Dice for each further target the spell jumps to, near the one before."""
    defence: str = "none"
    """How a target may meet it: ``none``, ``dodge``, or ``ranged`` (dodge, or parry with a
    shield, as a shot)."""
    damage_type: str | None = None
    ignore_armor: bool = False
    ignore_metal: bool = False
    """Metal armor doesn't help against it."""
    only: tuple[str, ...] = ()
    """Natures it works on (such as undead); empty for anyone."""
    not_monsters: bool = False
    extra_targets: bool = False
    """Each level beyond the first may hit one more target instead of adding a die."""
    indoors_double: bool = False
    """Costs twice the WP indoors."""
    injuries: str | None = None
    """A healing spell also heals one severe injury: ``healing`` (one that heals with time)
    or ``any``."""
    others_only: bool = False
    """It can't be cast on the caster."""
    prone: bool = False
    """A push spell leaves its targets prone."""
    not_sizes: tuple[str, ...] = ()
    """Foe sizes it has no effect on."""
    skill: str | None = None
    """The skill a ``test_harm`` target rolls (on a failure it takes the dice), or the skill
    or attribute a ``hold`` target rolls to break free."""
    boost: str | None = None
    """What a ``boost`` raises while it lasts: ``armor``, ``movement`` (``amount`` a power
    level), ``boon`` (on rolls of ``boosts``) or ``unarmed`` (``dice`` on unarmed hits)."""
    amount: int = 0
    boosts: tuple[str, ...] = ()
    resist: str | None = None
    """A resisted spell: ``sleep`` or ``control`` (D-101)."""
    condition: str | None = None
    """The condition a sleep spell's target gets even when it resists."""
    summons: str | None = None
    """The pack foe sheet a ``summon`` spell calls."""
    within: tuple[str, ...] = ()
    """For ``resurrect``: how long the dead may have been dead, by power level (round,
    stretch, shift, day or week, #458)."""
    level_dice: tuple[tuple[int, int], ...] = ()
    """Dice by power level, instead of ``dice`` plus a die a level (#458): what a spell
    rolls, or a summoned helper's ``damage`` dice on each attack row (other row dice stay)."""
    loss_dice: tuple[int, int] | None = None
    """For ``resurrect``: dice of skill levels the raised lose, instead of ``amount``."""
    loss_skills: tuple[str, ...] = ()
    """For ``resurrect``: the skills (or the skills of the attributes) that lose levels;
    empty for every skill."""
    loss_floor: int = 1
    """For ``resurrect``: the lowest a skill can drop to."""
    escape: str = "action"
    """How a ``hold`` target breaks free: a roll as its ``action``, or a free roll each
    ``turn``."""
    base: int = 0
    """A ``boost``'s amount before ``amount`` a power level (issue #419)."""
    instead: bool = False
    """An ``armor`` boost doesn't add to worn armor: only the higher counts."""
    double: bool = False
    """A ``movement`` boost doubles the target's movement."""
    creatures: tuple[str, ...] = ()
    """Creature kinds it works on (such as humanoid); empty for any. A character without a
    creature word counts as humanoid."""
    wp_dice: tuple[int, int] | None = None
    """WP a damage spell also takes from each target it hits."""
    chill: bool = False
    """A damage spell leaves its targets cold: no healing until they are warm again."""
    freeze: bool = False
    """A damage spell also holds the humanoids it hits, as a ``hold`` with ``skill`` and
    ``escape``."""
    fixed_dice: bool = False
    """Power levels beyond the first don't add dice (they widen the area instead)."""
    spares: tuple[str, ...] = ()
    """For a ``spare`` boost: what it keeps the target safe from, from :data:`SPARES`."""


MISHAP_EFFECTS = (
    "none",
    "condition",
    "damage",
    "wp_loss",
    "disease",
    "other_spell",
    "curse",
    "friend",
    "backfire",
    "animal",
    "younger",
    "older",
    "demon",
    "blind",
)
"""What a magical mishap row does (D-081); ``none`` is only told."""


@dataclass(frozen=True)
class MagicMishap:
    text: str
    effect: str = "none"
    condition: str | None = None
    dice: tuple[int, int] | None = None
    """Per power level for ``damage`` and ``wp_loss``; the virulence dice for ``disease``."""
    kinds: tuple[str, ...] = ()
    """Foe sheets an ``animal`` row turns the caster into, one rolled."""
    ends: int = 0
    """For a curse or an animal: the die rolled each morning; a 1 ends it."""
    every: str = "morning"
    """When the curse's die is rolled: each ``morning`` or each ``shift`` (D-113)."""
    lasting: bool = False
    """A monster's curse that Dispel can't lift (D-113)."""


@dataclass(frozen=True)
class Magic:
    """The pack's ``[magic]`` table."""

    attribute: str
    """The attribute every school uses; its base chance caps the prepared spells."""
    schools: tuple[str, ...]
    grimoire: str | None = None
    """The item that holds a character's spells."""
    level_wp: int = 2
    trick_wp: int = 1
    levels: int = 3
    start_spells: int = 3
    start_tricks: int = 3
    metal: bool = True
    """Metal armor or a metal weapon at hand blocks magic."""
    mishaps: tuple[MagicMishap, ...] = ()
    """The magical mishap table a natural 20 on a casting roll rolls on (D-081)."""
    study_skill: str = ""
    """The skill rolled to learn a spell from a found grimoire; the attribute if empty."""


def parse(
    table: object,
    spells: object,
    attributes: tuple[str, ...],
    skills: dict[str, str],
    conditions: dict[str, str],
) -> tuple[Magic | None, dict[str, Spell]]:
    """The optional ``[magic]`` and ``[spells]`` tables. The schools join ``skills``."""
    if table is None:
        if spells:
            raise ValueError("spells need a [magic] table")
        return None, {}
    if not isinstance(table, dict):
        raise ValueError("magic must be a table")
    attribute = table.get("attribute")
    if attribute not in attributes:
        raise ValueError("magic.attribute must be an attribute")
    schools = table.get("schools")
    if (
        not isinstance(schools, list)
        or not schools
        or not all(isinstance(s, str) and s and s != GENERAL for s in schools)
        or set(schools) & {*skills, *attributes}
    ):
        raise ValueError("magic.schools must list new skill names")
    numbers = {}
    for key, low, default in (
        ("level_wp", 1, 2),
        ("trick_wp", 0, 1),
        ("levels", 1, 3),
        ("start_spells", 0, 3),
        ("start_tricks", 0, 3),
    ):
        value = table.get(key, default)
        if type(value) is not int or value < low:
            raise ValueError(f"magic.{key} must be a whole number, at least {low}")
        numbers[key] = value
    grimoire = table.get("grimoire")
    if grimoire is not None and not isinstance(grimoire, str):
        raise ValueError("magic.grimoire must name an item")
    metal = table.get("metal", True)
    if not isinstance(metal, bool):
        raise ValueError("magic.metal must be true or false")
    mishaps = tuple(
        parse_mishap(row, f"magic.mishaps[{i}]", conditions)
        for i, row in enumerate(table.get("mishaps", []))
    )
    study = table.get("study_skill", attribute)
    if study not in skills and study not in attributes:
        raise ValueError("magic.study_skill must be a skill or attribute")
    magic = Magic(
        str(attribute), tuple(schools), grimoire, **numbers, metal=metal, mishaps=mishaps,
        study_skill=str(study),
    )  # fmt: skip
    skills.update(dict.fromkeys(schools, magic.attribute))
    return magic, _spells(spells, magic, {**skills, **dict.fromkeys(attributes, "")}, conditions)


def _dice(value: object, where: str) -> tuple[int, int]:
    if not (
        isinstance(value, list) and len(value) == 2 and all(type(d) is int and d > 0 for d in value)
    ):
        raise ValueError(f"{where} must be [count, sides]")
    return (value[0], value[1])


def _numbers(
    row: dict[str, Any], where: str, effect: str, skills: dict[str, str], conditions: dict[str, str]
) -> JSON:
    """The effect's own numbers and flags."""
    out: JSON = {}
    if "dice" in row:
        out["dice"] = _dice(row["dice"], f"{where}.dice")
    elif effect == "shatter" or (
        effect in ("damage", "heal", "push", "test_harm", "transfer") and not row.get("level_dice")
    ):
        raise ValueError(f"{where}: {effect} needs dice")  # shatter reads only dice
    chain = row.get("chain", [])
    if not isinstance(chain, list):
        raise ValueError(f"{where}.chain must list dice")
    out["chain"] = tuple(_dice(d, f"{where}.chain") for d in chain)
    defence = row.get("defence", "dodge" if row.get("area") else "none")
    if defence not in DEFENCES:
        raise ValueError(f"{where}: defence must be one of {', '.join(DEFENCES)}")
    out["defence"] = defence
    for key in (
        "ignore_armor", "ignore_metal", "not_monsters", "extra_targets", "indoors_double",
        "others_only", "prone",
    ):  # fmt: skip
        out[key] = _flag(row, key, where, False)
    for key in ("only", "not_sizes"):
        value = row.get(key, [])
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise ValueError(f"{where}.{key} must list words")
        out[key] = tuple(value)
    for key in ("damage_type", "injuries", "skill"):
        if (value := row.get(key)) is not None:
            if not isinstance(value, str):
                raise ValueError(f"{where}.{key} must be a word")
            out[key] = value
    if out.get("injuries") not in (None, "healing", "any"):
        raise ValueError(f"{where}.injuries must be healing or any")
    if effect in ("test_harm", "hold") and out.get("skill") not in skills:
        raise ValueError(f"{where}: {effect} needs a skill from the pack")
    for key, words, needed in (
        ("boost", BOOSTS, effect == "boost"),
        ("resist", RESISTS, effect == "resist"),
        ("escape", ESCAPES, False),
    ):
        value = row.get(key)
        if value is None and not needed:
            continue
        if value not in words:
            raise ValueError(f"{where}.{key} must be one of {', '.join(words)}")
        out[key] = value
    amount = row.get("amount", 0)
    if type(amount) is not int or amount < 0:
        raise ValueError(f"{where}.amount must be a whole number")
    out["amount"] = amount
    boosts = row.get("boosts", [])
    if not isinstance(boosts, list) or any(b not in skills for b in boosts):
        raise ValueError(f"{where}.boosts must list skills from the pack")
    out["boosts"] = tuple(boosts)
    if out.get("boost") == "unarmed" and "dice" not in out:
        raise ValueError(f"{where}: an unarmed boost needs dice")
    if (condition := row.get("condition")) is not None:
        if condition not in conditions:
            raise ValueError(f"{where}.condition must be a condition from the pack")
        out["condition"] = condition
    if effect == "summon":
        if not isinstance(row.get("summons"), str):
            raise ValueError(f"{where}: summon needs summons, a foe sheet")
        out["summons"] = row["summons"]
    within = row.get("within", [])
    if not isinstance(within, list) or any(w not in WITHIN for w in within):
        raise ValueError(f"{where}.within must list {', '.join(WITHIN)}")
    out["within"] = tuple(within)
    levels = row.get("level_dice", [])
    if not isinstance(levels, list):
        raise ValueError(f"{where}.level_dice must list dice")
    out["level_dice"] = tuple(_dice(d, f"{where}.level_dice") for d in levels)
    if "loss_dice" in row:
        out["loss_dice"] = _dice(row["loss_dice"], f"{where}.loss_dice")
    lose = row.get("loss_skills", [])
    if not isinstance(lose, list) or any(
        s not in skills and s not in skills.values() for s in lose
    ):
        raise ValueError(f"{where}.loss_skills must list skills or attributes from the pack")
    out["loss_skills"] = tuple(lose)
    floor = row.get("loss_floor", 1)
    if type(floor) is not int or floor < 0:
        raise ValueError(f"{where}.loss_floor must be a whole number")
    out["loss_floor"] = floor
    if effect == "protect" and "dice" not in out:
        raise ValueError(f"{where}: protect needs dice")
    base = row.get("base", 0)
    if type(base) is not int or base < 0:
        raise ValueError(f"{where}.base must be a whole number")
    out["base"] = base
    for key in ("instead", "double", "chill", "freeze", "fixed_dice"):
        out[key] = _flag(row, key, where, False)
    creatures = row.get("creatures", [])
    if not isinstance(creatures, list) or not all(isinstance(c, str) for c in creatures):
        raise ValueError(f"{where}.creatures must list words")
    out["creatures"] = tuple(creatures)
    if "wp_dice" in row:
        out["wp_dice"] = _dice(row["wp_dice"], f"{where}.wp_dice")
    spares = row.get("spares", [])
    if not isinstance(spares, list) or any(x not in SPARES for x in spares):
        raise ValueError(f"{where}.spares must list {', '.join(SPARES)}")
    if (out.get("boost") == "spare") != bool(spares):
        raise ValueError(f"{where}: a spare boost names what it spares (spares)")
    out["spares"] = tuple(spares)
    if out["freeze"] and out.get("skill") not in skills:
        raise ValueError(f"{where}: freeze needs a skill from the pack to break free")
    if effect == "counter" and row.get("time") != "reaction":
        raise ValueError(f"{where}: counter is cast as a reaction")
    return out


def _spells(
    table: object, magic: Magic, skills: dict[str, str], conditions: dict[str, str]
) -> dict[str, Spell]:
    if table is None:
        return {}
    if not isinstance(table, dict):
        raise ValueError("spells must be a table")
    out: dict[str, Spell] = {}
    for name, row in table.items():
        where = f"spells.{name}"
        if not isinstance(row, dict):
            raise ValueError(f"{where} must be a table")
        school = row.get("school")
        if school not in (*magic.schools, GENERAL):
            raise ValueError(f"{where}: school must be one of the magic schools or general")
        effect = row.get("effect", "gm")
        if effect not in EFFECTS:
            raise ValueError(f"{where}: effect must be one of {', '.join(EFFECTS)}")
        for key, allowed in (("time", TIMES), ("duration", DURATIONS)):
            if key in row and row[key] not in allowed:
                raise ValueError(f"{where}: {key} must be one of {', '.join(allowed)}")
        area = row.get("area")
        if area is not None and area not in AREAS:
            raise ValueError(f"{where}: area must be one of {', '.join(AREAS)}")
        reach = row.get("range", PERSONAL)
        if reach not in (PERSONAL, TOUCH) and (type(reach) is not int or reach < 1):
            raise ValueError(f"{where}: range must be meters, touch or personal")
        rank = row.get("rank", 1)
        if type(rank) is not int or rank < 1:
            raise ValueError(f"{where}: rank must be a whole number, at least 1")
        requires = row.get("requires", [])
        if not isinstance(requires, list) or any(r not in REQUIREMENTS for r in requires):
            raise ValueError(f"{where}: requires must list {', '.join(REQUIREMENTS)}")
        trick = _flag(row, "trick", where, False)
        if trick and (row.get("time", "action") != "action" or "power" in row):
            raise ValueError(f"{where}: a trick is an action without power levels")
        prerequisite = row.get("prerequisite", [])
        if not isinstance(prerequisite, list) or not all(isinstance(p, str) for p in prerequisite):
            raise ValueError(f"{where}: prerequisite must list spells or schools")
        items = {}
        for key in ("focus", "ingredient"):
            value = row.get(key)
            if value is not None and (not isinstance(value, str) or key not in requires):
                raise ValueError(f"{where}: {key} names an item and needs {key} in requires")
            items[key] = value
        out[str(name)] = Spell(
            str(name),
            str(school),
            str(effect),
            rank,
            trick,
            str(row.get("text", "")),
            str(row.get("time", "action")),
            reach,
            area,
            str(row.get("duration", "instant")),
            False if trick else _flag(row, "power", where, True),
            tuple(requires),
            items["focus"],
            items["ingredient"],
            tuple(prerequisite),
            **_numbers(row, where, str(effect), skills, conditions),
        )
    for spell in out.values():
        unknown = [p for p in spell.prerequisite if p not in out and p not in magic.schools]
        if unknown:
            raise ValueError(f"spells.{spell.name}: unknown prerequisite {unknown[0]!r}")
    return out


def parse_mishap(row: object, where: str, conditions: dict[str, str]) -> MagicMishap:
    if not isinstance(row, dict) or not isinstance(row.get("text"), str):
        raise ValueError(f"{where} needs a text")
    effect = row.get("effect", "none")
    if effect not in MISHAP_EFFECTS:
        raise ValueError(f"{where}: effect must be one of {', '.join(MISHAP_EFFECTS)}")
    condition = row.get("condition")
    if (effect == "condition") != (condition is not None) or (
        condition is not None and condition not in conditions
    ):
        raise ValueError(f"{where}: a condition row names one of the pack's conditions")
    dice = row.get("dice")
    if dice is not None and not (
        isinstance(dice, list) and len(dice) == 2 and all(type(d) is int and d > 0 for d in dice)
    ):
        raise ValueError(f"{where}: dice must be [count, sides]")
    if effect in ("damage", "wp_loss", "disease") and dice is None:
        raise ValueError(f"{where}: {effect} needs dice")
    kinds = row.get("kinds", [])
    if not isinstance(kinds, list) or (effect == "animal") != bool(kinds):
        raise ValueError(f"{where}: an animal row lists foe kinds")
    ends = row.get("ends", 0)
    if type(ends) is not int or ends < 0 or (effect in ("curse", "animal", "blind")) != (ends > 1):
        raise ValueError(f"{where}: a curse or animal row has ends, the morning die")
    every = row.get("every", "morning")
    if every not in ("morning", "shift"):
        raise ValueError(f"{where}: every must be morning or shift")
    lasting = row.get("lasting", False)
    if type(lasting) is not bool:
        raise ValueError(f"{where}: lasting must be a boolean")
    return MagicMishap(
        row["text"],
        effect,
        condition,
        (dice[0], dice[1]) if dice else None,
        tuple(str(k) for k in kinds),
        ends,
        every,
        lasting,
    )


def _flag(row: dict[str, Any], key: str, where: str, default: bool) -> bool:
    value = row.get(key, default)
    if not isinstance(value, bool):
        raise ValueError(f"{where}: {key} must be true or false")
    return value


def known(char: JSON) -> list[str]:
    """The spells a character knows: a sheet's ``spells``, or a person's ``magic`` record."""
    names = char.get("spells")
    if not isinstance(names, list):
        record = char.get("magic")
        names = record.get("spells") if isinstance(record, dict) else None
    return [n for n in names or [] if isinstance(n, str)]


def ready(spells: dict[str, Spell], char: JSON) -> list[str]:
    """The spells a character can cast without the grimoire: tricks and prepared spells. A
    character with no ``prepared`` list (an NPC) has every spell it knows ready."""
    have = known(char)
    prepared = char.get("prepared")
    if not isinstance(prepared, list):
        return have
    return [n for n in have if n in prepared or (n in spells and spells[n].trick)]


def cost(magic: Magic, spell: Spell, power: int) -> int:
    if spell.trick:
        return magic.trick_wp
    return magic.level_wp * (power if spell.power else 1)


def power_level(magic: Magic, spell: Spell, value: object) -> int:
    """The power level the cast names, checked; 1 when the spell has none."""
    if not spell.power:
        return 1
    if value is None:
        return 1
    if type(value) is not int or not 1 <= value <= magic.levels:
        raise IntentError(f"the power level must be 1 to {magic.levels}")
    return value


def not_built(spell: Spell) -> str:
    """Why a spell can't be cast yet, or ``""``."""
    if spell.effect not in BUILT:
        return f"{spell.name} needs rules the game doesn't have yet."
    return ""


def metal_reason(
    magic: Magic, worn: list[tuple[str, Armor]], held: list[tuple[str, Weapon]]
) -> str:
    """Why metal stops this character's magic, or ``""``. Carried items don't count."""
    if not magic.metal:
        return ""
    for name, armor in worn:
        if armor.metal:
            return f"no magic while wearing the {name}"
    for name, weapon in held:
        if weapon.metal:
            return f"no magic with the {name} at hand"
    return ""


def school_of(magic: Magic, spell: Spell, skills: dict[str, Any]) -> str | None:
    """The school a character rolls for ``spell``: its own school, or for a general spell
    the best school the character has. ``None`` when they have none that fits."""
    if spell.school != GENERAL:
        return spell.school if spell.school in skills else None
    have = [s for s in magic.schools if isinstance(skills.get(s), int)]
    return max(have, key=lambda s: skills[s]) if have else None
