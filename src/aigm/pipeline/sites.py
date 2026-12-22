"""Quest sites the AI makes up, placed on the setting's map by code (D-217).

When a person tells of a place for a job or a rumor, the extractor proposes it in
``quest_sites``: a name, one place type, a line of description and a rough area (a place or
a named feature on the map). Code picks the hex with seeded dice (golden rule 3): one whose
land fits the type, in the area, and not where another place stands. The site is saved like
any place, with its spot on the map under ``at``, and stays for good.
"""

from __future__ import annotations

import re

from aigm.core import GameState, entity_title
from aigm.core.hexes import Hex, distance, neighbours
from aigm.core.worldmap import Atlas, WorldMap
from aigm.dice import Dice
from aigm.pipeline.charts import AT, locate
from aigm.ruleset import JSON, StateDelta

SITES = "quest_sites"
MAX_SITES = 3
"""The most sites one turn may add."""
AREA_HEXES = 3
"""How far from a named place a site may lie, in hexes."""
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
        "required": ["name", "type", "description", "area"],
        "properties": {
            "name": _TEXT,
            "type": {"type": "string", "enum": sorted(TYPES)},
            "description": _TEXT,
            "area": _TEXT,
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
    for row in rows[:MAX_SITES]:
        data = row if isinstance(row, dict) else {}
        name, kind = str(data.get("name") or "").strip(), data.get("type")
        about, area = str(data.get("description") or "").strip(), data.get("area")
        sid = site_id(name)
        if (
            not name
            or not about
            or not isinstance(kind, str)
            or kind not in TYPES
            or not isinstance(area, str)
        ):
            bad.append((row, "a site needs a name, a listed type, a description and an area"))
            continue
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
        (pick,) = dice.roll(1, len(free), label=f"site for {name}")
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
        }
        if (region := _region(state, atlas, world, spot)) is not None:
            value["inside"] = region
        deltas.append(StateDelta("create", sid, "", value))
    return deltas, bad
