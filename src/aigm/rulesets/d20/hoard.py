"""Treasure in play: drawn at places, and special finds named once (D-134, D-135, issue #569).

A setting place may say ``treasure = N``. The first time the party is there, code draws N
cards from the rules pack's deck with the turn's dice and lays them in the place's
``items`` (D-087). A special find lies there as "unusual <item>" until the narration gives
it a name and a one-line history; the extractor reports them in ``named_finds`` and code
keeps both on the campaign record, renaming the item once. Effects and worth come from the
card, checked by the ruleset; the name and history are flavour only and never change.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from importlib.resources import files
from string import Template
from typing import TYPE_CHECKING

from aigm.core import CAMPAIGN_TARGET, GameState, apply_delta, display_name, entity_title
from aigm.dice import Dice
from aigm.llm.prompts import load_fragment
from aigm.pipeline.items import BORROWED, ITEMS, borrowed, carried, coin
from aigm.pipeline.own import ItemCard, OwnSystems, Struck
from aigm.ruleset import JSON, StateDelta
from aigm.rulesets.d20.finds import FINDS, GRIMOIRES, HIDDEN, IN_USE, in_use
from aigm.rulesets.d20.placed import CARD

if TYPE_CHECKING:
    from aigm.rulesets.d20 import D20

TREASURE = "treasure"
"""A setting place's count of treasure cards still to draw."""
SPECIALS = "specials"
"""A setting place's named treasures placed by hand, laid there on first entry (D-138)."""
TRAPS = "traps"
"""A place's traps still to spring on the first character to search it (issue #593)."""
POINTS_TO = "points_to"
"""A clue's place ID: where it leads (D-138)."""
FIELDS = ("category", "item", "effect", "spell", "skill", "name", "history")
"""What a hand-placed treasure names."""
DRAWN = "drawn"
"""The campaign record's special cards drawn this game."""
NAME_WORDS = 6
HISTORY_WORDS = 30
PICKS = {"base": "item", "effect": "effect", "spell": "spell", "skill": "skill"}
"""What the AI may fill in when the card left it open (D-135): the report's field and the
find's own."""
MORE = "more"
MORE_MOST = 2
"""Further effects the AI may stack on a find whose effect it picks (D-140)."""
MORE_FIELDS = ("effect", "spell", "skill", "ability", "poison", "immune")
"""What one stacked effect may name: words only, never numbers the AI would set."""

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
            MORE: {
                "type": "array",
                "description": f"Up to {MORE_MOST} further effects from the same category's "
                "list, only for a find whose effect the narration picks.",
                "items": {
                    "type": "object",
                    "required": ["effect"],
                    "properties": {k: {"type": "string"} for k in MORE_FIELDS},
                },
            },
        },
    },
}


def finds(state: GameState) -> dict[str, JSON]:
    record = (state.campaign or {}).get(FINDS)
    return dict(record) if isinstance(record, dict) else {}


def used_up(state: GameState, deck: D20) -> dict[str, bool]:
    """Every special find by name, and whether one use spends it."""
    return {k: deck.used_up(f) for k, f in finds(state).items()}


def draw_deltas(state: GameState, deck: D20, dice: Dice) -> list[StateDelta]:
    """The cards of the place the party is at, drawn the first time they are there, and the
    named treasures the setting placed there by hand (D-134)."""
    place = state.entities.get(state.scene.location or "")
    if place is None:
        return []
    count, placed = place.attrs.get(TREASURE), place.attrs.get(SPECIALS)
    count = count if type(count) is int and count >= 1 else 0
    if not count and not placed:
        return []
    record = dict(state.campaign or {})
    known, drawn = finds(state), list(record.get(DRAWN) or [])
    items = carried(place.attrs)
    hidden, books = dict(record.get(HIDDEN) or {}), dict(record.get(GRIMOIRES) or {})
    traps = list(place.attrs.get(TRAPS) or [])
    # Cards the setting placed here by ID, such as a legendary item (issue #623): laid
    # with all their powers, once a game, and kept out of this turn's draw.
    cards = [r.get(CARD) for r in placed if isinstance(r, dict)] if isinstance(placed, list) else []
    by_hand = [
        f
        for c in dict.fromkeys(cards)
        if isinstance(c, str) and c not in drawn and (f := deck.treasure_card(c)) is not None
    ]
    out = [*drawn, *(f.special["card"] for f in by_hand if f.special)]
    for find in [*(deck.draw_treasure(count, out, dice) if count else ()), *by_hand]:
        if find.special is None:
            taken = {*_names(state), *known, *items, *hidden, *books}
            key = next((k for k in items if k.lower() == find.item.lower()), find.item)
            if find.hidden is not None:  # it lies as an unknown thing (issue #593)
                key = _free(f"unknown {find.hidden['name'].lower()}", taken)
                hidden[key] = {**find.hidden, "item": find.item}
            elif find.spells is not None or find.item in books:
                key = _free(find.item, taken)
                books[key] = list(find.spells or ())
            if find.trap is not None:
                traps.append({**find.trap, "item": key or None})
            if key and find.count:
                items[key] = items.get(key, 0) + find.count
            continue
        name = f"unusual {(find.item or find.special['category']).lower()}"
        if find.special.get("name") and find.special.get("history"):  # a legendary card
            name = find.special["name"]  # (D-140): its own name and history, as written
        key = _free(name, {*_names(state), *known, *items})
        if key == find.special.get("name"):
            known[key] = dict(find.special)
        else:
            known[key] = {**find.special, "name": None, "history": None}
        if find.special.get("category") == "clue" and (site := _site(state, dice)):
            known[key][POINTS_TO] = site  # code picks where it leads (D-138)
        drawn.append(find.special["card"])
        items[key] = 1
    taken = {*_names(state), *known, *items, *(n.lower() for n in deck.item_names())}
    units = deck.coin_units()
    for row in placed if isinstance(placed, list) else []:
        name = row.get("name") if isinstance(row, dict) else None
        if not isinstance(name, str) or name.lower() in {t.lower() for t in taken}:
            continue  # a name already in play stays the one it names
        if coin(name, units):
            continue  # a coin's name would turn the find into money
        find = {k: row[k] for k in (*FIELDS, POINTS_TO) if k in row}
        if deck.check_find(find) is None and _leads(state, find):
            known[name] = {**find, "card": f"{place.id}:{name}"}
            items[name] = 1
            taken.add(name)
    deltas = [StateDelta("set", place.id, ITEMS, items)]
    deltas += [
        StateDelta("set", place.id, k, None) for k in (TREASURE, SPECIALS) if k in place.attrs
    ]
    if traps:
        deltas.append(StateDelta("set", place.id, TRAPS, traps))
    before = (finds(state), record.get(HIDDEN) or {}, record.get(GRIMOIRES) or {})
    if (known, hidden, books) != before:
        record.update({FINDS: known, DRAWN: drawn})
        record.update({k: v for k, v in ((HIDDEN, hidden), (GRIMOIRES, books)) if v})
        deltas.append(StateDelta("set", CAMPAIGN_TARGET, "", record))
    return deltas


WARNED = "warned"
"""Set on a trap once its tell was shown to the player (D-196)."""
TOUCHES = "touches_find"


def _lies_on(trap: JSON) -> str:
    """What a trap lies on, as the narrator and the intent step are told it."""
    return str(trap.get("item") or "something here")


def touches_schema(state: GameState) -> JSON:
    """The intent step's field naming which warned finds the player's action touches
    (D-196), offered while a trap whose tell was shown lies where the party is."""
    place = state.entities.get(state.scene.location or "")
    traps = place.attrs.get(TRAPS) if place is not None else None
    names = [_lies_on(t) for t in traps or [] if isinstance(t, dict) and t.get(WARNED)]
    if not names:
        return {}
    return {
        TOUCHES: {
            "type": "array",
            "items": {"enum": list(dict.fromkeys(names))},
            "description": "Each of these the player's action takes, opens, moves or "
            "searches; empty when it touches none. A trap code keeps on it then springs.",
        }
    }


def trap_deltas(
    state: GameState, deck: D20, dice: Dice, pcs: Collection[str], touched: object = ()
) -> tuple[list[StateDelta], list[str], list[JSON]]:
    """The traps lying where the party is that are due spring on the first player
    character there, who rolls to avoid each (issue #593); the summaries are for the
    narrator, and each trap's line with its details for the turn's outcome (issue #622).

    A trap is due only after its tell was shown (D-196), and then when the player's action
    touched the find, named in ``touched``, or the thing it lay on has been taken from
    the place. A trap on a find left alone waits."""
    place = state.entities.get(state.scene.location or "")
    traps = place.attrs.get(TRAPS) if place is not None else None
    victim = next((p for p in pcs if p in state.scene.present), None)
    if not traps or victim is None or place is None:
        return [], [], []
    lying = carried(place.attrs)
    touched = touched if isinstance(touched, list) else []
    deltas: list[StateDelta] = []
    lines: list[str] = []
    rows: list[JSON] = []
    kept: list[JSON] = []
    now = state
    for trap in traps if isinstance(traps, list) else []:
        taken = trap.get("item") is not None and trap.get("item") not in lying
        if not trap.get(WARNED) or not (_lies_on(trap) in touched or taken):
            kept.append(trap)
            continue
        sprung = {k: v for k, v in trap.items() if k != WARNED}
        result = deck.spring_trap(sprung, victim, now.to_json(), dice)
        for delta in result.deltas:
            now = apply_delta(now, delta)
        deltas += result.deltas
        lines.append(result.summary)
        rows.append({**result.details, "line": result.summary})
    if not lines:
        return [], [], []
    return [StateDelta("set", place.id, TRAPS, kept or None), *deltas], lines, rows


def tell_deltas(state: GameState, pcs: Collection[str]) -> tuple[list[StateDelta], list[str]]:
    """A trap lying where the party is shows its tell before it can spring (D-196): the
    traps not yet warned of are marked, and what each lies on is named for the narrator."""
    place = state.entities.get(state.scene.location or "")
    traps = place.attrs.get(TRAPS) if place is not None else None
    if (
        not isinstance(traps, list)
        or place is None
        or not any(p in state.scene.present for p in pcs)
    ):
        return [], []
    new = [t for t in traps if isinstance(t, dict) and not t.get(WARNED)]
    if not new:
        return [], []
    marked = [{**t, WARNED: True} if isinstance(t, dict) else t for t in traps]
    names = [_lies_on(t) for t in new]
    return [StateDelta("set", place.id, TRAPS, marked)], names


def grimoires_brief(state: GameState, pcs: Collection[str], guide: str) -> str:
    """The found grimoires the party carries and the spells in each, for the narrator."""
    books, lines = (state.campaign or {}).get(GRIMOIRES) or {}, []
    for pc in pcs:
        for key in carried(state.entities[pc].attrs) if pc in state.entities else ():
            if isinstance(books.get(key), list):
                spells = ", ".join(books[key]) or "no spell the party can use"
                lines.append(Template(guide).safe_substitute(item=key, spells=spells))
    return "".join(f"\n{line}" for line in lines)


def _site(state: GameState, dice: Dice) -> str | None:
    """A site a drawn clue leads to: a location the party is not in, picked with ``dice``."""
    here = {p.id for p in state.place_chain(state.scene.location)}
    sites = sorted(
        eid
        for eid, e in state.entities.items()
        if e.kind == "place" and e.scale == "location" and eid not in here
    )
    if not sites:
        return None
    (pick,) = dice.roll(1, len(sites), label="where the clue leads")
    return sites[pick - 1]


def _leads(state: GameState, find: JSON) -> bool:
    """A clue's place, if it names one, is a place in the setting."""
    site = find.get(POINTS_TO)
    return site is None or (site in state.entities and state.entities[site].kind == "place")


def clues_brief(state: GameState, pcs: Collection[str], guide: str) -> str:
    """The clues the party holds and the place each leads to, for the narrator."""
    known, lines = finds(state), []
    for pc in pcs:
        for key in carried(state.entities[pc].attrs) if pc in state.entities else ():
            site = state.entities.get(str((known.get(key) or {}).get(POINTS_TO)))
            if site is not None:
                place = display_name(site.id, entity_title(site.attrs))
                lines.append(Template(guide).safe_substitute(item=key, place=place))
    return "".join(f"\n{line}" for line in lines)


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


def unnamed(state: GameState, pcs: Collection[str], deck: D20) -> list[tuple[str, str]]:
    """The special finds the party can see that have no name yet, each with its words."""
    return [
        (key, deck.describe_find(find))
        for key, find in finds(state).items()
        if find.get("name") is None and _holder(state, key, pcs) is not None
    ]


def finds_brief(state: GameState, pcs: Collection[str], deck: D20, guide: str) -> str:
    """The special finds here still waiting for a name, for the narrator."""
    lines = [Template(guide).safe_substitute(item=k, what=w) for k, w in unnamed(state, pcs, deck)]
    return "".join(f"\n{line}" for line in lines)


def named_prompt(state: GameState, pcs: Collection[str], deck: D20, guide: str) -> str:
    """The extractor's part on naming finds, or nothing while none waits for a name."""
    rows = unnamed(state, pcs, deck)
    if not rows:
        return ""
    return Template(guide).safe_substitute(finds="\n".join(f'- "{k}": {w}' for k, w in rows))


def named_deltas(
    report: object,
    state: GameState,
    pcs: Collection[str],
    deck: D20,
    seen: GameState | None = None,
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """The names and histories the narration gave special finds here, each kept once.

    A find may be named when the party saw it this turn (``seen``, the state before items
    moved); the name then follows it to whoever holds it now, or stays on the record alone
    once it was used up."""
    rows = report.get("named_finds") if isinstance(report, dict) else None
    if not rows:
        return [], []
    known, bad = finds(state), []
    used = _names(state) | {n.lower() for n in deck.item_names()}
    units = deck.coin_units()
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
            more = data.get(MORE)
            if picked.get("effect") and isinstance(more, list) and more:  # stacked (D-140)
                find[MORE] = [
                    {k: v for k in MORE_FIELDS if isinstance(v := m.get(k), str)}
                    for m in more[:MORE_MOST]
                    if isinstance(m, dict)
                ]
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


def _fragment(name: str) -> str:
    return load_fragment(name, 1, files("aigm.rulesets.d20.prompts"))


class Hoard(OwnSystems):
    """Treasure at its moments in the turn and on the play page, and who a hero is (D-399)."""

    fields = {"named_finds": NAMED_SCHEMA}
    hidden = (IN_USE,)
    about = ("kin", "profession", "age", "gender", "looks", "weakness", "memento", "description")

    def __init__(self, deck: D20) -> None:
        self.deck = deck

    def refuses(self, place: JSON) -> str | None:
        """A treasure placed by card ID must be a special card in the pack (issue #623)."""
        for row in place.get(SPECIALS) or []:
            card = row.get(CARD) if isinstance(row, dict) else None
            if card is not None and self.deck.treasure_card(card) is None:
                return (
                    f"specials names the card {card!r}, which the rules pack's "
                    "treasure deck has no special card with one item for"
                )
        return None

    def asks(self, state: GameState) -> JSON:
        return touches_schema(state)

    def arrives(self, state: GameState, dice: Dice) -> list[StateDelta]:
        return draw_deltas(state, self.deck, dice)

    def lays(
        self, state: GameState, given: Sequence[tuple[str, object]], dice: Dice
    ) -> list[StateDelta]:
        cards = sum(n for key, n in given if key == TREASURE and isinstance(n, int))
        if not cards:
            return []
        laid = StateDelta("set", state.scene.location or "", TREASURE, cards)
        return [laid, *draw_deltas(apply_delta(state, laid), self.deck, dice)]

    def strikes(self, state: GameState, dice: Dice, pcs: Collection[str], intent: object) -> Struck:
        touched = intent.get(TOUCHES) if isinstance(intent, dict) else None
        deltas, lines, rows = trap_deltas(state, self.deck, dice, pcs, touched)
        return Struck(deltas, _lines("trap", lines), tuple(rows))

    def warns(self, state: GameState, pcs: Collection[str]) -> tuple[list[StateDelta], str]:
        deltas, names = tell_deltas(state, pcs)
        return deltas, _lines("tell", names)

    def tells(self, state: GameState, pcs: Collection[str]) -> str:
        return (
            finds_brief(state, pcs, self.deck, _fragment("find"))
            + clues_brief(state, pcs, _fragment("clue"))
            + grimoires_brief(state, pcs, _fragment("grimoire"))
        )

    def reports(self, state: GameState, pcs: Collection[str]) -> tuple[str, JSON]:
        """Naming special finds, only while one here has no name (D-134)."""
        naming = named_prompt(state, pcs, self.deck, _fragment("named"))
        return naming, self.fields if naming else {}

    def told(
        self, report: object, state: GameState, pcs: Collection[str], seen: GameState
    ) -> tuple[list[StateDelta], list[tuple[object, str]]]:
        return named_deltas(report, state, pcs, self.deck, seen)

    def specials(self, state: GameState) -> dict[str, bool]:
        return used_up(state, self.deck)

    def in_slots(self, attrs: JSON) -> dict[str, str]:
        return {slot: row["find"] for slot, row in in_use(attrs).items()}

    def card(self, state: GameState, key: str, hero: str) -> ItemCard | None:
        find = finds(state).get(key)
        if find is None:
            return None
        who = state.entities.get(hero)
        lines = self.deck.find_lines(find, who.attrs if who else None)
        title = find.get("name") or key[:1].upper() + key[1:]
        effect = lines.effect
        site = state.entities.get(str(find.get(POINTS_TO)))
        if site is not None and (place := entity_title(site.attrs)):
            effect = f"Points the way to {place}"  # D-138
        return ItemCard(key, title, find.get("history") or "", lines.kind, effect, lines.compare)


def _lines(fragment: str, whats: Collection[str]) -> str:
    text = Template(_fragment(fragment))
    return "".join("\n" + text.safe_substitute(what=what) for what in whats)
