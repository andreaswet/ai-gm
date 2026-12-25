"""What a port trades in: the goods that are cheap there and those it pays well for (D-352).

A setting pack gives a port a ``market``: ``prices``, in percent of what the rules pack asks for
the goods, and ``slots``, how much of each it trades at that price in a month. Below 100 the
goods are cheap there, above 100 the port wants them. The pack is the only source: a campaign
takes the market from it each time it is opened, and keeps only what the party has ``TRADED``.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

MARKET, TRADED = "market", "traded"
PRICES, SLOTS = "prices", "slots"
LEAST, MOST = 50, 200
"""The lowest and highest percent a port may ask or pay."""


def problem(row: object) -> str:
    """Why ``row`` is no market, or empty when it is one."""
    if not isinstance(row, dict) or row.keys() - {PRICES, SLOTS}:
        return f"market has only {PRICES} and {SLOTS}"
    prices, slots = row.get(PRICES), row.get(SLOTS, 1)
    if not isinstance(prices, dict) or not prices:
        return f"market needs {PRICES}: goods with their percent of the usual price"
    if not all(type(n) is int and LEAST <= n <= MOST for n in prices.values()):
        return f"market {PRICES} are whole percents from {LEAST} to {MOST}"
    if type(slots) is not int or slots < 1:
        return f"market {SLOTS} must be a whole number of 1 or more"
    return ""


def words(attrs: Mapping[str, Any]) -> tuple[str, ...]:
    """What every sailor knows about a port's trade, a line each; none without a market."""
    prices = (attrs.get(MARKET) or {}).get(PRICES, {})
    cheap = ", ".join(what for what, n in prices.items() if n < 100)
    wants = ", ".join(what for what, n in prices.items() if n > 100)
    said = (f"Cheap: {cheap}" * bool(cheap), f"Pays well for: {wants}" * bool(wants))
    return tuple(filter(None, said))
