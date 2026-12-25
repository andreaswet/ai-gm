"""Weapons, armor, hats and foe sheets from a d20_dr pack (D-122, issue #482).

- ``[weapons.<name>]``: ``damage``; optional ``ranged``, ``gun`` (ignores armor, reloads,
  uses shot, misfires), ``reload`` (actions, default 2), ``range`` (feet), ``close`` and
  ``close_range`` (other damage up close), ``close_dr`` (the DR up close), ``reach``,
  ``two_handed``, ``ability`` (tested to attack, when not the usual one), ``pierce`` (tiers
  their armor counts lower), ``crit_damage`` (added on a critical hit), ``throw``
  (``ability``, ``dr``, ``range``: a melee weapon that can be thrown, which leaves the
  hand), ``price``, ``text``. A DR here is what it is against someone of the normal DR.
- ``[armor.<name>]``: ``tier``, ``agility_dr`` (added to Agility tests), ``defence_dr``
  (added to defence instead, when given), ``price``, ``text``.
- ``[hats.<name>]``: ``soak`` (damage taken off each hit), ``breakable`` (may be broken to
  ignore one hit), ``price``, ``text``.
- ``[guns]``: ``shot`` (the item a gun uses up), ``misfire`` (d6 rows: ``up_to``,
  ``backfire`` damage dice and/or ``broken``, ``text``).
- ``[foes.<kind>]``: a foe sheet (D-054 for this ruleset): ``hp``, ``morale`` (none =
  never breaks), ``armor``, ``dr_to_hit``, ``dr_to_defend``, ``per_round`` attacks, the
  ``attacks`` rows (``name``, ``damage``, ``gun``, ``range`` in feet, ``area``, ``on_hit``,
  ``text``),
  ``creature``, ``leader``, ``rise``, ``terrify``, ``text``, ``unique`` (one person's own
  sheet, which the GM isn't offered for anyone else).
- Weapons may have an ``on_hit`` row too, and one for ``on_low``: when the damage die
  shows its lowest number. Conditions, ``on_hit``, ``rise`` and ``terrify``:
  see :mod:`aigm.rulesets.d20_dr.effects`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from aigm.ruleset import CREATURE_WORDS
from aigm.rulesets.d20_dr.effects import (
    ABILITY_IDS,
    Condition,
    OnHit,
    Rise,
    read_conditions,
    read_on_hit,
    read_rise,
)
from aigm.rulesets.d20_dr.rolls import Roll, roll_of


@dataclass(frozen=True)
class Throw:
    ability: str
    dr: int
    range: int = 0


@dataclass(frozen=True)
class Weapon:
    name: str
    damage: Roll
    ranged: bool = False
    gun: bool = False
    reload: int = 0
    range: int = 0
    close: Roll | None = None
    close_range: int = 0
    reach: bool = False
    two_handed: bool = False
    price: int = 0
    text: str = ""
    on_hit: OnHit | None = None
    on_low: OnHit | None = None
    ability: str = "strength"
    close_dr: int = 0
    pierce: int = 0
    crit_damage: Roll | None = None
    throw: Throw | None = None


@dataclass(frozen=True)
class Armor:
    name: str
    tier: int
    agility_dr: int = 0
    defence_dr: int | None = None
    price: int = 0
    text: str = ""


@dataclass(frozen=True)
class Hat:
    name: str
    soak: int = 0
    breakable: bool = False
    price: int = 0
    text: str = ""


@dataclass(frozen=True)
class Misfire:
    up_to: int
    text: str
    backfire: Roll | None = None
    broken: bool = False


@dataclass(frozen=True)
class FoeAttack:
    name: str
    damage: Roll
    gun: bool = False
    text: str = ""
    area: bool = False
    """It strikes every player character present, each defending on their own."""
    on_hit: OnHit | None = None
    range: int = 0
    """Feet it goes on a fight board; 0: as the weapon of its name, else see ``ground``."""
    item: str = ""
    """The pack's weapon it is made with (D-291); empty for claws and the like."""


@dataclass(frozen=True)
class FoeSheet:
    kind: str
    hp: Roll
    morale: int | None
    armor: int
    attacks: tuple[FoeAttack, ...]
    per_round: int = 1
    dr_to_hit: int | None = None
    dr_to_defend: int | None = None
    creature: str = "humanoid"
    leader: bool = False
    text: str = ""
    rise: Rise | None = None
    terrify: OnHit | None = None
    wears: str = ""
    """The armor it has on, by the pack's name (D-291)."""
    penniless: bool = False
    unique: bool = False
    """One person's own sheet, so the GM isn't offered it for anyone else (D-334)."""


@dataclass(frozen=True)
class Spoils:
    silver: Roll
    leader_silver: Roll
    keepsake: int = 0
    leader_keepsake: int = 0


@dataclass(frozen=True)
class Gear:
    weapons: dict[str, Weapon]
    armor: dict[str, Armor]
    hats: dict[str, Hat]
    shot: str
    misfire: tuple[Misfire, ...]
    foes: dict[str, FoeSheet]
    conditions: dict[str, Condition]
    spoils: Spoils | None = None
    """What the beaten have on them (D-291); ``None``: no silver and no personal things."""


def _bool(row: dict[str, Any], key: str, where: str) -> bool:
    value = row.get(key, False)
    if type(value) is not bool:
        raise ValueError(f"{where}.{key} must be true or false")
    return value


def _int(row: dict[str, Any], key: str, where: str, default: int = 0) -> int:
    value = row.get(key, default)
    if type(value) is not int or value < 0:
        raise ValueError(f"{where}.{key} must be a whole number >= 0")
    return value


def _tier(value: object, where: str) -> int:
    if type(value) is not int or not 0 <= value <= 3:
        raise ValueError(f"{where} must be an armor tier from 0 to 3")
    return value


def _ability(value: object, where: str) -> str:
    if value not in ABILITY_IDS:
        raise ValueError(f"{where}: unknown ability {value!r}")
    return str(value)


def _throw(row: object, where: str) -> Throw | None:
    if row is None:
        return None
    if not isinstance(row, dict) or type(row.get("dr")) is not int:
        raise ValueError(f"{where} needs an ability and a dr")
    return Throw(_ability(row.get("ability"), where), row["dr"], _int(row, "range", where))


def read(data: dict[str, Any]) -> Gear:
    conditions = read_conditions(data)
    weapons = {}
    for name, row in data.get("weapons", {}).items():
        where = f"weapons.{name}"
        gun = _bool(row, "gun", where)
        ranged = _bool(row, "ranged", where) or gun
        if ranged and "throw" in row:
            raise ValueError(f"{where}: only a melee weapon has a throw")
        weapons[name] = Weapon(
            name=name,
            damage=roll_of(row["damage"], f"{where}.damage"),
            ranged=ranged,
            gun=gun,
            reload=_int(row, "reload", where, 2 if gun else 0),
            range=_int(row, "range", where),
            close=roll_of(row["close"], f"{where}.close") if "close" in row else None,
            close_range=_int(row, "close_range", where),
            reach=_bool(row, "reach", where),
            two_handed=_bool(row, "two_handed", where),
            price=_int(row, "price", where),
            text=str(row.get("text", "")),
            on_hit=read_on_hit(row.get("on_hit"), where, conditions),
            on_low=read_on_hit(row.get("on_low"), where, conditions),
            ability=_ability(row.get("ability", "presence" if ranged else "strength"), where),
            close_dr=_int(row, "close_dr", where),
            pierce=_int(row, "pierce", where),
            crit_damage=roll_of(row["crit_damage"], f"{where}.crit_damage")
            if "crit_damage" in row
            else None,
            throw=_throw(row.get("throw"), f"{where}.throw"),
        )
    armor = {}
    for name, row in data.get("armor", {}).items():
        where = f"armor.{name}"
        defence = row.get("defence_dr")
        armor[name] = Armor(
            name=name,
            tier=_tier(row["tier"], f"{where}.tier"),
            agility_dr=_int(row, "agility_dr", where),
            defence_dr=None if defence is None else _int(row, "defence_dr", where),
            price=_int(row, "price", where),
            text=str(row.get("text", "")),
        )
    hats = {
        name: Hat(
            name=name,
            soak=_int(row, "soak", f"hats.{name}"),
            breakable=_bool(row, "breakable", f"hats.{name}"),
            price=_int(row, "price", f"hats.{name}"),
            text=str(row.get("text", "")),
        )
        for name, row in data.get("hats", {}).items()
    }
    guns = data.get("guns", {})
    misfire = tuple(
        Misfire(
            up_to=_int(row, "up_to", "guns.misfire"),
            text=str(row["text"]),
            backfire=roll_of(row["backfire"], "guns.misfire.backfire")
            if "backfire" in row
            else None,
            broken=_bool(row, "broken", "guns.misfire"),
        )
        for row in guns.get("misfire", [])
    )
    if any(w.gun for w in weapons.values()) and not (guns.get("shot") and misfire):
        raise ValueError("a pack with guns needs [guns] shot and misfire rows")
    foes = {
        kind: _foe(kind, row, conditions, weapons, armor)
        for kind, row in data.get("foes", {}).items()
    }
    return Gear(
        weapons, armor, hats, str(guns.get("shot", "")), misfire, foes, conditions, _spoils(data)
    )


def _spoils(data: dict[str, Any]) -> Spoils | None:
    row = data.get("spoils")
    if row is None:
        return None
    chances = [row.get("keepsake", 0), row.get("leader_keepsake", 0)]
    if any(type(n) is not int or not 0 <= n <= 100 for n in chances):
        raise ValueError("spoils: a keepsake's chance is a whole number of percent, 0 to 100")
    silver = roll_of(row["silver"], "spoils.silver")
    most = roll_of(row.get("leader_silver", row["silver"]), "spoils.leader_silver")
    return Spoils(silver, most, *chances)


def _foe(
    kind: str,
    row: dict[str, Any],
    conditions: dict[str, Condition],
    weapons: dict[str, Weapon],
    armor: dict[str, Armor],
) -> FoeSheet:
    where = f"foes.{kind}"
    creature = row.get("creature", "humanoid")
    if creature not in CREATURE_WORDS:
        raise ValueError(f"{where}.creature must be one of {', '.join(CREATURE_WORDS)}")
    named = {name.lower(): name for name in weapons} if creature == "humanoid" else {}
    attacks = tuple(
        FoeAttack(
            name=str(a["name"]),
            damage=roll_of(a["damage"], f"{where}.attacks.damage"),
            gun=_bool(a, "gun", where),
            text=str(a.get("text", "")),
            area=_bool(a, "area", where),
            on_hit=read_on_hit(a.get("on_hit"), f"{where}.attacks", conditions),
            range=_int(a, "range", where),
            item=str(a.get("item", named.get(str(a["name"]).lower(), ""))),
        )
        for a in row["attacks"]
    )
    if not attacks:
        raise ValueError(f"{where} needs at least one attack")
    if unknown := [a.item for a in attacks if a.item and a.item not in weapons]:
        raise ValueError(f"{where}.attacks: no weapon is called {unknown[0]!r}")
    wears = str(row.get("wears", ""))
    if wears and wears not in armor:
        raise ValueError(f"{where}.wears: no armor is called {wears!r}")
    morale = row.get("morale")
    if morale is not None and (type(morale) is not int or morale < 2):
        raise ValueError(f"{where}.morale must be 2 or more, or left out")
    return FoeSheet(
        kind=kind,
        hp=roll_of(row["hp"], f"{where}.hp"),
        morale=morale,
        armor=_tier(row.get("armor", 0), f"{where}.armor"),
        attacks=attacks,
        per_round=max(1, _int(row, "per_round", where, 1)),
        dr_to_hit=row.get("dr_to_hit"),
        dr_to_defend=row.get("dr_to_defend"),
        creature=creature,
        leader=_bool(row, "leader", where),
        text=str(row.get("text", "")),
        rise=read_rise(row.get("rise"), where),
        terrify=read_on_hit(row.get("terrify"), f"{where}.terrify", conditions),
        wears=wears,
        penniless=_bool(row, "penniless", where),
        unique=_bool(row, "unique", where),
    )
