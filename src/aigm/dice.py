"""Seeded, logged dice. The only source of randomness in game logic."""

from __future__ import annotations

import random
from dataclasses import dataclass, field

BACKGROUND = "background: "
"""Label prefix for rolls the player never sees, such as a new person's personality: they
are logged for replay but left out of the dice panel."""


@dataclass(frozen=True)
class Roll:
    label: str
    sides: int
    results: tuple[int, ...]


@dataclass
class Dice:
    seed: int
    log: list[Roll] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._rng = random.Random(self.seed)

    def roll(self, count: int, sides: int, label: str = "") -> tuple[int, ...]:
        if count < 0 or sides < 1:
            raise ValueError(f"invalid roll {count}d{sides}")
        results = tuple(self._rng.randint(1, sides) for _ in range(count))
        self.log.append(Roll(label=label, sides=sides, results=results))
        return results
