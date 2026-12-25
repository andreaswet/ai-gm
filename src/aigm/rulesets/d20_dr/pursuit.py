"""Getting away from a ship that hunts the party and has come alongside (D-298).

Such a ship keeps ``hunting`` on its place. While it lies there the party's ship can't simply
sail on and no one rests: the party fights it, talks it into letting go, or breaks away with
one roll. A ship that is let go of, beaten or left behind hunts no more.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from aigm.core.standing import FLAG
from aigm.core.state import HUNTING, IN_SIGHT_OF, SIGHTED
from aigm.dice import Dice
from aigm.ruleset import JSON, StateDelta
from aigm.rulesets.d20_dr import convoy, fight, nations, others, ships, voyage, yard
from aigm.rulesets.d20_dr.sheet import Changes

if TYPE_CHECKING:
    from aigm.rulesets.d20_dr.pack import RulesPack

type Row = tuple[str, str]
STEP = 2
"""What each hex a day that the other ship is faster adds to the DR, and slower takes off."""


def hunters(pack: RulesPack, changes: Changes, ship: str) -> list[str]:
    """The ships alongside ``ship`` that won't let it go."""
    if yard.in_port(changes, ship):
        return []
    out = []
    for eid in changes.ids():
        place = changes[eid]
        if place.get(IN_SIGHT_OF) != ship or not place.get(HUNTING) or place.get(SIGHTED):
            continue
        block, flag = ships.block(place, pack.ships), place.get(FLAG)
        if block is None or block["hp"] <= 0 or any(map(block.get, ("sunk", "broken", "boarded"))):
            continue
        if flag not in changes or not nations.lets_be(changes[flag]):
            out.append(eid)
    return out


def held(pack: RulesPack, changes: Changes, ship: str) -> str:
    """Why ``ship`` can't sail on, for the player, or empty."""
    beside = hunters(pack, changes, ship)
    if not beside:
        return ""
    many = len(beside) > 1
    who = f"{len(beside)} ships lie" if many else f"{changes.name(beside[0])} lies"
    return f"{who} alongside and won't let you go"


def numbers(pack: RulesPack, changes: Changes, ship: str) -> tuple[str, int, int] | None:
    """The hunter that is hardest to get away from, and the bonus and DR of the roll."""
    beside, mine = hunters(pack, changes, ship), ships.block(changes[ship], pack.ships)
    if not beside or mine is None or pack.sea is None:
        return None
    speed, _ = voyage.speed_on(pack.sea, mine, mine, "", changes.clock)
    if prize := convoy.brought(changes, mine, pack.ships):  # they flee together
        speed = min(speed, voyage.speed_on(pack.sea, prize[1], prize[1], "", changes.clock)[0])

    def pace(eid: str) -> int:
        return (ships.block(changes[eid], pack.ships) or {})["speed"]

    worst = max(beside, key=pace)
    return worst, mine["agility"], pack.sea.dr + STEP * (pace(worst) - speed)


def chance(pack: RulesPack, changes: Changes, ship: str) -> int | None:
    """The chance to break away in percent, or ``None`` when nothing holds the ship."""
    test = numbers(pack, changes, ship)
    return fight.odds(test[1], test[2]) if test else None


def flee(pack: RulesPack, changes: Changes, ship: str, dice: Dice) -> tuple[str, Row]:
    """Roll to break away: the ship that caught the party's, or "" when it is clear and all
    that hunted it are left behind; and what the player is shown."""
    test = numbers(pack, changes, ship)
    assert test is not None  # the caller has looked
    worst, bonus, dr = test
    (d20,) = dice.roll(1, 20, label="break away")
    clear = fight.hits(d20, bonus, dr)
    end = "gets clear of" if clear else "can't shake off"
    changes.notes.append(f"{changes.name(ship)} {end} {changes.name(worst)}.")
    if clear:
        leave(pack, changes, ship)
    return "" if clear else worst, ("Break away", "clear" if clear else "caught")


def leave(pack: RulesPack, changes: Changes, ship: str) -> None:
    """Every ship that hunts ``ship`` from alongside falls behind."""
    for eid in hunters(pack, changes, ship):
        others.forget(changes, eid, IN_SIGHT_OF)


def let_go(state: JSON, ship: str) -> list[StateDelta]:
    """The hunter ``ship`` gives up on the party: it lies there and hunts no more."""
    changes = Changes(state)
    others.forget(changes, ship, HUNTING)
    return changes.deltas
