"""The shape and rules of a fight in the d20 ruleset (D-035): who is in it, the cards and the end.

The fight is a dict the engine only stores (``GameState.fight``)::

    {"round": 1, "pcs": [ids], "fighters": [ids], "cards": {id: number}, "joining": [ids],
     "out": {id: "fled" | "surrendered"}, "prisoners": [ids], "distance": {id: meters},
     "prone": [ids], "acted": [ids], "reacted": [pc ids], "waited": [ids], "upkept": round,
     "log": [lines], "turn": {"pc": id, "moved": meters, "action": bool, "dash": bool,
     "free": [kinds]} | None, "ferocity": {id: cards}, "more": {id: [numbers]}}

Every player character present and every foe has a card, and a round is everyone taking one
turn in card order (D-043, D-044). ``acted`` are those who have had their turn this round,
player characters and foes; ``reacted`` the characters who spent their turn on a parry,
dodge or help (D-041). ``log`` is the round so far, one line per result (D-043). All of
them start empty each round.

``turn`` is what the player character whose turn it is has used so far (D-056): a turn holds
one movement and one action in any order, the movement split around the action if need be,
and the free actions once each. It is ``None`` between turns.

``distance`` is how far each foe stands from the party, in meters; a foe not listed is in
melee (0). Melee is distance 0 (D-035: code keeps distances, there is no map).

Each round code draws numbered cards without repeats; a lower number acts first. Player
characters always get their own card. A group of common foes (``groups``: the same group
key) shares one card and acts on it together (D-046); other NPCs share one only once the
ten cards are used up. Someone who joins mid-round waits in ``joining`` and gets a card
from the next round. A hidden foe (``late``: id to round) waits in ``joining`` until its
round, then strikes by surprise with the lowest card free (D-208). ``out`` and
``prisoners`` are written by code only (D-036): a fighter who fled or surrendered, and one
who is bound and no longer fights.

A monster with Ferocity above 1 (``ferocity``) draws that many cards a round and takes a turn
on each (D-062); so does a lone player character with an ability for it (D-108).
``cards`` holds its next card still to use and ``more`` its later ones, in
rising order. Acting or defending uses the card in ``cards`` (``use_card``); a monster joins
``acted`` or ``reacted`` only once its last card is used.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator

from aigm.core.acts import DEAD, DOWN, PRONE, Look
from aigm.core.board import (
    Board,
    Square,
    Walk,
    Ways,
    apart,
    beside,
    can_stand,
    free_start,
    open_doors,
    path,
    reach,
    square_name,
    steps,
    walks,
)
from aigm.core.sight import CLEAR, Sight, look
from aigm.dice import Dice
from aigm.ruleset import JSON

CARDS = 10
KNOCKED_OUT = "knocked_out"
"""Set on someone a brawl took to 0 HP: out cold, not dying (issue #226)."""
BEASTS = ("animal", "monster")
"""Creatures that never brawl: their blows neither start nor change a brawl (issue #226)."""


def brawler(char: JSON) -> bool:
    """Whether this character's blows follow the brawl rules."""
    return char.get("creature") not in BEASTS


OUT_WORDS = ("fled", "surrendered")


def reconcile(fight: JSON, present: list[str]) -> JSON:
    """The fight without anyone who is no longer in the scene (they left or were left behind)."""

    def keep(ids: list[str]) -> list[str]:
        return [eid for eid in ids if eid in present]

    fighters = keep(fight["fighters"])
    return {
        **fight,
        "fighters": fighters,
        "joining": keep(fight.get("joining", [])),
        "cards": {eid: n for eid, n in fight["cards"].items() if eid in fighters},
        **(
            {"more": {eid: ns for eid, ns in fight["more"].items() if eid in fighters}}
            if "more" in fight
            else {}
        ),
        **(
            {
                "grapples": {
                    a: b for a, b in fight["grapples"].items() if a in fighters and b in fighters
                }
            }
            if "grapples" in fight
            else {}
        ),
    }


def distance(fight: JSON, eid: str, other: str | None = None) -> int:
    """Meters between ``eid`` and ``other``; 0 is melee. Without ``other``: between a foe and
    the party, or on a board between ``eid`` and the nearest creature of the other side."""
    spot = at(fight, eid)
    if spot is not None:
        refs = [at(fight, other)] if other is not None else _opposite_squares(fight, eid)
        refs = [r for r in refs if r is not None]
        if refs:
            return _meters(fight, spot, refs)
    if other is None:
        return fight.get("distance", {}).get(eid, 0)
    pcs = fight.get("pcs", [])
    if eid in pcs and other in pcs:
        return 0
    if eid in pcs or other in pcs:
        return distance(fight, other if eid in pcs else eid)
    return abs(distance(fight, eid) - distance(fight, other))


def with_distance(
    fight: JSON,
    eid: str,
    meters: int,
    other: str | None = None,
    walker: str | None = None,
) -> JSON:
    """The fight with ``eid`` standing ``meters`` from the party (or from ``other``).

    On a board (D-120) someone walks instead, as close to that distance as the squares
    allow: ``walker`` (``eid`` by default) moves, measured from ``eid`` when the walker is
    someone else, else from ``other`` or the nearest creature of the other side. Without a
    board, only ``eid``'s distance to the party is kept."""
    walker = walker or eid
    spot = at(fight, walker)
    if spot is not None:
        ref = eid if walker != eid else other
        refs = [at(fight, ref)] if ref is not None else _opposite_squares(fight, walker)
        refs = [r for r in refs if r is not None]
        if refs:
            return _walk(fight, walker, spot, refs, max(0, meters))
    return {**fight, "distance": {**fight.get("distance", {}), eid: max(0, meters)}}


def close_in(fight: JSON, eid: str, goal: int, stride: int, walker: str | None = None) -> JSON:
    """The fight with ``eid`` and the party closer, down to ``goal`` meters if ``stride``
    meters of movement get that far. On a board ``eid`` walks to the nearest of the other
    side, or ``walker`` to ``eid``, by the shortest real way: round a wall, up a ladder."""
    mover = walker or eid
    spot = at(fight, mover)
    refs = [at(fight, eid)] if walker else _opposite_squares(fight, eid)
    refs = [r for r in refs if r is not None]
    if spot is None or not refs:
        return with_distance(fight, eid, max(goal, distance(fight, eid, walker) - stride))
    return _walk(fight, mover, spot, refs, goal, stride)


def strike_from(fight: JSON, eid: str, others: list[str], far: int, stride: int) -> JSON | None:
    """On a board: the fight with ``eid`` on the nearest square, within ``stride`` meters of
    walking, from where something that reaches ``far`` meters gets at one of ``others``.
    ``None`` when there is no such square."""
    for square, _ in _strikes(fight, eid, others, far, stride):
        return _with_at(fight, eid, square)
    return None


def in_walking_reach(fight: JSON, eid: str, others: list[str], far: int, stride: int) -> set[str]:
    """On a board: those of ``others`` that ``eid`` can walk up to and strike (see
    :func:`strike_from`)."""
    return {other for _, other in _strikes(fight, eid, others, far, stride)}


def _strikes(
    fight: JSON, eid: str, others: list[str], far: int, stride: int
) -> Iterator[tuple[Square, str]]:
    """Each square ``eid`` can walk to, nearest first, with whom it can strike from there."""
    board, spot = board_of(fight), at(fight, eid)
    if board is None or spot is None:
        return
    blocked, occupied = taken(fight, eid)
    targets = {o: sq for o in others if (sq := at(fight, o)) is not None}
    squares = max(1, far // square_meters(fight))  # next to each other is always in reach
    for square in reach(board, spot, stride // square_meters(fight), blocked, WAYS):
        if square in occupied:
            continue
        for other, sq in targets.items():
            if (
                _squares(board, square, sq) <= squares
                and look(board, square, sq, WAYS).state != "blocked"
            ):
                yield square, other


# -- The board (D-040, D-120) --------------------------------------------------------------
# A fight on a board keeps ``board``: the board's JSON plus ``size`` (meters a square) and
# ``at`` ({id: [column, row]}, with the floor after them above the ground one). Distances
# then come from the squares.

WAYS = Ways(
    walls=frozenset({"wall", "window"}),
    solid=frozenset({"wall", "half_wall", "tree"}),
    tall={"wall": 4, "door": 4, "window": 4, "tree": 4, "bush": 2, "half_wall": 1},
    thin=frozenset({"window", "tree", "bush"}),
    opens={"door": "open_door"},
)
"""What the names on a board do (D-236). Anyone may step over a half wall or a rail between
two squares: the book lets a short leap go without a roll."""


def board_of(fight: JSON | None) -> Board | None:
    data = (fight or {}).get("board")
    return Board.from_json(data) if isinstance(data, dict) else None


def at(fight: JSON | None, eid: str) -> Square | None:
    spot = ((fight or {}).get("board") or {}).get("at", {}).get(eid)
    return tuple(spot) if spot else None


def square_meters(fight: JSON) -> int:
    return fight["board"].get("size", 2)


def foes_of(fight: JSON, eid: str) -> list[str]:
    """The fighters on the other side from ``eid``, still in the fight."""
    mine = eid in fight.get("pcs", [])
    return [
        f
        for f in fight.get("fighters", [])
        if (f in fight.get("pcs", [])) != mine and not is_out(fight, f)
    ]


def _opposite_squares(fight: JSON, eid: str) -> list[Square | None]:
    return [at(fight, f) for f in foes_of(fight, eid)]


def _squares(board: Board, a: Square, b: Square) -> int:
    """Squares between two squares. Next to each other with a wall or a floor between them
    counts as two: out of reach."""
    near = apart(board, a, b)
    return 2 if near <= 1 and look(board, a, b, WAYS).state == "blocked" else near


def _meters(fight: JSON, spot: Square, refs: list[Square]) -> int:
    if any(fight["board"].get(key) for key in ("heights", "floors", "edges")):
        board = board_of(fight)
        assert board is not None
        near = min(_squares(board, spot, r) for r in refs)
    else:  # a flat board without them needs no reading
        near = min(steps(spot, r) for r in refs)
    return 0 if near <= 1 else near * square_meters(fight)


def _with_at(fight: JSON, eid: str, spot: Square) -> JSON:
    board, was = fight["board"], at(fight, eid)
    if was is not None and board.get("edges"):  # the doors on the way stay open
        before = Board.from_json(board)
        after = open_doors(before, was, spot, taken(fight, eid)[0], WAYS)
        board = board if after is before else {**board, **after.to_json()}
    return {**fight, "board": {**board, "at": {**board.get("at", {}), eid: list(spot)}}}


def standing(fight: JSON) -> dict[str, Square]:
    """Where everyone still in the fight stands on the board."""
    here = {*fight.get("fighters", []), *fight.get("joining", [])}
    return {
        f: tuple(spot)
        for f, spot in fight["board"].get("at", {}).items()
        if f in here and not is_out(fight, f)
    }


def taken(fight: JSON, eid: str) -> tuple[set[Square], set[Square]]:
    """The squares ``eid`` can't pass (its foes'), and the squares it can't stop on (anyone's)."""
    places = standing(fight)
    foes = set(foes_of(fight, eid))
    return {sq for f, sq in places.items() if f in foes}, {
        sq for f, sq in places.items() if f != eid
    }


def _walk(
    fight: JSON,
    eid: str,
    spot: Square,
    refs: list[Square],
    meters: int,
    stride: int | None = None,
) -> JSON:
    board = board_of(fight)
    assert board is not None
    want = max(1, -(-meters // square_meters(fight)))  # in reach of ``meters`` is next to

    def near(sq: Square) -> int:
        return min(_squares(board, sq, r) for r in refs)

    budget = abs(want - near(spot))
    if budget == 0:
        return fight
    blocked, occupied = taken(fight, eid)
    if stride is not None and near(spot) > want:
        budget = stride // square_meters(fight)
        found = reach(board, spot, budget, blocked, WAYS)
        next_to = {sq for r in refs for sq in beside(board, r, WAYS)}
        goals = {sq for sq in next_to if sq not in occupied and near(sq) <= 1}
        way = path(board, spot, goals, blocked, WAYS) if goals else None
        free = [sq for sq in way or () if sq in found and sq not in occupied]
        if free:
            return _with_at(fight, eid, next((sq for sq in free if near(sq) <= want), free[-1]))
    found = reach(board, spot, budget, blocked, WAYS)  # as near as it gets, or away
    best = min(
        (sq for sq in found if sq == spot or sq not in occupied),
        key=lambda sq: (abs(near(sq) - want), found[sq], sq[1], sq[0], sq[2:]),
    )
    return _with_at(fight, eid, best)


def route(before: JSON, after: JSON, eid: str) -> list[Square]:
    """The squares ``eid`` stood on while walking between two versions of the fight: the
    start, the way and the end (the shortest way, as the walk took it)."""
    board, start, end = board_of(before), at(before, eid), at(after, eid)
    if board is None or start is None or end is None:
        return []
    blocked, _ = taken(before, eid)
    return [start, *(path(board, start, {end}, blocked, WAYS) or [])]


def meters_from(fight: JSON, square: Square, other: str) -> int:
    """Meters between a square and where ``other`` stands; 0 is melee."""
    spot = at(fight, other)
    return _meters(fight, square, [spot]) if spot is not None else 0


def walk_to(fight: JSON, eid: str, square: Square, meters: int) -> JSON:
    """The fight with ``eid`` walked to ``square`` with at most ``meters`` of movement;
    ``ValueError`` with the reason when it can't get there."""
    board, spot = board_of(fight), at(fight, eid)
    if board is None or spot is None:
        raise ValueError("there is no board")
    if not can_stand(board, square, WAYS):
        raise ValueError(f"{square_name(square)} is not open ground")
    blocked, occupied = taken(fight, eid)
    if square in occupied:
        raise ValueError(f"someone stands on {square_name(square)}")
    found = reach(board, spot, meters // square_meters(fight), blocked, WAYS)
    if square not in found:
        raise ValueError("it is too far, or the way is blocked")
    return _with_at(fight, eid, square)


def walked(before: JSON, after: JSON, eid: str) -> int:
    """Meters ``eid`` walked on the board between two versions of the fight."""
    board, start, end = board_of(before), at(before, eid), at(after, eid)
    if board is None or start is None or end is None:
        return 0
    blocked, _ = taken(before, eid)
    way = path(board, start, {end}, blocked, WAYS) or []
    return len(way) * square_meters(before)


def place(fight: JSON, ids: list[str]) -> JSON:
    """The fight with each of ``ids`` not yet on the board put on a free start square of its
    side, or the nearest free square to one, in the order given."""
    board = board_of(fight)
    if board is None:
        return fight
    for eid in ids:
        if at(fight, eid) is not None:
            continue
        _, occupied = taken(fight, eid)
        spot = free_start(board, eid not in fight.get("pcs", []), occupied, WAYS)
        if spot is not None:
            fight = _with_at(fight, eid, spot)
    return fight


def on_board(fight: JSON, board: Board, size: int, ids: list[str]) -> JSON:
    """A fight just begun, set on ``board`` with everyone in ``ids`` placed."""
    return place({**fight, "board": {**board.to_json(), "size": size, "at": {}}}, ids)


def sight(fight: JSON | None, eid: str, target: str) -> Sight:
    """How well ``eid`` sees ``target`` on the board, and what is in the way: clear without
    a board."""
    board, a, b = board_of(fight), at(fight, eid), at(fight, target)
    if fight is None or board is None or a is None or b is None:
        return CLEAR
    return look(board, a, b, WAYS, set(standing(fight).values()))


def reachable(fight: JSON, eid: str, meters: int) -> dict[Square, Walk]:
    """The squares ``eid`` can walk to and stop on with ``meters`` of movement, and the way."""
    board, spot = board_of(fight), at(fight, eid)
    if board is None or spot is None:
        return {}
    blocked, occupied = taken(fight, eid)
    found = walks(board, spot, meters // square_meters(fight), blocked, WAYS)
    return {sq: walk for sq, walk in found.items() if sq != spot and sq not in occupied}


def seen(fight: JSON) -> JSON:
    """A board fight without the foes still hiding, whom the party hasn't noticed (D-208)."""
    late = fight.get("late", {})
    places = {e: sq for e, sq in fight["board"]["at"].items() if e not in late}
    return {**fight, "board": {**fight["board"], "at": places}}


def lying(fight: JSON, eid: str, char: JSON) -> str | None:
    """How someone lies on the ground, or ``None`` when they are on their feet."""
    if char.get("dead"):
        return DEAD
    if char.get("asleep") or (char.get("hp") == 0 and char.get("rallied") is not True):
        return DOWN
    return PRONE if is_prone(fight, eid) else None


def look_at(fight: JSON | None, char: Callable[[str], JSON]) -> Look | None:
    """The fight as it stands, for writing down what happens in it (D-254)."""
    board = board_of(fight)
    if fight is None or board is None:
        return None
    places = standing(seen(fight))
    chars = {eid: char(eid) for eid in places}
    return Look(
        board,
        places,
        fight.get("pcs", []),
        [eid for eid in places if eid in fight.get("fighters", [])],
        {eid: c["hp"] for eid, c in chars.items() if type(c.get("hp")) is int},
        {eid: how for eid, c in chars.items() if (how := lying(fight, eid, c))},
    )


def tag_at(fight: JSON | None, eid: str | None) -> str | None:
    """What the ground ``eid`` stands on counts as, if the fight has a board."""
    board = board_of(fight)
    spot = at(fight, eid) if eid is not None else None
    return board.kind(board.tag(spot)) if board is not None and spot is not None else None


def is_prone(fight: JSON | None, eid: str) -> bool:
    return eid in (fight or {}).get("prone", [])


def with_prone(fight: JSON, eid: str, prone: bool) -> JSON:
    """The fight with ``eid`` knocked down (or back on their feet)."""
    others = [e for e in fight.get("prone", []) if e != eid]
    return {**fight, "prone": [*others, eid] if prone else others}


def is_out(fight: JSON | None, eid: str) -> bool:
    """Whether a character has fled, surrendered or is bound: no target, and no attacker."""
    return eid in (fight or {}).get("out", {}) or eid in (fight or {}).get("prisoners", [])


def can_fight(fight: JSON | None, eid: str, char: JSON) -> bool:
    """Whether a character still takes part: up (or rallied at 0 HP), and neither dead, out
    nor a prisoner."""
    up = char.get("hp", 0) > 0 or char.get("rallied") is True
    awake = not char.get("asleep")  # issue #363
    bound = bool(char.get("prisoner_of"))  # kept after the fight (issue #370)
    return up and awake and not char.get("dead") and not bound and not is_out(fight, eid)


def state_word(fight: JSON | None, eid: str, char: JSON) -> str:
    """One fixed word for how a character stands, the only ones the narrator hears."""
    if eid in (fight or {}).get("prisoners", []) or char.get("prisoner_of"):
        return "a prisoner"
    out = (fight or {}).get("out", {}).get(eid)
    if out:
        return out
    hp = char["hp"]
    if char.get("dead"):
        return "dead"
    if hp == 0 and char.get(KNOCKED_OUT):
        return "knocked out"
    if hp == 0 and char.get("death") is not None:
        return "at 0 HP and making death rolls"
    return "at 0 HP" if hp == 0 else "wounded" if hp < char.get("max_hp", hp) else "unhurt"


def join(
    fight: JSON | None,
    ids: list[str],
    pcs: list[str],
    dice: Dice,
    groups: dict[str, str] | None = None,
    chosen: dict[str, int] | None = None,
    ferocity: dict[str, int] | None = None,
    late: dict[str, int] | None = None,
) -> JSON:
    """The fight with ``ids`` in it: new at round 1, or the joiners waiting for the next round.

    ``groups`` gives a group key to each common foe; foes with the same key share a card.
    ``chosen`` are round 1 cards already taken by a surprise attack (D-047). ``ferocity``
    gives the cards a round of each monster that draws more than one (D-062). ``late`` are
    hidden foes of a new fight and the round each joins in (D-208)."""
    groups = {**(fight or {}).get("groups", {}), **(groups or {})}
    ferocity = {**(fight or {}).get("ferocity", {}), **(ferocity or {})}
    if fight is None:
        late = {eid: n for eid, n in (late or {}).items() if eid in ids and n > 1}
        fresh: JSON = {
            "round": 1,
            "pcs": list(pcs),
            "fighters": [eid for eid in ids if eid not in late],
            "cards": {},
            "joining": list(late),
            "groups": groups,
            **({"ferocity": ferocity} if ferocity else {}),
            **({"late": late} if late else {}),
        }
        fresh["cards"] = draw_cards(fresh["fighters"], pcs, dice, groups, chosen)
        return _with_more(fresh, dice)
    joined = {
        **fight,
        "joining": list(fight.get("joining", [])),
        "groups": groups,
        **({"ferocity": ferocity} if ferocity else {}),
    }
    for eid in ids:
        if eid not in fight["fighters"] and eid not in joined["joining"]:
            joined["joining"].append(eid)
    return joined


def draw_cards(
    fighters: list[str],
    pcs: list[str],
    dice: Dice,
    groups: dict[str, str] | None = None,
    chosen: dict[str, int] | None = None,
) -> dict[str, int]:
    """Deal a card to each fighter; a group of common foes gets one card to share (D-046).
    NPCs beyond the tenth card share the last one dealt. Fighters in ``chosen`` keep the card
    they took by surprise, and the others draw from the cards left (D-047)."""
    cards = {eid: n for eid, n in (chosen or {}).items() if eid in fighters}
    deck = [n for n in range(1, CARDS + 1) if n not in cards.values()]
    dealt: dict[str, int] = {}  # each group's card
    for eid, n in cards.items():
        if eid not in pcs and (group := (groups or {}).get(eid)) is not None:
            dealt.setdefault(group, n)
    last = 0
    ordered = [*(f for f in fighters if f in pcs), *(f for f in fighters if f not in pcs)]
    for eid in ordered:
        if eid in cards:
            continue
        group = (groups or {}).get(eid) if eid not in pcs else None
        if group in dealt:
            cards[eid] = dealt[group]
            continue
        if not deck:
            if eid in pcs:
                continue  # more player characters than cards; the rules pack never allows it
            cards[eid] = last
            continue
        (pick,) = dice.roll(1, len(deck), label="initiative card")
        last = cards[eid] = deck.pop(pick - 1)
        if group is not None:
            dealt[group] = last
    return cards


def _with_more(fight: JSON, dice: Dice) -> JSON:
    """The fight with each monster's extra cards for the round drawn from the cards left
    (D-062). A group sharing a card shares its extra cards too. The monster's lowest card is
    the one it uses first."""
    ferocity: dict[str, int] = fight.get("ferocity", {})
    fight = {k: v for k, v in fight.items() if k != "more"}
    if not ferocity:
        return fight
    cards = dict(fight["cards"])
    deck = [n for n in range(1, CARDS + 1) if n not in cards.values()]
    groups = fight.get("groups", {})
    dealt: dict[str, list[int]] = {}
    more: dict[str, list[int]] = {}
    for eid in fight["fighters"]:
        extra = ferocity.get(eid, 1) - 1
        if eid not in cards or extra < 1:
            continue
        group = groups.get(eid)
        if group is not None and group in dealt:
            drawn = list(dealt[group])
        else:
            drawn = []
            for _ in range(min(extra, len(deck))):
                (pick,) = dice.roll(1, len(deck), label="initiative card")
                drawn.append(deck.pop(pick - 1))
            if group is not None:
                dealt[group] = drawn
        mine = sorted([cards[eid], *drawn])
        cards[eid], more[eid] = mine[0], mine[1:]
    more = {e: ns for e, ns in more.items() if ns}
    return {**fight, "cards": cards, **({"more": more} if more else {})}


def slow_cards(fight: JSON, slow: list[str], dice: Dice) -> JSON:
    """A bane on initiative (D-140): each fighter in ``slow`` draws a second card from those
    left and keeps the worse; the other goes back. Common foes sharing a card are left be."""
    cards, more = dict(fight["cards"]), dict(fight.get("more", {}))
    for eid in slow:
        if eid not in cards or eid in fight.get("groups", {}):
            continue
        taken = {*cards.values(), *(n for m in more.values() for n in m)}
        deck = [n for n in range(1, CARDS + 1) if n not in taken]
        if not deck:
            continue
        (pick,) = dice.roll(1, len(deck), label="initiative bane")
        mine = sorted([max(cards[eid], deck[pick - 1]), *more.get(eid, [])])
        cards[eid] = mine[0]  # extra cards stay in order, the first used first
        if mine[1:]:
            more[eid] = mine[1:]
    return {**fight, "cards": cards, **({"more": more} if more else {})}


def all_cards(fight: JSON, eid: str) -> list[int]:
    """The cards ``eid`` still has to use this round, the next one first."""
    card = fight["cards"].get(eid)
    return [] if card is None else [card, *fight.get("more", {}).get(eid, [])]


def slots(fight: JSON) -> list[tuple[int, str]]:
    """Every card still to use this round, with its holder, in card order. A monster with
    Ferocity appears once for each card it has left (D-062)."""
    order = {e: i for i, e in enumerate(fight["fighters"])}
    found = [(n, e) for e in fight["fighters"] for n in all_cards(fight, e)]
    return sorted(found, key=lambda s: (s[0], order[s[1]]))


def use_card(fight: JSON, eid: str) -> JSON | None:
    """The fight after ``eid`` uses its card on a turn or a defence, when it has a later
    card left to act on (D-062); ``None`` when that was its last card this round."""
    later = fight.get("more", {}).get(eid)
    if not later:
        return None
    more = {**fight["more"], eid: later[1:]}
    if not more[eid]:
        del more[eid]
    rest = {k: v for k, v in fight.items() if k != "more"}
    return {**rest, "cards": {**fight["cards"], eid: later[0]}, **({"more": more} if more else {})}


def acting_order(fight: JSON) -> list[str]:
    """The fighters with a card this round, first to act first (ties keep the fighters' order)."""
    cards: dict[str, int] = fight["cards"]
    return sorted((f for f in fight["fighters"] if f in cards), key=lambda f: cards[f])


def next_round(fight: JSON, dice: Dice) -> JSON:
    """The following round: joiners are in, the cards are dealt again. A hidden foe whose
    round has come takes the lowest card free, by surprise (D-208)."""
    now = fight["round"] + 1
    late = dict(fight.get("late", {}))
    waiting = [e for e in fight.get("joining", []) if late.get(e, 0) > now]
    fighters = [*fight["fighters"], *(e for e in fight.get("joining", []) if e not in waiting)]
    sprung = [e for e in fighters if e in late]
    pcs = fight["pcs"]
    dealt = {
        **fight,
        "round": now,
        "fighters": fighters,
        "joining": waiting,
        "acted": [],
        "reacted": list(fight.get("stunned", [])),  # a control spell's victims (D-101)
        "stunned": [],
        "waited": [],
        "struck": [],
        "sneak": [],
        "log": [],
        "turn": None,
        "cards": draw_cards(  # a foe springing out acts alone, ahead of its group
            fighters,
            pcs,
            dice,
            {e: g for e, g in fight.get("groups", {}).items() if e not in sprung},
            {e: n for n, e in enumerate(sprung[: max(0, CARDS - len(pcs))], 1)},
        ),  # the first cards free, leaving one for each player character
    }
    late = {e: n for e, n in late.items() if e not in sprung}
    if late:
        dealt["late"] = late
    else:
        dealt.pop("late", None)
    if sprung:
        dealt["sprung"] = sprung
    else:
        dealt.pop("sprung", None)
    return _with_more(dealt, dice)


def turn_used(fight: JSON | None, eid: str) -> JSON:
    """What ``eid`` has used of their turn so far: nothing unless the turn under way is theirs."""
    turn = (fight or {}).get("turn") or {}
    if turn.get("pc") != eid:
        return {"pc": eid, "moved": 0, "action": False, "dash": False, "free": []}
    return dict(turn)


def takes_turn(fight: JSON, eid: str, char: JSON) -> bool:
    """Whether a fighter still gets a turn this round: they have a card, are alive and still in
    the fight, and can act. A player character at 0 HP making death rolls does: they may try
    to rally. Without death rules, someone at 0 HP has nothing to do and is skipped."""
    if eid not in fight["cards"] or char.get("dead") or is_out(fight, eid):
        return False
    return can_fight(fight, eid, char) or char.get("death") is not None


def next_pc(fight: JSON, chars: dict[str, JSON]) -> str | None:
    """The first player character in card order who has yet to take their turn this round."""
    done = fight.get("acted", [])
    for eid in acting_order(fight):
        if eid in fight.get("pcs", []) and eid not in done and eid in chars:
            if takes_turn(fight, eid, chars[eid]):
                return eid
    return None


def outcome(fight: JSON, chars: dict[str, JSON], pcs: list[str]) -> str | None:
    """``"won"`` when no foe can fight, ``"lost"`` when no player character can, else ``None``."""
    pcs_up = any(can_fight(fight, p, chars[p]) for p in pcs if p in chars)
    waiting = [*fight["fighters"], *fight.get("joining", [])]
    foes_up = any(can_fight(fight, f, chars[f]) for f in waiting if f not in pcs and f in chars)
    if not pcs_up:
        return "lost"
    return None if foes_up else "won"
