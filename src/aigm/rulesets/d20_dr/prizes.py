"""A ship lashed to the party's after boarding, and what becomes of it (D-255, issue #896).

A ship is taken when its crew has struck its colours or lost the fight on deck: its block is
then ``broken``. The party may take command of it, cast off from it or scuttle it, and code
does the whole of each. One that isn't taken can only be cast off from.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from aigm.core import decks
from aigm.core.delta import SCENE_TARGET
from aigm.core.names import entity_title
from aigm.core.state import IN_SIGHT_OF, LAST_PLACE, SIGHTED
from aigm.ruleset import JSON, Button, IntentError, Panel, PanelRow, ShipHold, StateDelta
from aigm.rulesets.d20_dr import hold, loot, notoriety, others, sailing, sheet, ships, yard
from aigm.rulesets.d20_dr.sea import STORES, Spirits
from aigm.rulesets.d20_dr.sheet import ROUND, Changes
from aigm.rulesets.d20_dr.ships import ShipType

if TYPE_CHECKING:
    from aigm.dice import Dice
    from aigm.rulesets.d20_dr.ground import Ground
    from aigm.rulesets.d20_dr.pack import RulesPack

BUTTON = "prize:"
WAYS = ("command", "cast_off", "scuttle", "cargo", "cabin")
ALL = "all"
"""The option of the cargo button that takes everything that fits."""
OLD = ("adrift", "scuttle")
"""What becomes of the party's old ship when it takes command of a prize."""
_CREWS = (
    *("specialists", "shanties", "songs", "boons", "luck", "morale"),
    *("prize_at", "shared_at", "spirits"),
)
"""What a ship's block says of its crew, which goes with them to another ship."""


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


def ships_of(pair: Lashed, changes: Changes, state: JSON) -> decks.Lashed:
    """The two ships as the map of a fight across them needs them (D-261)."""

    def ship(place: str, block: JSON) -> decks.Ship:
        worn = 100 * (block["max_hp"] - block["hp"]) // block["max_hp"]
        return decks.Ship(place, block["type"], _title(changes, place), worn)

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


def end_aboard(changes: Changes, state: JSON, actor: str, pack: RulesPack, ground: Ground) -> None:
    """When a fight across two ships ends, the party is on the ship the hero stands on."""
    pair = lashed(changes, state, actor, pack.ships)
    if pair is None or actor not in ground.at:
        return
    both = ships_of(pair, changes, state)
    over = decks.on_theirs(ground.board, ground.at[actor], both)
    if over is None or ground.board.id != both.map_id or over == both.aboard:
        return
    ship = pair.other if over else pair.mine
    changes.deltas.append(StateDelta("set", SCENE_TARGET, "location", ship))
    changes.notes.append(f"The party is aboard {changes.name(ship)}.")


def won(changes: Changes, state: JSON, actor: str, pack: RulesPack) -> None:
    """A fight on deck ends with no enemy standing: the ship lashed to the party's is taken."""
    pair = lashed(changes, state, actor, pack.ships)
    if pair is not None and not (pair.taken or pair.theirs.get("sunk")):
        _set(changes, pair.other, broken=True)
        changes.notes.append(f"{changes.name(pair.other)} is taken.")
        if pack.sea is not None:
            pcs = state.get("party") or [actor]
            notoriety.beaten(pack.sea, changes, pair.other, pcs)


def ship_holds(changes: Changes, state: JSON, actor: str, pack: RulesPack) -> tuple[ShipHold, ...]:
    """What the ships in sight and the one lashed to the party's carry (D-268). A ship the
    party took before anyone had picked her goods still waits for them."""
    mine = changes[actor].get("own_ship") if actor in changes else None
    if state.get("fight") or mine not in changes:
        return ()
    pair, out = lashed(changes, state, actor, pack.ships), []
    for eid in changes.ids():
        place, beside = changes[eid], pair is not None and eid == pair.other
        if not (beside or eid == mine or place.get(IN_SIGHT_OF) == mine):
            continue
        block = ships.block(place, pack.ships)
        if block is None or block.get("sunk") or not block["cargo_max"]:
            continue
        captured, laden = beside and pair is not None and pair.taken, block.get("laden", 0)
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
                tends=kind.text if kind else "",
            )
        )
    return tuple(out)


def fill_holds(
    changes: Changes, state: JSON, actor: str, rows: Sequence[object], pack: RulesPack
) -> list[str]:
    """Lay the goods the GM picked in the holds that wait for them. Returns why any were
    refused; a hold whose goods were all refused still waits. When code rolled how full a
    ship is, the first of her goods fill what the GM left open."""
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
        try:
            what = _listed(pack, hold.named(row.get("goods")))
            if type(slots) is not int or slots < 1:
                raise IntentError(f"{what} fills a whole number of slots, 1 or more")
            if slots > room:
                raise IntentError(f"{slots} slots of {what} don't fit: {room} are left")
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
            hold.add(aboard, next(iter(aboard)), open_slots)
        block = ships.block(changes[ship], pack.ships) or {}
        for what, slots in hold.goods(block).items():
            hold.add(aboard, what, slots)
        _set(changes, ship, **loot.entries(aboard, 0))
    return refused


def _listed(pack: RulesPack, name: str) -> str:
    """The goods as the rules pack lists them; any goods will do when it lists none."""
    goods = pack.sea.goods if pack.sea is not None else {}
    if goods and hold.find(goods, name) is None:
        raise IntentError(f"{name} is not one of the trade goods")
    return hold.find(goods, name) or name


def _dearest(pack: RulesPack, held: Mapping[str, int]) -> list[str]:
    """The goods in a hold, the dearest first."""
    return sorted(held, key=lambda what: -_price(pack, what))


def _price(pack: RulesPack, what: str) -> int:
    """The silver a slot of these goods is worth, or 0 when the rules pack doesn't say."""
    goods = pack.sea.goods if pack.sea is not None else {}
    return goods[what].price if what in goods else 0


def plunder(changes: Changes, state: JSON, actor: str, what: object, pack: RulesPack) -> str:
    """Shift the taken ship's cargo to the party's own hold, as much as fits."""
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
    return f"{changes.name(actor)} takes cargo from {other}"


def search(
    changes: Changes, state: JSON, actor: str, pcs: list[str], pack: RulesPack, dice: Dice
) -> tuple[str, list[str]]:
    """Search the taken ship's cabin, once (D-268): what was done and what was found."""
    pair = _beside(changes, state, actor, pack)
    other = changes.name(pair.other)
    if why := pair.why_not(other) or _no_cabin(pair, pack):
        raise IntentError(why)
    found = loot.search(pack, changes, pair.other, pair.theirs, actor, pcs, dice)
    changes.tick(ROUND)
    return f"{changes.name(actor)} searches the cabin of {other}", found


def _beside(changes: Changes, state: JSON, actor: str, pack: RulesPack) -> Lashed:
    pair = lashed(changes, state, actor, pack.ships)
    if pair is None or state.get("fight"):
        raise IntentError("no captured ship lies at the party's side")
    return pair


def _no_cabin(pair: Lashed, pack: RulesPack) -> str:
    if loot.cabin(pack.sea, pack.ships, pair.theirs):
        return ""
    return (
        "Her cabin has been searched"
        if loot.CABIN in loot.looted(pair.theirs)
        else "She has no cabin"
    )


def _no_cargo(pair: Lashed) -> str:
    """Why no cargo can be taken from the other ship, or empty."""
    if not pair.theirs["cargo"]:
        known = "hold" in pair.theirs and not pair.theirs.get("laden")
        return "Her hold is empty" if known else "Nobody has seen her hold yet"
    if not pair.block["cargo_max"]:
        return "Your ship has no hold"
    return "" if hold.free(pair.block) else "Your hold is full"


def _cargo_button(pair: Lashed, why: str, pack: RulesPack) -> Button:
    """Take one of the goods, or all that fits of them, the dearest first."""
    aboard, room = hold.goods(pair.theirs), max(0, hold.free(pair.block))
    why = why or _no_cargo(pair)
    options, worth = [], []
    for what in _dearest(pack, aboard):
        options.append((what, f"{what[0].upper()}{what[1:]}: {_part(aboard[what], room)}"))
        price = _price(pack, what)
        worth.append(f"{price:,} silver a slot" if price else "")
    if len(options) > 1:
        fits, (_, _, moved) = (
            pair.theirs["cargo"] <= room,
            hold.move(pair.theirs, pair.block, _dearest(pack, aboard)),
        )
        total = sum(_price(pack, what) * slots for what, slots in moved.items())
        options.insert(0, (ALL, "Everything" if fits else "As much as fits, dearest first"))
        worth.insert(0, f"{total:,} silver in all" if total else "")
    sub = f"{pair.theirs['cargo']} aboard, room for {room}"
    return Button(
        BUTTON + "cargo",
        "Take cargo",
        not why,
        why,
        tuple(options),
        roll=sub,
        option_rolls=tuple(worth) if any(worth) else (),
    )


def _part(slots: int, room: int) -> str:
    return hold.slots(slots) if slots <= room else f"{room} of {hold.slots(slots)}"


def _cargo_over(pair: Lashed, mine: str) -> str:
    """What becomes of the party's cargo when it takes command, before it chooses."""
    if not pair.block["cargo"]:
        return ""
    room, all_of_it = hold.free(pair.theirs), pair.block["cargo"]
    if room >= all_of_it:
        return " Your cargo comes too."
    if not room:
        return f" She has no room for your cargo; it stays on {mine}."
    return f" She has room for {room} of your {all_of_it} slots of cargo; the rest stays on {mine}."


def panel(state: JSON, actor: str, pack: RulesPack) -> Panel | None:
    """The choices while a ship lies lashed to the party's and no one fights."""
    changes = Changes(state)
    pair = lashed(changes, state, actor, pack.ships)
    if pair is None or state.get("fight"):
        return None
    mine, other = _title(changes, pair.mine), _title(changes, pair.other)
    why = pair.why_not(other)
    wreck = f"{other} is a derelict and can't sail" if pair.theirs["hp"] <= 0 else ""
    cabin = loot.cabin(pack.sea, pack.ships, pair.theirs)
    unseen = " Her cabin has not been searched." if cabin and not why else ""
    search = Button(
        BUTTON + "cabin",
        "Search the cabin",
        not (why or not cabin),
        why or ("" if cabin else "Her cabin has been searched"),
        roll="silver and papers, once",
    )
    buttons = (
        *((search,) if cabin or loot.CABIN in loot.looted(pair.theirs) else ()),
        _cargo_button(pair, why, pack),
        Button(
            BUTTON + "command",
            "Take command",
            not (why or wreck),
            why or wreck,
            (("adrift", f"Yes, and leave {mine} adrift"), ("scuttle", f"Yes, and sink {mine}")),
            roll="she becomes your ship",
            confirm=(
                "Your crew and stores move over."
                if pair.fits == pair.block["crew"]
                else f"Your stores move over, but she has room for only {pair.fits} of your "
                f"{pair.block['crew']} crew. The rest stay behind."
            )
            + _cargo_over(pair, mine)
            + unseen,
        ),
        Button(BUTTON + "cast_off", "Cast off", roll="leave her and sail on"),
        Button(
            BUTTON + "scuttle",
            "Scuttle",
            not why,
            why,
            (("yes", f"Yes, sink {other}"),),
            roll="send her to the bottom",
            confirm=f"{other} sinks with everything still aboard.{unseen}",
        ),
    )
    rows = tuple(
        PanelRow(
            eid,
            _title(changes, eid),
            f"{detail}, hull {block['hp']} of {block['max_hp']}, crew {block['crew']}",
        )
        for eid, block, detail in (
            (pair.other, pair.theirs, "taken" if pair.taken else "not taken"),
            (pair.mine, pair.block, "your ship"),
        )
    )
    return Panel("Prize" if pair.taken else "Lashed together", rows, buttons, docked=True)


def settle(
    changes: Changes,
    state: JSON,
    actor: str,
    pcs: list[str],
    way: object,
    old: object,
    types: Mapping[str, ShipType],
    spirits: Spirits | None,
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
    who = changes.name(actor)
    for ship in (pair.mine, pair.other):
        _set(changes, ship, boarded=None)
    changes.tick(ROUND)
    if way == "command":
        take(changes, pair, pcs, actor, spirits)
        if old == "scuttle":
            sink(changes, pair.mine)
        else:
            changes.notes.append(f"{mine} is left adrift.")
        _go(changes, state, pair.other, pair.mine)
        return f"{who} takes command of {other}"
    if way == "scuttle":
        sink(changes, pair.other)
    _go(changes, state, pair.mine, pair.other)
    return f"{who} scuttles {other}" if way == "scuttle" else f"{mine} casts off from {other}"


def take(
    changes: Changes, pair: Lashed, pcs: list[str], captain: str, spirits: Spirits | None
) -> None:
    """The party's crew mans the prize, and the prize's crew is put aboard the old ship."""
    mine, theirs = pair.block, pair.theirs
    crew, behind = pair.fits, mine["crew"] - pair.fits
    blocks = [dict(changes[ship]["ship"]) for ship in (pair.mine, pair.other)]
    crews = [{key: block.pop(key) for key in _CREWS if key in block} for block in blocks]
    stores = {store: mine[store] for store in STORES if store in mine}
    old, new = blocks
    crew_left = min(theirs["crew"] + behind, mine["crew_max"])
    rest, cargo, moved = hold.move(mine, theirs)
    left = {**old, **crews[1], **dict.fromkeys(stores, 0), **rest, "crew": crew_left}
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
    if behind:
        changes.notes.append(f"She has no room for {behind} of them, who stay behind.")
    if boats := theirs["crew"] + behind - crew_left:
        changes.notes.append(f"{boats} don't fit on {changes.name(pair.mine)} and take to boats.")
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
