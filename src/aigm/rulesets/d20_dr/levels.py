"""Getting better at a milestone the GM names (D-122, issue #487).

``[levels]`` in the pack:

- ``milestones``: the moments that may bring a level up, such as taking a prize.
- ``hp``: dice added to max HP (current HP waits for rest).
- ``sure_up_to``: an ability at or below this rises unless the d6 shows 1; above it, the
  d6 must reach the ability to rise, or it falls.
- ``find``: a table rolled for what the party finds (optional).

Each class's ``level_features`` tables give a new feature; a feature already taken as
often as its ``most`` allows is rolled again. The rolls are in :mod:`.growth`.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from aigm.rulesets.d20_dr.creation import Table
from aigm.rulesets.d20_dr.rolls import Roll, roll_of


@dataclass(frozen=True)
class Levels:
    milestones: tuple[str, ...]
    hp: Roll
    sure_up_to: int = 1
    find: str = ""


def read(data: Mapping[str, Any], tables: Mapping[str, Table]) -> Levels | None:
    raw = data.get("levels")
    if raw is None:
        return None
    milestones = raw.get("milestones") if isinstance(raw, dict) else None
    if (
        not isinstance(milestones, list)
        or not milestones
        or not all(isinstance(m, str) and m.strip() for m in milestones)
    ):
        raise ValueError("levels.milestones must be a list of words")
    sure = raw.get("sure_up_to", 1)
    find = str(raw.get("find", ""))
    if type(sure) is not int or (find and find not in tables):
        raise ValueError("levels: sure_up_to is a whole number; find names a table")
    return Levels(tuple(milestones), roll_of(raw.get("hp", "d6"), "levels.hp"), sure, find)
