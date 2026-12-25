"""The prep step: a model writes the next adventure, code checks it and keeps it (D-195).

It runs when no adventure threat is live and no pack plan is running: at a campaign's start
and after each adventure ends. The model proposes one adventure threat (who wants what, one
to three dated moves, where it comes to a head), the campaign threats still missing, new
moves for campaign threats that ran out of them, three to five secrets, an opening event
where the party is, and what it all grows out of. Code checks every part against the game
(days in the future, real place and character IDs) and keeps what passes in the D-144 plan
format on the campaign record, so the calendar, traces, news and D-193 moves run it as they
run a pack's plan (golden rule 7). Refused parts are dropped; a run that keeps no adventure
waits ``RETRY_TURNS`` turns before the next try.
"""

from __future__ import annotations

import itertools
import json
import re
from collections.abc import Collection, Mapping, Sequence

from aigm.core import CAMPAIGN_TARGET, GameState, entity_title
from aigm.pipeline.changes import changes_text
from aigm.pipeline.details import facts_text
from aigm.pipeline.extraction import goal_history, retired
from aigm.pipeline.groups import GOAL_DAY, groups, groups_text, new_group
from aigm.pipeline.pace import OFF, pace
from aigm.pipeline.plan import (
    ADVENTURE,
    CAMPAIGN,
    PLANS,
    Clue,
    Move,
    Plan,
    done_moves,
    ended,
    finished,
    live_plans,
    plans_of,
    written_plans,
)
from aigm.pipeline.relations import relationship, step
from aigm.pipeline.sites import TYPES
from aigm.ruleset import JSON, StateDelta

ROLE = "prep"
FAILED = "prep_failed"
"""The campaign record's key for the turn of the last prep run that kept no adventure."""
SECRETS = "secrets"
"""The campaign record's key for free secrets: ID, text and whether found (D-195)."""
RETRY_TURNS = 10
CAMPAIGN_THREATS = 2
"""Campaign threats kept live above the adventure."""
ADVENTURE_MOVES, CAMPAIGN_MOVES = 3, 5
ADVENTURE_DAYS, CAMPAIGN_DAYS = 30, 180
"""The furthest day ahead an adventure's and a campaign threat's moves may fall."""
MAX_SECRETS = 5
MAX_GROUPS = 2
MAX_SITES = 2
"""New places one prep may add for its threats (#784)."""
"""New groups one prep run may add."""
GROUP_DAYS = 120
"""The furthest day ahead a group's goal may come."""
WORDS = 40
LISTED = 60
"""Places and people listed for the model at most."""

KINDS: dict[str, tuple[str, ...]] = {
    "threat": (
        "raiders",
        "cult",
        "monster",
        "rival",
        "tyrant",
        "curse",
        "plague",
        "conspiracy",
        "undead",
        "invaders",
        "gang",
        "disaster",
        "mad scholar",
        "spirit",
    ),
    "ruin": (
        "lives",
        "livelihood",
        "home",
        "faith",
        "freedom",
        "alliance",
        "knowledge",
        "law",
        "wealth",
        "land",
        "family",
        "memory",
    ),
    "site": (
        "wilderness",
        "ruin",
        "settlement",
        "road",
        "stronghold",
        "underground",
        "water",
        "holy place",
        "court",
        "market",
    ),
    "role": (
        "tyrant",
        "schemer",
        "fanatic",
        "brute",
        "trickster",
        "avenger",
        "hungry beast",
        "pawn",
        "thief",
        "protector gone wrong",
    ),
}
"""An adventure's kind: the type of threat, what it would ruin, the kind of site and the
villain's role. General words; a setting pack may add its own (D-195)."""
RECENT_KINDS = 3
"""Earlier adventures whose kinds the prep step is told."""


def kinds_with(extra: Mapping[str, Sequence[str]]) -> dict[str, tuple[str, ...]]:
    """``KINDS`` with a pack's own words added."""
    return {k: tuple(dict.fromkeys([*words, *extra.get(k, ())])) for k, words in KINDS.items()}


def recent_kinds(state: GameState) -> list[tuple[str, ...]]:
    """The kinds of the latest written adventures, oldest first."""
    kinds = [p.kind for p in written_plans(state) if p.kind]
    return kinds[-RECENT_KINDS:]


def prep_schema(kinds: Mapping[str, Sequence[str]]) -> JSON:
    """The proposal's schema, with the kind words to choose from."""
    kind: JSON = {
        "type": "object",
        "required": list(kinds),
        "properties": {k: {"enum": list(words)} for k, words in kinds.items()},
    }
    adventure = {
        **_THREAT,
        "required": [*_THREAT["required"], "kind"],
        "properties": {**_THREAT["properties"], "kind": kind},
    }
    return {**SCHEMA, "properties": {**SCHEMA["properties"], "adventure": adventure}}


_MOVE: JSON = {
    "type": "object",
    "required": ["in_days", "place", "what", "trace"],
    "properties": {
        "in_days": {"type": "integer", "description": "Days from today, 1 or more."},
        "place": {"type": "string", "description": "A place ID from the list."},
        "what": {"type": "string", "description": "What happens there, as the party would see it."},
        "trace": {"type": "string", "description": "What the place shows of it afterwards."},
    },
}
_THREAT: JSON = {
    "type": "object",
    "required": ["who", "moves", "head"],
    "properties": {
        "who": {"type": "string", "description": "Who wants what, and why."},
        "foe": {"type": "string", "description": "ID of a listed person behind it, if any."},
        "new_foe": {"type": "string", "description": "Or the name of a new person behind it."},
        "moves": {"type": "array", "items": _MOVE},
        "head": {**_MOVE, "description": "Where and when it comes to a head."},
        "clues": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["place", "text"],
                "properties": {"place": {"type": "string"}, "text": {"type": "string"}},
            },
        },
    },
}
SCHEMA: JSON = {
    "type": "object",
    "required": ["adventure", "secrets", "opening", "grows_from"],
    "properties": {
        "adventure": _THREAT,
        "campaign": {"type": "array", "items": _THREAT},
        "more_moves": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["threat", "moves", "head"],
                "properties": {
                    "threat": {"type": "string", "description": "A campaign threat's ID."},
                    "moves": {"type": "array", "items": _MOVE},
                    "head": _MOVE,
                },
            },
        },
        "groups": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["name", "goal", "in_days"],
                "properties": {
                    "name": {"type": "string"},
                    "goal": {"type": "string", "description": "What it wants now."},
                    "in_days": {"type": "integer", "description": "Days until it gets it."},
                    "members": {"type": "array", "items": {"type": "string"}},
                },
            },
        },
        "group_goals": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["group", "goal", "in_days"],
                "properties": {
                    "group": {"type": "string", "description": "A listed group's ID."},
                    "goal": {"type": "string"},
                    "in_days": {"type": "integer"},
                },
            },
        },
        "new_sites": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["name", "inside", "description"],
                "properties": {
                    "name": {"type": "string"},
                    "inside": {"type": "string", "description": "A listed place's ID."},
                    "description": {"type": "string", "description": "One plain line."},
                    "type": {"enum": sorted(TYPES), "description": "Which it is, if any fits."},
                },
            },
        },
        "secrets": {"type": "array", "items": {"type": "string"}},
        "opening": {"type": "string", "description": "What happens where the party is now."},
        "grows_from": {"type": "array", "items": {"type": "string"}},
    },
}


def prep_due(state: GameState, pack: Plan | None, turn: int) -> bool:
    """Whether the prep step runs this turn: the plot isn't off (D-277), no fight, no pack
    plan still running, no live adventure threat, no adventure ending this turn, and no
    failed run in the last ``RETRY_TURNS`` turns."""
    if state.fight or pace(state) == OFF:
        return False
    live = live_plans(state, pack)
    if pack is not None and pack in live:
        return False
    if any(t >= turn for t in finished(state).values()):
        return False  # the adventure's end is told first; the next one comes after (#767)
    failed = (state.campaign or {}).get(FAILED)
    if type(failed) is int and turn - failed < RETRY_TURNS:
        return False
    return not any(p.layer == ADVENTURE for p in live)


def _cut(text: object) -> str:
    return " ".join(text.split()[:WORDS]) if isinstance(text, str) else ""


def _places(state: GameState) -> list[str]:
    here = [p.id for p in state.place_chain(state.scene.location)]
    rest = sorted(e.id for e in state.entities.values() if e.kind == "place")
    return list(dict.fromkeys([*here, *rest]))[:LISTED]


def _people(state: GameState, pcs: Collection[str]) -> list[str]:
    return [
        e.id
        for e in sorted(state.entities.values(), key=lambda e: e.id)
        if e.kind == "character"
        and e.id not in pcs
        and e.attrs.get("dead") is not True
        and not retired(e.attrs)
        and e.attrs.get("name")
    ][:LISTED]


def needs_moves(state: GameState, pack: Plan | None) -> list[Plan]:
    """Live campaign threats with no move still to come."""
    done = done_moves(state)
    return [
        p
        for p in live_plans(state, pack)
        if p.layer == CAMPAIGN and all(m.id in done for m in p.moves)
    ]


def prep_slots(
    state: GameState,
    pack: Plan | None,
    pcs: Collection[str],
    today: int,
    story: str,
    site_roll: str = "",
) -> JSON:
    """What the prep prompt is filled with: the game as code holds it."""

    def name(eid: str) -> str:
        entity = state.entities.get(eid)
        return (entity_title(entity.attrs) if entity else None) or eid

    def place(pid: str) -> str:  # a region shows its land, so a new site can fit it (#784)
        entity = state.entities.get(pid)
        land = _cut(entity.attrs.get("description")) if entity and entity.scale == "region" else ""
        return f"- {pid}: {name(pid)}" + (f" (region: {land})" if land else "")

    places = "\n".join(place(pid) for pid in _places(state)) or "(none)"
    people = []
    for eid in _people(state, pcs):
        rel = relationship(state, eid)
        felt = f", {step(rel['score'])} toward the party" if rel else ""
        people.append(f"- {eid}: {name(eid)}{felt}")
    gone = ended(state)
    threats = []
    for plan in plans_of(state, pack):
        how = f"ended: {gone[plan.id]}" if plan.id in gone else "live"
        kind = f"; kind: {', '.join(plan.kind)}" if plan.kind else ""
        threats.append(f"- {plan.id} ({plan.layer}, {how}): {plan.who}{kind}")
    live_campaign = [p for p in live_plans(state, pack) if p.layer == CAMPAIGN]
    wanted = max(0, CAMPAIGN_THREATS - len(live_campaign))
    more = ", ".join(p.id for p in needs_moves(state, pack)) or "none"
    return {
        "today": str(today),
        "party": ", ".join(name(pc) for pc in pcs),
        "here": name(state.scene.location) if state.scene.location else "(nowhere yet)",
        "places": places,
        "people": "\n".join(people) or "(none)",
        "threats": "\n".join(threats) or "(none yet)",
        "story": story or "(none yet)",
        "changes": changes_text(state) or "(none yet)",
        "groups": groups_text(state) or "(none yet)",
        "player_facts": facts_text(state) or "(none yet)",  # D-201
        "recent_kinds": "\n".join(
            "- " + ", ".join(f"{k}: {w}" for k, w in zip(KINDS, kind, strict=False))
            for kind in recent_kinds(state)
        )
        or "(none yet)",
        "campaign_wanted": str(wanted),
        "more_moves": more,
        "site_roll": site_roll or "(none: write any new site freely)",
    }


def _move(
    row: object, mid: str, today: int, days: int, places: Collection[str], final: bool = False
) -> Move | str:
    info = row if isinstance(row, dict) else {}
    ahead = info.get("in_days")
    if type(ahead) is not int or not 1 <= ahead <= days:
        return f"in_days must be a whole number from 1 to {days}"
    if not isinstance(info.get("place"), str) or info["place"] not in places:
        return "a move's place must be a listed place ID"
    what, trace = _cut(info.get("what")), _cut(info.get("trace"))
    if not what or not trace:
        return "a move needs what and trace"
    return Move(mid, today + ahead, info["place"], what, trace, final)


def _moves(
    rows: object,
    head: object,
    stem: str,
    today: int,
    days: int,
    most: int,
    places: Collection[str],
    bad: list[tuple[object, str]],
) -> list[Move] | None:
    """Checked moves and the final one, or ``None`` when no move or no head passes."""
    moves: list[Move] = []
    for row in rows[:most] if isinstance(rows, list) else []:
        move = _move(row, f"{stem}-{len(moves) + 1}", today, days, places)
        if isinstance(move, str):
            bad.append((row, move))
        else:
            moves.append(move)
    final = _move(head, f"{stem}-head", today, days, places, final=True)
    if isinstance(final, str):
        bad.append((head, f"head: {final}"))
        return None
    if not moves:
        bad.append((rows, "a threat needs at least one move before its head"))
        return None
    if final.day < max(m.day for m in moves):
        bad.append((head, "the head comes after the other moves"))
        return None
    return sorted(moves, key=lambda m: m.day) + [final]


def _site_deltas(
    info: JSON, state: GameState, places: set[str], taken: set[str], bad: list[tuple[object, str]]
) -> list[StateDelta]:
    """New places the threats need, inside a place the game holds. Their IDs join
    ``places`` so moves, heads and clues may name them (#784)."""
    deltas: list[StateDelta] = []
    known = {
        str(e.attrs.get("name", "")).lower() for e in state.entities.values() if e.kind == "place"
    }
    rows = info.get("new_sites") if isinstance(info.get("new_sites"), list) else []
    for row in rows[:MAX_SITES]:
        data = row if isinstance(row, dict) else {}
        name, about, inside = (
            _cut(data.get("name")),
            _cut(data.get("description")),
            data.get("inside"),
        )
        parent = state.entities.get(inside) if isinstance(inside, str) else None
        if not name or not about:
            bad.append((row, "a new site needs a name and a description"))
        elif parent is None or parent.kind != "place" or parent.scale not in ("region", "location"):
            bad.append((row, "a new site lies inside a listed region or location"))
        elif name.lower() in known:
            bad.append((row, "a place by that name is already kept"))
        elif (sid := re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40]) in taken or not sid:
            # Moves name the site by this ID, so it is never quietly renamed.
            bad.append((row, "a new site's name must give an ID the game doesn't hold"))
        else:
            taken.add(sid)
            known.add(name.lower())
            places.add(sid)
            # Scale and beyond written out, as a replayed record fills in nothing (D-141).
            scale = "location" if parent.scale == "region" else "area"
            value = {
                "kind": "place",
                "name": name,
                "inside": inside,
                "scale": scale,
                "description": about,
            }
            if isinstance(data.get("type"), str) and data["type"] in TYPES:
                value["type"] = data["type"]
            if parent.attrs.get("beyond") is True:
                value["beyond"] = True
            deltas.append(StateDelta("create", sid, "", value))
    return deltas


def prep_deltas(
    data: object,
    state: GameState,
    pack: Plan | None,
    pcs: Collection[str],
    today: int,
    turn: int,
    kinds: Mapping[str, Sequence[str]] = KINDS,
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """Code's changes from a prep proposal, and the parts it refused with why."""
    info = data if isinstance(data, dict) else {}
    bad: list[tuple[object, str]] = []
    places = {e.id for e in state.entities.values() if e.kind == "place"}
    people = set(_people(state, pcs))
    plan_ids = {p.id for p in plans_of(state, pack)}
    deltas: list[StateDelta] = []
    taken = set(state.entities)
    stored = [p.to_json() for p in written_plans(state)]
    grew: list[str] = []
    for gid in info.get("grows_from", []) if isinstance(info.get("grows_from"), list) else []:
        if isinstance(gid, str) and (gid in state.entities or gid in plan_ids):
            grew.append(gid)
        else:
            bad.append((gid, "grows_from names only IDs the game holds"))
    deltas += _site_deltas(info, state, places, taken, bad)
    gone = list(ended(state))
    if not grew and gone:  # a new adventure always cites what came before it
        grew.append(gone[-1])

    def threat(row: object, layer: str) -> JSON | None:
        info = row if isinstance(row, dict) else {}
        pid = f"p{len(stored) + 1}"
        who = _cut(info.get("who"))
        if not who:
            bad.append((row, "a threat needs who"))
            return None
        adventure = layer == ADVENTURE
        kind: tuple[str, ...] = ()
        if adventure:
            chosen = info.get("kind") if isinstance(info.get("kind"), dict) else {}
            if any(chosen.get(k) not in words for k, words in kinds.items()):
                bad.append((row, "an adventure's kind takes one listed word per list"))
                return None
            kind = tuple(str(chosen[k]) for k in kinds)
            if any(
                sum(a != b for a, b in zip(kind, k, strict=False)) < 2 for k in recent_kinds(state)
            ):
                bad.append((row, "an adventure's kind differs from each recent one in two lists"))
                return None
        moves = _moves(
            info.get("moves"),
            info.get("head"),
            pid,
            today,
            ADVENTURE_DAYS if adventure else CAMPAIGN_DAYS,
            ADVENTURE_MOVES if adventure else CAMPAIGN_MOVES,
            places,
            bad,
        )
        if moves is None:
            return None
        foe = info.get("foe")
        if foe is not None and (not isinstance(foe, str) or foe not in people):
            bad.append((foe, "foe must be a listed person's ID"))
            foe = None
        new = _cut(info.get("new_foe"))
        if foe is None and new:
            stem = re.sub(r"[^a-z0-9]+", "_", new.lower()).strip("_")[:40] or "foe"
            names = itertools.chain([stem], (f"{stem}_{n}" for n in itertools.count(2)))
            foe = next(n for n in names if n not in taken)
            taken.add(foe)
            deltas.append(StateDelta("create", foe, "", {"kind": "character", "name": new}))
        clues = []
        for clue in info.get("clues", []) if isinstance(info.get("clues"), list) else []:
            text = _cut(clue.get("text")) if isinstance(clue, dict) else ""
            place = clue.get("place") if isinstance(clue, dict) else None
            if isinstance(place, str) and place in places and text:
                clues.append(Clue(place, text))
            else:
                bad.append((clue, "a clue needs a listed place and text"))
        plan = Plan(who, tuple(moves), tuple(clues), pid, layer, foe, tuple(grew), kind)
        stored.append(plan.to_json())
        return stored[-1]

    adventure = threat(info.get("adventure"), ADVENTURE)
    opening = _cut(info.get("opening"))
    if adventure is not None and opening and state.scene.location:
        first = Move(f"{adventure['id']}-open", today, state.scene.location, opening, opening)
        adventure["moves"].insert(0, first.to_json())
    live_campaign = [p for p in live_plans(state, pack) if p.layer == CAMPAIGN]
    rows = info.get("campaign") if isinstance(info.get("campaign"), list) else []
    for row in rows[: max(0, CAMPAIGN_THREATS - len(live_campaign))]:
        threat(row, CAMPAIGN)
    spent = {p.id for p in needs_moves(state, pack)}
    for row in info.get("more_moves", []) if isinstance(info.get("more_moves"), list) else []:
        target = row.get("threat") if isinstance(row, dict) else None
        if not isinstance(target, str) or target not in spent:
            bad.append((row, "more_moves only for a listed campaign threat that needs them"))
            continue
        plan_row = next(r for r in stored if r["id"] == target)
        stem = f"{target}-{len(plan_row['moves']) + 1}"
        moves = _moves(
            row.get("moves"),
            row.get("head"),
            stem,
            today,
            CAMPAIGN_DAYS,
            CAMPAIGN_MOVES,
            places,
            bad,
        )
        if moves is not None:
            plan_row["moves"] += [m.to_json() for m in moves]
            spent.discard(target)
    deltas += _group_deltas(info, state, today, turn, people, taken, bad)
    campaign = dict(state.campaign or {})
    secrets = list(campaign.get(SECRETS) or [])
    texts = info.get("secrets") if isinstance(info.get("secrets"), list) else []
    for text in texts[:MAX_SECRETS]:
        if _cut(text):
            secrets.append({"id": f"s{len(secrets) + 1}", "text": _cut(text), "found": False})
        else:
            bad.append((text, "a secret is a short text"))
    campaign[PLANS] = stored
    if secrets:
        campaign[SECRETS] = secrets
    campaign.pop(FAILED, None)
    if adventure is None:
        campaign[FAILED] = turn
    if campaign != (state.campaign or {}):
        deltas.append(StateDelta("set", CAMPAIGN_TARGET, "", campaign))
    return deltas, bad


def _group_deltas(
    info: JSON,
    state: GameState,
    today: int,
    turn: int,
    people: Collection[str],
    taken: set[str],
    bad: list[tuple[object, str]],
) -> list[StateDelta]:
    """New groups, and new goals with their day for listed groups without a goal clock."""
    deltas: list[StateDelta] = []
    rows = info.get("groups") if isinstance(info.get("groups"), list) else []
    known = {str(g.get("name", "")).lower() for g in groups(state).values()}
    for row in rows[:MAX_GROUPS]:
        data = row if isinstance(row, dict) else {}
        name, goal, ahead = _cut(data.get("name")), _cut(data.get("goal")), data.get("in_days")
        if not name or not goal or type(ahead) is not int or not 1 <= ahead <= GROUP_DAYS:
            bad.append((row, f"a group needs a name, a goal and in_days from 1 to {GROUP_DAYS}"))
            continue
        if name.lower() in known:
            bad.append((row, "a group by that name is already kept"))
            continue
        members = data.get("members") if isinstance(data.get("members"), list) else []
        stem = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40] or "group"
        names = itertools.chain([stem], (f"{stem}_{n}" for n in itertools.count(2)))
        gid = next(n for n in names if n not in taken)
        taken.add(gid)
        known.add(name.lower())  # the same group twice in one proposal is one group
        kept = [m for m in members if isinstance(m, str) and m in people]
        deltas.append(
            StateDelta("create", gid, "", new_group(gid, name, goal, today + ahead, kept))
        )
    kept_groups = groups(state)
    rows = info.get("group_goals") if isinstance(info.get("group_goals"), list) else []
    for row in rows:
        data = row if isinstance(row, dict) else {}
        gid, goal, ahead = data.get("group"), _cut(data.get("goal")), data.get("in_days")
        if not isinstance(gid, str) or gid not in kept_groups or GOAL_DAY in kept_groups[gid]:
            bad.append((row, "group_goals only for a listed group without a goal day"))
        elif not goal or type(ahead) is not int or not 1 <= ahead <= GROUP_DAYS:
            bad.append((row, f"a group goal needs a goal and in_days from 1 to {GROUP_DAYS}"))
        else:
            set_goal = StateDelta("set", gid, "goal", goal)
            old = goal_history(set_goal, state, turn) if kept_groups[gid].get("goal") else None
            if old is not None:
                deltas.append(old)
            deltas += [set_goal, StateDelta("set", gid, GOAL_DAY, today + ahead)]
    return deltas


def parse(text: str) -> object:
    try:
        return json.loads(text)
    except ValueError:
        return None
