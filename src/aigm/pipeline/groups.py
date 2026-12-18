"""Groups with a goal on the calendar and a standing that code moves (D-195, issue #766).

Builds on D-080's groups in the world (a ``faction`` with a ``goal``, ``members`` and a
``standing`` score on D-067's steps):

- **A goal clock.** A group may hold a ``goal_day`` on the game clock. When the day comes,
  code counts the goal reached: it moves to the group's ``past_goals`` and the group waits
  for a new goal, which the prep step writes.
- **Deeds code already knows.** A member who dies while the party fights in their scene,
  and a job finished for a member, move the group's standing as an act on its people, on
  turns the extractor's own acts left the group alone.
- **Standing from -3 to +3** is D-067's step as a number, for the prep step: war at -3,
  allies at +3. A hostile group may grow the next threat.

The prep step may also add a group, with a goal and its day. No setting content in code.
"""

from __future__ import annotations

from collections.abc import Collection

from aigm.core import GameState, entity_title
from aigm.pipeline.extraction import FACTION, PAST_GOALS, STANDING, world_faction
from aigm.pipeline.relations import STEPS, price, step
from aigm.ruleset import JSON, StateDelta

GOAL_DAY = "goal_day"
LEVELS = {name: n - 3 for n, (name, _) in enumerate(STEPS)}
"""A step as a number: Hostile -3 (war) up to Close +3 (allies)."""
KILLED = ("real harm", "their people")
HELPED = ("real help", "their people")
"""The act a member's death in a fight with the party, and a job finished for a member,
count as toward their group."""


def score(group: JSON) -> int:
    standing = group.get(STANDING)
    value = standing.get("score", 0) if isinstance(standing, dict) else 0
    return value if type(value) is int else 0


def level(group: JSON) -> int:
    """The group's standing from -3 (war) to +3 (allies)."""
    return LEVELS[step(score(group))]


def groups(state: GameState) -> dict[str, JSON]:
    return {eid: e.attrs for eid, e in sorted(state.entities.items()) if world_faction(e)}


def goal_upkeep(state: GameState, day: int) -> list[StateDelta]:
    """Groups whose goal day has come: the goal is reached and goes to ``past_goals``."""
    deltas = []
    for gid, group in groups(state).items():
        when = group.get(GOAL_DAY)
        if type(when) is not int or when > day:
            continue
        past = group.get(PAST_GOALS) if isinstance(group.get(PAST_GOALS), list) else []
        row = {"goal": group.get("goal") or "", "turn": state.turn, "reached": True}
        deltas += [
            StateDelta("set", gid, PAST_GOALS, [*past, row]),
            StateDelta("set", gid, "goal", ""),
            StateDelta("remove", gid, GOAL_DAY, None),
        ]
    return deltas


def stale_days(before: GameState, after: GameState) -> list[StateDelta]:
    """A goal the story changed this turn drops the old goal's day, so the calendar never
    counts a goal it wasn't set for as reached."""
    deltas = []
    for gid, group in groups(after).items():
        old = before.entities.get(gid)
        if old is None or GOAL_DAY not in group:
            continue
        if (
            old.attrs.get("goal") != group.get("goal")
            and old.attrs.get(GOAL_DAY) == group[GOAL_DAY]
        ):
            deltas.append(StateDelta("remove", gid, GOAL_DAY, None))
    return deltas


def deed_deltas(before: GameState, after: GameState, attacked: bool = False) -> list[StateDelta]:
    """Standing moved by what code already keeps: members killed in a fight with the party,
    jobs finished for members. A group whose standing changed this turn is left alone, and
    a group moves once a turn, by its first deed (D-080)."""
    deltas = []
    fought = attacked or bool(before.fight or after.fight)  # a fight begun and won this turn
    for gid, group in groups(after).items():
        old = before.entities.get(gid)
        if old is None or old.attrs.get(STANDING) != group.get(STANDING):
            continue
        members = old.attrs.get("members")
        members = [m for m in members if isinstance(m, str)] if isinstance(members, list) else []
        acts = []
        for eid in members:
            was, now = before.entities.get(eid), after.entities.get(eid)
            if was is None or now is None or was.attrs.get("dead") is True:
                continue
            if fought and now.attrs.get("dead") is True and eid in before.scene.present:
                acts.append(KILLED)
        for jid, job in after.entities.items():
            prior = before.entities.get(jid)
            if (
                job.kind == "job"
                and job.attrs.get("status") == "done"
                and job.attrs.get("giver") in members
                and (prior is None or prior.attrs.get("status") != "done")
            ):
                acts.append(HELPED)
        if not acts:
            continue
        rel: JSON = {"score": score(group), **(group.get(STANDING) or {})}
        _, rel = price(rel, *acts[0])  # once a turn, by its first act, as in D-080
        if rel != group.get(STANDING):
            deltas.append(StateDelta("set", gid, STANDING, rel))
    return deltas


def groups_text(state: GameState) -> str:
    """Each group for the prep step: standing, goal and its day, and members."""
    lines = []
    for gid, group in groups(state).items():
        members = group.get("members") if isinstance(group.get("members"), list) else []
        names = ", ".join(
            entity_title(state.entities[m].attrs) or m for m in members if m in state.entities
        )
        n = level(group)
        line = f"- {gid}: {group.get('name', gid)}, standing {n:+d} ({step(score(group))})"
        goal = group.get("goal")
        line += f"; wants: {goal}" if goal else "; needs a new goal"
        if type(group.get(GOAL_DAY)) is int:
            line += f" by day {group[GOAL_DAY]}"
        lines.append(line + (f"; members: {names}" if names else ""))
    return "\n".join(lines)


def new_group(gid: str, name: str, goal: str, day: int, members: Collection[str]) -> JSON:
    """A group the prep step adds, at Neutral standing (D-080)."""
    return {
        "kind": FACTION,
        "name": name,
        "goal": goal,
        GOAL_DAY: day,
        "members": list(members),
        STANDING: {"score": 0},
    }
