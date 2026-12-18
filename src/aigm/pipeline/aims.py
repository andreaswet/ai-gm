"""What the party is after now, in one line for the narrator, written by code (issue #756).

A game master keeps the players' goal in front of every obstacle. The line is taken from
state in this order: an open task where the party stands, the next open step of an
accepted job, the next waypoint of the mission path. Nothing is made up: with none of
these there is no line.
"""

from __future__ import annotations

from aigm.core import GameState
from aigm.pipeline.jobs import jobs
from aigm.pipeline.tasks import open_tasks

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
