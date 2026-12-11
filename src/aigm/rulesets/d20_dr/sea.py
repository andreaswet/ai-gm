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
- ``[[sea.winds]]``: the 2d6 changing-winds table: ``up_to``, ``effect`` (``fair``,
  ``becalmed``, ``fog`` with a ``range``, ``speed`` with a ``speed`` change, ``shift``,
  ``storm`` with a ``damage`` roll), and ``text``.
- Voyages and the crew (D-123): ``slow_headings`` (compass words) and ``slow`` (hexes a
  day lost on them, at least 1 a day left), ``encounter`` (die sides rolled each day at
  sea; a 1 means the GM brings something in, D-119), ``out_of`` (crew skill change while
  a store is out, such as ``{ food = -1, water = -3, rum = -5 }``), ``damaged`` (``[[pct,
  change], ...]``: crew skill change at or below that share of max HP, the lowest share
  that applies), ``short_handed`` (crew skill change below the least crew) and ``morale``
  (a morale roll of 2d6 + crew skill under this fails).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from aigm.core import hexes
from aigm.rulesets.d20_dr.rolls import Roll, roll_of

EFFECTS = ("none", "sinks", "blast", "big_blast", "magazine")
WINDS = ("fair", "becalmed", "fog", "speed", "shift", "storm")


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
    slow_headings: tuple[str, ...] = ()
    slow: int = 0
    encounter: int = 0
    out_of: tuple[tuple[str, int], ...] = ()
    damaged: tuple[tuple[int, int], ...] = ()
    short_handed: int = 0
    morale: int = 4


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
    if sea.get("wind") and not winds:
        raise ValueError(f"{where}: the wind rules need a [[sea.winds]] table")
    crew = _crew(sea, where)
    return Sea(
        **numbers,
        **crew,
        wind=bool(sea.get("wind", False)),
        winds=tuple(sorted(winds, key=lambda r: r.up_to)),
        environments=tuple((str(k), v) for k, v in envs.items()),
        sinking=tuple(sorted(rows, key=lambda r: r.up_to)),
        text=str(sea.get("text", "")),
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


def _int(sea: Mapping[str, Any], key: str, where: str, default: int, low: int = -99) -> int:
    value = sea.get(key, default)
    if type(value) is not int or value < low:
        raise ValueError(f"{where}.{key} must be a whole number")
    return value


def _crew(sea: Mapping[str, Any], where: str) -> dict[str, Any]:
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
        "out_of": tuple(out_of.items()),
        "damaged": tuple(sorted((int(p), int(c)) for p, c in damaged)),
        "short_handed": _int(sea, "short_handed", where, 0),
        "morale": _int(sea, "morale", where, 4),
    }
