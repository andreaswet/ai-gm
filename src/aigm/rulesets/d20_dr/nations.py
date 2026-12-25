"""What the party's standing with a nation does at sea and in its ports (D-256, issue #959).

The setting pack says which nations there are and what they hold; ``aigm.core.standing`` reads
that. The numbers are the rules pack's, all optional, in ``[sea.nations]``:

- ``beaten``: how a nation's standing changes when the party beats a ship under its flag, and
  ``rivals``: how its rivals' does, and that of those it is at war with.
- ``letter``: the silver a nation owes the party for each ship of the enemy its letter of marque
  names (D-376).
- ``shipwright``: what a nation that is Friendly or better asks for a shipwright's work, in
  percent.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from aigm.core import standing
from aigm.core.standing import FLAG
from aigm.dice import Dice
from aigm.ruleset import JSON

if TYPE_CHECKING:
    from aigm.rulesets.d20_dr.sea import Sea
    from aigm.rulesets.d20_dr.sheet import Changes

KNOWS = "nation_knows"
"""On a beaten ship's place: its nation has counted it, so it counts once."""


@dataclass(frozen=True)
class Nations:
    beaten: int = -20
    rivals: int = 8
    letter: int = 100
    shipwright: int = 75


def _all(changes: Changes) -> dict[str, JSON]:
    return standing.nations({eid: changes[eid] for eid in changes.ids()})


def any_here(changes: Changes) -> bool:
    return bool(_all(changes))


def flag(changes: Changes, dice: Dice) -> str | None:
    """The nation whose flag a meeting's ships fly, or ``None`` in a world without nations."""
    ids = list(_all(changes))
    return ids[dice.roll(1, len(ids), label="whose flag")[0] - 1] if ids else None


def named(nation: JSON, ship: str) -> str:
    """A ship type's name under a nation's flag, such as "Northern cog"."""
    return f"{nation[standing.ADJECTIVE]} {ship[:1].lower()}{ship[1:]}"


def shut(nation: JSON) -> bool:
    """Whether a nation shuts its ports to the party's ship: Unfriendly or worse (D-256)."""
    return standing.group_score(nation) <= standing.DISLIKES


def lets_be(nation: JSON) -> bool:
    """Whether a nation's ships don't hunt the party: Friendly, with no price on its head."""
    return standing.friendly(nation) and not standing.price(nation)


def coldest(changes: Changes) -> str | None:
    """The nation that pays most for the party's heads, or else likes it least; ``None`` when
    even that one lets the party be."""
    held = _all(changes)
    nid = min(
        held, key=lambda n: (-standing.price(held[n]), standing.group_score(held[n])), default=None
    )
    return None if nid is None or lets_be(held[nid]) else nid


def beaten(numbers: Nations, changes: Changes, ship: str) -> bool:
    """The party has beaten ``ship``: its nation thinks less of them, and its rivals more.
    Returns whether it counted: a nation's ship, and not one counted before."""
    place, held = changes[ship], _all(changes)
    nation = held.get(place.get(FLAG, ""))
    if nation is None or place.get(KNOWS):
        return False
    changes.set(ship, KNOWS, True)
    _move(changes, place[FLAG], numbers.beaten)
    for rival in {**dict.fromkeys(nation.get(standing.RIVALS, ())), **_wars(nation)}:
        if rival in held:
            _move(changes, rival, numbers.rivals)
    _letter(numbers, changes, place[FLAG])
    return True


def _wars(nation: JSON) -> dict[str, JSON]:
    return standing.kept(nation, standing.WARS)


def _letter(numbers: Nations, changes: Changes, beaten: str) -> None:
    """What the party's letter of marque makes of a beaten ship: silver for the enemy's, and an
    end to the letter for another nation's. Pirates and beasts fly no flag and never get here."""
    for nid, nation in _all(changes).items():
        letters = {**standing.kept(nation, standing.LETTERS)}
        letter = letters.get(standing.HEROES)
        if letter is None or letter.get("over"):
            continue
        name = changes.name(nid)
        if letter["against"] == beaten:
            owed = letter["owed"] + numbers.letter
            letters[standing.HEROES] = {**letter, "owed": owed}
            changes.notes.append(f"{name} owes you {owed:,} silver, paid in its ports.")
        else:
            del letters[standing.HEROES]
            changes.notes.append(
                f"That ship was not {changes.name(letter['against'])}'s: your letter of marque "
                f"from {name} is void, with all it owed you."
            )
        changes.set(nid, standing.LETTERS, letters)


def _move(changes: Changes, nid: str, points: int) -> None:
    nation, name = changes[nid], changes.name(nid)
    was, closed = standing.step(standing.group_score(nation)), shut(nation)
    changes.set(nid, standing.STANDING, standing.moved(nation, points))
    now = standing.step(standing.group_score(nation))
    if now != was:
        ports = " Its ports are now shut to your ship."
        changes.notes.append(
            f"Your standing with {name} {'falls' if points < 0 else 'rises'} to {now}."
            + (ports if shut(nation) and not closed else "")
        )


def _port(changes: Changes, ship: str) -> tuple[str, JSON] | None:
    """The nation that holds the port the ship lies in."""
    entities = {eid: changes[eid] for eid in changes.ids()}
    nid = standing.holder(entities, changes[ship].get("inside"))
    return (nid, changes[nid]) if nid is not None else None


def refuses(changes: Changes, ship: str, what: str = "") -> str:
    """Why the port the ship lies in won't give it ``what``, or empty when it does. Without
    ``what`` only the reason, for a button."""
    held = _port(changes, ship)
    if held is None or not shut(held[1]):
        return ""
    feels = standing.step(standing.group_score(held[1]))
    if not what:
        return f"{changes.name(held[0])} is {feels}"
    port = changes.name(changes[ship]["inside"])
    return f"{port} {what} {changes.name(ship)}: {changes.name(held[0])} is {feels} toward you"


def owns(changes: Changes, ship: str, prize: str) -> str:
    """The name of the nation that holds the port ``ship`` lies in when ``prize`` flies its
    flag, or empty."""
    held = _port(changes, ship)
    return changes.name(held[0]) if held and changes[prize].get(FLAG) == held[0] else ""


def prices(sea: Sea, changes: Changes, ship: str) -> Sea:
    """The sea's rules with what a shipwright asks for work on the ship where it lies."""
    held = _port(changes, ship)
    if held is None or not standing.friendly(held[1]):
        return sea

    def less(cost: int) -> int:
        return -(-cost * sea.nations.shipwright // 100)

    costs = ("shipwright_cost", "armor_cost", "careen_cost")
    repair = sea.repair
    if repair is not None:
        repair = replace(repair, **{key: less(getattr(repair, key)) for key in costs})
    upgrades = {uid: replace(up, cost=less(up.cost)) for uid, up in sea.upgrades.items()}
    return replace(sea, repair=repair, upgrades=upgrades)


def means(nation: JSON, names: Mapping[str, str]) -> tuple[str, ...]:
    """What the nation's standing means for the party now, and what it has settled about it and
    other nations (D-376), for the player, a line each. ``names`` are the nations', by ID."""
    lines, silver = [], standing.price(nation)
    if shut(nation):
        lines.append("Its ports are shut to your ship.")
    elif standing.friendly(nation):
        hunts = "." if silver else ", and its ships don't hunt you."
        lines.append(f"Its shipwrights charge you less{hunts}")
    if silver:
        lines.append(f"Price on your head: {silver:,} silver")
    if letter := standing.kept(nation, standing.LETTERS).get(standing.HEROES):
        if not letter.get("over"):
            lines.append(f"Letter of marque against {names[letter['against']]}")
        if letter["owed"]:
            lines.append(f"Owes you {letter['owed']:,} silver, paid in its ports")
    if wars := [names[n] for n in _wars(nation) if n in names]:
        lines.append(f"At war with: {', '.join(wars)}")
    return tuple(lines)
