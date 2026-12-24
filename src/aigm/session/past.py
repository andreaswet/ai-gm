"""People from a hero's past, made at character creation (D-276, #994).

The player names up to three and says what each is to the hero. Code makes them real
characters with a starting relationship when the hero is finished: a companion at the hero's
side, the others somewhere in the world, where they can turn up later (D-147)."""

from __future__ import annotations

import re
from collections.abc import Sequence

from aigm.core import Entity, GameState
from aigm.pipeline.companions import BOND, COMPANION
from aigm.pipeline.minds import KNOWS, KNOWS_PLAYER
from aigm.pipeline.relations import RELATIONSHIP, start
from aigm.pipeline.returns import LAST_DAY, today
from aigm.ruleset import JSON, ClockUnit, CreationError

PAST = "past_people"
"""The creator page's ID, and where the rows are kept with the unfinished character."""
MOST = 3
NAME_LIMIT, LINE_LIMIT = 40, 120
KINDS = {
    "companion": ("Companion: at your side", 30),
    "family": ("Family: out in the world", 40),
    "rival": ("Rival: hopes you fail", -45),
    "enemy": ("Enemy: wants you gone", -80),
}
"""What someone is to the hero: the words on the page, and where their score starts (D-067)."""


def checked(rows: Sequence[tuple[str, str, str]]) -> list[JSON]:
    """The rows the player filled in, as ``(kind, name, line)``; a row with no kind and no
    name is left out. Raises :class:`CreationError` with the reason when one can't be used."""
    out: list[JSON] = []
    for kind, name, line in rows[:MOST]:
        name, line = " ".join(name.split()), " ".join(line.split())
        if not kind and not name:
            continue
        if kind not in KINDS:
            raise CreationError(f"Say what {name or 'this person'} is to you.")
        if not name or len(name) > NAME_LIMIT:
            raise CreationError(f"Give your {kind} a name of 1 to {NAME_LIMIT} characters.")
        if len(line) > LINE_LIMIT:
            raise CreationError(f"Keep the line about {name} to {LINE_LIMIT} characters.")
        if kind == "companion" and any(p["kind"] == kind for p in out):
            raise CreationError("Only one companion can travel with you from the start.")
        out.append({"kind": kind, "name": name, "line": line})
    return out


def bring_in(state: GameState, pc: str, people: Sequence[JSON], units: Sequence[ClockUnit]) -> None:
    """Put the people into the starting ``state``."""
    hero = state.entities[pc].attrs.get("name") or "the hero"
    for person in people:
        kind, name, line = person["kind"], person["name"], person["line"]
        stem = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "person"
        eid = next(i for n in range(1, 99) if (i := stem if n == 1 else f"{stem}_{n}") not in
                   state.entities)  # fmt: skip
        attrs: JSON = {
            "name": name,
            "role": f"{hero}'s {kind}",
            KNOWS_PLAYER: KNOWS[-1],
            RELATIONSHIP: {**(start("curious") or {}), "score": KINDS[kind][1]},
        }
        if line:
            attrs["description"] = line
        if (day := today(state, units)) is not None:
            attrs[LAST_DAY] = day
        if kind == "companion":
            attrs[COMPANION] = True
            attrs[BOND] = {
                "agreed_by": pc,
                "approves": f"standing by {hero}",
                "disapproves": "being lied to or left behind",
                "goal": f"see {hero} through this",
                "step": 0,
            }
            state.scene.present.append(eid)
        state.add(Entity(eid, "character", attrs))
