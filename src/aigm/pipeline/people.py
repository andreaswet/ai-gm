"""People sheets (D-068): a sheet for each named person that grows, each part fixed once written.

Step 1 runs when a non-player character first has a name and is in the scene: code picks a
personality type with the turn's dice, and the ruleset may add kin, profession and stock
stats (``PeopleSeeds``). The AI writes a short sheet (``FIRST``, D-154); code checks every
field is there and within its limit, and that each of the 1-3 ``roots`` names a saved place,
faction or character. Step 2 runs when the person starts to matter: they are met again in a
later scene, or code names them for another reason (a relationship step, D-067; joining,
D-067). It writes the rest: their past, core, fighting and more.

The sheet is kept under ``attrs["sheet"]``, hidden from the player. Its public fields form
the character's ``description`` at step 2, once they matter; until then the description
stays one short line (D-152). Only code writes ``sheet`` (``CODE_ONLY``), so the
past and the secret stay as first written.
"""

from __future__ import annotations

import json
from collections.abc import Collection, Mapping
from dataclasses import dataclass

from aigm.core import Entity, GameState
from aigm.core.names import entity_name, entity_title
from aigm.dice import BACKGROUND, Dice
from aigm.pipeline.extraction import FACTION, LAST_PLACE, SHEET, STEP, TEXT_LIMITS, shortened
from aigm.ruleset import JSON, StateDelta

SHEET_TRIES = "sheet_tries"
"""How many step 1 sheets code has refused for a person. Code only writes it."""
MORE_TRIES = "more_tries"
"""How many step 2 sheets code has refused for a person (D-154). Code only writes it."""
MAX_SHEET_TRIES = 2
"""After this many refused sheets a person stays without one, so a sheet the AI keeps
getting wrong doesn't cost a call every turn."""
WRITTEN = "turn"
"""The turn a sheet's first step was written."""


@dataclass(frozen=True)
class Personality:
    """A kind of person: what they want, and how the player wins them over."""

    name: str
    wants: str
    wins_over: str

    KEYS = ("name", "wants", "wins_over")


# Agreed with Andreas 2026-12-09 (#248). Adapted from Voyage (used with permission).
PERSONALITIES: Mapping[str, tuple[Personality, ...]] = {
    "common": (
        Personality("Worker", "to provide for their own", "fair pay and respect"),
        Personality("Survivor", "to get through", "a good deal"),
        Personality("Caretaker", "to keep their people safe", "kindness to those people"),
        Personality("Gossip", "to be in the know", "news"),
        Personality("Grump with a soft spot", "to be left alone", "patience"),
        Personality("Comfort-seeker", "an easy life", "gifts and treats"),
        Personality("Innocent", "sees good in everyone", "honesty; cruelty loses them for good"),
        Personality("Joker", "a laugh", "playing along"),
    ),
    "less common": (
        Personality("Climber", "to rise", "useful contacts"),
        Personality("Expert", "to be the best", "real skill"),
        Personality("Watcher", "to know secrets", "trading information"),
        Personality("Dealmaker", "favours owed", "owing them one"),
        Personality(
            "Artist or Dreamer", "to make something lasting", "taking their work seriously"
        ),
        Personality("Wanderer", "to stay free", "never trying to hold them"),
        Personality("Rival", "to beat you", "a fair contest"),
        Personality("Penitent", "to make up for an old wrong", "forgiveness"),
    ),
    "rare": (
        Personality("Boss", "control", "deference, or beating them"),
        Personality("Schemer", "a hidden goal; lies easily", "only ever won halfway"),
        Personality("Avenger", "one score settled", "helping settle it"),
        Personality("Zealot", "everyone to share their cause", "only by joining it"),
        Personality("Coward", "to be safe", "protecting them; breaks under threat"),
    ),
}
RARITY = (("common", 60), ("less common", 90), ("rare", 100))
"""A d100 roll up to each number picks that tier: about 60%, 30% and 10% (D-068)."""

PUBLIC = {"looks": 30, "public_life": 30, "voice": 15, "fighting": 15, "temperament": 5}
"""Fields the player sees, with word limits; at step 2 together they form ``description``,
within its 100 words (D-032, D-152)."""
HIDDEN = {
    "past": 80,
    "core": 40,
    "wants": 30,
    "moment_of_truth": 40,
    "manner": 40,
}
"""Fields only the AI reads, with word limits. ``manner`` and the optional ``offers`` were
added after comparing with hand-written NPC pages (#263)."""
OPTIONAL = {"secret": 30, "offers": 30}
"""Hidden fields the AI may leave out, with word limits."""
FIRST = ("looks", "public_life", "voice", "fighting", "temperament", "wants", "manner")
"""The short sheet of step 1: enough to play the person the same way each time, and their
``wants`` for code. Everything else waits for step 2, once they matter (D-154)."""
LATER = ("past", "core", "moment_of_truth")
"""Step 1 fields that moved to step 2 (D-154). Required there; a sheet saved before D-154
already has them, and those stay as written."""
ROMANCE = (
    "shy and flustered",
    "guarded after an old hurt",
    "already devoted to someone",
    "not interested",
    "open and warm",
    "playful flirt",
    "looking for something steady",
)
ROOTS = (1, 3)
MORE = {"trusted": 40, "likes": 25, "dislikes": 25}
"""Step 2's own fields with word limits; it also writes ``LATER``, ``offers`` and
``romance`` (D-154)."""
LIMITS = {**PUBLIC, **HIDDEN, **OPTIONAL, **MORE}
TEACHES_LIMIT = 30
"""Optional: a skill they are proficient in and would teach (Andreas, #263). ``link``, one more
character's ID, is optional too."""
SHEETS_PER_TURN = 2
"""Most sheets (step 1 or 2) written in one turn, to bound the cost per turn."""

STRING = {"type": "string"}


def words(limit: int) -> JSON:
    """A text field whose word limit the AI is told, so it is not dropped for length."""
    return {"type": "string", "description": f"At most {limit} words."}


LOCAL_KIN = "kin"
"""A place's own kin weights, from the setting pack (D-068)."""


SHEET_SCHEMA: JSON = {
    "type": "object",
    "required": [*FIRST, "roots"],
    "properties": {
        **{k: words(LIMITS[k]) for k in (*FIRST, "secret")},
        "roots": {"type": "array", "items": STRING},
    },
}
STATS = "stats"
"""The game stats the AI picks from the ruleset's lists (#329), checked by the ruleset."""


def sheet_schema(stats: JSON | None) -> JSON:
    """The step 1 schema, with the ruleset's ``stats`` picks when it offers any (#329)."""
    if stats is None:
        return SHEET_SCHEMA
    return {
        **SHEET_SCHEMA,
        "required": [*SHEET_SCHEMA["required"], STATS],
        "properties": {**SHEET_SCHEMA["properties"], STATS: stats},
    }


def stats_deltas(eid: str, attrs: JSON, current: JSON) -> list[StateDelta]:
    """Deltas that set the checked stats; what the record already has stays (a foe sheet's
    skills win over the picks)."""
    deltas = []
    for key, value in attrs.items():
        old = current.get(key)
        if isinstance(old, dict) and isinstance(value, dict):
            value = {**value, **old}
        elif old is not None:
            continue
        deltas.append(StateDelta("set", eid, key, value))
    return deltas


MORE_SCHEMA: JSON = {
    "type": "object",
    "required": [*LATER, *MORE],
    "properties": {
        **{k: words(LIMITS[k]) for k in (*LATER, *MORE, "offers")},
        "teaches": words(TEACHES_LIMIT),
        "link": STRING,
        "romance": {"enum": list(ROMANCE)},
    },
}


def pick_personality(
    dice: Dice, types: Mapping[str, tuple[Personality, ...]] = PERSONALITIES
) -> Personality:
    """A personality type at random, weighted by rarity (D-068); a tier with none is skipped."""
    (roll,) = dice.roll(1, 100, f"{BACKGROUND}personality tier")
    tiers = [(name, top) for name, top in RARITY if types.get(name)]
    tier = next((name for name, top in tiers if roll <= top), tiers[-1][0])
    choices = types[tier]
    (index,) = dice.roll(1, len(choices), f"{BACKGROUND}personality ({tier})")
    return choices[index - 1]


def _person(state: GameState, eid: str, pcs: Collection[str]) -> bool:
    entity = state.entities.get(eid)
    return entity is not None and entity.kind == "character" and eid not in pcs


def need_sheet(state: GameState, pcs: Collection[str]) -> list[str]:
    """Named people in the scene who have no sheet yet and tries left. Unnamed people stay
    thin."""
    return [
        eid
        for eid in state.scene.present
        if _person(state, eid, pcs)
        and SHEET not in state.entities[eid].attrs
        and state.entities[eid].attrs.get(SHEET_TRIES, 0) < MAX_SHEET_TRIES
        and entity_name(state.entities[eid].attrs)
    ]


def need_more(
    before: GameState, after: GameState, pcs: Collection[str], also: Collection[str] = ()
) -> list[str]:
    """People whose sheet gets step 2 now: met again in a later scene (in the scene now but
    not before this turn, with step 1 written on an earlier turn), or named in ``also``."""
    due = []
    for eid in [*after.scene.present, *also]:
        if eid in due or not _person(after, eid, pcs):
            continue
        sheet = after.entities[eid].attrs.get(SHEET)
        if not isinstance(sheet, dict) or sheet.get(STEP) != 1:
            continue
        if after.entities[eid].attrs.get(MORE_TRIES, 0) >= MAX_SHEET_TRIES:
            continue  # a step 2 the AI keeps getting wrong stops costing a call (D-154)
        back = eid not in before.scene.present and sheet.get(WRITTEN, after.turn) < after.turn
        if back or eid in also:
            due.append(eid)
    return due


def _home(state: GameState, eid: str) -> tuple[Entity, ...]:
    place = state.entities[eid].attrs.get(LAST_PLACE) or state.scene.location
    return state.place_chain(place if isinstance(place, str) else None)


def local_kin(state: GameState, eid: str) -> dict[str, int]:
    """The kin weights of the person's place, or of the nearest place around it with any.
    Only whole numbers of 0 or more count, whoever wrote the place."""
    for place in _home(state, eid):
        weights = place.attrs.get(LOCAL_KIN)
        if isinstance(weights, dict):
            good = {k: w for k, w in weights.items() if type(w) is int and w >= 0}
            if good:
                return good
    return {}


def setting_lines(state: GameState, eid: str) -> JSON:
    """What the AI reads before writing a sheet (D-068): the person's place with its
    description and the places around it, then one short line for each saved person and
    faction there, and the IDs a root or link may name."""
    chain = _home(state, eid)
    places = [
        {"id": p.id, "title": entity_title(p.attrs) or p.id, "description": p.place_description}
        for p in chain
    ]
    here = {p.id for p in chain}
    people = {
        other: entity_title(e.attrs) or other
        for other, e in sorted(state.entities.items())
        if other != eid
        and (e.kind == FACTION or (e.kind == "character" and e.attrs.get(LAST_PLACE) in here))
    }
    return {"places": places, "people_and_groups": people}


def _text(data: JSON, key: str, limit: int, required: bool = True) -> str | None:
    value = data.get(key)
    if value is None and not required:
        return None
    if not isinstance(value, str) or not value.strip():
        return f"{key} must be a non-empty text"
    if len(value.split()) > limit:
        return f"{key} is over its {limit} word limit"
    return None


def check_sheet(data: object, state: GameState, eid: str) -> str | None:
    """Why a step 1 sheet can't be saved, or ``None`` (D-068, golden rule 7)."""
    if not isinstance(data, dict):
        return "the sheet is not an object"
    for key in FIRST:
        if reason := _text(data, key, LIMITS[key]):
            return reason
    if reason := _text(data, "secret", OPTIONAL["secret"], required=False):
        return reason
    roots = data.get("roots")
    low, high = ROOTS
    if not isinstance(roots, list) or not low <= len(roots) <= high:
        return f"roots must list {low} to {high} IDs"
    for root in roots:
        if not isinstance(root, str) or root == eid or root not in state.entities:
            return f"root {root!r} is not a saved place, faction or character"
    if len(set(roots)) != len(roots):
        return "roots lists an ID twice"
    return None


def check_more(data: object, state: GameState, eid: str) -> str | None:
    """Why step 2 of a sheet can't be saved, or ``None`` (D-068)."""
    if not isinstance(data, dict):
        return "the sheet is not an object"
    entity = state.entities.get(eid)
    sheet = entity.attrs.get(SHEET) if entity else None
    have = sheet if isinstance(sheet, dict) else {}
    for key in (*LATER, *MORE):  # a field an older sheet has stays, so it isn't needed
        if reason := _text(data, key, LIMITS[key], required=key not in have):
            return reason
    if reason := _text(data, "teaches", TEACHES_LIMIT, required=False):
        return reason
    if reason := _text(data, "offers", OPTIONAL["offers"], required=False):
        return reason
    if data.get("romance") is not None and data["romance"] not in ROMANCE:
        return "romance must be one of the listed attitudes"
    link = data.get("link")
    if link is None:
        return None
    other = state.entities.get(link) if isinstance(link, str) else None
    if other is None or other.kind != "character" or link == eid:
        return f"link {link!r} is not another saved character"
    return None


def description(sheet: JSON) -> str:
    """The text the player sees, from the sheet's public fields."""
    parts = [sheet[k].strip() for k in PUBLIC if k != "temperament"]
    return " ".join([*parts, f"Temperament: {sheet['temperament'].strip()}."])


def sheet_deltas(
    eid: str, data: JSON, seed: JSON, turn: int, current: str | None = None
) -> list[StateDelta]:
    """Deltas that save step 1: the hidden sheet, and a short description from its looks
    only when the person has none (``current``). A person who doesn't matter yet keeps one
    short line (D-152)."""
    keys = (*FIRST, "secret", "roots")
    sheet = {**seed, **{k: data[k] for k in keys if data.get(k) is not None}}
    sheet.update({STEP: 1, WRITTEN: turn})
    deltas = [StateDelta("set", eid, SHEET, sheet)]
    if not current:
        deltas.append(StateDelta("set", eid, "description", shortened(sheet["looks"].strip())))
    return deltas


def more_deltas(eid: str, old: JSON, data: JSON, current: str | None = None) -> list[StateDelta]:
    """Deltas that save step 2: the rest of the sheet (D-154), added without changing what
    step 1 wrote, then a fuller description now the person matters (D-152). The ``current``
    short line stays first, as it may hold a lasting change the sheet's looks and public
    life don't; voice, fighting and temperament follow it. With no current line, all the
    public fields form it."""
    keys = (*LATER, *MORE, "offers", "romance", "teaches", "link")
    added = {k: data[k] for k in keys if data.get(k) is not None}
    old = {**added, **old}  # a sheet saved before D-154 keeps its own past and fighting
    deltas = [StateDelta("set", eid, SHEET, {**old, STEP: 2})]
    if all(isinstance(old.get(k), str) for k in PUBLIC):
        text = description(old)
        if current:  # adds only what the line doesn't hold yet, as an older save may
            more = [old[k].strip() for k in ("voice", "fighting")]
            more.append(f"Temperament: {old['temperament'].strip()}.")
            line = current.strip()
            parts = [line, *(m for m in more if m not in line)]
            text = shortened(" ".join(parts), TEXT_LIMITS["description"])
        deltas.append(StateDelta("set", eid, "description", text))
    return deltas


def sheet_slots(state: GameState, eid: str, seed: JSON, narration: str) -> JSON:
    """Prompt slots for writing a step 1 sheet."""
    entity = state.entities[eid]
    return {
        "person": json.dumps({"id": eid, **entity.attrs}, sort_keys=True),
        "seed": json.dumps(seed, sort_keys=True),
        "setting": json.dumps(setting_lines(state, eid), sort_keys=True),
        "narration": narration,
    }


def more_slots(state: GameState, eid: str, narration: str) -> JSON:
    """Prompt slots for step 2: the person's record and everyone else they could know."""
    entity = state.entities[eid]
    others = {
        other: entity_title(e.attrs) or other
        for other, e in sorted(state.entities.items())
        if e.kind == "character" and other != eid
    }
    return {
        "person": json.dumps({"id": eid, **entity.attrs}, sort_keys=True),
        "characters": json.dumps(others, sort_keys=True),
        "narration": narration,
    }
