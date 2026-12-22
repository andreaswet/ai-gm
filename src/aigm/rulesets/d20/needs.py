"""Food, warmth and sleep kept on the game clock (issue #365, D-096).

Code eats a food item for each player character and companion each new day, counts the
shifts since they last slept, and rolls against bitter cold the GM has called. Kept on the
sheet: ``fed`` and ``famished``, ``slept``, and ``cold``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from aigm.dice import Dice
from aigm.ruleset import JSON, Action, IntentError, Resolution
from aigm.rulesets.d20 import lasting, treasure

if TYPE_CHECKING:
    from aigm.rulesets.d20 import D20, _Changes

FIELDS = ("fed", "famished", "slept", "cold")


@dataclass(frozen=True)
class Hunger:
    food: tuple[str, ...]
    """Items that feed one character for a day."""
    damage: int
    """HP lost each day without food."""


@dataclass(frozen=True)
class Cold:
    skill: str
    hp: tuple[int, int]
    wp: tuple[int, int]
    blanket: str | None = None
    """Without it, a bane on the roll."""
    fur: str | None = None
    """With it, a boon on the roll."""


@dataclass(frozen=True)
class Sleep:
    awake: int
    """Shifts awake after which WP and conditions don't heal, and WP drains each shift."""
    wp: tuple[int, int]


def read(raw: dict[str, Any], skills: dict[str, str], items: dict[str, Any]) -> tuple:
    """The optional ``[hunger]``, ``[cold]`` and ``[sleep]`` tables."""
    from aigm.rulesets.d20.pack import _dice_pair

    hunger = cold = sleep = None
    if (table := raw.get("hunger")) is not None:
        food = table.get("food") if isinstance(table, dict) else None
        damage = table.get("damage", 1) if isinstance(table, dict) else None
        if not isinstance(food, list) or not food or any(f not in items for f in food):
            raise ValueError("hunger.food must list items in the pack")
        if type(damage) is not int or damage < 1:
            raise ValueError("hunger.damage must be a whole number")
        hunger = Hunger(tuple(food), damage)
    if (table := raw.get("cold")) is not None:
        if not isinstance(table, dict) or table.get("skill") not in skills:
            raise ValueError("cold.skill must be a skill")
        gear = {k: table.get(k) for k in ("blanket", "fur")}
        if any(v is not None and v not in items for v in gear.values()):
            raise ValueError("cold.blanket and cold.fur must be items in the pack")
        hp, wp = _dice_pair(table.get("hp"), "cold.hp"), _dice_pair(table.get("wp"), "cold.wp")
        cold = Cold(table["skill"], hp, wp, **gear)
    if (table := raw.get("sleep")) is not None:
        awake = table.get("awake") if isinstance(table, dict) else None
        if type(awake) is not int or awake < 1:
            raise ValueError("sleep.awake must be a whole number of shifts")
        sleep = Sleep(awake, _dice_pair(table.get("wp"), "sleep.wp"))
    return hunger, cold, sleep


def action_specs(rules: D20) -> list[JSON]:
    from aigm.rulesets.d20.schema import _action_spec

    if rules.pack.cold is None:
        return []
    return [
        _action_spec(
            "cold",
            "As GM, call this when characters face bitter cold without enough shelter "
            "(exposed), or when they get warm again, if only by a campfire (not exposed). "
            "Extreme cold calls for a roll every stretch instead of every shift.",
            {
                "targets": {"type": "array", "items": {"type": "string"}},
                "exposed": {"type": "boolean"},
                "extreme": {"type": "boolean"},
                "reason": {"type": "string"},
            },
            "targets",
            "exposed",
            "reason",
        )
    ]


def resolve(rules: D20, action: Action, state: JSON, dice: Dice) -> Resolution:
    """The GM's cold call: start or stop the rolls against the cold."""
    from aigm.rulesets.d20 import SHIFT, STRETCH, _Changes, _reason

    params = action.params
    targets = params.get("targets")
    if not isinstance(targets, list) or not targets or type(params.get("exposed")) is not bool:
        raise IntentError("name who is cold and say whether they are exposed")
    changes = _Changes(state)
    lines = [_reason(params, "reason")]
    for eid in dict.fromkeys(rules._present(state, t, "target", ()) for t in targets):
        name = changes.name(eid)
        if params["exposed"] and (spell := lasting.spared(changes[eid], "cold")):
            lines.append(f"{name} is kept warm by {spell}")  # issue #439
        elif params["exposed"]:
            every = STRETCH if params.get("extreme") is True else SHIFT
            changes.set(eid, "cold", {"every": every, "next": changes.clock + every})
            lines.append(f"{name} must withstand the cold")
        elif changes[eid].get("cold") or changes[eid].get("chilled"):
            changes.set(eid, "cold", None)
            changes.set(eid, "chilled", None)
            lines.append(f"{name} is warm again")
    return Resolution(True, ". ".join(lines), changes.deltas)


def _people(state: JSON, actor: str) -> list[str]:
    """Who eats and sleeps by these rules: the player characters and their companions."""
    chars = state["entities"]
    pcs = state.get("party") or [actor]
    return [
        eid
        for eid, char in chars.items()
        if (eid in pcs or char.get("companion") is True) and not char.get("dead")
    ]


def _carried(changes: _Changes, eid: str, names: tuple[str, ...]) -> str | None:
    from aigm.rulesets.d20 import _items

    wanted = {n.lower() for n in names}
    return next((k for k in _items(changes[eid]) if k.lower() in wanted), None)


def _use(changes: _Changes, eid: str, item: str) -> None:
    from aigm.rulesets.d20 import _items

    left = {k: n - (k == item) for k, n in _items(changes[eid]).items()}
    changes.set(eid, "items", {k: n for k, n in left.items() if n})


def no_healing(char: JSON) -> tuple[str, ...]:
    """What hunger, cold and lack of sleep keep from healing in a rest."""
    if char.get("famished") or (char.get("cold") or {}).get("failed"):
        return ("hp", "wp", "conditions")
    if char.get("chilled"):  # a monster's deathly cold (D-111)
        return ("hp", "wp")
    if (char.get("slept") or {}).get("tired"):
        return ("wp", "conditions")
    return ()


def fed(changes: _Changes, eid: str) -> None:
    """A meal: fed for today, and no longer famished."""
    changes.set(eid, "fed", changes.clock)
    if changes[eid].get("famished"):
        changes.set(eid, "famished", None)


def upkeep(rules: D20, state: JSON, changes: _Changes, dice: Dice) -> list[str]:
    """Someone famished who has a day's food eats it at once, by the daily meal's rules (#803)."""
    hunger = rules.pack.hunger
    lines: list[str] = []
    if hunger is None:
        return lines
    for eid, char in state["entities"].items():
        if char.get("dead") or not char.get("famished"):
            continue
        name = changes.name(eid)
        if eaten := _eat(rules, changes, eid, hunger.food, name, dice):
            fed(changes, eid)
            food, *told = eaten
            if told := [line for line in told if line]:
                lines += [*told, f"{name} is no longer famished"]
            else:
                lines.append(f"{name} eats a {food} and is no longer famished")
    return lines


def slept(changes: _Changes, eid: str, at: int) -> None:
    changes.set(eid, "slept", {"at": at})


def elapse(
    rules: D20, state: JSON, changes: _Changes, end: int, dice: Dice, actor: str
) -> list[str]:
    """Each new day a meal; each new shift the count of shifts awake; each cold roll due."""
    from aigm.rulesets.d20 import DAY, SHIFT

    pack, start, lines = rules.pack, changes.clock, []
    for eid in _people(state, actor):
        name = changes.name(eid)
        if pack.sleep is not None:
            asleep = changes[eid].get("asleep")
            if asleep and asleep.get("until") is not None and asleep["until"] <= end:
                slept(changes, eid, asleep["until"])
            for shift in range(start // SHIFT + 1, end // SHIFT + 1):
                lines += _awake(rules, changes, eid, shift * SHIFT, dice)
        if pack.hunger is not None:
            for day in range(start // DAY + 1, end // DAY + 1):
                if changes[eid].get("dead"):
                    break  # died earlier in this stretch of time: no more meals or deaths
                lines += _meal(rules, changes, eid, day * DAY, name, dice)
        lines += _cold(rules, changes, eid, end, dice)
    return lines


def _awake(rules: D20, changes: _Changes, eid: str, at: int, dice: Dice) -> list[str]:
    from aigm.rulesets.d20 import SHIFT

    sleep, char = rules.pack.sleep, changes[eid]
    record = char.get("slept")
    if record is None:  # before this rule: the last shift rest, else the campaign's start
        rested = (char.get("rested") or {}).get("shift")
        record = {"at": 0 if rested is None else (rested + 1) * SHIFT}
    if char.get("asleep") or sleep is None or (at - record["at"]) // SHIFT <= sleep.awake:
        return []
    name = changes.name(eid)
    lost = sum(dice.roll(*sleep.wp, label=f"{name} WP lost to lack of sleep"))
    wp = max(0, char.get("wp", 0) - lost)
    changes.set(eid, "wp", wp)
    changes.set(eid, "slept", {**record, "tired": True})
    if wp > 0:
        return [f"{name} is worn out from lack of sleep"]
    changes.set(eid, "asleep", {"until": at + SHIFT, "deep": True})
    return [f"{name} collapses and sleeps where they fall"]


def _eat(
    rules: D20, changes: _Changes, eid: str, food: tuple[str, ...], name: str, dice: Dice
) -> list[str]:
    """Eat a day's food, cooked first (issue #375): two raw plant rations make a day's food,
    and raw meat risks the pack's raw-food disease. The item eaten, then what to tell;
    empty when there is not enough."""
    from aigm.rulesets.d20 import _items

    def raw(item: str) -> str | None:
        rule = next((r for k, r in rules.pack.items.items() if k.lower() == item.lower()), None)
        return rule.raw if rule else None

    held = _items(changes[eid])
    wanted = {f.lower() for f in food}
    kinds = [k for k in held if k.lower() in wanted]
    pick = next((k for k in kinds if raw(k) is None), None)
    pick = pick or next((k for k in kinds if raw(k) == "plant" and held[k] >= 2), None)
    pick = pick or next((k for k in kinds if raw(k) == "meat"), None)
    if pick is None:
        return []
    _use(changes, eid, pick)
    if raw(pick) == "plant":
        _use(changes, eid, pick)
        return [pick, f"{name} eats two {pick} raw"]
    sickness = rules.pack.food.raw_disease if rules.pack.food else None
    if raw(pick) == "meat" and sickness and rules.pack.disease:
        from aigm.rulesets.d20.hazards import expose

        result = expose(rules, changes, eid, sickness, dice)
        return [pick, f"{name} eats {pick} raw", result.get("line", "")]
    return [pick]


def _meal(rules: D20, changes: _Changes, eid: str, day: int, name: str, dice: Dice) -> list[str]:
    from aigm.rulesets.d20 import DAY

    hunger, char = rules.pack.hunger, changes[eid]
    assert hunger is not None
    if char.get("fed") is not None and char["fed"] // DAY == day // DAY - 1:
        return []  # a meal bought or eaten during the day just ended
    if eaten := _eat(rules, changes, eid, hunger.food, name, dice):
        changes.set(eid, "fed", day - 1)
        if char.get("famished"):  # a real meal ends hunger and its death deadline (#801)
            changes.set(eid, "famished", None)
        return eaten[1:]
    famished = char.get("famished")
    if famished and famished.get("dies") is not None and famished["dies"] <= day:
        changes.kill(eid, max(changes.clock, famished["dies"]))
        return [f"{name} dies of hunger"]
    record = famished or {"since": day}
    hp = max(0, char.get("hp", 0) - hunger.damage)
    changes.set(eid, "hp", hp)
    if hp == 0 and "dies" not in record:
        record = {**record, "dies": day + DAY}
    changes.set(eid, "famished", record)
    return [f"{name} has no food and goes hungry"]


def _cold(rules: D20, changes: _Changes, eid: str, end: int, dice: Dice) -> list[str]:
    from aigm.rulesets.d20 import roll_under

    cold, lines = rules.pack.cold, []
    while (
        cold
        and (chill := changes[eid].get("cold"))
        and chill.get("next") is not None  # chilled by a spell, not exposed (#419)
        and chill["next"] <= end
    ):
        char, name = changes[eid], changes.name(eid)
        if char.get("dead"):
            break
        if char.get("hp", 0) == 0 and chill.get("failed"):
            changes.kill(eid, chill["next"])
            lines.append(f"{name} freezes to death")
            break
        nxt = {**chill, "next": chill["next"] + chill["every"]}
        if lasting.spared(char, "cold"):  # kept warm by a spell for now (issue #439)
            changes.set(eid, "cold", nxt)
            continue
        attribute, chance = rules._target(char, cold.skill, name, npc=True)
        banes = rules._condition_banes(char, attribute, cold.skill)
        boons = []
        if cold.blanket and not _carried(changes, eid, (cold.blanket,)):
            banes.append(f"no {cold.blanket}")
        if cold.fur and _carried(changes, eid, (cold.fur,)):
            boons.append(cold.fur)
        boons += treasure.item_boons(char, cold.skill, changes.found)  # D-137
        roll = roll_under(chance, boons, banes, dice, f"{name} {cold.skill} against the cold")
        if roll.success:
            changes.set(eid, "cold", nxt)
            continue
        hp = sum(dice.roll(*cold.hp, label=f"{name} cold HP"))
        wp = sum(dice.roll(*cold.wp, label=f"{name} cold WP"))
        changes.set(eid, "hp", max(0, char.get("hp", 0) - hp))
        changes.set(eid, "wp", max(0, char.get("wp", 0) - wp))
        changes.set(eid, "cold", {**nxt, "failed": True})
        lines.append(f"{name} suffers from the cold")
    return lines
