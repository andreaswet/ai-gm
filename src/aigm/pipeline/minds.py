"""Each person's state of mind, and who knows what (D-070).

The intent call writes one ``mind`` line per named non-player character present, with a
``stance`` code checks. A line is mood, not state: it is read back from the logged intent
output, so replay gives the same lines, and it changes nothing in the game.

Code keeps what each character knows: ``knows_player`` (from the extractor's ``knows``
report) and a secret's ``known_by`` (from its ``told`` report). The intent and narrator
briefs list, under each person present, only their own sheet, the secrets they hold and
what they know about the player.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Collection

from aigm.core import Event, GameState
from aigm.core.names import entity_name, entity_title
from aigm.pipeline.appointments import APPOINTMENT_SCHEMAS
from aigm.pipeline.beliefs import LIED_TO_SCHEMA, belief_lines
from aigm.pipeline.companions import ID_ROWS, JOINS_SCHEMA, away_lines, companion_line, stay_line
from aigm.pipeline.crimes import COMMON, CRIME_SCHEMAS, common_in, crime_lines
from aigm.pipeline.deaths import DEATHS_SCHEMA
from aigm.pipeline.deeds import memory_lines
from aigm.pipeline.extraction import EXTRACTOR_SCHEMA, LAST_PLACE
from aigm.pipeline.items import ITEMS_SCHEMA
from aigm.pipeline.jobs import JOB_SCHEMAS
from aigm.pipeline.moments import shared_lines
from aigm.pipeline.people import PUBLIC, SHEET, STEP, WRITTEN
from aigm.pipeline.promises import PROMISE_SCHEMAS, promise_lines
from aigm.pipeline.relations import ACTS_SCHEMA, FIRST_MEETINGS, relationship, step
from aigm.pipeline.talk import TALK_SCHEMA
from aigm.pipeline.wants import WANT_RESOLVED_SCHEMA
from aigm.ruleset import JSON, StateDelta

log = logging.getLogger("aigm.pipeline.turn")

STANCES = ("friendly", "calm", "wary", "on edge", "afraid")
MIND_LIMIT = 25
"""Most words in a mind line (D-070)."""
KNOWS_PLAYER = "knows_player"
KNOWS = ("nothing", "sight", "reputation", "name")
"""What a character knows about the player, least first; code only ever raises it."""
KNOWS_FROM = {"met": "sight", "heard": "reputation", "introduced": "name"}
"""The extractor's ``knows`` report words, and what each means."""
KNOWN_BY = "known_by"
"""A ``known_by`` entry for a secret everyone in a place knows: ``common in <place ID>``."""

MINDS_SCHEMA: JSON = {
    "type": "array",
    "description": "One state of mind for each person listed under People here, by their ID. "
    "Nobody else gets one, such as a villager or a foe without a name.",
    "items": {
        "type": "object",
        "required": ["id", "mind", "stance"],
        "properties": {
            "id": {"type": "string"},
            "mind": {"type": "string", "description": f"At most {MIND_LIMIT} words."},
            "stance": {"enum": list(STANCES)},
        },
    },
}
KNOWS_SCHEMA: JSON = {
    "type": "array",
    "items": {
        "type": "object",
        "required": ["id", "how"],
        "properties": {
            "id": {"type": "string"},
            "how": {"enum": list(KNOWS_FROM)},
            "first_meeting": {"enum": list(FIRST_MEETINGS)},
        },
    },
}
TOLD_SCHEMA: JSON = {
    "type": "array",
    "items": {
        "type": "object",
        "required": ["secret_of", "to"],
        "properties": {"secret_of": {"type": "string"}, "to": {"type": "string"}},
    },
}

EXTRACTOR_OUTPUT: JSON = {
    **EXTRACTOR_SCHEMA,
    "properties": {
        **EXTRACTOR_SCHEMA["properties"],
        "knows": KNOWS_SCHEMA,
        "told": TOLD_SCHEMA,
        "acts": ACTS_SCHEMA,
        "joins": JOINS_SCHEMA,
        "disapproved": ID_ROWS,
        "parts": ID_ROWS,
        "items": ITEMS_SCHEMA,
        **JOB_SCHEMAS,
        **PROMISE_SCHEMAS,
        "deaths": DEATHS_SCHEMA,
        **CRIME_SCHEMAS,
        **APPOINTMENT_SCHEMAS,
        "lied_to": LIED_TO_SCHEMA,
        "want_resolved": WANT_RESOLVED_SCHEMA,
        "place_talk": TALK_SCHEMA,
    },
}
"""The extractor's output with its knowledge (D-070), relationship and companion (D-067),
item (D-055), job (D-064), promise (D-079), death (D-082), crime (D-083),
appointment (D-084), lie (D-088), want (D-089) and place talk
(D-090) reports."""


def people_here(state: GameState, pcs: Collection[str]) -> list[str]:
    """Named non-player characters in the scene: the people who get a mind line."""
    return [
        eid
        for eid in state.scene.present
        if eid not in pcs
        and (e := state.entities.get(eid)) is not None
        and e.kind == "character"
        and entity_name(e.attrs)
    ]


def parse_minds(
    data: object, state: GameState, pcs: Collection[str]
) -> tuple[dict[str, JSON], list[tuple[object, str]]]:
    """The intent output's valid mind lines by character, and the rejected ones with why."""
    rows = data.get("minds") if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return {}, []
    here = set(people_here(state, pcs))
    minds: dict[str, JSON] = {}
    bad: list[tuple[object, str]] = []
    for row in rows:
        eid = row.get("id") if isinstance(row, dict) else None
        mind = row.get("mind") if isinstance(row, dict) else None
        stance = row.get("stance") if isinstance(row, dict) else None
        if eid not in here:
            bad.append((row, "a mind line is only for a named person present"))
        elif eid in minds:
            bad.append((row, "one mind line per person"))
        elif stance not in STANCES:
            bad.append((row, f"stance must be one of {', '.join(STANCES)}"))
        elif not isinstance(mind, str) or not mind.strip():
            bad.append((row, "mind must be a non-empty text"))
        elif len(mind.split()) > MIND_LIMIT:
            bad.append((row, f"mind is over its {MIND_LIMIT} word limit"))
        else:
            minds[eid] = {"mind": mind.strip(), "stance": stance}
    return minds, bad


def logged_minds(event: Event | None, state: GameState, pcs: Collection[str]) -> dict[str, JSON]:
    """The mind lines a saved turn's intent call wrote, checked again against ``state``."""
    if event is None:
        return {}
    text = next((c.text for c in event.llm_calls if c.role == "intent"), None)
    try:
        data = json.loads(text) if text is not None else None
    except (json.JSONDecodeError, RecursionError):
        return {}
    return parse_minds(data, state, pcs)[0]


def _places_of(state: GameState, eid: str) -> set[str]:
    entity = state.entities.get(eid)
    place = entity.attrs.get(LAST_PLACE) if entity else None
    place = place or state.scene.location
    return {p.id for p in state.place_chain(place if isinstance(place, str) else None)}


def holds(state: GameState, holder: str, owner: str) -> bool:
    """Whether ``holder`` knows ``owner``'s secret: their own, told, or common where they live."""
    if holder == owner:
        return True
    sheet = state.entities[owner].attrs.get(SHEET)
    known = sheet.get(KNOWN_BY, []) if isinstance(sheet, dict) else []
    if holder in known:
        return True
    return common_in(known, _places_of(state, holder))


def knows_player(state: GameState, eid: str) -> str:
    value = state.entities[eid].attrs.get(KNOWS_PLAYER)
    return value if value in KNOWS else "nothing"


def people_sheets(state: GameState, pcs: Collection[str]) -> str:
    """The sheets of the named people present, by ID, for a prompt part that changes only
    when they do, so it can be cached. Leaves out the secret (listed under whoever holds
    it), who knows it, the public fields the person's description already holds (D-152)
    and bookkeeping. Empty when nobody here has a sheet."""
    skip = {"secret", KNOWN_BY, STEP, WRITTEN}
    lines = []
    for eid in sorted(people_here(state, pcs)):
        attrs = state.entities[eid].attrs
        sheet = attrs.get(SHEET)
        if isinstance(sheet, dict):
            text = attrs.get("description")
            text = text if isinstance(text, str) else ""
            shown = {
                k for k in PUBLIC if isinstance(sheet.get(k), str) and sheet[k].strip() in text
            }
            hidden = skip | shown
            own = {k: v for k, v in sheet.items() if k not in hidden}
            lines.append(f"- {entity_title(attrs)} ({eid}): {json.dumps(own, sort_keys=True)}")
    return "\n".join(lines)


def people_brief(
    state: GameState, pcs: Collection[str], minds: dict[str, JSON], *, sheets: bool = True
) -> str:
    """Under each named person present: their mind line, what they know about the player,
    their own sheet (unless ``sheets`` is false: then see ``people_sheets``) and the secrets
    they hold, and nothing about anyone else's hidden fields (D-070). Empty when nobody is
    here."""
    here = people_here(state, pcs)
    away = away_lines(state)
    if not here:
        return "\n".join(away)
    secrets = {
        eid: sheet["secret"]
        for eid, e in sorted(state.entities.items())
        if isinstance(sheet := e.attrs.get(SHEET), dict) and isinstance(sheet.get("secret"), str)
    }
    lines = ["People here. Each acts only on what is listed under them:"]
    for eid in here:
        attrs = state.entities[eid].attrs
        lines.append(f"- {entity_title(attrs)} ({eid})")
        if (mind := minds.get(eid)) is not None:
            lines.append(f"  - mind: {mind['mind']} [{mind['stance']}]")
        lines.append(f"  - knows the player: {knows_player(state, eid)}")
        if (rel := relationship(state, eid)) is not None:
            lines.append(f"  - feels toward the player: {step(rel['score'])}")
        lines += [f"  - {line}" for line in memory_lines(state, eid)]
        lines += [f"  - {line}" for line in shared_lines(state, eid)]
        if (line := companion_line(state, eid)) is not None:
            lines.append(f"  - {line}")
        if (line := stay_line(state, eid)) is not None:
            lines.append(f"  - {line}")
        sheet = attrs.get(SHEET)
        if sheets and isinstance(sheet, dict):
            own = {k: v for k, v in sheet.items() if k not in ("secret", KNOWN_BY)}
            lines.append(f"  - sheet: {json.dumps(own, sort_keys=True)}")
        for owner, secret in secrets.items():
            if holds(state, eid, owner):
                whose = (
                    "their own"
                    if owner == eid
                    else f"{entity_title(state.entities[owner].attrs)}'s"
                )
                lines.append(f"  - secret ({whose}): {secret}")
        lines += [f"  - {line}" for line in belief_lines(state, eid)]
        lines += [f"  - {line}" for line in promise_lines(state, eid)]
        lines += [f"  - {line}" for line in crime_lines(state, eid, _places_of(state, eid))]
    return "\n".join([*lines, *away])


def knowledge_deltas(
    report: object, state: GameState, pcs: Collection[str]
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """Code's changes from the extractor's ``knows`` and ``told`` reports, and the rejected
    entries with why. What someone knows about the player only rises; a secret's
    ``known_by`` only grows."""
    data = report if isinstance(report, dict) else {}
    deltas: list[StateDelta] = []
    bad: list[tuple[object, str]] = []
    for key in ("knows", "told"):
        if not isinstance(data.get(key, []), list):
            bad.append((data[key], f"{key} must be a list"))
    rows = {k: v if isinstance(v := data.get(k), list) else [] for k in ("knows", "told")}
    for row in rows["knows"]:
        eid = row.get("id") if isinstance(row, dict) else None
        how = row.get("how") if isinstance(row, dict) else None
        entity = state.entities.get(eid) if isinstance(eid, str) else None
        if entity is None or entity.kind != "character" or eid in pcs:
            bad.append((row, "knows needs a non-player character's ID"))
        elif how not in KNOWS_FROM:
            bad.append((row, f"how must be one of {', '.join(KNOWS_FROM)}"))
        elif KNOWS.index(KNOWS_FROM[how]) > KNOWS.index(knows_player(state, eid)):
            deltas.append(StateDelta("set", eid, KNOWS_PLAYER, KNOWS_FROM[how]))
    told: dict[str, list[str]] = {}
    for row in rows["told"]:
        owner = row.get("secret_of") if isinstance(row, dict) else None
        to = row.get("to") if isinstance(row, dict) else None
        entity = state.entities.get(owner) if isinstance(owner, str) else None
        sheet = entity.attrs.get(SHEET) if entity else None
        if not isinstance(sheet, dict) or not isinstance(sheet.get("secret"), str):
            bad.append((row, "told needs the ID of someone with a secret"))
            continue
        place = to.removeprefix(COMMON) if isinstance(to, str) and to.startswith(COMMON) else None
        target = state.entities.get(place or to) if isinstance(to, str) else None
        if target is None or target.kind != ("place" if place else "character") or to == owner:
            bad.append((row, "to must be another character's ID or 'common in <place ID>'"))
            continue
        known = told.setdefault(owner, list(sheet.get(KNOWN_BY, [])))
        if to not in known:
            known.append(to)
    for owner, known in told.items():
        if known != state.entities[owner].attrs[SHEET].get(KNOWN_BY, []):
            deltas.append(StateDelta("set", owner, f"{SHEET}.{KNOWN_BY}", known))
    return deltas, bad
