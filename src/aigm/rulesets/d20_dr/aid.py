"""Prayers said after a roll, by anyone of the party there, that make it better (D-370)."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass

from aigm.dice import Dice
from aigm.ruleset import Choice
from aigm.rulesets.d20_dr import casting, sheet
from aigm.rulesets.d20_dr.pack import RulesPack
from aigm.rulesets.d20_dr.sheet import Changes


@dataclass(frozen=True)
class Aid:
    """A prayer that could help with a roll, and who says it."""

    name: str
    by: str
    left: int | None
    """How many prayers they have left today; ``None`` until the day's first is said."""
    die: int = 0
    """What it may add to the roll, at most."""
    dr: int = 0
    """How much it lowers the DR of a defence."""

    @property
    def id(self) -> str:
        return f"aid:{self.by}:{self.name}"


def known(
    pack: RulesPack, changes: Changes, here: Collection[str], roller: str, used: Collection[str]
) -> list[Aid]:
    """Each prayer that can still help with this roll, once: said by the one who rolled if
    they can, else by someone with a prayer left, else by someone who hasn't prayed today.
    With nobody able to, one of them is given with none left."""
    out = []
    prayers = pack.magic.prayers if pack.magic is not None else {}
    for name, prayer in prayers.items():
        if prayer.effect != "aid":
            continue
        most = prayer.roll.most if prayer.roll is not None else 0
        able = [
            Aid(name, eid, casting.prayers_left(changes[eid], changes.clock), most, -prayer.amount)
            for eid in dict.fromkeys((roller, *here))
            if eid in changes
            and name in (changes[eid].get("prayers") or ())
            and sheet.awake(changes[eid], changes.clock)
        ]
        able = [a for a in able if a.id not in used]
        if able:
            out.append(min(able, key=lambda a: (a.left == 0, a.by != roller, a.left is None)))
    return out


def together(aids: Collection[Aid], said: Aid | None = None) -> int:
    """The most these can add to a roll, with the prayers their speakers have left today, after
    ``said``."""
    most = 0
    for by in {a.by for a in aids}:
        mine = sorted((a.die for a in aids if a.by == by and a != said), reverse=True)
        left = next(a.left for a in aids if a.by == by)
        if left is not None:
            mine = mine[: max(0, left - (said is not None and said.by == by))]
        most += sum(mine)
    return most


def choice(aid: Aid, who: str, roller: str, hint: str, phase: str = "") -> Choice:
    says = f"Pray {aid.name}" if aid.by == roller else f"{who} prays {aid.name}"
    if aid.left == 0:
        reason = f"{who} has no prayers left today."
        return Choice(phase + aid.id, says, enabled=False, reason=reason)
    left = f"{aid.left} left today." if aid.left else "Uses a prayer."
    return Choice(phase + aid.id, says, f"{hint} {left}")


def fewest(offered: list[Choice]) -> list[Choice]:
    """No more than two buttons, so that six is the most a blow can bring (the UI guide):
    those that are sure to be enough first. Prayers that can't be said take no room."""
    able = sorted((c for c in offered if c.enabled), key=lambda c: c.hint.startswith("Adds"))
    return [*able[:2], *(c for c in offered if not c.enabled)]


def give(pack: RulesPack, changes: Changes, aid_id: str, dice: Dice) -> list:
    """Say it: ``[name, what it adds, what it does to the DR]``. Both are 0 when the day's
    roll gave its speaker no prayers."""
    _, by, name = aid_id.split(":", 2)
    assert pack.magic is not None  # it was offered
    who, prayer = changes.name(by), pack.magic.prayers[name]
    if not casting.spend_prayer(pack, changes, by, dice):
        note = changes.notes[-1]
        card = {"title": f"{who} · prayers", "outcome": "none left", "good": False}
        changes.cards.append({**card, "notes": [note], "slip": True})
        return [name, 0, 0]
    changes.notes.append(f"{who} prays {name}.")
    added = sheet.roll(dice, prayer.roll, f"{who}: {name}") if prayer.roll is not None else 0
    return [name, added, prayer.amount]
