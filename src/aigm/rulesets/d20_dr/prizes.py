"""A ship lashed to the party's after boarding, and what becomes of it (D-255, issue #896).

A ship is taken when its crew has struck its colours or lost the fight on deck: its block is
then ``broken``. The party may take its cargo, its cabin and stores and its crew (D-290), and
then take command of it, cast off from it or scuttle it; code does the whole of each. One that
isn't taken can only be cast off from.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from aigm.core import decks
from aigm.core.delta import SCENE_TARGET
from aigm.core.names import entity_title
from aigm.core.state import IN_SIGHT_OF, LAST_PLACE, SIGHTED
from aigm.ruleset import JSON, Button, IntentError, Panel, ShipHold, StateDelta
from aigm.rulesets.d20_dr import (
    berths,
    captives,
    convoy,
    hold,
    loot,
    notoriety,
    others,
    sailing,
    sheet,
    ships,
    yard,
)
from aigm.rulesets.d20_dr.sea import STORES, Sea, Spirits
from aigm.rulesets.d20_dr.sheet import ROUND, Changes
from aigm.rulesets.d20_dr.ships import ShipType

if TYPE_CHECKING:
    from aigm.dice import Dice
    from aigm.rulesets.d20_dr.ground import Ground
    from aigm.rulesets.d20_dr.pack import RulesPack

BUTTON = "prize:"
WAYS = ("command", "cast_off", "bring", "scuttle", "cargo", "cabin", "crew")
ALL = "all"
"""The option of the cargo button that takes everything that fits."""
OLD = ("adrift", "scuttle", "bring")
"""What becomes of the party's old ship when it takes command of a prize."""


@dataclass(frozen=True)
class Lashed:
    """The party's ship and the one lashed to it, by place ID and whole block."""

    mine: str
    block: JSON
    other: str
    theirs: JSON

    @property
    def taken(self) -> bool:
        return bool(self.theirs.get("broken")) and not self.theirs.get("sunk")

    @property
    def fits(self) -> int:
        """How many of the party's crew the other ship has room for."""
        return min(self.block["crew"], self.theirs["crew_max"])

    def why_not(self, name: str) -> str:
        """Why the party can't do as it likes with the ship called ``name``, or empty."""
        if self.theirs.get("sunk"):
            return f"{name} has sunk"
        return "" if self.taken else f"The crew of {name} has not given up"


def lashed(
    changes: Changes, state: JSON, actor: str, types: Mapping[str, ShipType]
) -> Lashed | None:
    """The ship lashed to the actor's when the party is aboard one of the two, or ``None``."""
    mine = changes[actor].get("own_ship") if actor in changes else None
    block = ships.block(changes[mine], types) if mine in changes else None
    other = (block or {}).get("boarded")
    theirs = ships.block(changes[other], types) if other in changes else None
    if mine is None or other is None or block is None or theirs is None:
        return None
    if ships.ship_place(state, (state.get("scene") or {}).get("location")) not in (mine, other):
        return None
    return Lashed(mine, block, other, theirs)


def ships_of(
    pair: Lashed, changes: Changes, state: JSON, types: Mapping[str, ShipType]
) -> decks.Lashed:
    """The two ships as the map of a fight across them needs them (D-261)."""

    def like(kind: str) -> tuple[str, ...]:
        """The other decked ships by how near their hulls come to hers (D-331). A boat, which
        has no hold, is like none of them."""
        if not types[kind].cargo:
            return ()
        near = sorted((abs(t.hp - types[kind].hp), t.id) for t in types.values() if t.cargo)
        return tuple(tid for _, tid in near if tid != kind)

    def ship(place: str, block: JSON) -> decks.Ship:
        worn = 100 * (block["max_hp"] - block["hp"]) // block["max_hp"]
        kind = block["type"]
        return decks.Ship(place, kind, _title(changes, place), worn, like(kind))

    lies = pair.block.get("lies") or {}
    here = ships.ship_place(state, (state.get("scene") or {}).get("location"))
    return decks.Lashed(
        ship(pair.mine, pair.block),
        ship(pair.other, pair.theirs),
        starboard=lies.get("starboard", True),
        against=lies.get("against", False),
        aboard=here == pair.other,
    )


def losses(
    changes: Changes,
    state: JSON,
    actor: str,
    pack: RulesPack,
    fight_now: JSON,
    foes: Sequence[str],
) -> JSON:
    """The dead among ``foes`` are taken off the other ship's crew; the fight that is
    returned keeps who was counted. Heroes and companions are no part of a crew's number."""
    pair = lashed(changes, state, actor, pack.ships)
    counted = fight_now.get("lost") or []
    fresh = [eid for eid in foes if eid not in counted and sheet.is_dead(changes[eid])]
    if pair is None or not fresh:
        return fight_now
    left = max(0, pair.theirs["crew"] - len(fresh))
    _set(changes, pair.other, crew=left)
    changes.notes.append(f"{changes.name(pair.other)} has {left} of her crew left.")
    return {**fight_now, "lost": [*counted, *fresh]}


def end_aboard(
    changes: Changes, state: JSON, actor: str, pack: RulesPack, ground: Ground
) -> str | None:
    """When a fight across two ships ends, the party is on the ship the hero stands on. Returns
    it when that is the other one than before."""
    pair = lashed(changes, state, actor, pack.ships)
    if pair is None or actor not in ground.at:
        return None
    both = ships_of(pair, changes, state, pack.ships)
    over = decks.on_theirs(ground.board, ground.at[actor], both)
    if over is None or ground.board.id != both.map_id or over == both.aboard:
        return None
    ship = pair.other if over else pair.mine
    changes.deltas.append(StateDelta("set", SCENE_TARGET, "location", ship))
    changes.notes.append(f"The party is aboard {changes.name(ship)}.")
    return ship


def adrift(changes: Changes, state: JSON, actor: str, pack: RulesPack) -> None:
    """A beaten party is left on its own ship, and the other casts off (D-278)."""
    pair = lashed(changes, state, actor, pack.ships)
    if pair is None or pair.taken:
        return
    for ship in (pair.mine, pair.other):
        _set(changes, ship, boarded=None)
    if ships.ship_place(state, (state.get("scene") or {}).get("location")) != pair.mine:
        _go(changes, state, pair.mine, pair.other)
    changes.notes.append(f"{changes.name(pair.other)} casts off.")


def won(changes: Changes, state: JSON, actor: str, pack: RulesPack) -> None:
    """A fight on deck ends with no enemy standing: the ship lashed to the party's is taken."""
    pair = lashed(changes, state, actor, pack.ships)
    if pair is not None and not (pair.taken or pair.theirs.get("sunk")):
        _set(changes, pair.other, broken=True)
        changes.notes.append(f"{changes.name(pair.other)} is taken.")
        if pack.sea is not None:
            notoriety.beaten(pack.sea, changes, pair.other)


def ship_holds(changes: Changes, state: JSON, actor: str, pack: RulesPack) -> tuple[ShipHold, ...]:
    """What the ships in sight and the one lashed to the party's carry (D-268). A ship the
    party took before anyone had picked her goods still waits for them."""
    mine = changes[actor].get("own_ship") if actor in changes else None
    if state.get("fight") or mine not in changes:
        return ()
    pair, out = lashed(changes, state, actor, pack.ships), []
    along = (changes[mine].get("ship") or {}).get(convoy.BRINGS)
    for eid in changes.ids():
        place = changes[eid]
        beside = eid == along or pair is not None and eid == pair.other
        if not (beside or eid == mine or place.get(IN_SIGHT_OF) == mine):
            continue
        block = ships.block(place, pack.ships)
        if block is None or block.get("sunk") or not block["cargo_max"]:
            continue
        captured = eid == along or beside and pair is not None and pair.taken
        laden = block.get("laden", 0)
        # A count from before goods had names is no hold to fill.
        fresh = "hold" not in block and not block["cargo"] and "laden" not in block
        kind, known = loot.kind_of(pack.sea, pack.ships, block), "hold" in block and not laden
        if eid == mine and not laden or not (laden or known or fresh and captured):
            continue
        out.append(
            ShipHold(
                eid,
                changes.name(eid),
                pack.ships[block["type"]].name,
                captured or eid == mine,
                "" if fresh else loot.rides(block),
                (hold.words(hold.goods(block)) or "nothing") if known else "",
                laden or (block["cargo_max"] if fresh else 0),
                exact=not fresh,
                tends=loot.tends(kind),
            )
        )
    return tuple(out)


def fill_holds(
    changes: Changes, state: JSON, actor: str, rows: Sequence[object], pack: RulesPack
) -> list[str]:
    """Lay the goods the GM picked in the holds that wait for them. Returns why any were
    refused; a hold whose goods were all refused still waits. When code rolled how full a
    ship is, the cheapest of her goods fill what the GM left open."""
    waiting = {s.ship: s for s in ship_holds(changes, state, actor, pack) if s.waits}
    if not waiting:
        return ["no ship waits for its cargo"]
    held: dict[str, dict[str, int]] = {}
    refused = []
    for row in rows:
        row = row if isinstance(row, dict) else {}
        ship = row.get("ship", next(iter(waiting)) if len(waiting) == 1 else None)
        if not isinstance(ship, str) or ship not in waiting:
            refused.append(f"ship is one of: {', '.join(waiting)}")
            continue
        aboard = held.setdefault(ship, {})
        slots, room = row.get("slots"), waiting[ship].waits - sum(aboard.values())
        goods = _may_carry(changes, ship, pack)
        try:
            what = _listed(goods, hold.named(row.get("goods")), waiting[ship].name)
            if type(slots) is not int or slots < 1:
                raise IntentError(f"{what} fills a whole number of slots, 1 or more")
            if what in goods and (most := goods[what].most):  # rare goods: never a full hold
                slots = min(slots, most - aboard.get(what, 0))
                if slots < 1:
                    raise IntentError(f"a ship carries at most {hold.slots(most)} of {what}")
            if room < 1:
                raise IntentError(f"{waiting[ship].name} has no slot left for {what}")
            slots = min(slots, room)
        except IntentError as why:
            refused.append(str(why))
        else:
            hold.add(aboard, what, slots)
    if not rows:  # an empty hold is a fair answer, unless code rolled that she carries some
        held = {ship: {} for ship, s in waiting.items() if not s.exact}
    for ship, aboard in held.items():
        if rows and not aboard:
            continue
        if waiting[ship].exact and (open_slots := waiting[ship].waits - sum(aboard.values())):
            hold.add(aboard, _filler(_may_carry(changes, ship, pack), aboard), open_slots)
        block = ships.block(changes[ship], pack.ships) or {}
        for what, slots in hold.goods(block).items():
            hold.add(aboard, what, slots)
        _set(changes, ship, **loot.entries(aboard, 0))
    return refused


def _may_carry(changes: Changes, ship: str, pack: RulesPack) -> dict[str, loot.Goods]:
    block = ships.block(changes[ship], pack.ships) or {}
    return loot.carried(pack.sea, loot.kind_of(pack.sea, pack.ships, block))


def _listed(goods: Mapping[str, loot.Goods], name: str, ship: str) -> str:
    """The goods as the rules pack lists them; any goods will do when it lists none."""
    what = next((g for g in goods if g.casefold() == name.casefold()), None)
    if goods and what is None:
        raise IntentError(f"{name} is not one of the trade goods {ship} may carry")
    return what or name


def _filler(goods: Mapping[str, loot.Goods], aboard: Mapping[str, int]) -> str:
    """What fills the slots the GM left open: the cheapest goods picked, but never rare ones."""
    plain = [what for what, row in goods.items() if not row.most]
    if not plain:
        return next(iter(aboard))
    return min([w for w in plain if w in aboard] or plain, key=lambda what: goods[what].price)


def _dearest(pack: RulesPack, held: Mapping[str, int]) -> list[str]:
    """The goods in a hold, the dearest first."""
    return sorted(held, key=lambda what: -_price(pack, what))


def _price(pack: RulesPack, what: str) -> int:
    """The silver a slot of these goods is worth, or 0 when the rules pack doesn't say."""
    goods = pack.sea.goods if pack.sea is not None else {}
    return goods[what].price if what in goods else 0


def plunder(
    changes: Changes, state: JSON, actor: str, what: object, pack: RulesPack
) -> tuple[str, str]:
    """Shift the taken ship's cargo to the party's own hold, as much as fits: what was done, and
    what was taken in a few words."""
    pair = _beside(changes, state, actor, pack)
    mine, other = changes.name(pair.mine), changes.name(pair.other)
    if why := pair.why_not(other) or _no_cargo(pair):
        raise IntentError(why)
    aboard = hold.goods(pair.theirs)
    one = None if what in (None, "", ALL) else hold.find(aboard, str(what))
    if one is None and what not in (None, "", ALL):
        raise IntentError(f"{other} carries: {hold.words(aboard)}")
    order = _dearest(pack, aboard) if one is None else [one]
    left, held, moved = hold.move(pair.theirs, pair.block, order)
    _set(changes, pair.other, **left)
    _set(changes, pair.mine, **held)
    changes.tick(ROUND)
    now = f"{held['cargo']} of {pair.block['cargo_max']} slots are full"
    changes.notes.append(f"Moved to the hold of {mine}: {hold.words(moved)} (slots). {now}.")
    if left["hold"]:
        changes.notes.append(f"Still aboard {other}: {hold.words(left['hold'])}.")
    return f"{changes.name(actor)} takes cargo from {other}", _all_of(pack, moved, "worth ")


def search(
    changes: Changes, state: JSON, actor: str, pcs: list[str], pack: RulesPack, dice: Dice
) -> tuple[str, list[str]]:
    """Search the taken ship's cabin and stores, once (D-268, D-290): what was done and what
    was found."""
    pair = _beside(changes, state, actor, pack)
    other = changes.name(pair.other)
    if why := pair.why_not(other) or _no_cabin(pair, pack):
        raise IntentError(why)
    found = loot.search(pack, changes, pair.other, pair.theirs, actor, pcs, dice)
    kind = loot.kind_of(pack.sea, pack.ships, pair.theirs)
    assert kind is not None  # see `loot.cabin`
    if got := loot.stores(kind, changes, pair.mine, pair.block, pair.other, dice):
        found.append(got)
    changes.tick(ROUND)
    return f"{changes.name(actor)} searches the cabin of {other}", found


def capture(
    changes: Changes, state: JSON, actor: str, pack: RulesPack, dice: Dice
) -> tuple[str, int]:
    """Take the taken ship's surviving crew prisoner (D-290): what was done, and how many."""
    pair = _beside(changes, state, actor, pack)
    other = changes.name(pair.other)
    if why := pair.why_not(other):
        raise IntentError(why)
    kind = loot.kind_of(pack.sea, pack.ships, pair.theirs)
    mine, theirs = (pair.mine, pair.block), (pair.other, pair.theirs)
    count = captives.capture(kind, changes, *mine, *theirs, dice)
    changes.tick(ROUND)
    return f"{changes.name(actor)} captures the crew of {other}", count


def _beside(changes: Changes, state: JSON, actor: str, pack: RulesPack) -> Lashed:
    pair = lashed(changes, state, actor, pack.ships)
    if pair is None or state.get("fight"):
        raise IntentError("no captured ship lies at the party's side")
    return pair


def _no_cabin(pair: Lashed, pack: RulesPack) -> str:
    if loot.cabin(pack.sea, pack.ships, pair.theirs):
        return ""
    if loot.CABIN not in loot.looted(pair.theirs):
        return "She has no cabin"
    return "Her cabin has been searched"


_EMPTY = "Her hold is empty"


def _no_cargo(pair: Lashed) -> str:
    """Why no cargo can be taken from the other ship, or empty."""
    if not pair.theirs["cargo"]:
        known = "hold" in pair.theirs and not pair.theirs.get("laden")
        return _EMPTY if known else "Nobody has seen her hold yet"
    if not pair.block["cargo_max"]:
        return "Your ship has no hold"
    return "" if hold.free(pair.block) else "Your hold is full"


def _cargo_button(pair: Lashed, why: str, pack: RulesPack) -> Button:
    """Take one of the goods, or all that fits of them, the dearest first."""
    aboard, room = hold.goods(pair.theirs), max(0, hold.free(pair.block))
    why = why or _no_cargo(pair)
    dearest = _dearest(pack, aboard)
    options = [(what, _capital(what)) for what in dearest]
    amounts = [_worth(min(aboard[g], room), _price(pack, g), aboard[g]) for g in dearest]
    lists: list[tuple[tuple[str, str], ...]] = [()] * len(dearest)
    if len(options) > 1:
        _, _, moved = hold.move(pair.theirs, pair.block, dearest)
        fits = pair.theirs["cargo"] <= room
        priced = any(_price(pack, what) for what in moved)
        some = "Take the most valuable" if priced else "Fill your hold"
        options.insert(0, (ALL, "Take everything" if fits else some))
        amounts.insert(0, _all_of(pack, moved))
        rows = [(_capital(g), _worth(slots, _price(pack, g))) for g, slots in moved.items()]
        lists.insert(0, (*rows, ("Total", amounts[0])))  # listed before anything moves
    return Button(
        BUTTON + "cargo",
        "Take cargo",
        not why,
        why,
        tuple(options),
        roll=_fit(pair.theirs["cargo"], room, hold.slots),
        option_rolls=tuple(amounts),
        option_lists=tuple(lists),
    )


def _join_button(
    changes: Changes, pair: Lashed, why: str, types: Mapping[str, ShipType]
) -> tuple[Button, ...]:
    """Take the prisoners who would sign on into the crew, while there are any."""
    if not (willing := pair.block.get(captives.WILLING, 0)):
        return ()
    fits = captives.joining(pair.block, convoy.away(convoy.brought(changes, pair.block, types)))
    why = why or ("" if fits else "No room for more crew")
    says = _fit(willing, fits) if fits < willing else f"{willing} would join"
    return (Button(BUTTON + "join", "Let prisoners join", not why, why, roll=says),)


def _capital(what: str) -> str:
    return what[0].upper() + what[1:]


def _all_of(pack: RulesPack, moved: Mapping[str, int], worth: str = "") -> str:
    total = sum(_price(pack, what) * slots for what, slots in moved.items())
    return hold.slots(sum(moved.values())) + (f" · {worth}{total:,} silver" if total else "")


def _worth(slots: int, price: int, of: int | None = None) -> str:
    """Slots of one kind of goods, out of how many aboard, and what they are worth."""
    count = hold.slots(slots) if of in (None, slots) else f"{slots} of {hold.slots(of or 0)}"
    return count + (f" · {slots * price:,} silver" if price else "")


def _fit(count: int, room: int, say: Callable[[int], str] = str) -> str:
    """How many there are, and how many the party's ship has room for if that is fewer."""
    return say(count) if count <= room else f"Room for {room} of {say(count)}"


def _lost_by_command(pair: Lashed, mine: str) -> list[str]:
    """What the party gives up when it takes command, before it chooses."""
    said, crew, cargo = [], pair.block["crew"], pair.block["cargo"]
    if pair.fits < crew:
        said.append(f"She has room for only {pair.fits} of your {crew} crew.")
    prisoners = captives.held(pair.block)
    if (berths := pair.theirs["crew_max"]) < prisoners:
        said.append(f"She has room for only {berths} of your {prisoners} prisoners.")
    if (room := max(0, hold.free(pair.theirs))) < cargo:
        said.append(
            f"She has room for {room} of your {cargo} cargo; the rest stays on {mine}."
            if room
            else f"She has no room for your cargo; it stays on {mine}."
        )
    return said


def panel(state: JSON, actor: str, pack: RulesPack) -> Panel | None:
    """The choices while a ship lies lashed to the party's and no one fights."""
    changes = Changes(state)
    pair = lashed(changes, state, actor, pack.ships)
    if pair is None or state.get("fight"):
        return None
    mine, other = _title(changes, pair.mine), _title(changes, pair.other)
    why = pair.why_not(other)
    wreck = f"{other} is a derelict and can't sail" if pair.theirs["hp"] <= 0 else ""
    searched, survivors = _no_cabin(pair, pack), pair.theirs["crew"]
    unseen = [] if why or searched else ["Her cabin is not searched yet."]
    kept = why or captives.why_not(pair.block, pair.theirs)
    held = [f"{pair.theirs['cargo']} cargo"] if pair.theirs["cargo"] else []
    held += [f"{survivors} crew"] if survivors else []
    still = [f"Still aboard: {', '.join(held)}."] if held else []
    before = convoy.brought(changes, pair.block, pack.ships)
    crew, silver = convoy.strong(pair.block, before), 0
    if pack.sea is not None:
        silver = convoy.worth(pack.sea, pack.ships, pair.block, pair.theirs)
        hers, _ = convoy.cargo(pack.sea, pair.block, pair.theirs)
    left = f" and leaves {_title(changes, before[0])} adrift" if before else ""

    if lost := convoy.homeless(pair.block, before):
        left += f". {lost} more on it have no room with you and leave"

    def bringing(whom: str, need: int) -> str:
        return f"Bringing {whom} in takes {need} of your {crew} crew{left}."

    under = berths.captain(changes, pair.mine)  # a hand neither takes nor sells her (D-382)
    theirs = berths.decides(changes, under) if under is not None else ""
    no_sale = why or wreck or theirs or convoy.why_not(pack.ships, crew, pair.theirs)
    along = not convoy.why_not(pack.ships, crew, pair.block)
    stay = convoy.split(crew, pair.block, pair.theirs)
    old_ship = [bringing(mine, stay)]
    if gone := max(0, crew - pair.theirs["crew_max"]):
        old_ship.append(f"{gone} of them leave when {mine} is sold.")
    command = Button(
        BUTTON + "command",
        "Take command",
        not (why or wreck),
        why or wreck,
        (
            *((("bring", f"Yes, and bring {mine} in"),) if along else ()),
            ("adrift", f"Yes, and leave {mine} adrift"),
            ("scuttle", f"Yes, and sink {mine}"),
        ),
        confirm=" ".join(
            [
                f"Her hull is {pair.theirs['hp']} of {pair.theirs['max_hp']}.",
                *_lost_by_command(pair, mine),
                *(old_ship if along else []),
                *unseen,
            ]
        ),
    )
    buttons = (
        # What has been taken already is no choice any more, so its button is gone.
        *((_cargo_button(pair, why, pack),) if _no_cargo(pair) != _EMPTY else ()),
        *(
            (
                Button(
                    BUTTON + "crew",
                    "Capture crew",
                    not kept,
                    kept,
                    roll=_fit(survivors, captives.room(pair.block), "{} aboard".format),
                ),
            )
            if survivors
            else ()
        ),
        # Not beside "Capture crew", so the panel keeps to six buttons.
        *(_join_button(changes, pair, why, pack.ships) if kept or not survivors else ()),
        *((Button(BUTTON + "cabin", "Search cabin", not why, why),) if not searched else ()),
        *((command,) if not theirs else ()),
        # Whoever neither sails nor sinks her casts off, so that is where selling her is asked.
        Button(BUTTON + "cast_off", "Cast off")
        if no_sale
        else Button(
            BUTTON + "cast_off",
            "Cast off",
            options=(("bring", "Yes, and bring her in"), ("adrift", "Yes, and leave her adrift")),
            confirm=" ".join(
                [
                    f"She is {convoy.shape(pair.theirs)[0]} and sells for {silver:,} silver in "
                    f"port{', cargo included' if hers else ''}.",
                    bringing("her", convoy.hands(pair.theirs)),
                    *unseen,
                ]
            ),
        ),
        Button(
            BUTTON + "scuttle",
            "Scuttle",
            not why,
            why,
            (("yes", f"Yes, sink {other}"),),
            confirm=" ".join([*still, *unseen]) or "Nothing is left aboard.",
        ),
        *(
            (Button(BUTTON + "bring", "Bring her in", False, no_sale),)
            if no_sale and not (why or wreck) and convoy.hull(pack.ships, pair.theirs)
            else ()
        ),
    )
    if theirs:
        buttons = (*buttons, Button(BUTTON + "command", "Take command", False, theirs))
    return Panel("Prize" if pair.taken else "Lashed together", (), buttons, docked=True)


def settle(
    changes: Changes,
    state: JSON,
    actor: str,
    pcs: list[str],
    way: object,
    old: object,
    types: Mapping[str, ShipType],
    sea: Sea | None,
) -> str:
    """Do what the party chose, and return it in one line."""
    pair = lashed(changes, state, actor, types)
    if pair is None:
        raise IntentError("no ship is lashed to the party's")
    if state.get("fight"):
        raise IntentError(f"{changes.name(pair.other)} is not taken while the fight goes on")
    if way not in WAYS or old not in OLD:
        raise IntentError(f"way is one of {', '.join(WAYS)}; old is one of {', '.join(OLD)}")
    mine, other = changes.name(pair.mine), changes.name(pair.other)
    if way != "cast_off" and (why := pair.why_not(other)):
        raise IntentError(why)
    if way == "command" and pair.theirs["hp"] <= 0:
        raise IntentError(f"{other} is a derelict and can't sail")
    along = pair.theirs if way == "bring" else pair.block if old == "bring" else None
    if along is not None and way in ("bring", "command"):
        crew = convoy.strong(pair.block, convoy.brought(changes, pair.block, types))
        if why := convoy.why_not(types, crew, along):
            raise IntentError(why)
    who, spirits = changes.name(actor), sea and sea.spirits
    for ship in (pair.mine, pair.other):
        _set(changes, ship, boarded=None)
    changes.tick(ROUND)
    if way == "command":
        if old == "bring":  # another prize goes first, so that her hands are back
            convoy.part(changes, pair.mine, types)
            pair = replace(pair, block=ships.block(changes[pair.mine], types) or pair.block)
        take(changes, pair, pcs, actor, spirits, old == "bring")
        if old == "scuttle":
            sink(changes, pair.mine)
        elif old == "adrift":
            changes.notes.append(f"{mine} is left adrift.")
        _go(changes, state, pair.other, pair.mine)
        return f"{who} takes command of {other}"
    if way == "scuttle":
        sink(changes, pair.other)
    if way == "bring":
        convoy.man(changes, pair.mine, pair.other, types)
        if spirits is not None:
            yard.crew_event(spirits, changes, pair.mine, "prize")
    _go(changes, state, pair.mine, pair.other)
    if way == "bring":
        return f"{who} sends hands to bring {other} in"
    others.forget(changes, pair.other, IN_SIGHT_OF)  # done with her: she falls behind
    return f"{who} scuttles {other}" if way == "scuttle" else f"{mine} casts off from {other}"


def take(
    changes: Changes,
    pair: Lashed,
    pcs: list[str],
    captain: str,
    spirits: Spirits | None,
    bring: bool = False,
) -> None:
    """The party's crew mans the prize, and the prize's crew is put aboard the old ship; or
    with ``bring`` some of the party's crew sail the old ship along, and the others get boats."""
    mine, theirs = pair.block, pair.theirs
    behind = mine["crew"] - pair.fits
    if bring:
        behind = convoy.split(mine["crew"], mine, theirs)
    crew = mine["crew"] - behind
    blocks = [dict(changes[ship]["ship"]) for ship in (pair.mine, pair.other)]
    crews = [{key: block.pop(key) for key in convoy.CREWS if key in block} for block in blocks]
    stores = {store: mine[store] for store in STORES if store in mine}
    old, new = blocks
    freed = captives.carry_over(crews[0], theirs, changes.notes)
    ashore = theirs["crew"] + behind + freed  # whoever isn't aboard the prize
    crew_left = behind if bring else min(ashore, mine["crew_max"])
    rest, cargo, moved = hold.move(mine, theirs)
    beaten = {} if bring else crews[1]
    left = {**old, **beaten, **dict.fromkeys(stores, 0), **rest, "crew": crew_left}
    changes.set(pair.mine, "ship", left)
    manned = {**new, **crews[0], **stores, **cargo, "crew": crew, "broken": False}
    changes.set(pair.other, "ship", manned)
    here = changes[pair.mine]
    for key in (sailing.AT, "inside"):  # it lies where the ship it is lashed to does
        if key in here:
            changes.set(pair.other, key, here[key])
    others.forget(changes, pair.other, IN_SIGHT_OF, SIGHTED)
    for pc in pcs:
        if pc in changes:
            changes.set(pc, "own_ship", pair.other)
            changes.set(pc, "captain", pc == captain)
    changes.notes.append(
        f"The party's crew, {crew} strong, mans {changes.name(pair.other)} and brings its stores."
    )
    if moved:
        changes.notes.append(f"Cargo brought over: {hold.words(moved)} (slots).")
    if rest["hold"]:
        changes.notes.append(f"Cargo with no room, left behind: {hold.words(rest['hold'])}.")
    if bring:
        convoy.follow(changes, pair.other, pair.mine, behind)
    elif behind:
        changes.notes.append(f"She has no room for {behind} of them, who stay behind.")
    if boats := ashore - crew_left:
        why = "are put off" if bring else f"don't fit on {changes.name(pair.mine)}"
        changes.notes.append(f"{boats} {why} and take to boats.")
    if crew < theirs["crew_min"]:
        changes.notes.append(f"She is short-handed: she needs {theirs['crew_min']}.")
    if spirits is not None:
        yard.crew_event(spirits, changes, pair.other, "prize")


def sink(changes: Changes, ship: str) -> None:
    _set(changes, ship, hp=0, sunk=True)
    others.forget(changes, ship, IN_SIGHT_OF, SIGHTED)
    changes.notes.append(f"{changes.name(ship)} sinks. Those aboard take to the boats.")


def _go(changes: Changes, state: JSON, ship: str, left: str) -> None:
    """The party is aboard ``ship`` now, and the beaten stay with the ship it ``left``."""
    scene = state.get("scene") or {}
    if ships.ship_place(state, scene.get("location")) != ship:
        changes.deltas.append(StateDelta("set", SCENE_TARGET, "location", ship))
    for eid in scene.get("present") or ():
        char = changes[eid]
        gave_up = char.get("fled") is True or char.get("surrendered") is True
        if gave_up or not sheet.can_fight(char, changes.clock):
            if eid not in (state.get("party") or ()) and not char.get("companion"):
                changes.deltas.append(StateDelta("remove", SCENE_TARGET, "present", eid))
                changes.set(eid, LAST_PLACE, left)


def _set(changes: Changes, ship: str, **values: object) -> None:
    changes.set(ship, "ship", {**dict(changes[ship].get("ship") or {}), **values})


def _title(changes: Changes, eid: str) -> str:
    return entity_title(changes[eid]) or eid
