"""Coins counted by name, with change made from the others (issue #323).

Shared by the pipeline (coins the extractor reports) and rulesets (prices). ``units``
maps each coin's name to its worth in the smallest coin.
"""

from __future__ import annotations

from collections.abc import Mapping

from aigm.ruleset import JSON

COINS = "coins"


def purse(attrs: JSON, units: Mapping[str, int]) -> dict[str, int]:
    """The coins a character carries, by coin name."""
    held = attrs.get(COINS)
    if not isinstance(held, dict):
        return {}
    return {k: n for k, n in held.items() if k in units and type(n) is int and n > 0}


def worth(held: Mapping[str, int], units: Mapping[str, int]) -> int:
    return sum(units[k] * n for k, n in held.items())


def in_coins(total: int, units: Mapping[str, int]) -> dict[str, int]:
    """``total`` in as few coins as possible, biggest first."""
    coins: dict[str, int] = {}
    for name, value in sorted(units.items(), key=lambda u: -u[1]):
        if total >= value:
            coins[name], total = divmod(total, value)
    return coins


def pay(held: dict[str, int], unit: str, count: int, units: Mapping[str, int]) -> bool:
    """Take ``count`` of ``unit`` from ``held``, making change; ``False`` when it falls short."""
    if held.get(unit, 0) >= count:
        held[unit] -= count
    else:
        total = worth(held, units) - units[unit] * count
        if total < 0:
            return False
        held.clear()
        held.update(in_coins(total, units))
    for k in [k for k, n in held.items() if not n]:
        del held[k]
    return True


def pay_worth(held: dict[str, int], total: int, units: Mapping[str, int]) -> bool:
    """Take coins worth ``total`` from ``held``, making change."""
    smallest = min(units, key=lambda k: units[k])
    return pay(held, smallest, total // units[smallest], units)


def add(held: dict[str, int], total: int, units: Mapping[str, int]) -> None:
    """Add coins worth ``total`` to ``held``, in as few coins as possible."""
    for name, n in in_coins(total, units).items():
        held[name] = held.get(name, 0) + n


def words(total: int, units: Mapping[str, int]) -> str:
    """``total`` in coin words, such as "1 gold, 5 silver"."""
    return ", ".join(f"{n} {k}" for k, n in in_coins(total, units).items()) or "nothing"
