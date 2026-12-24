"""The weather of a day at sea on the map, from the pack's changing-winds table (D-251).

It comes from dice seeded with the calendar day, so it is the same however a voyage is cut.
The trade wind stays: only how hard it blows changes, not where it blows from.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from aigm.dice import Dice
from aigm.rulesets.d20_dr.sea import Sea
from aigm.rulesets.d20_dr.sheet import DAY, HOUR

WARNING = 6
"""How many hours into its day a storm breaks at the earliest."""


@dataclass(frozen=True)
class Weather:
    """What the sky does on one day."""

    dice: Dice
    """The day's own dice, for what the storm does."""
    effect: str = "fair"
    speed: int = 0
    """Hexes a day more or less for a ship that needs the wind."""
    clear: float = 1.0
    """The share of the usual distance that can be seen."""
    breaks: int | None = None
    """The clock time a storm breaks."""

    def words(self, clock: int) -> str:
        """Today's weather for the player."""
        if self.breaks is not None:
            return "A storm is coming" if clock < self.breaks else "Clearing after the storm"
        if self.effect == "speed":
            return "Strong wind" if self.speed > 0 else "Light wind"
        return {"becalmed": "Dead calm", "fog": "Fog"}.get(self.effect, "Fair wind")

    def hexes(self, speed: int) -> int:
        """The speed of a ship that needs the wind, in hexes a day."""
        return 0 if self.effect == "becalmed" else max(1, speed + self.speed)


FAIR = Weather(Dice(0))


def of_day(sea: Sea, seed: int, day: int) -> Weather:
    """The weather of a calendar day; always fair when the pack leaves weather out."""
    if not sea.weather:
        return FAIR
    digest = hashlib.sha256(f"{seed}:weather:{day}".encode()).digest()
    dice = Dice(int.from_bytes(digest[:8], "big") >> 1)
    total = sum(dice.roll(2, 6, label="weather"))
    row = next((r for r in sea.winds if total <= r.up_to), sea.winds[-1])
    if row.effect == "storm":
        (hour,) = dice.roll(1, DAY // HOUR - WARNING, label="hour of the storm")
        return Weather(dice, "storm", breaks=day * DAY + (WARNING - 1 + hour) * HOUR)
    if row.effect == "fog":
        return Weather(dice, "fog", clear=min(1.0, row.range / sea.range))
    return Weather(dice, row.effect, row.speed if row.effect == "speed" else 0)
