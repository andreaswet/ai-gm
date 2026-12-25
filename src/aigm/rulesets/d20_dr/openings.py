"""Skills that work as a fight starts: a test that decides who is surprised, dice rolled for
an omen, and a leader's words (D-366)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from aigm.dice import Dice
from aigm.rulesets.d20_dr import features, fight, sheet
from aigm.rulesets.d20_dr.features import FightStart
from aigm.rulesets.d20_dr.pack import RulesPack
from aigm.rulesets.d20_dr.sheet import INSPIRED, Changes


def _tell(
    changes: Changes,
    eid: str,
    skill: str,
    outcome: str,
    good: bool,
    told: str,
    **more: dict[str, Any],
) -> None:
    """A card, shown before the turn's other rolls, and a line for the narrator."""
    card = {"title": f"{changes.name(eid)} · {skill}", "outcome": outcome, "good": good}
    changes.notes.append(f"{changes.name(eid)}'s {skill}: {outcome}. {told}")
    changes.cards.append({**card, "notes": [told], "slip": True, "opens": True, **more})


def surprise(
    pack: RulesPack, changes: Changes, here: Sequence[str], unseen: Sequence[str], dice: Dice
) -> tuple[str, ...]:
    """Who strikes unseen, after the heroes who can change that have tested. The first who
    passes undoes the foes' surprise, or else gives the party one."""
    if any(eid in here for eid in unseen):
        return tuple(unseen)
    awake = [pc for pc in here if pc in changes and sheet.awake(changes[pc], changes.clock)]
    for pc in awake:
        for feature, _ in features.held(pack.features, changes[pc]):
            start = feature.fight_start
            if start is None or not start.surprise:
                continue
            strike = fight.test(pack, changes, pc, start.ability, start.dr, dice, [])
            what = "No change"
            if strike.hit:
                what = "The foes surprise no one" if unseen else "The foes lose their first turn"
            rolled = {"d20": strike.d20, "modifier": strike.modifier, "dr": strike.dr}
            test = {"ability": pack.abilities[start.ability].name, **rolled}
            outcome = "Pass" if strike.hit else "Fail"
            _tell(changes, pc, feature.name, outcome, strike.hit, f"{what}.", test=test)
            if strike.hit:
                return () if unseen else tuple(awake)
    return tuple(unseen)


def gamble(changes: Changes, eid: str, skill: str, start: FightStart, dice: Dice) -> None:
    """Dice thrown as the fight starts: an even total gives the condition."""
    assert start.dice is not None
    who = changes.name(eid)
    total = sheet.roll(dice, start.dice, f"{who} {skill}")
    even = total % 2 == 0
    if even:
        fight.give_condition(changes, eid, start.even, None, dice)
        changes.notes.pop()  # the card and its line say it
    told = f"{total} is {'even' if even else 'odd'}."
    _tell(changes, eid, skill, start.even.capitalize() if even else "Nothing", even, told)


def inspire(
    pack: RulesPack, changes: Changes, here: Sequence[str], allies: Sequence[str], dice: Dice
) -> None:
    """Each leader rolls a number, and every other one here may add it to one roll of this
    fight. Two leaders don't add up: the higher number counts."""
    able = [
        e for e in (*here, *allies) if e in changes and sheet.can_fight(changes[e], changes.clock)
    ]
    for leader in here:
        others = [e for e in dict.fromkeys(able) if e != leader]
        if leader not in able or not others:
            continue
        for feature, _ in features.held(pack.features, changes[leader]):
            if feature.inspire is None:
                continue
            n = sheet.roll(dice, feature.inspire, f"{changes.name(leader)} {feature.name}")
            for eid in others:
                if n > sheet.inspired(changes[eid]):
                    changes.set(eid, INSPIRED, n)
            told = "Each ally may add it to one roll."
            _tell(changes, leader, feature.name, f"+{n}", True, told)
