"""Poison and disease (issue #363, D-094).

The GM says who is exposed and to which poison or disease from the pack; code runs the open
opposed roll and keeps every effect on the sheet and the game clock. A poison's lasting
effect is kept in ``poisoned``, a sleeper in ``asleep`` and a disease in ``sick``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from aigm.core.names import entity_title
from aigm.dice import Dice
from aigm.ruleset import JSON, Action, IntentError, Resolution
from aigm.rulesets.d20 import fight as fights

if TYPE_CHECKING:
    from aigm.rulesets.d20 import D20, D20Roll, _Changes

POISON_KINDS = ("lethal", "paralysing", "sleeping")
FIELDS = ("poisoned", "asleep", "sick")
"""Sheet fields only code writes."""


@dataclass(frozen=True)
class PoisonRules:
    poisons: dict[str, tuple[str, int]]
    """Poison name → (kind, potency)."""
    lethal: tuple[int, int]
    """Damage dice of a lethal poison, each turn (full) or once (limited)."""
    conditions: dict[str, str]
    """Kind → the condition a paralysing or sleeping poison gives."""
    antidote: str | None = None
    """The item that ends a poison's effect."""
    robust: str | None = None
    """An NPC rolls against max HP, less ``robust_step`` per copy of this ability."""
    robust_step: int = 0


@dataclass(frozen=True)
class DiseaseRules:
    diseases: dict[str, int]
    """Disease name → virulence."""
    damage: tuple[int, int]
    """Damage dice when the sickness sets in and on each lost daily roll."""
    condition: str
    """The condition a sick character has."""
    herbs: str | None = None
    """An item that gives a carer a boon."""


def read_poison(
    raw: Any, conditions: dict[str, str], poisons: Any, items: dict[str, Any], foes: dict
) -> PoisonRules | None:
    from aigm.rulesets.d20.pack import _dice_pair, _text

    doses = {k: r.poison for k, r in items.items() if r.poison is not None}
    doses |= {f"{k} attack": a.poison for k, f in foes.items() for a in f.attacks if a.poison}
    if raw is None and poisons is None and not doses:
        return None
    if not isinstance(raw, dict) or not isinstance(poisons, dict) or not poisons:
        raise ValueError("poison needs a [poison] table and at least one [poisons.<name>]")
    table: dict[str, tuple[str, int]] = {}
    for name, row in poisons.items():
        if not isinstance(row, dict) or row.get("kind") not in POISON_KINDS:
            raise ValueError(f"poisons.{name}.kind must be one of {', '.join(POISON_KINDS)}")
        if type(row.get("potency")) is not int or row["potency"] < 1:
            raise ValueError(f"poisons.{name}.potency must be a whole number")
        table[_text(name, "poisons")] = (row["kind"], row["potency"])
    if any(p not in table for p in doses.values()):
        raise ValueError("an item's or attack's poison must be one of the pack's poisons")
    kinds = {k: raw.get(k) for k in ("paralysing", "sleeping")}
    if any(c not in conditions for c in kinds.values()):
        raise ValueError("poison.paralysing and poison.sleeping must name conditions")
    antidote, robust, step = raw.get("antidote"), raw.get("robust"), raw.get("robust_step", 0)
    if antidote is not None and antidote not in items:
        raise ValueError("poison.antidote must be an item in the pack")
    if type(step) is not int or step < 0 or (robust is not None and not isinstance(robust, str)):
        raise ValueError("poison.robust names an ability and robust_step is a whole number")
    lethal = _dice_pair(raw.get("lethal"), "poison.lethal")
    return PoisonRules(table, lethal, kinds, antidote, robust, step)


def read_disease(
    raw: Any, conditions: dict[str, str], diseases: Any, items: dict[str, Any]
) -> DiseaseRules | None:
    from aigm.rulesets.d20.pack import _dice_pair, _text

    if raw is None and diseases is None:
        return None
    if not isinstance(raw, dict) or not isinstance(diseases, dict) or not diseases:
        raise ValueError("disease needs a [disease] table and at least one [diseases.<name>]")
    table = {}
    for name, row in diseases.items():
        if not isinstance(row, dict) or type(row.get("virulence")) is not int:
            raise ValueError(f"diseases.{name}.virulence must be a whole number")
        table[_text(name, "diseases")] = row["virulence"]
    if raw.get("condition") not in conditions:
        raise ValueError("disease.condition must name a condition")
    herbs = raw.get("herbs")
    if herbs is not None and herbs not in items:
        raise ValueError("disease.herbs must be an item in the pack")
    damage = _dice_pair(raw.get("damage"), "disease.damage")
    return DiseaseRules(table, damage, raw["condition"], herbs)


def action_specs(rules: D20) -> list[JSON]:
    from aigm.rulesets.d20.schema import _action_spec

    targets = {
        "type": "array",
        "items": {"type": "string"},
        "description": "Exact IDs of the characters exposed.",
    }
    specs = []
    if (poison := rules.pack.poison) is not None:
        specs.append(
            _action_spec(
                "poison",
                "As GM, call this when characters swallow, are cut by or are otherwise "
                "exposed to a poison: choose the poison from the list that fits the story. "
                "Set dose when the actor uses up a carried dose of it on someone.",
                {
                    "targets": targets,
                    "poison": {"enum": list(poison.poisons)},
                    "reason": {"type": "string", "description": "How they are exposed."},
                    "dose": {"type": "boolean"},
                },
                "targets",
                "poison",
                "reason",
            )
        )
    if (disease := rules.pack.disease) is not None:
        specs += [
            _action_spec(
                "disease",
                "As GM, call this when characters are exposed to a dangerous disease: choose "
                "the disease from the list that fits the story.",
                {
                    "targets": targets,
                    "disease": {"enum": list(disease.diseases)},
                    "reason": {"type": "string", "description": "How they are exposed."},
                },
                "targets",
                "disease",
                "reason",
            ),
            _action_spec(
                "tend_sick",
                "Outside a fight, spend a day tending a sick character: the carer rolls "
                "against the disease instead of them.",
                {"target": {"type": "string"}},
                "target",
            ),
        ]
    return specs


def _open(
    dice: Dice, mine: tuple[int, list[str], list[str]], theirs: int, label: str, them: str
) -> tuple[D20Roll, D20Roll]:
    """An open opposed roll, again while it ties: (the character's roll, the hazard's)."""
    from aigm.rulesets.d20 import _ties, roll_under

    target, boons, banes = mine
    while True:
        roll = roll_under(target, boons, banes, dice, label)
        other = roll_under(theirs, [], [], dice, them)
        if not _ties(roll, other):
            return roll, other


def _is_pc(state: JSON, eid: str, actor: str) -> bool:
    char = state["entities"][eid]
    return eid in state.get("party", []) or eid == actor or char.get("companion") is True


def _resist(rules: D20, changes: _Changes, eid: str, pc: bool) -> tuple[int, list[str]]:
    """The number a character rolls under against a poison: the HP attribute, or for an NPC
    their max HP less a step per copy of the pack's robust ability."""
    char, name = changes[eid], changes.name(eid)
    poison = rules.pack.poison
    if pc or poison is None:
        attribute, chance = rules._target(char, rules.pack.hp_attribute, name, npc=True)
        return chance, rules._condition_banes(char, attribute)
    tough = list(char.get("abilities") or []).count(poison.robust) if poison.robust else 0
    top = char.get("max_hp", char.get("hp", 1))
    return max(1, top - poison.robust_step * tough), []


def _add_condition(changes: _Changes, eid: str, condition: str) -> None:
    have = list(changes[eid].get("conditions", []))
    if condition not in have:
        changes.set(eid, "conditions", [*have, condition])


def resolve(rules: D20, action: Action, state: JSON, dice: Dice) -> Resolution:
    from aigm.rulesets.d20 import _Changes, _reason

    params = action.params
    targets = params.get("targets")
    if not isinstance(targets, list) or not targets:
        raise IntentError("name at least one character who is exposed")
    targets = list(dict.fromkeys(rules._present(state, t, "target", ()) for t in targets))
    reason = _reason(params, "reason")
    changes = _Changes(state)
    if action.kind == "poison":
        poison = rules.pack.poison
        name = params.get("poison")
        if poison is None or name not in poison.poisons:
            raise IntentError("choose a poison from the rules pack")
        lines = [f"Poison ({name}): {reason}"]
        if params.get("dose") is True:
            lines.append(_use_dose(rules, changes, action.actor, name))
        rows = [
            apply_poison(rules, changes, t, name, dice, _is_pc(state, t, action.actor))
            for t in targets
        ]
    else:
        disease = rules.pack.disease
        name = params.get("disease")
        if disease is None or name not in disease.diseases:
            raise IntentError("choose a disease from the rules pack")
        lines = [f"Disease ({name}): {reason}"]
        rows = [expose(rules, changes, t, name, dice) for t in targets]
    lines += [row["line"] for row in rows]
    slip = [[row["name"], row["roll"]] for row in rows if "roll" in row]
    return Resolution(True, ". ".join(lines), changes.deltas, {"slip": slip, "exposed": rows})


def _use_dose(rules: D20, changes: _Changes, actor: str, poison: str) -> str:
    from aigm.rulesets.d20 import _items

    carried = _items(changes[actor])
    dose = next(
        (k for k in carried if getattr(rules.pack.items.get(k), "poison", None) == poison), None
    )
    who = changes.name(actor)
    if dose is None:
        raise IntentError(f"{who} carries no dose of {poison}")
    left = {k: n - (k == dose) for k, n in carried.items()}
    changes.set(actor, "items", {k: n for k, n in left.items() if n})
    return f"{who} uses up a {dose}"


def _immune(char: JSON, what: str) -> str | None:
    """The special find in a slot that keeps its bearer safe from this poison or disease."""
    from aigm.rulesets.d20 import treasure

    return next((n for n, p in treasure.named_powers(char, "immune") if p["immune"] == what), None)


def apply_poison(
    rules: D20, changes: _Changes, eid: str, poison: str, dice: Dice, pc: bool
) -> JSON:
    """One character's open opposed roll against a poison, and its full or limited effect."""
    pack = rules.pack.poison
    assert pack is not None
    char, name = changes[eid], changes.name(eid)
    row: JSON = {"id": eid, "name": name}
    if char.get("creature") == "monster":
        return {**row, "line": f"{name} is a monster: poison has no effect"}
    if guard := _immune(char, poison):
        return {**row, "line": f"{name} is kept safe from {poison} by {guard}"}
    if char.get("dead"):
        return {**row, "line": f"{name} is dead"}
    kind, potency = pack.poisons[poison]
    chance, banes = _resist(rules, changes, eid, pc)
    mine, theirs = _open(
        dice, (chance, [], banes), potency, f"{name} resists {poison}", f"{poison} potency"
    )
    resisted = mine.success and (not theirs.success or mine.kept <= theirs.kept)
    row["roll"] = f"{mine.kept} against {chance}; poison {theirs.kept} against {potency}"
    clock = changes.clock
    if kind == "lethal":
        changes.set(eid, "poisoned", {"kind": kind, "pc": pc, "fresh": True, "once": resisted})
        what = "takes harm once" if resisted else "takes harm every turn until cured"
    else:
        _add_condition(changes, eid, pack.conditions[kind])
        what = f"is {pack.conditions[kind]}"
        if not resisted:
            from aigm.rulesets.d20 import STRETCH

            until = clock + STRETCH
            changes.set(eid, "poisoned", {"kind": kind, "pc": pc, "fresh": True, "until": until})
            what += (
                " and may freeze up each turn"
                if kind == "paralysing"
                else " and may fall asleep each turn"
            )
    word = "resists the worst of it" if resisted else "suffers its full effect"
    return {**row, "resisted": resisted, "line": f"{name} {word}: {name} {what}"}


def expose(
    rules: D20, changes: _Changes, eid: str, disease: str, dice: Dice, virulence: int | None = None
) -> JSON:
    """One character's open opposed roll against a disease: a loss makes them ill a day later.
    A disease not in the pack's list (a magical mishap's) carries its own ``virulence``."""
    from aigm.rulesets.d20 import DAY

    pack = rules.pack.disease
    assert pack is not None
    char, name = changes[eid], changes.name(eid)
    row: JSON = {"id": eid, "name": name}
    if char.get("dead") or char.get("sick"):
        return {**row, "line": f"{name} is {'dead' if char.get('dead') else 'already sick'}"}
    if guard := _immune(char, disease):
        return {**row, "line": f"{name} is kept safe from {disease} by {guard}"}
    own = virulence is not None
    virulence = virulence if virulence is not None else pack.diseases[disease]
    attribute, chance = rules._target(char, rules.pack.hp_attribute, name, npc=True)
    banes = rules._condition_banes(char, attribute)
    mine, theirs = _open(
        dice, (chance, [], banes), virulence, f"{name} resists {disease}", f"{disease} virulence"
    )
    row["roll"] = f"{mine.kept} against {chance}; disease {theirs.kept} against {virulence}"
    if mine.success and (not theirs.success or mine.kept <= theirs.kept):
        return {**row, "line": f"{name} resists the disease"}
    sick = {"disease": disease, "next": changes.clock + DAY, "ill": False}
    if own:
        sick["virulence"] = virulence
    changes.set(eid, "sick", sick)
    return {**row, "line": f"{name} has caught it and will fall ill within a day"}


def tend(rules: D20, action: Action, state: JSON, dice: Dice) -> Resolution:
    """A carer spends a day with a sick character and rolls against the disease for them."""
    from aigm.rulesets.d20 import DAY, _Changes

    rules._outside_fight(action, state)
    changes = _Changes(state)
    target = rules._present(state, action.params.get("target"), "patient", (action.actor,))
    sick = changes[target].get("sick")
    if not sick:
        raise IntentError(f"{changes.name(target)} is not sick")
    changes.set(target, "sick", {**sick, "carer": action.actor})
    details = rules._elapse(state, changes, DAY, dice, action.actor)
    who = changes.name(action.actor)
    return Resolution(
        True, f"{who} spends a day tending {changes.name(target)}", changes.deltas, details
    )


def no_healing(char: JSON) -> tuple[str, ...]:
    """What a character can't heal now: HP, WP and conditions while ill."""
    sick = char.get("sick")
    return ("hp", "wp", "conditions") if sick and sick.get("ill") else ()


def _slow_harm(changes: _Changes, eid: str, damage: int, field: str, end: int) -> None:
    """Damage from an illness or hardship: at 0 HP the character dies a day later unless
    it ends first (no death rolls)."""
    from aigm.rulesets.d20 import DAY

    hp = changes[eid].get("hp", 0)
    changes.set(eid, "hp", max(0, hp - damage))
    record = changes[eid].get(field)
    if hp - damage <= 0 and isinstance(record, dict) and "dies" not in record:
        changes.set(eid, field, {**record, "dies": end + DAY})


def elapse(rules: D20, state: JSON, changes: _Changes, end: int, dice: Dice) -> list[str]:
    """Run the daily disease rolls and wear off timed effects up to ``end``."""
    from aigm.rulesets.d20 import DAY

    lines: list[str] = []
    for eid in state["entities"]:
        char = changes[eid]
        if char.get("dead"):
            continue
        name = changes.name(eid)
        for field in ("poisoned", "asleep"):
            until = (char.get(field) or {}).get("until")
            if until is not None and until <= end:
                changes.set(eid, field, None)
                if field == "asleep":
                    lines.append(f"{name} wakes up")
        pack = rules.pack.disease
        while pack and (sick := changes[eid].get("sick")) and sick["next"] <= end:
            if sick.get("dies") is not None and sick["dies"] <= sick["next"]:
                changes.kill(eid, max(changes.clock, sick["dies"]))
                lines.append(f"{name} dies of the {sick['disease']}")
                break
            nxt = {**sick, "next": sick["next"] + DAY, "carer": None}
            if not sick["ill"]:
                changes.set(eid, "sick", {**nxt, "ill": True})
                _add_condition(changes, eid, pack.condition)
                lines.append(f"{name} falls ill with the {sick['disease']}")
            else:
                cured = _daily_roll(rules, changes, eid, sick, dice)
                if cured:
                    changes.set(eid, "sick", None)
                    lines.append(f"{name} recovers from the {sick['disease']}")
                    continue
                changes.set(eid, "sick", nxt)
                lines.append(f"{name} gets worse")
            damage = sum(dice.roll(*pack.damage, label=f"{name} sickness damage"))
            _slow_harm(changes, eid, damage, "sick", sick["next"])
    return lines


def _daily_roll(rules: D20, changes: _Changes, eid: str, sick: JSON, dice: Dice) -> bool:
    """The day's roll against the disease: the sick character's, or their carer's."""
    from aigm.rulesets.d20 import _items

    pack = rules.pack.disease
    assert pack is not None
    virulence = sick.get("virulence") or pack.diseases[sick["disease"]]
    who = sick.get("carer")
    boons: list[str] = []
    if who and who in changes._entities and not changes[who].get("dead"):
        carer = changes[who]
        skill = (rules.pack.rest or rules.pack.death).heal_skill  # type: ignore[union-attr]
        attribute, chance = rules._target(carer, skill, changes.name(who), npc=True)
        banes = rules._condition_banes(carer, attribute, skill)
        herbs = pack.herbs
        if herbs and any(k.lower() == herbs.lower() for k in _items(carer)):
            boons.append(herbs)
        label = f"{changes.name(who)} tends against {sick['disease']}"
    else:
        attribute, chance = rules._target(
            changes[eid], rules.pack.hp_attribute, changes.name(eid), npc=True
        )
        banes = rules._condition_banes(changes[eid], attribute)
        label = f"{changes.name(eid)} fights the {sick['disease']}"
    mine, theirs = _open(dice, (chance, boons, banes), virulence, label, "disease virulence")
    return mine.success and (not theirs.success or mine.kept <= theirs.kept)


def upkeep(rules: D20, state: JSON, changes: _Changes, dice: Dice, harm: list[JSON]) -> list[str]:
    """A poison's work each turn (each round in a fight): lethal harm, or the roll that may
    freeze a character up or put them to sleep."""
    from aigm.rulesets.d20 import SHIFT, roll_under

    pack = rules.pack.poison
    lines: list[str] = []
    if pack is None:
        return lines
    for eid in state["entities"]:
        poisoned = changes[eid].get("poisoned")
        if not poisoned or changes[eid].get("dead"):
            continue
        char, name = changes[eid], changes.name(eid)
        if poisoned.get("fresh"):
            changes.set(eid, "poisoned", {**poisoned, "fresh": False})
            continue
        if poisoned["kind"] == "lethal":
            damage = sum(dice.roll(*pack.lethal, label=f"{name} poison damage"))
            rules._hurt(changes, eid, damage, poisoned.get("pc", False), True, harm)
            lines.append(f"The poison hurts {name}")
            if poisoned.get("once") or changes[eid].get("hp", 0) == 0:
                changes.set(eid, "poisoned", None)
            continue
        attribute, chance = rules._target(char, rules.pack.hp_attribute, name, npc=True)
        banes = rules._condition_banes(char, attribute)
        roll = roll_under(chance, [], banes, dice, f"{name} fights the poison")
        if poisoned["kind"] == "paralysing":
            changes.set(eid, "poisoned", {**poisoned, "stuck": not roll.success})
            if not roll.success:
                lines.append(f"{name} can't move this round")
        elif not roll.success:
            changes.set(eid, "poisoned", None)
            changes.set(eid, "asleep", {"until": changes.clock + SHIFT, "poison": True})
            lines.append(f"{name} falls asleep")
    return lines


def cannot_act(char: JSON) -> str | None:
    who = entity_title(char) or "they"
    if char.get("asleep"):
        return f"{who} is {'knocked out' if char['asleep'].get('knocked_out') else 'asleep'}"
    if (char.get("poisoned") or {}).get("stuck"):
        return f"{who} is frozen by poison this round"
    running = char.get("lasting") if isinstance(char.get("lasting"), list) else []
    if any(isinstance(e, dict) and e.get("frozen") for e in running):
        return f"{who} is frozen in place by a spell"
    if (char.get("frozen") or {}).get("stuck"):
        return f"{who} is too frozen to act this round"  # a monster's chill (D-111)
    return None


def cure(changes: _Changes, eid: str) -> bool:
    """An antidote ends a poison, and wakes someone a poison put to sleep."""
    char = changes[eid]
    cured = bool(char.get("poisoned"))
    if cured:
        changes.set(eid, "poisoned", None)
    if (char.get("asleep") or {}).get("poison"):
        changes.set(eid, "asleep", None)
        cured = True
    return cured


def spring_trap(rules: D20, trap: JSON, victim: str, state: JSON, dice: Dice) -> Resolution:
    """A treasure's trap (issue #593): the victim rolls the trap's skill; on a failure they
    take its damage, which armor doesn't stop, or a poison rolled among the trap's."""
    from aigm.rulesets.d20 import _Changes, roll_under

    changes = _Changes(state)
    char, name = changes[victim], changes.name(victim)
    what = f"a trap on the {trap['item']}" if trap.get("item") else "a hidden trap"
    skill = str(trap.get("skill"))
    attribute, chance = rules._target(char, skill, name)
    banes = rules._condition_banes(char, attribute, skill)
    roll = roll_under(chance, [], banes, dice, f"{name} {skill} roll to avoid {what}")
    details: JSON = {"skill": skill, "target": chance, "roll": roll.kept, "natural": roll.natural}
    rolled = f"{skill} {roll.kept} against {chance}"
    if roll.success:
        return Resolution(True, f"{name} avoids {what} ({rolled})", [], details)
    details["id"] = victim
    if trap.get("damage"):
        damage = sum(dice.roll(*trap["damage"], label="trap damage"))
        harm: list[JSON] = []
        rules._hurt(changes, victim, damage, True, False, harm)  # armor doesn't help
        line = f"{damage} damage, armor doesn't help"
    else:
        poisons = list(trap.get("poisons") or [])
        (pick,) = dice.roll(1, len(poisons), label="trap poison")
        line = apply_poison(rules, changes, victim, poisons[pick - 1], dice, True)["line"]
    # How the victim stands now, for the fight's status in the turn's outcome (issue #622).
    details["state"] = fights.state_word(state.get("fight"), victim, changes[victim])
    return Resolution(False, f"{name} springs {what} ({rolled}): {line}", changes.deltas, details)
