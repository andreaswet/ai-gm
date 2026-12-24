"""What the Inventory page shows of each hero (D-250)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field

from aigm.ruleset import GearPage


@dataclass(frozen=True)
class HeroGear:
    """One hero's page: what they wear and carry, and the line of the story in which each
    thing was gained, with its turn."""

    id: str
    name: str
    page: GearPage
    stories: Mapping[str, tuple[str, int]] = field(default_factory=dict)
    coins: Mapping[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class InventoryView:
    heroes: tuple[HeroGear, ...]
    blocked: str = ""
    """Why nothing can be moved now, such as a waiting roll."""
    fighting: bool = False
    """A move plays the hero's action, and a turn."""
    undo: int = 0
    """How many records the latest turn has after it, when the last is a thing moved."""
    last: str = ""
    """What that last move did, in a line."""


def sentence_with(narration: str, item: str) -> str:
    """The first sentence of a turn's story that names the item in full, or nothing."""
    named = re.compile(rf"(?<!\w){re.escape(item)}(?!\w)", re.IGNORECASE)
    for sentence in re.split(r"(?<=[.!?])[\"”’*_]*\s+", " ".join(narration.split())):
        if named.search(sentence):
            return sentence.strip("*_ ")
    return ""
