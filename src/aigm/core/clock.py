"""Read the game clock in the ruleset's units (D-039).

Core keeps game time as one whole number counted in the ruleset's smallest unit
and knows the units only through :class:`~aigm.ruleset.ClockUnit`.
"""

from __future__ import annotations

from aigm.ruleset import ClockUnit


def check_units(units: tuple[ClockUnit, ...]) -> None:
    """Raise ``ValueError`` unless the units are a valid clock, smallest first."""
    if not units:
        return
    if units[0].size != 1:
        raise ValueError("the smallest clock unit must have size 1")
    for small, big in zip(units, units[1:], strict=False):
        if big.size <= small.size or big.size % small.size:
            raise ValueError(f"{big.name!r} must be a whole number of {small.name!r} above one")
    if any(not unit.name for unit in units):
        raise ValueError("clock units need names")
    for small, big in zip(units, units[1:], strict=False):
        if small.names and (len(small.names) != big.size // small.size or not all(small.names)):
            raise ValueError(f"{small.name!r} needs one name for each {small.name} in a {big.name}")
    if units[-1].names:
        raise ValueError("the largest clock unit counts up for ever and has no names")


def clock_reading(clock: int, units: tuple[ClockUnit, ...]) -> tuple[tuple[str, int], ...]:
    """Each unit's count, largest first, starting at 1: day 1, shift 1 at the start.

    The largest unit counts up for ever; each other one counts within the next larger.
    """
    reading = []
    for index, unit in enumerate(units):
        left = clock % units[index + 1].size if index + 1 < len(units) else clock
        reading.append((unit.name, left // unit.size + 1))
    return tuple(reversed(reading))


def clock_label(clock: int, units: tuple[ClockUnit, ...]) -> str | None:
    """The two largest units for display, such as "Day 1, shift 2", or ``None`` with no units.

    A unit with ``names`` shows its name instead of its count: "Day 3, evening" (D-204).
    """
    named = {unit.name: unit.names for unit in units}
    parts = [
        named[name][count - 1] if named[name] else f"{name} {count}"
        for name, count in clock_reading(clock, units)[:2]
    ]
    text = ", ".join(parts)
    return text[:1].upper() + text[1:] if text else None


def clock_days(clock: int, units: tuple[ClockUnit, ...]) -> float | None:
    """Days since midnight on Day 1, or ``None`` with no units. In every game a day begins
    in the morning, taken as 6:00, so a campaign starts at 0.25 (D-413)."""
    return clock / units[-1].size + 0.25 if units else None


def clock_part(clock: int, units: tuple[ClockUnit, ...]) -> tuple[int, int] | None:
    """The second-largest unit's count from 1 and how many make the largest, such as (3, 4)
    for the evening of a four-part day, when that unit has ``names``; else ``None`` (D-204)."""
    if len(units) < 2 or not units[-2].names:
        return None
    return clock_reading(clock, units)[1][1], len(units[-2].names)
