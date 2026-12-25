"""Items kept by code (D-055, issue #271).

A character's ``items`` is a map of item name to count. Only code writes it: the extractor
reports what changed hands in its ``items`` list, and code checks each row before it moves
anything (golden rule 7). Weapons at hand, armor, helmet and shield stay the ruleset's own
fields (D-053).

A place keeps ``items`` the same way (D-087): a dropped item stays where the player is, and
can be ``picked up`` there later; a setting pack may leave items and coins at a place from
the start (issue #569). A beaten foe's items and coins can be ``taken`` from them, and only
what they carry (issue #569). A ``lent`` item moves to the borrower, who also gets a
``borrowed`` row naming its owner, until it is ``returned``.

Coins (issue #323) are reported like items, with a coin's name as the item, and kept as
``coins``: coin name to count. Paying more of one coin than is carried makes change from
the others, so only the total worth must cover it.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Collection, Mapping
from typing import Any, NamedTuple

from aigm.coins import COINS, purse
from aigm.coins import pay as _pay
from aigm.core import GameState
from aigm.core.names import entity_title
from aigm.goods import ITEMS, Goods, carried, changed, goods, hand_over
from aigm.goods import key_of as _key
from aigm.ruleset import ITEM_NAMES, ITEM_WEAR, JSON, StateDelta, TakenOff

BORROWED = "borrowed"
CHANGES = ("gained", "used", "dropped", "given", "picked up", "taken", "lent", "returned")
SHOWN = 10
"""The most items listed as lying at a place."""
NAME_LIMIT = 6
"""Most words in an item's name."""
MOST = 99
"""The most of one item a row may move."""
COIN_MOST = 100_000
"""The most coins a row may move."""
NOWHERE = (
    "nothing comes from nowhere: name who gave it in from, or pick it up where it lies "
    "(one ordinary item a turn may be gained with no giver, never coins)"
)


class Told(str):
    """A refusal the player would notice: the story may have shown it happen (#867)."""


def told_refusals(bad: list[tuple[Any, str]]) -> list[str]:
    """The item refusals worth telling the player, each a plain line (#867): what a
    character didn't carry, what wasn't there to pick up, and gains with no source.
    Refusals of the report's form are the extractor's slips, not the player's."""
    lines: list[str] = []
    for row, reason in bad:
        if reason == NOWHERE:
            item = row.get("item") if isinstance(row, dict) else None
            what = item if isinstance(item, str) and item.strip() else "it"
            lines.append(f"{what} came from no one and wasn't lying there, so it wasn't gained")
        elif isinstance(reason, Told):
            lines.append(str(reason))
    return lines


def bookkeeping(reason: str) -> bool:
    """Whether a refusal only keeps a change from counting twice, such as an item the rules
    already used up: the change happened, so it is nothing to tell the player (D-222)."""
    return reason.startswith(("the rules already ", "the same transfer is already "))


COIN_CHANGES = ("gained", "used", "dropped", "given", "picked up", "taken")

ITEMS_SCHEMA: JSON = {
    "type": "array",
    "description": "Items a character gained, used up, dropped, gave away, picked up, took "
    "from a beaten foe, lent or returned this turn. Coins too: the coin's name as the item "
    "and the number of coins as the count. Taken needs from: the beaten foe's ID. Gained "
    "needs from: the ID of whoever gave or paid it, except one ordinary item a turn.",
    "items": {
        "type": "object",
        "required": ["id", "item", "change"],
        "properties": {
            "id": {"type": "string"},
            "item": {"type": "string"},
            "change": {"enum": list(CHANGES)},
            "count": {"type": "integer", "minimum": 1},
            "to": {"type": "string"},
            "from": {"type": "string"},
        },
    },
}


def item_names(attrs: JSON) -> dict[str, str]:
    """What the story calls items kept under a rules name (#923)."""
    return goods(attrs)[ITEM_NAMES]


def _meant(names: Mapping[str, str], name: str) -> str | None:
    """The item the story's ``name`` means: "the apples" for rations bought as "a small bag
    of hard apples"."""

    def words(text: str) -> set[str]:
        found = re.findall(r"[^\W_]+", text.lower())
        return {w.removesuffix("s") for w in found} - {"a", "an", "the", "of", "my", "some"}

    said = words(name)
    return next((k for k, called in names.items() if said and said <= words(called)), None)


def _listed(attrs: JSON) -> list[str]:
    """What someone carries or a place holds, for the narrator, each with its story name."""
    named, lines = item_names(attrs), []
    for k, v in carried(attrs).items():
        notes = [str(v)] if v > 1 else []
        notes += [f"bought as {named[k]}"] if k in named else []
        lines.append(f"{k} ({', '.join(notes)})" if notes else k)
    return lines


def coin(name: str, units: Mapping[str, int]) -> str | None:
    """The coin ``name`` means ("silver", "silver coins", "Silvers"), or ``None``."""
    word = name.lower()
    for tail in (" coins", " coin", " pieces", " piece"):
        word = word.removesuffix(tail)
    by_lower = {k.lower(): k for k in units}
    return by_lower.get(word) or (by_lower.get(word[:-1]) if word.endswith("s") else None)


Beaten = Callable[[str], "str | None"]
"""Why nothing can be taken from a holder yet, or ``None`` once they are beaten."""
Gear = Callable[[str], "dict[str, list[StateDelta]]"]
"""What a holder has in hand or on, with the ruleset's deltas that take each off them."""


def dead_only(state: GameState) -> Beaten:
    """The default test for :data:`Beaten`: only the dead can be looted."""

    def refusal(holder: str) -> str | None:
        if state.entities[holder].attrs.get("dead") is True:
            return None
        return f"{_title(state, holder)} is not beaten"

    return refusal


def borrowed(attrs: JSON) -> list[JSON]:
    """What a character borrowed: rows of ``item``, ``count`` and ``owner``."""
    rows = attrs.get(BORROWED)
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def spent_by_rules(
    before: GameState,
    after: GameState,
    gear_before: Gear | None = None,
    gear_after: Gear | None = None,
) -> dict[str, dict[str, int]]:
    """How many of each item (by lower-case name) each character lost to the rules' own
    deltas between ``before`` and ``after`` (issue #491), counting what they had in hand
    or on when the gear is given, such as a torch in hand that burned out."""
    return _moved_by_rules(before, after, gear_before, gear_after)


def got_by_rules(
    before: GameState,
    after: GameState,
    gear_before: Gear | None = None,
    gear_after: Gear | None = None,
) -> dict[str, dict[str, int]]:
    """How many of each item (by lower-case name) each character gained from the rules'
    own deltas between ``before`` and ``after``, such as a purchase (#826)."""
    return _moved_by_rules(after, before, gear_after, gear_before)


def _moved_by_rules(
    had_state: GameState, has_state: GameState, gear_had: Gear | None, gear_has: Gear | None
) -> dict[str, dict[str, int]]:
    """How many of each item each character holds in ``had_state`` and no longer in
    ``has_state``, by lower-case name."""
    out: dict[str, dict[str, int]] = {}

    def held(attrs: JSON, eid: str, gear: Gear | None) -> dict[str, int]:
        counts = carried(attrs)
        for name, offs in (gear(eid) if gear else {}).items():
            counts[name] = counts.get(name, 0) + len(offs)
        return counts

    for eid, entity in had_state.entities.items():
        now = has_state.entities.get(eid)
        if now is None:
            continue
        had = held(entity.attrs, eid, gear_had)
        has = held(now.attrs, eid, gear_has)
        for key, count in had.items():
            lost = count - has.get(key, 0)
            if lost > 0:
                mine = out.setdefault(eid, {})
                mine[key.lower()] = mine.get(key.lower(), 0) + lost
    return out


def earned_by_rules(
    before: GameState,
    after: GameState,
    units: Mapping[str, int] | None,
    apart: Mapping[str, Mapping[str, int]] | None = None,
) -> dict[str, dict[str, int]]:
    """How many of each coin each character gained from the rules' own deltas between
    ``before`` and ``after``, such as a share of plunder. Of the change in each coin,
    ``apart`` is what a payment counted apart made, its small change included (D-364)."""
    out: dict[str, dict[str, int]] = {}
    for eid, entity in before.entities.items():
        now = after.entities.get(eid)
        if now is None or not units:
            continue
        had, has = purse(entity.attrs, units), purse(now.attrs, units)
        for unit in units:
            aside = (apart or {}).get(eid, {}).get(unit, 0)
            more = has.get(unit, 0) - had.get(unit, 0) - aside
            if more > 0:
                out.setdefault(eid, {})[unit] = more
    return out


class Move(NamedTuple):
    """One thing that changed hands: its name in lower case, who or what had it, who or what
    got it, whether it was taken from the beaten, and whether it is new: not on the sheet of
    who gave it."""

    name: str
    source: str
    target: str
    taken: bool = False
    new: bool = False


def item_deltas(
    report: object,
    state: GameState,
    pcs: Collection[str],
    units: Mapping[str, int] | None = None,
    spent: Mapping[str, Mapping[str, int]] | None = None,
    earned: Mapping[str, Mapping[str, int]] | None = None,
    beaten: Beaten | None = None,
    gear: Gear | None = None,
    bodies: Collection[str] = (),
    finds: Mapping[str, bool] | None = None,
    got: Mapping[str, Mapping[str, int]] | None = None,
    pays_most: int | None = None,
    paid_in: Mapping[str, int] | None = None,
    moves: list[Move] | None = None,
) -> tuple[list[StateDelta], list[tuple[object, str]]]:
    """Code's changes from the extractor's ``items`` report, and the rejected rows with why.

    A character must be present (or in the party) to gain, use, drop, give, pick up, lend
    or return. Using, dropping, giving or lending needs the character to carry enough, and
    picking up needs the item to lie at the current place. Giving or lending needs someone
    present to receive it; returning gives a borrowed item back to its owner, present.
    ``spent`` is what the rules already used up this turn (:func:`spent_by_rules`): a
    ``used`` row for the same item counts that first, so nothing is taken twice, and so does
    a ``given`` row for coins the rules took. ``earned``
    is the coin the rules already paid this turn (:func:`earned_by_rules`): a ``gained`` row
    for the same coin counts that first, so nothing is paid twice. ``taken`` moves what a
    beaten foe present carries (``beaten`` says who is, :func:`dead_only` by default),
    their ``gear`` in hand or on included. ``bodies`` were present at the start of
    the turn and are no longer, because they died or the party moved on: if beaten, they
    can still be searched. ``finds`` are the special finds by lower-case name, each with
    whether one use spends it (D-134): one is never ``gained`` out of nothing, and only a
    spent one is ``used``.

    Nothing is ``gained`` out of nowhere (#826). ``got`` is what the rules already gave this
    turn (:func:`got_by_rules`), counted first like ``earned``. Otherwise a gain names its
    giver in ``from``: someone present who isn't a player character, paying from what they
    carry when they carry enough. Without a giver a character may gain one ordinary item a
    turn, never coins; anything else lies at a place, on a beaten foe or comes from the
    rules. ``pays_most`` limits the coins others pay on top of what the rules paid (D-292).
    ``paid_in`` is the worth of the coins someone already paid by code, whatever coins they
    were (D-364): the same payment told in any coin counts that first.

    ``moves`` gets each thing that went from one hand or place to another, in order (D-380)."""
    rows = report.get(ITEMS) if isinstance(report, dict) else None
    if rows is None:
        return [], []
    if not isinstance(rows, list):
        return [], [(rows, "items must be a list")]
    here = {*state.scene.present, *pcs}
    place = state.scene.location if state.scene.location in state.entities else None
    holdings: dict[str, Goods] = {}
    loans: dict[str, list[JSON]] = {}
    units = units or {}
    purses: dict[str, dict[str, int]] = {}
    bad: list[tuple[object, str]] = []
    beaten = beaten or dead_only(state)
    worn: dict[str, dict[str, list[StateDelta]]] = {}
    stripped: list[StateDelta] = []
    unspent = {eid: dict(items) for eid, items in (spent or {}).items()}
    credit = dict(paid_in or {})
    unpaid = {eid: dict(coins) for eid, coins in (earned or {}).items()}
    ungiven = {eid: dict(items) for eid, items in (got or {}).items()}
    found_alone: set[str] = set()  # who gained an item with no giver this turn

    def coins(eid: str) -> dict[str, int]:
        return purses.setdefault(eid, purse(state.entities[eid].attrs, units))

    def things(eid: str) -> Goods:
        return holdings.setdefault(eid, goods(state.entities[eid].attrs))

    def held(eid: str) -> dict[str, int]:
        return things(eid)[ITEMS]

    def owes(eid: str) -> list[JSON]:
        return loans.setdefault(eid, [dict(r) for r in borrowed(state.entities[eid].attrs)])

    def person(eid: object) -> bool:
        entity = state.entities.get(eid) if isinstance(eid, str) else None
        return entity is not None and entity.kind == "character" and eid in here

    def move(source: str, target: str | None, name: str, count: int) -> str:
        """Moves ``count`` of ``name``; returns the key it had at ``source``."""
        to = None if target is None else things(target)
        key = hand_over(things(source), to, name, count)
        went(key, source, target)
        return key

    def went(name: str, source: str, target: str | None, new: bool = False) -> None:
        if moves is not None and target is not None:
            moves.append(Move(name.lower(), source, target, change == "taken", new))

    def loot(holder: object, eid: object) -> str | None:
        """Why nothing can be taken from ``holder``, or ``None``."""
        entity = state.entities.get(holder) if isinstance(holder, str) else None
        body = holder in bodies and entity is not None and entity.kind == "character"
        if not (person(holder) or body) or holder == eid or holder in pcs:
            return "taken needs from: a beaten foe who is present"
        return beaten(holder)

    def on(holder: str) -> dict[str, list[StateDelta]]:
        return worn.setdefault(holder, dict(gear(holder)) if gear else {})

    def lying(unit: str) -> str | None:
        """The place's key for coins of ``unit`` lying there, if any."""
        if place is None:
            return None
        return next((k for k in held(place) if coin(k, units) == unit), None)

    def giver(source: object, eid: object) -> str | None:
        """Why ``source`` can't give ``eid`` something, or ``None``."""
        if not person(source) or source == eid or source in pcs:
            return "gained from: someone present who is not a player character"
        return None

    def what(name: object) -> str:
        """An item's or a coin's name for matching two rows of one transfer."""
        text = " ".join(name.split()).lower() if isinstance(name, str) else ""
        return coin(text, units) or text

    # A transfer from someone else is one ``gained`` row; a matching ``given`` is the same.
    def ids(*values: object) -> bool:
        return all(isinstance(v, str) for v in values)

    paid_in = {
        (r["from"], r["id"], what(r.get("item")))
        for r in rows
        if isinstance(r, dict) and r.get("change") == "gained" and ids(r.get("from"), r.get("id"))
    }

    for row in rows:
        data = row if isinstance(row, dict) else {}
        eid, name, change = data.get("id"), data.get("item"), data.get("change")
        to_id = data.get("to")
        if (
            change == "given"
            and ids(eid, to_id)
            and eid not in pcs
            and (eid, to_id, what(name)) in paid_in
        ):
            bad.append((row, "the same transfer is already reported as gained"))
            continue
        # With a limit on what is paid (D-292), coins handed to the party are a gain, whichever
        # way they are reported.
        if (
            pays_most is not None
            and change == "given"
            and ids(eid, to_id)
            and eid not in pcs
            and to_id in pcs
            and coin(what(name), units)
        ):
            data = {**data, "id": to_id, "change": "gained", "from": eid}
            eid, change = to_id, "gained"
        count, to, source = data.get("count", 1), data.get("to"), data.get("from")
        name = " ".join(name.split()) if isinstance(name, str) else ""
        # The story's name for goods means the item code keeps them as (#923). A gain means it
        # only when the rules gave those goods this turn, else it is something new.
        holder = {"picked up": place, "taken": source}.get(str(change), eid)
        if (
            ids(holder)
            and holder in state.entities
            and _key(held(holder), name) not in held(holder)
        ):
            real = None if coin(name, units) else _meant(things(holder)[ITEM_NAMES], name)
            most = held(holder).get(real or "", 0)  # or what the rules used up this turn
            most = most or unspent.get(holder, {}).get((real or "").lower(), 0)
            if change == "gained":
                most = ungiven.get(holder, {}).get((real or "").lower(), 0)
                real = real if most else None
            if real:
                name = real
                if type(count) is int and most:
                    count = min(count, most)  # "six apples" is one bag
        money = coin(name, units)
        lost = money or name.lower()
        taken = unspent.get(eid, {}).get(lost, 0) if isinstance(eid, str) else 0
        gone = change == "used" or (money and change == "given")  # coins paid to someone
        if gone and taken and type(count) is int and count >= 1:
            unspent[eid][lost] = max(0, taken - count)
            if count <= taken:
                bad.append((row, "the rules already used it up"))
                continue
            count -= taken
        if gone and money and isinstance(eid, str) and credit.get(eid) and type(count) is int:
            told = count * units[money]
            used = min(told, credit[eid])
            credit[eid] -= used
            if used == told:
                bad.append((row, "the rules already used it up"))
                continue
            if (told - used) % units[money]:  # the rest, in the smallest coin
                money = name = min(units, key=lambda u: units[u])
            count = (told - used) // units[money]
        given = ungiven.get(eid, {}).get(name.lower(), 0) if isinstance(eid, str) else 0
        if change == "gained" and given and type(count) is int and count >= 1:
            ungiven[eid][name.lower()] = max(0, given - count)
            if count <= given:
                bad.append((row, "the rules already gave it"))
                continue
            count -= given
        if not person(eid):
            bad.append((row, "only a character present can hold items"))
        elif not name or len(name.split()) > NAME_LIMIT:
            bad.append((row, f"an item needs a name of up to {NAME_LIMIT} words"))
        elif change not in CHANGES:
            bad.append((row, f"change must be one of {', '.join(CHANGES)}"))
        elif type(count) is not int or not 1 <= count <= (COIN_MOST if coin(name, units) else MOST):
            bad.append((row, "count must be a whole number, at least 1"))
        elif change in ("given", "lent", "returned") and (not person(to) or to == eid):
            bad.append((row, f"an item is {change} to someone else who is present"))
        elif change == "gained" and name.lower() in (finds or {}):
            bad.append((row, f"{name} is a special find: pick it up or take it where it lies"))
        elif change == "used" and (finds or {}).get(name.lower()) is False:
            bad.append((row, f"{name} is not used up"))
        elif change == "taken" and (why := loot(source, eid)):
            bad.append((row, why))
        elif change == "gained" and source is not None and (why := giver(source, eid)):
            bad.append((row, why))
        elif unit := coin(name, units):
            mine = coins(eid)
            if change not in COIN_CHANGES:
                bad.append((row, f"coins are {', '.join(COIN_CHANGES)}"))
            elif change == "taken":  # the very coins they carry, no change made
                theirs = coins(source)
                if theirs.get(unit, 0) < count:
                    bad.append((row, Told(f"{_title(state, source)} doesn't carry {count} {unit}")))
                else:
                    theirs[unit] -= count
                    if not theirs[unit]:
                        del theirs[unit]
                    mine[unit] = mine.get(unit, 0) + count
            elif change == "picked up":
                key = lying(unit)
                if key is None or held(place).get(key, 0) < count:
                    bad.append((row, Told(f"there are no {count} {unit} here to pick up")))
                else:
                    move(place, None, key, count)
                    mine[unit] = mine.get(unit, 0) + count
            elif change == "gained":
                paid = unpaid.get(eid, {}).get(unit, 0)
                if paid:
                    unpaid[eid][unit] = max(0, paid - count)
                more = count - paid
                if pays_most is not None and more > 0:
                    more = min(more, pays_most)
                    pays_most -= more
                if more <= 0:
                    bad.append((row, "the rules already paid it"))
                elif source is None:
                    bad.append((row, NOWHERE))
                else:
                    # The payer's own coins when they carry enough; else theirs off the sheet.
                    _pay(coins(source), unit, more, units)
                    mine[unit] = mine.get(unit, 0) + more
            elif not _pay(mine, unit, count, units):
                bad.append((row, Told(f"{eid} doesn't carry {count} {unit}")))
            elif change == "given":
                theirs = coins(to)
                theirs[unit] = theirs.get(unit, 0) + count
        elif change == "gained" and source is None and (count > 1 or eid in found_alone):
            bad.append((row, NOWHERE))
        elif change == "gained":
            if source is None:
                found_alone.add(eid)
            elif held(source).get(_key(held(source), name), 0) >= count:
                move(source, eid, name, count)  # the giver's own, when they carry it
                continue
            mine = held(eid)
            key = _key(mine, name)
            mine[key] = mine.get(key, 0) + count
            if source is not None:
                went(key, source, eid, new=True)
        elif change == "picked up":
            if place is None or held(place).get(_key(held(place), name), 0) < count:
                bad.append((row, Told(f"there is no {name} here to pick up")))
            else:
                move(place, eid, name, count)
        elif change == "taken":
            slot = _key(on(source), name)
            bag = min(count, held(source).get(_key(held(source), name), 0))
            offs = on(source).get(slot, [])  # one delta per copy: off their hands or back
            if bag + len(offs) < count:
                bad.append((row, Told(f"{_title(state, source)} doesn't carry {count} {name}")))
            else:
                key = move(source, eid, name, bag) if bag else slot
                if worn_count := count - bag:
                    # plain deltas: they go into the turn's record
                    stripped += [
                        StateDelta(o.op, o.target, o.path, o.value) for o in offs[:worn_count]
                    ]
                    on(source)[slot] = offs[worn_count:]
                    mine = held(eid)
                    key = _key(mine, key)
                    mine[key] = mine.get(key, 0) + worn_count
                    went(key, source, eid)
                    for off in offs[:worn_count]:
                        if isinstance(off, TakenOff):
                            stripped += off.also
                            if off.wear is not None:
                                kept = things(eid)[ITEM_WEAR]
                                kept[key] = [*kept.get(key, ()), off.wear]
        elif held(eid).get(_key(held(eid), name), 0) < count:
            bad.append((row, Told(f"{eid} doesn't carry {count} {name}")))
        elif change == "returned":
            loan = next(
                (
                    r
                    for r in owes(eid)
                    if r.get("owner") == to and str(r.get("item", "")).lower() == name.lower()
                ),
                None,
            )
            if loan is None or loan.get("count", 1) < count:
                bad.append((row, f"{eid} didn't borrow {count} {name} from {to}"))
                continue
            move(eid, to, name, count)
            left = loan.get("count", 1) - count
            loans[eid] = [r for r in owes(eid) if r is not loan]
            if left > 0:
                loans[eid].append({**loan, "count": left})
        else:
            target = to if change in ("given", "lent") else place if change == "dropped" else None
            key = move(eid, target, name, count)
            if change == "lent":
                owes(to).append({"item": key, "count": count, "owner": eid})
    deltas = [
        StateDelta("set", eid, field, kept)
        for eid, now in holdings.items()
        for field, kept in changed(state.entities[eid].attrs, now).items()
    ]
    deltas += [
        StateDelta("set", eid, BORROWED, rows)
        for eid, rows in loans.items()
        if rows != borrowed(state.entities[eid].attrs)
    ]
    deltas += [
        StateDelta("set", eid, COINS, dict(held))
        for eid, held in purses.items()
        if held != purse(state.entities[eid].attrs, units)
    ]
    return deltas + stripped, bad


def items_brief(
    state: GameState,
    pcs: Collection[str] = (),
    beaten: Beaten | None = None,
    units: Mapping[str, int] | None = None,
    gear: Gear | None = None,
) -> str:
    """Narrator context: what each player character carries, items lying where the player
    is, what beaten foes here carry, and loans between people here. The party's own list
    keeps the narrator from paying with coins or handing over items code doesn't hold."""
    lines = []
    for eid in pcs:
        entity = state.entities.get(eid)
        if entity is None:
            continue
        cash = purse(entity.attrs, units) if units else {}
        own = list(gear(eid)) if gear else []
        own += _listed(entity.attrs)
        own += [f"{v} {k}" for k, v in cash.items() if v > 0]
        held = ", ".join(own) if own else "nothing, and no coins"
        lines.append(f"\n{_title(state, eid)} carries: {held}.")
    beaten = beaten or dead_only(state)
    for eid in state.scene.present:
        entity = state.entities.get(eid)
        if entity is None or entity.kind != "character" or eid in pcs or beaten(eid):
            continue
        cash = purse(entity.attrs, units) if units else {}
        loot = list(gear(eid)) if gear else []
        loot += _listed(entity.attrs)
        loot += [f"{v} {k}" for k, v in cash.items() if v > 0]
        if loot:
            lines.append(
                f"\n{_title(state, eid)} is beaten and carries: {', '.join(loot[:SHOWN])}."
            )
    place = state.scene.location
    if place in state.entities:
        lying = _listed(state.entities[place].attrs)
        if lying:
            lines.append(f"\nItems left here: {', '.join(lying[:SHOWN])}.")
    here = set(state.scene.present)
    loans = [
        f"- {_title(state, eid)} has {row['item']}"
        + (f" ({row['count']})" if row.get("count", 1) > 1 else "")
        + f", lent by {_title(state, row['owner'])}, who expects it back"
        for eid, entity in sorted(state.entities.items())
        for row in borrowed(entity.attrs)
        if eid in here or row.get("owner") in here
    ]
    if loans:
        lines.append("\nLent items:\n" + "\n".join(loans))
    return "".join(lines)


def _title(state: GameState, eid: object) -> str:
    entity = state.entities.get(eid) if isinstance(eid, str) else None
    return (entity_title(entity.attrs) or entity.id) if entity is not None else str(eid)
