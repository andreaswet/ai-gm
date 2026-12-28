"""What the party can take, as the play page shows it (issue #569).

Only code's own records: items lying where the party is, what beaten foes present carry and
wear, and the special finds on the campaign record. Taking still goes through a turn.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass, replace

from aigm.coins import purse
from aigm.core import GameState
from aigm.core.names import entity_title
from aigm.pipeline.items import carried
from aigm.pipeline.own import ItemCard, own_systems
from aigm.ruleset import Coins, Loot


@dataclass(frozen=True)
class LootView:
    lines: tuple[tuple[str, tuple[str, ...]], ...]
    """``(where, things)``: "Found" for the place, else "On <foe>", with each thing."""
    picks: tuple[tuple[str, str], ...]
    """``(thing, words of a turn that takes it)`` for each ordinary thing."""
    take_all: str
    specials: tuple[ItemCard, ...]


def _things(counts: dict[str, int], specials: Collection[str]) -> list[tuple[str, str]]:
    """``(label, words)`` for each plain thing: "Rope × 2" and "2 Rope"."""
    return [
        (f"{k} × {n}", f"{n} {k}") if n > 1 else (k, f"the {k}")
        for k, n in counts.items()
        if k not in specials
    ]


def loot_view(
    state: GameState, ruleset: object, pcs: Collection[str], lead: str
) -> LootView | None:
    """What lies here and what beaten foes here carry, or ``None`` when there is nothing."""
    own = own_systems(ruleset)
    special = set(own.specials(state))
    units = ruleset.coin_units() if isinstance(ruleset, Coins) else {}
    lines: list[tuple[str, tuple[str, ...]]] = []
    picks: list[tuple[str, str]] = []
    cards: list[ItemCard] = []
    every: list[str] = []
    place = state.entities.get(state.scene.location or "")
    if place is not None:
        lying = carried(place.attrs)
        things = _things(lying, special)
        if things:
            lines.append(("Found", tuple(label for label, _ in things)))
            picks += [(label, f"I pick up {words}.") for label, words in things]
            every += [words for _, words in things]
        cards += [
            replace(c, take=f"I pick up {k}.") for k in lying if (c := own.card(state, k, lead))
        ]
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
            cards += [
                replace(c, take=f"I take {k} from {who}.")
                for k in counts
                if (c := own.card(state, k, lead))
            ]
    if not lines and not cards:
        return None
    take_all = "I take everything here: " + ", ".join(every) + "." if every else ""
    return LootView(tuple(lines), tuple(picks), take_all, tuple(cards))


def carried_finds(state: GameState, ruleset: object, pcs: Collection[str]) -> dict[str, ItemCard]:
    """The special finds the party carries, wields or wears, by item name, for the sheet."""
    own, out = own_systems(ruleset), {}
    for pc in pcs:
        attrs = state.entities[pc].attrs
        for key in [*carried(attrs), *own.in_slots(attrs).values()]:
            if (card := own.card(state, key, pc)) is not None:
                out[key] = card
    return out
