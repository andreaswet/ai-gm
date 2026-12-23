"""Falling and water (issue #364, D-095).

The GM names a fall's height or who is in, under or out of the water; code rolls the
damage, the swimming and breath rolls, and keeps ``in_water`` on the sheet.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from aigm.dice import Dice
from aigm.ruleset import JSON, Action, IntentError, Resolution
from aigm.rulesets.d20 import lasting, treasure

if TYPE_CHECKING:
    from aigm.rulesets.d20 import D20, _Changes

SAFE = "water_safe"
"""Sheet entry: an ability keeps this character safe from the water until the next upkeep."""
FIELDS = ("in_water", SAFE)
WATER = ("out", "in", "under")


@dataclass(frozen=True)
class Falling:
    meters: int
    """Meters of height for each damage die; a lower fall does nothing."""
    sides: int
    skill: str
    """The skill whose success halves the dice, rounded up."""


@dataclass(frozen=True)
class Water:
    skill: str
    """The skill rolled to stay afloat."""
    heavy: tuple[str, ...]
    """Armor that gives a bane on that roll, and makes it due every round."""
    drowning: tuple[int, int]
    """Damage dice each round for someone out of breath under water."""


def read_falling(raw: Any, skills: dict[str, str]) -> Falling | None:
    if raw is None:
        return None
    if not isinstance(raw, dict) or raw.get("skill") not in skills:
        raise ValueError("falling.skill must be a skill")
    meters, sides = raw.get("meters"), raw.get("sides")
    if type(meters) is not int or type(sides) is not int or meters < 1 or sides < 1:
        raise ValueError("falling.meters and falling.sides must be whole numbers")
    return Falling(meters, sides, raw["skill"])


def read_water(raw: Any, skills: dict[str, str], armor: dict[str, Any]) -> Water | None:
    from aigm.rulesets.d20.pack import _dice_pair

    if raw is None:
        return None
    if not isinstance(raw, dict) or raw.get("skill") not in skills:
        raise ValueError("water.skill must be a skill")
    heavy = raw.get("heavy", [])
    if not isinstance(heavy, list) or any(a not in armor for a in heavy):
        raise ValueError("water.heavy must list armor in the pack")
    return Water(raw["skill"], tuple(heavy), _dice_pair(raw.get("drowning"), "water.drowning"))


def action_specs(rules: D20) -> list[JSON]:
    from aigm.rulesets.d20.schema import _action_spec

    targets = {"type": "array", "items": {"type": "string"}, "description": "Exact IDs."}
    specs = []
    if rules.pack.falling is not None:
        specs.append(
            _action_spec(
                "fall",
                "As GM, call this when characters fall onto something hard: give the height "
                "of the fall in meters as the scene describes it.",
                {
                    "targets": targets,
                    "meters": {"type": "integer", "minimum": 0},
                    "reason": {"type": "string"},
                },
                "targets",
                "meters",
                "reason",
            )
        )
    if rules.pack.water is not None:
        specs.append(
            _action_spec(
                "water",
                "As GM, call this when characters go into deep water (in), dive or are dragged "
                "under the surface (under), or get out of it (out).",
                {"targets": targets, "where": {"enum": list(WATER)}, "reason": {"type": "string"}},
                "targets",
                "where",
                "reason",
            )
        )
    return specs


def resolve(rules: D20, action: Action, state: JSON, dice: Dice) -> Resolution:
    from aigm.rulesets.d20 import _Changes, _reason

    params = action.params
    targets = params.get("targets")
    if not isinstance(targets, list) or not targets:
        raise IntentError("name at least one character")
    targets = list(dict.fromkeys(rules._present(state, t, "target", ()) for t in targets))
    reason = _reason(params, "reason")
    changes = _Changes(state)
    if action.kind == "fall":
        meters = params.get("meters")
        if type(meters) is not int or meters < 0:
            raise IntentError("give the height of the fall in whole meters")
        rows = [fall(rules, state, changes, t, meters, dice, action.actor) for t in targets]
        lines = [f"A fall of {meters} m: {reason}", *(r["line"] for r in rows)]
        details: JSON = {"slip": [s for r in rows for s in r["slip"]]}
        if harm := [h for r in rows for h in r["harm"]]:
            details["harm"] = harm
        return Resolution(True, ". ".join(lines), changes.deltas, details)
    where = params.get("where")
    if where not in WATER or rules.pack.water is None:
        raise IntentError("say whether they are in, under or out of the water")
    lines = [reason]
    for eid in targets:
        name = changes.name(eid)
        if where == "out":
            changes.set(eid, "in_water", None)
            lines.append(f"{name} is out of the water")
        else:
            changes.set(eid, "in_water", {"under": where == "under", "fresh": True})
            lines.append(f"{name} is {'under' if where == 'under' else 'in'} the water")
    return Resolution(True, ". ".join(lines), changes.deltas)


def fall_dice(rules: D20, meters: int) -> int:
    """Damage dice for a fall of ``meters``: one per full step of height."""
    falling = rules.pack.falling
    assert falling is not None
    return meters // falling.meters


def fall(
    rules: D20, state: JSON, changes: _Changes, eid: str, meters: int, dice: Dice, actor: str
) -> JSON:
    """One character's fall: a skill roll halves the dice (rounded up); armor doesn't help."""
    from aigm.rulesets.d20 import roll_under

    falling = rules.pack.falling
    assert falling is not None
    char, name = changes[eid], changes.name(eid)
    out: JSON = {"slip": [], "harm": []}
    count = fall_dice(rules, meters)
    if count == 0 or char.get("dead"):
        return {**out, "line": f"{name} lands unhurt"}
    if spell := lasting.spared(char, "fall"):  # issue #439
        return {**out, "line": f"{name} drifts down gently ({spell}) and lands unhurt"}
    attribute, chance = rules._target(char, falling.skill, name, npc=True)
    banes = rules._condition_banes(char, attribute, falling.skill)
    boons = treasure.item_boons(char, falling.skill, changes.found)
    roll = roll_under(chance, boons, banes, dice, f"{name} {falling.skill} to land well")
    out["slip"].append([name, f"{falling.skill} {roll.kept} against {chance}"])
    if roll.success:
        count = (count + 1) // 2
    if (ability := _ability(rules, char, "fall")) and (spent := min(count, char.get("wp", 0))):
        count -= spent  # each WP takes off a die (D-093)
        changes.set(eid, "wp", char["wp"] - spent)
        out["slip"].append([name, f"{ability.name}: {spent} WP, {spent} fewer dice"])
    damage = sum(dice.roll(count, falling.sides, label=f"{name} fall damage"))
    out["slip"].append([name, f"{damage} fall damage"])
    pc = eid in state.get("party", []) or eid == actor or char.get("companion") is True
    rules._hurt(changes, eid, damage, pc, True, out["harm"])
    landed = "lands well, " if roll.success else ""
    return {**out, "line": f"{name} {landed}takes {damage} damage"}


def _ability(rules: D20, char: JSON, effect: str):  # noqa: ANN202 - an Ability or None
    from aigm.rulesets.d20 import abilities

    return next((a for a in abilities.held(rules.pack.abilities, char) if a.effect == effect), None)


def _wet(char: JSON) -> bool:
    """In the water and not kept safe from it by an ability this round, nor a swimmer."""
    return bool(char.get("in_water")) and not char.get(SAFE) and not char.get("swim")


def movement(rules: D20, char: JSON, meters: int) -> int:
    """Half movement in water, unless an ability keeps it full."""
    return meters // 2 if _wet(char) and not _ability(rules, char, "water") else meters


def melee_banes(char: JSON) -> list[str]:
    return ["fighting in water"] if _wet(char) else []


def no_shooting(char: JSON) -> bool:
    return _wet(char)


def _heavy(rules: D20, char: JSON) -> bool:
    water = rules.pack.water
    return water is not None and char.get("armor") in water.heavy


def _swim(rules: D20, changes: _Changes, eid: str, dice: Dice) -> bool:
    """A roll to stay afloat; a bane in heavy armor."""
    from aigm.rulesets.d20 import roll_under

    water = rules.pack.water
    assert water is not None
    char, name = changes[eid], changes.name(eid)
    attribute, chance = rules._target(char, water.skill, name, npc=True)
    banes = rules._condition_banes(char, attribute, water.skill)
    if _heavy(rules, char):
        banes.append("heavy armor")
    boons = [ability.name] if (ability := _ability(rules, char, "water")) else []
    boons += treasure.item_boons(char, water.skill, changes.found)  # D-137
    return roll_under(chance, boons, banes, dice, f"{name} {water.skill} to stay afloat").success


def upkeep(rules: D20, state: JSON, changes: _Changes, dice: Dice, harm: list[JSON]) -> list[str]:
    """Each turn (each round in a fight): under water, a breath roll and drowning; afloat in
    heavy armor, a roll to stay up."""
    from aigm.rulesets.d20 import roll_under

    water = rules.pack.water
    lines: list[str] = []
    if water is None:
        return lines
    for eid in state["entities"]:
        wet = changes[eid].get("in_water")
        if changes[eid].get(SAFE):  # an ability kept them safe for this turn or round
            changes.set(eid, SAFE, False)
            continue
        if not wet or changes[eid].get("dead"):
            continue
        char, name = changes[eid], changes.name(eid)
        if wet.get("fresh"):
            changes.set(eid, "in_water", {**wet, "fresh": False})
            continue
        if not wet.get("under"):
            if _heavy(rules, char) and not _swim(rules, changes, eid, dice):
                changes.set(eid, "in_water", {**wet, "under": True})
                lines.append(f"{name} is dragged under by their armor")
            continue
        if not wet.get("drowning"):
            attribute, chance = rules._target(char, rules.pack.hp_attribute, name, npc=True)
            banes = rules._condition_banes(char, attribute)
            if roll_under(chance, [], banes, dice, f"{name} holds their breath").success:
                continue
            changes.set(eid, "in_water", {**wet, "drowning": True})
        damage = sum(dice.roll(*water.drowning, label=f"{name} drowning"))
        pc = eid in state.get("party", []) or changes[eid].get("companion") is True
        rules._hurt(changes, eid, damage, pc, True, harm)
        lines.append(f"{name} is drowning")
    return lines


def elapse(rules: D20, state: JSON, changes: _Changes, rounds: int, dice: Dice) -> list[str]:
    """A roll to stay afloat for each stretch spent in the water; a failure goes under."""
    from aigm.rulesets.d20 import STRETCH

    lines: list[str] = []
    if rules.pack.water is None or rounds < STRETCH:
        return lines
    for eid in state["entities"]:
        wet = changes[eid].get("in_water")
        if not wet or wet.get("under") or changes[eid].get("dead"):
            continue
        for _ in range(rounds // STRETCH):
            if not _swim(rules, changes, eid, dice):
                changes.set(eid, "in_water", {**wet, "under": True})
                lines.append(f"{changes.name(eid)} tires and goes under")
                break
    return lines


def drowning(char: JSON) -> bool:
    """At 0 HP while drowning only failed death rolls count."""
    return bool((char.get("in_water") or {}).get("drowning"))
