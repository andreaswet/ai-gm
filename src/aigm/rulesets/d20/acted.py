"""What a character's own action did on a fight board, act by act (D-254).

A push, a critical pick or a shove may still change the action after it was first resolved,
so its acts are read from the finished resolution: its changes in order, with its attacks put
where each one lands. The foes' part of a round writes its own down as it goes.
"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from aigm.core import acts
from aigm.core.delta import FIGHT_TARGET
from aigm.ruleset import JSON, Action, Resolution
from aigm.rulesets.d20 import fight as fights
from aigm.rulesets.d20 import maneuvers

if TYPE_CHECKING:
    from collections.abc import Iterator

MORE = "more_blows"
"""Where a resolution made of several attacks keeps the others, as rows of a ``Blow``."""

Blow = tuple[str, str, bool, int, str]
"""Who attacks whom, whether it hits, the damage and how."""


def with_acts(action: Action, state: JSON, result: Resolution) -> Resolution:
    """``result`` with the acts of the action it resolves; ``state`` is from before it."""
    found = _acts(action, state, result)
    if not found and acts.OWN not in result.details:
        return result
    return replace(result, details={**result.details, acts.OWN: found})


def _acts(action: Action, state: JSON, result: Resolution) -> list[JSON]:
    from aigm.rulesets.d20 import _applied  # the package itself imports this module

    def look() -> acts.Look | None:
        return fights.look_at(state.get("fight"), state["entities"].__getitem__)

    if (began := look()) is None:
        return []
    watch = acts.Watch(fights.WAYS, began)
    for blow in _free(action, result.details):  # struck at as they broke away, before the walk
        watch.attack(*blow)
    waiting = blows(action, result.details)
    struck = False  # whether any of them has been told
    # The deltas of the foes who went first come before the action's own.
    for delta in result.deltas[result.details.get("pre_deltas", 0) :]:
        if delta.path == "hp" and [delta.target, True] in [b[1:3] for b in waiting]:
            if struck:  # whoever the last blow felled lies there before the next one
                watch.see(look())
            landed = False
            while not landed:
                blow = waiting.pop(0)
                watch.attack(*blow)
                landed = blow[1:3] == [delta.target, True]
            struck = True
        state = _applied(state, [delta])
        if delta.target == FIGHT_TARGET:
            if waiting and not struck and not watch.only_moved(look(), action.actor):
                watch.attack(*waiting.pop(0))  # a blow that did something else than harm
                struck = True
            watch.see(look())
    if struck:
        watch.see(look())
    for blow in waiting:
        watch.attack(*blow)
    watch.see(look())
    return watch.acts


def _free(action: Action, details: JSON) -> Iterator[Blow]:
    for row in details.get("free") or ():
        if "attacker" in row:
            yield row["attacker"], action.actor, row["hit"], row["damage"], "strike"


def blows(action: Action, details: JSON) -> list[list]:
    """Every attack an action's details tell of, in order."""
    return [*map(list, _own(action, details)), *details.get(MORE, ())]


def _own(action: Action, details: JSON) -> Iterator[Blow]:
    foe, attack = details.get("foe"), details.get("attack")
    how = "shot" if "ranged" in details else "strike"
    if isinstance(foe, str) and attack:
        yield action.actor, foe, attack["hit"], attack["damage"], how
        if (back := (details.get("reaction") or {}).get("counter")) is not None:
            yield foe, action.actor, True, back, "strike"  # a parry that strikes back
        if blow := details.get("mishap_blow"):
            yield blow["attacker"], action.actor, blow["hit"], blow["damage"], "strike"
    elif (move := details.get("maneuver")) in maneuvers.MANEUVERS:
        yield details["maneuver_actor"], foe, bool(details.get(move)), 0, move
