"""Quest sites the AI makes up, placed on the setting's map by code (D-217).

When a person tells of a place for a job or a rumor, the extractor proposes it in
``quest_sites``: a name, one place type, a line of description and a rough area (a place or
a named feature on the map). Code picks the hex with seeded dice (golden rule 3): one whose
land fits the type, in the area, and not where another place stands. The site is saved like
any place, with its spot on the map under ``at``, and stays for good.

Each site is a vague rumor (only an area is known, shown as a soft circle off the true
spot) or an exact lead. A vague one becomes exact when the extractor quotes the narration
telling the spot, or when the party gets there. A vague one may have a map in two to four
pieces (D-257): each piece the party gets makes the circle smaller, and the last makes the
lead exact. Code rolls in secret, one time in six,
that a site's promise is false; only the narrator is told.
"""

from __future__ import annotations

import re
from dataclasses import replace

from aigm.core import CAMPAIGN_TARGET, GameState, display_name, entity_title
from aigm.core.hexes import Hex, distance, neighbours
from aigm.core.worldmap import Atlas, WorldMap
from aigm.dice import BACKGROUND, Dice
from aigm.pipeline.appointments import _quoted
from aigm.pipeline.charts import AREA, AT, EXACT, LEAD, NEAR_NAME, VAGUE, here_on_map, locate, vague
from aigm.ruleset import JSON, StateDelta

SITES = "quest_sites"
MAX_SITES = 3
"""The most sites one turn may add."""
AREA_HEXES = 3
"""How far from a named place a site may lie, in hexes."""
RADIUS = 2
"""A vague lead's circle, in hexes; the true spot lies inside it. A map in pieces starts
wider, by one hex for each piece missing after the first."""
FALSE_ONE_IN = 6
"""A made site's promise is false one time in this many (D-217)."""
FALSE_LEADS = "false_leads"
"""The campaign record's list of sites whose promise is false, kept from the player."""
FOUND = "lead_found"
"""Set once the party reaches a made site."""
TOLD = "lead_told"
"""The rumor or job as the teller put it."""
UNHEARD = "unheard"
"""Set by code on a place the prep step made, until the party hears of it (D-303)."""
TORN = "lead_map"
"""A vague lead's map in pieces (D-257): ``{"of": how many, "held": [what each piece the
party holds is]}``."""
PIECES = (2, 3, 4)
PIECE_WORDS = 8
MAP_PIECES = "map_pieces"
MAP_PIECES_SCHEMA: JSON = {
    "type": "array",
    "description": "Pieces of a treasure map the party got hold of this turn.",
    "items": {
        "type": "object",
        "required": ["site", "piece", "quote"],
        "properties": {
            "site": {"type": "string"},
            "piece": {"type": "string"},
            "quote": {"type": "string"},
        },
    },
}
LEARNED = "spots_learned"
LEARNED_SCHEMA: JSON = {
    "type": "array",
    "description": "Vague leads whose exact spot the party learned this turn.",
    "items": {
        "type": "object",
        "required": ["site", "quote"],
        "properties": {"site": {"type": "string"}, "quote": {"type": "string"}},
    },
}
COAST, INLAND, ROUGH, OFFSHORE = "coast", "inland", "rough", "offshore"
TYPES: dict[str, tuple[str, ...]] = {
    "camp": (COAST, INLAND),
    "cove": (COAST,),
    "wreck": (OFFSHORE, COAST),
    "cave": (COAST, ROUGH),
    "ruin": (COAST, INLAND),
    "watchtower": (COAST, ROUGH),
    "shrine": (COAST, INLAND),
    "hut": (COAST, INLAND),
    "village": (COAST, INLAND),
    "cache": (COAST, INLAND),
}
"""Each place type and the ground it may stand on: the coast (land beside water), inland
land, rough land (a step there costs more, such as hills), or water beside land."""
_TEXT: JSON = {"type": "string"}
SITES_SCHEMA: JSON = {
    "type": "array",
    "description": "Places a person told of this turn for a job or a rumor, not yet saved.",
    "items": {
        "type": "object",
        "required": ["name", "type", "description", "area", "lead", "told"],
        "properties": {
            "name": _TEXT,
            "type": {"type": "string", "enum": sorted(TYPES)},
            "description": _TEXT,
            "area": _TEXT,
            "lead": {"type": "string", "enum": [VAGUE, EXACT]},
            "told": _TEXT,
            "pieces": {"type": "integer", "enum": list(PIECES)},
        },
    },
}


def site_id(name: str) -> str:
    """The ID a site's name gives, as prep's new sites get (D-199)."""
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40]


def fits(world: WorldMap, h: Hex, kind: str) -> bool:
    """Whether a site of this type may stand on this hex."""
    land = world.land(h)
    if land is None:
        return False
    grounds = TYPES[kind]
    if land.water:
        return OFFSHORE in grounds and any(
            not world.is_water(n) for n in neighbours(h) if world.inside(n)
        )
    coast = world.is_coast(h)
    return (
        (COAST in grounds and coast)
        or (INLAND in grounds and not coast)
        or (ROUGH in grounds and land.cost > 1)
    )


def _area(state: GameState, atlas: Atlas, area: str) -> tuple[WorldMap, set[Hex]] | None:
    """The hexes a rough area names: a named feature and the ring around it, or the hexes
    near a place."""
    key = area.strip().casefold()
    for world in atlas.maps.values():
        if (feature := world.feature(key)) is not None:
            ring = {n for h in feature.hexes for n in neighbours(h) if world.inside(n)}
            return world, set(feature.hexes) | ring
    for entity in state.entities.values():
        if entity.kind != "place":
            continue
        if key not in (entity.id.casefold(), (entity_title(entity.attrs) or "").casefold()):
            continue
        if (found := locate(state, atlas, entity.id)) is not None:
            world, at = found
            near = {
                (c, r)
                for c in range(at[0] - AREA_HEXES, at[0] + AREA_HEXES + 1)
                for r in range(at[1] - AREA_HEXES, at[1] + AREA_HEXES + 1)
                if world.inside((c, r)) and distance(at, (c, r)) <= AREA_HEXES
            }
            return world, near
    return None


def _taken(state: GameState, atlas: Atlas, world: WorldMap) -> set[Hex]:
    return {
        found[1]
        for e in state.entities.values()
        if e.kind == "place" and (found := locate(state, atlas, e.id)) and found[0].id == world.id
    }


def _region(state: GameState, atlas: Atlas, world: WorldMap, h: Hex) -> str | None:
    """The region a site lies in: the nearest region place on the same map."""
    regions = [
        (distance(h, found[1]), e.id)
        for e in state.entities.values()
        if e.kind == "place"
        and e.scale == "region"
        and e.attrs.get("beyond") is not True
        and (found := locate(state, atlas, e.id))
        and found[0].id == world.id
    ]
    return min(regions)[1] if regions else None


def _circle(
    world: WorldMap, spot: Hex, radius: int, name: str, dice: Dice, old: object = None
) -> JSON:
    """A circle around a centre off the spot, the spot inside it, and inside the ``old``
    circle when there is one."""
    middles = sorted(
        (c, r)
        for c in range(spot[0] - radius + 1, spot[0] + radius)
        for r in range(spot[1] - radius + 1, spot[1] + radius)
        if world.inside((c, r)) and 0 < distance(spot, (c, r)) < radius
    )
    if isinstance(old, dict):
        (col, row), slack = old["hex"], old["radius"] - radius
        middles = [m for m in middles if distance((col, row), m) <= slack] or middles
    (mid,) = dice.roll(1, len(middles), label=BACKGROUND + f"area for {name}")
    return {"hex": list(middles[mid - 1]), "radius": radius}


def site_deltas(
    output: object, state: GameState, atlas: Atlas | None, dice: Dice
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """New places for the sites the extractor proposed, each on a hex code picked, and the
    rows refused with why."""
    rows = output.get(SITES) if isinstance(output, dict) else None
    if atlas is None or not isinstance(rows, list):
        return [], []
    deltas: list[StateDelta] = []
    bad: list[tuple[object, str]] = []
    names = {
        (entity_title(e.attrs) or "").casefold()
        for e in state.entities.values()
        if e.kind == "place"
    }
    placed: dict[str, set[Hex]] = {}
    false: list[str] = []
    for row in rows[:MAX_SITES]:
        data = row if isinstance(row, dict) else {}
        name, kind = str(data.get("name") or "").strip(), data.get("type")
        about, area = str(data.get("description") or "").strip(), data.get("area")
        pieces = data.get("pieces")
        lead, told = data.get("lead"), " ".join(str(data.get("told") or "").split()[:60])
        sid = site_id(name)
        if (
            not name
            or not about
            or not isinstance(kind, str)
            or kind not in TYPES
            or not isinstance(area, str)
            or not told
        ):
            bad.append(
                (
                    row,
                    "a site needs a name, a listed type, a description, an area and what was told",
                )
            )
            continue
        if lead not in (VAGUE, EXACT):
            bad.append((row, "a site's lead is vague (an area) or exact (the place)"))
            continue
        if pieces is not None:
            if type(pieces) is not int or pieces not in PIECES:
                bad.append((row, "a treasure map has two to four pieces"))
                continue
            lead = VAGUE  # whoever needs a map doesn't know the spot
        if name.casefold() in names or not sid or sid in state.entities:
            bad.append((row, "a place by that name is already kept"))
            continue
        found = _area(state, atlas, area)
        if found is None:
            bad.append((row, "the area must name a place or a feature on the map"))
            continue
        world, hexes = found
        taken = _taken(state, atlas, world) | placed.get(world.id, set())
        free = sorted(h for h in hexes if h not in taken and fits(world, h, kind))
        if not free:
            bad.append((row, f"no free {kind} ground in that area: name another area"))
            continue
        (pick,) = dice.roll(1, len(free), label=BACKGROUND + f"site for {name}")
        spot = free[pick - 1]
        placed.setdefault(world.id, set()).add(spot)
        names.add(name.casefold())
        value: JSON = {
            "kind": "place",
            "name": name,
            "scale": "location",
            "description": " ".join(about.split()[:60]),
            "type": kind,
            AT: {"map": world.id, "hex": list(spot)},
            LEAD: lead,
            TOLD: told,
        }
        if lead == VAGUE:
            radius = RADIUS + pieces - 1 if pieces else RADIUS
            value[AREA] = _circle(world, spot, radius, name, dice)
            value[NEAR_NAME] = area.strip()
            if pieces:
                value[TORN] = {"of": pieces, "held": []}
        if (region := _region(state, atlas, world, spot)) is not None:
            value["inside"] = region
        deltas.append(StateDelta("create", sid, "", value))
        if (
            dice.roll(1, FALSE_ONE_IN, label=BACKGROUND + f"is {name} true")[0] == 1
        ):  # secret (D-217)
            false.append(sid)
    if false:
        campaign = state.campaign or {}
        listed = [*campaign.get(FALSE_LEADS, []), *false]
        deltas.append(StateDelta("set", CAMPAIGN_TARGET, "", {**campaign, FALSE_LEADS: listed}))
    return deltas, bad


def prep_spots(
    deltas: list[StateDelta], state: GameState, atlas: Atlas | None, dice: Dice
) -> list[StateDelta]:
    """The prep step's new sites with their spots on the map (D-303): in the region they lie
    in, on its own land near a place code knows, never on another place's hex. One with no
    free ground there, such as on an island one hex wide, gets no spot. A site with a spot
    stays off the player's map until it is told of or reached."""
    out: list[StateDelta] = []
    placed: dict[str, set[Hex]] = {}
    for delta in deltas:
        value = delta.value
        if (
            atlas is not None
            and delta.op == "create"
            and isinstance(value, dict)
            and value.get("kind") == "place"
            and value.get("scale") == "location"
            and (found := _own_land(state, atlas, str(value.get("inside")))) is not None
        ):
            world, land = found
            free = land - _taken(state, atlas, world) - placed.get(world.id, set())
            if (kind := value.get("type")) in TYPES:
                # Only the water beside it: more land there is past its edge or another's.
                ring = {n for h in land for n in neighbours(h) if world.inside(n)}
                shore = {n for n in ring if world.is_water(n)}
                free |= shore - _taken(state, atlas, world) - placed.get(world.id, set())
                free = {h for h in free if fits(world, h, kind)}
            if free:
                label = BACKGROUND + f"site for {value['name']}"
                (pick,) = dice.roll(1, len(free), label=label)
                spot = sorted(free)[pick - 1]
                placed.setdefault(world.id, set()).add(spot)
                value = {**value, AT: {"map": world.id, "hex": list(spot)}, UNHEARD: True}
        out.append(replace(delta, value=value))
    return out


def _own_land(state: GameState, atlas: Atlas, region: str) -> tuple[WorldMap, set[Hex]] | None:
    """The land of a region within ``AREA_HEXES`` steps, without crossing water, of where the
    region or a place inside it stands."""
    spots = [
        found
        for e in state.entities.values()
        if e.kind == "place" and region in (e.id, e.attrs.get("inside"))
        if (found := locate(state, atlas, e.id)) is not None
    ]
    if not spots:
        return None
    world = spots[0][0]
    edge = {h for w, h in spots if w.id == world.id and not world.is_water(h)}
    land = set(edge)
    for _ in range(AREA_HEXES):
        edge = {n for h in edge for n in neighbours(h) if world.inside(n)} - land
        edge = {h for h in edge if not world.is_water(h)}
        land |= edge
    return world, {h for h in land if _region(state, atlas, world, h) == region}


def unheard(state: GameState, place_id: str) -> bool:
    """Whether the party has yet to hear of a place the prep step made (D-303)."""
    entity = state.entities.get(place_id)
    return entity is not None and entity.attrs.get(UNHEARD) is True


def told_deltas(state: GameState, narration: str) -> list[StateDelta]:
    """Prep's sites the narration names, or the party is at, go on the player's map."""
    chain = {p.id for p in state.place_chain(state.scene.location)}
    text = narration.casefold()
    return [
        StateDelta("set", e.id, UNHEARD, None)
        for e in state.entities.values()
        if e.attrs.get(UNHEARD) is True
        and (
            e.id in chain
            or re.search(rf"\b{re.escape((entity_title(e.attrs) or e.id).casefold())}\b", text)
        )
    ]


def vague_sites(state: GameState) -> list[str]:
    """Places the party knows only the area of."""
    return [
        e.id for e in state.entities.values() if e.kind == "place" and e.attrs.get(LEAD) == VAGUE
    ]


def torn_map(state: GameState, site: object) -> tuple[int, list[str]] | None:
    """How many pieces a place's map has and what each piece the party holds is, or
    ``None`` when no map in pieces leads there (D-257)."""
    entity = state.entities.get(site) if isinstance(site, str) else None
    torn = entity.attrs.get(TORN) if entity is not None else None
    return (torn["of"], list(torn["held"])) if isinstance(torn, dict) else None


def map_lines(state: GameState) -> str:
    """One line for each map with pieces missing: the place, and the pieces held."""
    lines = []
    for sid in vague_sites(state):
        if (torn := torn_map(state, sid)) is not None:
            of, held = torn
            has = f": {'; '.join(held)}" if held else ""
            title = display_name(sid, entity_title(state.entities[sid].attrs))
            lines.append(f"- {title}: the party holds {len(held)} of {of} pieces{has}")
    return "\n".join(lines)


def piece_deltas(
    output: object, state: GameState, atlas: Atlas | None, narration: str, dice: Dice
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """Map pieces the party got, as the extractor quotes the narration (D-257): each makes
    the circle smaller, and the last makes the lead exact. Rows refused come with why."""
    rows = output.get(MAP_PIECES) if isinstance(output, dict) else None
    bad: list[tuple[object, str]] = []
    got: dict[str, list[str]] = {}
    for row in rows if isinstance(rows, list) else []:
        data = row if isinstance(row, dict) else {}
        sid = data.get("site")
        piece = " ".join(str(data.get("piece") or "").split())
        torn = torn_map(state, sid)
        if torn is None or not isinstance(sid, str):
            bad.append((row, "no map in pieces leads to that place"))
            continue
        of, had = torn
        held = [*had, *got.get(sid, [])]
        if len(held) >= of:
            bad.append((row, "the party holds every piece of that map"))
        elif not vague(state, sid):
            bad.append((row, "the party knows that spot already"))
        elif not piece or len(piece.split()) > PIECE_WORDS:
            bad.append((row, f"say which piece it is, in at most {PIECE_WORDS} words"))
        elif piece.casefold() in (h.casefold() for h in held):
            bad.append((row, "the party holds that piece already"))
        elif not _quoted(data.get("quote"), narration):
            bad.append((row, "quote the narration's words that give the piece"))
        else:
            got.setdefault(sid, []).append(piece)
    deltas: list[StateDelta] = []
    for sid, new in got.items():
        of, had = torn_map(state, sid) or (0, [])
        held = [*had, *new]
        deltas.append(StateDelta("set", sid, TORN, {"of": of, "held": held}))
        if len(held) == of:
            deltas.append(StateDelta("set", sid, LEAD, EXACT))
        elif atlas is not None and (found := locate(state, atlas, sid)) is not None:
            attrs = state.entities[sid].attrs
            name, radius = entity_title(attrs) or sid, RADIUS + of - len(held) - 1
            area = _circle(*found, radius, name, dice, attrs.get(AREA))
            deltas.append(StateDelta("set", sid, AREA, area))
    return deltas, bad


def learned_deltas(
    output: object, state: GameState, atlas: Atlas | None, narration: str
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """Vague leads made exact: the spot told in the narration, as the extractor quotes it,
    or the party there. A place a map piece is reported for this turn, even one refused, doesn't
    have its spot told too (D-257). Rows refused come back with why."""
    deltas: list[StateDelta] = []
    bad: list[tuple[object, str]] = []
    open_ = set(vague_sites(state))
    rows = output.get(LEARNED) if isinstance(output, dict) else None
    pieces = output.get(MAP_PIECES) if isinstance(output, dict) else None
    pieces = pieces if isinstance(pieces, list) else []
    pieced = [row.get("site") for row in pieces if isinstance(row, dict)]
    for row in rows if isinstance(rows, list) else []:
        data = row if isinstance(row, dict) else {}
        sid = data.get("site")
        if not isinstance(sid, str) or sid not in open_:
            bad.append((row, "only a vague lead's spot can be learned"))
        elif sid in pieced:
            bad.append((row, "a map piece makes the area smaller, it doesn't tell the spot"))
        elif not _quoted(data.get("quote"), narration):
            bad.append((row, "quote the narration's words that tell the spot"))
        else:
            open_.discard(sid)
            deltas.append(StateDelta("set", sid, LEAD, EXACT))
    chain = {p.id for p in state.place_chain(state.scene.location)}
    here = here_on_map(state, atlas) if atlas is not None else None
    for sid in open_leads(state):
        spot = locate(state, atlas, sid) if atlas is not None else None
        if sid in chain or (here and spot and (here[0].id, here[1]) == (spot[0].id, spot[1])):
            if sid in open_:
                deltas.append(StateDelta("set", sid, LEAD, EXACT))
            deltas.append(StateDelta("set", sid, FOUND, True))
    return deltas, bad


def open_leads(state: GameState) -> list[str]:
    """Made sites the party has a lead to and hasn't reached yet, for the narrator."""
    return [
        e.id
        for e in state.entities.values()
        if e.kind == "place" and e.attrs.get(LEAD) in (VAGUE, EXACT) and not e.attrs.get(FOUND)
    ]


def false_leads(state: GameState) -> list[str]:
    """Made sites whose promise is false, for the narrator only."""
    listed = (state.campaign or {}).get(FALSE_LEADS)
    return [s for s in listed if s in state.entities] if isinstance(listed, list) else []


def piece_count(state: GameState, site: str) -> tuple[int, int] | None:
    """``(held, in all)`` of a place's map in pieces, or ``None`` without one."""
    torn = torn_map(state, site)
    return (len(torn[1]), torn[0]) if torn is not None else None


def made_rumors(state: GameState) -> list[tuple[str, str, tuple[int, int] | None]]:
    """``(what was told, where it points, map pieces held and in all)`` of each made site,
    for the Jobs tab."""
    out = []
    for e in state.entities.values():
        if e.kind != "place" or e.attrs.get(LEAD) not in (VAGUE, EXACT):
            continue
        where = entity_title(e.attrs) or e.id
        if e.attrs[LEAD] == VAGUE and (near := e.attrs.get(NEAR_NAME)):
            where = f"{where}, somewhere around {near}"
        out.append(
            (str(e.attrs.get(TOLD) or e.place_description or ""), where, piece_count(state, e.id))
        )
    return out


def false_brief(state: GameState, sites: list[str], guide: str) -> str:
    """The narrator's secret lines on false leads not yet reached, after ``guide``."""
    lines = [
        f"- {display_name(sid, entity_title(state.entities[sid].attrs))}"
        for sid in sites
        if not state.entities[sid].attrs.get(FOUND)
        or sid in {p.id for p in state.place_chain(state.scene.location)}
    ]
    return f"\n{guide.strip()}\n" + "\n".join(lines) if lines else ""
