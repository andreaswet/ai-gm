"""Relationship scores, priced by code (D-032, D-067).

The extractor names the kind of act and how the character knew of it; code turns that
into a number from the constants below. A character's first meeting with the player sets
where their score starts. At most one change per character per turn. The score shapes the
story; it also gates joins and jobs and tilts social rolls (D-219).
"""

from __future__ import annotations

from collections.abc import Collection, Mapping

from aigm.core import GameState
from aigm.core.names import entity_title
from aigm.core.standing import (
    FLAG,
    HIGH,
    LOW,
    NEUTRAL,
    RELATIONSHIP,
    STANDING,
    group_score,
    holder,
    nations,
    step,
)
from aigm.core.state import IN_SIGHT_OF
from aigm.pipeline.deaths import dead
from aigm.pipeline.extraction import world_faction
from aigm.ruleset import JSON, NationRules, StateDelta

FIRST_MEETINGS = {"afraid": -35, "hostile": -55, "wary": -15, "curious": 0, "welcoming": 10}
"""Where a score starts, by how the character first meets the player (D-067)."""
ACTS = {
    "small help": 3,
    "real help": 6,
    "small harm": -6,
    "real harm": -12,
    "lie or theft found out": -10,
    "betrayal": -75,
    "defining act": 25,
    "amends": 6,
}
"""Points for each kind of act, seen with the character's own eyes. Harm is about double
the same size of help."""
HELP = ("small help", "real help")
BIG = ("real help", "real harm", "lie or theft found out", "betrayal", "defining act")
"""Acts that stay with someone as a memory of the deed itself (D-273)."""
WHAT_WORDS = 15
WITNESS = {"seen": 1.0, "their people": 0.5, "heard": 0.25}
"""How much of an act counts, by how the character knew of it."""
DEPTH = {"Warm": 0.75, "Friendly": 0.5, "Close": 0.25}
"""Gains shrink the closer the character already is."""
TURN_LIMIT = 15
"""The most a score moves in one turn, except by betrayal or a defining act."""
MEMBER_SHARE = 0.5
"""How much of an act on one member moves their group's standing (D-080)."""

ACTS_SCHEMA: JSON = {
    "type": "array",
    "description": "Acts of the player toward a character this turn, at most one each.",
    "items": {
        "type": "object",
        "required": ["id", "kind", "witness"],
        "properties": {
            "id": {"type": "string"},
            "kind": {"enum": list(ACTS)},
            "witness": {"enum": list(WITNESS)},
            "what": {
                "type": "string",
                "description": f"Only for {', '.join(BIG)}: the deed as they would say it to the "
                f"player, at most {WHAT_WORDS} plain words, such as 'You left me in the water.'",
            },
        },
    },
}


def relationship(state: GameState, eid: str) -> JSON | None:
    value = state.entities[eid].attrs.get(RELATIONSHIP)
    return value if isinstance(value, dict) and type(value.get("score")) is int else None


def start(meeting: object) -> JSON | None:
    """A new relationship from a first meeting, or ``None`` for an unknown word."""
    if meeting not in FIRST_MEETINGS:
        return None
    return {"score": FIRST_MEETINGS[meeting], "lost": 0, "last_help": None, "defining": False}


def price(rel: JSON, kind: str, witness: str, share: float = 1.0) -> tuple[int, JSON]:
    """How many points an act moves a relationship, and the relationship after it.
    ``share`` scales the act, for a group hearing of an act on one member (D-080)."""
    score, lost = rel["score"], rel.get("lost", 0)
    after = {**rel}
    if kind == "defining act":
        if rel.get("defining") or score < NEUTRAL:
            return 0, after  # once per character, and never from below Neutral
        after["defining"] = True
    if kind in HELP and rel.get("last_help") == kind:
        return 0, after  # the same kindness again, with nothing new, counts nothing
    after["last_help"] = kind if kind in HELP else None
    points = ACTS[kind] * WITNESS[witness] * share
    if kind == "amends":
        points = min(points, lost / 2)  # repair wins back at most half the recent loss
        after["lost"] = 0
    if points > 0:
        points *= DEPTH.get(step(score), 1.0)
    moved = round(points)
    if kind not in ("betrayal", "defining act"):
        moved = max(-TURN_LIMIT, min(TURN_LIMIT, moved))
    new = max(LOW, min(HIGH, score + moved))
    if new < score:
        after["lost"] = after.get("lost", 0) + score - new
    after["score"] = new
    return new - score, after


def relation_deltas(
    report: object, state: GameState, pcs: Collection[str]
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """Code's relationship changes from the extractor's ``knows`` first meetings and its
    ``acts``, and the rejected entries with why (D-067)."""
    return priced_acts(report, state, pcs)[:2]


def priced_acts(
    report: object, state: GameState, pcs: Collection[str]
) -> tuple[list[StateDelta], list[tuple[object, str]], list[JSON]]:
    """``relation_deltas``, and the acts that were accepted and changed a feeling (D-273)."""
    data = report if isinstance(report, dict) else {}
    rels: dict[str, JSON] = {}
    bad: list[tuple[object, str]] = []

    def person(eid: object) -> bool:
        entity = state.entities.get(eid) if isinstance(eid, str) else None
        return entity is not None and entity.kind == "character" and eid not in pcs

    knows = data.get("knows")
    for row in knows if isinstance(knows, list) else []:
        meeting = row.get("first_meeting") if isinstance(row, dict) else None
        eid = row.get("id") if isinstance(row, dict) else None
        if meeting is not None and dead(state, eid):
            bad.append((row, "the dead meet no one"))
            continue
        if meeting is None or not person(eid) or relationship(state, eid) or eid in rels:
            continue  # only a character's first meeting sets where they start
        if (new := start(meeting)) is None:
            bad.append((row, f"first_meeting must be one of {', '.join(FIRST_MEETINGS)}"))
        else:
            rels[eid] = new
    acts = data.get("acts", [])
    if not isinstance(acts, list):
        bad.append((acts, "acts must be a list"))
        acts = []
    moved: set[str] = set()
    counted: list[JSON] = []
    for row in acts:
        eid = row.get("id") if isinstance(row, dict) else None
        kind = row.get("kind") if isinstance(row, dict) else None
        witness = row.get("witness") if isinstance(row, dict) else None
        if _group(state, eid):
            continue  # an act on a whole group: see group_deltas
        if dead(state, eid):
            bad.append((row, "the dead feel nothing about it"))
        elif not person(eid):
            bad.append((row, "an act needs a non-player character's ID or a group's"))
        elif eid in moved:
            bad.append((row, "one change per character per turn"))
        elif kind not in ACTS or witness not in WITNESS:
            bad.append((row, "kind and witness must be from the lists"))
        else:
            rel = rels.get(eid) or relationship(state, eid) or start("curious")
            assert rel is not None
            points, rels[eid] = price(rel, kind, witness)
            moved.add(eid)
            if points:
                counted.append(row)
    deltas = [StateDelta("set", eid, RELATIONSHIP, rel) for eid, rel in rels.items()]
    return deltas, bad, counted


def _group(state: GameState, eid: object) -> bool:
    entity = state.entities.get(eid) if isinstance(eid, str) else None
    return entity is not None and world_faction(entity)


def group_deltas(
    report: object,
    state: GameState,
    belonged: Mapping[str, list[str]] | None = None,
    before: GameState | None = None,
) -> list[StateDelta]:
    """Groups' standing with the player, from the same ``acts`` (D-080). An act on the
    group itself counts in full; an act on a member counts ``MEMBER_SHARE``. ``belonged``
    gives each group's members from before this turn's dead left. Each group changes once
    a turn, by its first act, and not when the rules have moved it since ``before`` (D-256).
    Bad rows are reported by ``relation_deltas``."""
    data = report if isinstance(report, dict) else {}
    acts = data.get("acts")
    old = before.entities if before is not None else {}
    groups = {
        eid: e
        for eid, e in sorted(state.entities.items())
        if world_faction(e)
        and (eid not in old or old[eid].attrs.get(STANDING) == e.attrs.get(STANDING))
    }
    after: dict[str, JSON] = {}
    for row in acts if isinstance(acts, list) else []:
        eid = row.get("id") if isinstance(row, dict) else None
        kind = row.get("kind") if isinstance(row, dict) else None
        witness = row.get("witness") if isinstance(row, dict) else None
        if kind not in ACTS or witness not in WITNESS or kind in ("betrayal", "defining act"):
            continue  # betrayal and defining acts are between two people
        for gid, group in groups.items():
            members = (belonged or {}).get(gid, group.attrs.get("members"))
            if gid == eid:
                share = 1.0
            elif isinstance(members, list) and eid in members:
                share = MEMBER_SHARE
            else:
                continue
            if gid not in after:
                current = group.attrs.get(STANDING)
                rel = current if isinstance(current, dict) and "score" in current else {}
                _, after[gid] = price({"score": 0, **rel}, kind, witness, share)
    return [StateDelta("set", gid, STANDING, rel) for gid, rel in after.items()]


def groups_brief(state: GameState) -> str:
    """Narrator context: groups in the world with a member present, their standing step
    with the player, their goal and their description (D-080). Story only, no dice."""
    lines = []
    for entity in state.entities.values():
        members = entity.attrs.get("members")
        if not world_faction(entity) or not isinstance(members, list):
            continue
        here = [m for m in members if m in state.scene.present and m in state.entities]
        if not here:
            continue
        standing = entity.attrs.get(STANDING)
        score = standing.get("score", 0) if isinstance(standing, dict) else 0
        names = ", ".join(entity_title(state.entities[m].attrs) or m for m in here)
        line = f"- {entity.attrs.get('name', entity.id)}, {step(score)} toward the player"
        line += f" (here: {names})"
        if entity.attrs.get("goal"):
            line += f"; wants: {entity.attrs['goal']}"
        past = entity.attrs.get("past_goals")
        if isinstance(past, list) and past and isinstance(past[-1], dict):
            line += f"; wanted before: {past[-1].get('goal')}"
        if entity.attrs.get("description"):
            line += f": {entity.attrs['description']}"
        lines.append(line)
    if not lines:
        return ""
    return (
        "\nGroups here. A member acts on their own feelings, works toward what their group "
        "wants, and treats the player by its standing:\n" + "\n".join(lines)
    )


def nations_brief(state: GameState, ruleset: object = None) -> str:
    """Narrator context: the nations that hold the place the player is at or fly their flag on
    a ship here or in sight, and their standing with the player (D-256).
    What that does is the ruleset's to say."""
    entities = {eid: e.attrs for eid, e in state.entities.items()}
    held = nations(entities)
    chain = [place.id for place in state.place_chain(state.scene.location)]
    port = holder(entities, chain[0]) if chain else None
    near = [e for e in entities.values() if e.get(IN_SIGHT_OF) in chain]
    ships = [e for e in (*(entities[p] for p in chain), *near) if FLAG in e]
    lines = []
    names = {nid: str(nation["name"]) for nid, nation in held.items()}
    for nid, nation in held.items():
        flying = [entity_title(e) or "a ship" for e in ships if e[FLAG] == nid]
        if nid != port and not flying:
            continue
        line = f"- {nation['name']}, {step(group_score(nation))} toward the player"
        if nid == port:
            line += ", holds this place"
        if flying:
            line += f"; its flag flies on: {', '.join(flying)}"
        if isinstance(ruleset, NationRules) and (means := ruleset.nation_means(nation, names)):
            line += f" ({'; '.join(means)})"
        if nation.get("goal"):
            line += f"; wants: {nation['goal']}"
        if nation.get("description"):
            line += f": {nation['description']}"
        lines.append(line)
    if not lines:
        return ""
    return (
        "\nNations here. Their officials, soldiers and ships treat the player by this standing, "
        "which code keeps:\n" + "\n".join(lines)
    )
