"""A prepared campaign from a setting pack (D-127): hidden GM notes, background and rumors.

Notes live in the pack, never in game state, so neither the player's views nor memory
search can show them. The narrator gets only the notes of the place the party is at and the
places it is inside, so it cannot spoil a site the party hasn't reached.

Rumors are released by code. At creation code shuffles them with seeded dice; a few are
available at a time. A present person may tell the one the brief offers, and the
extractor's ``rumors_heard`` marks it heard. When no available rumor is left unheard, the
next ones open. A rumor whose site the party has already reached is passed over.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from string import Template

from aigm.core import CAMPAIGN_TARGET, GameState, display_name, entity_title
from aigm.dice import BACKGROUND, Dice
from aigm.ruleset import JSON, StateDelta

RUMORS_OPEN = 3
"""How many rumors open at a time (D-127: two or three)."""
RUMOR_LIMIT = 60
"""Words in a rumor's text."""


@dataclass(frozen=True)
class Rumor:
    """A lead the party may hear, pointing to a site (a place ID in the pack)."""

    id: str
    text: str
    site: str


def rumors_heard_schema(rumor: Rumor) -> JSON:
    """The extractor's ``rumors_heard`` field on a turn the brief offered ``rumor``."""
    return {
        "type": "array",
        "description": f"A present person told the party this rumor this turn: {rumor.text}",
        "items": {
            "type": "object",
            "required": ["rumor", "teller"],
            "properties": {"rumor": {"enum": [rumor.id]}, "teller": {"type": "string"}},
        },
    }


def notes_brief(
    state: GameState, notes: Mapping[str, str], background: str | None, guide: str
) -> str:
    """Brief text: the campaign background and the notes of the current place chain, after
    ``guide``, the gm_notes prompt."""
    lines = [f"- Campaign background: {background}"] if background else []
    for place in reversed(state.place_chain(state.scene.location)):
        if text := notes.get(place.id):
            lines.append(f"- {display_name(place.id, entity_title(place.attrs))}: {text}")
    if not lines:
        return ""
    return f"\n{guide}\n" + "\n".join(lines)


def start_rumors(rumors: Sequence[Rumor], dice: Dice) -> JSON | None:
    """The campaign's rumor record at creation: a seeded order, the first few open."""
    if not rumors:
        return None
    order = [r.id for r in rumors]
    for i in range(len(order) - 1, 0, -1):  # Fisher-Yates with logged dice (golden rule 3)
        (j,) = dice.roll(1, i + 1, label=BACKGROUND + "rumor order")
        order[i], order[j - 1] = order[j - 1], order[i]
    record: JSON = {"order": order, "open": 0, "heard": [], "reached": []}
    return _released(record, {r.id: r.site for r in rumors})


def _available(record: JSON, sites: Mapping[str, str]) -> list[str]:
    heard, reached = set(record["heard"]), set(record["reached"])
    return [
        rid
        for rid in record["order"][: record["open"]]
        if rid not in heard and sites.get(rid) not in reached
    ]


def _released(record: JSON, sites: Mapping[str, str]) -> JSON:
    """Open the next rumors while none is left to hear."""
    record = {**record}
    while not _available(record, sites) and record["open"] < len(record["order"]):
        record["open"] = min(record["open"] + RUMORS_OPEN, len(record["order"]))
    return record


def _record(state: GameState) -> JSON | None:
    record = (state.campaign or {}).get("rumors")
    return record if isinstance(record, dict) else None


def _tellers(state: GameState, pcs: Collection[str], was_here: Collection[str] = ()) -> list[str]:
    return [
        eid
        for eid in dict.fromkeys([*state.scene.present, *was_here])
        if eid not in pcs and (e := state.entities.get(eid)) is not None and e.kind == "character"
    ]


def offered_rumor(state: GameState, rumors: Sequence[Rumor], pcs: Collection[str]) -> Rumor | None:
    """The rumor a present person may tell this turn: the first available one, if anyone
    but the party is here and no fight is on."""
    record = _record(state)
    if record is None or state.fight or not _tellers(state, pcs):
        return None
    by_id = {r.id: r for r in rumors}
    available = [by_id[rid] for rid in _available(record, _sites(rumors)) if rid in by_id]
    return available[0] if available else None


def rumors_brief(state: GameState, rumor: Rumor | None, guide: str) -> str:
    """Brief text offering one rumor to whoever present fits to tell it: ``guide``, the
    rumors prompt, filled with the rumor."""
    if rumor is None:
        return ""
    site = state.entities.get(rumor.site)
    where = display_name(rumor.site, entity_title(site.attrs) if site else None)
    return "\n" + Template(guide).safe_substitute(site=where, text=rumor.text)


def rumor_deltas(
    report: object,
    state: GameState,
    rumors: Sequence[Rumor],
    pcs: Collection[str],
    was_here: Collection[str] = (),
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """Code's change to the rumor record this turn: rumors told, sites reached, and the next
    rumors opened. A teller must be present, or have been before anyone left this turn
    (``was_here``). Rejected rows come back with why."""
    record = _record(state)
    if record is None:
        return [], []
    sites = _sites(rumors)
    new = {**record, "heard": list(record["heard"]), "reached": list(record["reached"])}
    bad: list[tuple[object, str]] = []
    rows = report.get("rumors_heard", []) if isinstance(report, dict) else []
    tellers = _tellers(state, pcs, was_here)
    for row in rows if isinstance(rows, list) else []:
        rid = row.get("rumor") if isinstance(row, dict) else None
        if rid not in _available(new, sites):
            bad.append((row, "only an available rumor not yet heard can be told"))
        elif row.get("teller") not in tellers:
            bad.append((row, "a rumor is told by a person present, not the party"))
        else:
            new["heard"].append(rid)
    here = {place.id for place in state.place_chain(state.scene.location)}
    new["reached"] += sorted(
        {site for site in sites.values() if site in here} - set(new["reached"])
    )
    new = _released(new, sites)
    if new == record:
        return [], bad
    campaign = {**(state.campaign or {}), "rumors": new}
    return [StateDelta("set", CAMPAIGN_TARGET, "", campaign)], bad


def heard_rumors(state: GameState, rumors: Sequence[Rumor]) -> list[tuple[str, str]]:
    """``(text, site name)`` of each heard rumor, in the order heard, for the Jobs tab."""
    record = _record(state)
    if record is None:
        return []
    by_id = {r.id: r for r in rumors}
    out = []
    for rid in record["heard"]:
        if (rumor := by_id.get(rid)) is not None:
            site = state.entities.get(rumor.site)
            out.append((rumor.text, (entity_title(site.attrs) if site else None) or rumor.site))
    return out


def _sites(rumors: Sequence[Rumor]) -> dict[str, str]:
    return {r.id: r.site for r in rumors}
