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
from the next round. ``out`` and ``prisoners`` are written by code only (D-036): a
fighter who fled or surrendered, and one who is bound and no longer fights.

A monster with Ferocity above 1 (``ferocity``) draws that many cards a round and takes a turn
on each (D-062); so does a lone player character with an ability for it (D-108).
``cards`` holds its next card still to use and ``more`` its later ones, in
rising order. Acting or defending uses the card in ``cards`` (``use_card``); a monster joins
``acted`` or ``reacted`` only once its last card is used.
"""

from __future__ import annotations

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


def distance(fight: JSON, eid: str) -> int:
    """Meters between a foe and the party; 0 is melee."""
    return fight.get("distance", {}).get(eid, 0)


def with_distance(fight: JSON, eid: str, meters: int) -> JSON:
    """The fight with ``eid`` standing ``meters`` from the party."""
    return {**fight, "distance": {**fight.get("distance", {}), eid: max(0, meters)}}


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
) -> JSON:
    """The fight with ``ids`` in it: new at round 1, or the joiners waiting for the next round.

    ``groups`` gives a group key to each common foe; foes with the same key share a card.
    ``chosen`` are round 1 cards already taken by a surprise attack (D-047). ``ferocity``
    gives the cards a round of each monster that draws more than one (D-062)."""
    groups = {**(fight or {}).get("groups", {}), **(groups or {})}
    ferocity = {**(fight or {}).get("ferocity", {}), **(ferocity or {})}
    if fight is None:
        fresh: JSON = {
            "round": 1,
            "pcs": list(pcs),
            "fighters": list(ids),
            "cards": {},
            "joining": [],
            "groups": groups,
            **({"ferocity": ferocity} if ferocity else {}),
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
    """The following round: joiners are in, the cards are dealt again."""
    fighters = [*fight["fighters"], *fight.get("joining", [])]
    pcs = fight["pcs"]
    dealt = {
        **fight,
        "round": fight["round"] + 1,
        "fighters": fighters,
        "joining": [],
        "acted": [],
        "reacted": list(fight.get("stunned", [])),  # a control spell's victims (D-101)
        "stunned": [],
        "waited": [],
        "struck": [],
        "sneak": [],
        "log": [],
        "turn": None,
        "cards": draw_cards(fighters, pcs, dice, fight.get("groups")),
    }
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
