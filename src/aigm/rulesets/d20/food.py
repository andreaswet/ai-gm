"""Food in the wild: hunting, fishing, gathering, cooking and slaughtering (issue #375).

The pack's ``[food]`` table names the items and numbers; code runs the rolls. Hunting,
fishing, gathering and cooking each take a shift with no travel. Hunting needs a ranged
weapon or a trap item: a tracking roll finds an animal on the pack's table, and a second
roll (the weapon's skill, or the tracking skill with a trap) kills it. Raw meat comes as the
``raw_meat`` item; the hunger rules decide what eating it raw does.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from aigm.core.names import entity_title
from aigm.ruleset import JSON, Action, IntentError, Resolution
from aigm.rulesets.d20 import treasure

if TYPE_CHECKING:
    from aigm.dice import Dice
    from aigm.rulesets.d20 import D20, _Changes

KINDS = ("hunt", "fish", "gather", "cook", "slaughter")


@dataclass(frozen=True)
class Animal:
    name: str
    rations: tuple[int, int]
    """Dice of raw meat rations, such as [1, 1] for one."""
    trap: bool = True
    """Whether a trap can catch it."""
    attacks: bool = False
    """It turns on the hunter when the hunt fails."""


@dataclass(frozen=True)
class Food:
    skill: str
    """Tracking, gathering and cooking."""
    ration: str
    """The cooked or ordinary ration item."""
    raw_meat: str
    plants: str
    """The item gathered plants come as."""
    gather: tuple[int, int]
    animals: tuple[Animal, ...]
    traps: dict[str, bool] = field(default_factory=dict)
    """Trap items, and whether one is used up."""
    fishing: dict[str, tuple[int, int]] = field(default_factory=dict)
    """Fishing items and the dice of rations they catch."""
    cook_most: int = 10
    kitchen: tuple[str, ...] = ()
    """Items that give a boon when cooking."""
    bane_season: str | None = None
    boon_season: str | None = None
    seasons: tuple[str, ...] = ()
    raw_disease: str | None = None
    """The disease eating raw meat or fish risks (from ``[diseases]``)."""
    skills: dict[str, str] = field(default_factory=dict)
    """A skill per activity (``hunt``, ``fish``, ``gather``, ``cook``), over ``skill``."""

    def skill_for(self, how: str) -> str:
        return self.skills.get(how, self.skill)


def _dice(value: object, where: str) -> tuple[int, int]:
    if not (
        isinstance(value, list) and len(value) == 2 and all(type(n) is int and n > 0 for n in value)
    ):
        raise ValueError(f"{where} needs [dice, sides]")
    return value[0], value[1]


def read(raw: object, skills: dict[str, str]) -> Food | None:
    if raw is None:
        return None
    if not isinstance(raw, dict) or raw.get("skill") not in skills:
        raise ValueError("food.skill must come from the skill list")
    for key in ("ration", "raw_meat", "plants"):
        if not isinstance(raw.get(key), str):
            raise ValueError(f"food.{key} must name an item")
    rows = raw.get("animals")
    if not isinstance(rows, list) or not rows:
        raise ValueError("food.animals needs a list of rows")
    animals = []
    for n, row in enumerate(rows, 1):
        if not isinstance(row, dict) or not isinstance(row.get("name"), str):
            raise ValueError(f"food.animals {n} needs a name")
        animals.append(
            Animal(
                row["name"],
                _dice(row.get("rations"), f"food.animals {n} rations"),
                row.get("trap", True) is True,
                row.get("attacks") is True,
            )
        )
    traps = raw.get("traps") or {}
    if not isinstance(traps, dict):
        raise ValueError("food.traps maps trap items to whether one is used up")
    seasons = tuple(raw.get("seasons") or ())
    for key in ("bane_season", "boon_season"):
        if raw.get(key) is not None and raw[key] not in seasons:
            raise ValueError(f"food.{key} must be one of food.seasons")
    per = raw.get("skills") or {}
    if not isinstance(per, dict) or any(
        k not in KINDS[:4] or v not in skills for k, v in per.items()
    ):
        raise ValueError("food.skills maps hunt, fish, gather or cook to a skill from the list")
    most = raw.get("cook_most", 10)
    if type(most) is not int or most < 1:
        raise ValueError("food.cook_most must be a positive whole number")
    return Food(
        skill=raw["skill"],
        ration=raw["ration"],
        raw_meat=raw["raw_meat"],
        plants=raw["plants"],
        gather=_dice(raw.get("gather"), "food.gather"),
        animals=tuple(animals),
        traps={k: v is True for k, v in traps.items()},
        fishing={k: _dice(v, f"food.fishing.{k}") for k, v in (raw.get("fishing") or {}).items()},
        cook_most=most,
        kitchen=tuple(raw.get("kitchen") or ()),
        bane_season=raw.get("bane_season"),
        boon_season=raw.get("boon_season"),
        seasons=seasons,
        raw_disease=raw.get("raw_disease"),
        skills=dict(per),
    )


def action_specs(rules: D20) -> list[JSON]:
    rule = rules.pack.food
    if rule is None:
        return []
    return [
        {
            "description": "Outside a fight: spend a shift hunting, fishing, gathering wild "
            "plants or cooking (no travel that shift), or slaughter a food animal the actor "
            "has. Code checks the gear and rolls.",
            "properties": {
                "kind": {"const": "forage"},
                "params": {
                    "properties": {
                        "how": {"enum": list(KINDS)},
                        "season": {
                            "enum": list(rule.seasons),
                            "description": "For gathering: the season now.",
                        },
                        "kitchen": {
                            "type": "boolean",
                            "description": "For cooking: in a proper kitchen.",
                        },
                        "animal": {"type": "string", "description": "For slaughter: the item."},
                        **_cook_field(rules),
                    },
                    "required": ["how"],
                },
            },
        }
    ]


def _cook_field(rules: D20) -> JSON:
    names = [n for n, a in rules.pack.abilities.items() if a.effect == "cook"]
    if not names:
        return {}
    return {
        "abilities": {
            "type": "array",
            "items": {"enum": names},
            "description": "For cooking: an ability the player says they use, if any.",
        }
    }


def _cook_ability(rules: D20, char: JSON, params: JSON, name: str):  # noqa: ANN202
    """The ``cook`` ability the cooking names (D-093), checked against the sheet and WP."""
    from aigm.rulesets.d20 import abilities

    used = abilities.pick(rules.pack.abilities, char, params.get("abilities"), name)
    if not used:
        return None
    if len(used) > 1 or used[0].effect != "cook":
        raise IntentError(f"{used[0].name} doesn't change cooking")
    if short := abilities.wp_short(char, used[0].wp, used[0].name):
        raise IntentError(short)
    return used[0]


def _items(char: JSON) -> dict[str, int]:
    held = char.get("items")
    return (
        {k: n for k, n in held.items() if type(n) is int and n > 0}
        if isinstance(held, dict)
        else {}
    )


def _key(items: dict[str, int], name: str) -> str | None:
    return next((k for k in items if k.lower() == name.lower()), None)


def resolve(rules: D20, action: Action, state: JSON, dice: Dice) -> Resolution:
    from aigm.rulesets.d20 import SHIFT, STRETCH, _Changes, abilities, roll_under

    rule = rules.pack.food
    if rule is None:
        raise IntentError("this rules pack has no food rules")
    rules._outside_fight(action, state)
    how = action.params.get("how")
    if how not in KINDS:
        raise IntentError(f"say how: {', '.join(KINDS)}")
    changes = _Changes(state)
    actor = action.actor
    char = changes[actor]
    name = entity_title(char) or actor
    items = _items(char)
    slip: list[list[str]] = []
    kept: list[int] = []  # each roll's die, for the threat's setback (D-187)
    gained: dict[str, int] = {}

    def roll(skill: str, boons: list[str], banes: list[str], what: str):  # noqa: ANN202
        attribute, chance = rules._target(char, skill, name)
        banes = [*banes, *rules._condition_banes(char, attribute, skill)]
        boons = [*boons, *treasure.item_boons(char, skill, changes.found)]  # D-137
        result = roll_under(chance, boons, banes, dice, f"{name} {skill} {what}")
        slip.extend([["Boon", b] for b in boons] + [["Bane", b] for b in banes])
        slip.append([name, f"{skill} {result.kept} against {chance} {what}"])
        kept.append(result.kept)
        return result

    def got(item: str, sides: tuple[int, int], label: str) -> int:
        count = sum(dice.roll(*sides, label=label))
        gained[item] = gained.get(item, 0) + count
        return count

    lines: list[str] = []
    details_extra: JSON = {}
    success = True
    if how != "cook" and action.params.get("abilities"):
        raise IntentError("abilities go with cooking only")
    if how == "slaughter":
        animal = _key(items, str(action.params.get("animal") or ""))
        food = rules.pack.items.get(animal) if animal else None
        if animal is None or food is None or food.slaughter is None:
            raise IntentError(f"{name} has no food animal by that name")
        items[animal] -= 1
        count = got(rule.raw_meat, food.slaughter, f"{animal} rations")
        lines.append(f"{name} slaughters the {animal}: {count} {rule.raw_meat}")
        time = STRETCH
    elif how == "fish":
        gear = next((g for g in rule.fishing if _key(items, g)), None)
        if gear is None:
            raise IntentError(f"{name} has nothing to fish with")
        result = roll(rule.skill_for("fish"), [], [], "to fish")
        success = result.success
        if success:
            count = got(rule.raw_meat, rule.fishing[gear], "fish caught")
            lines.append(f"{name} catches {count} {rule.raw_meat} with the {gear}")
        else:
            lines.append(f"{name} catches nothing")
        time = SHIFT
    elif how == "gather":
        season = action.params.get("season")
        boons = [f"{season}"] if season and season == rule.boon_season else []
        banes = [f"{season}"] if season and season == rule.bane_season else []
        result = roll(rule.skill_for("gather"), boons, banes, "to gather food")
        success = result.success
        if success:
            count = got(rule.plants, rule.gather, "plants gathered")
            lines.append(f"{name} gathers {count} {rule.plants}")
        else:
            lines.append(f"{name} finds nothing to eat")
        time = SHIFT
    elif how == "cook":
        raw = _key(items, rule.raw_meat)
        if raw is None:
            raise IntentError(f"{name} has nothing raw to cook")
        kitchen = action.params.get("kitchen") is True
        boons = ["a kitchen"] if kitchen else [k for k in rule.kitchen if _key(items, k)][:1]
        count = items[raw] if kitchen else min(items[raw], rule.cook_most)
        chef = _cook_ability(rules, char, action.params, name)
        if chef is not None:
            success = True
            slip.append([name, f"{chef.name}: cooks without a roll"])
            if chef.wp:
                changes.set(actor, "wp", char["wp"] - chef.wp)
            details_extra.update(abilities=abilities.record([chef]), ability_user=name)
        else:
            success = roll(rule.skill_for("cook"), boons, [], "to cook").success
        if success:
            items[raw] -= count
            gained[rule.ration] = count
            lines.append(f"{name} cooks {count} {rule.raw_meat} into {rule.ration}")
        else:
            lines.append(f"{name}'s cooking fails: the food is still raw")
        time = SHIFT
    else:
        lines, success = _hunt(rules, rule, char, name, items, roll, got, dice)
        time = SHIFT
    for item, count in gained.items():
        key = _key(items, item) or item
        items[key] = items.get(key, 0) + count
    if items != _items(char):
        changes.set(actor, "items", {k: n for k, n in items.items() if n > 0})
    details: JSON = {"slip": slip, **details_extra, **({"rolled": kept} if kept else {})}
    details.update(rules._elapse(state, changes, time, dice, actor))
    return Resolution(success, ". ".join(lines), changes.deltas, details)


def _hunt(rules, rule, char, name, items, roll, got, dice):  # noqa: ANN001, ANN202
    weapons = [char.get("weapon"), *(char.get("at_hand") or []), *items]
    bow = next(
        (
            w
            for w in weapons
            if w in rules.pack.weapons
            and (rules.pack.weapons[w].range or rules.pack.weapons[w].thrown)
        ),
        None,
    )
    trap = next((t for t in rule.traps if _key(items, t)), None)
    if bow is None and trap is None:
        raise IntentError(f"{name} needs a ranged weapon or a trap to hunt")
    track = roll(rule.skill_for("hunt"), [], [], "to track game")
    if not track.success:
        return [f"{name} finds no game"], False
    (n,) = dice.roll(1, len(rule.animals), label="game animal")
    animal = rule.animals[n - 1]
    if bow is not None:  # a weapon if there is one, else the trap
        skill, tool = rules.pack.weapons[bow].skill, bow
    elif animal.trap:
        skill, tool = rule.skill_for("hunt"), trap
    else:
        return [f"{name} finds a {animal.name}, but no trap can take it"], False
    kill = roll(skill, [], [], f"to take the {animal.name}")
    lines = [f"{name} tracks a {animal.name}"]
    if tool == trap and rule.traps.get(trap):
        key = _key(items, trap)
        items[key] -= 1
        lines.append(f"the {trap} is used up")
    if not kill.success:
        lines.append(f"the {animal.name} gets away")
        if animal.attacks:
            lines.append(f"the {animal.name} turns and attacks {name}: the GM starts the fight")
        return lines, False
    count = got(rule.raw_meat, animal.rations, f"{animal.name} rations")
    lines.append(f"{name} takes it with the {tool}: {count} {rule.raw_meat}")
    return lines, True


def cook_now(rules: D20, changes: _Changes, eid: str) -> str:
    """Cooking by magic (issue #439): no roll and no shift, as much raw food as a cook
    handles outside a kitchen."""
    rule, name = rules.pack.food, changes.name(eid)
    if rule is None:
        raise IntentError("this rules pack has no food rules")
    items = _items(changes[eid])
    raw = _key(items, rule.raw_meat)
    if raw is None:
        raise IntentError(f"{name} has nothing raw to cook")
    count = min(items[raw], rule.cook_most)
    items[raw] -= count
    key = _key(items, rule.ration) or rule.ration
    items[key] = items.get(key, 0) + count
    changes.set(eid, "items", {k: n for k, n in items.items() if n > 0})
    return f"{name} cooks {count} {rule.raw_meat} into {rule.ration} at once"


def daily(rules: D20, state: JSON, changes: _Changes, rounds: int, dice: Dice) -> list[str]:
    """Each new day, animals that give something daily, such as milk, give it (ch6-63)."""
    from aigm.rulesets.d20 import DAY

    days = (changes.clock + rounds) // DAY - changes.clock // DAY
    lines: list[str] = []
    if days <= 0:
        return lines
    for eid, before in state["entities"].items():
        held = before.get("items")
        if not isinstance(held, dict):
            continue
        gains: dict[str, int] = {}
        for k, n in held.items():
            rule = rules.pack.items.get(k)
            if type(n) is not int or n <= 0 or rule is None or rule.daily is None:
                continue
            item, count, sides = rule.daily
            more = count * n * days
            if sides > 1:
                more = sum(dice.roll(more, sides, label=f"{k} gives {item}"))
            gains[item] = gains.get(item, 0) + more
        if gains:
            items = dict(changes[eid].get("items") or {})
            for item, more in gains.items():
                items[item] = items.get(item, 0) + more
            changes.set(eid, "items", items)
            lines += [f"{changes.name(eid)} gets {n} {item}" for item, n in gains.items()]
    return lines
