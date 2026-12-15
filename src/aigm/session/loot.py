"""What the party can take, as the play page shows it (issue #569).

Only code's own records: items lying where the party is, what beaten foes present carry and
wear, and the special finds on the campaign record. Taking still goes through a turn.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass

from aigm.coins import purse
from aigm.core import GameState
from aigm.core.names import entity_title
from aigm.finds import in_use
from aigm.pipeline.items import carried
from aigm.pipeline.treasure import POINTS_TO, finds
from aigm.ruleset import Coins, Loot, TreasureDeck


@dataclass(frozen=True)
class FindView:
    """A special find: its name (or "Unusual sword"), history, kind, effect and compare."""

    key: str
    title: str
    history: str
    kind: str
    effect: str
    compare: tuple[str, str] | None
    take: str
    """The words of a turn that takes it."""


@dataclass(frozen=True)
class LootView:
    lines: tuple[tuple[str, tuple[str, ...]], ...]
    """``(where, things)``: "Found" for the place, else "On <foe>", with each thing."""
    picks: tuple[tuple[str, str], ...]
    """``(thing, words of a turn that takes it)`` for each ordinary thing."""
    take_all: str
    specials: tuple[FindView, ...]


def _things(counts: dict[str, int], specials: Collection[str]) -> list[tuple[str, str]]:
    """``(label, words)`` for each plain thing: "Rope × 2" and "2 Rope"."""
    return [
        (f"{k} × {n}", f"{n} {k}") if n > 1 else (k, f"the {k}")
        for k, n in counts.items()
        if k not in specials
    ]


def _card(state: GameState, ruleset: object, key: str, lead: str, take: str) -> FindView | None:
    find = finds(state).get(key)
    if find is None or not isinstance(ruleset, TreasureDeck):
        return None
    hero = state.entities.get(lead)
    lines = ruleset.find_lines(find, hero.attrs if hero else None)
    title = find.get("name") or key[:1].upper() + key[1:]
    effect = lines.effect
    site = state.entities.get(str(find.get(POINTS_TO)))
    if site is not None and (place := entity_title(site.attrs)):
        effect = f"Points the way to {place}"  # D-138
    return FindView(key, title, find.get("history") or "", lines.kind, effect, lines.compare, take)


def loot_view(
    state: GameState, ruleset: object, pcs: Collection[str], lead: str
) -> LootView | None:
    """What lies here and what beaten foes here carry, or ``None`` when there is nothing."""
    special = set(finds(state))
    units = ruleset.coin_units() if isinstance(ruleset, Coins) else {}
    lines: list[tuple[str, tuple[str, ...]]] = []
    picks: list[tuple[str, str]] = []
    cards: list[FindView] = []
    every: list[str] = []
    place = state.entities.get(state.scene.location or "")
    if place is not None:
        lying = carried(place.attrs)
        things = _things(lying, special)
        if things:
            lines.append(("Found", tuple(label for label, _ in things)))
            picks += [(label, f"I pick up {words}.") for label, words in things]
            every += [words for _, words in things]
        cards += [c for k in lying if (c := _card(state, ruleset, k, lead, f"I pick up {k}."))]
    if isinstance(ruleset, Loot):
        plain = state.to_json()
        for eid in state.scene.present:
            entity = state.entities.get(eid)
            if entity is None or entity.kind != "character" or eid in pcs:
                continue
            if ruleset.loot_refusal(eid, plain) is not None:
                continue
            who = entity_title(entity.attrs) or eid
            held = carried(entity.attrs)
            counts = dict(held)  # carried and worn copies of a thing count together
            for gear, offs in ruleset.worn_gear(eid, plain).items():
                key = next((k for k in counts if k.lower() == gear.lower()), gear)
                counts[key] = counts.get(key, 0) + len(offs)
            things = _things(counts, special)
            things += [(f"{n} {c}", f"{n} {c}") for c, n in purse(entity.attrs, units).items()]
            if things:
                lines.append((f"On {who}", tuple(label for label, _ in things)))
                picks += [(f"{lb} ({who})", f"I take {w} from {who}.") for lb, w in things]
                every += [f"{w} from {who}" for _, w in things]
            take = f"I take {{}} from {who}."
            cards += [c for k in counts if (c := _card(state, ruleset, k, lead, take.format(k)))]
    if not lines and not cards:
        return None
    take_all = "I take everything here: " + ", ".join(every) + "." if every else ""
    return LootView(tuple(lines), tuple(picks), take_all, tuple(cards))


def carried_finds(state: GameState, ruleset: object, pcs: Collection[str]) -> dict[str, FindView]:
    """The special finds the party carries, wields or wears, by item name, for the sheet."""
    out = {}
    for pc in pcs:
        attrs = state.entities[pc].attrs
        for key in [*carried(attrs), *(r["find"] for r in in_use(attrs).values())]:
            if (card := _card(state, ruleset, key, pc, "")) is not None:
                out[key] = card
    return out
