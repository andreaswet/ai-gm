"""Who comes into the scene this turn, put there by code before the narrator tells it (D-191).

The intent step, as game master, may list ``arrivals``: the beings who come into the scene
because the player's action or the place makes it likely. Each row has a short ``label``
(or the ``id`` of a known character who comes back in), a
``count`` and, for a hostile or dangerous being, a ``kind`` among the ruleset's foe kinds. Code
checks each row, makes the characters and puts them in the scene, so whoever the narrator
describes can be spoken to or attacked on the player's next turn.
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Collection

from aigm.core import SCENE_TARGET, GameState
from aigm.pipeline.intent import WAITING_FOE, _words, loose_id
from aigm.pipeline.sent_away import KEPT_AWAY, kept_away
from aigm.ruleset import JSON, START_FOE, StateDelta

ARRIVALS = "arrivals"
GROUP_MAX = 6
"""The most alike beings one row stands for."""
TURN_MAX = 8
"""The most beings that arrive in one turn."""
LABEL_WORDS = 8

ARRIVALS_SCHEMA: JSON = {
    "type": "array",
    "description": "As game master: the people and creatures who come into the scene with "
    "the player this turn. Leave it out when nobody new comes.",
    "items": {
        "type": "object",
        "properties": {
            "label": {"type": "string", "description": "A few plain words: 'a toll guard'."},
            "id": {
                "type": "string",
                "description": "Instead of a label, for a known character who is not in "
                "the scene and comes into it: their entity ID.",
            },
            "count": {"type": "integer", "minimum": 1, "maximum": GROUP_MAX},
            "on_success": {
                "type": "boolean",
                "description": "True when they are met only if the player's action "
                "succeeds, such as whoever is behind a door being forced.",
            },
            "kind": {
                "type": "string",
                "description": "Only for a hostile or dangerous being, one of the action schema's "
                "`foe_kinds`, when it lists any.",
            },
        },
    },
}


def arrival_deltas(
    data: object,
    state: GameState,
    pcs: Collection[str],
    kinds: Collection[str] = (),
    failed: bool = False,
) -> tuple[list[StateDelta], list[tuple[object, str]], list[str]]:
    """Code's changes from the intent's ``arrivals``, the rows it refused with why, and one
    line per group made, for the narrator's brief. ``kinds`` are the ruleset's foe kinds.
    ``failed`` says the player's action was rolled and failed: a row marked ``on_success``
    then brings nobody."""
    rows = data.get(ARRIVALS) if isinstance(data, dict) else None
    if rows is None:
        return [], [], []
    if not isinstance(rows, list):
        return [], [(rows, "arrivals must be a list")], []
    deltas: list[StateDelta] = []
    bad: list[tuple[object, str]] = []
    lines: list[str] = []
    here = [e for e in state.scene.present if e not in pcs]
    taken = set(state.entities)
    made = 0
    back: list[str] = []
    for row in rows:
        info = row if isinstance(row, dict) else {}
        label = info.get("label")
        label = " ".join(label.split()[:LABEL_WORDS]) if isinstance(label, str) else ""
        stem = re.sub(r"[^a-z0-9]+", "_", _words(label)).strip("_")[:40]
        count = info.get("count", 1)
        count = min(count, GROUP_MAX, TURN_MAX - made) if type(count) is int else 1
        kind = info.get("kind")
        known = info.get("id")
        if isinstance(known, str) and known.strip():
            # Someone the game already has comes back in: never made twice.
            who = state.entities.get(known)
            if failed and info.get("on_success") is True:
                bad.append((row, "the action that would have met them failed"))
            elif state.fight:
                bad.append((row, "nobody is cast into a fight under way"))
            elif who is None or who.kind != "character" or known in pcs:
                bad.append((row, "an arriving ID must be a known character"))
            elif who.attrs.get("dead") is True:
                bad.append((row, "the dead don't arrive"))
            elif known in state.scene.present or known in back:
                bad.append((row, "already in the scene"))
            elif kept_away(state, known):  # D-228
                bad.append((row, KEPT_AWAY))
            elif made >= TURN_MAX:
                bad.append((row, f"at most {TURN_MAX} beings arrive in a turn"))
            else:
                back.append(known)
                made += 1
                deltas.append(StateDelta("add", SCENE_TARGET, "present", known))
                lines.append(str(who.attrs.get("name") or who.attrs.get("label") or known))
        elif not stem:
            bad.append((row, "an arrival needs a label"))
        elif count < 1:
            bad.append((row, f"at most {TURN_MAX} beings arrive in a turn"))
        elif failed and info.get("on_success") is True:
            bad.append((row, "the action that would have met them failed"))
        elif state.fight:
            bad.append((row, "nobody is cast into a fight under way"))
        elif loose_id(label, state, here) is not None:
            bad.append((row, "already in the scene"))
        else:
            attrs: JSON = {"kind": "character", "label": label}
            if isinstance(kind, str) and kind in kinds:
                # Its numbers come from the rules pack when it fights, and it starts no
                # fight by being here (D-180). Like a place's waiting foe it is a threat:
                # a ruleset may refuse rest beside it, so the kind is for the hostile only.
                attrs |= {START_FOE: kind, WAITING_FOE: state.scene.location or ""}
            free = (f"{stem}_{n}" for n in itertools.count(2))
            for n in range(count):
                eid = (
                    stem
                    if n == 0 and stem not in taken
                    else next(i for i in free if i not in taken)
                )
                taken.add(eid)
                deltas.append(StateDelta("create", eid, "", dict(attrs)))
                deltas.append(StateDelta("add", SCENE_TARGET, "present", eid))
            made += count
            lines.append(label if count == 1 else f"{label} (×{count})")
    return deltas, bad, lines


def together_deltas(cast: list[StateDelta], state: GameState, left: object) -> list[StateDelta]:
    """A group cast this turn stays whole: when the scene report keeps one member (after a
    move, say) the others are kept with it, unless the report says they left or they died."""
    gone = left if isinstance(left, list) else []
    groups: dict[str, list[str]] = {}
    for delta in cast:
        if delta.op == "create" and isinstance(delta.value, dict):
            groups.setdefault(str(delta.value.get("label")), []).append(delta.target)
    present = state.scene.present
    return [
        StateDelta("add", SCENE_TARGET, "present", eid)
        for ids in groups.values()
        if any(e in present for e in ids)
        for eid in ids
        if eid not in present
        and eid not in gone
        and eid in state.entities
        and state.entities[eid].attrs.get("dead") is not True
    ]


def arrivals_brief(lines: list[str]) -> str:
    """The narrator's line on who code just put in the scene."""
    if not lines:
        return ""
    return "\nNew in the scene this turn, show them arriving or already there: " + "; ".join(lines)
