"""The weather of a place, worked out from the game clock (D-413).

A setting pack's ``climates.toml`` says what weather each climate has, month by month. From
the campaign's seed, a place's ID and the clock, code draws spells of weather with
:class:`~aigm.dice.Dice`. Nothing is saved: the same campaign at the same hour always has
the same weather, so undo and replay need nothing, and every region has its own at once.
"""

from __future__ import annotations

import hashlib
import math
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path

from aigm.dice import Dice

BLOCK = 10
"""Days drawn at a time. A spell ends with its block at the latest, and glides into the next."""
DRYING = 2.0
"""Hours for wet ground to dry to about a third."""
GLIDE = 1.0
"""Hours over which one spell passes into the next. No spell is shorter, so each glide ends
before the next begins."""
STRONG = 20.0
"""Wind in metres a second that counts as 1."""
YEAR = 365


@dataclass(frozen=True)
class Weather:
    """Weather at one place and hour. Numbers run from 0 to 1 but for ``wind_from``."""

    kind: str
    text: str
    """In plain words, for the player and the narrator."""
    cover: float = 0.0
    """Share of the sky under cloud."""
    storm: float = 0.0
    """How dark and heavy the clouds are."""
    rain: float = 0.0
    mist: float = 0.0
    dust: float = 0.0
    wind: float = 0.0
    wind_from: int = 0
    """Where the wind blows from, in degrees clockwise from north."""
    wet: float = 0.0
    """How wet the ground still is."""


_KINDS = {  # kind: words, cover, storm, rain, mist, dust, times the usual wind
    "fair": ("fair", 0.4, 0.0, 0.0, 0.0, 0.0, 1.0),
    "cloudy": ("cloudy", 0.7, 0.1, 0.0, 0.0, 0.0, 1.0),
    "overcast": ("overcast", 0.95, 0.3, 0.0, 0.0, 0.0, 1.0),
    "mist": ("misty", 0.5, 0.05, 0.0, 0.8, 0.0, 0.5),
    "haze": ("hazy with dust", 0.3, 0.0, 0.0, 0.0, 0.7, 1.0),
    "norther": ("a cool, hard north wind under broken cloud", 0.65, 0.2, 0.0, 0.0, 0.0, 2.2),
    "rain": ("light rain", 0.75, 0.3, 0.35, 0.05, 0.0, 1.1),
    "downpour": ("heavy rain", 0.95, 0.65, 0.85, 0.15, 0.0, 1.2),
    "storm": ("a thunderstorm", 1.0, 1.0, 0.9, 0.15, 0.0, 1.4),
}
USUAL = "fair"
"""What the weather is when nothing else is."""
KINDS = tuple(_KINDS)
_NORTHER = (-10.0, 30.0)
"""Where a norther blows from, in degrees from north, and how far it strays at most."""
_WINDS = ((0.06, "hardly any wind"), (0.2, "a light wind"), (0.36, "a fresh wind"))
_POINTS = ("north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west")


@dataclass(frozen=True)
class Climate:
    """One climate: each list has a number for every month, January first."""

    id: str
    name: str
    share: Mapping[str, tuple[float, ...]]
    """Percent of the hours each kind lasts; fair weather has the rest."""
    hours: Mapping[str, float]
    """How long a spell of each kind lasts on average."""
    day: Mapping[str, tuple[float, ...]]
    """How much likelier a kind begins at night (from 0:00), in the morning, in the
    afternoon and in the evening."""
    wind: tuple[float, ...]
    """The usual wind in metres a second."""
    wind_from: tuple[float, ...]
    sways: float
    """How far the wind's direction strays, in degrees."""


@dataclass(frozen=True)
class _Spell:
    """One kind of weather, in hours since midnight on Day 1."""

    start: float
    end: float
    weather: Weather


@dataclass(frozen=True)
class Squall:
    """A shower with a place of its own, which moves with the wind (D-416)."""

    id: str
    east: float
    """Kilometres east of the middle of its region; ``north`` likewise."""
    north: float
    size: float
    """Kilometres from its middle to its edge."""
    heading: int
    """Where it goes, in degrees clockwise from north; ``speed`` is in kilometres an hour."""
    speed: float
    strength: float
    """From 0 to 1. Up to 0.5 it is a darkening cloud; above that it rains under it."""
    storm: float
    """How dark it is, from 0 to 1; thunder comes from the darkest."""


_SQUALLS = {"rain": (3, 5, 6, 14), "downpour": (2, 3, 10, 18), "storm": (1, 2, 14, 26)}
"""For each kind of rain: how few and how many squalls, and how small and how large (km)."""
GROWS, FADES = 3.0, 1.0
"""Hours in which a squall's cloud grows before its spell of rain, and fades after it."""
SPREAD = 150
"""Kilometres from the middle of the region within which squalls pass."""


def made(kind: str, wind: float, wind_from: float) -> Weather:
    """Weather of ``kind``, with the usual ``wind`` (0 to 1) as that kind changes it."""
    words, cover, storm, rain, mist, dust, times = _KINDS[kind]
    wind, wind_from = min(1.0, wind * times), round(wind_from) % 360
    blows = next((words for most, words in _WINDS if wind < most), "a strong wind")
    if wind >= _WINDS[0][0]:
        blows += f" from the {_POINTS[round(wind_from / 45) % 8]}"
    text = words if kind == "norther" else f"{words}, {blows}"
    return Weather(kind, text, cover, storm, rain, mist, dust, wind, wind_from, rain)


def weather_at(climate: Climate, place: str, seed: int, day: float, first_day: int = 0) -> Weather:
    """The weather at ``place`` when ``day`` days have passed since midnight on Day 1, in a
    campaign that began on the year's day ``first_day``, counted from 0."""
    return sky_at(climate, place, seed, day, first_day)[0]


def sky_at(
    climate: Climate, place: str, seed: int, day: float, first_day: int = 0
) -> tuple[Weather, tuple[Squall, ...]]:
    """The weather of :func:`weather_at` and the squalls round the place."""
    now, block = day * 24, int(day // BLOCK)
    into = now - block * BLOCK * 24
    blocks = [block]
    if into < 5 * DRYING:  # the ground may still be wet from the block before
        blocks.insert(0, block - 1)
    if into > BLOCK * 24 - max(GLIDE, GROWS):
        blocks.append(block + 1)
    spells = [s for b in blocks for s in _spells(climate, place, seed, b, first_day)]
    index = next(i for i, spell in enumerate(spells) if now < spell.end)
    held, wet = spells[index], 0.0
    for spell in spells[: index + 1]:
        gone = min(spell.end, now) - spell.start
        # Rain wets the ground within minutes; between showers it dries.
        wet = max(
            spell.weather.rain * min(1.0, gone * 4),
            wet * math.exp(-max(0.0, gone) / DRYING),
        )
    near, share = held, 0.0  # half of each glide lies on either side of the change
    if index and now - held.start < GLIDE / 2:
        near, share = spells[index - 1], 0.5 - (now - held.start) / GLIDE
    elif index + 1 < len(spells) and held.end - now < GLIDE / 2:
        near, share = spells[index + 1], 0.5 - (held.end - now) / GLIDE
    weather = replace(_between(held.weather, near.weather, share), wet=round(wet, 3))
    squalls = tuple(q for spell in spells for q in _squalls(spell, place, seed, now))
    return weather, squalls


def _squalls(spell: _Spell, place: str, seed: int, now: float) -> list[Squall]:
    strength = min(1.0, (now - spell.start) / GROWS + 1, (spell.end - now) / FADES + 1)
    if spell.weather.kind not in _SQUALLS or strength <= 0:
        return []
    few, many, small, large = _SQUALLS[spell.weather.kind]
    name = f"{place}-{spell.start:.2f}"
    dice = _dice(f"squalls:{seed}:{name}")
    heading, speed = (spell.weather.wind_from + 180) % 360, 10 + 40 * spell.weather.wind
    blows, gone = math.radians(heading), speed * (now - (spell.start + spell.end) / 2)
    found = []
    for i in range(few + int(_part(dice) * (many - few + 1))):
        # The first passes over the middle of the region halfway through the spell.
        off, side = SPREAD * math.sqrt(_part(dice)) * (i > 0), math.tau * _part(dice)
        found.append(
            Squall(
                f"{name}-{i}",
                round(off * math.sin(side) + gone * math.sin(blows), 2),
                round(off * math.cos(side) + gone * math.cos(blows), 2),
                round(small + (large - small) * _part(dice), 1),
                heading,
                round(speed, 1),
                round(strength, 3),
                spell.weather.storm,
            )
        )
    return found


def _between(held: Weather, other: Weather, share: float) -> Weather:
    mixed = {
        name: round(getattr(held, name) * (1 - share) + getattr(other, name) * share, 3)
        for name in ("cover", "storm", "rain", "mist", "dust", "wind")
    }
    turn = (other.wind_from - held.wind_from + 180) % 360 - 180
    if turn == -180 and other.wind_from > held.wind_from:
        turn = 180  # opposite winds turn through the same side from either end of the glide
    return replace(held, **mixed, wind_from=round(held.wind_from + turn * share) % 360)


def _spells(climate: Climate, place: str, seed: int, block: int, first_day: int) -> list[_Spell]:
    dice = _dice(f"weather:{seed}:{place}:{block}")
    spells: list[_Spell] = []
    at, last = block * BLOCK * 24.0, (block + 1) * BLOCK * 24.0
    while at < last:
        date = first_day + at / 24
        part = int(at % 24 // 6)
        share = {k: _in_month(v, date) for k, v in climate.share.items()}
        share[USUAL] = max(0.0, 100 - sum(share.values()))
        odds = {
            kind: s / climate.hours[kind] * climate.day.get(kind, (1.0,) * 4)[part]
            for kind, s in share.items()
        }
        kind = _pick(odds, _part(dice))
        # Long spells are rarer than short ones.
        lasts = GLIDE - math.log(1 - _part(dice)) * (climate.hours[kind] - GLIDE)
        wind = _in_month(climate.wind, date) / STRONG * _gusts(_part(dice))
        side, sways = _turning(climate.wind_from, date), 2 * climate.sways
        if kind == "norther":
            side, sways = _NORTHER
        side += (_part(dice) + _part(dice) - 1) * sways
        end = at + lasts if at + lasts <= last - GLIDE else last
        spells.append(_Spell(at, end, made(kind, wind, side)))
        at = end
    return spells


def _gusts(part: float) -> float:
    """How the wind compares with the month's mean: the spread measured on open coasts such
    as Barbados and Curaçao, from near calm to twice the mean (a Weibull curve of shape 3)."""
    return (-math.log(1 - part)) ** (1 / 3) / math.gamma(4 / 3)


def _dice(name: str) -> Dice:
    return Dice(int.from_bytes(hashlib.sha256(name.encode()).digest()[:8], "big"))


def _pick(odds: Mapping[str, float], part: float) -> str:
    left = part * sum(odds.values())
    for kind, chance in odds.items():
        left -= chance
        if left < 0:
            return kind
    return USUAL


def _part(dice: Dice) -> float:
    """A number from 0 up to 1."""
    return (dice.roll(1, 10_000, "weather")[0] - 1) / 10_000


def _month(date: float) -> tuple[int, int, float]:
    """The two months whose middles ``date`` lies between, and how far along it is."""
    at = date % YEAR / YEAR * 12 - 0.5
    before = math.floor(at)
    return before % 12, (before + 1) % 12, at - before


def _in_month(numbers: tuple[float, ...], date: float) -> float:
    before, after, share = _month(date)
    return numbers[before] * (1 - share) + numbers[after] * share


def _turning(sides: tuple[float, ...], date: float) -> float:
    before, after, share = _month(date)
    turn = (sides[after] - sides[before] + 180) % 360 - 180
    return sides[before] + turn * share


def load_climates(folder: Path, errors: list[str]) -> dict[str, Climate]:
    """A setting pack's ``climates.toml``, by climate ID; empty without the file."""
    path = folder / "climates.toml"
    if not path.is_file() or path.is_symlink():
        return {}
    try:
        with path.open("rb") as file:
            tables = tomllib.load(file)
    except (OSError, ValueError) as exc:
        errors.append(f"climates.toml: {exc}")
        return {}
    found = {}
    for cid, table in tables.items():
        try:
            found[cid] = _climate(cid, table)
        except ValueError as exc:
            errors.append(f"climates.toml {cid}: {exc}")
    return found


def _climate(cid: str, table: object) -> Climate:
    if not isinstance(table, dict):
        raise ValueError("must be a table")
    if unknown := table.keys() - {"name", "share", "hours", "day", "wind", "wind_from", "sways"}:
        raise ValueError(f"unknown fields {', '.join(sorted(unknown))}")
    name = table.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("needs a name")
    share = {k: _numbers(v, 12, f"share {k}") for k, v in _by_kind(table, "share").items()}
    if USUAL in share:
        raise ValueError(f"{USUAL} has the hours the other kinds leave, so it takes no share")
    if any(sum(month) > 100.001 for month in zip(*share.values(), strict=True)):
        raise ValueError("a month's shares add up to more than 100")
    hours = {k: _numbers([v], 1, f"hours {k}")[0] for k, v in _by_kind(table, "hours").items()}
    if missing := [k for k in (*share, USUAL) if hours.get(k, 0) < GLIDE]:
        raise ValueError(f"hours needs a number of 1 or more for {', '.join(missing)}")
    day = {k: _numbers(v, 4, f"day {k}") for k, v in _by_kind(table, "day").items()}
    if any(not all(parts) for parts in day.values()):
        raise ValueError("day needs numbers above 0")
    return Climate(
        cid,
        name.strip(),
        share,
        hours,
        day,
        _numbers(table.get("wind"), 12, "wind"),
        _numbers(table.get("wind_from"), 12, "wind_from"),
        _numbers([table.get("sways", 0)], 1, "sways")[0],
    )


def _by_kind(table: Mapping[str, object], field: str) -> dict[str, object]:
    rows = table.get(field, {})
    if not isinstance(rows, dict) or not rows.keys() <= set(KINDS):
        raise ValueError(f"{field} is a table by kind of weather: {', '.join(KINDS)}")
    return rows


def _numbers(value: object, count: int, label: str) -> tuple[float, ...]:
    if (
        not isinstance(value, list)
        or len(value) != count
        or any(type(n) not in (int, float) or not 0 <= n < math.inf for n in value)
    ):
        raise ValueError(f"{label} needs {count} number{'s' * (count > 1)} of 0 or more")
    return tuple(float(n) for n in value)
