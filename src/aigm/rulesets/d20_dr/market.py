"""A port's own prices, on top of the rules pack's fixed ones (D-352, #1139).

``Sea.market`` is what the port the ship lies in trades at another price, and how many slots of
each it still does this month. Past that, and anywhere without a market, goods have their usual
price. The party never buys for less than it can sell for in the same port.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from aigm.core.market import MARKET, PRICES, SLOTS, TRADED

if TYPE_CHECKING:
    from aigm.rulesets.d20_dr.sea import Sea
    from aigm.rulesets.d20_dr.sheet import Changes

MONTH = 432_000
"""30 days of the clock; ``sheet.DAY`` can't be imported here."""


@dataclass(frozen=True)
class Market:
    port: str = ""
    """The place whose market it is."""
    percent: Mapping[str, int] = field(default_factory=dict)
    left: Mapping[str, int] = field(default_factory=dict)
    """The slots of each it still trades at that price."""

    def cost(self, usual: int, what: str, slots: int, *, buying: bool) -> int:
        """The silver for ``slots`` of goods that usually bring ``usual`` each."""
        percent = self.percent.get(what, 100)
        # Its cheap goods run out, and so does what it pays well for. It never pays more for its
        # cheap goods, or asks less for what it wants.
        good = percent < 100 if buying else percent > 100
        special = min(slots, self.left.get(what, 0)) if good else slots
        # Each slot is rounded by itself, against the party, so splitting a trade earns nothing.
        each = -(-usual * percent // 100) if buying else usual * percent // 100
        return special * each + (slots - special) * usual

    def trade(self, changes: Changes, what: str, slots: int, *, buying: bool) -> None:
        """Count what the party bought or sold at the port's better price."""
        percent = self.percent.get(what, 100)
        used = min(slots, self.left.get(what, 0))
        if used and percent != 100 and buying == (percent < 100):
            kept = dict(changes[self.port].get(TRADED) or {})
            slots_before, since = _this_month(kept.get(what), changes.clock)
            kept[what] = [slots_before + used, since]
            changes.set(self.port, TRADED, kept)


def _this_month(row: object, clock: int) -> tuple[int, int]:
    """The slots traded and since when; a month after the first of them they count no more."""
    if isinstance(row, list) and len(row) == 2 and clock - row[1] < MONTH:
        return row[0], row[1]
    return 0, clock


def at(sea: Sea, changes: Changes, ship: str) -> Sea:
    """The sea's rules with the market of the port the ship lies in."""
    pid, seen = changes[ship].get("inside"), set()
    while isinstance(pid, str) and pid in changes and pid not in seen:
        if isinstance(row := changes[pid].get(MARKET), dict):
            names = {name.casefold(): name for name in sea.goods}
            percent = {
                names[what.casefold()]: n
                for what, n in row[PRICES].items()
                if what.casefold() in names
            }
            traded = changes[pid].get(TRADED) or {}
            left = {
                what: max(0, row.get(SLOTS, 1) - _this_month(traded.get(what), changes.clock)[0])
                for what in percent
            }
            return replace(sea, market=Market(pid, percent, left))
        seen.add(pid)
        pid = changes[pid].get("inside")
    return sea
