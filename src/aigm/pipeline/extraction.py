"""The extract step: checking the extractor's proposals and scene report, and applying them."""

from __future__ import annotations

import itertools
import json
import logging
import re
from collections.abc import Collection, Iterator
from dataclasses import dataclass, replace
from typing import Any

from aigm.core import SCENE_TARGET, DeltaError, Entity, GameState, Scene
from aigm.core.delta import ENTITY_ID, PlaceLinkError
from aigm.core.events import delta_to_json
from aigm.core.names import entity_title
from aigm.core.standing import STANDING
from aigm.core.state import HUNTING, IN_SIGHT_OF, LAST_PLACE, LOOK_ID, SIGHTED
from aigm.pipeline.apply import _apply_checked, _is_place_create
from aigm.ruleset import (
    ALLY,
    FIGHTS_AS,
    FOE_AIM,
    FOE_BREAKS,
    FOE_PURPOSE,
    FOE_WHEN,
    JSON,
    Ruleset,
    StateDelta,
)

log = logging.getLogger("aigm.pipeline.turn")  # one logger for the whole turn, as before

# Extractor output: proposed new facts (D-008), plus rewrites of a character's two texts
# (D-032). Scene changes come separately, as a "scene" report the pipeline turns into
# validated scene deltas. See D-019 and D-021: ``came_along`` is required so
# the model decides who comes along on every turn.
EXTRACTOR_OPS = ("create", "set")
TEXT_LIMITS = {"description": 100, "notes": 200}
"""Word limits of a character's two texts (D-032, D-068): what the player knows, and the
hidden notes only the AI reads. Tuned here after play-tests."""
MINOR_WORDS = 30
"""Word limit of the description of a person who doesn't matter yet: who they are at a
glance (D-152). Their full text comes with step 2 of their sheet (D-068)."""
SHEET = "sheet"
STEP = "step"
HOME = "home"
"""The place a character usually is (issue #231): the extractor may set it to a known place."""
CODE_ONLY = (
    LAST_PLACE,
    "alert",  # a place's alert after noise (D-220)
    "fight_maps",  # the maps a place was fought on (D-249)
    "at",  # a made place's spot on a world map, picked by code (D-217)
    IN_SIGHT_OF,  # what is met at sea (D-246, D-248)
    SIGHTED,
    HUNTING,
    "lead",  # a made place's lead and what was told of it (D-217)
    "lead_area",
    "lead_near",
    "lead_map",
    "lead_found",
    "lead_told",
    "unheard",
    ALLY,
    FIGHTS_AS,
    FOE_WHEN,
    "risen_from",  # a foe that got up under a curse (D-336)
    LOOK_ID,  # a hero's look in the library (D-358)
    "was_hero",  # a fallen hero another took over from (D-336)
    "withdrawn",  # a place's foe that is gone until its hours return (D-335)
    FOE_PURPOSE,
    FOE_BREAKS,
    FOE_AIM,
    "founder",
    "captain",  # a captain with a life of their own (D-364)
    "works",  # what is being built together at a place (D-364)
    "sheet",
    "sheet_tries",
    "more_tries",
    "knows_player",
    "relationship",
    "remembers",
    "shared",  # what they went through with the heroes (D-375)
    "companion",
    "companionship",
    "stays",
    "promises",
    "standing",
    "past_goals",
    "crimes",
    "borrowed",
    "item_pasts",  # where things came from (D-380)
    "believes",
    "past_wants",
    "talk",
    "bonds",
    "bond_scene",
    "treasure",
    "specials",
    "traps",
    "law",
    "market",
    "traded",
    "tasks",
    "in_the_way",
    "order_round",
    "last_day",
    "errand",
    "misled",
    "player_facts",
    "nation_flag",
    "nation_knows",
    "prices_on_heads",  # what nations settle about heads, letters and war (D-376)
    "letters_of_marque",
    "at_war",
)
"""Fields only code writes: the last known place, a place's treasure cards (D-134),
a faction's founder, a person's sheet, an errand they are away on (D-149),
what they know about the player, how they feel about them, whether and how they travel
with the party, and the promises between them and the player (D-032, D-059, D-067, D-068,
D-070, D-079), and a group's standing with the player and its past goals (D-080),
and a place's crimes (D-083), who keeps its law (D-143) and its tasks (D-145),
a companion's last ordered fight round (D-146), the day someone was last with the party
(D-147),
what a character borrowed (D-087)
what they believe after the player lied (D-088),
a person's past wants (D-089)
and what a place says about the player (D-090), and the bonds between player
characters (D-102), and the nation whose flag a ship flies and whether it knows that the
party beat the ship (D-256)."""
EXTRACTOR_SCHEMA: JSON = {
    "type": "object",
    "required": ["deltas", "scene", "happened"],
    "properties": {
        "happened": {
            "type": "string",
            "description": "One plain line, at most 30 words: what happened in this "
            "narration and how things stand as it ends (D-194).",
        },
        "scene": {
            "type": "object",
            "required": ["came_along", "shown"],
            "properties": {
                "location": {"type": "string"},
                "came_along": {"type": "array", "items": {"type": "string"}},
                "arrived": {"type": "array", "items": {"type": "string"}},
                "left": {"type": "array", "items": {"type": "string"}},
                "shown": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["id", "label", "count"],
                        "properties": {
                            "id": {"type": "string"},
                            "label": {"type": "string"},
                            "count": {"type": "integer"},
                        },
                    },
                },
            },
        },
        "deltas": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["op", "target", "path", "value"],
                "properties": {
                    "op": {"enum": list(EXTRACTOR_OPS)},
                    "target": {"type": "string"},
                    "path": {"type": "string"},
                    "value": {},
                },
            },
        },
    },
}


@dataclass(frozen=True)
class DroppedDelta:
    """An extractor proposal that was not applied, and why."""

    proposal: Any
    reason: str


_NOT_JSON = object()


def _extractor_output(text: str, dropped: list[DroppedDelta]) -> Any:
    try:
        return json.loads(text)
    except (json.JSONDecodeError, RecursionError):  # too deeply nested to parse
        log.warning("extractor output is not JSON; no facts extracted: %r", text)
        dropped.append(DroppedDelta(text, "extractor output is not JSON"))
        return _NOT_JSON


def _proposals(data: Any, dropped: list[DroppedDelta]) -> list[Any]:
    if data is _NOT_JSON:
        return []  # already reported
    if not isinstance(data, dict) or not isinstance(data.get("deltas"), list):
        log.warning("extractor output has no deltas list: %r", data)
        dropped.append(DroppedDelta(data, "extractor output has no deltas list"))
        return []
    return data["deltas"]


def _parse_delta(proposal: Any) -> tuple[StateDelta | None, str | None]:
    if not isinstance(proposal, dict):
        return None, "not an object"
    op, target, path = proposal.get("op"), proposal.get("target"), proposal.get("path", "")
    if op not in EXTRACTOR_OPS:
        return None, f"op {op!r} not allowed for the extractor"
    if not isinstance(target, str) or not target or not isinstance(path, str):
        return None, "target and path must be strings"
    value = proposal.get("value")
    if path == "name" and _placeholder(value):
        return None, "a name is words the story gave, not a placeholder"
    if not path and isinstance(value, dict) and _placeholder(value.get("name")):
        value = {k: v for k, v in value.items() if k != "name"}  # keep the rest of them
    return StateDelta(op, target, path, value), None


def _placeholder(name: object) -> bool:
    """A model's stand-in where a name goes, such as ``__skip__``: an underscore or no
    letter at all. People with no name yet go by their label (D-025)."""
    return isinstance(name, str) and ("_" in name or not any(c.isalpha() for c in name))


def check_extracted(
    delta: StateDelta,
    state: GameState,
    pcs: Collection[str],
    player_input: str = "",
    arriving: Collection[str] = (),
    narration: str = "",
) -> str | None:
    """Why an extractor proposal breaks the D-032 rules, or ``None`` when it may apply.

    Beyond adding new things, the extractor may only replace ``description`` and ``notes``
    of an existing non-player character, each within its word limit. A new character's
    texts keep the same limits, and fields code keeps (the last known place) are never
    the extractor's to write. Factions follow D-059 (``_check_faction``).
    """
    value = delta.value
    entity = state.entities.get(delta.target)
    if reason := _name_taken(delta, state):
        return reason
    for kind in (JOB, APPOINTMENT):
        if (entity is not None and entity.kind == kind) or (
            not delta.path and isinstance(value, dict) and value.get("kind") == kind
        ):
            return f"{kind}s are kept by code; report them in the {kind} lists"
    if (entity is not None and entity.kind == FACTION) or (
        not delta.path and isinstance(value, dict) and value.get("kind") == FACTION
    ):
        return _check_faction(delta, state, player_input, arriving, narration)
    home: object = None
    if delta.op == "set" and (place := state.entities.get(delta.target)) is not None:
        if place.kind == "place":
            return _check_place_rewrite(delta, place.attrs)
    if delta.path.split(".")[0] == "beyond" and delta.target in state.entities:
        return "whether a place is beyond the map is set when it is made (D-141)"
    if delta.op == "set":
        entity = state.entities.get(delta.target)
        if delta.path not in (*TEXT_LIMITS, HOME):
            return "the extractor may only rewrite a character's description, notes or home"
        if entity is None or entity.kind != "character" or delta.target in pcs:
            return "only an existing non-player character's texts can be rewritten"
        texts = {delta.path: value} if delta.path in TEXT_LIMITS else {}
        home = value if delta.path == HOME else None
    elif delta.path:
        if delta.path.split(".")[0] in CODE_ONLY:
            return f"{delta.path!r} is kept by code"
        entity = state.entities.get(delta.target)
        if entity is not None and delta.path.split(".")[0] == "items":
            # Carried items too: the items list checks who has what (golden rule 7).
            return f"items {entity.kind}s hold are kept by code; report them in the items list"
        is_character = entity is not None and entity.kind == "character"
        texts = {delta.path: value} if is_character and delta.path in TEXT_LIMITS else {}
        home = value if is_character and delta.path == HOME else None
    elif isinstance(value, dict):
        if CODE_ONLY_KEYS & value.keys():
            return "a new entity can't set fields kept by code"
        if value.get("kind") == "place" and "items" in value:
            return "items left at a place are kept by code; report them in the items list"
        texts = {k: value[k] for k in TEXT_LIMITS if k in value}
        home = value.get(HOME)
        if value.get("kind") != "character":
            texts, home = {}, None
    else:
        texts = {}
    if home is not None:
        place = state.entities.get(home) if isinstance(home, str) else None
        if place is None or place.kind != "place":
            return "home must be the ID of a known place"
    for path, text in texts.items():
        if not isinstance(text, str) or not text.strip():
            return f"{path} must be a non-empty text"
        if len(text.split()) > TEXT_LIMITS[path]:
            return f"{path} is over its {TEXT_LIMITS[path]} word limit; the old text stays"
    return None


def matters(attrs: JSON) -> bool:
    """Whether a person has started to matter: their sheet has step 2, or they travel with
    the party, sheet or not (D-068, D-152)."""
    sheet = attrs.get(SHEET)
    return attrs.get("companion") is True or (isinstance(sheet, dict) and sheet.get(STEP, 1) >= 2)


def shortened(text: str, limit: int = MINOR_WORDS) -> str:
    """The whole sentences of ``text`` that fit in ``limit`` words; the first ``limit`` words
    and an ellipsis when even its first sentence is longer, or when the sentences that fit
    are a stray word such as "Dr." (D-152)."""
    if len(text.split()) <= limit:
        return text
    kept: list[str] = []
    for sentence in re.split(r"(?<=[.!?])\s+", text.strip()):
        if len(kept) + len(sentence.split()) > limit:
            break
        kept += sentence.split()
    if len(kept) < 3:
        return " ".join(text.split()[:limit]).rstrip(",;:") + "…"
    return " ".join(kept)


def short_description(delta: StateDelta, state: GameState) -> StateDelta:
    """A checked extractor delta with the description of a person who doesn't matter yet
    cut to ``MINOR_WORDS`` (D-152). Other deltas are returned unchanged."""
    entity = state.entities.get(delta.target)
    if delta.path == "description" and isinstance(delta.value, str):
        if entity is not None and entity.kind == "character" and not matters(entity.attrs):
            return replace(delta, value=shortened(delta.value))
    elif not delta.path and isinstance(delta.value, dict) and entity is None:
        text = delta.value.get("description")
        if delta.value.get("kind") == "character" and isinstance(text, str):
            return replace(delta, value={**delta.value, "description": shortened(text)})
    return delta


PLACE_LIMIT = 60
"""Word limit of a place's description (D-030)."""
PLACE_FIXED = ("scale", "inside", "beyond", "name", "label", "items")


def _check_place_rewrite(delta: StateDelta, attrs: JSON) -> str | None:
    """A place's ``description``, or one of its existing text details, may be rewritten
    after a lasting change (D-086). Its place in the world and its names stay."""
    path = delta.path
    if path in PLACE_FIXED or path.split(".")[0] in CODE_ONLY:
        return f"a place's {path or 'record'} can't be rewritten"
    if path != "description" and not isinstance(attrs.get(path), str):
        return "only a place's description or an existing text detail can be rewritten"
    if not isinstance(delta.value, str) or not delta.value.strip():
        return f"{path} must be a non-empty text"
    if path == "description" and len(delta.value.split()) > PLACE_LIMIT:
        return f"description is over its {PLACE_LIMIT} word limit; the old text stays"
    return None


def _name_taken(delta: StateDelta, state: GameState) -> str | None:
    """A new character name must not be one another character already has (D-068)."""
    entity = state.entities.get(delta.target)
    value = delta.value
    if delta.op == "create" and not delta.path and isinstance(value, dict):
        name = value.get("name") if value.get("kind") == "character" else None
    elif delta.op == "create" and delta.path == "name":
        name = value if entity is not None and entity.kind == "character" else None
    else:
        return None
    if not isinstance(name, str) or not name.strip():
        return None
    for eid, other in state.entities.items():
        taken = other.attrs.get("name")
        if (
            eid != delta.target
            and other.kind == "character"
            and isinstance(taken, str)
            and taken.strip().casefold() == name.strip().casefold()
        ):
            return f"the name {name!r} is already taken by {eid!r}; reuse that ID if it is them"
    return None


CODE_ONLY_KEYS = frozenset(CODE_ONLY)
FACTION = "faction"
JOB = "job"
APPOINTMENT = "appointment"
"""Something set for a later time on the game clock, kept by code (D-084)."""
"""A job someone offered the party, written only by code (D-064, ``pipeline.jobs``)."""
FACTION_LIMIT = 100
"""Word limit of a faction's description (D-059). Tuned here after play-tests."""
FOUNDER = "founder"
"""The player character who founded a faction, set by code (D-059)."""
GOAL_LIMIT = 20
"""Word limit of a group's goal (D-080): what it wants now, for the narrator to use."""
FACTION_KEYS = frozenset({"kind", "name", "description", "goal", "members", "founded"})
FOUNDED = "founded"
"""Set to true on a new faction the player founds (D-059), not one they mention (D-080)."""


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.casefold())


def _names(name: str, text: str) -> bool:
    """Whether ``text`` contains ``name`` as whole words, ignoring case and punctuation."""
    want, have = _words(name), _words(text)
    return bool(want) and any(
        have[i : i + len(want)] == want for i in range(len(have) - len(want) + 1)
    )


def world_faction(entity: Entity) -> bool:
    """A group the story named (D-080), as opposed to one the player founded (D-059)."""
    return entity.kind == FACTION and STANDING in entity.attrs


def _check_faction(
    delta: StateDelta,
    state: GameState,
    player_input: str,
    arriving: Collection[str],
    narration: str = "",
) -> str | None:
    """A new faction is either the player's own, founded and named in their input this
    turn (D-059), or a group in the world: named in the narration, with a ``goal`` and at
    least one saved character shown to belong to it (D-080). Then only its ``description``,
    ``goal`` (within their limits) and ``members`` change. A character joins the player's
    faction only if they are present; a group in the world may list any saved character.
    Anyone may be dropped."""
    value = delta.value
    world = False
    if delta.op == "create" and not delta.path:
        if delta.target in state.entities:
            return "that faction already exists"
        if not isinstance(value, dict) or value.keys() - FACTION_KEYS:
            return f"a faction keeps only {', '.join(sorted(FACTION_KEYS - {'kind'}))}"
        name = value.get("name")
        if not isinstance(name, str) or not name.strip():
            return "a new faction needs a name"
        if value.get(FOUNDED) is True:
            if not _names(name, player_input):
                return "only a faction the player founds and names this turn can be founded"
        elif _names(name, narration):
            world = True
            if not value.get("members"):
                return "a group in the world needs at least one saved member"
            if "goal" not in value:
                return "a group in the world needs a goal: what it wants now"
        else:
            return "a group in the world must be named in the narration"
        if world and any(
            e.kind == FACTION and _words(str(e.attrs.get("name", ""))) == _words(name)
            for e in state.entities.values()
        ):
            return "that faction already exists"
        fields = {k: v for k, v in value.items() if k in ("description", "goal", "members")}
        joined: Collection[str] = ()
    elif delta.target not in state.entities:
        return "there is no such faction"
    elif not ({FOUNDER, STANDING} & state.entities[delta.target].attrs.keys()):
        return "an old faction entry is left as it is"
    elif delta.op == "set" and delta.path in ("description", "goal", "members"):
        fields = {delta.path: value}
        joined = state.entities[delta.target].attrs.get("members", [])
        world = world_faction(state.entities[delta.target])
    else:
        return "the extractor may only change a faction's description, goal or members"
    if "description" in fields:
        text = fields["description"]
        if not isinstance(text, str) or not text.strip():
            return "description must be a non-empty text"
        if len(text.split()) > FACTION_LIMIT:
            return f"description is over its {FACTION_LIMIT} word limit; the old text stays"
    if "goal" in fields:
        goal = fields["goal"]
        if not isinstance(goal, str) or not 0 < len(goal.split()) <= GOAL_LIMIT:
            return f"goal must be one line of at most {GOAL_LIMIT} words"
    if "members" in fields:
        members = fields["members"]
        if not isinstance(members, list) or not all(isinstance(m, str) for m in members):
            return "members must be a list of character IDs"
        if len(set(members)) != len(members):
            return "members lists a character twice"
        for eid in members:
            if eid in joined:
                continue
            member = state.entities.get(eid)
            if member is None or member.kind != "character":
                return f"{eid!r} is not a known character"
            if world:
                if member.attrs.get("dead") is True:
                    return f"{eid!r} is dead"
            elif eid not in state.scene.present and eid not in arriving:
                return f"{eid!r} isn't here to join"
    return None


def founded(delta: StateDelta, founder: str) -> StateDelta:
    """A checked new faction with what code keeps: its founder, the acting player character,
    when the player founded it (D-059); otherwise a neutral standing (D-080)."""
    if delta.op == "create" and not delta.path and isinstance(delta.value, dict):
        if delta.value.get("kind") == FACTION:
            value = {k: v for k, v in delta.value.items() if k != FOUNDED}
            kept = {FOUNDER: founder} if delta.value.get(FOUNDED) is True else {}
            return StateDelta(
                delta.op, delta.target, "", {**value, **(kept or {STANDING: {"score": 0}})}
            )
    return delta


PAST_GOALS = "past_goals"
"""A group's goals it reached or gave up, oldest first, kept by code (D-080)."""


def goal_history(delta: StateDelta, state: GameState, turn: int) -> StateDelta | None:
    """When a checked ``set`` gives a faction a new goal, the old one goes to its history."""
    entity = state.entities.get(delta.target)
    if delta.op != "set" or delta.path != "goal" or entity is None or entity.kind != FACTION:
        return None
    old = entity.attrs.get("goal")
    if not isinstance(old, str) or old == delta.value:
        return None
    past = entity.attrs.get(PAST_GOALS)
    rows = past if isinstance(past, list) else []
    return StateDelta("set", delta.target, PAST_GOALS, [*rows, {"goal": old, "turn": turn}])


def faction_upkeep(state: GameState) -> list[StateDelta]:
    """Kept factions lose members who have died or no longer exist (D-059, D-080)."""
    deltas = []
    for eid, entity in sorted(state.entities.items()):
        if entity.kind != FACTION or not ({FOUNDER, STANDING} & entity.attrs.keys()):
            continue
        members = entity.attrs.get("members", [])
        if not isinstance(members, list):
            continue  # never saved by the checks above; left as it is
        alive = [
            m
            for m in members
            if (member := state.entities.get(m)) is not None
            and member.attrs.get("dead") is not True
        ]
        if alive != members:
            deltas.append(StateDelta("set", eid, "members", alive))
    return deltas


def player_factions(state: GameState) -> str:
    """Narrator context: the factions the player founded (D-059). Story only, no dice."""
    lines = []
    for entity in state.entities.values():
        if entity.kind != FACTION or FOUNDER not in entity.attrs:
            continue
        members = [
            entity_title(state.entities[m].attrs) or m
            for m in entity.attrs.get("members", [])
            if m in state.entities
        ]
        line = f"- {entity.attrs.get('name', entity.id)}"
        if members:
            line += f" (members: {', '.join(members)})"
        if entity.attrs.get("description"):
            line += f": {entity.attrs['description']}"
        lines.append(line)
    return "\nThe player's factions, for the story only:\n" + "\n".join(lines) if lines else ""


def last_place_deltas(state: GameState, pcs: Collection[str]) -> list[StateDelta]:
    """Code keeps each character's last known place (D-032): everyone present is where the
    player is. Characters left behind keep the place they were left in. Player characters
    are always where the scene is, so they need none."""
    here = state.scene.location
    if here is None:
        return []
    return [
        StateDelta("set", eid, LAST_PLACE, here)
        for eid in state.scene.present
        if eid not in pcs
        and (entity := state.entities.get(eid)) is not None
        and entity.kind == "character"
        and entity.attrs.get(LAST_PLACE) != here
    ]


def retired(attrs: JSON) -> bool:
    """Whether someone is a captain who left the sea for good (D-364): nobody meets them any
    more."""
    captain = attrs.get("captain")
    return isinstance(captain, dict) and bool(captain.get("gone"))


def usual_here(state: GameState, pcs: Collection[str]) -> list[str]:
    """Characters whose home is where the player is but who aren't in the scene (#231)."""
    here = state.scene.location
    if here is None:
        return []
    return [
        eid
        for eid, entity in sorted(state.entities.items())
        if entity.kind == "character"
        and entity.attrs.get(HOME) == here
        and eid not in state.scene.present
        and eid not in pcs
        and entity.attrs.get("dead") is not True
        and not retired(entity.attrs)
    ]


def usually_here_brief(state: GameState, pcs: Collection[str]) -> str:
    """Narrator context: who usually is at this place, apart from who is present (#231)."""
    people = [
        f"{entity_title(state.entities[eid].attrs) or eid} ({eid})"
        for eid in usual_here(state, pcs)
    ]
    if not people:
        return ""
    return (
        f"\nPeople who usually are here, at their own business, but are not in the scene yet: "
        f"{', '.join(people)}. They may be seen or heard nearby. They are within reach only "
        "when the brief lists them as new in the scene this turn."
    )


def dead_here(state: GameState, pcs: Collection[str]) -> list[str]:
    """The dead whose home is where the player is or what it lies in: its description may
    still have them at work there (D-343)."""
    chain = {p.id for p in state.place_chain(state.scene.location)}
    return [
        entity_title(entity.attrs) or eid
        for eid, entity in sorted(state.entities.items())
        if entity.kind == "character"
        and entity.attrs.get("dead") is True
        and entity.attrs.get(HOME) in chain
        and eid not in pcs
    ]


def extractor_entities(
    state: GameState, found: Collection[str], leads: Collection[str] = ()
) -> JSON:
    """What the extractor sees of the world (D-032): full records for the characters
        present, the current place chain and the records memory search ``found``; every other
        entity is one short line, its name or label, so the input doesn't grow with every
        character ever met. Only what the extractor can use is sent (D-151): no map positions,
        only the sheet fields it reads, and no lines for places outside the player's region,
        which memory search still finds by name, nor for people last seen at such a place
    (D-207). ``leads`` are the saved places the party's
        leads go to (D-177): full records, with short lines for the rest of their region, so a
        move there reuses the pack's place instead of making up a new one."""
    full = set(state.scene.present) | {p.id for p in state.place_chain(state.scene.location)}
    full |= (
        set(found)
        | set(leads)
        | set(usual_here(state, ()))
        | {
            eid
            for eid, e in state.entities.items()
            if e.kind == FACTION and {FOUNDER, STANDING} & e.attrs.keys()
        }
        | {eid for eid, e in state.entities.items() if e.kind in (JOB, APPOINTMENT)}
        | {eid for eid, e in state.entities.items() if e.kind == "place" and "crimes" in e.attrs}
    )
    far = _far_places(state, leads)
    far |= _far_people(state, far)
    known = state.to_json()["entities"]
    return {
        eid: _for_extractor(record) if eid in full else _short_line(record)
        for eid, record in sorted(known.items())
        if record.get("kind") != "captains"  # no model is shown those nobody has met (D-371)
        and (record.get("kind") != JOB or record.get("status") in ("offered", "accepted"))
        and (record.get("kind") != APPOINTMENT or record.get("status") == "open")
        and (eid in full or eid not in far)
    }


def _far_people(state: GameState, far: set[str]) -> set[str]:
    """Characters last seen at one of the ``far`` places, or, never seen anywhere, whose
    home is one (D-207). Memory search still finds them by name; someone with no known
    place keeps their line."""
    return {
        eid
        for eid, e in state.entities.items()
        if e.kind == "character" and e.attrs.get(LAST_PLACE, e.attrs.get(HOME)) in far
    }


EXTRACTOR_SHEET = ("wants", "secret", "step")
"""The sheet fields the extractor's prompt refers to (D-151); the rest are the narrator's.
``step`` tells it whether the person matters yet, so how long their description may be
(D-152)."""


def _for_extractor(record: JSON) -> JSON:
    # Memories grow with the campaign, and the extractor has no use for them (D-375).
    left_out = ("position", LOOK_ID, "works", "captain", "remembers", "shared", "item_pasts")
    shown = {k: v for k, v in record.items() if k not in left_out}
    sheet = shown.get("sheet")
    if isinstance(sheet, dict):
        shown["sheet"] = {k: sheet[k] for k in EXTRACTOR_SHEET if k in sheet}
    return shown


def _far_places(state: GameState, leads: Collection[str] = ()) -> set[str]:
    """Places outside the broadest region around the player and around each of ``leads``;
    none when the player is in no region."""

    def broadest(eid: str | None) -> str | None:
        regions = [p.id for p in state.place_chain(eid) if p.scale == "region"]
        return regions[-1] if regions else None

    near = {broadest(state.scene.location)}
    if near == {None}:
        return set()
    near |= {broadest(site) for site in leads}
    near.discard(None)
    return {
        eid
        for eid, e in state.entities.items()
        if e.kind == "place" and not near & {p.id for p in state.place_chain(eid)}
    }


def _short_line(record: JSON) -> str:
    kind = record.get("kind", "thing")
    title = entity_title(record)
    return f"{kind}: {title}" if title else kind


def _parents_first(
    parsed: list[tuple[Any, StateDelta | None, str | None]], state: GameState
) -> Iterator[tuple[Any, StateDelta | None, str | None]]:
    """Pull proposed parents ahead of their children and preserve other proposal order."""
    creates: dict[str, int] = {}
    for index, (_, delta, _) in enumerate(parsed):
        if delta is not None and _is_place_create(delta) and delta.target not in state.entities:
            creates.setdefault(delta.target, index)
    remaining = set(range(len(parsed)))
    for start in range(len(parsed)):
        chain = []
        seen = set()
        index = start
        while index in remaining and index not in seen:
            chain.append(index)
            seen.add(index)
            _, delta, _ = parsed[index]
            parent = (
                delta.value.get("inside") if delta is not None and _is_place_create(delta) else None
            )
            if not isinstance(parent, str) or parent not in creates:
                break
            index = creates[parent]
        # A cycle leaves a link to a parent that hasn't been created. Core rejects
        # that link, so extraction can retry the place with the normal defaults.
        for index in reversed(chain):
            remaining.remove(index)
            yield parsed[index]


MISSING_CAME_ALONG = "scene 'came_along' missing or invalid on a move"


@dataclass(frozen=True)
class SceneReport:
    """The extractor's checked ``scene`` object. See D-019 and D-021."""

    raw: Any
    location: str | None
    arrived: list[str]
    left: list[str]
    came_along: list[str] | None
    """Present characters who move with the player; ``None`` if missing or invalid."""


def _scene_report(report: Any, dropped: list[DroppedDelta]) -> SceneReport | None:
    """Check the shape of the extractor's ``scene`` object. See D-019 and D-021.

    A missing or invalid ``came_along`` becomes ``None``; the caller reports it
    only when the player moved, since it changes nothing otherwise.
    """
    if report is None:
        return None
    if not isinstance(report, dict):
        dropped.append(DroppedDelta(report, "scene report is not an object"))
        return None
    location = report.get("location") or None
    if location is not None and not isinstance(location, str):
        dropped.append(DroppedDelta(report, "scene 'location' is not an ID"))
        location = None
    lists: list[list[str]] = []
    for key in ("arrived", "left"):
        value = report.get(key) or []
        if not _is_id_list(value):
            dropped.append(DroppedDelta(report, f"scene {key!r} is not a list of IDs"))
            value = []
        lists.append(list(dict.fromkeys(v for v in value if v)))
    came_along = report.get("came_along")
    came = list(dict.fromkeys(v for v in came_along if v)) if _is_id_list(came_along) else None
    return SceneReport(report, location, lists[0], lists[1], came)


def _is_id_list(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def _presence_deltas(
    before: Scene,
    now: Scene,
    report: SceneReport,
    pcs: Collection[str],
    companions: Collection[str] = (),
) -> list[StateDelta]:
    """Who joins and leaves the scene, given the scene ``now`` (after any move).

    People stay until they leave (``left``) or the location changes. A move
    keeps the player, the ``companions`` code says travel along (D-158), those in
    ``came_along`` and anyone present who is also listed in ``arrived``; everyone
    else is left behind. If ``came_along`` is
    missing or invalid, only ``arrived`` counts, as in D-019. The player never
    arrives or leaves, and neither does any other player character. IDs that aren't
    entities are rejected when the delta is applied. See D-019 and D-021.
    """
    arrived, left = report.arrived, report.left
    moved = now.location != before.location
    coming = set(arrived) | set(report.came_along or []) | set(companions)
    present = list(now.present)
    deltas: list[StateDelta] = []
    for eid in now.present:
        if eid in pcs:
            continue
        if eid in left or (moved and eid not in coming):
            deltas.append(StateDelta("remove", SCENE_TARGET, "present", eid))
            present.remove(eid)
    for eid in arrived:
        if eid not in present and eid not in left and eid != now.location and eid not in pcs:
            deltas.append(StateDelta("add", SCENE_TARGET, "present", eid))
            present.append(eid)
    return deltas


SHOWN_MAX = 12
"""The most alike beings one ``shown`` entry stands for (issue #725)."""
LABEL_WORDS = 8


def shown_deltas(
    raw: Any, state: GameState, pcs: Collection[str], fresh: Collection[str] = ()
) -> tuple[list[StateDelta], list[DroppedDelta]]:
    """Everyone the narration shows with the player, put in the scene by code (issue #725,
    D-182), so the player can always act on them.

    Each entry of the scene report's ``shown`` names a character: an existing one, or a new
    one that code creates with its ``label`` when the extractor didn't. A ``count`` above 1
    stands for a group of alike beings first met this turn (not in the game before it, or
    in ``fresh``): code makes ``<id>_2`` and on, like the first.
    """
    rows = raw.get("shown") if isinstance(raw, dict) else None
    if rows is None:
        return [], []
    if not isinstance(rows, list):
        return [], [DroppedDelta(raw, "scene 'shown' is not a list")]
    deltas: list[StateDelta] = []
    bad: list[DroppedDelta] = []
    present = set(state.scene.present)
    left = raw.get("left") if isinstance(raw.get("left"), list) else []
    made: dict[str, JSON] = {}
    expanded: set[str] = set()
    # IDs the report names itself are never handed to a group's extra members.
    named = {r.get("id") for r in rows if isinstance(r, dict) and isinstance(r.get("id"), str)}
    for row in rows:
        eid = row.get("id") if isinstance(row, dict) else None
        count = row.get("count", 1) if isinstance(row, dict) else 1
        label = row.get("label") if isinstance(row, dict) else None
        label = " ".join(label.split()[:LABEL_WORDS]) if isinstance(label, str) else ""
        if not isinstance(eid, str) or not ENTITY_ID.fullmatch(eid) or eid == state.scene.location:
            bad.append(DroppedDelta(row, "a shown being needs a character ID"))
            continue
        if type(count) is not int or count < 1:
            count = 1
        entity = state.entities.get(eid)
        if eid in pcs or (entity is not None and entity.kind != "character"):
            if eid not in pcs:
                bad.append(DroppedDelta(row, "only a character can be shown"))
            continue
        if eid in left or (entity is not None and entity.attrs.get("dead") is True):
            continue  # the report says they left: that wins
        if entity is None and eid not in made:
            if not label:
                bad.append(DroppedDelta(row, "a new shown being needs a label"))
                continue
            made[eid] = {"kind": "character", "label": label}
            deltas.append(StateDelta("create", eid, "", made[eid]))
        attrs = entity.attrs if entity is not None else {}
        like: JSON = {"kind": "character", "label": label or str(attrs.get("label") or "")}
        if isinstance(attrs.get("description"), str):
            like["description"] = attrs["description"]
        # Only a being first met this turn is expanded into a group. Once made, each
        # member is its own character, listed by its own ID.
        new = (entity is None or eid in fresh) and eid not in expanded
        expanded.add(eid)  # a repeated entry never makes the group bigger
        ids = [eid]
        # Never someone else's ID, and always within the 64-character limit.
        free = (f"{eid[: 63 - len(str(n))]}_{n}" for n in itertools.count(2))
        while new and like["label"] and len(ids) < min(count, SHOWN_MAX):
            other = next(
                o for o in free if o not in state.entities and o not in made and o not in named
            )
            made[other] = like
            deltas.append(StateDelta("create", other, "", like))
            ids.append(other)
        for other in ids:
            known = state.entities.get(other)
            if other in present or other in left:
                continue
            if known is not None and known.attrs.get("dead") is True:
                continue
            if known is not None or other in made:
                present.add(other)
                deltas.append(StateDelta("add", SCENE_TARGET, "present", other))
    return deltas, bad


def _apply_extracted(
    ruleset: Ruleset, state: GameState, delta: StateDelta, dropped: list[DroppedDelta]
) -> tuple[GameState, StateDelta]:
    try:
        return _apply_checked(ruleset, state, delta), delta
    except PlaceLinkError as exc:
        if not _is_place_create(delta) or "inside" not in delta.value:
            raise
        # Keep the new place and apply the usual defaults without the bad link.
        value = dict(delta.value)
        link = StateDelta("create", delta.target, "inside", value.pop("inside"))
        log.warning("turn %d: dropped extracted place link %r: %s", state.turn, link, exc)
        dropped.append(DroppedDelta(delta_to_json(link), str(exc)))
        repaired = replace(delta, value=value)
        return _apply_checked(ruleset, state, repaired), repaired


def _apply_scene(
    ruleset: Ruleset,
    state: GameState,
    deltas: list[StateDelta],
    turn: int,
    extracted: list[StateDelta],
    dropped: list[DroppedDelta],
) -> GameState:
    """Apply scene deltas one by one; keep those that pass, drop and log the rest."""
    for delta in deltas:
        try:
            state = _apply_checked(ruleset, state, delta)
        except DeltaError as exc:
            log.warning("turn %d: dropped scene change %r: %s", turn, delta, exc)
            dropped.append(DroppedDelta(delta_to_json(delta), str(exc)))
        else:
            extracted.append(delta)
    return state
