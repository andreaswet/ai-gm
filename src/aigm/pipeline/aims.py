"""What the party is after now, in one line for the narrator, written by code (issue #756).

A game master keeps the players' goal in front of every obstacle. The line is taken from
state in this order: an open task where the party stands, the next open step of an
accepted job, the next waypoint of the mission path. Nothing is made up: with none of
these there is no line.
"""

from __future__ import annotations

from aigm.core import GameState, entity_title
from aigm.pipeline.deaths import dead
from aigm.pipeline.jobs import jobs
from aigm.pipeline.tasks import open_tasks
from aigm.ruleset import FOE_PURPOSE, StateDelta

HEAD = "What the party is after now"


def aim_brief(state: GameState, path_text: str = "") -> str:
    """The narrator's line on the party's aim, or nothing. ``path_text`` is the mission
    path's own brief, used when no task or job gives an aim."""
    if state.fight:
        return ""
    aims = [str(t["name"]) for _, t in open_tasks(state) if t.get("name")][:1]
    for job in jobs(state, ("accepted",)).values():
        step = next((s for s in job.get("steps") or [] if not s.get("done")), None)
        aims.append(f"{job['goal']}" + (f" (next: {step['text']})" if step else ""))
        break
    if not aims and path_text.strip():
        aims.append(path_text.strip().splitlines()[0])
    if not aims:
        return ""
    return f"\n{HEAD}: {'; '.join(aims)}. Keep it in sight: what stands in its way matters most."


def _names(record: object, eid: str) -> bool:
    """Whether a ruleset's fight record names ``eid`` anywhere. Its shape is the ruleset's
    own (D-035), so every key and string in it is looked at."""
    if isinstance(record, dict):
        return eid in record or any(_names(v, eid) for v in record.values())
    if isinstance(record, list):
        return any(_names(v, eid) for v in record)
    return record == eid


def _done(before: GameState, after: GameState, eid: str) -> bool:
    """Whether ``eid``'s fight ended this turn, as far as code can see: it died, it left
    the scene while the party stayed, or a fight record that named it is gone."""
    if dead(after, eid) and not dead(before, eid):
        return True
    stayed = before.scene.location == after.scene.location
    if stayed and eid in before.scene.present and eid not in after.scene.present:
        return True
    return bool(before.fight) and not after.fight and _names(before.fight, eid)


def foe_purposes_brief(
    before: GameState, after: GameState, guide: str, end: str
) -> tuple[str, list[StateDelta]]:
    """For the narrator: what the setting's foes in the scene are there for (D-198), so
    they act toward it (``guide``), and, for each foe whose fight ended this turn, a line
    to close it on (``end``).

    The end of its fight settles the matter for that foe: the deltas take its purpose
    off, so a beaten or yielded foe is not told to press on. A foe that took no part
    keeps its purpose."""
    here, over = [], []
    for eid in dict.fromkeys([*before.scene.present, *after.scene.present]):
        entity = after.entities.get(eid)
        purpose = entity.attrs.get(FOE_PURPOSE) if entity is not None else None
        if entity is None or not isinstance(purpose, str) or not purpose:
            continue
        line = f"- {entity_title(entity.attrs) or eid}: {purpose}"
        if _done(before, after, eid):
            over.append((eid, line))
        elif eid in after.scene.present and not dead(after, eid):
            here.append(line)
    text = ""
    if over:
        text += "\n" + end + "\n" + "\n".join(dict.fromkeys(line for _, line in over))
    if here:
        text += "\n" + guide + "\n" + "\n".join(dict.fromkeys(here))
    return text, [StateDelta("set", eid, FOE_PURPOSE, None) for eid, _ in over]
