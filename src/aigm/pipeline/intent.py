"""The intent step: the schema the intent model answers in, and checking its answer."""

from __future__ import annotations

import itertools
import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import replace
from string import Template
from typing import Any

from aigm.core import CAMPAIGN_TARGET, SCENE_TARGET, Entity, GameState, entity_title
from aigm.core.state import LAST_PLACE
from aigm.pipeline.companions import COMPANION
from aigm.pipeline.minds import MINDS_SCHEMA
from aigm.pipeline.tables import fits
from aigm.pipeline.unread import ALSO_WORDS
from aigm.ruleset import (
    ALLY,
    CREATURE_WORDS,
    DANGER_WORDS,
    FOE_AIM,
    FOE_BREAKS,
    FOE_DISTANCE_MAX,
    FOE_PURPOSE,
    FOE_WHEN,
    JSON,
    START_DISTANCE,
    START_FOE,
    Action,
    Foe,
    StateDelta,
)

log = logging.getLogger("aigm.pipeline.turn")  # one logger for the whole turn, as before

FREEFORM = "freeform"

_NOT_JSON = object()

LEAVES = "leaves_fight"
LEAVES_SCHEMA: JSON = {
    LEAVES: {
        "type": "boolean",
        "description": "True when the player's character tries to get away from the fight "
        "this turn: runs, flees, backs off, or walks or travels somewhere else; false "
        "otherwise. When they are heading for another place, still choose the action that "
        "takes them there: code plays the getaway first, then the trip.",
    }
}
"""Offered only in a fight: code plays the rules' own way out for a typed flight (#837)."""

GOES_TO = "goes_to"
HANDS_OVER = "hands_over"
TRIES_SCHEMA: JSON = {
    GOES_TO: {
        "type": "string",
        "description": "Only when the player's character tries to go to another place "
        "this turn: that place's ID from the entities above, or its name. Leave out "
        "otherwise.",
    },
    HANDS_OVER: {
        "type": "array",
        "description": "Only when the player's character tries this turn to pay, give, "
        "lend, use up or drop coins or items they carry: one row each. Coins by the coin's "
        "name, such as silver, with the number as count. Leave out otherwise.",
        "items": {
            "type": "object",
            "required": ["id", "item", "change"],
            "properties": {
                "id": {"type": "string", "description": "The player character's ID."},
                "item": {"type": "string"},
                "change": {"enum": ["used", "dropped", "given", "lent"]},
                "count": {"type": "integer", "minimum": 1},
                "to": {"type": "string", "description": "For given or lent: who gets it."},
            },
        },
    },
}
"""What the player tries that code rules on before the narrator tells it (D-222): a move
to another place, and coins or items the character carries changing hands. What they find
or are given is for the story to show, so the extractor alone reports it. Code runs the
same checks the extractor's report gets; the extractor still records what the story shows."""


def tried_move(data: Any, state: GameState) -> str | None:
    """The saved place the intent says the player tries to go to, or ``None`` (D-222)."""
    name = data.get(GOES_TO) if isinstance(data, dict) else None
    places = [eid for eid, e in state.entities.items() if e.kind == "place"]
    return loose_id(name, state, places)


def tried_items(data: Any, pcs: Sequence[str]) -> list[JSON]:
    """The intent's item rows for the player characters, in the extractor's own form: only
    what they pay, give, lend, use up or drop."""
    rows = data.get(HANDS_OVER) if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return []
    own = ("used", "dropped", "given", "lent")
    return [
        r for r in rows if isinstance(r, dict) and r.get("id") in pcs and r.get("change") in own
    ]


_ARTICLES = ("the ", "a ", "an ")


def _words(text: str) -> str:
    """``text`` lowercased, with ``-`` and ``_`` as spaces and no leading article."""
    text = " ".join(text.lower().replace("-", " ").replace("_", " ").split())
    for article in _ARTICLES:
        text = text.removeprefix(article)
    return text


def loose_id(name: object, state: GameState, ids: Sequence[str]) -> str | None:
    """The one entity among ``ids`` that ``name`` names loosely, or ``None`` (issue #532).

    ``name`` may be an exact ID, an ID or name in other case or spelling ("Goblin-archer",
    "the goblin archer"), or words all found in one name ("the goblin"). Two or more
    matches give ``None``: code never guesses between them.
    """
    if not isinstance(name, str) or not name.strip():
        return None
    if name in ids:
        return name
    wanted = _words(name)
    if not wanted:
        return None
    labels = {
        eid: (_words(eid), _words(str(state.entities[eid].attrs.get("name", ""))))
        for eid in ids
        if eid in state.entities
    }
    exact = [eid for eid, both in labels.items() if wanted in both]
    if len(exact) == 1:
        return exact[0]
    words = set(wanted.split())
    loose = [eid for eid, (_, title) in labels.items() if words <= set(title.split())]
    return loose[0] if len(loose) == 1 and not exact else None


def with_loose_target(action: Action, state: GameState) -> Action:
    """``action`` with a loosely named ``target`` swapped for the present character's ID.

    The intent model sometimes writes "goblin" for ``goblin_archer``; the ruleset needs the
    exact ID (issue #532). A target no present character fits is left for the ruleset.
    """
    target = action.params.get("target")
    if not isinstance(target, str) or target in state.entities:
        return action
    present = [e for e in state.scene.present if e != action.actor]
    found = loose_id(target, state, present)
    if found is None:
        return action
    log.info("intent target %r read as %r", target, found)
    return replace(action, params={**action.params, "target": found})


def _intent_schema(
    environments: Sequence[str] = (),
    omen: JSON | None = None,
    extra: JSON | None = None,
    asked: JSON | None = None,
    fought: Sequence[str] = (),
) -> JSON:
    """The shape every intent answer must have, whatever the ruleset.

    The ruleset's own ``action_schema()`` goes into the prompt text, not
    here: provider tool schemas (Anthropic, OpenAI) reject ``oneOf``,
    ``anyOf`` and ``allOf`` at the top level, and rulesets commonly use them.
    Whether an action is legal is still decided by ``ruleset.resolve``.

    ``environments`` are the kinds of fight board the setting offers when a fight here
    would need one (D-120); the ``board`` field is offered only then. ``asked`` holds the
    fields the GM fills for a map that code makes (D-245), and
    ``fought`` the kinds of ground whose maps this place keeps (D-249). ``omen`` is the
    ``omen`` field's schema, offered only while the GM may ask for an omen (D-128).
    ``extra`` holds more fields offered this turn, such as giving up to the law (D-143)
    or a task here (D-145).
    """
    ground: JSON = {"enum": list(environments)}
    if fought:
        ground["description"] = (
            f"Fought on here before: {', '.join(fought)}. Name it again unless this fight is "
            "in another spot."
        )
    board: JSON = {
        "board": {
            "type": "object",
            "description": "Only when a fight begins this turn: as game master, the kind "
            "of ground it is fought on, for the fight board.",
            "required": ["environment", *(asked or {}), "reason"],
            "properties": {
                "environment": ground,
                **(asked or {}),
                "reason": {"type": "string"},
            },
        }
    }
    return {
        "type": "object",
        # A quiet-or-not answer is needed whenever it is asked (D-147), and whether the
        # action touches a find whose trap was warned of (D-196).
        "required": [
            "kind",
            "foes",
            "surprise",
            *(k for k in ("quiet", "talking", "touches_find", LEAVES) if k in (extra or {})),
        ],
        "properties": {
            "kind": {
                "type": "string",
                "description": f"An action kind from the ruleset, or {FREEFORM!r}.",
            },
            "actor": {"type": "string"},
            "params": {"type": "object"},
            "also": {
                "type": "array",
                "description": "Actions by other player characters in the same message.",
                "items": {
                    "type": "object",
                    "required": ["kind", "actor"],
                    "properties": {
                        "kind": {"type": "string"},
                        "actor": {"type": "string"},
                        "params": {"type": "object"},
                        **ALSO_WORDS,
                    },
                },
            },
            "foes": {
                "type": "array",
                "description": "Present characters fighting the player this turn.",
                "items": {
                    "type": "object",
                    "required": ["id"],
                    "properties": {
                        "id": {"type": "string"},
                        "danger": {"enum": list(DANGER_WORDS)},
                        "creature": {"enum": list(CREATURE_WORDS)},
                        "kind": {"type": "string"},
                        "distance": {
                            "type": "integer",
                            "minimum": 0,
                            "maximum": FOE_DISTANCE_MAX,
                            "description": "Only as a fight begins: meters from the party "
                            "when the scene puts the foe away (an archer on a ledge, foes "
                            "across a hall). Leave out for a foe in reach.",
                        },
                    },
                },
            },
            "minds": MINDS_SCHEMA,
            "surprise": {
                "type": "array",
                "description": "When a fight begins this turn: the IDs of the characters "
                "who attack by surprise, all on one side: player characters the foe has "
                "not noticed, or foes who ambush. An empty list otherwise.",
                "items": {"type": "string"},
            },
            **(board if environments else {}),
            **({"omen": omen} if omen else {}),
            **(extra or {}),
        },
    }


def _parse_action(data: Any, player_id: str) -> Action | None:
    """Turn intent JSON into an Action, or ``None`` for freeform/unusable output.

    Whether the action is legal is for ``ruleset.resolve`` to decide.
    """
    if data is _NOT_JSON:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("kind"), str):
        log.warning("intent output has no kind; treating turn as freeform: %r", data)
        return None
    if data["kind"] == FREEFORM:
        return None
    actor = data.get("actor") or player_id
    params = data.get("params") or {}
    if not isinstance(actor, str) or not isinstance(params, dict):
        log.warning("intent output is malformed; treating turn as freeform: %r", data)
        return None
    return Action(kind=data["kind"], actor=actor, params=params)


def _parse_also(data: Any, pcs: list[str], taken: set[str], turn: int) -> list[Action]:
    """The other player characters' actions in the same message, checked (issue 164).

    An entry must name a player character who has not acted yet this turn and a real
    action kind. Bad entries are dropped and logged; the rest keep their written order.
    """
    raw = data.get("also") if isinstance(data, dict) else None
    if not raw:
        return []
    if not isinstance(raw, list):
        log.warning("turn %d: dropped intent also, not a list: %r", turn, raw)
        return []
    actions: list[Action] = []
    for item in raw:
        kind = item.get("kind") if isinstance(item, dict) else None
        actor = item.get("actor") if isinstance(item, dict) else None
        params = item.get("params") or {} if isinstance(item, dict) else {}
        if not isinstance(kind, str) or kind == FREEFORM or not isinstance(params, dict):
            reason = "not an action"
        elif actor not in pcs:
            reason = "not a player character"
        elif actor in taken:
            reason = "already acting"
        else:
            taken.add(actor)
            actions.append(Action(kind=kind, actor=actor, params=params))
            continue
        log.warning("turn %d: dropped intent also %r: %s", turn, item, reason)
    return actions


def _intent_data(text: str) -> Any:
    try:
        return json.loads(text)
    except (json.JSONDecodeError, RecursionError):  # too deeply nested to parse
        log.warning("intent output is not JSON; treating turn as freeform: %r", text)
        return _NOT_JSON


def _parse_foes(data: Any, state: GameState, defender: str, turn: int) -> tuple[Foe, ...]:
    """The intent model's ``foes``, checked. Bad entries are dropped and logged (D-033).

    A foe must be present in the scene and not the defender. A danger word that
    isn't one of :data:`DANGER_WORDS` is dropped, leaving the foe without one; so is a
    creature word that isn't one of :data:`CREATURE_WORDS` (D-049), and a kind that isn't
    text. The ruleset checks the kind itself (D-054).

    Only a character fights: a place, an item (a weapon, a body part) or a faction never
    does. Nobody in the party is a foe, and a companion is one only when the player's own
    action targets them (issue #227).
    """
    raw = data.get("foes") if isinstance(data, dict) else None
    if raw is None:
        return ()
    if not isinstance(raw, list):
        log.warning("turn %d: dropped intent foes, not a list: %r", turn, raw)
        return ()
    params = data.get("params") if isinstance(data.get("params"), dict) else {}
    target = params.get("target")
    if isinstance(target, str) and target not in state.entities:  # as the action reads it
        target = loose_id(target, state, state.scene.present) or target
    foes: dict[str, Foe] = {}
    for item in raw:
        eid = item.get("id") if isinstance(item, dict) else None
        if isinstance(eid, str) and eid not in state.entities:
            eid = loose_id(eid, state, state.scene.present) or eid
        if not isinstance(eid, str):
            reason = "no ID"
        elif eid not in state.entities:
            reason = "unknown ID"
        elif eid not in state.scene.present:
            reason = "not present"
        elif eid in (defender, state.scene.location):
            reason = "not a foe"
        elif state.entities[eid].kind in ("place", "item", "faction"):
            reason = "not a fighter"
        elif eid in state.party:
            reason = "in the party"
        elif state.entities[eid].attrs.get(COMPANION) is True and target != eid:
            reason = "a companion the player isn't attacking"
        elif state.entities[eid].attrs.get(ALLY) is True:
            reason = "fighting on the party's side"
        else:
            danger = item.get("danger")
            if danger is not None and danger not in DANGER_WORDS:
                log.warning("turn %d: dropped danger word %r for foe %r", turn, danger, eid)
                danger = None
            creature = item.get("creature")
            if creature is not None and creature not in CREATURE_WORDS:
                log.warning("turn %d: dropped creature word %r for foe %r", turn, creature, eid)
                creature = None
            kind = item.get("kind")
            if kind is not None and not (isinstance(kind, str) and kind.strip()):
                log.warning("turn %d: dropped foe kind %r for foe %r", turn, kind, eid)
                kind = None
            kind = state.entities[eid].attrs.get(START_FOE) or (kind and kind.strip())
            distance = item.get("distance", _start_distance(state, eid))
            if type(distance) is not int or not 0 <= distance <= FOE_DISTANCE_MAX:
                log.warning("turn %d: dropped distance %r for foe %r", turn, distance, eid)
                distance = 0
            foes.setdefault(eid, Foe(eid, danger, creature, kind, distance))
            continue
        log.warning("turn %d: dropped intent foe %r: %s", turn, item, reason)
    return tuple(foes.values())


def start_foes_in(state: GameState, foes: tuple[Foe, ...]) -> tuple[Foe, ...]:
    """``foes`` with the start's foes added on the first turn, so an opening attack is
    a real fight even when the intent model leaves them out (D-129)."""
    if state.turn != 0 or state.fight:
        return foes
    named = {f.id for f in foes}
    more = tuple(
        Foe(
            eid,
            kind=state.entities[eid].attrs[START_FOE],
            distance=_start_distance(state, eid),
        )
        for eid in state.scene.present
        if eid not in named
        and START_FOE in state.entities[eid].attrs
        and WAITING_FOE not in state.entities[eid].attrs
    )
    return (*foes, *more)


WAITING_FOE = "waiting_foe"
"""A setting place's foe, by the place it waited at: no fight until the story starts one,
not even on the first turn (D-180)."""
PLACED_FOES = "placed_foes"
"""The campaign record's list of places whose waiting foes are in play (D-180). Those there
only by day or by night are listed apart, as ``<place>@night`` (D-335)."""
WITHDRAWN = "withdrawn"
"""A foe that code took out of the scene until its hours come round again (D-335)."""


def _batch(place: str, foe: Entity) -> str:
    when = foe.attrs.get(FOE_WHEN)
    return f"{place}@{when}" if when else place


def _hours_deltas(state: GameState, dark: bool | None) -> list[StateDelta]:
    """The foes of the party's place that keep to the day or the night: gone when their
    hours are over, back when they return (D-335). A fight is fought out first."""
    if state.fight or dark is None:
        return []
    deltas: list[StateDelta] = []
    for eid, entity in state.entities.items():
        when, attrs = entity.attrs.get(FOE_WHEN), entity.attrs
        if not when or attrs.get(WAITING_FOE) != state.scene.location or attrs.get("dead"):
            continue
        if attrs.get(COMPANION) is True or attrs.get(ALLY) is True:
            continue
        there, away = fits(when, dark), attrs.get(WITHDRAWN) is True
        if there and away:
            deltas.append(StateDelta("remove", eid, WITHDRAWN))
            if eid not in state.scene.present:
                deltas.append(StateDelta("add", SCENE_TARGET, "present", eid))
        elif not there:  # also one that the story brought back too early
            if not away:
                deltas.append(StateDelta("set", eid, WITHDRAWN, True))
            if LAST_PLACE in attrs:
                deltas.append(StateDelta("remove", eid, LAST_PLACE))
            if eid in state.scene.present:
                deltas.append(StateDelta("remove", SCENE_TARGET, "present", eid))
    return deltas


def place_foe_deltas(
    state: GameState,
    waiting: Mapping[str, Sequence[Entity]],
    fresh: Sequence[str] = (),
    dark: bool | None = None,
) -> list[StateDelta]:
    """The foes a setting keeps at the party's place, put in the scene the first time the
    party is there (D-180): code places them, so the hero can always target them.

    ``waiting`` holds each place's foes as made for this party. Once placed, a place's
    foes are never made again, even if they die or leave. ``fresh`` are the characters the
    extractor created this turn: one present whose ID, name or label holds a waiting foe's
    name or kind is taken as that foe, so the scene never holds the same foe twice.
    ``dark`` is whether it is night: some foes are there only by day or by night (D-335).
    """
    here = state.scene.location or ""
    record = dict(state.campaign or {})
    placed = record.get(PLACED_FOES)
    placed = list(placed) if isinstance(placed, list) else []
    foes = [
        f
        for f in waiting.get(here, ())
        if _batch(here, f) not in placed and fits(f.attrs.get(FOE_WHEN, ""), dark)
    ]
    hours = _hours_deltas(state, dark)
    if not foes:
        return hours
    free = [e for e in fresh if e in state.scene.present and e in state.entities]
    deltas = hours
    taken = set(state.entities)
    for foe in foes:
        kind = str(foe.attrs.get(START_FOE, ""))
        if same := next((e for e in free if _is_foe(state.entities[e], foe, kind)), None):
            free.remove(same)
            deltas.append(StateDelta("set", same, START_FOE, kind))
            deltas.append(StateDelta("set", same, WAITING_FOE, here))
            # What the setting gave it (D-198).
            for key in (FOE_PURPOSE, FOE_BREAKS, FOE_AIM, FOE_WHEN):
                if key in foe.attrs:
                    deltas.append(StateDelta("set", same, key, foe.attrs[key]))
            continue
        eid = foe.id  # an ID already in use, by anyone, gets a free one
        eid = (
            next(f"{eid}_{n}" for n in itertools.count(2) if f"{eid}_{n}" not in taken)
            if eid in taken
            else eid
        )
        taken.add(eid)
        attrs = {**foe.attrs, WAITING_FOE: here}
        deltas.append(StateDelta("create", eid, "", {"kind": foe.kind, **attrs}))
        deltas.append(StateDelta("add", SCENE_TARGET, "present", eid))
    record[PLACED_FOES] = [*placed, *dict.fromkeys(_batch(here, f) for f in foes)]
    return [*deltas, StateDelta("set", CAMPAIGN_TARGET, "", record)]


def foe_signs(
    state: GameState,
    waiting: Mapping[str, Sequence[Entity]],
    template: str,
    dark: bool | None = None,
) -> str:
    """For the narrator: the places next to the party's, or inside it, where a setting's
    foes still wait unmet, so they can be seen or heard before the party walks in (D-196)."""
    here = state.entities.get(state.scene.location or "")
    if here is None or state.fight:
        return ""
    placed = (state.campaign or {}).get(PLACED_FOES)
    placed = placed if isinstance(placed, list) else []
    around = here.attrs.get("inside")
    near = [*state.places_inside(here.id), *(state.places_inside(around) if around else ())]
    names = [
        entity_title(p.attrs) or p.id
        for p in near
        if p.id != here.id
        and any(
            _batch(p.id, f) not in placed and fits(f.attrs.get(FOE_WHEN, ""), dark)
            for f in waiting.get(p.id, ())
        )
    ]
    if not names:
        return ""
    places = ", ".join(dict.fromkeys(names))
    return "\n" + Template(template).safe_substitute(places=places)


def _is_foe(entity: Entity, foe: Entity, kind: str) -> bool:
    """Whether a character made this turn is the waiting ``foe`` (D-180): one the extractor
    made, or one the intent step cast, which may already carry a foe kind (D-191)."""
    cast = START_FOE in entity.attrs and WAITING_FOE in entity.attrs
    if entity.kind != "character" or (START_FOE in entity.attrs and not cast):
        return False
    told = [
        _words(str(text)).split()
        for text in (entity.id, entity.attrs.get("name", ""), entity.attrs.get("label", ""))
    ]
    names = {_words(str(foe.attrs.get("name", "")).rstrip("0123456789")), _words(kind)}
    return any(_says(words, n.split()) for words in told for n in names if n)


def _says(words: list[str], phrase: list[str]) -> bool:
    """Whether ``words`` hold ``phrase`` as whole words, its last one maybe plural."""
    size = len(phrase)
    return any(
        words[i : i + size - 1] == phrase[:-1]
        and words[i + size - 1] in (phrase[-1], phrase[-1] + "s", phrase[-1] + "es")
        for i in range(len(words) - size + 1)
    )


def _start_distance(state: GameState, eid: str) -> int:
    """How far a setting's start foe stands as play begins, or 0 (issue #620)."""
    if state.turn != 0 or state.fight:
        return 0
    meters = state.entities[eid].attrs.get(START_DISTANCE, 0)
    return meters if type(meters) is int else 0


def _parse_surprise(
    data: Any, state: GameState, pcs: list[str], foes: tuple[Foe, ...], turn: int
) -> tuple[str, ...]:
    """The intent model's ``surprise``, checked (D-047).

    It counts only when this turn starts a fight (there are foes and no fight is on), and
    everyone named must be on one side of it: present player characters, or foes.
    Otherwise it is dropped and logged.
    """
    raw = data.get("surprise") if isinstance(data, dict) else None
    if not raw:
        return ()
    ids = (
        tuple(dict.fromkeys(e for e in raw if isinstance(e, str))) if isinstance(raw, list) else ()
    )
    party = {p for p in pcs if p in state.scene.present}
    foe_ids = {f.id for f in foes}
    if not foes or state.fight:
        reason = "no new fight"
    elif not ids or len(ids) != len(raw):
        reason = "not a list of IDs"
    elif not (set(ids) <= party or set(ids) <= foe_ids):
        reason = "not all on one side of the fight"
    else:
        return ids
    log.warning("turn %d: dropped intent surprise %r: %s", turn, raw, reason)
    return ()
