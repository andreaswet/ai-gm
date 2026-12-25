"""What the intent model and the narrator are sent: the scene, memory and entity lines."""

from __future__ import annotations

import json
import re
from collections.abc import Collection, Sequence
from dataclasses import replace

from aigm.core import (
    LABEL_KEY,
    NAME_KEY,
    Entity,
    Event,
    GameState,
    NarratorInput,
    display_name,
    entity_label,
    entity_name,
    entity_title,
    estimate_tokens,
)
from aigm.core.state import IN_SIGHT_OF, KIND_KEY, LOOK_ID, SIGHTED
from aigm.llm import Message
from aigm.memory import EntityRecord, EventRecord, RetrievedMemory
from aigm.pipeline.deeds import REMEMBERS, SHOWN
from aigm.pipeline.extraction import retired
from aigm.pipeline.story import capped
from aigm.pipeline.tasks import TASKS
from aigm.ruleset import JSON, StateDelta


def _overlay(memory: RetrievedMemory, before: GameState, after: GameState) -> RetrievedMemory:
    """Show the narrator this turn's resolved entities instead of their stored copies.

    Memory is only written at the end of the turn, so retrieved records are
    pre-turn. Entities the turn changed are replaced with their current state,
    removed ones are dropped, and present ones missing from memory are added.
    """
    turn = after.turn

    def current(record: EntityRecord) -> EntityRecord | None:
        eid = record.entity.id
        if eid not in after.entities:
            return None if eid in before.entities else record
        entity = after.entities[eid]
        if eid in before.entities and before.entities[eid] == entity:
            return record
        return EntityRecord(entity, turn)

    scene = [r for r in map(current, memory.scene_entities) if r is not None]
    seen = {r.entity.id for r in scene}
    wanted = [*after.scene.present, *([after.scene.location] if after.scene.location else [])]
    for eid in sorted(set(wanted) - seen):
        if eid in after.entities:
            scene.append(EntityRecord(after.entities[eid], turn))
    hits: list[EventRecord | EntityRecord] = []
    for hit in memory.hits:
        updated = hit if isinstance(hit, EventRecord) else current(hit)
        if updated is not None:
            hits.append(updated)
    return RetrievedMemory(tuple(scene), tuple(hits))


def _scene_places(state: GameState) -> tuple[tuple[Entity, ...], tuple[Entity, ...]]:
    chain = state.place_chain(state.scene.location)
    location = next((place for place in chain if place.scale == "location"), None)
    inside = state.places_inside(location.id) if location else ()
    return chain, (*inside, *state.places_in_sight(chain))


def _render_scene(
    state: GameState,
    board: str | None = None,
    *,
    opening: bool = False,
    hunting: Collection[str] = (),
) -> str:
    """The scene as JSON for a prompt; ``board`` is the fight board as text (D-120).

    The scene's summary is the adventure's opening text, so it goes out only when
    ``opening`` is set: on turn 1, the turn that plays the opening (#321).
    """
    scene = state.scene
    chain, nearby = _scene_places(state)

    def place_ref(place: Entity, *, describe: bool = False) -> JSON:
        ref = {
            "id": place.id,
            "title": entity_title(place.attrs) or place.id,
            "scale": place.scale,
        }
        if describe and (description := place.place_description) is not None:
            ref["description"] = description
        return ref

    def seen(place: Entity) -> JSON:
        """What it does, in words: a ship at sea, on its way or alongside."""
        if at := place.attrs.get(SIGHTED):
            return {"seen": at["seen"]}
        holds = "alongside, and won't let the party's ship sail on"
        return {"seen": holds} if place.id in hunting else {}

    in_sight = [
        {**place_ref(place), **seen(place)} for place in nearby if IN_SIGHT_OF in place.attrs
    ]
    return json.dumps(
        {
            "location": scene.location,
            "place_chain": [place_ref(place, describe=True) for place in chain],
            "places_inside_location": [
                place_ref(place) for place in nearby if IN_SIGHT_OF not in place.attrs
            ],
            **({"places_in_sight": in_sight} if in_sight else {}),
            "present": scene.present,
            **({"summary": scene.summary} if opening and scene.summary else {}),
            "turn": state.turn,
            **({"fight_board": board} if board else {}),
        },
        sort_keys=True,
    )


def _render_intent_entities(state: GameState, memory: RetrievedMemory) -> str:
    """List the entities a player may refer to, for the intent model.

    Present entities and local places come first, then retrieved ones. Only
    entities in ``state`` are listed, since only those can be resolved. Each
    shows its ID, kind and text attributes (name, description...); numbers such
    as stats are left out because they don't help name a target. Core can't
    know a ruleset's fields, so "text-valued" is the rule. See D-010.
    """
    scene = state.scene
    ids = [*scene.present, *([scene.location] if scene.location else [])]
    chain, nearby = _scene_places(state)
    ids += [place.id for place in (*chain, *nearby)]
    # Who lives here but is not in the scene: the intent step may bring them in (D-191).
    ids += [
        eid
        for eid, e in sorted(state.entities.items())
        if scene.location
        and e.kind == "character"
        and e.attrs.get("home") == scene.location
        and e.attrs.get("dead") is not True
        and not retired(e.attrs)
    ]
    ids += [r.entity.id for r in memory.scene_entities]
    ids += [h.entity.id for h in memory.hits if isinstance(h, EntityRecord)]
    listed: list[JSON] = []
    for eid in dict.fromkeys(ids):
        entity = state.entities.get(eid)
        if entity is None:
            continue
        line: JSON = {"id": eid, KIND_KEY: entity.kind}
        for key, value in sorted(entity.attrs.items()):
            if entity.kind == "place" and key in ("description", "scale"):
                continue
            if isinstance(value, str) and key not in line and key != LOOK_ID:
                line[key] = value
        if entity.scale is not None:
            line["scale"] = entity.scale
        listed.append(line)
    return json.dumps(listed, indent=1)


def _here_and_now(memory: RetrievedMemory, state: GameState, said: str) -> RetrievedMemory:
    """Drop remembered people and places that are elsewhere, unless ``said`` names them.

    The narrator needs what is here: the scene's places, who is present and past turns.
    A far-off person or place it was not asked about wastes tokens and risks spoilers
    (issue #534). Past turns stay.
    """
    chain, nearby = _scene_places(state)
    here = {*state.scene.present, *(p.id for p in (*chain, *nearby))}
    words = said.lower()

    def keep(hit: EventRecord | EntityRecord) -> bool:
        if isinstance(hit, EventRecord) or hit.entity.id in here:
            return True
        attrs = hit.entity.attrs
        names = (attrs.get("name"), attrs.get("label"), hit.entity.id)  # any way it is called
        return any(isinstance(n, str) and n.strip() and n.lower() in words for n in names)

    return RetrievedMemory(memory.scene_entities, tuple(h for h in memory.hits if keep(h)))


def _without_turns(memory: RetrievedMemory, turns: set[int]) -> RetrievedMemory:
    """Drop event hits for ``turns``, which the narrator sees as recent turns instead."""
    hits = tuple(
        h for h in memory.hits if not (isinstance(h, EventRecord) and h.event.turn in turns)
    )
    return RetrievedMemory(memory.scene_entities, hits)


NARRATOR_OLD_TURNS = 2
"""How many older turns found by search the narrator sees, besides the latest turns."""
OLD_TURN_WORDS = 60
"""An older turn found by search is cut to this many words, at a sentence end."""


def _narrator_memory(memory: RetrievedMemory, story_turn: int = 0) -> RetrievedMemory:
    """Keep a few older turns the story so far doesn't cover, each cut short.

    People and places stay as found. The story so far (D-085) holds what still matters
    up to ``story_turn``, and the latest turns (D-026) are shown in full, so an older
    turn is only worth its tokens when it is newer than the story. Narration opens with
    the result of what the player did, so its first sentences are the part kept (D-181).
    """
    hits: list[EventRecord | EntityRecord] = []
    kept = 0
    for hit in memory.hits:
        if isinstance(hit, EventRecord):
            if kept == NARRATOR_OLD_TURNS or hit.event.turn <= story_turn:
                continue
            kept += 1
            narration = capped(hit.event.narration, OLD_TURN_WORDS)
            hit = replace(hit, event=replace(hit.event, narration=narration))
        hits.append(hit)
    return RetrievedMemory(memory.scene_entities, tuple(hits))


def _render_memory(memory: RetrievedMemory, recent: Sequence[Event], story: str = "") -> str:
    lines = [f"Story so far:\n{story}"] if story else []  # D-085
    lines.append("Present:")
    lines += [f"- {_entity_line(r)}" for r in memory.scene_entities] or ["- (none)"]
    lines.append("Related memories:")
    lines += [_hit_line(hit) for hit in memory.hits] or ["- (none)"]
    lines.append("Recent turns:")
    lines += [_fact_line(event, spoken=True) for event in recent] or ["- (none)"]
    return "\n".join(lines)


def _turn_line(event: Event) -> str:
    return f"- turn {event.turn}: {event.narration}"


FACT_WORDS = 30
"""The most words kept of a turn's ``happened`` line (D-194)."""
_SPOKEN = re.compile(r'^[^\n:"“]{1,60}: (?:".*"|“.*”)$', re.MULTILINE)
"""A spoken line in the narrator's own dialogue format: ``Speaker (manner): "Words."``"""


def fact_of(event: Event) -> str | None:
    """The plain line the extractor wrote about ``event``'s turn, cut to the limit; ``None``
    for a turn without one (an older save, or output code could not read)."""
    text = next((c.text for c in reversed(event.llm_calls) if c.role == "extractor"), None)
    try:
        data = json.loads(text) if text is not None else None
    except (json.JSONDecodeError, RecursionError):
        return None
    return fact_in(data, event.extracted)


def fact_in(data: object, extracted: Sequence[StateDelta]) -> str | None:
    """The same line from what the extractor answered, before the turn is an event."""
    line = data.get("happened") if isinstance(data, dict) else None
    if not isinstance(line, str):
        return None
    for old, new in _renamed(data, extracted).items():
        line = re.sub(rf"\b{re.escape(old)}\b", new, line)
    return capped(line, FACT_WORDS) or None


def _name(path: object, value: object) -> str | None:
    name = value if path == "name" else value.get("name") if isinstance(value, dict) else None
    return name if isinstance(name, str) else None


def _renamed(data: JSON, extracted: Sequence[StateDelta]) -> dict[str, str]:
    """The names code swapped after the extractor wrote them (rarer names, #232): each word
    of a name the extractor proposed that the saved record holds differently."""
    saved = {d.target: n for d in extracted if (n := _name(d.path, d.value))}
    swaps: dict[str, str] = {}
    rows = data.get("deltas")
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or not isinstance(row.get("target"), str):
            continue
        raw, kept = _name(row.get("path"), row.get("value")), saved.get(row["target"])
        if raw and kept and len(raw.split()) == len(kept.split()):
            swaps |= {a: b for a, b in zip(raw.split(), kept.split(), strict=True) if a != b}
    return swaps


def _fact_line(event: Event, *, spoken: bool = False) -> str:
    """One earlier turn for the narrator: what happened as a plain fact, not its own prose
    (D-194). With ``spoken``, the turn's spoken lines follow word for word, so a
    conversation carries on. A turn with no fact line is a short cut of its narration."""
    fact = fact_of(event) or capped(event.narration, OLD_TURN_WORDS)
    said = _SPOKEN.findall(event.narration) if spoken else []
    return "\n".join([f"- turn {event.turn}: {fact}", *(f"  {line}" for line in said)])


def _hit_line(hit: EventRecord | EntityRecord) -> str:
    if isinstance(hit, EventRecord):
        return _fact_line(hit.event)
    return f"- {_entity_line(hit, describe=True)}"


# Display names for the narrator input breakdown, in display order.
SECTION_INSTRUCTIONS = "instructions"
SECTION_PLAYER = "player input"
SECTION_SCENE = "scene"
SECTION_RULES = "rules result"
SECTION_ENTITIES = "entities"
SECTION_EVENTS = "retrieved events"
SECTION_STORY = "story so far"


def _narrator_input(
    messages: Sequence[Message],
    slots: dict[str, str],
    memory: RetrievedMemory,
    recent: Sequence[Event],
    state: GameState,
    story: str = "",
) -> NarratorInput:
    """Estimate the size of each part of the narrator's input and list what it saw.

    Sizes use :func:`aigm.core.estimate_tokens` (characters ÷ 4). "Entities"
    covers present entities and entity search hits; "instructions" is
    everything that isn't a slot value (system prompt, headings, labels).
    "Retrieved events" covers search hits and the recent turns.
    """
    entity_text = [_entity_line(r) for r in memory.scene_entities]
    entity_text += [_hit_line(h) for h in memory.hits if isinstance(h, EntityRecord)]
    events = [h.event for h in memory.hits if isinstance(h, EventRecord)] + list(recent)
    hit_text = [_hit_line(h) for h in memory.hits if isinstance(h, EventRecord)]
    event_text = [*hit_text, *(_fact_line(e, spoken=True) for e in recent)]
    sizes = {
        SECTION_PLAYER: estimate_tokens(slots["player_input"]),
        SECTION_SCENE: estimate_tokens(slots["scene"]),
        SECTION_RULES: estimate_tokens(slots["brief"]),
        SECTION_ENTITIES: estimate_tokens(
            "\n".join(
                [
                    *entity_text,
                    slots.get("people", ""),
                    *([slots["sheets"]] if "sheets" in slots else []),
                ]
            )
        ),
        SECTION_EVENTS: estimate_tokens("\n".join(event_text)),
    }
    if story:
        sizes[SECTION_STORY] = estimate_tokens(story)
    total = estimate_tokens("".join(m["content"] for m in messages))
    sections = {SECTION_INSTRUCTIONS: max(total - sum(sizes.values()), 0), **sizes}

    # Display titles: the proper name, else the label (D-025).
    names: dict[str, str] = {}
    for record in (*memory.scene_entities, *memory.hits):
        if isinstance(record, EntityRecord):
            title = entity_title(record.entity.attrs)
            if title:
                names[record.entity.id] = title
    for eid in [*state.scene.present, *([state.scene.location] if state.scene.location else [])]:
        title = entity_title(state.entities[eid].attrs) if eid in state.entities else None
        if title:
            names[eid] = title
    return NarratorInput(
        sections=sections,
        location=state.scene.location,
        present=tuple(state.scene.present),
        memory_turns=tuple(e.turn for e in events),
        memory_entities=tuple(h.entity.id for h in memory.hits if isinstance(h, EntityRecord)),
        names=names,
    )


def _entity_line(record: EntityRecord, *, describe: bool = False) -> str:
    """One entity for the narrator, with its proper name and label marked (D-025).

    ``describe`` keeps a place's description. A place found by search may be outside the
    scene's place chain, and a bare name let the narrator make up where it lies (#921).

    ``name: none yet`` tells the narrator that the label is only a description,
    so a character asked for their name can give one. Entities without a label,
    such as player characters, keep only their ``name`` marking.
    """
    entity = record.entity
    name, label = entity_name(entity.attrs), entity_label(entity.attrs)
    marked = (NAME_KEY, LABEL_KEY) if name or label else ()
    # A person's sheet is listed under them in the people brief, never here (D-070), and a
    # place's crimes only as far as who knows them (D-083).
    hidden = (*marked, "sheet", "crimes", "fight_maps", LOOK_ID, "works", "shared", "item_pasts")
    attrs = {k: v for k, v in entity.attrs.items() if k not in hidden}
    if isinstance(rows := attrs.get(REMEMBERS), list):
        attrs[REMEMBERS] = rows[-SHOWN:]  # all are kept, so the list grows (D-375)
    if entity.kind == "place":
        if tasks := attrs.get(TASKS):  # what lies behind a lock is told once it is open (D-338)
            attrs[TASKS] = [{k: v for k, v in task.items() if k != "opens"} for task in tasks]
        if not describe:  # the scene chain already describes the party's own place
            attrs.pop("description", None)
        if entity.scale is not None:
            attrs["scale"] = entity.scale
    marks = []
    if name or label:
        marks.append(f"name: {name}" if name else "name: none yet")
    if label:
        marks.append(f"label: {label}")
    head = f"{entity.id} ({entity.kind})" + (f" [{'; '.join(marks)}]" if marks else "")
    return f"{head}: " + json.dumps(attrs, sort_keys=True)


def _render_actor(state: GameState, pcs: Sequence[str], acting: str) -> str:
    """The acting character for the intent prompt; with a party, who else the player plays."""
    if len(pcs) < 2:
        return acting
    party = ", ".join(display_name(pc, _pc_title(state, pc)) for pc in pcs)
    return (
        f"{acting} (the default). The player plays a party: {party}. "
        "When the input says another of them acts, give that one's ID as the actor."
    )


def _pc_title(state: GameState, pc: str) -> str | None:
    entity = state.entities.get(pc)
    return entity_title(entity.attrs) if entity else None


def _acting_pcs(state: GameState, actors: list[str]) -> str:
    """Brief text for the narrator when several characters act in one message (issue 164)."""
    names = [display_name(pc, _pc_title(state, pc)) for pc in actors]
    return (
        f"\nThese characters each acted this turn, in this order: {', '.join(names)}. Narrate "
        'each result in turn. Call every one by name, never "you".'
    )


def _passive_pcs(state: GameState, default: str, acting: set[str]) -> str:
    """Brief text for the narrator: the party members who didn't act do nothing (D-036)."""
    passive = [
        display_name(pc, _pc_title(state, pc))
        for pc in state.pcs(default)
        if pc not in acting and pc in state.scene.present
    ]
    if not passive:
        return ""
    return (
        f"\nPlayer characters who did not act this turn: {', '.join(passive)}. They stay "
        "present and do nothing: no act, gesture, step or word for them beyond what the "
        'player wrote. Call them by name, never "you"; "you" is the acting character.'
    )
