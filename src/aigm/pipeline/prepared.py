"""A prepared campaign from a setting pack (D-127): hidden GM notes, background and rumors.

Notes live in the pack, never in game state, so neither the player's views nor memory
search can show them. The narrator gets only the notes of the place the party is at and the
places it is inside, so it cannot spoil a site the party hasn't reached.

Rumors are released by code. At creation code shuffles them with seeded dice; a few are
available at a time. A present person may tell the one the brief offers, and the
extractor's ``rumors_heard`` marks it heard. When no available rumor is left unheard, the
next ones open. A rumor whose site the party has already reached is passed over.

A pack may keep its rumors in the listed order (D-156), such as a series of missions: none
is shuffled, one is open at a time, and the next opens once the last one has been heard and
its site reached after that. A site reached early never skips a mission.

A rumor with ``told_in`` is the talk of one place (D-356). It takes no turn in the shuffled
order: while the party is there, that place's rumors come first, in the pack's order.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from string import Template

from aigm.core import CAMPAIGN_TARGET, GameState, display_name, entity_title
from aigm.dice import BACKGROUND, Dice
from aigm.pipeline.items import carried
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
    told_in: str | None = None
    """The place where it is told, and nowhere else (D-356)."""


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


def start_rumors(rumors: Sequence[Rumor], dice: Dice, in_order: bool = False) -> JSON | None:
    """The campaign's rumor record at creation: a seeded order, the first few open; or the
    listed order with one open (D-156)."""
    if not rumors:
        return None
    order = [r.id for r in rumors if r.told_in is None]
    for i in range(len(order) - 1, 0, -1) if not in_order else ():
        (j,) = dice.roll(1, i + 1, label=BACKGROUND + "rumor order")  # Fisher-Yates, logged dice
        order[i], order[j - 1] = order[j - 1], order[i]
    record: JSON = {"order": order, "open": 0, "heard": [], "reached": []}
    if in_order:
        record |= {"in_order": True, "done": []}
    return _released(record, {r.id: r.site for r in rumors})


def _available(record: JSON, sites: Mapping[str, str]) -> list[str]:
    heard, reached = set(record["heard"]), set(record["reached"])
    if record.get("in_order"):
        return [rid for rid in record["order"][: record["open"]] if rid not in heard]
    return [
        rid
        for rid in record["order"][: record["open"]]
        if rid in sites and rid not in heard and sites[rid] not in reached
    ]


def _open(state: GameState, where: str | None, record: JSON, rumors: Sequence[Rumor]) -> list[str]:
    """The rumors that can be told at the place ``where``: its own first (D-356)."""
    here = {place.id for place in state.place_chain(where)}
    heard, reached = set(record["heard"]), set(record["reached"])
    own = [r for r in rumors if r.told_in in here and r.site not in reached]
    return [*(r.id for r in own if r.id not in heard), *_available(record, _shared(rumors))]


def _released(record: JSON, sites: Mapping[str, str]) -> JSON:
    """Open the next rumors while none is left to hear; in listed order, the next one once
    the last is done (heard, then its site reached) or gone from the pack."""
    record = {**record}
    if record.get("in_order"):
        order, done = record["order"], set(record["done"])
        while record["open"] < len(order) and (
            record["open"] == 0 or (last := order[record["open"] - 1]) in done or last not in sites
        ):
            record["open"] += 1
        return record
    while not _available(record, sites) and record["open"] < len(record["order"]):
        record["open"] = min(record["open"] + RUMORS_OPEN, len(record["order"]))
    return record


def _briefed_at(state: GameState, where: str | None) -> str | None:
    """The place a briefing is given: the location-scale place around ``where`` (a town,
    an inn), so a return to any room of it counts; else ``where`` itself."""
    chain = state.place_chain(where)
    return next((p.id for p in chain if p.scale == "location"), where)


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
    available = [
        by_id[rid] for rid in _open(state, state.scene.location, record, rumors) if rid in by_id
    ]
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
    told_at: str | None = None,
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """Code's change to the rumor record this turn: rumors told, sites reached, and the next
    rumors opened. A teller must be present, or have been before anyone left this turn
    (``was_here``). ``told_at`` is where the party was when the talk happened, before any
    move this turn (default: the scene now). Rejected rows come back with why."""
    record = _record(state)
    if record is None:
        return [], []
    sites = _sites(rumors)
    new = {**record, "heard": list(record["heard"]), "reached": list(record["reached"])}
    bad: list[tuple[object, str]] = []
    rows = report.get("rumors_heard", []) if isinstance(report, dict) else []
    tellers = _tellers(state, pcs, was_here)
    told_at = told_at or state.scene.location
    for row in rows if isinstance(rows, list) else []:
        rid = row.get("rumor") if isinstance(row, dict) else None
        if rid not in _open(state, told_at, new, rumors):
            bad.append((row, "only an available rumor not yet heard can be told"))
        elif row.get("teller") not in tellers:
            bad.append((row, "a rumor is told by a person present, not the party"))
        else:
            new["heard"].append(rid)
            if new.get("in_order"):  # where the briefing was given (D-159)
                new["heard_at"] = {
                    **new.get("heard_at", {}),
                    rid: _briefed_at(state, told_at),
                }
    here = {place.id for place in state.place_chain(state.scene.location)}
    new["reached"] += sorted(
        {site for site in sites.values() if site in here} - set(new["reached"])
    )
    if new.get("in_order"):  # a mission is done once its site is reached after it was heard
        new["done"] = [
            *new["done"],
            *(r for r in new["heard"] if sites.get(r) in here and r not in new["done"]),
        ]
        # Finished: the site was reached, and the party is back where the briefing was
        # given (D-159). Code keeps the turn, for advancement.
        finished = dict(new.get("finished", {}))
        for rid in new["done"]:
            back = new.get("heard_at", {}).get(rid) in here and sites.get(rid) not in here
            if rid not in finished and back:
                finished[rid] = state.turn
        if finished:
            new["finished"] = finished
    new = _released(new, _shared(rumors))
    if new == record:
        return [], bad
    campaign = {**(state.campaign or {}), "rumors": new}
    return [StateDelta("set", CAMPAIGN_TARGET, "", campaign)], bad


def lead_sites(state: GameState, rumors: Sequence[Rumor]) -> list[str]:
    """Saved sites of heard rumors the party has not reached yet, in the order heard (D-177);
    in listed order, of the missions not yet done."""
    record = _record(state)
    if record is None:
        return []
    sites = _sites(rumors)
    gone = set(record.get("done", [])) if record.get("in_order") else None
    reached = set(record["reached"])
    return [
        site
        for rid in record["heard"]
        if (site := sites.get(rid)) in state.entities
        and (rid not in gone if gone is not None else site not in reached)
    ]


def leads_brief(state: GameState, sites: Sequence[str], guide: str) -> str:
    """Brief text naming the saved places the party's leads go to, with their descriptions,
    after ``guide``, the leads prompt. A site the party is in already is left out (D-177)."""
    here = {place.id for place in state.place_chain(state.scene.location)}
    lines = []
    for site in sites:
        place = state.entities.get(site)
        if place is None or site in here:
            continue
        line = f"- {display_name(site, entity_title(place.attrs))}"
        if description := place.place_description:
            line += f": {description}"
        lines.append(line)
    return f"\n{guide}\n" + "\n".join(lines) if lines else ""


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


def _shared(rumors: Sequence[Rumor]) -> dict[str, str]:
    """The sites of the rumors told anywhere. One that a newer pack keeps to a place, or
    dropped, may still stand in an older campaign's order, and must not hold it up."""
    return {r.id: r.site for r in rumors if r.told_in is None}


@dataclass(frozen=True)
class Goal:
    """A campaign goal made of hidden pieces (D-127): the piece's item name, how many there
    are, the sites that may hold one and how many the party starts with."""

    item: str
    pieces: int
    sites: tuple[str, ...]
    given: int = 0


def start_goal(goal: Goal | None, dice: Dice) -> JSON | None:
    """The goal's record at creation: the holding sites, picked with seeded dice."""
    if goal is None:
        return None
    pool, sites = list(goal.sites), []
    for _ in range(goal.pieces - goal.given):
        (n,) = dice.roll(1, len(pool), label=BACKGROUND + "hidden piece")
        sites.append(pool.pop(n - 1))
    return {"sites": sites, "found": []}


def _goal_record(state: GameState) -> JSON | None:
    record = (state.campaign or {}).get("goal")
    return record if isinstance(record, dict) else None


def _hidden_here(state: GameState, also_at: str | None = None) -> list[str]:
    """Holding sites in the party's place chain (or ``also_at``'s, where they were at the
    start of the turn) whose piece is not yet taken."""
    record = _goal_record(state)
    if record is None:
        return []
    here = {p.id for at in (state.scene.location, also_at) for p in state.place_chain(at)}
    return [s for s in record["sites"] if s in here and s not in record["found"]]


def held(state: GameState, pcs: Collection[str], item: str) -> int:
    """How many of ``item`` the party carries, matched without case or extra spaces."""
    total = 0
    name = _item_name(item)
    for pc in pcs:
        entity = state.entities.get(pc)
        if entity is not None:
            total += sum(n for k, n in carried(entity.attrs).items() if _item_name(k) == name)
    return total


def goal_brief(
    state: GameState,
    goal: Goal | None,
    gates: Mapping[str, Mapping[str, int]],
    pcs: Collection[str],
    guides: tuple[str, str],
) -> str:
    """Brief text: a piece hidden here, and the places still shut to the party. ``guides``
    are the piece and shut prompts."""
    piece, shut_guide = guides
    lines = []
    if goal is not None and (count := len(_hidden_here(state))):
        lines.append("\n" + Template(piece).safe_substitute(count=count, item=goal.item))
    shut = [
        f"{display_name(pid, entity_title(p.attrs) if (p := state.entities.get(pid)) else None)}"
        f" (needs {', '.join(f'{n} {k}' for k, n in need.items())})"
        for pid, need in gates.items()
        if gate_refusal(state, gates, pcs, pid) is not None
    ]
    if shut:
        lines.append("\n" + Template(shut_guide).safe_substitute(places="; ".join(shut)))
    return "".join(lines)


def gate_refusal(
    state: GameState, gates: Mapping[str, Mapping[str, int]], pcs: Collection[str], to: str
) -> str | None:
    """Why the party can't move to ``to``: a place in its chain is gated by items they
    don't hold. ``None`` when the way is open."""
    for place in state.place_chain(to):
        for item, count in gates.get(place.id, {}).items():
            if held(state, pcs, item) < count:
                name = entity_title(place.attrs) or place.id
                return f"{name} is shut until the party holds {count} {item}"
    return None


def _item_name(name: object) -> str | None:
    """An item name as code keeps it (whitespace collapsed), in lower case for matching."""
    return " ".join(name.split()).lower() if isinstance(name, str) else None


def piece_rows(
    report: object,
    state: GameState,
    goal: Goal | None,
    pcs: Collection[str],
    was_at: str | None = None,
) -> tuple[object, list[tuple[object, str]], list[tuple[object, str]]]:
    """Check the goal's pieces in the extractor's ``items`` rows: a piece is gained only by a
    player character, one at a time, at a holding site whose piece is still there (here or
    where the party was at the start of the turn, ``was_at``), one per site.

    Returns the report without the piece rows that failed, the claims (each kept row with
    its site) and the rejected rows with why. Mark the sites found with :func:`found_delta`
    only after the items step accepted the rows."""
    record = _goal_record(state)
    rows = report.get("items") if isinstance(report, dict) else None
    if goal is None or record is None or not isinstance(rows, list):
        return report, [], []
    hidden = _hidden_here(state, was_at)
    kept: list[object] = []
    claims: list[tuple[object, str]] = []
    bad: list[tuple[object, str]] = []
    for row in rows:
        if not isinstance(row, dict) or _item_name(row.get("item")) != _item_name(goal.item):
            kept.append(row)
        elif row.get("change") != "gained":
            kept.append(row)  # once taken, a piece is an ordinary item
        elif (
            row.get("id") not in pcs
            or row.get("count", 1) != 1
            or type(row.get("count", 1)) is not int
        ):
            bad.append((row, f"one {goal.item} at a time is gained by a player character"))
        elif not hidden:
            bad.append((row, f"no {goal.item} is hidden here"))
        else:
            claims.append((row, hidden.pop(0)))
            kept.append(row)
    return {**report, "items": kept}, claims, bad


def found_delta(
    state: GameState, claims: Sequence[tuple[object, str]], rejected: Sequence[tuple[object, str]]
) -> list[StateDelta]:
    """The goal record's change for the claimed pieces the items step accepted."""
    record = _goal_record(state)
    refused = [row for row, _ in rejected]
    found = [site for row, site in claims if not any(row is r for r in refused)]
    if record is None or not found:
        return []
    campaign = {**(state.campaign or {}), "goal": {**record, "found": [*record["found"], *found]}}
    return [StateDelta("set", CAMPAIGN_TARGET, "", campaign)]


def goal_reached(state: GameState, goal: Goal | None) -> bool:
    """Whether every piece of the goal is found (the start's pieces count as found)."""
    record = _goal_record(state)
    if goal is None or record is None:
        return False
    return goal.given + len(record["found"]) >= goal.pieces
