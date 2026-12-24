"""The captured crew of a beaten ship, held aboard the party's (D-290, issue #986).

A ship holds as many prisoners as its type has room for crew, beside its own crew. They are
people: no goods, no slots, no price. The ship's block keeps ``captives``, how many there are,
and ``willing``, how many of those would sign on with the party. Who they are is the GM's.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from aigm.ruleset import JSON, IntentError
from aigm.rulesets.d20_dr.rolls import roll

if TYPE_CHECKING:
    from aigm.dice import Dice
    from aigm.rulesets.d20_dr.loot import Kind
    from aigm.rulesets.d20_dr.sheet import Changes

HELD, WILLING = KEYS = ("captives", "willing")
JOIN, FREE, HAND_OVER = WAYS = ("join", "free", "hand_over")


def held(block: JSON) -> int:
    return block.get(HELD, 0)


def room(block: JSON) -> int:
    """How many more prisoners the ship can hold."""
    return max(0, block["crew_max"] - held(block))


def facts(block: JSON) -> tuple[tuple[str, str], ...]:
    """The line on the ship's own list, or none without prisoners."""
    if not held(block):
        return ()
    willing = f" · {block[WILLING]} would join" if block.get(WILLING) else ""
    return (("Prisoners", f"{held(block)} of {block['crew_max']}{willing}"),)


def berths(block: JSON, away: int) -> int:
    """How many more crew the ship holds; ``away`` of its crew are aboard a prize, and their
    places are kept."""
    return max(0, block["crew_max"] - block["crew"] - away)


def joining(block: JSON, away: int) -> int:
    """How many of the prisoners would sign on and have a place."""
    return min(block.get(WILLING, 0), berths(block, away))


def why_not(mine: JSON, theirs: JSON) -> str:
    """Why nobody of the other ship's crew can be captured, or empty."""
    if not theirs["crew"]:
        return "None of her crew is left aboard"
    return "" if room(mine) else "Your ship can hold no more prisoners"


def capture(
    kind: Kind | None,
    changes: Changes,
    mine: str,
    block: JSON,
    other: str,
    theirs: JSON,
    dice: Dice,
) -> int:
    """As many of her survivors as the party's ship can hold become its prisoners. Dice say
    how many of them would sign on. Returns how many were captured."""
    if why := why_not(block, theirs):
        raise IntentError(why)
    count = min(theirs["crew"], room(block))
    left = theirs["crew"] - count
    asked = max(0, roll(dice, kind.join, "who would sign on")) if kind and kind.join else 0
    now, willing = held(block) + count, block.get(WILLING, 0) + min(asked, count)
    changes.set(mine, "ship", {**changes[mine]["ship"], HELD: now, WILLING: willing})
    changes.set(other, "ship", {**changes[other]["ship"], "crew": left})
    ship = changes.name(mine)
    changes.notes.append(
        f"Captured: {count} of the crew of {changes.name(other)}. {ship} holds {now} "
        f"prisoner{'' if now == 1 else 's'} (at most {block['crew_max']})."
    )
    if left:
        changes.notes.append(f"{ship} has no room for {left} more, who stay on their own ship.")
    if willing:
        changes.notes.append(f"{willing} of the prisoners would sign on if the party asks them.")
    return count


def release(
    changes: Changes, ship: str, block: JSON, way: object, count: object, away: int = 0
) -> str:
    """Take prisoners into the crew, set them free or hand them over; returns it in one line.
    ``away`` is as in :func:`berths`."""
    if way not in WAYS:
        raise IntentError(f"way is one of {', '.join(WAYS)}")
    name, most, crew = changes.name(ship), held(block), block["crew"]
    if not most:
        raise IntentError(f"{name} holds no prisoners")
    if way == JOIN:
        if not (most := block.get(WILLING, 0)):
            raise IntentError("none of the prisoners would sign on")
        if not (most := joining(block, away)):
            raise IntentError(f"{name} has no room for more crew")
    count = most if count is None else count
    if type(count) is not int or not 1 <= count <= most:
        raise IntentError(f"count is a whole number from 1 to {most}")
    now, willing = held(block) - count, block.get(WILLING, 0)
    willing = willing - count if way == JOIN else min(willing, now)
    crew += count if way == JOIN else 0
    changes.set(ship, "ship", {**changes[ship]["ship"], HELD: now, WILLING: willing, "crew": crew})
    if way == JOIN:
        changes.notes.append(f"The crew of {name} is now {crew} of {block['crew_max']}.")
    changes.notes.append(f"{name} holds {now or 'no'} prisoner{'' if now == 1 else 's'} now.")
    who = f"{count} prisoner{'' if count == 1 else 's'}"
    return {
        JOIN: f"{who} sign{'s' if count == 1 else ''} on with the crew of {name}",
        FREE: f"{who} {'is' if count == 1 else 'are'} set free",
        HAND_OVER: f"{who} {'is' if count == 1 else 'are'} handed over",
    }[str(way)]


def carry_over(new: JSON, theirs: JSON, notes: list[str]) -> int:
    """The prisoners the party brings to the ship it takes command of, as far as she can hold
    them. Changes ``new``, her block; returns how many stay behind on the old ship."""
    most, have = theirs["crew_max"], new.get(HELD, 0)
    if have <= most:
        return 0
    new |= {HELD: most, WILLING: min(new.get(WILLING, 0), most)}
    notes.append(f"She can hold only {most} of the {have} prisoners. The rest stay behind.")
    return have - most
