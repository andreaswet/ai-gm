"""Ships as places (D-123, issue #483).

A ship is an ``area`` place with a ``ship`` block of numbers kept by code. The pack lists
the ship types under ``[ships.<id>]``:

- ``name`` and ``text``: the type's own words.
- ``hp``, ``armor`` (hull tier 0-3), ``agility``, ``speed``, ``skill`` (crew skill).
- ``broadsides``, ``small_arms``, ``ram``: damage dice, or left out when the type has none.
- ``crew_min``, ``crew_max``, ``cargo`` (cargo slots) and ``cannons`` (a full set, see
  ``guns``; left out, they are not counted).
- ``broadsides_attacks``, ``small_arms_attacks``: for big ships, how many attacks the guns
  make as the hull wears down, e.g. ``[3, 2, 1]`` is 3 above two thirds of max HP, 2 above
  one third, then 1. Left out, the guns make one attack.
- ``traits``: what sets a type apart in a sea fight: ``winds_of_hell`` (the wind never
  slows it), ``undead_fortitude`` (a DR test to stay at 1 HP instead of 0), ``terrifying``
  (the party's crew takes no crew action until it passes a morale test), ``monster`` (a sea
  beast: it closes in and rams, and dies at 0 HP) and ``never_yields`` (its crew never tests
  morale, so it never surrenders; nor does a ``monster``). ``crew_min``, ``crew_max`` and
  ``cargo`` may be left out (0) for beasts.
- ``price``: what one in good shape sells for as a prize (D-293); left out, nobody buys one.
- ``wind`` (with the wind rules): ``normal``, ``close`` (full speed close to the wind) or
  ``none`` (not moved by the wind at all); ``oars``: hexes it can always move, wind or not.

A model may give a ship place only its ``type`` (and so a ship's numbers always come from
the pack); every other entry is set by the rules. The party's own ship and its captain are
kept on the party's characters (``own_ship``, ``captain``), also by code.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from aigm.ruleset import JSON, StateDelta
from aigm.rulesets.d20_dr import freight, hold
from aigm.rulesets.d20_dr.rolls import Roll, roll_of
from aigm.rulesets.d20_dr.sea import HEADINGS, STORES

WEAPONS = ("broadsides", "small_arms", "ram")
COUNTS = (
    "hp",
    "max_hp",
    "speed",
    "crew",
    "crew_min",
    "crew_max",
    "cargo",
    "cargo_max",
    "food",
    "water",
    "rum",
    "unarmed",
    "deck_guns",
    "laden",
)
"""Ship entries that are whole numbers of zero or more."""
MODIFIERS = ("agility", "skill")
TIERS = ("armor", "armor_max")
KEYS = frozenset(
    (
        "type",
        *COUNTS,
        *MODIFIERS,
        *TIERS,
        *WEAPONS,
        "morale",
        "misfired",
        "careened",
        "upgrades",
        "sunk",
        "boarded",
        "brings",
        "sells",
        "lies",
        "voyage",
        "dry",
        "ashore",
        "course",
        "hold",
        "loot",
        "looted",
        "captives",
        "willing",
        "broken",
        "prize_at",
        "shared_at",
        "spirits",
        "unshared",
        "freight",
        "specialists",
        "shanties",
        "songs",
        "boons",
        "luck",
        "met",
    )
)
SIZES = (4, 15, 45)
"""The most hands a mere boat, a small ship and a middling ship take (D-369)."""
MODIFIER_RANGE = (-6, 6)
SMALL = 30
"""The most hit points of a small ship, such as one with a single mast."""
WIND_KINDS = ("normal", "close", "none")
TRAITS = ("winds_of_hell", "undead_fortitude", "terrifying", "monster", "never_yields")


@dataclass(frozen=True)
class ShipType:
    id: str
    name: str
    hp: int
    armor: int
    agility: int
    speed: int
    skill: int
    crew_min: int
    crew_max: int
    cargo: int
    cannons: int = 0
    broadsides: Roll | None = None
    small_arms: Roll | None = None
    ram: Roll | None = None
    text: str = ""
    attacks: Mapping[str, tuple[int, ...]] | None = None
    wind: str = "normal"
    oars: int = 0
    traits: frozenset[str] = frozenset()
    price: int = 0
    """What one in good shape sells for, or 0 when nobody buys one (D-293)."""
    loot: str = ""
    """What kind of prize it is, see ``loot``."""

    def attacks_now(self, weapon: str, hp: int, max_hp: int) -> int:
        """How many attacks ``weapon`` makes with the hull at ``hp`` of ``max_hp``."""
        steps = (self.attacks or {}).get(weapon, (1,))
        bands = len(steps)
        for i, count in enumerate(steps):
            if hp * bands > max_hp * (bands - 1 - i):
                return count
        return steps[-1]


def look(kind: ShipType) -> str:
    """How the play page draws it (``HexBoards``)."""
    if "monster" in kind.traits:
        return "beast"
    if kind.speed == 0:
        return "fort"
    return "small" if kind.hp <= SMALL else "large"


def _whole(row: Mapping[str, Any], key: str, where: str, low: int, high: int | None = None) -> int:
    value = row.get(key)
    if type(value) is not int or value < low or (high is not None and value > high):
        top = f" to {high}" if high is not None else " or more"
        raise ValueError(f"{where}.{key} must be a whole number from {low}{top}")
    return value


def read(data: Mapping[str, Any]) -> dict[str, ShipType]:
    out = {}
    low, high = MODIFIER_RANGE
    for sid, row in data.get("ships", {}).items():
        where = f"ships.{sid}"
        if not isinstance(row, dict):
            raise ValueError(f"{where} must be a table")
        guns = {k: roll_of(row[k], f"{where}.{k}") for k in WEAPONS if k in row}
        traits = row.get("traits", [])
        if not isinstance(traits, list) or any(t not in TRAITS for t in traits):
            raise ValueError(f"{where}.traits must be a list of: {', '.join(TRAITS)}")
        attacks = {}
        for k in ("broadsides", "small_arms"):
            steps = row.get(f"{k}_attacks")
            if steps is None:
                continue
            if (
                not isinstance(steps, list)
                or not steps
                or any(type(n) is not int or n < 1 for n in steps)
            ):
                raise ValueError(f"{where}.{k}_attacks must be a list of whole numbers from 1")
            attacks[k] = tuple(steps)
        ship = ShipType(
            sid,
            str(row.get("name", sid)),
            _whole(row, "hp", where, 1),
            _whole(row, "armor", where, 0, 3),
            _whole(row, "agility", where, low, high),
            _whole(row, "speed", where, 0),
            _whole(row, "skill", where, low, high),
            _whole(row, "crew_min", where, 0) if "crew_min" in row else 0,
            _whole(row, "crew_max", where, 0) if "crew_max" in row else 0,
            _whole(row, "cargo", where, 0) if "cargo" in row else 0,
            _whole(row, "cannons", where, 1) if "cannons" in row else 0,
            text=str(row.get("text", "")),
            attacks=attacks,
            wind=str(row.get("wind", "normal")),
            oars=_whole(row, "oars", where, 0) if "oars" in row else 0,
            traits=frozenset(traits),
            price=_whole(row, "price", where, 0) if "price" in row else 0,
            loot=str(row.get("loot", "")),
            **guns,
        )
        if ship.wind not in WIND_KINDS:
            raise ValueError(f"{where}.wind must be one of {', '.join(WIND_KINDS)}")
        if ship.crew_min > ship.crew_max:
            raise ValueError(f"{where}: crew_min is more than crew_max")
        out[sid] = ship
    return out


def new_block(kind: ShipType) -> JSON:
    """A whole ship block for a new ship of this type, crewed to its most."""
    block: JSON = {
        "type": kind.id,
        "hp": kind.hp,
        "max_hp": kind.hp,
        "armor": kind.armor,
        "armor_max": kind.armor,
        "agility": kind.agility,
        "speed": kind.speed,
        "skill": kind.skill,
        "crew": kind.crew_max,
        "crew_min": kind.crew_min,
        "crew_max": kind.crew_max,
        "cargo": 0,
        "cargo_max": kind.cargo,
        "morale": None,
        "misfired": [],
        "upgrades": [],
    }
    for name in WEAPONS:
        roll = getattr(kind, name)
        if roll is not None:
            block[name] = str(roll)
    return block


def size_of(kind: ShipType) -> int:
    """0 for a mere boat, to 3 for a great ship."""
    return sum(kind.crew_max > most for most in SIZES)


def of_size(types: Mapping[str, ShipType], size: int) -> list[str]:
    """The types a captain with a ship of ``size`` may have, or the nearest there are: ships
    that sail, of no unearthly kind. The dearest are a crown's, never one captain's own."""
    fit = [t for t in types.values() if t.crew_max and t.wind != "none" and not t.traits]
    fit = [t for t in fit if t.cargo] or fit
    near = min((abs(size_of(t) - size) for t in fit), default=0)
    fit = [t for t in fit if abs(size_of(t) - size) == near]
    cheapest = min((t.price for t in fit if t.price), default=0)
    return sorted(t.id for t in fit if not cheapest or 0 < t.price <= 2 * cheapest)


def block(place: JSON, types: Mapping[str, ShipType]) -> JSON | None:
    """A ship place's whole block: what the place holds over its type's numbers."""
    held = place.get("ship")
    if not isinstance(held, dict) or not _value_ok("type", held.get("type"), types):
        return None
    return {**new_block(types[held["type"]]), **held}


def ship_place(state: JSON, place_id: object) -> str | None:
    """The ship that ``place_id`` is, or is inside (a cabin, the hold), or ``None``."""
    entities = state.get("entities") or {}
    seen: set[str] = set()
    while isinstance(place_id, str) and place_id not in seen:
        seen.add(place_id)
        place = entities.get(place_id)
        if not isinstance(place, dict) or place.get("kind") != "place":
            return None
        if isinstance(place.get("ship"), dict):
            return place_id
        place_id = place.get("inside")
    return None


def feeds(state: JSON, ship: str | None) -> bool:
    """Whether those who rest aboard ``ship`` eat and drink from its stores."""
    block = state["entities"][ship]["ship"] if ship is not None else {}
    return all(type(n := block.get(store)) is int and n > 0 for store in ("food", "water"))


def _value_ok(key: str, value: object, types: Mapping[str, ShipType]) -> bool:
    if key == "type":
        return isinstance(value, str) and value in types
    if key in COUNTS:
        return type(value) is int and value >= (1 if key == "max_hp" else 0)
    if key in MODIFIERS:
        return type(value) is int and MODIFIER_RANGE[0] <= value <= MODIFIER_RANGE[1]
    if key in TIERS:
        return type(value) is int and 0 <= value <= 3
    if key in WEAPONS:
        try:
            roll_of(value, key)
        except ValueError:
            return False
        return True
    if key in ("morale",):
        return value is None or type(value) is int
    if key == "loot":
        return isinstance(value, str)
    if key == "looted":
        return isinstance(value, list) and all(isinstance(place, str) for place in value)
    if key in ("sunk", "broken"):
        return type(value) is bool
    if key in ("boarded", "brings"):
        return value is None or isinstance(value, str)
    if key == "lies":  # how the ship it is lashed to lies: see :func:`seafight.beside`
        return (
            isinstance(value, dict)
            and set(value) == {"starboard", "against"}
            and all(type(v) is bool for v in value.values())
        )
    if key == "hold":
        return hold.ok(value)
    if key == "freight":
        return freight.ok(value)
    if key == "voyage":
        return value is None or _voyage_ok(value)
    if key == "course":
        return value is None or _course_ok(value)
    whole = ("careened", "prize_at", "shared_at", "spirits", "captives", "willing", "unshared")
    if key in (*whole, "ashore"):
        return type(value) is int and value >= 0
    if key == "sells":
        return value is None or type(value) is int and value >= 0
    if key == "luck":
        return type(value) is int and value >= 0
    if key == "dry":  # the days without a store (D-299)
        return value is None or (
            isinstance(value, dict)
            and set(value) <= set(STORES)
            and all(type(days) is int and days > 0 for days in value.values())
        )
    if key == "songs":
        return _songs_ok(value)
    if key == "boons":
        return isinstance(value, list) and all(
            isinstance(b, dict)
            and isinstance(b.get("kind"), str)
            and type(b.get("amount")) is int
            and type(b.get("until")) is int
            for b in value
        )
    if key in ("misfired", "upgrades", "specialists", "shanties", "met"):
        return isinstance(value, list) and all(isinstance(v, str) for v in value)
    return False


def _songs_ok(value: object) -> bool:
    """The day's song count: ``day`` and ``sung`` whole numbers, ``hushed`` song to time."""
    if not isinstance(value, dict) or not set(value) <= {"day", "sung", "hushed"}:
        return False
    if any(type(value.get(k, 0)) is not int or value.get(k, 0) < 0 for k in ("day", "sung")):
        return False
    hushed = value.get("hushed", {})
    return isinstance(hushed, dict) and all(
        isinstance(k, str) and type(v) is int for k, v in hushed.items()
    )


def _voyage_ok(value: object) -> bool:
    if not isinstance(value, dict) or set(value) != {"to", "hexes", "done", "heading"}:
        return False
    hexes, done = value["hexes"], value["done"]
    return (
        isinstance(value["to"], str)
        and type(hexes) is int
        and type(done) is int
        and 0 <= done <= hexes
        and hexes >= 1
        and value["heading"] in HEADINGS
    )


def _point(value: object) -> bool:
    return isinstance(value, list) and len(value) == 2 and all(type(n) is int for n in value)


def _course_ok(value: object) -> bool:
    keys = {"map", "way", "to", "unit", "done"}
    if not isinstance(value, dict) or set(value) - {"chase"} != keys:
        return False
    if not isinstance(value.get("chase", ""), str):
        return False
    way, unit = value["way"], value["unit"]
    return (
        isinstance(value["map"], str)
        and isinstance(way, list)
        and len(way) >= (1 if "chase" in value else 2)  # a chase finds its way as it sails
        and all(map(_point, way))
        and (value["to"] is None or isinstance(value["to"], str))
        and isinstance(unit, list)
        and len(unit) == 2
        and isinstance(unit[0], str)
        and type(unit[1]) in (int, float)
        and unit[1] > 0
        and type(value["done"]) is int
        and value["done"] >= 0
    )


def whole_ok(value: JSON, types: Mapping[str, ShipType]) -> bool:
    """Whether a ship's block holds only what the rules know, in their ranges."""
    if not set(value) <= KEYS or "type" not in value:
        return False
    if not all(_value_ok(k, v, types) for k, v in value.items()):
        return False
    whole = {**new_block(types[value["type"]]), **value}
    return (
        whole["hp"] <= whole["max_hp"]
        and whole["armor"] <= whole["armor_max"]
        and whole["crew"] <= whole["crew_max"]
        and whole["crew_min"] <= whole["crew_max"]
        and whole["cargo_max"] == types[value["type"]].cargo  # the type's own, for every ship
        and whole["cargo"] + whole.get("laden", 0) <= whole["cargo_max"]
        and whole["cargo"] == sum(hold.goods(whole).values())
        and all(m in ("broadsides", "small_arms") for m in whole["misfired"])
    )


def valid(delta: StateDelta, state: JSON, types: Mapping[str, ShipType]) -> bool | None:
    """Whether a change to a ``ship`` block may be made; ``None`` when it isn't one."""
    head, _, key = delta.path.partition(".")
    if head != "ship":
        return None
    target = (state.get("entities") or {}).get(delta.target)
    if isinstance(target, dict) and target.get("kind") not in (None, "place"):
        return False  # only places are ships
    if delta.op == "remove":
        return False  # a sunk ship stays a ship; code marks it
    if not key:
        if not isinstance(delta.value, dict):
            return False
        if delta.op == "create":
            return set(delta.value) == {"type"} and _value_ok("type", delta.value["type"], types)
        return whole_ok(delta.value, types)
    if "." in key or key not in KEYS:
        return False
    if delta.op == "create" and key != "type":
        return False  # a model names the type; the numbers come from the pack
    if not _value_ok(key, delta.value, types):
        return False
    held = (target or {}).get("ship") if isinstance(target, dict) else None
    if delta.op == "set" and isinstance(held, dict) and _value_ok("type", held.get("type"), types):
        return whole_ok({**held, key: delta.value}, types)
    return True
