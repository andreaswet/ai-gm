"""The sea-fight numbers of a d20_dr pack (D-123).

The pack's ``[sea]`` table:

- ``width``, ``height``: the board in hexes; ``range``: how far guns reach; ``dr``: the DR
  of crew actions; ``start``: hexes between the ships as a fight begins.
- ``environments``: blocked hexes (rocks, reef) on a board, by the GM's named environment,
  such as ``{ open = 0, rocks = 8 }``.
- ``[[sea.sinking]]``: the d8 table rolled when a derelict takes more damage: ``up_to``,
  ``effect`` (``none``, ``sinks``, ``blast``, ``big_blast``, ``magazine``), ``rounds``
  for ``sinks`` (0 is now), ``damage`` and ``dr`` for blasts, and ``text``.
- ``wind``: ``true`` to play with the optional wind rules (point of sail, changing winds).
- ``weather``: ``true`` to give each day at sea on a map with a chart its weather from
  ``[[sea.winds]]``, whatever ``wind`` says (D-251).
- ``[[sea.winds]]``: the 2d6 changing-winds table: ``up_to``, ``effect`` (``fair``,
  ``becalmed``, ``fog`` with a ``range``, ``speed`` with a ``speed`` change, ``shift``,
  ``storm`` with a ``damage`` roll), and ``text``.
- Voyages and the crew (D-123): ``slow_headings`` (compass words) and ``slow`` (hexes a
  day lost on them, at least 1 a day left), ``encounter`` (die sides rolled each day at
  sea; a 1 means something is met), ``out_of`` (crew skill change while
  a store is out, such as ``{ food = -1, water = -3, rum = -5 }``), ``damaged`` (``[[pct,
  change], ...]``: crew skill change at or below that share of max HP, the lowest share
  that applies), ``short_handed`` (crew skill change below the least crew) and ``morale``
  (a morale roll of 2d6 + crew skill under this fails).
- ``[sea.meetings.<id>]``: what may be met on a map with a chart (D-246), each once a
  campaign: ``text`` (a few words for the GM), ``weight`` (default 1) and ``ships`` (how many
  of each ship type, such as ``{ cog = 1, skiff = "d4" }``). With none left, the GM makes
  something up. ``mind`` is what its ships do (D-248): ``hunts`` the party, ``runs`` from it,
  ``holds`` its own course, or ``near`` for what is beside the ship before anyone sees it.
  Left out, a ``monster`` hunts and dice decide for the rest. With ``flag = true`` its ships fly
  a nation's flag, picked by dice, and it may be met again under another (D-256).
- ``[sea.traders.<id>]``: merchants, written like a meeting, who come again and again (D-330):
  what is met is one of them when a ``trader_die`` (default 6) shows a 1. They run from the
  party unless ``mind`` says otherwise.
- ``[sea.nations]``: what beating a nation's ship does, see ``nations`` (D-256).
- ``[sea.notoriety]`` and ``[sea.hunters.<id>]``: who comes for a party that beats many, see
  ``notoriety`` (D-258).
- ``[sea.goods]``, ``[sea.loot]`` and ``relic_rise``: what other ships carry, see ``loot``
  (D-268). A meeting's ``loot`` says what kind of prize all its ships are.
- ``cannon_slot``: how many spare cannons fill one cargo slot (default 4, see ``guns``).
- ``hex``: how long one hex of a ship's speed is, in the setting map's unit, for sailing
  freely on a map with a chart (D-238). Left out, ships sail by the day on every map.
- Repairs, careening, upgrades and the crew's spirits: see ``yard``.
- ``[sea.specialists.<id>]``: crew who change how a ship does: ``name``, ``text``,
  ``orders`` (extra crew actions a round, even one already taken), ``morale`` (added to
  morale tests), ``rerolls`` (failed crew action tests rerolled a sea fight), ``winds``
  (times a sea fight the wind may be turned) and ``dr`` (DR changes by order, or ``all``).
- ``[sea.shanties.<id>]``: songs the crew can sing: ``name``, ``text``, ``effect`` (see
  ``shanty``), ``roll`` (dice for how much or how long), ``amount``, ``guns`` and ``loyal``.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from aigm.core import hexes
from aigm.rulesets.d20_dr import loot
from aigm.rulesets.d20_dr.loot import Goods, Kind
from aigm.rulesets.d20_dr.market import Market
from aigm.rulesets.d20_dr.nations import Nations
from aigm.rulesets.d20_dr.notoriety import Notoriety
from aigm.rulesets.d20_dr.rolls import Roll, roll_of

GUNS = ("broadsides", "small_arms", "ram")
EFFECTS = ("none", "sinks", "blast", "big_blast", "magazine")
WINDS = ("fair", "becalmed", "fog", "speed", "shift", "storm")


@dataclass(frozen=True)
class Repair:
    crew: int = 0
    crew_cost: int = 0
    shipwright: int = 0
    shipwright_cost: int = 0
    armor_days: int = 0
    armor_cost: int = 0
    careen_crew: int = 0
    careen_shipwright: int = 0
    careen_cost: int = 0
    careen_every: int = 0
    foul_every: int = 0
    foul: int = 0


@dataclass(frozen=True)
class Spirits:
    prize_days: int = 0
    prize: int = 0
    share_days: int = 0
    share: int = 0
    shore_leave: int = 0
    taken: int = 0
    least: int = 1


@dataclass(frozen=True)
class Upgrade:
    id: str
    name: str
    text: str = ""
    cost: int = 0
    speed: int = 0
    agility: int = 0
    armor: int = 0
    damage: tuple[tuple[str, int], ...] = ()
    attacks: tuple[tuple[str, int], ...] = ()
    ram_times: int = 1


TESTS = ("broadsides", "small_arms", "full_sail", "come_about", "repair")
"""The ship's tested crew actions, by order."""


@dataclass(frozen=True)
class Specialist:
    """A crew member who changes how a ship does (``[sea.specialists.<id>]``)."""

    id: str
    name: str
    text: str = ""
    orders: int = 0
    morale: int = 0
    rerolls: int = 0
    winds: int = 0
    cargo: int = 0
    dr: tuple[tuple[str, int], ...] = ()

    def dr_for(self, order: str) -> int:
        table = dict(self.dr)
        return table.get(order, 0) + table.get("all", 0)


SONGS = (
    "luck",
    "mend",
    "note",
    "winds",
    "hard_to_hit",
    "foe_skill",
    "wind_side",
    "attack_dr",
    "speed",
    "morale",
    "wave",
)
"""What a sea shanty can do; see ``shanty``."""


@dataclass(frozen=True)
class Shanty:
    """A song the crew can sing (``[sea.shanties.<id>]``)."""

    id: str
    name: str
    effect: str
    text: str = ""
    roll: Roll | None = None
    amount: int = 0
    guns: bool = False
    loyal: bool = False


def _shanties(sea: Mapping[str, Any], where: str) -> dict[str, Shanty]:
    out = {}
    for sid, row in (sea.get("shanties") or {}).items():
        at = f"{where}.shanties.{sid}"
        if not isinstance(row, dict) or row.get("effect") not in SONGS:
            raise ValueError(f"{at}.effect must be one of {', '.join(SONGS)}")
        flags = (row.get("guns", False), row.get("loyal", False))
        if type(row.get("amount", 0)) is not int or any(type(f) is not bool for f in flags):
            raise ValueError(f"{at}: amount is a whole number; guns and loyal true or false")
        out[sid] = Shanty(
            sid,
            str(row.get("name", sid)),
            row["effect"],
            str(row.get("text", "")),
            roll_of(row["roll"], f"{at}.roll") if "roll" in row else None,
            row.get("amount", 0),
            row.get("guns", False),
            row.get("loyal", False),
        )
    return out


def _specialists(sea: Mapping[str, Any], where: str) -> dict[str, Specialist]:
    out = {}
    for sid, row in (sea.get("specialists") or {}).items():
        at = f"{where}.specialists.{sid}"
        if not isinstance(row, dict):
            raise ValueError(f"{at} must be a table")
        numbers = {k: row.get(k, 0) for k in ("orders", "morale", "rerolls", "winds", "cargo")}
        if any(type(v) is not int for v in numbers.values()):
            raise ValueError(f"{at}: orders, morale, rerolls, winds and cargo are whole numbers")
        if any(numbers[k] < 0 for k in ("orders", "rerolls", "winds", "cargo")):
            raise ValueError(f"{at}: orders, rerolls, winds and cargo are 0 or more")
        dr = row.get("dr", {})
        if not isinstance(dr, dict) or any(
            k not in (*TESTS, "all") or type(v) is not int for k, v in dr.items()
        ):
            raise ValueError(f"{at}.dr gives DR changes by order: {', '.join(TESTS)} or all")
        out[sid] = Specialist(
            sid,
            str(row.get("name", sid)),
            str(row.get("text", "")),
            dr=tuple(dr.items()),
            **numbers,
        )
    return out


def _numbers[T](kind: type[T], row: object, where: str) -> T:
    if not isinstance(row, dict):
        raise ValueError(f"{where} must be a table")
    names = {f.name for f in dataclasses.fields(kind)}  # type: ignore[arg-type]
    extra = set(row) - names
    if extra:
        raise ValueError(f"{where}: unknown {', '.join(sorted(extra))}")
    for key, value in row.items():
        if type(value) is not int:
            raise ValueError(f"{where}.{key} must be a whole number")
    return kind(**row)


def _by_gun(row: Mapping[str, Any], key: str, where: str) -> tuple[tuple[str, int], ...]:
    table = row.get(key, {})
    if not isinstance(table, dict) or any(
        k not in GUNS or type(v) is not int for k, v in table.items()
    ):
        raise ValueError(f"{where}.{key} gives whole numbers by weapon: {', '.join(GUNS)}")
    return tuple(table.items())


def _yard(sea: Mapping[str, Any], where: str) -> dict[str, Any]:
    repair, fame = sea.get("repair"), sea.get("notoriety")
    spirits = sea.get("spirits")
    upgrades = {}
    for uid, row in (sea.get("upgrades") or {}).items():
        at = f"{where}.upgrades.{uid}"
        if not isinstance(row, dict):
            raise ValueError(f"{at} must be a table")
        numbers = {k: row.get(k, d) for k, d in (("cost", 0), ("speed", 0), ("agility", 0))}
        numbers |= {"armor": row.get("armor", 0), "ram_times": row.get("ram_times", 1)}
        if any(type(v) is not int for v in numbers.values()) or numbers["ram_times"] < 1:
            raise ValueError(f"{at}: cost, speed, agility, armor and ram_times are whole numbers")
        upgrades[uid] = Upgrade(
            uid,
            str(row.get("name", uid)),
            str(row.get("text", "")),
            damage=_by_gun(row, "damage", at),
            attacks=_by_gun(row, "attacks", at),
            **numbers,
        )
    return {
        "repair": None if repair is None else _numbers(Repair, repair, f"{where}.repair"),
        "spirits": None if spirits is None else _numbers(Spirits, spirits, f"{where}.spirits"),
        "upgrades": upgrades,
        "specialists": _specialists(sea, where),
        "shanties": _shanties(sea, where),
        "nations": _numbers(Nations, sea.get("nations", {}), f"{where}.nations"),
        "notoriety": None if fame is None else _numbers(Notoriety, fame, f"{where}.notoriety"),
    }


@dataclass(frozen=True)
class Winds:
    up_to: int
    effect: str
    text: str = ""
    range: int = 0
    speed: int = 0
    damage: Roll | None = None


@dataclass(frozen=True)
class Sinking:
    up_to: int
    effect: str
    text: str = ""
    rounds: Roll | None = None
    damage: Roll | None = None
    dr: int = 0


@dataclass(frozen=True)
class Meeting:
    """Something met at sea, once a campaign (D-246), or a hunter or trader, which may come
    again."""

    id: str
    text: str
    """A few words for the game master."""
    weight: int = 1
    ships: tuple[tuple[str, Roll], ...] = ()
    """How many ships of each type it brings."""
    mind: str = ""
    flag: bool = False
    """Whether its ships fly a nation's flag (D-256)."""
    least: int = 0
    """The notoriety that brings a hunter (D-258)."""
    loot: str = ""


@dataclass(frozen=True)
class Sea:
    width: int = 16
    height: int = 12
    range: int = 12
    dr: int = 12
    start: int = 8
    environments: tuple[tuple[str, int], ...] = (("open", 0),)
    sinking: tuple[Sinking, ...] = ()
    text: str = ""
    wind: bool = False
    winds: tuple[Winds, ...] = ()
    weather: bool = False
    slow_headings: tuple[str, ...] = ()
    slow: int = 0
    encounter: int = 0
    meetings: tuple[Meeting, ...] = ()
    hex: int = 0
    out_of: tuple[tuple[str, int], ...] = ()
    damaged: tuple[tuple[int, int], ...] = ()
    short_handed: int = 0
    cannon_slot: int = 4
    morale: int = 4
    repair: Repair | None = None
    spirits: Spirits | None = None
    upgrades: Mapping[str, Upgrade] = field(default_factory=dict)
    specialists: Mapping[str, Specialist] = field(default_factory=dict)
    shanties: Mapping[str, Shanty] = field(default_factory=dict)
    nations: Nations = Nations()
    notoriety: Notoriety | None = None
    hunters: tuple[Meeting, ...] = ()
    traders: tuple[Meeting, ...] = ()
    trader_die: int = 6
    """What is met is one of ``traders`` when this die shows a 1 (D-330)."""
    goods: Mapping[str, Goods] = field(default_factory=dict)
    market: Market = Market()
    """The port the ship lies in, once ``market.at`` has looked (D-352)."""
    loot: Mapping[str, Kind] = field(default_factory=dict)
    relic_rise: int = 0
    """In tenths of a percent."""
    stores: Mapping[str, int] = field(default_factory=dict)
    ransom: int = 0
    hire: int = 20
    """Silver for each new hand of the crew (D-297); 0 when nobody can be hired."""

    def aboard(self, block: Mapping[str, Any]) -> list[Specialist]:
        """The specialists a ship block lists that the pack knows."""
        return [self.specialists[s] for s in block.get("specialists", ()) if s in self.specialists]


def read(data: Mapping[str, Any]) -> Sea | None:
    sea = data.get("sea")
    if sea is None:
        return None
    where = "sea"
    numbers = {}
    for key, low in (("width", 4), ("height", 4), ("range", 1), ("dr", 1), ("start", 1)):
        value = sea.get(key)
        if type(value) is not int or value < low:
            raise ValueError(f"{where}.{key} must be a whole number of {low} or more")
        numbers[key] = value
    if numbers["width"] > hexes.MAX_SIDE or numbers["height"] > hexes.MAX_SIDE:
        raise ValueError(f"{where}: the board is at most {hexes.MAX_SIDE} hexes a side")
    envs = sea.get("environments", {"open": 0})
    if not isinstance(envs, dict) or any(type(v) is not int or v < 0 for v in envs.values()):
        raise ValueError(f"{where}.environments gives a number of blocked hexes by name")
    rows = []
    for i, row in enumerate(sea.get("sinking", ())):
        at = f"{where}.sinking[{i}]"
        if row.get("effect") not in EFFECTS:
            raise ValueError(f"{at}.effect must be one of {', '.join(EFFECTS)}")
        rows.append(
            Sinking(
                int(row["up_to"]),
                row["effect"],
                str(row.get("text", "")),
                roll_of(row["rounds"], f"{at}.rounds") if "rounds" in row else None,
                roll_of(row["damage"], f"{at}.damage") if "damage" in row else None,
                int(row.get("dr", 0)),
            )
        )
    winds = []
    for i, row in enumerate(sea.get("winds", ())):
        at = f"{where}.winds[{i}]"
        if row.get("effect") not in WINDS:
            raise ValueError(f"{at}.effect must be one of {', '.join(WINDS)}")
        if row["effect"] == "fog" and (type(row.get("range")) is not int or row["range"] < 1):
            raise ValueError(f"{at}.range must be a whole number of 1 or more")
        winds.append(
            Winds(
                int(row["up_to"]),
                row["effect"],
                str(row.get("text", "")),
                int(row.get("range", 0)),
                int(row.get("speed", 0)),
                roll_of(row["damage"], f"{at}.damage") if "damage" in row else None,
            )
        )
    if type(sea.get("wind", False)) is not bool:
        raise ValueError(f"{where}.wind must be true or false")
    if type(sea.get("weather", False)) is not bool:
        raise ValueError(f"{where}.weather must be true or false")
    if (sea.get("wind") or sea.get("weather")) and not winds:
        raise ValueError(f"{where}: the wind rules need a [[sea.winds]] table")
    stores, ransom = sea.get("stores", {}), sea.get("ransom", 0)
    hire = sea.get("hire", Sea.hire)
    if not isinstance(stores, dict) or set(stores) - set(STORES):
        raise ValueError(f"{where}.stores gives a price for {', '.join(STORES)}")
    if any(type(n) is not int or n < 0 for n in (*stores.values(), ransom, hire)):
        what = "ransom, hire and the stores' prices"
        raise ValueError(f"{where}: {what} are whole numbers of 0 or more")
    types = data.get("ships", {})
    crew, prizes = _crew(sea, where, types), loot.read(sea)
    kinds = prizes["loot"]
    used = [row.get("loot") for row in types.values() if isinstance(row, dict)]
    used += [m.loot for m in (*crew["meetings"], *crew["traders"], *crew["hunters"])]
    if unknown := {kind for kind in used if kind and kind not in kinds}:
        raise ValueError(f"{where}.loot has no {', '.join(sorted(map(str, unknown)))}")
    return Sea(
        **numbers,
        **crew,
        **_yard(sea, where),
        **prizes,
        wind=bool(sea.get("wind", False)),
        weather=bool(sea.get("weather", False)),
        winds=tuple(sorted(winds, key=lambda r: r.up_to)),
        environments=tuple((str(k), v) for k, v in envs.items()),
        sinking=tuple(sorted(rows, key=lambda r: r.up_to)),
        text=str(sea.get("text", "")),
        stores=stores,
        ransom=ransom,
        hire=hire,
    )


HEADINGS = (
    "north",
    "north-east",
    "east",
    "south-east",
    "south",
    "south-west",
    "west",
    "north-west",
)
STORES = ("food", "water", "rum")
MINDS = ("hunts", "runs", "holds", "near")


def _meetings(
    sea: Mapping[str, Any], types: Mapping[str, Any], key: str = "meetings"
) -> tuple[Meeting, ...]:
    out = []
    for mid, row in sea.get(key, {}).items():
        at = f"sea.{key}.{mid}"
        if not isinstance(row, dict) or not str(row.get("text", "")).strip():
            raise ValueError(f"{at} needs a text")
        met = row.get("ships", {})
        if not isinstance(met, dict) or any(k not in types for k in met):
            raise ValueError(f"{at}.ships gives a number by ship type")
        ships = tuple((k, roll_of(n, f"{at}.ships.{k}")) for k, n in met.items())
        mind = row.get("mind", "")
        if mind and mind not in MINDS:
            raise ValueError(f"{at}.mind must be one of {', '.join(MINDS)}")
        flag = row.get("flag", False)
        if type(flag) is not bool or (flag and not ships):
            raise ValueError(f"{at}.flag is true or false, for a meeting with ships")
        weight, least = _int(row, "weight", at, 1, 1), 0
        if key == "hunters":
            if not ships:
                raise ValueError(f"{at} needs ships")
            mind, least = mind or "hunts", _int(row, "from", at, 1, 1)
        if key == "traders":
            if not ships:
                raise ValueError(f"{at} needs ships")
            mind = mind or "runs"
        kind = str(row.get("loot", ""))
        out.append(Meeting(mid, str(row["text"]), weight, ships, mind, flag, least, kind))
    return tuple(out)


def _int(sea: Mapping[str, Any], key: str, where: str, default: int, low: int = -99) -> int:
    value = sea.get(key, default)
    if type(value) is not int or value < low:
        raise ValueError(f"{where}.{key} must be a whole number")
    return value


def _crew(sea: Mapping[str, Any], where: str, types: Mapping[str, Any]) -> dict[str, Any]:
    slow = sea.get("slow_headings", [])
    if not isinstance(slow, list) or any(h not in HEADINGS for h in slow):
        raise ValueError(f"{where}.slow_headings must list compass words: {', '.join(HEADINGS)}")
    out_of = sea.get("out_of", {})
    if not isinstance(out_of, dict) or any(
        k not in STORES or type(v) is not int for k, v in out_of.items()
    ):
        raise ValueError(f"{where}.out_of gives a crew skill change for {', '.join(STORES)}")
    damaged = sea.get("damaged", [])
    if not isinstance(damaged, list) or any(
        not isinstance(r, list) or len(r) != 2 or any(type(n) is not int for n in r)
        for r in damaged
    ):
        raise ValueError(f"{where}.damaged lists [share of max HP, crew skill change] pairs")
    return {
        "slow_headings": tuple(slow),
        "slow": _int(sea, "slow", where, 0, 0),
        "encounter": _int(sea, "encounter", where, 0, 0),
        "meetings": _meetings(sea, types),
        "hunters": _meetings(sea, types, "hunters"),
        "traders": _meetings(sea, types, "traders"),
        "trader_die": _int(sea, "trader_die", where, 6, 1),
        "hex": _int(sea, "hex", where, 0, 0),
        "out_of": tuple(out_of.items()),
        "damaged": tuple(sorted((int(p), int(c)) for p, c in damaged)),
        "short_handed": _int(sea, "short_handed", where, 0),
        "cannon_slot": _int(sea, "cannon_slot", where, 4, 1),
        "morale": _int(sea, "morale", where, 4),
    }
