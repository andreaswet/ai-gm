"""Treasure drawn at places and special finds named once (D-134, D-135, issue #569).

A setting place may say ``treasure = N``. The first time the party is there, code draws N
cards from the rules pack's deck with the turn's dice and lays them in the place's
``items`` (D-087). A special find lies there as "unusual <item>" until the narration gives
it a name and a one-line history; the extractor reports them in ``named_finds`` and code
keeps both on the campaign record, renaming the item once. Effects and worth come from the
card, checked by the ruleset; the name and history are flavour only and never change.
"""

from __future__ import annotations

from collections.abc import Collection
from string import Template

from aigm.core import CAMPAIGN_TARGET, GameState
from aigm.dice import Dice
from aigm.finds import FINDS, IN_USE, in_use
from aigm.pipeline.items import BORROWED, ITEMS, borrowed, carried, coin
from aigm.ruleset import JSON, Coins, StateDelta, TreasureDeck

TREASURE = "treasure"
"""A setting place's count of treasure cards still to draw."""
DRAWN = "drawn"
"""The campaign record's special cards drawn this game."""
NAME_WORDS = 6
HISTORY_WORDS = 30
PICKS = {"base": "item", "effect": "effect", "spell": "spell", "skill": "skill"}
"""What the AI may fill in when the card left it open (D-135): the report's field and the
find's own."""

NAMED_SCHEMA: JSON = {
    "type": "array",
    "description": "Special finds the narration named for the first time: the item as the "
    "items list shows it, the name and the one-line history the narration gave, and for a "
    "find whose item or effect is still open, the base item and effect the narration "
    "describes.",
    "items": {
        "type": "object",
        "required": ["item", "name", "history"],
        "properties": {
            "item": {"type": "string"},
            "name": {"type": "string"},
            "history": {"type": "string"},
            **{k: {"type": "string"} for k in PICKS},
        },
    },
}


def finds(state: GameState) -> dict[str, JSON]:
    record = (state.campaign or {}).get(FINDS)
    return dict(record) if isinstance(record, dict) else {}


def used_up(state: GameState, deck: object) -> dict[str, bool]:
    """Every special find by lower-case name, and whether one use spends it."""
    spent = deck.used_up if isinstance(deck, TreasureDeck) else (lambda _f: False)
    return {k.lower(): spent(f) for k, f in finds(state).items()}


def draw_deltas(state: GameState, deck: object, dice: Dice) -> list[StateDelta]:
    """The cards of the place the party is at, drawn the first time they are there."""
    place = state.entities.get(state.scene.location or "")
    count = place.attrs.get(TREASURE) if place is not None else None
    if not isinstance(deck, TreasureDeck) or type(count) is not int or count < 1:
        return []
    record = dict(state.campaign or {})
    known, drawn = finds(state), list(record.get(DRAWN) or [])
    items = carried(place.attrs)
    for find in deck.draw_treasure(count, drawn, dice):
        if find.special is None:
            key = next((k for k in items if k.lower() == find.item.lower()), find.item)
            items[key] = items.get(key, 0) + find.count
            continue
        name = f"unusual {(find.item or find.special['category']).lower()}"
        key = _free(name, {*_names(state), *known, *items})
        known[key] = {**find.special, "name": None, "history": None}
        drawn.append(find.special["card"])
        items[key] = 1
    deltas = [
        StateDelta("set", place.id, ITEMS, items),
        StateDelta("set", place.id, TREASURE, None),
    ]
    if known != finds(state):
        record.update({FINDS: known, DRAWN: drawn})
        deltas.append(StateDelta("set", CAMPAIGN_TARGET, "", record))
    return deltas


def _free(name: str, taken: Collection[str]) -> str:
    used = {k.lower() for k in taken}
    if name not in used:
        return name
    return next(f"{name} {n}" for n in range(2, len(used) + 3) if f"{name} {n}" not in used)


def _holder(state: GameState, key: str, pcs: Collection[str]) -> str | None:
    """Who has the find where the party can see it: the place here, or a PC present, in
    their pack or in a slot."""
    here = [state.scene.location or "", *(p for p in pcs if p in state.scene.present)]
    return next((e for e in here if e in state.entities and key in _has(state, e)), None)


def _has(state: GameState, eid: str) -> set[str]:
    """What ``eid`` carries or wields and wears, by name."""
    attrs = state.entities[eid].attrs
    return {*carried(attrs), *(r["find"] for r in in_use(attrs).values())}


def unnamed(state: GameState, pcs: Collection[str], deck: object) -> list[tuple[str, str]]:
    """The special finds the party can see that have no name yet, each with its words."""
    if not isinstance(deck, TreasureDeck):
        return []
    return [
        (key, deck.describe_find(find))
        for key, find in finds(state).items()
        if find.get("name") is None and _holder(state, key, pcs) is not None
    ]


def finds_brief(state: GameState, pcs: Collection[str], deck: object, guide: str) -> str:
    """The special finds here still waiting for a name, for the narrator."""
    lines = [Template(guide).safe_substitute(item=k, what=w) for k, w in unnamed(state, pcs, deck)]
    return "".join(f"\n{line}" for line in lines)


def named_prompt(state: GameState, pcs: Collection[str], deck: object, guide: str) -> str:
    """The extractor's part on naming finds, or nothing while none waits for a name."""
    rows = unnamed(state, pcs, deck)
    if not rows:
        return ""
    return Template(guide).safe_substitute(finds="\n".join(f'- "{k}": {w}' for k, w in rows))


def named_deltas(
    report: object,
    state: GameState,
    pcs: Collection[str],
    deck: object,
    seen: GameState | None = None,
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """The names and histories the narration gave special finds here, each kept once.

    A find may be named when the party saw it this turn (``seen``, the state before items
    moved); the name then follows it to whoever holds it now, or stays on the record alone
    once it was used up."""
    rows = report.get("named_finds") if isinstance(report, dict) else None
    if not rows or not isinstance(deck, TreasureDeck):
        return [], []
    known, bad = finds(state), []
    used = _names(state) | {n.lower() for n in deck.item_names()}
    units = deck.coin_units() if isinstance(deck, Coins) else {}
    holdings: dict[str, dict[str, int]] = {}
    loans: dict[str, list[JSON]] = {}
    slots: dict[str, JSON] = {}
    named = False
    for row in rows if isinstance(rows, list) else [rows]:
        data = row if isinstance(row, dict) else {}
        item = data.get("item") if isinstance(data.get("item"), str) else ""
        key = next((k for k in known if k.lower() == item.strip().lower()), None)
        name, history = _text(data.get("name")), _text(data.get("history"))
        if key is None or _holder(seen or state, key, pcs) is None:
            bad.append((row, "only a special find the party has found here can be named"))
        elif known[key].get("name") is not None:
            bad.append((row, f"{key} already has its name and history"))
        elif (
            not name
            or len(name.split()) > NAME_WORDS
            or name.lower() in used
            or coin(name, units)  # a coin's name would turn the find into money
        ):
            bad.append((row, f"a find needs a new name of up to {NAME_WORDS} words"))
        elif not history or len(history.split()) > HISTORY_WORDS:
            bad.append((row, f"a find needs a one-line history of up to {HISTORY_WORDS} words"))
        else:
            picked = {
                own: _text(data.get(field))
                for field, own in PICKS.items()
                if known[key].get(own) is None
            }
            find = {**known[key], **{k: v for k, v in picked.items() if v}}
            if why := deck.check_find(find):
                bad.append((row, why))
                continue
            del known[key]
            known[name] = {**find, "name": name, "history": history}
            used.add(name.lower())
            named = True
            for eid, entity in state.entities.items():  # the name follows it, loans too
                worn = slots.get(eid, entity.attrs.get(IN_USE))
                if isinstance(worn, dict) and any(
                    isinstance(r, dict) and r.get("find") == key for r in worn.values()
                ):
                    slots[eid] = {
                        s: {**r, "find": name} if r.get("find") == key else r
                        for s, r in worn.items()
                    }
                held = holdings.get(eid, carried(entity.attrs))
                if key in held:
                    holdings[eid] = held
                    held[name] = held.pop(key)
                owed = loans.get(eid, borrowed(entity.attrs))
                if any(str(r.get("item", "")).lower() == key.lower() for r in owed):
                    loans[eid] = [
                        {**r, "item": name} if str(r.get("item", "")).lower() == key.lower() else r
                        for r in owed
                    ]
    if not named:
        return [], bad
    record = {**(state.campaign or {}), FINDS: known}
    deltas = [StateDelta("set", eid, ITEMS, items) for eid, items in holdings.items()]
    deltas += [StateDelta("set", eid, BORROWED, rows) for eid, rows in loans.items()]
    deltas += [StateDelta("set", eid, IN_USE, table) for eid, table in slots.items()]
    return [*deltas, StateDelta("set", CAMPAIGN_TARGET, "", record)], bad


def _text(value: object) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


def _names(state: GameState) -> set[str]:
    """Every item name in play, so a new name is never one already used."""
    names = {k.lower() for e in state.entities.values() for k in carried(e.attrs)}
    return names | {k.lower() for k in finds(state)}
