"""Answering a spell (issue #418): a counter-spell that cuts its power, and a dodge or a
shield parry against it.

When an NPC's spell works, the players may answer before it lands: first anyone in the party
may cast a ``counter`` spell at it, then each player character it is aimed at in a fight may
dodge it, or parry it with a shield when it is parried like a shot. A foe answers a player's
spell through the GM's pick instead (see :mod:`.npc_combat`)."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from aigm.core.names import entity_title
from aigm.ruleset import JSON, Action, Choice, IntentError, Pick, Resolution
from aigm_d20 import equipment, hazards, lasting, magic, spell_effects
from aigm_d20 import fight as fights

if TYPE_CHECKING:
    from aigm.dice import Dice
    from aigm_d20 import D20

ANSWER = "spell_answer"
"""Details entry: an NPC's spell waiting for the players' answers."""
LET = "let"
COUNTER = "counter:"


def asks(rules: D20, state: JSON, details: JSON) -> list[JSON]:
    """The steps the players answer an NPC's working spell in: ``counter`` when anyone can
    cast a counter-spell at it, then ``defend`` for each player character it is aimed at who
    may still dodge it this round."""
    spell = rules.pack.spells[details["spell"]["name"]]
    out: list[JSON] = []
    if counters(rules, state, details):
        out.append({"kind": "counter"})
    fight = state.get("fight")
    if fight is None or spell.defence == "none" or spell.effect not in spell_effects.HOSTILE:
        return out
    party = state.get("party") or []
    for eid in details.get("aimed") or []:
        if eid in party and _can_defend(rules, fight, eid, state["entities"][eid], spell):
            out.append({"kind": "defend", "target": eid})
    return out


def _can_defend(rules: D20, fight: JSON, eid: str, char: JSON, spell: magic.Spell) -> bool:
    if eid not in fight.get("cards", {}) or not fights.can_fight(fight, eid, char):
        return False
    if hazards.cannot_act(char):
        return False
    if any(eid in fight.get(key, []) for key in ("acted", "reacted")):
        return False
    return bool(rules.pack.evade_skill) or (spell.defence == "ranged" and _shields(rules, char))


def _shields(rules: D20, char: JSON) -> list[str]:
    return [k for k in equipment.parries(rules, char) if k == char.get("shield")]


def counters(rules: D20, state: JSON, details: JSON) -> list[tuple[str, str, list[int]]]:
    """Who in the party may cast which counter-spell at the NPC's spell, and at which power
    levels: present and able, the spell ready, the WP there and the caster within range. A
    trick has no power to cut."""
    spell = rules.pack.spells[details["spell"]["name"]]
    if spell.trick:
        return []
    caster = details[ANSWER]["caster"] if ANSWER in details else None
    fight = state.get("fight")
    present = (state.get("scene") or {}).get("present", [])
    out = []
    for eid in state.get("party") or []:
        char = state["entities"].get(eid)
        if eid not in present or char is None or not fights.can_fight(fight, eid, char):
            continue
        if hazards.cannot_act(char):
            continue
        for name in magic.known(char):
            counter = rules.pack.spells.get(name)
            if counter is None or counter.effect != "counter":
                continue
            reason, levels = lasting.reaction_levels(rules, char, eid, counter, state)
            far = fights.distance(fight, caster, eid) if fight and isinstance(caster, str) else 0
            if not reason and (not isinstance(counter.range, int) or far <= counter.range):
                out.append((eid, name, levels))
    return out


def choices(rules: D20, resolution: Resolution, state: JSON) -> list[Choice]:
    from aigm_d20 import _applied

    pending = resolution.details.get(ANSWER)
    if not pending or not pending["asks"]:
        return []
    now = _applied(state, resolution.deltas)
    step = pending["asks"][0]
    spell = resolution.details["spell"]["name"]
    who = pending["name"]
    if step["kind"] == "counter":
        able = counters(rules, now, resolution.details)
        out = [
            Choice(
                f"{COUNTER}{eid}:{name}",
                f"{_name(now, eid)}: {name}",
                f"{_name(now, eid)} casts {name} to weaken {who}'s {spell} before it lands. "
                "It doesn't use their action.",
                options=tuple((str(p), f"Power {p}") for p in levels) if len(levels) > 1 else (),
                heroes=(eid,),
            )
            for eid, name, levels in able
        ]
        casters = tuple(dict.fromkeys(eid for eid, _, _ in able))
        nobody = f"Nobody counters {who}'s {spell}."
        let = Choice(LET, "Let it come", nobody, default=True, heroes=casters)
        return [*out, let]
    eid = step["target"]
    char, whom = now["entities"][eid], _name(now, eid)
    pack_spell = rules.pack.spells[spell]
    shields = _shields(rules, char) if pack_spell.defence == "ranged" else []
    crit = " A dragon cast: only a 1 stops it." if resolution.details.get("natural") == 1 else ""
    no_shield = "Only a shield stops a spell, and only one parried like a shot."
    return [
        Choice(
            "dodge",
            "Dodge",
            f"{who}'s {spell} is aimed at {whom}. Roll {rules.pack.evade_skill} to get out of "
            f"the way; it uses {whom}'s turn.{crit}",
            enabled=bool(rules.pack.evade_skill),
            reason="This rules pack has no dodge rule.",
            heroes=(eid,),
        ),
        Choice(
            "parry",
            "Parry with the shield",
            f"{whom} blocks {who}'s {spell} with a shield; it uses {whom}'s turn.{crit}",
            enabled=bool(shields),
            reason=no_shield,
            heroes=(eid,),
        ),
        Choice(
            "take", "Take it", f"{whom} lets {who}'s {spell} land.", default=True, heroes=(eid,)
        ),
    ]


def _name(state: JSON, eid: str) -> str:
    return entity_title(state["entities"][eid]) or eid


def choose(
    rules: D20, action: Action, resolution: Resolution, pick: Pick | None, state: JSON, dice: Dice
) -> Resolution:
    """Apply the players' answer to the current step, then land the spell once no step is
    left. ``pick`` ``None`` gives no answer to this step; the next may be another hero's."""
    from aigm_d20 import _applied, _Changes

    details = dict(resolution.details)
    pending = details.get(ANSWER)
    if not pending:
        raise IntentError("no spell is waiting for an answer")
    pending = {**pending, "asks": list(pending["asks"]), "answers": dict(pending["answers"])}
    deltas = list(resolution.deltas)
    summary = resolution.summary
    if pick is None:
        pending["asks"].pop(0)
    else:
        offered = {c.id for c in choices(rules, resolution, state)}
        if pick.choice not in offered:
            raise IntentError(f"no choice {pick.choice!r} now")
        step = pending["asks"].pop(0)
        if step["kind"] == "defend":
            shield = _applied(state, deltas)["entities"][step["target"]].get("shield")
            how = f"parry:{shield}" if pick.choice == "parry" else pick.choice
            pending["answers"][step["target"]] = how
        elif pick.choice.startswith(COUNTER):
            eid, _, name = pick.choice.removeprefix(COUNTER).partition(":")
            changes = _Changes(_applied(state, deltas))
            power = int(pick.option) if (pick.option or "").isdigit() else 1
            done = lasting.react(rules, changes, eid, name, power, dice, True)
            deltas += changes.deltas
            details["slip"] = [*details.get("slip", []), *done["slip"]]
            left = details["spell"]["power"] - done["cut"]
            if done["cut"]:
                details["spell"] = {**details["spell"], "power": left}
                details["countered"] = {"by": changes.name(eid), "spell": name, "left": left}
            if left <= 0:
                summary += f", but {changes.name(eid)}'s {name} unravels it: no effect"
                details.pop(ANSWER)
                return Resolution(resolution.success, summary, deltas, details)
            if done["cut"]:
                summary += f"; {changes.name(eid)}'s {name} weakens it to power level {left}"
    details[ANSWER] = pending
    out = Resolution(resolution.success, summary, deltas, details)
    if pending["asks"]:
        return out
    return land(rules, out, state, dice)


def land(rules: D20, resolution: Resolution, state: JSON, dice: Dice) -> Resolution:
    """The spell's effect, with the answers given."""
    details = dict(resolution.details)
    pending = details.pop(ANSWER)
    details.update(answers=pending["answers"], spell_works=True)
    cast = Action("cast", pending["caster"], pending["params"])
    return spell_effects.apply(rules, cast, state, replace(resolution, details=details), dice)
