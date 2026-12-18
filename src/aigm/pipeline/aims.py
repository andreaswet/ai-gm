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


def _purposes(before: GameState, after: GameState) -> dict[str, str]:
    """The foes in the scene this turn that the setting gave a purpose, and that purpose."""
    found = {}
    for eid in dict.fromkeys([*before.scene.present, *after.scene.present]):
        entity = after.entities.get(eid)
        purpose = entity.attrs.get(FOE_PURPOSE) if entity is not None else None
        if isinstance(purpose, str) and purpose:
            found[eid] = purpose
    return found


def foe_purposes_brief(
    before: GameState, after: GameState, guide: str, end: str, began: bool = False
) -> tuple[str, list[StateDelta]]:
    """For the narrator: what the setting's foes in the scene are there for (D-198), so
    they act toward it (``guide``), and, on the turn a fight with them ends, a line to
    close it on (``end``). ``began`` says a fight started this turn, which may also have
    ended in it.

    A fight's end settles the matter: the deltas take the purpose off those foes, so a
    beaten or yielded foe is not told to press on. The dead have no purpose either."""
    found = _purposes(before, after)
    over = bool(before.fight or began) and not after.fight
    if not over:
        found = {e: p for e, p in found.items() if not dead(after, e)}
    if not found:
        return "", []
    names = {e: entity_title(after.entities[e].attrs) or e for e in found}
    lines = list(dict.fromkeys(f"- {names[e]}: {p}" for e, p in found.items()))
    settled = [StateDelta("set", e, FOE_PURPOSE, None) for e in found] if over else []
    return "\n" + (end if over else guide) + "\n" + "\n".join(lines), settled
