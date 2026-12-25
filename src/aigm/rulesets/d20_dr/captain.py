"""The buttons of a sea fight (D-295): each is the ship's whole round.

A button names what the captain wants (``WAYS``) and, for most, the enemy ship. The steering
and the crew's orders that suit it are worked out only when the party's ship acts, since the
enemy may have moved first that round. A typed turn still gives its own moves and orders.
Outside a fight the ships lying alongside can be attacked, or boarded once they have given up.
"""

from __future__ import annotations

import copy
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from aigm.core import hexes
from aigm.core.hexes import Hex
from aigm.core.state import IN_SIGHT_OF, SIGHTED
from aigm.dice import Dice
from aigm.ruleset import JSON, Action, Bar, Button, IntentError, Panel, PanelRow
from aigm.rulesets.d20_dr import fight, pursuit, seafight, ships, voyage, yard
from aigm.rulesets.d20_dr.guns import BROADSIDES
from aigm.rulesets.d20_dr.sheet import Changes

if TYPE_CHECKING:
    from aigm.rulesets.d20_dr.pack import RulesPack
    from aigm.rulesets.d20_dr.seafight import Sail

BUTTON = "sea:"
AWAY = BUTTON + "away"
WAYS = ("broadside", "close", "board", "ram", "repair", "away", "wait")


@dataclass(frozen=True)
class End:
    """Where a round's steering brings the ship."""

    moves: list[str]
    at: Hex
    facing: int


def _ends(sail: Sail, faster: int = 0, stay: bool = False) -> list[End]:
    """Everywhere the party's ship can be after its move. With ``stay``, where it lies too: a
    ship that rams or boards need not move first."""
    party = sail.fight["party_ship"]
    spot, board, taken = sail.spot(party), sail.board(), sail.taken(party)
    at, facing = seafight.hex_of(spot), int(spot.get("facing", 0))
    here = End([], at, facing)
    if sail.derelict(party):
        return [here]
    speed, turns = sail.speed_now(party)
    ends = [here] if stay else []
    for moves in seafight.plans(speed + faster if speed else 0, turns):
        if (end := seafight.walk(board, taken, at, facing, moves)) is not None:
            ends.append(End(moves, *end))
    return ends or [End(["starboard"], at, hexes.turn(facing, 1))]  # penned in: it wears round


def _reach(sail: Sail, way: str) -> list[End]:
    """Where the ship can ram or board from this round. A ram leaves no hands to weigh anchor."""
    ends = _ends(sail, stay=True)
    held = way == "ram" and sail.spot(sail.fight["party_ship"]).get("anchored")
    return ends[:1] if held else ends


def _way_out(sail: Sail) -> list[str] | None:
    """The moves that take the party's ship off the board this round, if any do."""
    party = sail.fight["party_ship"]
    spot, board, taken = sail.spot(party), sail.board(), sail.taken(party)
    for moves in sorted(seafight.plans(*sail.speed_now(party)), key=len):
        at, facing = seafight.hex_of(spot), int(spot.get("facing", 0))
        for step in moves:
            if step != "ahead":
                facing = hexes.turn(facing, 1 if step == "starboard" else -1)
                continue
            at = hexes.neighbour(at, facing)
            if not board.inside(at):
                return moves
            if not board.is_open(at) or at in taken:
                break
    return None


def _to_edge(sail: Sail) -> dict[Hex, int]:
    """How many hexes each open hex is from the edge of the board, by water."""
    board = sail.board()
    edge = [
        at
        for at in board.hexes()
        if board.is_open(at)
        and any(not board.inside(hexes.neighbour(at, side)) for side in range(6))
    ]
    far = dict.fromkeys(edge, 1)
    for at in edge:  # it grows as it goes
        for side in range(6):
            near = hexes.neighbour(at, side)
            if near not in far and board.is_open(near):
                far[near] = far[at] + 1
                edge.append(near)
    return far


def _fires(sail: Sail, end: End, foe: str | None) -> list[str]:
    """The guns that can be fired at ``foe`` from there."""
    party = sail.fight["party_ship"]
    if foe is None or sail.derelict(party):
        return []
    block, aim = sail.block(party), seafight.hex_of(sail.spot(foe))
    if hexes.distance(end.at, aim) > sail.range():
        return []
    return [
        order
        for order in seafight.FIRE
        if order in block
        and order not in block["misfired"]
        and not sail.silent(party, order)
        and (order != BROADSIDES or seafight.in_arc(end.at, end.facing, aim))
    ]


def _steer(sail: Sail, way: str, foe: str | None) -> End:
    """The end of the round that suits ``way`` best."""
    party = sail.fight["party_ship"]
    if way == "away":
        if out := _way_out(sail):
            return End(out, (0, 0), 0)
        far = _to_edge(sail)

        def left(end: End) -> tuple[int, int]:
            """The way still to go, and then whether the bow points along it."""
            now = far.get(end.at, 99)
            return now, int(far.get(hexes.neighbour(end.at, end.facing), 99) >= now)

        return min(_ends(sail), key=left)
    if foe is None:
        return _ends(sail)[0]
    aim = seafight.hex_of(sail.spot(foe))

    def off(end: End) -> int:
        return hexes.distance(end.at, aim)

    if way in ("board", "ram"):
        beside = [end for end in _reach(sail, way) if off(end) <= 1]
        if beside:  # a ram strikes harder for each hex sailed; a boarding party just gets there
            return (max if way == "ram" else min)(beside, key=lambda e: e.moves.count("ahead"))
    if way == "repair":
        return max(_ends(sail), key=off)
    if way == "broadside":
        return min(_ends(sail), key=lambda e: seafight.score(sail, party, e.at, e.facing, aim))
    return min(_ends(sail), key=lambda e: (off(e), BROADSIDES not in _fires(sail, e, foe)))


def orders(sail: Sail, params: JSON, crew: Sequence[str]) -> JSON:
    """``params`` of a ship's turn with the moves and orders that its ``way`` calls for."""
    way, foe = params.get("way"), params.get("target")
    if way is None:
        return params
    if way not in WAYS:
        raise IntentError(f"way is one of {', '.join(WAYS)}")
    party = sail.fight["party_ship"]
    if way == "wait" or sail.derelict(party):
        return {**params, "moves": [], "orders": []}
    wanted = [f for f in sail.fight["foes"] if sail.afloat(f) and (f == foe or sail.able(f))]
    foe = foe if foe in wanted else next(iter(_nearest(sail, wanted)), None)
    end = _steer(sail, way, foe)
    given = ["weigh_anchor"] if sail.spot(party).get("anchored") else []
    near = foe is not None and hexes.distance(end.at, seafight.hex_of(sail.spot(foe))) <= 1
    if way in ("board", "ram") and near:
        given = [] if way == "ram" else given
        return {**params, "moves": end.moves, "orders": [*_orders(given, crew), _at(way, foe)]}
    if way == "repair" and not _sound(sail):
        given.append("repair")
    guns = [] if way == "away" else _fires(sail, end, foe)
    leaving = way == "away" and _way_out(sail) is not None
    if way in ("away", "close", "board", "ram") and not guns and not given and not leaving:
        if sail.speed_now(party)[0]:  # nothing to fire: every hand makes sail
            given.append("full_sail")
            end = _further(sail, way, foe, end)
    extra = seafight.extra_orders(sail.sea, sail.block(party))
    rows = _orders(given, crew)
    hands = list(crew[len(rows) :])
    for i, gun in enumerate(guns[: seafight.LEAST_ORDERS - len(given)]):
        for _ in range(sail.attacks(party, gun) * (1 if i else 1 + extra)):
            rows.append({**_at(gun, foe), **({"by": hands.pop(0)} if hands else {})})
    return {**params, "moves": end.moves, "orders": rows}


def _further(sail: Sail, way: str, foe: str | None, end: End) -> End:
    """The same, with the extra hex that more sail may give. Failing that, the ship stops one
    hex short of it."""
    ends = _ends(sail, faster=1)
    if way == "away":
        far = _to_edge(sail)
        return min(ends, key=lambda e: far.get(e.at, 99))
    if foe is None:
        return end
    aim = seafight.hex_of(sail.spot(foe))
    return min(ends, key=lambda e: hexes.distance(e.at, aim))


def _orders(names: Sequence[str], crew: Sequence[str]) -> list[JSON]:
    return [
        {"order": name, **({"by": crew[i]} if i < len(crew) else {})}
        for i, name in enumerate(names)
    ]


def _at(order: str, foe: str | None) -> JSON:
    return {"order": order, "target": foe}


def _nearest(sail: Sail, foes: Sequence[str]) -> list[str]:
    home = seafight.hex_of(sail.spot(sail.fight["party_ship"]))
    return sorted(foes, key=lambda f: hexes.distance(home, seafight.hex_of(sail.spot(f))))


def _sound(sail: Sail) -> bool:
    """Whether there is nothing a crew at sea can mend."""
    block = sail.block(sail.fight["party_ship"])
    return not block["misfired"] and block["hp"] >= block["max_hp"] // 2


# --- the panels ---------------------------------------------------------------------------


def _title(sail: Sail, sid: str) -> str:
    return sail.changes.name(sid)


def _hull(
    pack: RulesPack, sid: str, name: str, block: JSON, state: str, sails: bool, detail: str = ""
) -> PanelRow:
    look = ships.look(pack.ships[block["type"]]) + ("" if sails else "-down")
    bar = Bar("hull", block["hp"], block["max_hp"])
    return PanelRow(sid, name, detail, bar=bar, state=state, look=look)


def _state(sail: Sail, sid: str) -> str:
    """What keeps a ship from sailing on, in a word, or empty."""
    if sail.derelict(sid):
        return "derelict"
    if sid != sail.fight["party_ship"] and sail.block(sid).get("broken"):
        return "surrendered"
    return "at anchor" if sail.spot(sid).get("anchored") else ""


def _how_far(sail: Sail, foe: str) -> str:
    """How far off an enemy lies, on which side, and whether the broadside bears on her."""
    ours, theirs = sail.spot(sail.fight["party_ship"]), sail.spot(foe)
    at, facing = seafight.hex_of(ours), int(ours.get("facing", 0))
    aim = seafight.hex_of(theirs)
    off = (hexes.bearing(at, aim) - facing * 60) % 360
    far, side = hexes.distance(at, aim), seafight.side_of(off).removeprefix("to ")
    words = [f"{far} {'hex' if far == 1 else 'hexes'} {side}"]
    if BROADSIDES in _fires(sail, End([], at, facing), foe):
        words.append("guns bear")
    return " · ".join(words)


def _chance(sail: Sail, way: str, foe: str, actor: str) -> str:
    """The chance that the first volley of the round hits, as things stand now."""
    fires = _fires(sail, _steer(sail, way, foe), foe)
    if not fires:
        return "no shot yet"
    bonus, dr = sail.numbers(sail.fight["party_ship"], fires[0], actor, foe)
    return f"{fight.odds(bonus, dr)}% to hit"


def _aimed(
    way: str,
    label: str,
    foes: Sequence[str],
    sail: Sail,
    why: str = "",
    say: Callable[[str], str] = lambda foe: "",
) -> Button:
    """A button aimed at one of ``foes``: ``say`` is what it says of each."""
    words = tuple(map(say, foes)) if not why else ()
    return Button(
        BUTTON + way,
        label,
        not why,
        why,
        tuple((foe, _title(sail, foe)) for foe in foes),
        roll=words[0] if len(words) == 1 else "",
        option_rolls=words,
        group="attack",
        icon=way,
    )


def _no_guns(sail: Sail) -> str:
    """Why the party's ship can fire nothing at all, or empty."""
    party = sail.fight["party_ship"]
    block = sail.block(party)
    has = [order for order in seafight.FIRE if order in block]
    fit = [order for order in has if order not in block["misfired"]]
    if not has:
        return "No guns aboard"
    if not fit:
        return "The guns misfired: repair them first"
    return "" if any(not sail.silent(party, order) for order in fit) else "No crew for the cannons"


def _buttons(sail: Sail, actor: str) -> tuple[Button, ...]:
    party = sail.fight["party_ship"]
    foes = _nearest(sail, [f for f in sail.fight["foes"] if sail.able(f)])
    near = _nearest(sail, [f for f in sail.fight["foes"] if sail.afloat(f)])
    prey = [f for f in near if "monster" not in sail.traits(f)]

    def within(way: str, names: Sequence[str]) -> list[str]:
        ends = _reach(sail, way)
        spots = {f: seafight.hex_of(sail.spot(f)) for f in names}
        return [f for f in names if any(hexes.distance(e.at, spots[f]) <= 1 for e in ends)]

    def beside(way: str, label: str, names: Sequence[str]) -> Button:
        reach = within(way, names)
        return _aimed(way, label, reach or names, sail, "" if reach else "Too far this round")

    def shot(way: str) -> Callable[[str], str]:
        return lambda foe: _chance(sail, way, foe, actor)

    block = sail.block(party)
    out = [_aimed("broadside", "Broadside", foes, sail, _no_guns(sail), shot("broadside"))]
    out.append(_aimed("close", "Close in", foes, sail, say=shot("close")))
    if prey:
        out.append(beside("board", "Board", prey))
    if "ram" in block:
        out.append(beside("ram", "Ram", foes))
    sound = _sound(sail)
    mend = "The hull is as sound as it gets at sea" if sound else ""
    out.append(
        Button(
            BUTTON + "repair",
            "Repair",
            not sound,
            mend,
            roll="the guns" if block["misfired"] else "",
            icon="repair",
        )
    )
    clear = "clear this round" if _way_out(sail) else ""
    out.append(Button(AWAY, "Break away", roll=clear, icon="away"))
    return tuple(out)


def panel(pack: RulesPack, state: JSON, actor: str, aboard: Sequence[str]) -> Panel | None:
    """The panel of a sea fight for ``actor``, one of the party ``aboard`` who can act; with
    none of them, or on a wreck, the round can only go by."""
    sea, fight_now = pack.sea, state.get("fight") or {}
    if sea is None or not fight_now.get("sea"):
        return None
    changes = Changes(state)
    sail = seafight.Sail(pack, sea, changes, copy.deepcopy(fight_now), Dice(0))
    party = fight_now["party_ship"]
    block = sail.block(party)
    there = _nearest(sail, [f for f in fight_now["foes"] if sail.afloat(f)])
    rows = []
    for sid in (party, *there):
        state_now, far = _state(sail, sid), _how_far(sail, sid) if sid != party else ""
        name = _title(sail, sid)
        rows.append(_hull(pack, sid, name, sail.block(sid), state_now, not state_now, far))
    if sail.derelict(party) or not aboard:
        buttons: tuple[Button, ...] = (Button(BUTTON + "wait", "Wait", icon="rest"),)
    else:
        buttons = _buttons(sail, actor if actor in aboard else aboard[0])
    worse = voyage.worse(sea, block, changes.clock)
    return Panel(
        f"Sea fight · round {fight_now.get('round', 1)}",
        tuple(rows),
        buttons,
        docked=True,
        note=f"Fights worse: {worse}" if worse else "",
    )


def alongside(pack: RulesPack, state: JSON, actor: str) -> Panel | None:
    """The ships beside the party's at sea, to attack, or to board once they have given up."""
    changes = Changes(state)
    mine = ships.ship_place(state, (state.get("scene") or {}).get("location"))
    if pack.sea is None or mine is None or changes[actor].get("own_ship") != mine:
        return None
    ours = ships.block(changes[mine], pack.ships)
    if ours is None or ours.get("sunk") or ours.get("boarded") or yard.in_port(changes, mine):
        return None
    beside = {}
    for eid in changes.ids():
        place = changes[eid]
        if place.get(IN_SIGHT_OF) != mine or place.get(SIGHTED):
            continue
        block = ships.block(place, pack.ships)
        if block is not None and not block.get("sunk") and not block.get("boarded"):
            beside[eid] = block
    if not beside:
        return None
    beaten = [eid for eid, block in beside.items() if given_up(block)]
    names = {eid: changes.name(eid) for eid in beside}
    state_of = {e: "surrendered" if beside[e].get("broken") else "derelict" for e in beaten}
    hunting = pursuit.hunters(pack, changes, mine)
    state_of |= dict.fromkeys(hunting, "hunts you")
    rows = [_hull(pack, mine, changes.name(mine), ours, "", ours["hp"] > 0)]
    for e, block in beside.items():
        rows.append(_hull(pack, e, names[e], block, state_of.get(e, ""), e not in beaten))
    fresh = [eid for eid in beside if eid not in beaten]
    out = []
    for way, label, eids in (("attack", "Attack", fresh), ("board", "Board", beaten)):
        if len(beside) == 1 and eids:  # the heading names her already
            out.append(Button(f"{BUTTON}{way}:{eids[0]}", label))
        elif eids:
            out.append(Button(BUTTON + way, label, options=tuple((e, names[e]) for e in eids)))
    if hunting and ours["hp"] > 0 and not ours.get("broken"):
        odds = pursuit.chance(pack, changes, mine)
        out.append(Button(AWAY, "Break away", roll=f"{odds}% to escape"))
    one = next(iter(names.values()))
    heading = f"{one} alongside" if len(beside) == 1 else f"{len(beside)} ships alongside"
    return Panel(heading, tuple(rows), tuple(out), docked=True)


def given_up(block: JSON) -> bool:
    """Whether a ship has struck its colours or lies wrecked: boarded, not fought."""
    return bool(block.get("broken")) or block["hp"] <= 0


def press(actor: str, button: str, option: str | None) -> Action:
    way, _, named = button.removeprefix(BUTTON).partition(":")
    option = option or named
    params: JSON = {"way": "broadside" if way == "attack" else way}
    return Action("ship_turn", actor, {**params, **({"target": option} if option else {})})
