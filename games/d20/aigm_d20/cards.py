"""The dice panel's cards for d20 turns (D-065), built from a resolution's details alone.

A turn saved before a fact was recorded just shows less: every read here is defensive.
"""

from __future__ import annotations

from typing import Any

from aigm.ruleset import CardDie, CardHealth, CardPart, CardVersus, Resolution, RollCard

JSON = dict[str, Any]
ROLL_KEYS = ("dice", "boons", "banes")
SPECIAL = {1: "natural 1, a special success", 20: "natural 20, a special failure"}


def roll_cards(resolution: Resolution) -> list[RollCard]:
    """In the order rolled: foes who acted ahead of the player (D-041), the player's own
    roll, then the foes after them."""
    details = resolution.details
    own: list[RollCard] = []
    attack = details.get("attack")
    if isinstance(attack, dict) and isinstance(details.get("roll"), int):
        own.append(_attack_card(details, attack))
    elif isinstance(details.get("roll"), int) and isinstance(details.get("target"), int):
        own.append(_test_card(details, resolution.success))
    for key in ("free_attack", "ability_attack"):
        free = details.get(key)
        if isinstance(free, dict) and isinstance(free.get("name"), str):
            own.append(_free_card(free))
    before: list[RollCard] = []
    after: list[RollCard] = []
    rows = details.get("attacks")
    defender = details.get("defender")
    for row in rows if isinstance(rows, list) else ():
        if isinstance(row, dict) and isinstance(row.get("name"), str):
            card = _foe_card(row, row.get("target") or defender or "?")
            (before if row.get("phase") == "before" else after).append(card)
    return [*before, *own, *after]


def _versus(roll: int, target: int) -> CardVersus:
    """A roll under ``target`` wins; a 1 always does, a 20 never."""
    good = roll == 1 or (roll != 20 and roll <= target)
    if roll in SPECIAL:
        margin = SPECIAL[roll]
    elif good:
        margin = f"made it by {target - roll}" if roll < target else "made it exactly"
    else:
        margin = f"missed by {roll - target}"
    return CardVersus(str(roll), str(target), margin, good)


def _roll_part(label: str, roll: int, dice: object, boons: object, banes: object) -> CardPart:
    """The kept die, with every die rolled when a boon or bane added more."""
    lines: list[tuple[str, str]] = []
    rolled = _texts(dice, int)
    good, bad = _texts(boons, str), _texts(banes, str)
    if len(rolled) > 1:
        lines.append((f"{len(rolled)} d20s rolled", ", ".join(rolled)))
    lines += [("Boon", b) for b in good] + [("Bane", b) for b in bad]
    if len(rolled) > 1:
        # Which die was kept shows in the dice themselves, whatever modifiers were saved.
        keep = "highest" if str(roll) == max(rolled, key=int) != min(rolled, key=int) else "lowest"
        lines.append((f"Kept the {keep}", str(roll)))
    else:
        lines.append(("d20", str(roll)))
    return CardPart(label, str(roll), tuple(lines))


def _dice(roll: int, rolled: object, damage: object = None) -> tuple[CardDie, ...]:
    """The dice to spin for the player's own roll (D-155): every d20 rolled, or the kept one
    on an older turn, then each damage die where the turn saved them."""
    d20s = [v for v in rolled if type(v) is int] if isinstance(rolled, list) else []
    dice = [CardDie(20, v) for v in d20s or [roll]]
    for row in damage if isinstance(damage, list) else ():
        if isinstance(row, list) and len(row) == 2 and all(type(v) is int for v in row):
            dice.append(CardDie(row[0], row[1]))
    return tuple(dice)


def _texts(values: object, kind: type) -> list[str]:
    """The entries of a saved list that have the right type, as text."""
    return [str(v) for v in values if isinstance(v, kind)] if isinstance(values, list) else []


def _health(name: str, before: object, after: object, most: object) -> tuple[CardHealth, ...]:
    """The HP bar, when the roll changed it."""
    if (
        isinstance(before, int)
        and isinstance(after, int)
        and isinstance(most, int)
        and before != after
    ):
        return (CardHealth(name, before, after, max(most, before, after, 1)),)
    return ()


def _attack_card(details: JSON, attack: JSON) -> RollCard:
    name, target = str(attack.get("name", "?")), str(attack.get("target", "?"))
    roll = details["roll"]
    skill = str(details.get("skill") or "Attack")
    parts = [_roll_part(f"{skill} roll", roll, *(details.get(k) for k in ROLL_KEYS))]
    chance = details.get("chance")
    versus = _versus(roll, chance) if isinstance(chance, int) else None
    notes: list[str] = []
    reaction = details.get("reaction")
    if isinstance(reaction, dict) and isinstance(reaction.get("roll"), int):
        how = str(reaction.get("how", "defence"))
        r_roll, r_target = reaction["roll"], reaction.get("target")
        parts.append(_defence_part(f"{target}'s {how}", r_roll, r_target))
        if details.get("defended"):
            notes.append(f"{target} stops the blow with a {how}.")
    damage = attack.get("damage", 0)
    if attack.get("hit") and isinstance(details.get("weapon_dice"), int):
        lines = [(f"{details.get('weapon') or 'Weapon'} dice", str(details["weapon_dice"]))]
        if details.get("crit_dice"):
            lines.append(("Critical: dice again", str(details["crit_dice"])))
        if details.get("extra"):
            lines.append(("Damage bonus", f"+{details['extra']}"))
        if isinstance(details.get("armor"), int) and details["armor"]:
            lines.append(("Armor", f"-{details['armor']}"))
        elif details.get("weak_spot"):
            lines.append(("Armor", "ignored: weak spot"))
        # Whatever the lines above don't explain is the target's resistance or immunity.
        armor = details.get("armor") if isinstance(details.get("armor"), int) else 0
        parts_sum = sum(
            v for k in ("weapon_dice", "crit_dice", "extra") if isinstance(v := details.get(k), int)
        )
        if isinstance(damage, int) and damage < max(0, parts_sum - armor):
            lines.append(("Resistance or immunity", f"-{max(0, parts_sum - armor) - damage}"))
        kind = details.get("damage_type")
        total = f"{damage} {kind}" if isinstance(kind, str) else str(damage)
        parts.append(CardPart("Damage", total, tuple(lines)))
    before = details.get("hp_before")
    after = max(0, before - damage) if isinstance(before, int) and isinstance(damage, int) else None
    health = _health(target, before, after, details.get("foe_max"))
    if details.get("natural") in SPECIAL:
        notes.append(f"A {SPECIAL[details['natural']]}.")
    if details.get("mishap"):
        notes.append(f"Mishap: {details['mishap']}.")
    notes += _harm(details.get("harm"))
    weapon = details.get("weapon")
    tags = (details["damage_type"],) if _text(details.get("damage_type")) else ()
    return RollCard(
        f"{name} → {target}",
        "Hit" if attack.get("hit") else ("Stopped" if details.get("defended") else "Miss"),
        bool(attack.get("hit")),
        weapon if _text(weapon) else skill,
        tags,
        tuple(parts),
        versus,
        health,
        tuple(notes),
        _dice(roll, details.get("dice"), details.get("damage_dice") if attack.get("hit") else None),
    )


def _foe_card(row: JSON, target: str) -> RollCard:
    name = row["name"]
    parts: list[CardPart] = []
    versus = None
    if isinstance(row.get("roll"), int):
        parts.append(_roll_part("Attack roll", row["roll"], *(row.get(k) for k in ROLL_KEYS)))
        if isinstance(row.get("chance"), int):
            versus = _versus(row["roll"], row["chance"])
    defence = row.get("defence")
    reaction = row.get("reaction")
    if _text(defence) and isinstance(reaction, dict) and isinstance(reaction.get("roll"), int):
        parts.append(
            _defence_part(f"{target}'s {defence}", reaction["roll"], reaction.get("target"))
        )
    damage = row.get("damage", 0)
    if row.get("hit"):
        parts.append(CardPart("Damage", str(damage)))
    notes: list[str] = []
    if isinstance(row.get("move"), str):
        notes.append(row["move"])
    notes += _texts(row.get("effects"), str)
    if row.get("defended") and isinstance(defence, str):
        notes.append(f"{target} stops the blow with a {defence}.")
    if isinstance(row.get("counter"), int):
        notes.append(f"{target} strikes back for {row['counter']} damage.")
    if row.get("broken"):
        notes.append(f"The {row['broken']} breaks.")
    if row.get("roll") in SPECIAL:
        notes.append(f"A {SPECIAL[row['roll']]}.")
    hit = bool(row.get("hit"))
    outcome = "Hit" if hit else ("Stopped" if row.get("defended") else "Miss")
    return RollCard(
        f"{name} → {target}",
        outcome,
        hit,
        "Attack" if row.get("move") is None else "Monster attack",
        (),
        tuple(parts),
        versus,
        _health(target, row.get("hp_before"), row.get("hp_after"), row.get("target_max")),
        tuple(notes),
    )


def _free_card(free: JSON) -> RollCard:
    hit = bool(free.get("hit"))
    notes = (f"Mishap: {free['mishap']}.",) if free.get("mishap") else ()
    return RollCard(
        f"{free['name']} → {free.get('target', '?')}",
        "Hit" if hit else "Miss",
        hit,
        f"With {free['why']}"
        if isinstance(free.get("why"), str)
        else "Free attack after a critical hit",
        parts=(CardPart("Damage", str(free.get("damage", 0))),) if hit else (),
        notes=notes,
    )


def _test_card(details: JSON, success: bool) -> RollCard:
    skill = str(details.get("maneuver") or details.get("skill") or "Roll")
    roll, target = details["roll"], details["target"]
    parts = [_roll_part(f"{skill} roll", roll, *(details.get(k) for k in ROLL_KEYS))]
    notes: list[str] = []
    opponent = details.get("opponent") or details.get("foe_roll")
    if isinstance(opponent, dict) and isinstance(opponent.get("roll"), int):
        what = str(opponent.get("skill") or "Opposing roll")
        parts.append(_defence_part(what, opponent["roll"], opponent.get("target")))
        notes.append("An opposed roll: the better success wins.")
    if details.get("natural") in SPECIAL:
        notes.append(f"A {SPECIAL[details['natural']]}.")
    group = details.get("group")
    for row in group if isinstance(group, list) else ():
        if isinstance(row, dict) and isinstance(row.get("name"), str):
            notes.append(f"{row['name']} rolls {row.get('roll')} against {row.get('target')}.")
    return RollCard(
        skill[:1].upper() + skill[1:],
        "Success" if success else "Failure",
        success,
        "Test",
        (),
        tuple(parts),
        _versus(roll, target),
        (),
        tuple(notes),
        _dice(roll, details.get("dice")),
    )


def _defence_part(label: str, roll: int, target: object) -> CardPart:
    return CardPart(label, str(roll), ((f"Against {target}", str(roll)),))


def _text(value: object) -> bool:
    return isinstance(value, str) and bool(value)


def _harm(rows: object) -> list[str]:
    """Who falls or dies from the blow."""
    if not isinstance(rows, list):
        return []
    return [
        f"{row['name']} {row['what']}."
        for row in rows
        if isinstance(row, dict) and _text(row.get("name")) and _text(row.get("what"))
    ]
