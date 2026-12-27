"""A prize the party brings to port with some of its own crew, and her sale (D-293, #1018).

The block of the party's ship keeps ``brings``, the place ID of the ship that sails with it;
that ship's ``crew`` are the hands lent to her. She keeps out of fights and has no spot on the
chart of her own: she is where the party's ship is.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING

from aigm.core.delta import SCENE_TARGET
from aigm.core.names import entity_title
from aigm.core.state import IN_SIGHT_OF, SIGHTED
from aigm.ruleset import JSON, IntentError, StateDelta
from aigm.rulesets.d20_dr import captives, hold, others, ships, trade
from aigm.rulesets.d20_dr.freight import FREIGHT
from aigm.rulesets.d20_dr.purse import UNSHARED, Purse
from aigm.rulesets.d20_dr.sea import Sea
from aigm.rulesets.d20_dr.ships import ShipType

if TYPE_CHECKING:
    from aigm.rulesets.d20_dr.sheet import Changes

BRINGS = "brings"
CREWS = (
    *("specialists", "shanties", "songs", "boons", "luck", "morale"),
    *("prize_at", "shared_at", "spirits", UNSHARED, FREIGHT, *captives.KEYS, BRINGS),
)
"""What a ship's block says of its crew, which goes with them to another ship."""
_WHERE = ("at", "inside")

Prize = tuple[str, JSON]
"""A ship's place ID and her whole block."""


def brought(changes: Changes, block: JSON, types: Mapping[str, ShipType]) -> Prize | None:
    """The ship that sails with the one whose ``block`` this is, if any."""
    eid = block.get(BRINGS)
    theirs = ships.block(changes[eid], types) if eid in changes else None
    return None if theirs is None or theirs.get("sunk") else (eid, theirs)


def away(prize: Prize | None) -> int:
    """How many of the crew are aboard the prize."""
    return prize[1]["crew"] if prize else 0


def everyone(changes: Changes, block: JSON, types: Mapping[str, ShipType]) -> JSON:
    """The block with the hands on the prize among its crew: they eat and share like the rest."""
    return {**block, "crew": block["crew"] + away(brought(changes, block, types))}


def homeless(block: JSON, prize: Prize | None) -> int:
    """How many of the hands on the prize find no room when they come back aboard."""
    return max(0, away(prize) - (block["crew_max"] - block["crew"]))


def strong(block: JSON, prize: Prize | None) -> int:
    """How many crew the party has once the hands on the prize are back aboard."""
    return block["crew"] + away(prize) - homeless(block, prize)


def split(crew: int, block: JSON, theirs: JSON) -> int:
    """How many of ``crew`` stay on the ship of ``block`` to bring it in, when the party takes
    ``theirs``: as many as it needs, and whoever has no room aboard the other."""
    return max(hands(block), crew - theirs["crew_max"])


def hands(theirs: JSON) -> int:
    """How many of the party's crew it takes to sail her in: half of what her type needs at
    least, as she doesn't fight and only has to follow (D-297)."""
    return max(1, (theirs["crew_min"] + 1) // 2)


def why_not(types: Mapping[str, ShipType], crew: int, theirs: JSON) -> str:
    """Why the party can't bring her in with ``crew`` hands in all, or empty."""
    if theirs["hp"] <= 0:
        return "She is a derelict and can't sail"
    if not hull(types, theirs):
        return "Nobody has a price for her"
    if crew < (need := hands(theirs)):
        return f"Needs {need} crew, you have {crew}"
    return f"Takes all {crew} of your crew; one must stay" if crew == need else ""


def man(changes: Changes, mine: str, other: str, types: Mapping[str, ShipType]) -> None:
    """Hands from the party's ship sail ``other`` in; one brought in before is left adrift."""
    part(changes, mine, types)
    block, theirs = _block(changes, mine, types), _block(changes, other, types)
    need, boats = hands(theirs), theirs["crew"]
    follow(changes, mine, other, need)
    _set(changes, mine, crew=block["crew"] - need)
    if boats:
        changes.notes.append(f"The {boats} of her own crew still aboard take to the boats.")


def follow(changes: Changes, mine: str, other: str, crew: int) -> None:
    _set(changes, other, crew=crew, broken=False, boarded=None)
    _set(changes, mine, **{BRINGS: other})
    others.forget(changes, other, IN_SIGHT_OF, SIGHTED, *_WHERE)
    changes.notes.append(
        f"{crew} of the party's crew sail {changes.name(other)} beside "
        f"{changes.name(mine)}, bound for a port to sell her in."
    )


def part(changes: Changes, mine: str, types: Mapping[str, ShipType], sold: bool = False) -> int:
    """The prize no longer sails with the party's ship, and her hands come back aboard.
    Returns how many."""
    block = _block(changes, mine, types)
    prize = brought(changes, block, types)
    if prize is None:
        return 0
    eid, theirs = prize
    lost = homeless(block, prize)
    back = theirs["crew"] - lost
    _set(changes, mine, **{BRINGS: None, "crew": block["crew"] + back})
    _set(changes, eid, crew=0)
    _moor(changes, mine, eid)
    if not sold:
        changes.notes.append(f"{changes.name(eid)} is left adrift, and {back} hands come back.")
    if lost:
        changes.notes.append(f"{lost} of the crew find no room aboard and leave for good.")
    return back


def _moor(changes: Changes, mine: str, other: str) -> None:
    """She lies where the party's ship does."""
    for key in _WHERE:
        if key in changes[mine]:
            changes.set(other, key, changes[mine][key])


def rescue(
    changes: Changes, state: JSON, mine: str, pcs: Sequence[str], types: Mapping[str, ShipType]
) -> None:
    """The party's own ship has sunk: its people go on aboard the prize that sails with it."""
    block = _block(changes, mine, types)
    prize = brought(changes, block, types)
    if prize is None or not block.get("sunk"):
        return
    eid, theirs = prize
    crew = {key: block[key] for key in CREWS if key in block and key != BRINGS}
    captives.carry_over(crew, theirs, changes.notes)
    aboard = min(theirs["crew_max"], theirs["crew"] + block["crew"])
    _moor(changes, mine, eid)
    _set(changes, mine, **{BRINGS: None, "crew": 0})
    _set(changes, eid, **{**crew, "crew": aboard})
    for pc in pcs:
        if pc in changes and changes[pc].get("own_ship") == mine:
            changes.set(pc, "own_ship", eid)
    if ships.ship_place(state, (state.get("scene") or {}).get("location")) == mine:
        changes.deltas.append(StateDelta("set", SCENE_TARGET, "location", eid))
    changes.notes.append(
        f"{changes.name(eid)} picks up the boats. She is the party's ship now, with {aboard} crew."
    )


# --- what she is worth ---


STATES = ((2, "lightly damaged", 100), (1, "damaged", 50), (0, "badly damaged", 25))
"""Above how many thirds of her hull a ship is in which state, and what percent of her type's
price she then brings."""
SELLS = "sells"
"""On a mended ship's block: the most she sells for, see :func:`mended`."""


def shape(theirs: JSON) -> tuple[str, int]:
    """The state a ship is in, in words, and the percent of her price that it leaves."""
    if theirs["hp"] >= theirs["max_hp"]:
        return "in good shape", 100
    hp, thirds = 3 * theirs["hp"], theirs["max_hp"]
    return next(((w, part) for n, w, part in STATES if hp > n * thirds), ("a wreck", 0))


def hull(types: Mapping[str, ShipType], theirs: JSON) -> int:
    """What she sells for without her cargo: her type's price, less when she is damaged."""
    silver = types[theirs["type"]].price * shape(theirs)[1] // 100
    most = theirs.get(SELLS)
    return silver if most is None else min(silver, most)


def mended(
    changes: Changes, ship: str, types: Mapping[str, ShipType], before: JSON, cost: int
) -> None:
    """Work on her hull never earns silver: it raises what she sells for by no more than it
    cost, also when one hull point lifts her into a better state."""
    now = {**_block(changes, ship, types), SELLS: None}
    most = hull(types, before) + cost
    if most < hull(types, now) or before.get(SELLS) is not None:
        _set(changes, ship, **{SELLS: most if most < hull(types, now) else None})


def cargo(sea: Sea, block: JSON, theirs: JSON) -> tuple[int, int]:
    """The slots aboard her that have a price, and what they sell for. ``block`` is the
    party's own ship, whose specialists do the selling."""
    priced = {w: n for w, n in hold.goods(theirs).items() if trade.price(sea, block, w)}
    return sum(priced.values()), sum(trade.worth(sea, block, w, n) for w, n in priced.items())


def worth(sea: Sea, types: Mapping[str, ShipType], block: JSON, theirs: JSON) -> int:
    return hull(types, theirs) + cargo(sea, block, theirs)[1]


def facts(
    changes: Changes, sea: Sea, types: Mapping[str, ShipType], block: JSON
) -> list[tuple[str, str]]:
    """The line on the list of the party's own ship, or none without a prize."""
    prize = brought(changes, block, types)
    if prize is None:
        return []
    eid, theirs = prize
    silver = f"{worth(sea, types, block, theirs):,} silver"
    return [("Prize", f"{title(changes, eid)} · {shape(theirs)[0]} · {silver}")]


def sell(
    sea: Sea, changes: Changes, mine: str, types: Mapping[str, ShipType], purse: Purse
) -> tuple[str, int, int, int]:
    """Sell her with all aboard her: her ID, the silver, and how many of the hands come back
    and how many find no room and leave."""
    block = _block(changes, mine, types)
    prize = brought(changes, block, types)
    if prize is None:
        raise IntentError(f"{changes.name(mine)} brings no prize to sell")
    eid, theirs = prize
    silver, lost = worth(sea, types, block, theirs), homeless(block, prize)
    back = part(changes, mine, types, sold=True)
    for what, slots in hold.goods(theirs).items():
        trade.traded(sea, changes, what, slots)
    _set(changes, eid, **hold.filled({}))
    purse.earn(silver)
    changes.notes.append(
        f"{changes.name(eid)} is sold for {silver:,} silver, with what was aboard. The buyer has "
        f"paid in full, and {back} hands are back aboard {changes.name(mine)}."
    )
    return eid, silver, back, lost


def title(changes: Changes, eid: str) -> str:
    return entity_title(changes[eid]) or eid


def _block(changes: Changes, ship: str, types: Mapping[str, ShipType]) -> JSON:
    block = ships.block(changes[ship], types)
    if block is None:
        raise IntentError(f"{ship} is no ship the rules know")
    return block


def _set(changes: Changes, ship: str, **values: object) -> None:
    changes.set(ship, "ship", {**dict(changes[ship].get("ship") or {}), **values})
