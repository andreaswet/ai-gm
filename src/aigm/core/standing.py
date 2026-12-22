"""How a person stands with the player, as the rules may read it (D-219).

The pipeline keeps the score (``aigm.pipeline.relations``, D-032, D-067); a ruleset only
reads it here, so it never imports the pipeline (golden rule 2).
"""

from __future__ import annotations

from typing import Any

RELATIONSHIP = "relationship"
"""A character's relationship with the player, kept by code: ``score``, recent ``lost``
points, the ``last_help`` kind and whether a ``defining`` act was made."""
NEUTRAL = -19
"""The lowest Neutral score: below it a person won't join the party or offer a job."""
DISLIKES = -40
"""The highest Unfriendly score: at or below it, social rolls with them are harder."""
LIKES = 40
"""The lowest Friendly score: at or above it, social rolls with them are easier."""


def standing(attrs: dict[str, Any]) -> int | None:
    """A person's relationship score with the player, or ``None`` before they have one."""
    value = attrs.get(RELATIONSHIP)
    score = value.get("score") if isinstance(value, dict) else None
    return score if type(score) is int else None


COLD = "they don't think well enough of the party to do that"
"""Why someone below Neutral won't join or give a job."""


def cold(attrs: dict[str, Any]) -> bool:
    """Whether someone thinks too little of the party to join it or give it a job. A person
    with no score yet counts as Neutral."""
    score = standing(attrs)
    return score is not None and score < NEUTRAL
