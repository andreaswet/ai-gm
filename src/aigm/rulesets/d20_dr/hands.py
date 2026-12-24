"""Some of the crew who fight beside the party: when it boards a ship (D-296), and as a landing
party the player takes ashore (D-340).

Code picks how many come along to a boarding, and takes the dead off their ship's crew. Each is
a character only while the fight lasts, with the numbers of the pack's weakest danger word. They
fight as every ally does (D-279), but foes strike at them too."""

from __future__ import annotations

from collections.abc import Sequence

from aigm.dice import Dice
from aigm.ruleset import ALLY, JSON, IntentError, StateDelta
from aigm.rulesets.d20_dr import prizes, sheet, ships
from aigm.rulesets.d20_dr.pack import RulesPack
from aigm.rulesets.d20_dr.pets import free_id
from aigm.rulesets.d20_dr.sheet import Changes

HAND_OF = "hand_of"
"""The ship a deckhand sails on."""
CREW = "Your crew"
MOST = 5
MOST_ASHORE = 4
ASHORE = "ashore"
"""On a ship's block: how many of her crew walk with the party. They still count as crew."""
WORD = "weak"


def aboard(changes: Changes) -> list[str]:
    """The deckhands in the fight, the fallen too."""
    return [eid for eid in changes.ids() if changes[eid].get(HAND_OF)]


def join(changes: Changes, state: JSON, actor: str, pack: RulesPack, foes: int, dice: Dice) -> None:
    """In a boarding one more of the crew than there are ``foes`` come along, :data:`MOST` at
    most, and never more than there are. Anywhere else those who are ashore with the party do."""
    pair = prizes.lashed(changes, state, actor, pack.ships)
    if aboard(changes) or (pair is not None and pair.taken):
        return
    if pair is not None:
        ship, count = pair.mine, min(foes + 1, MOST, pair.block["crew"])
    else:
        ship, count = with_party(changes, actor, pack)
    danger = pack.danger[WORD]
    for n in range(1, count + 1):
        eid, name = free_id(changes, "deckhand"), f"Deckhand {n}"
        hp = max(1, sheet.roll(dice, danger.hp, f"{name} HP"))
        changes.create(eid, {"kind": "character", "name": name})
        numbers = {"hp": hp, "max_hp": hp, "armor": danger.armor, "damage": str(danger.damage)}
        for key, value in {ALLY: True, HAND_OF: ship, **numbers}.items():
            changes.set(eid, key, value)
    if count:
        verb = "fights" if count == 1 else "fight"
        changes.notes.append(f"{count} of {changes.name(ship)}'s crew {verb} beside the party.")


def with_party(changes: Changes, actor: str, pack: RulesPack) -> tuple[str, int]:
    """The actor's own ship, and how many of her crew are ashore with the party."""
    ship = changes[actor].get("own_ship") if actor in changes else None
    block = ships.block(changes[ship], pack.ships) if ship in changes else None
    if block is None or block.get("sunk"):
        return "", 0
    return str(ship), min(block.get(ASHORE) or 0, block["crew"])


def can_land(block: JSON) -> int:
    """How many of the crew the party may have with it ashore."""
    return min(MOST_ASHORE, block["crew"])


def land(changes: Changes, ship: str, block: JSON, count: object) -> int:
    """``count`` of the crew go ashore with the party, or as many as may when ``None``."""
    most = can_land(block)
    if not most:
        raise IntentError(f"{changes.name(ship)} has no crew to go ashore")
    if count is None:
        count = most
    if type(count) is not int or not 1 <= count <= most:
        raise IntentError(f"from 1 to {most} of the crew can go ashore")
    changes.set(ship, "ship", {**changes[ship]["ship"], ASHORE: count})
    return count


def back(changes: Changes, ship: str) -> int:
    """Whoever is ashore goes back aboard; how many that were."""
    block = changes[ship].get("ship") or {}
    if count := block.get(ASHORE) or 0:
        changes.set(ship, "ship", {**block, ASHORE: 0})
    return count


def count_of(count: int) -> str:
    return f"{count} hand{'' if count == 1 else 's'}"


def rows(blows: Sequence[tuple[str, int]]) -> list[JSON]:
    """A round's blows as the turn's result shows them, one row for each foe struck at. Each
    blow is the foe's name and the damage done."""
    done: dict[str, int] = {}
    for whom, damage in blows:
        done[whom] = done.get(whom, 0) + damage
    return [{"name": CREW, "target": w, "hit": n > 0, "damage": n} for w, n in done.items()]


def leave(changes: Changes, pack: RulesPack) -> None:
    """The fight is over: the living go back to their work, and the dead are off the crew."""
    dead: dict[str, int] = {}
    for eid in aboard(changes):
        ship = changes[eid][HAND_OF]
        if sheet.is_dead(changes[eid]) and ship in changes:
            dead[ship] = dead.get(ship, 0) + 1
        changes.deltas.append(StateDelta("remove", eid, "", None))
    for ship, count in dead.items():
        block = ships.block(changes[ship], pack.ships)
        if block is not None:
            left = max(0, block["crew"] - count)
            ashore = max(0, (block.get(ASHORE) or 0) - count)
            changes.set(ship, "ship", {**changes[ship]["ship"], "crew": left, ASHORE: ashore})
            changes.notes.append(f"{changes.name(ship)} lost {count} of her crew: {left} left.")
