"""Who fights beside the party in a land fight with free movement, and the orders they
follow (D-432, issue #1396).

Every companion present fights along, unless they refuse to take part (D-067), and so do those
of the crew the party took ashore. A deckhand is a character only while the fight lasts, with
the numbers of a foe kind the pack names (``movement.crew``) or of its weakest danger word.

A fight keeps ``allies`` (their IDs), ``orders`` (who follows which, see
:mod:`aigm_d20_dr.aims`) and ``ordered`` (the heroes who gave this round's order).
"""

from __future__ import annotations

from collections.abc import Collection

from aigm.pipeline.companions import BOND, COMPANION, LADDER
from aigm.pipeline.orders import REFUSES
from aigm.ruleset import JSON, IntentError
from aigm_d20_dr import sheet, ships
from aigm_d20_dr.pack import RulesPack
from aigm_d20_dr.sheet import Changes

HAND_OF = "hand_of"
"""The ship a deckhand sails on."""
ASHORE = "ashore"
"""On a ship's block: how many of her crew walk with the party. They still count as crew."""
MOST = 4


def refuses(char: JSON) -> bool:
    record = char.get(BOND)
    step = record.get("step", 0) if isinstance(record, dict) else 0
    return type(step) is int and step >= REFUSES


def why_not(char: JSON) -> str:
    step = min(char[BOND]["step"], len(LADDER) - 1)
    return "they are leaving" if step > REFUSES else "they dislike what the party has done"


def companions(changes: Changes, state: JSON) -> list[str]:
    """The living companions present, those who refuse too."""
    present = (state.get("scene") or {}).get("present") or ()
    party = state.get("party") or ()
    return [
        eid
        for eid in present
        if eid in changes
        and eid not in party
        and changes[eid].get(COMPANION) is True
        and not sheet.is_dead(changes[eid])
    ]


def unwilling(changes: Changes, state: JSON) -> list[str]:
    return [e for e in companions(changes, state) if refuses(changes[e])]


def beside(changes: Changes, state: JSON, foes: Collection[str]) -> list[str]:
    """Everyone who fights on the party's side now but its heroes."""
    willing = [e for e in companions(changes, state) if not refuses(changes[e])]
    return [e for e in (*willing, *deckhands(changes)) if e not in foes]


def deckhands(changes: Changes) -> list[str]:
    """The crew in the fight, the fallen too."""
    return [eid for eid in changes.ids() if changes[eid].get(HAND_OF)]


def with_party(changes: Changes, heroes: Collection[str], pack: RulesPack) -> tuple[str, int]:
    """The party's ship, and how many of her crew are ashore with it."""
    for hero in heroes:
        ship = changes[hero].get("own_ship") if hero in changes else None
        block = ships.block(changes[ship], pack.ships) if ship in changes else None
        if block is not None and not block.get("sunk"):
            return str(ship), min(block.get(ASHORE) or 0, block["crew"])
    return "", 0


def join(changes: Changes, heroes: Collection[str], pack: RulesPack) -> list[tuple[str, str]]:
    """Make a character of each of the crew who is ashore. Returns them with their foe kind,
    which gives them their numbers."""
    ship, count = with_party(changes, heroes, pack)
    kinds = pack.movement.crew if pack.movement is not None else ()
    out = []
    for n in range(1, count + 1):
        eid = _free_id(changes)
        changes.create(eid, {"kind": "character", "name": f"Deckhand {n}"})
        changes.set(eid, HAND_OF, ship)
        out.append((eid, kinds[(n - 1) % len(kinds)] if kinds else ""))
    return out


def _free_id(changes: Changes) -> str:
    n = 1
    while changes.taken(f"deckhand-{n}"):
        n += 1
    return f"deckhand-{n}"


def land(changes: Changes, ship: str, block: JSON, count: object) -> int:
    """``count`` of the crew go ashore with the party, as many as may when ``None``, or with
    0 go back aboard."""
    most = min(MOST, block["crew"])
    if count is None:
        count = most
    if type(count) is not int or not 0 <= count <= most:
        raise IntentError(f"at most {most} of the crew can go ashore")
    changes.set(ship, "ship", {**changes[ship]["ship"], ASHORE: count})
    return count


def back(changes: Changes, ship: str) -> None:
    """Whoever is ashore goes back aboard."""
    block = changes[ship].get("ship") or {}
    if block.get(ASHORE):
        changes.set(ship, "ship", {**block, ASHORE: 0})


def leave(changes: Changes, pack: RulesPack) -> None:
    """The fight is over: the deckhands are crew again, and the dead are off the crew."""
    dead: dict[str, int] = {}
    for eid in deckhands(changes):
        ship = changes[eid][HAND_OF]
        if sheet.is_dead(changes[eid]) and ship in changes:
            dead[ship] = dead.get(ship, 0) + 1
        changes.remove(eid)
    for ship, count in dead.items():
        block = ships.block(changes[ship], pack.ships)
        if block is not None:
            left = max(0, block["crew"] - count)
            ashore = max(0, (block.get(ASHORE) or 0) - count)
            changes.set(ship, "ship", {**changes[ship]["ship"], "crew": left, ASHORE: ashore})
            changes.notes.append(f"{changes.name(ship)} lost {count} of her crew: {left} left.")


def equip(changes: Changes, eid: str) -> None:
    """Someone with nothing in hand and only plain damage dice strikes with those."""
    char = changes[eid]
    if not char.get("weapon") and not char.get("attacks") and char.get("damage"):
        changes.set(eid, "attacks", [{"name": "attack", "damage": char["damage"]}])
