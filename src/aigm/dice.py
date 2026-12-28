"""Seeded, logged dice. The only source of randomness in game logic."""

from __future__ import annotations

import random
from collections.abc import Collection
from dataclasses import dataclass, field, replace

BACKGROUND = "background: "
"""Label prefix for rolls the player never sees, such as a new person's personality: they
are logged for replay but left out of the dice panel."""


@dataclass(frozen=True)
class Roll:
    label: str
    sides: int
    results: tuple[int, ...]


@dataclass(frozen=True)
class Throw:
    """A hero's roll that their player throws (D-412). ``at`` is how many dice the turn had
    rolled before it: a dry run of the same roll is the same throw."""

    at: int
    hero: str
    label: str
    count: int
    sides: int
    results: tuple[int, ...] | None = None
    """The numbers, once drawn."""


class TurnStop(BaseException):
    """The turn can't go on now. Not an ``Exception``: the turn drops a ruleset's failed
    rolls and plays on, and must not do that here."""


class ThrowNeeded(TurnStop):
    """A player must throw before the turn goes on. ``rolls`` are the turn's rolls so far."""

    def __init__(self, throw: Throw, rolls: list[Roll]) -> None:
        super().__init__(throw.label)
        self.throw, self.rolls = throw, rolls


class TurnChanged(TurnStop):
    """A stopped turn played differently when it was run again: the rules or the setting
    changed while it waited."""


class Throws:
    """The throws of one turn. A turn is run again from its start after each one, so ``made``
    holds what was thrown already; the newest has no numbers until this run draws them."""

    def __init__(self, heroes: Collection[str], made: Collection[Throw] = ()) -> None:
        self.heroes = frozenset(heroes)
        self.made = list(made)
        self._met: set[int] = set()

    def __deepcopy__(self, memo: object) -> Throws:
        return self  # a dry run on copied dice makes the same throws

    def find(self, throw: Throw, rolls: list[Roll]) -> int:
        """Where ``throw`` is among those made. Stops the turn if it isn't."""
        for i, made in enumerate(self.made):
            if replace(made, results=None) == throw:
                return i
        raise ThrowNeeded(throw, list(rolls))

    def landed(self, i: int, results: tuple[int, ...]) -> None:
        """The numbers drawn for a throw; those the player has seen must not change."""
        if self.made[i].results not in (None, results):
            raise TurnChanged
        self.made[i] = replace(self.made[i], results=results)
        self._met.add(i)

    def check(self) -> None:
        """Every throw already made must have been used again."""
        if len(self._met) != len(self.made):
            raise TurnChanged


@dataclass
class Dice:
    seed: int
    log: list[Roll] = field(default_factory=list)
    throws: Throws | None = None
    """Set when the players throw for their heroes; ``None`` rolls everything at once."""

    def __post_init__(self) -> None:
        self._rng = random.Random(self.seed)
        self._drawn = 0

    def roll(
        self, count: int, sides: int, label: str = "", by: str | None = None
    ) -> tuple[int, ...]:
        """Roll dice. ``by`` is the entity that rolls, when it is a character's own roll: if
        it is a player's hero, the turn stops here until they have thrown."""
        if count < 0 or sides < 1:
            raise ValueError(f"invalid roll {count}d{sides}")
        thrown = None
        if self.throws is not None and by is not None and by in self.throws.heroes and count:
            thrown = self.throws.find(Throw(self._drawn, by, label, count, sides), self.log)
        results = tuple(self._rng.randint(1, sides) for _ in range(count))
        self._drawn += count
        if thrown is not None and self.throws is not None:
            self.throws.landed(thrown, results)
        self.log.append(Roll(label=label, sides=sides, results=results))
        return results
