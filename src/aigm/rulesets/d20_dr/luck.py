"""Points of luck, and the skill that may give one back as it is spent (D-365)."""

from __future__ import annotations

from aigm.dice import Dice
from aigm.ruleset import JSON
from aigm.rulesets.d20_dr import cards, features, sheet
from aigm.rulesets.d20_dr.pack import RulesPack
from aigm.rulesets.d20_dr.sheet import Changes


def of(char: JSON) -> int:
    value = char.get("luck", 0)
    return value if type(value) is int else 0


def spend(pack: RulesPack, changes: Changes, eid: str, dice: Dice) -> None:
    """One point goes. Someone with the skill draws a card, which may bring it back; what it
    did gets a card of its own on the page."""
    changes.set(eid, "luck", max(0, of(changes[eid]) - 1))
    found = features.luck_back(pack.features, changes[eid])
    if found is None:
        return
    (skill, back), who = found, changes.name(eid)
    before, card = of(changes[eid]), cards.draw(dice, who)
    told, dies = f"{who} draws {card}.", False
    if card.rank >= back.card:
        changes.set(eid, "luck", before + 1)
    elif not card.rank:
        (n,) = dice.roll(1, 20, label=f"{who} joker")
        row = next(j for j in back.jokers if n <= j.to)
        told, dies = f"{told[:-1]} and rolls {n}. {row.text}", row.dies
        changes.set(eid, "luck", before + row.add if row.set is None else row.set)
        if dies:
            sheet.kill(changes, eid)
    changes.notes.append(told)
    gained = of(changes[eid]) - before
    shown = "dead" if dies else f"{gained:+d} luck".replace("-", "−") if gained else "no luck back"
    changes.cards.append(
        {
            "title": f"{who} · {skill}",
            "outcome": shown,
            "good": gained > 0 and not dies,
            "notes": [told],
            "slip": True,
        }
    )
