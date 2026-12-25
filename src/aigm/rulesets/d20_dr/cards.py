"""A deck of playing cards, for the skills that draw from one (D-365). A card is a logged
roll of 54: four suits of thirteen, the ace high, and two jokers."""

from __future__ import annotations

from dataclasses import dataclass

from aigm.dice import Dice
from aigm.ruleset import JSON

SUITS = ("spades", "clubs", "hearts", "diamonds")
FACES = {11: "jack", 12: "queen", 13: "king", 14: "ace"}
DRAWN = "feature_cards"
"""The sheet key for what the cards gave each skill that was taken again."""


@dataclass(frozen=True)
class Card:
    rank: int
    """2 to 14, or 0 for a joker."""
    suit: str = ""

    @property
    def black(self) -> bool:
        """A joker counts as both colours."""
        return self.suit not in SUITS[2:]

    @property
    def red(self) -> bool:
        return self.suit not in SUITS[:2]

    def __str__(self) -> str:
        return f"the {FACES.get(self.rank, self.rank)} of {self.suit}" if self.rank else "a joker"


def draw(dice: Dice, who: str) -> Card:
    (n,) = dice.roll(1, 54, label=f"{who} card")
    return Card((n - 1) % 13 + 2, SUITS[(n - 1) // 13]) if n <= 52 else Card(0)


def drawn(char: JSON, feature: str) -> tuple[int, int]:
    """How many black and how many red cards a skill has had."""
    row = (char.get(DRAWN) or {}).get(feature) or {}
    return row.get("black", 0), row.get("red", 0)


def add(char: JSON, feature: str, card: Card) -> JSON:
    """The sheet's entry once ``card`` has been drawn for a skill."""
    black, red = drawn(char, feature)
    row = {"black": black + card.black, "red": red + card.red}
    return {**(char.get(DRAWN) or {}), feature: row}
