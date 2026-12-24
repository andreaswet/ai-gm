"""Companions who join by agreement and can leave (D-067, amending D-035).

Code adds a companion only from the extractor's ``joins`` report, which must name the
player character who agreed. A companion keeps what they approve and disapprove of and one
goal. When the extractor reports the party did something a companion disapproves of, code
moves them one step up the reaction ladder; on the last step, or when either side says
they part ways (``parts``), code ends the companionship and the companion leaves the
scene, staying in the world where they were left (D-032).
"""

from __future__ import annotations

from collections.abc import Collection

from aigm.core import SCENE_TARGET, GameState
from aigm.core.names import entity_title
from aigm.core.standing import COLD, cold
from aigm.pipeline.deaths import dead
from aigm.ruleset import JSON, Ruleset, StateDelta

COMPANION = "companion"
"""``True`` while a character travels with the party (the flag the rulesets read)."""
STAYS = "stays"
"""The ID of the place a companion was told to stay at, kept by code (D-282)."""
BOND = "companionship"
"""A companion's record, kept by code: ``agreed_by``, ``approves``, ``disapproves``,
``goal`` and their ``step`` on the ladder."""
LADDER = ("content", "argues", "goes quiet", "refuses to take part", "leaves")
"""How a companion reacts to acts they disapprove of, one step per act; the last ends it."""
LINE_LIMIT = 20
"""Most words in an approves, disapproves or goal line."""

ID_ROWS: JSON = {
    "type": "array",
    "items": {"type": "object", "required": ["id"], "properties": {"id": {"type": "string"}}},
}
JOINS_SCHEMA: JSON = {
    "type": "array",
    "description": "Characters who clearly agreed to travel with the party beyond this scene.",
    "items": {
        "type": "object",
        "required": ["id", "agreed_by", "approves", "disapproves", "goal"],
        "properties": {
            k: {"type": "string"} for k in ("id", "agreed_by", "approves", "disapproves", "goal")
        },
    },
}


def bond(state: GameState, eid: str) -> JSON | None:
    entity = state.entities.get(eid)
    value = entity.attrs.get(BOND) if entity else None
    if entity is None or entity.attrs.get(COMPANION) is not True or not isinstance(value, dict):
        return None
    return value


def _travels(state: GameState, eid: str) -> bool:
    """Whether ``eid`` travels with the party: any companion, including the ones a ruleset
    adds without a bond (a befriended animal, a summoned helper)."""
    entity = state.entities.get(eid)
    return entity is not None and entity.attrs.get(COMPANION) is True


def stays_at(state: GameState, eid: str) -> str | None:
    """The place a companion was told to stay at, while the order holds (D-282)."""
    entity = state.entities.get(eid)
    if entity is None or not _travels(state, eid) or dead(state, eid):
        return None
    place = entity.attrs.get(STAYS)
    held = isinstance(place, str) and place in state.entities
    return place if held and not entity.attrs.get("errand") else None


def stay_line(state: GameState, eid: str) -> str | None:
    """The brief's words for a companion who was told to stay somewhere."""
    if (place := stays_at(state, eid)) is None:
        return None
    where = entity_title(state.entities[place].attrs) or place
    return f"stays at {where} as the player told them, until told to come along"


def travelling_companions(ruleset: Ruleset, state: GameState, report: object) -> list[str]:
    """Companions present who move with the party by code, not by the extractor's
    ``came_along`` (D-158, golden rule 7). Left out: the dead, anyone down (no health left),
    and anyone the report says parts ways (``parts``). Anyone in ``left`` already stays."""
    data = report if isinstance(report, dict) else {}
    rows = data.get("parts")
    leaving = {
        eid
        for row in (rows if isinstance(rows, list) else [])
        if isinstance(row, dict) and isinstance(eid := row.get("id"), str)
    }

    def down(eid: str) -> bool:
        health = ruleset.health(state.entities[eid].to_json())
        return health is not None and health[0] <= 0

    return [
        eid
        for eid in state.scene.present
        if _travels(state, eid)
        and stays_at(state, eid) is None  # told to wait, or go home (D-282)
        and eid not in leaving
        and not dead(state, eid)
        and not down(eid)
    ]


def away_lines(state: GameState) -> list[str]:
    """One line for each companion who is not with the party (#319)."""
    lines = []
    for eid, entity in sorted(state.entities.items()):
        if eid in state.scene.present or not _travels(state, eid) or entity.attrs.get("errand"):
            continue  # the errands brief covers a companion sent off (D-149)
        place = state.entities.get(entity.attrs.get("last_place") or "")
        where = f", last seen at {entity_title(place.attrs) or place.id}" if place else ""
        name = entity_title(entity.attrs) or eid
        if (stays := stay_line(state, eid)) is not None:
            lines.append(f"- {name} ({eid}) is a companion and {stays}.")
            continue
        lines.append(f"- {name} ({eid}) is a companion but away from the party{where}.")
    return lines


def companion_line(state: GameState, eid: str) -> str | None:
    """The people brief's line for a companion: what they care about and their step."""
    record = bond(state, eid)
    if record is None:
        return None
    return (
        f"companion: approves of {record['approves']}; disapproves of "
        f"{record['disapproves']}; goal: {record['goal']}; now {LADDER[record['step']]}. "
        "Never strikes a player character, even when leaving."
    )


def _rows(data: JSON, key: str, bad: list[tuple[object, str]]) -> list:
    rows = data.get(key, [])
    if isinstance(rows, list):
        return rows
    bad.append((rows, f"{key} must be a list"))
    return []


def companion_deltas(
    report: object, state: GameState, pcs: Collection[str]
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """Code's changes from the extractor's ``joins``, ``disapproved`` and ``parts`` reports,
    and the rejected entries with why. One change per character per turn."""
    data = report if isinstance(report, dict) else {}
    bad: list[tuple[object, str]] = []
    deltas: list[StateDelta] = []
    done: set[str] = set()

    def person(eid: object) -> bool:
        entity = state.entities.get(eid) if isinstance(eid, str) else None
        return entity is not None and entity.kind == "character" and eid not in pcs

    for eid in state.entities:  # a companion who died is a companion no more (issue #318)
        if dead(state, eid) and bond(state, eid) is not None:
            deltas += [StateDelta("set", eid, COMPANION, False), StateDelta("set", eid, BOND, None)]
            done.add(eid)
    for row in _rows(data, "joins", bad):
        eid = row.get("id") if isinstance(row, dict) else None
        lines = {k: row.get(k) for k in ("approves", "disapproves", "goal")} if eid else {}
        if dead(state, eid):
            bad.append((row, "the dead can't join"))
        elif not person(eid) or eid not in state.scene.present:
            bad.append((row, "only a character present can join"))
        elif bond(state, eid) is not None or eid in done:
            bad.append((row, "already a companion"))
        elif state.fight:  # striking the party's foe doesn't make an ally (issue #227)
            bad.append((row, "nobody joins during a fight"))
        elif row.get("agreed_by") not in pcs:
            bad.append((row, "agreed_by must name the player character who agreed"))
        elif cold(state.entities[eid].attrs):  # standing counts (D-219)
            bad.append((row, COLD))
        elif not all(
            isinstance(v, str) and v.strip() and len(v.split()) <= LINE_LIMIT
            for v in lines.values()
        ):
            bad.append((row, f"approves, disapproves and goal need up to {LINE_LIMIT} words"))
        else:
            record = {"agreed_by": row["agreed_by"], **lines, "step": 0}
            deltas += [
                StateDelta("set", eid, BOND, record),
                StateDelta("set", eid, COMPANION, True),
            ]
            done.add(eid)

    leaving: list[str] = []
    for key in ("disapproved", "parts"):
        for row in _rows(data, key, bad):
            eid = row.get("id") if isinstance(row, dict) else None
            record = bond(state, eid) if isinstance(eid, str) else None
            if record is None:
                bad.append((row, f"{key} needs a companion's ID"))
            elif eid in done:
                bad.append((row, "one change per companion per turn"))
            else:
                done.add(eid)
                step = len(LADDER) - 1 if key == "parts" else record["step"] + 1
                if step >= len(LADDER) - 1:
                    leaving.append(eid)
                else:
                    deltas.append(StateDelta("set", eid, BOND, {**record, "step": step}))
    for eid in leaving:  # they stay in the world, where they were left (D-032)
        deltas.append(StateDelta("set", eid, COMPANION, False))
        deltas.append(StateDelta("set", eid, BOND, None))
        if eid in state.scene.present:
            deltas.append(StateDelta("remove", SCENE_TARGET, "present", eid))
    return deltas, bad
