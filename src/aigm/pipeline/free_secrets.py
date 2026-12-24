"""Free secrets: prepared facts the player would want, found in many ways (D-195, #768).

A secret is a short fact not tied to a place. A setting pack may list some; the prep step
writes three to five with each adventure (kept on the campaign record under ``secrets``).
Code keeps which are found under ``secrets_found``.

Each turn the brief gives the narrator at most ``OFFERED`` unfound secrets that fit the
scene (they share words with the place, the people present or the player's words). On a
stalled turn (D-193) with none fitting, the move list may offer the first unfound one. The
extractor names a secret the narration revealed and quotes it; code marks it found once, only
if the brief offered it and the quote is in the narration (D-284), so it is never offered
again (golden rule 7).
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass

from aigm.core import CAMPAIGN_TARGET, GameState, entity_title
from aigm.pipeline.appointments import QUOTE_LIMIT, _quoted
from aigm.pipeline.lore import STOP, WORD
from aigm.ruleset import JSON, StateDelta

SECRETS = "secrets"
FOUND = "secrets_found"
FIELD = "secrets_found"
"""The extractor's field naming secrets the narration revealed."""
OFFERED = 2


@dataclass(frozen=True)
class Secret:
    id: str
    text: str


def all_secrets(state: GameState, pack: Sequence[Secret]) -> list[Secret]:
    """The pack's secrets, then those the prep step wrote."""
    rows = (state.campaign or {}).get(SECRETS)
    written = [
        Secret(r["id"], r["text"])
        for r in (rows if isinstance(rows, list) else [])
        if isinstance(r, dict) and isinstance(r.get("id"), str) and isinstance(r.get("text"), str)
    ]
    return [*pack, *written]


def found(state: GameState) -> set[str]:
    kept = (state.campaign or {}).get(FOUND)
    return {f for f in kept if isinstance(f, str)} if isinstance(kept, list) else set()


def _words(text: str) -> set[str]:
    return {w for w in WORD.findall(text.lower()) if len(w) > 3 and w not in STOP}


def offered_secrets(
    state: GameState, pack: Sequence[Secret], said: str, stalled: bool
) -> list[Secret]:
    """Unfound secrets that fit the scene, best first; on a stalled turn with none, the
    first unfound one."""
    known = found(state)
    unfound = [s for s in all_secrets(state, pack) if s.id not in known]
    scene = [said]
    for eid in [*(p.id for p in state.place_chain(state.scene.location)), *state.scene.present]:
        entity = state.entities.get(eid)
        if entity is not None:
            scene += [entity_title(entity.attrs) or "", str(entity.attrs.get("description", ""))]
    words = _words(" ".join(scene))
    scored = [(len(_words(s.text) & words), n, s) for n, s in enumerate(unfound)]
    fitting = [s for score, _, s in sorted(scored, key=lambda r: (-r[0], r[1])) if score > 0]
    if fitting:
        return fitting[:OFFERED]
    return unfound[:1] if stalled else []


def secrets_brief(offer: Sequence[Secret], guide: str) -> str:
    if not offer:
        return ""
    return f"\n{guide}\n" + "\n".join(f"- ({s.id}) {s.text}" for s in offer)


def secret_rows(which: JSON) -> JSON:
    """The field's shape; ``which`` is the schema of an ID."""
    return {
        "type": "array",
        "items": {
            "type": "object",
            "required": ["id", "quote"],
            "properties": {
                "id": which,
                "quote": {
                    "type": "string",
                    "description": "The narration's words that tell it, copied exactly, "
                    f"at most {QUOTE_LIMIT}.",
                },
            },
        },
    }


def secrets_schema(offer: Sequence[Secret]) -> JSON:
    if not offer:
        return {}
    listed = "; ".join(f"{s.id}: {s.text}" for s in offer)
    return {
        FIELD: {
            **secret_rows({"enum": [s.id for s in offer]}),
            "description": f"Secrets the narration revealed to the party ({listed}).",
        }
    }


def secret_deltas(
    report: object, state: GameState, offer: Collection[str], narration: str
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """Secrets the extractor says the narration revealed, checked against the offer and
    the narration."""
    data = report if isinstance(report, dict) else {}
    rows = data.get(FIELD, [])
    before = (state.campaign or {}).get(FOUND)
    kept = [f for f in before if isinstance(f, str)] if isinstance(before, list) else []
    bad: list[tuple[object, str]] = []
    for row in rows if isinstance(rows, list) else [rows]:
        info = row if isinstance(row, dict) else {}
        if info.get("id") not in offer:
            bad.append((row, f"{FIELD} names only secrets the brief offered this turn"))
        elif not _quoted(info.get("quote"), narration):
            bad.append((row, "the quote must be words from the narration"))
        elif info["id"] not in kept:
            kept.append(info["id"])
    if len(kept) == len(found(state)):
        return [], bad
    value = {**(state.campaign or {}), FOUND: kept}
    return [StateDelta("set", CAMPAIGN_TARGET, "", value)], bad
