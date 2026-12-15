"""The intent step: the schema the intent model answers in, and checking its answer."""

from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from typing import Any

from aigm.core import GameState
from aigm.pipeline.companions import COMPANION
from aigm.pipeline.minds import MINDS_SCHEMA
from aigm.ruleset import CREATURE_WORDS, DANGER_WORDS, JSON, Action, Foe

log = logging.getLogger("aigm.pipeline.turn")  # one logger for the whole turn, as before

FREEFORM = "freeform"

_NOT_JSON = object()


def _intent_schema(environments: Sequence[str] = (), omen: JSON | None = None) -> JSON:
    """The shape every intent answer must have, whatever the ruleset.

    The ruleset's own ``action_schema()`` goes into the prompt text, not
    here: provider tool schemas (Anthropic, OpenAI) reject ``oneOf``,
    ``anyOf`` and ``allOf`` at the top level, and rulesets commonly use them.
    Whether an action is legal is still decided by ``ruleset.resolve``.

    ``environments`` are the kinds of fight board the setting offers when a fight here
    would need one (D-120); the ``board`` field is offered only then. ``omen`` is the
    ``omen`` field's schema, offered only while the GM may ask for an omen (D-128).
    """
    board: JSON = {
        "board": {
            "type": "object",
            "description": "Only when a fight begins this turn: as game master, the kind "
            "of ground it is fought on, for the fight board.",
            "required": ["environment", "reason"],
            "properties": {
                "environment": {"enum": list(environments)},
                "reason": {"type": "string"},
            },
        }
    }
    return {
        "type": "object",
        "required": ["kind", "foes", "surprise"],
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
    foes: dict[str, Foe] = {}
    for item in raw:
        eid = item.get("id") if isinstance(item, dict) else None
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
        elif state.entities[eid].attrs.get(COMPANION) is True and params.get("target") != eid:
            reason = "a companion the player isn't attacking"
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
            foes.setdefault(eid, Foe(eid, danger, creature, kind and kind.strip()))
            continue
        log.warning("turn %d: dropped intent foe %r: %s", turn, item, reason)
    return tuple(foes.values())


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
