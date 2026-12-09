"""Overused names made rarer (issue #232).

Models reach for the same few names. When the extractor names a new person with a name the
setting pack lists, code swaps it for one of the pack's replacements most of the time and
keeps it about one time in four, using the turn's seeded dice (golden rule 3). The swap is
made in the narration too, so the player reads the name that is saved. People already known
are never renamed.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from aigm.core import GameState
from aigm.dice import BACKGROUND, Dice

KEEP_ONE_IN = 4
"""A listed name is kept when a d4 rolls 1."""


def _new_name(proposal: object, state: GameState) -> str | None:
    """The name a proposal gives a new person, or an unnamed known one, if any."""
    if not isinstance(proposal, dict) or proposal.get("op") != "create":
        return None
    target, path, value = proposal.get("target"), proposal.get("path"), proposal.get("value")
    entity = state.entities.get(target) if isinstance(target, str) else None
    if path == "" and entity is None and isinstance(value, dict):
        name = value.get("name") if value.get("kind") == "character" else None
    elif path == "name" and entity is not None and entity.kind == "character":
        name = value if "name" not in entity.attrs else None
    else:
        return None
    return name if isinstance(name, str) and name.strip() else None


def rarer_names(
    proposals: list,
    narration: str,
    state: GameState,
    names: Mapping[str, tuple[str, ...]],
    dice: Dice,
) -> str:
    """Swap listed first names in new people's proposals (in place) and in the narration;
    returns the narration."""
    if not names:
        return narration
    taken = {
        word
        for entity in state.entities.values()
        for word in str(entity.attrs.get("name", "")).split()
    }
    for proposal in proposals:
        name = _new_name(proposal, state)
        first = name.split()[0] if name else None
        if first not in names or first in taken:
            continue
        choices = [n for n in names[first] if n not in taken]
        (keep,) = dice.roll(1, KEEP_ONE_IN, f"{BACKGROUND}keep the name {first}")
        if keep == 1 or not choices:
            taken.add(first)
            continue
        (index,) = dice.roll(1, len(choices), f"{BACKGROUND}instead of {first}")
        new = choices[index - 1]
        renamed = re.sub(rf"\b{re.escape(first)}\b", new, name)
        if proposal.get("path") == "name":
            proposal["value"] = renamed
        else:
            proposal["value"] = {**proposal["value"], "name": renamed}
        narration = re.sub(rf"\b{re.escape(first)}\b", new, narration)
        taken.add(new)
    return narration
