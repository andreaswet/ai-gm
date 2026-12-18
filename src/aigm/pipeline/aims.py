"""What the party is after now, in one line for the narrator, written by code (issue #756).

A game master keeps the players' goal in front of every obstacle. The line is taken from
state in this order: an open task where the party stands, the next open step of an
accepted job, the next waypoint of the mission path. Nothing is made up: with none of
these there is no line.
"""

from __future__ import annotations

from aigm.core import GameState, entity_title
from aigm.pipeline.jobs import jobs
from aigm.pipeline.tasks import open_tasks
from aigm.ruleset import FOE_PURPOSE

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


def foe_purposes_brief(
    before: GameState, after: GameState, guide: str, end: str, began: bool = False
) -> str:
    """For the narrator: what the setting's foes in the scene are there for (D-198), so
    they act toward it (``guide``), and, on the turn a fight with them ends, a line to
    close it on (``end``). ``began`` says a fight started this turn, which may also have
    ended in it."""
    lines = []
    for eid in dict.fromkeys([*before.scene.present, *after.scene.present]):
        entity = after.entities.get(eid)
        purpose = entity.attrs.get(FOE_PURPOSE) if entity is not None else None
        if isinstance(purpose, str) and purpose:
            lines.append(f"- {entity_title(entity.attrs) or eid}: {purpose}")
    if not lines:
        return ""
    lines = list(dict.fromkeys(lines))
    head = end if (before.fight or began) and not after.fight else guide
    return "\n" + head + "\n" + "\n".join(lines)
