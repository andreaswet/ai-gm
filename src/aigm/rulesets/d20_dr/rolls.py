"""Dice written as text in a d20_dr pack, such as ``d6`` or ``2d4+1`` (D-122)."""

from __future__ import annotations

import re
from dataclasses import dataclass

from aigm.dice import Dice

DICE = re.compile(r"^(\d*)d(\d+)([+-]\d+)?$")


@dataclass(frozen=True)
class Roll:
    """Dice such as ``2d6+1``: count, sides and a fixed bonus. A plain number is ``0dN+n``."""

    count: int
    sides: int
    bonus: int = 0

    def __str__(self) -> str:
        if not self.count:
            return str(self.bonus)
        bonus = f"{self.bonus:+d}" if self.bonus else ""
        return f"{self.count if self.count > 1 else ''}d{self.sides}{bonus}"

    @property
    def most(self) -> int:
        return self.count * self.sides + self.bonus


def roll_of(value: object, where: str) -> Roll:
    if type(value) is int:
        return Roll(0, 1, value)
    if isinstance(value, str) and re.fullmatch(r"-?\d+", value.strip()):
        return Roll(0, 1, int(value))  # a fixed number, as str(Roll) writes it
    match = DICE.match(value) if isinstance(value, str) else None
    if match is None:
        raise ValueError(f"{where}: {value!r} is not dice like 'd6' or '2d4+1'")
    count = int(match.group(1) or 1)
    sides = int(match.group(2))
    if count < 1 or sides < 1:
        raise ValueError(f"{where}: {value!r} is not dice")
    return Roll(count, sides, int(match.group(3) or 0))


def roll(dice: Dice, spec: Roll, label: str) -> int:
    if not spec.count:
        return spec.bonus
    return sum(dice.roll(spec.count, spec.sides, label=label)) + spec.bonus
