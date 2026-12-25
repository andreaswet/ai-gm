"""The campaign's record of what changed, kept by code (D-195, issue #764).

A long campaign can't hand the prep step or the narrator thousands of old turns. Code keeps
short dated lines instead, per place and per threat, on the campaign record under
``changes``: who died, what was cleared, which plan move happened, which plan ended. Each
line comes from a change code already applied this turn, found by comparing the state
before and after the turn; no model call writes them. A place or threat keeps at most
``KEPT`` lines: older ones fold into a count at the front.

The prep step reads every list; the narrator gets a place's latest lines when the party
comes back to it, as plain facts (D-194).
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

from aigm.core import CAMPAIGN_TARGET, GameState, entity_title
from aigm.pipeline.barriers import BARRIERS
from aigm.pipeline.extraction import LAST_PLACE, PAST_GOALS
from aigm.pipeline.groups import groups
from aigm.pipeline.plan import Plan, ended, finished, settled_moves
from aigm.pipeline.tasks import TASKS
from aigm.ruleset import StateDelta

CHANGES = "changes"
TOLD = "changes_told"
"""How many of a place's lines the narrator was told of, by place: a count, so two alike
lines stay two events."""
KEPT = 8
"""Lines a place or threat keeps; the oldest fold into a count first."""
SHOWN = 4
"""A place's latest lines the narrator sees on a return."""
FOLDED = re.compile(r"\((\d+) earlier changes?\)")


def changes(state: GameState) -> dict[str, list[str]]:
    record = (state.campaign or {}).get(CHANGES)
    if not isinstance(record, dict):
        return {}
    return {k: list(v) for k, v in record.items() if isinstance(v, list)}


def _title(state: GameState, eid: str) -> str:
    entity = state.entities.get(eid)
    return (entity_title(entity.attrs) if entity else None) or eid


def _fold(lines: list[str]) -> list[str]:
    """``lines`` cut to ``KEPT``: the oldest are counted in a first line."""
    if len(lines) <= KEPT:
        return lines
    earlier = 0
    if (match := FOLDED.fullmatch(lines[0])) is not None:
        earlier, lines = int(match.group(1)), lines[1:]
    cut = len(lines) - (KEPT - 1)
    total = earlier + cut
    return [f"({total} earlier change{'s' if total > 1 else ''})", *lines[cut:]]


def _cleared(
    before: GameState, after: GameState, built: Mapping[str, tuple[str, str]]
) -> list[tuple[str, str]]:
    """Tasks and things in the way at a place that were open and are done (cleared) or
    failed now, and the rows of a game's own ``built`` (:attr:`aigm.pipeline.world.World.built`)."""
    cleared = {TASKS: ("name", "cleared"), BARRIERS: ("what", "cleared"), **built}
    rows = []
    for pid, place in sorted(after.entities.items()):
        old = before.entities.get(pid)
        if place.kind != "place" or old is None:
            continue
        for key, (label, done) in cleared.items():
            was = {
                r.get("id"): r.get("status", "open")
                for r in old.attrs.get(key) or []
                if isinstance(r, dict)
            }
            for row in place.attrs.get(key) or []:
                if (
                    isinstance(row, dict)
                    and row.get("status", "open") != "open"
                    and was.get(row.get("id")) == "open"
                ):
                    word = "failed" if row.get("status") == "failed" else done
                    rows.append((pid, f"{word}: {row.get(label) or row.get('id')}"))
    return rows


def _deaths(before: GameState, after: GameState) -> list[tuple[str, str]]:
    rows = []
    for eid, entity in sorted(after.entities.items()):
        old = before.entities.get(eid)
        was = old.attrs if old is not None else {}  # someone made and killed this turn too
        if entity.attrs.get("dead") is not True or was.get("dead") is True:
            continue
        # Where they were last seen if that changed this turn (an arrival who died, or
        # someone killed where the party moved to), else the scene they started in, else
        # their home.
        last, home = entity.attrs.get(LAST_PLACE), entity.attrs.get("home")
        where = last if isinstance(last, str) and last != was.get(LAST_PLACE) else None
        if where is None and eid in before.scene.present:
            where = before.scene.location
        where = where or (home if isinstance(home, str) else None)
        if where in after.entities:
            rows.append((where, f"{_title(after, eid)} died"))
    return rows


def change_deltas(
    before: GameState,
    after: GameState,
    plans: Sequence[Plan],
    day: int,
    built: Mapping[str, tuple[str, str]] = {},
) -> list[StateDelta]:
    """The turn's new lines, each dated ``day``: deaths and clearings at their place, plan
    moves that are over under their place and plan, and plans that ended under the plan."""
    rows = _deaths(before, after) + _cleared(before, after, built)
    new_moves = settled_moves(after) - settled_moves(before)
    for plan in plans:
        for move in plan.moves:
            if move.id in new_moves:
                rows.append((move.place, move.trace))
                rows.append((plan.id, f"at {_title(after, move.place)}: {move.what}"))
    for gid, group in groups(after).items():  # a group's goal reached on its day (#766)
        old = before.entities.get(gid)
        past, was = group.get(PAST_GOALS), old.attrs.get(PAST_GOALS) if old else None
        added = past[len(was) if isinstance(was, list) else 0 :] if isinstance(past, list) else []
        for row in added:  # every goal filed this turn, not only the last
            if isinstance(row, dict) and row.get("reached"):
                rows.append((gid, f"reached its goal: {row.get('goal')}"))
    was_ended = ended(before)
    for pid, how in ended(after).items():
        if pid not in was_ended:
            rows.append((pid, f"ended: {how}"))
    if not rows:
        return []
    record, told = changes(after), _told(after)
    here = after.scene.location
    caught_up = told.get(here or "", 0) >= _total(record.get(here or "", []))
    for key, text in rows:
        record[key] = _fold([*record.get(key, []), f"Day {day}: {text}"])
    if here and caught_up and any(key == here for key, _ in rows):
        # The party was there and had heard all before: nothing new to tell on a return.
        # Lines it never heard stay unread.
        told[here] = _total(record[here])
    value = {**(after.campaign or {}), CHANGES: record}
    if told:
        value[TOLD] = told
    return [StateDelta("set", CAMPAIGN_TARGET, "", value)]


def return_brief(state: GameState, guide: str) -> tuple[str, list[StateDelta]]:
    """Narrator context: the lines added at the party's place since it was last told of
    them, after ``guide``, and the record of what it was told. Lines written while the party
    was there count as told."""
    here = state.scene.location
    lines = changes(state).get(here or "", [])
    told = _told(state)
    unread = _total(lines) - told.get(here or "", 0)
    if not here or unread <= 0:
        return "", []
    real = [line for line in lines if not FOLDED.fullmatch(line)]
    new = real[-min(unread, SHOWN) :]
    told[here] = _total(lines)
    delta = StateDelta("set", CAMPAIGN_TARGET, "", {**(state.campaign or {}), TOLD: told})
    return f"\n{guide}\n" + "\n".join(f"- {line}" for line in new), [delta]


def _total(lines: Sequence[str]) -> int:
    """How many lines were ever written to a list: those folded away and those kept."""
    folded = FOLDED.fullmatch(lines[0]) if lines else None
    return (int(folded.group(1)) if folded else 0) + len(lines) - (1 if folded else 0)


def _told(state: GameState) -> dict[str, int]:
    """How many of each place's lines the narrator was told of, by place."""
    told = (state.campaign or {}).get(TOLD)
    if not isinstance(told, dict):
        return {}
    return {k: v for k, v in told.items() if type(v) is int}


def changes_text(state: GameState) -> str:
    """Every list, by place or threat, for the prep step."""
    record = changes(state)
    return "\n".join(
        f"{_title(state, key)} ({key}):\n" + "\n".join(f"- {line}" for line in lines)
        for key, lines in sorted(record.items())
        if lines
    )


def ending_brief(state: GameState, plans: Sequence[Plan], guide: str) -> str:
    """Narrator context on the turn an adventure ended: who was behind it, how it ended, and
    what changed, from the record, after ``guide`` (#767)."""
    blocks = []
    gone = ended(state)
    for plan in plans:
        if finished(state).get(plan.id) != state.turn:
            continue
        keys = [plan.id, *dict.fromkeys(m.place for m in plan.moves)]
        record = changes(state)
        lines = [f"- {line}" for key in keys for line in record.get(key, [])[-SHOWN:]]
        blocks.append(f"- The adventure ended ({gone[plan.id]}): {plan.who}")
        blocks += [line for line in lines if not FOLDED.search(line)]
    return f"\n{guide}\n" + "\n".join(blocks) if blocks else ""
