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
    "dispel",
    "transfer",
    "summon",
    "resurrect",
    "bind",
    "charge",
    "permanence",
)
BUILT = ("gm",)
"""Effects code runs today; the others wait on later magic issues (D-101)."""
TIMES = ("action", "reaction", "stretch", "shift")
RITUALS = ("stretch", "shift")
DURATIONS = ("instant", "round", "stretch", "shift", "concentration", "permanent")
REQUIREMENTS = ("word", "gesture", "focus", "ingredient")
AREAS = ("sphere", "cone")
PERSONAL, TOUCH = "personal", "touch"
BODY_DICE = (4, 6, 8, 10, 12, 20)
"""The dice a caster at 0 WP may pick to draw power from the body."""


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
        _mishap(row, f"magic.mishaps[{i}]", conditions)
        for i, row in enumerate(table.get("mishaps", []))
    )
    magic = Magic(str(attribute), tuple(schools), grimoire, **numbers, metal=metal, mishaps=mishaps)
    skills.update(dict.fromkeys(schools, magic.attribute))
    return magic, _spells(spells, magic)


def _spells(table: object, magic: Magic) -> dict[str, Spell]:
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
        )
    for spell in out.values():
        unknown = [p for p in spell.prerequisite if p not in out and p not in magic.schools]
        if unknown:
            raise ValueError(f"spells.{spell.name}: unknown prerequisite {unknown[0]!r}")
    return out


def _mishap(row: object, where: str, conditions: dict[str, str]) -> MagicMishap:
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
    if type(ends) is not int or ends < 0 or (effect in ("curse", "animal")) != (ends > 1):
        raise ValueError(f"{where}: a curse or animal row has ends, the morning die")
    return MagicMishap(
        row["text"],
        effect,
        condition,
        (dice[0], dice[1]) if dice else None,
        tuple(str(k) for k in kinds),
        ends,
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
