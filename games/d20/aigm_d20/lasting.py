"""Spells that last, resisted spells, dispels and reaction spells (D-101, issue #386).

A lasting spell is an entry in the target's ``lasting`` list: the spell, its effect and
power, the caster, and ``until`` on the game clock (``None`` for concentration or for good).
Code reads the entries for armor, movement, boons, unarmed dice, wards and holds."""

from __future__ import annotations

from typing import TYPE_CHECKING

from aigm.ruleset import JSON, Action, IntentError, Resolution, StateDelta
from aigm_d20 import magic, treasure
from aigm_d20.finds import in_use
from aigm_d20.magic import Spell

if TYPE_CHECKING:
    from aigm.dice import Dice
    from aigm_d20 import D20, D20Roll, _Changes

LASTING = "lasting"
"""Sheet entry: the spells running on a character."""
KEEPS = ("hold", "boost", "ward")
"""Effects kept as an entry while they last."""
STUNNED = "stunned"
"""Fight entry: those who lose their turn next round (a control spell)."""


def entries(char: JSON) -> list[JSON]:
    value = char.get(LASTING)
    return [e for e in value if isinstance(e, dict)] if isinstance(value, list) else []


def running(char: JSON) -> list[JSON]:
    """The spells working on the character: cast ones and those bound into what they wield
    or wear (D-140). Only cast ones are kept on the sheet, so writers use ``entries``."""
    return entries(char) + bound(char)


def until(spell: Spell, clock: int) -> int | None:
    """When the spell ends on the clock; ``None`` for concentration or for good."""
    from aigm_d20 import ACTIVITY_TIME, ROUND

    if spell.duration in ("concentration", "permanent"):
        return None
    return clock + ACTIVITY_TIME.get(spell.duration, ROUND)


def level_reasons(power: int, name: str) -> tuple[list[str], list[str]]:
    """A roll against a spell: a boon against power level 1, a bane against level 3 and up."""
    if power <= 1:
        return [f"{name} is weak"], []
    if power >= 3:
        return [], [f"{name} is strong"]
    return [], []


def boost_total(char: JSON, kind: str) -> int:
    """What running boosts of ``kind`` add, leaving out armor that doesn't stack."""
    return sum(
        e.get("base", 0) + e["amount"] * e["power"]
        for e in running(char)
        if e.get("boost") == kind and not e.get("instead")
    )


def armor(char: JSON, worn: int) -> int:
    """Armor with running spells: stacking boosts add to ``worn``; a boost that doesn't
    stack counts only when it is higher (issue #419)."""
    alone = [
        e.get("base", 0) + e["amount"] * e["power"]
        for e in running(char)
        if e.get("boost") == "armor" and e.get("instead")
    ]
    return max([worn, *alone]) + boost_total(char, "armor")


def movement(char: JSON, own: int) -> int:
    """Movement with running spells: added meters, then doubled by a ``double`` boost."""
    meters = own + boost_total(char, "movement")
    doubled = any(e.get("boost") == "movement" and e.get("double") for e in running(char))
    return meters * 2 if doubled else meters


def spared(char: JSON, what: str) -> str | None:
    """The running spell that keeps the character safe from ``what`` (a fall or the cold),
    or ``None`` (issue #439)."""
    return next(
        (e["spell"] for e in running(char) if e.get("boost") == "spare" and what in e["spares"]),
        None,
    )


def dragon(char: JSON, weapon: str | None) -> int:
    """The highest roll that counts as a dragon with ``weapon``: 1, or more while a
    ``dragon`` boost runs on it (issue #419)."""
    return max(
        (
            1 + e["power"]
            for e in running(char)
            if e.get("boost") == "dragon" and weapon and e.get("weapon") == weapon
        ),
        default=1,
    )


def boons(char: JSON, skill: str) -> list[str]:
    """The boons running spells give a roll of ``skill``."""
    return [e["spell"] for e in running(char) if e.get("boost") == "boon" and skill in e["boosts"]]


def unarmed(char: JSON, dice: Dice, name: str, by: str | None = None) -> int:
    """Extra damage on an unarmed hit from a running spell."""
    total = 0
    for e in running(char):
        if e.get("boost") == "unarmed":
            count, sides = e["dice"]
            total += sum(
                dice.roll(count + e["power"] - 1, sides, label=f"{name} {e['spell']}", by=by)
            )
    return total


def ward(char: JSON) -> int:
    """How much a running ward lowers the power of a spell cast at the character."""
    return max((e["power"] for e in running(char) if e["effect"] == "ward"), default=0)


def held(char: JSON) -> JSON | None:
    return next((e for e in running(char) if e["effect"] == "hold"), None)


def make_entry(spell: Spell, power: int, caster: str, end: int | None) -> JSON:
    """A running spell's entry on its target's sheet."""
    entry: JSON = {
        "spell": spell.name,
        "effect": spell.effect,
        "power": power,
        "caster": caster,
        "until": end,
        **({"concentration": True} if spell.duration == "concentration" else {}),
    }
    if spell.effect == "boost":
        entry.update(boost=spell.boost, amount=spell.amount, boosts=list(spell.boosts))
        if spell.dice:
            entry["dice"] = list(spell.dice)
        entry.update({k: True for k in ("instead", "double") if getattr(spell, k)})
        if spell.base:
            entry["base"] = spell.base
        if spell.spares:
            entry["spares"] = list(spell.spares)
    if spell.effect == "hold":
        entry.update(skill=spell.skill, escape=spell.escape)
    return entry


def bound(char: JSON) -> list[JSON]:
    """Spells bound for good into a special find in the character's slots (D-140): they
    run while it is wielded or worn."""
    return [
        e["entry"]
        for row in in_use(char).values()
        for e in row.get("powers") or []
        if isinstance(e, dict) and isinstance(e.get("entry"), dict)
    ]


def land(
    rules: D20,
    spell: Spell,
    changes: _Changes,
    caster: str,
    eid: str,
    power: int,
    fight: JSON | None,
    dice: Dice,
    row: JSON,
    pc: bool,
) -> JSON | None:
    """A lasting, resisted or dispel spell takes hold on ``eid``. Fills ``row`` for the
    narrator and returns the fight, which a control spell changes."""
    char = changes[eid]
    if spell.effect == "dispel":
        row.update(_dispel(changes, eid, power, spell))
        return fight
    if spell.effect == "resist":
        return _resisted(rules, spell, changes, caster, eid, power, fight, dice, row, pc)
    entry = make_entry(spell, power, caster, until(spell, changes.clock))
    if spell.effect == "boost" and spell.boost == "dragon":
        weapon = char.get("weapon")
        if not isinstance(weapon, str) or weapon == rules.pack.unarmed:
            row["note"] = f"{changes.name(eid)} holds no weapon for {spell.name}"
            return fight
        entry["weapon"] = weapon
    if spell.effect == "hold":
        row["held"] = True
    kept = [e for e in entries(char) if not (e["spell"] == spell.name and e["caster"] == caster)]
    changes.set(eid, LASTING, [*kept, entry])
    row["lasting"] = spell.duration
    return fight


def _resisted(
    rules: D20,
    spell: Spell,
    changes: _Changes,
    caster: str,
    eid: str,
    power: int,
    fight: JSON | None,
    dice: Dice,
    row: JSON,
    pc: bool,
) -> JSON | None:
    """The target rolls the WP attribute against a sleep or control spell."""
    char, name = changes[eid], changes.name(eid)
    roll = _roll(rules, char, name, rules.pack.wp_attribute, power, spell.name, dice, pc, by=eid)
    row["test"] = {"skill": rules.pack.wp_attribute, "roll": roll.kept, "target": roll.target}
    if roll.success:
        row["resisted"] = True
        if spell.resist == "sleep" and spell.condition:
            if spell.condition not in char.get("conditions", []):
                changes.deltas.append(StateDelta("add", eid, "conditions", spell.condition))
            row["condition"] = spell.condition
        return fight
    if spell.resist == "sleep":
        changes.set(
            eid,
            "asleep",
            {
                "until": until(spell, changes.clock),
                "spell": spell.name,
                "power": power,
                "caster": caster,
                **({"concentration": True} if spell.duration == "concentration" else {}),
            },
        )
        row["asleep"] = True
        return fight
    row["controlled"] = True
    if fight is None:
        return fight
    if eid in fight.get("acted", []) or eid in fight.get("reacted", []):
        return {**fight, STUNNED: [*fight.get(STUNNED, []), eid]}
    return {**fight, "reacted": [*fight.get("reacted", []), eid]}


def _roll(
    rules: D20,
    char: JSON,
    name: str,
    skill: str,
    power: int,
    spell: str,
    dice: Dice,
    party: bool,
    extra: list[str] | None = None,
    by: str | None = None,
) -> D20Roll:
    from aigm_d20 import roll_under

    attribute, chance = rules._target(char, skill, name, npc=not party)
    boon, bane = level_reasons(power, spell)
    banes = rules._condition_banes(char, attribute, skill) + bane
    return roll_under(chance, [*boon, *(extra or [])], banes, dice, f"{name} {skill} roll", by=by)


def _dispel(changes: _Changes, eid: str, power: int, spell: Spell) -> JSON:
    """End the strongest running spell on ``eid`` no stronger than the dispel."""
    char = changes[eid]
    running = [e for e in entries(char) if e["power"] <= power]
    sleep = char.get("asleep") or {}
    if sleep.get("spell") and sleep.get("power", 0) <= power:
        running.append({"spell": sleep["spell"], "power": sleep["power"], "effect": "sleep"})
    curses = [c for c in char.get("curses", []) if isinstance(c, dict) and c.get("dispel")]
    if curses:  # a monster's curse, as a level 1 spell (D-113)
        running.append({"spell": curses[0]["text"], "power": 1, "effect": "curse"})
    if not running:
        return {"note": f"{spell.name} finds no spell it can end"}
    strongest = max(running, key=lambda e: e["power"])
    if strongest["effect"] == "curse":
        changes.set(eid, "curses", [c for c in char["curses"] if c is not curses[0]])
    elif strongest["effect"] == "sleep":
        changes.set(eid, "asleep", None)
    else:
        changes.set(eid, LASTING, [e for e in entries(char) if e is not strongest])
    return {"dispelled": strongest["spell"]}


def end_concentration(changes: _Changes, caster: str, keep: list[JSON] | None = None) -> list[str]:
    """The caster's concentration breaks: every spell they hold by it ends, except ``keep``."""
    from aigm_d20 import arcana

    lines: list[str] = arcana.expire(changes, 0, caster)
    keep = keep or []
    for eid in list(changes._entities):
        char = changes._copies.get(eid) or changes._entities[eid]
        mine = [
            e
            for e in entries(char)
            if e.get("concentration") and e["caster"] == caster and e not in keep
        ]
        if mine:
            changes.set(eid, LASTING, [e for e in entries(changes[eid]) if e not in mine])
            lines += [f"{e['spell']} on {changes.name(eid)} ends" for e in mine]
        sleep = char.get("asleep") or {}
        if sleep.get("concentration") and sleep.get("caster") == caster and sleep not in keep:
            changes.set(eid, "asleep", None)
            lines.append(f"{changes.name(eid)} wakes from {sleep['spell']}")
    return lines


def concentrating(state: JSON, caster: str) -> list[JSON]:
    """What ``caster`` keeps going by concentration now."""
    out = []
    for char in state["entities"].values():
        out += [e for e in entries(char) if e.get("concentration") and e["caster"] == caster]
        sleep = char.get("asleep") or {}
        if sleep.get("concentration") and sleep.get("caster") == caster:
            out.append(sleep)
    return out


def after_action(
    rules: D20, action: Action, state: JSON, before: list[JSON], result: Resolution
) -> Resolution:
    """Another action breaks the caster's concentration on what was running before it."""
    from aigm_d20 import _applied, _Changes

    if not before or result.details.get("free_cast") or result.details.get("refused"):
        return result
    now = _applied(state, list(result.deltas))
    changes = _Changes(now)
    current = concentrating(now, action.actor)
    lines = end_concentration(changes, action.actor, [e for e in current if e not in before])
    if not lines:
        return result
    details = {**result.details, "concentration_lost": lines}
    return Resolution(result.success, result.summary, [*result.deltas, *changes.deltas], details)


def expire(
    rules: D20, changes: _Changes, end: int, rounds: int, dice: Dice, party: list[str]
) -> list[str]:
    """Spells whose time is up end; a hold that is fought off each turn gets its roll."""
    from aigm_d20 import ROUND, arcana

    lines: list[str] = arcana.expire(changes, end)
    for eid in list(changes._entities):
        running = entries(changes._copies.get(eid) or changes._entities[eid])
        if not running:
            continue
        char, name = changes[eid], changes.name(eid)
        kept = []
        for e in running:
            if e.get("until") is not None and e["until"] <= end:
                lines.append(f"{e['spell']} on {name} ends")
                continue
            if e["effect"] == "hold" and e.get("escape") == "turn" and rounds <= ROUND:
                roll = _roll(
                    rules, char, name, e["skill"], e["power"], e["spell"], dice,
                    eid in party, by=eid)  # fmt: skip
                if roll.success:
                    lines.append(f"{name} breaks free of {e['spell']}")
                    continue
            kept.append(e)
        if kept != running:
            changes.set(eid, LASTING, kept)
    return lines


def break_free(rules: D20, action: Action, state: JSON, dice: Dice) -> Resolution:
    """A held character rolls to break free, as their action; a helper gives a boon."""
    from aigm_d20 import _Changes

    changes = _Changes(state)
    char, name = changes[action.actor], changes.name(action.actor)
    hold = held(char)
    if hold is None:
        raise IntentError(f"{name} isn't held")
    extra = []
    helper = action.params.get("helper")
    if isinstance(helper, str) and helper in (state.get("scene") or {}).get("present", []):
        extra.append(f"help from {changes.name(helper)}")
    roll = _roll(
        rules, char, name, hold["skill"], hold["power"], hold["spell"], dice,
        action.actor in (state.get("party") or []), extra, by=action.actor)  # fmt: skip
    harm: list[JSON] = []
    hurt = ""
    if roll.success:
        changes.set(action.actor, LASTING, [e for e in entries(char) if e is not hold])
    elif hold.get("damage"):  # a monster's grip hurts on a failed try (D-111)
        damage = sum(dice.roll(*hold["damage"], label=f"{name} crushed"))
        rules._hurt(changes, action.actor, damage, True, True, harm)
        hurt = f", and takes {damage} damage"
    summary = (
        f"{name} tries to break free of {hold['spell']}: "
        f"{'free' if roll.success else 'still held'} (rolled {roll.kept} against {roll.target})"
        f"{hurt}"
    )
    slip = [["Bane", b] for b in roll.banes]
    slip.append(["Roll", f"{hold['skill']} {roll.kept} against {roll.target}"])
    return Resolution(
        roll.success,
        summary,
        changes.deltas,
        {
            "skill": hold["skill"],
            "roll": roll.kept,
            "target": roll.target,
            "slip": slip,
            **({"harm": harm} if harm else {}),
        },
    )


def protect_choices(
    rules: D20, char: JSON, eid: str, state: JSON, whom: str, magical: bool = False
) -> list[JSON]:
    """Reaction spells for the defence pause: id, label, hint, options (power levels the
    caster can pay for) and reason. A ``protect`` spell softens any blow; a ``counter`` spell
    only a magical monster attack (issue #418)."""
    out = []
    for name in magic.known(char):
        spell = rules.pack.spells.get(name)
        if spell is None or spell.time != "reaction":
            continue
        if spell.effect != "protect" and not (magical and spell.effect == "counter"):
            continue
        reason, levels = reaction_levels(rules, char, eid, spell, state)
        what = "softens the blow" if spell.effect == "protect" else "weakens the magic"
        out.append(
            {
                "id": f"spell:{name}",
                "label": f"Cast {name}",
                "hint": f"{whom}{_costs(rules, spell, levels)}: a reaction spell that {what}. "
                "It doesn't use your action.",
                "options": tuple((str(p), f"Power {p}") for p in levels) if len(levels) > 1 else (),
                "reason": reason,
            }
        )
    return out


def reaction_levels(
    rules: D20, char: JSON, eid: str, spell: Spell, state: JSON
) -> tuple[str, list[int]]:
    """Why ``eid`` can't cast this reaction spell now, or ``""``, and the power levels it
    can pay for."""
    from aigm_d20 import casting

    pack = rules.pack
    assert pack.magic is not None
    try:
        casting.check(rules, eid, spell.name, state, grimoire=False)
    except IntentError as exc:
        return str(exc), []
    top = pack.magic.levels if spell.power else 1
    wp = char.get("wp", 0) if isinstance(char.get("wp"), int) else 0
    levels = [p for p in range(1, top + 1) if magic.cost(pack.magic, spell, p) <= wp]
    if not levels:
        return f"Needs {magic.cost(pack.magic, spell, 1)} WP.", []
    return "", levels


def _costs(rules: D20, spell: Spell, levels: list[int]) -> str:
    assert rules.pack.magic is not None
    costs = [magic.cost(rules.pack.magic, spell, p) for p in levels or [1]]
    return f"{costs[0]} WP" if len(costs) == 1 else f"{costs[0]}-{costs[-1]} WP"


def react(
    rules: D20, changes: _Changes, eid: str, name: str, power: int, dice: Dice, pc: bool
) -> JSON:
    """Cast a reaction spell (D-101): WP, then a school roll. A ``protect`` spell cuts the
    blow's damage by its dice, one more a level; a ``counter`` spell cuts by its power level
    (issue #418). Returns ``cut`` (0 when it fails) and ``slip``."""
    from aigm_d20 import roll_under

    pack, char, who = rules.pack, changes[eid], changes.name(eid)
    spell = pack.spells[name]
    assert pack.magic is not None
    power = power if spell.power and 1 <= power <= pack.magic.levels else 1
    cost = magic.cost(pack.magic, spell, power)
    if char.get("wp", 0) < cost:
        return {"cut": 0, "slip": [["Spell", f"{name}: not enough WP"]]}
    changes.set(eid, "wp", char.get("wp", 0) - cost)
    school = magic.school_of(pack.magic, spell, char.get("skills") or {})
    level = f" at power level {power}" if spell.power else ""
    slip = [["Spell", f"{who}: {name}{level}, {cost} WP"]]
    if school is not None and not spell.trick:
        attribute, chance = rules._target(char, school, who, npc=not pc)
        banes = rules._condition_banes(char, attribute, school)
        boons = treasure.item_boons(char, school, changes.found)
        roll = roll_under(chance, boons, banes, dice, f"{who} {school} roll", by=eid)
        slip.append(["Roll", f"{school} {roll.kept} against {chance}"])
        if not roll.success:
            return {"cut": 0, "slip": slip, "failed": name}
    if spell.effect == "counter":
        slip.append(["Spell", f"{name} cuts the power by {power}"])
        return {"cut": power, "slip": slip, "spell": name}
    assert spell.dice is not None
    count, sides = spell.dice
    cut = sum(dice.roll(count + power - 1, sides, label=f"{name} softens the blow", by=eid))
    slip.append(["Spell", f"{name} takes {cut} off the damage"])
    return {"cut": cut, "slip": slip, "spell": name}


def brief_lines(row: JSON) -> list[str]:
    """What the narrator hears about a lasting, resisted or dispel spell on one target."""
    who = row["name"]
    if row.get("dispelled"):
        return [f"{row['dispelled']} on {who} is ended."]
    if row.get("resisted"):
        cond = f", but is left {row['condition']}" if row.get("condition") else ""
        return [f"{who} resists the spell{cond}."]
    if row.get("asleep"):
        return [f"{who} falls into a magical sleep; a blow wakes them."]
    if row.get("controlled"):
        return [f"{who} is under the caster's control and loses their next turn."]
    if row.get("held"):
        return [f"{who} is held fast by the spell."]
    if row.get("lasting"):
        return [f"The spell takes hold on {who} ({row['lasting']})."]
    return []
