"""Rules data packs for the d20 ruleset (D-024).

A pack is a folder with a ``rules.toml``: the six attribute IDs, which ones give
HP and WP, the skill list with each skill's attribute, the base-chance table,
the six conditions with their attributes, the chance an NPC has in a skill its
stats don't list, the starting character, and an optional ``[combat]`` table: meters
moved in a turn, the skill rolled to leave melee, the damage bonus by attribute and the
mishap table, plus ``[weapons]`` and ``[armor]`` (D-035). Pack
content stays off GitHub, except the made-up sample pack used by tests.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aigm.ruleset import RulesPackError

ATTRIBUTE_COUNT = 6
SIDES = 20


@dataclass(frozen=True)
class Weapon:
    skill: str
    """The skill rolled to attack with it."""
    damage: int
    """Sides of the damage die."""
    type: str | None = None
    """What kind of damage it does; armor may stop only some kinds."""
    requires: int = 0
    """The least value of the pack's bonus attribute that wields it without a bane."""


@dataclass(frozen=True)
class Armor:
    value: int
    """Damage it takes off every hit it protects against."""
    protects: tuple[str, ...] = ()
    """The damage types it protects against; none listed means all of them."""


@dataclass(frozen=True)
class Mishap:
    text: str
    effect: str = "none"
    """``none``, ``damaged`` (the weapon gives a bane until mended) or ``dropped`` (the
    weapon leaves the character's hand; its name is kept as ``dropped_weapon``)."""


MISHAP_EFFECTS = ("none", "damaged", "dropped")


@dataclass(frozen=True)
class RulesPack:
    name: str
    attributes: tuple[str, ...]
    hp_attribute: str
    wp_attribute: str
    skills: dict[str, str]
    """Skill name → the attribute it uses."""
    base_chance: tuple[tuple[int, int], ...]
    """(highest attribute value, base chance) rows, in rising order."""
    conditions: dict[str, str]
    """Condition name → the attribute it gives a bane on."""
    character: dict[str, Any]
    """The starting character: ``attributes`` and ``trained`` skills."""
    npc_skill: int
    """The chance an NPC without the skill or its attribute on its sheet rolls under."""
    movement: int | None = None
    """Meters a character moves in a turn, or ``None`` for a pack without distances (D-035)."""
    evade_skill: str | None = None
    """The skill rolled to leave melee, or ``None`` when leaving needs no roll."""
    bonus_attribute: str | None = None
    """The attribute that gives a damage bonus and a weapon's requirement."""
    bonus: tuple[tuple[int, int], ...] = ()
    """(highest attribute value, damage bonus) rows, in rising order."""
    weapons: dict[str, Weapon] = field(default_factory=dict)
    armor: dict[str, Armor] = field(default_factory=dict)
    mishaps: tuple[Mishap, ...] = ()
    """What a natural 20 on an attack can cause; one is drawn with seeded dice."""

    @property
    def max_attribute(self) -> int:
        return self.base_chance[-1][0]

    def base(self, value: int) -> int:
        """The base chance of a skill whose attribute is ``value``."""
        return next(chance for up_to, chance in self.base_chance if value <= up_to)


def load_rules_pack(folder: Path) -> RulesPack:
    manifest = folder / "rules.toml"
    try:
        with manifest.open("rb") as file:
            data = tomllib.load(file)
    except FileNotFoundError as exc:
        raise RulesPackError(f"Rules pack {folder.name!r} is missing its rules.toml.") from exc
    except (OSError, ValueError) as exc:
        raise RulesPackError(f"Rules pack {folder.name!r}: {exc}") from exc
    try:
        return _pack(data)
    except KeyError as exc:
        raise RulesPackError(f"Rules pack {folder.name!r}: missing {exc}") from exc
    except (AttributeError, TypeError, ValueError) as exc:
        raise RulesPackError(f"Rules pack {folder.name!r}: {exc}") from exc


def _pack(data: dict[str, Any]) -> RulesPack:
    name = _text(data["name"], "name")
    attributes = tuple(_text(a, "attributes") for a in data["attributes"])
    if len(attributes) != ATTRIBUTE_COUNT or len(set(attributes)) != ATTRIBUTE_COUNT:
        raise ValueError(f"attributes must be {ATTRIBUTE_COUNT} different IDs")

    def attribute(value: object, where: str) -> str:
        if value not in attributes:
            raise ValueError(f"{where}: unknown attribute {value!r}")
        return str(value)

    hp = attribute(data["hp_attribute"], "hp_attribute")
    wp = attribute(data["wp_attribute"], "wp_attribute")
    skills = {_text(k, "skills"): attribute(v, f"skill {k}") for k, v in data["skills"].items()}
    if not skills or set(skills) & set(attributes):
        raise ValueError("skills must be a non-empty table, with names unlike attribute IDs")
    conditions = {
        _text(k, "conditions"): attribute(v, f"condition {k}")
        for k, v in data["conditions"].items()
    }
    if sorted(conditions.values()) != sorted(attributes):
        raise ValueError("conditions must name one condition for each attribute")

    rows: list[tuple[int, int]] = []
    for row in data["base_chance"]:
        up_to, chance = row["up_to"], row["chance"]
        if type(up_to) is not int or type(chance) is not int or chance < 1:
            raise ValueError("base_chance rows need whole numbers up_to and chance (at least 1)")
        if up_to <= (rows[-1][0] if rows else 0):
            raise ValueError("base_chance rows must rise from an up_to of at least 1")
        rows.append((up_to, chance))
    if not rows:
        raise ValueError("base_chance needs at least one row")
    top = rows[-1][0]

    raw = data["character"]
    values = {attribute(k, "character"): v for k, v in raw["attributes"].items()}
    if set(values) != set(attributes) or not all(
        type(v) is int and 1 <= v <= top for v in values.values()
    ):
        raise ValueError(f"character needs every attribute, each from 1 to {top}")
    trained = list(raw.get("trained", []))
    if not all(skill in skills for skill in trained):
        raise ValueError("character: trained skills must come from the skill list")
    character = {"attributes": values, "trained": trained}
    character.update({k: raw[k] for k in ("weapon", "armor") if raw.get(k) is not None})
    npc_skill = data["npc_skill"]
    if type(npc_skill) is not int or not 1 <= npc_skill <= SIDES:
        raise ValueError(f"npc_skill must be a whole number from 1 to {SIDES}")
    combat = data.get("combat", {})
    movement = combat.get("movement")
    if movement is not None and (type(movement) is not int or movement < 1):
        raise ValueError("combat.movement must be a whole number of meters, at least 1")
    evade = combat.get("evade_skill")
    if evade is not None and evade not in skills:
        raise ValueError("combat.evade_skill must come from the skill list")
    combat_data = _combat(combat, data, attributes, skills)
    return RulesPack(
        name,
        attributes,
        hp,
        wp,
        skills,
        tuple(rows),
        conditions,
        character,
        npc_skill,
        movement,
        evade,
        *combat_data,
    )


def _combat(
    combat: dict[str, Any],
    data: dict[str, Any],
    attributes: tuple[str, ...],
    skills: dict[str, str],
) -> tuple[Any, ...]:
    """The attack rules of a pack: damage bonus, weapons, armor and mishaps."""
    attribute = combat.get("bonus_attribute")
    if attribute is not None and attribute not in attributes:
        raise ValueError("combat.bonus_attribute must be one of the attributes")
    bonus: list[tuple[int, int]] = []
    for row in combat.get("bonus", []):
        up_to, extra = row["up_to"], row["bonus"]
        if type(up_to) is not int or type(extra) is not int or extra < 0:
            raise ValueError("combat.bonus rows need whole numbers up_to and bonus")
        if up_to <= (bonus[-1][0] if bonus else 0):
            raise ValueError("combat.bonus rows must rise from an up_to of at least 1")
        bonus.append((up_to, extra))
    weapons: dict[str, Weapon] = {}
    for name, row in data.get("weapons", {}).items():
        skill, sides, requires = row["skill"], row["damage"], row.get("requires", 0)
        if skill not in skills or type(sides) is not int or sides < 1:
            raise ValueError(f"weapon {name}: needs a skill from the list and a damage die")
        if type(requires) is not int or requires < 0 or (requires and attribute is None):
            raise ValueError(f"weapon {name}: requires needs combat.bonus_attribute")
        kind = row.get("type")
        weapons[name] = Weapon(
            skill, sides, None if kind is None else _text(kind, "type"), requires
        )
    armor: dict[str, Armor] = {}
    for name, row in data.get("armor", {}).items():
        value = row["value"]
        if type(value) is not int or value < 1:
            raise ValueError(f"armor {name}: value must be a whole number, at least 1")
        armor[name] = Armor(value, tuple(_text(t, "protects") for t in row.get("protects", [])))
    mishaps = tuple(
        Mishap(_text(row["text"], "mishap"), row.get("effect", "none"))
        for row in combat.get("mishaps", [])
    )
    if any(m.effect not in MISHAP_EFFECTS for m in mishaps):
        raise ValueError(f"mishap effect must be one of {', '.join(MISHAP_EFFECTS)}")
    raw = data["character"]
    for key, table in (("weapon", weapons), ("armor", armor)):
        if raw.get(key) is not None and raw[key] not in table:
            raise ValueError(f"character {key} {raw[key]!r} is not in the pack's list")
    return attribute, tuple(bonus), weapons, armor, mishaps


def _text(value: object, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{where}: expected a non-empty text")
    return value.strip()
