"""Making camp in the wild, tents and inn lodging (issue #374, D-097).

A shift rest says where it is taken: in the ``wild`` or under a roof. In the wild, with
the pack's ``[camp]`` table, each sleeper rolls the camp skill (a bane without the bedding
item); a failure means no sleep and no shift rest. A tent gives its pitcher a boon, and
their success gives that many sleepers a place without a roll; if the pitcher fails, the
others roll for themselves. Under a roof there is no roll, but a dormitory bought from an
inn (a service with ``effect = "lodging"`` and a ``snore`` die) rolls that die once a shift
for the room, and on a 1 nobody there sleeps.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from aigm.core.names import entity_title
from aigm.ruleset import JSON
from aigm.rulesets.d20 import treasure
from aigm.rulesets.d20.finds import records

if TYPE_CHECKING:
    from aigm.dice import Dice
    from aigm.rulesets.d20 import D20
    from aigm.rulesets.d20.abilities import Ability

LODGING = "lodging"
"""``{"day": day number, "snore": die sides or 0}``: inn lodging bought for that night."""
WHERE = ("wild", "roof")


@dataclass(frozen=True)
class Camp:
    skill: str
    bedding: str | None = None
    """An item that saves a bane on the camp roll, such as a bedroll."""
    tents: dict[str, int] = field(default_factory=dict)
    """Tent items and how many sleep in each."""


def read(raw: object, skills: dict[str, str]) -> Camp | None:
    if raw is None:
        return None
    if not isinstance(raw, dict) or raw.get("skill") not in skills:
        raise ValueError("camp.skill must come from the skill list")
    tents = raw.get("tents") or {}
    if not isinstance(tents, dict) or any(type(n) is not int or n < 1 for n in tents.values()):
        raise ValueError("camp.tents maps tent items to how many sleep in them")
    bedding = raw.get("bedding")
    if bedding is not None and not isinstance(bedding, str):
        raise ValueError("camp.bedding must name an item")
    return Camp(raw["skill"], bedding, dict(tents))


def _has(char: JSON, item: str) -> bool:
    held = char.get("items")
    return isinstance(held, dict) and any(
        k.lower() == item.lower() and type(n) is int and n > 0 for k, n in held.items()
    )


def sleep(
    rules: D20,
    actor: str,
    state: JSON,
    where: object,
    interval: JSON,
    dice: Dice,
    slip: list[list[str]],
    ability: Ability | None = None,
    rolled: list[int] | None = None,
) -> str | None:
    """Why ``actor`` gets no sleep this shift, or ``None``. The camp roll's die goes in
    ``rolled``, for the threat's setback (D-187). ``interval`` is the shared shift
    rest the party takes together; the tent and the dormitory die are kept on it. A ``camp``
    ``ability`` makes camp without the roll; one the sleeper used is listed in ``interval``'s
    ``camp_ability`` for them to pay."""
    from aigm.rulesets.d20 import SHIFT, roll_under

    char = state["entities"][actor]
    name = entity_title(char) or actor
    if where == "wild":
        rule = rules.pack.camp
        if rule is None:
            return None
        tent = interval.get("tent")
        if tent and tent["room"] > 0:
            interval["tent"] = {**tent, "room": tent["room"] - 1}
            slip.append([name, f"sleeps in {tent['by']}'s {tent['item']}"])
            return None
        pitched = next((t for t in rule.tents if _has(char, t)), None) if not tent else None
        if ability is not None:
            interval.setdefault("camp_ability", {})[actor] = ability.name
            slip.append([name, f"{ability.name}: makes camp without a roll"])
            if pitched and not ability.own_only:
                interval["tent"] = {"by": name, "item": pitched, "room": rule.tents[pitched] - 1}
            return None
        boons = [pitched] if pitched else []
        banes = [] if rule.bedding is None or _has(char, rule.bedding) else [f"no {rule.bedding}"]
        attribute, chance = rules._target(char, rule.skill, name)
        banes += rules._condition_banes(char, attribute, rule.skill)
        boons += treasure.item_boons(char, rule.skill, records(state))  # D-137
        roll = roll_under(chance, boons, banes, dice, f"{name} {rule.skill} to make camp")
        slip += [["Boon", b] for b in boons] + [["Bane", b] for b in banes]
        slip.append([name, f"{rule.skill} {roll.kept} against {chance} to make camp"])
        if rolled is not None:
            rolled.append(roll.kept)
        if pitched:
            room = rule.tents[pitched] - 1 if roll.success else 0
            interval["tent"] = {"by": name, "item": pitched, "room": room}
        if not roll.success:
            return f"{name} finds no good place to sleep"
        return None
    day = interval["start"] // (SHIFT * 4)
    here = [actor, *(state.get("party") or [])]
    lodging = next(
        (
            state["entities"][e][LODGING]
            for e in here
            if isinstance(state["entities"].get(e, {}).get(LODGING), dict)
            and state["entities"][e][LODGING].get("day") == day
        ),
        None,
    )
    if not lodging or not lodging.get("snore"):
        return None
    if "snore" not in interval:
        (interval["snore"],) = dice.roll(1, lodging["snore"], label="dormitory snoring")
        slip.append(["Dormitory", f"rolled {interval['snore']}"])
    if interval["snore"] == 1:
        return f"someone's snoring keeps {name} awake all shift"
    return None
