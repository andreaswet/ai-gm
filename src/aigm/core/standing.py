"""How a person or a nation stands with the player, as the rules may read it (D-219, D-256).

The pipeline keeps a person's score (``aigm.pipeline.relations``, D-032, D-067); a ruleset
reads it here, so it never imports the pipeline (golden rule 2). A nation is a group in the
world (D-080) that the setting pack gives ports; the rules move its standing too.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

JSON = dict[str, Any]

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


LOW, HIGH = -100, 100
STEPS = (
    ("Hostile", -70),
    ("Unfriendly", DISLIKES),
    ("Wary", NEUTRAL - 1),
    ("Neutral", 19),
    ("Warm", LIKES - 1),
    ("Friendly", 69),
    ("Close", HIGH),
)
"""Each step and the highest score in it (the first takes everything up to -70)."""


def step(score: int) -> str:
    """The step a score falls in."""
    return next(name for name, top in STEPS if score <= top)


STANDING = "standing"
"""A group's standing with the player, kept by code: ``score``, as for a person (D-080)."""
PORTS = "ports"
"""The places a nation holds, by ID, from the setting pack. Only a nation has it (D-256)."""
RIVALS = "rivals"
"""The IDs of the nations that are glad when this one is hurt."""
ADJECTIVE = "adjective"
"""A nation's word before a ship's type, as in "a Northern cog"."""
FLAG = "nation_flag"
"""On a ship's place: the ID of the nation whose flag it flies, kept by code."""


def group_score(attrs: JSON) -> int:
    """A group's standing score; 0 before anything moved it."""
    held = attrs.get(STANDING)
    score = held.get("score") if isinstance(held, dict) else None
    return score if type(score) is int else 0


def moved(attrs: JSON, points: int, key: str = STANDING) -> JSON:
    """A group's whole ``standing``, or a person's ``relationship``, after ``points``. What it
    lost can be won back (D-067)."""
    held = attrs.get(key)
    after = {**held} if isinstance(held, dict) else {}
    score = after["score"] if type(after.get("score")) is int else 0
    after["score"] = max(LOW, min(HIGH, score + points))
    if after["score"] < score:
        after["lost"] = after.get("lost", 0) + score - after["score"]
    return after


def nations(entities: Mapping[str, JSON]) -> dict[str, JSON]:
    """The setting's nations, by ID, from the state's JSON or any map of attributes."""
    return {eid: e for eid, e in sorted(entities.items()) if isinstance(e.get(PORTS), list)}


def holder(entities: Mapping[str, JSON], place: object) -> str | None:
    """The nation that holds ``place``, or the nearest place around it that one holds."""
    held = {pid: nid for nid, nation in nations(entities).items() for pid in nation[PORTS]}
    seen: set[str] = set()
    while isinstance(place, str) and place in entities and place not in seen:
        if place in held:
            return held[place]
        seen.add(place)
        place = entities[place].get("inside")
    return None


def friendly(nation: JSON) -> bool:
    return group_score(nation) >= LIKES


HEROES = "player"
"""The player's party, where a nation keeps something on it by ID, as it does on a captain."""
WANTED = "prices_on_heads"
"""On a nation, code only: what it pays for whose head, by ID: ``silver``, and for a captain
``why``, the ``day``, when it was ``shown`` to the party and whether they are ``taken`` (D-376)."""
LETTERS = "letters_of_marque"
"""On a nation, code only: who holds its letter of marque, by ID: ``against`` which nation,
``until`` which day and, for the party, the silver ``owed`` and whether it is ``over``."""
WARS = "at_war"
"""On a nation, code only: the nations it is at war with, by ID: ``since`` which day, ``why``."""


def kept(nation: JSON, key: str) -> dict[str, JSON]:
    """A nation's prices, letters or wars, by ID."""
    held = nation.get(key)
    return held if isinstance(held, dict) else {}


def price(nation: JSON, who: str = HEROES) -> int:
    """The silver a nation pays for ``who``'s head; 0 when it wants nothing of them."""
    return kept(nation, WANTED).get(who, {}).get("silver", 0)
