"""Deaths outside a fight, kept in the records (issue #305).

The extractor reports a ``deaths`` list when the narration shows or confirms that a
character died outside a fight: each row has the character's ``id`` and a one-line
``cause``. Code checks the character is a saved, living non-player character, sets
``dead: true``, takes them out of the scene and fails the open jobs they gave (D-064).
Player characters die only through the ruleset.
"""

from __future__ import annotations

from collections.abc import Collection

from aigm.core import SCENE_TARGET, GameState
from aigm.pipeline.extraction import LAST_PLACE
from aigm.pipeline.jobs import OPEN, jobs
from aigm.ruleset import JSON, StateDelta

CAUSE_LIMIT = 15


def dead(state: GameState, eid: object) -> bool:
    """Whether ``eid`` is a character who has died: they no longer arrive, join, offer jobs
    or meet anyone (issue #318). Their body stays where it fell."""
    entity = state.entities.get(eid) if isinstance(eid, str) else None
    return entity is not None and entity.attrs.get("dead") is True


DEATHS_SCHEMA: JSON = {
    "type": "array",
    "description": "Characters the narration shows or confirms died this turn outside a fight.",
    "items": {
        "type": "object",
        "required": ["id", "cause"],
        "properties": {"id": {"type": "string"}, "cause": {"type": "string"}},
    },
}


def death_deltas(
    report: object, state: GameState, pcs: Collection[str]
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """Code's changes from the extractor's ``deaths``, and the rejected rows with why."""
    data = report if isinstance(report, dict) else {}
    rows = data.get("deaths", [])
    if not isinstance(rows, list):
        return [], [(rows, "deaths must be a list")]
    deltas: list[StateDelta] = []
    bad: list[tuple[object, str]] = []
    died: set[str] = set()
    for row in rows:
        info = row if isinstance(row, dict) else {}
        eid, cause = info.get("id"), info.get("cause")
        entity = state.entities.get(eid) if isinstance(eid, str) else None
        words = cause.split() if isinstance(cause, str) else []
        if entity is None or entity.kind != "character" or eid in pcs:
            bad.append((row, "a death needs a saved non-player character's ID"))
        elif entity.attrs.get("dead") is True or eid in died:
            bad.append((row, "they are already dead"))
        elif not words or len(words) > CAUSE_LIMIT:
            bad.append((row, f"cause must be one line of at most {CAUSE_LIMIT} words"))
        else:
            assert isinstance(eid, str)
            died.add(eid)
            here = state.scene.location if eid in state.scene.present else None
            deltas += died_deltas(state, eid, " ".join(words), here)
    return deltas, bad


def died_deltas(state: GameState, eid: str, cause: str, place: str | None) -> list[StateDelta]:
    """``eid`` dead: out of the scene, last seen at ``place``, their open jobs failed."""
    deltas = [StateDelta("set", eid, "dead", True)]
    if eid in state.scene.present:
        deltas.append(StateDelta("remove", SCENE_TARGET, "present", eid))
    if place:  # where they died, for the change record (#764)
        deltas.append(StateDelta("set", eid, LAST_PLACE, place))
    return deltas + failed_jobs(state, eid, f"The giver died: {cause}")


def failed_jobs(state: GameState, giver: str, reason: str) -> list[StateDelta]:
    """The open jobs of a ``giver`` who is no longer there to pay."""
    return [
        StateDelta("set", jid, key, value)
        for jid, job in jobs(state, OPEN).items()
        if job.get("giver") == giver
        for key, value in (("status", "failed"), ("reason", reason))
    ]
