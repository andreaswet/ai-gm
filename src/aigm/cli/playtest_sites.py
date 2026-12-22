"""What a play-test records about the map: quest places made in play, the ways code
works out to them, and how varied the made-up quests are (D-217, D-225, #857)."""

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from aigm.core import GameState, entity_title
from aigm.core.worldmap import Atlas
from aigm.dice import BACKGROUND, Roll
from aigm.pipeline.charts import AT, EXACT, LEAD, NEAR_NAME, VAGUE, route_to
from aigm.pipeline.sites import FOUND, TOLD, false_leads
from aigm.pipeline.sparks import KINDS, WHERE

from .playtest_scenario import MAP_KINDS, Check, CheckResult

_SPARKS = {BACKGROUND + "spark kind": KINDS, BACKGROUND + "spark where": WHERE}


@dataclass(frozen=True)
class QuestPlace:
    name: str
    type: str | None
    lead: str
    """``vague`` (only the area known), ``exact``, ``found`` or ``none``."""
    near: str | None
    hex: tuple[int, int] | None
    told: str
    false: bool
    turn: int | None = None
    """The turn it was first seen in play."""


def quest_places(state: GameState, first_seen: dict[str, int]) -> tuple[QuestPlace, ...]:
    """Every place code put on a map in play, oldest first."""
    lies = set(false_leads(state))
    out = []
    for e in state.entities.values():
        at = e.attrs.get(AT)
        if e.kind != "place" or not isinstance(at, dict):
            continue
        spot = at.get("hex")
        lead = e.attrs.get(LEAD)
        out.append(
            QuestPlace(
                entity_title(e.attrs) or e.id,
                t if isinstance(t := e.attrs.get("type"), str) else None,
                "found" if e.attrs.get(FOUND) else lead if lead in (VAGUE, EXACT) else "none",
                n if isinstance(n := e.attrs.get(NEAR_NAME), str) else None,
                (spot[0], spot[1]) if isinstance(spot, list) and len(spot) == 2 else None,
                str(e.attrs.get(TOLD) or ""),
                e.id in lies,
                first_seen.get(e.id),
            )
        )
    return tuple(sorted(out, key=lambda p: (p.turn or 0, p.name)))


def spark_picks(rolls: Sequence[Roll]) -> tuple[str, ...]:
    """The quest kinds and settings code leaned the AI towards this turn."""
    return tuple(
        items[roll.results[0] - 1]
        for roll in rolls
        if (items := _SPARKS.get(roll.label)) and roll.results and 0 < roll.results[0] <= len(items)
    )


def variety(places: Sequence[QuestPlace], sparks: Sequence[str]) -> dict[str, object]:
    """How varied the made-up quests were, for the report."""
    kinds = [s for s in sparks if s in KINDS]
    return {
        "places": len(places),
        "types": dict(Counter(p.type or "none" for p in places)),
        "areas": dict(Counter(p.near or "exact spot" for p in places)),
        "spark_kinds": dict(Counter(kinds)),
        "spark_where": dict(Counter(s for s in sparks if s in WHERE)),
        "same_kind_twice_running": sum(a == b for a, b in zip(kinds, kinds[1:], strict=False)),
    }


def map_checks(
    checks: Sequence[Check], state: GameState, atlas: Atlas | None, narration: str
) -> tuple[CheckResult, ...]:
    """``sites``: at least this many places made in play. ``vague``: exactly this many
    leads with only an area known. ``way``: every distance the narration gives to a
    named place is code's length for it (a narration that gives none fails)."""
    made = [e for e in state.entities.values() if e.kind == "place" and AT in e.attrs]
    results = []
    for check in checks:
        if check.kind not in MAP_KINDS:
            continue
        if check.kind == "sites":
            text = f"at least {check.value}, found {len(made)}"
            results.append(CheckResult("sites", text, len(made) >= int(check.value)))  # type: ignore[arg-type]
        elif check.kind == "vague":
            n = sum(e.attrs.get(LEAD) == VAGUE and not e.attrs.get(FOUND) for e in made)
            results.append(
                CheckResult("vague", f"expected {check.value}, found {n}", n == check.value)
            )
        elif check.kind == "way":
            told = _ways_told(state, atlas, narration)
            text = "; ".join(
                f"{name} {want} {'told' if ok else 'not told'}" for name, want, ok in told
            )
            passed = bool(told) and all(ok for _, _, ok in told)
            results.append(
                CheckResult(
                    "way", text or "no distance to a named place given", passed == check.value
                )
            )
    return tuple(results)


_MODES = {
    "water": ("by sea", "by water", "by ship", "sail"),
    "land": ("overland", "by land", "on foot", "walk", "ride"),
}
"""Words after a distance that say how it is travelled."""


def _ways_told(
    state: GameState, atlas: Atlas | None, narration: str
) -> list[tuple[str, str, bool]]:
    """For each place the narration gives a distance to, code's length and whether every
    distance given matches it. A distance (a number with the map's unit) belongs to the
    place named nearest it in the same sentence; words such as "by sea" or "overland"
    right after it name the way, which must be one code has."""
    if atlas is None:
        return []
    names: dict[str, tuple[str, dict[str, float]]] = {}
    for e in state.entities.values():
        name = entity_title(e.attrs) if e.kind == "place" else None
        route = route_to(state, atlas, e.id) if name else None
        legs = {m: float(route[m]["length"]) for m in ("water", "land") if route and route.get(m)}
        if name and legs:
            names[name.casefold()] = (name, legs)
    # The map's unit, singular or plural: "1 mile" and "150 miles" both count.
    units = {re.escape(w.unit.casefold().removesuffix("s")) + "s?" for w in atlas.maps.values()}
    given: dict[str, list[bool]] = {}
    for sentence in re.split(r"(?<=[.!?])\s+", narration.casefold()):
        spots = [
            (m.start(), key)
            for key in names
            for m in re.finditer(rf"(?<!\w){re.escape(key)}(?!\w)", sentence)
        ]
        if not spots:
            continue
        for unit in units:
            for m in re.finditer(
                rf"(?<![\w.,])((?:\d{{1,3}}(?:,\d{{3}})+|\d+)(?:\.\d+)?)\s*{unit}\b", sentence
            ):
                _, key = min(spots, key=lambda spot: abs(spot[0] - m.start()))
                after = sentence[m.end() : m.end() + 20]
                modes = [mode for mode, words in _MODES.items() if any(w in after for w in words)]
                legs = names[key][1]
                wanted = [legs.get(mode) for mode in modes] if modes else list(legs.values())
                given.setdefault(key, []).append(float(m.group(1).replace(",", "")) in wanted)
    return [
        (names[key][0], " or ".join(f"{n:g} {m}" for m, n in names[key][1].items()), all(oks))
        for key, oks in given.items()
    ]
