"""Getting better: the rolls when the GM names a milestone (D-122, issue #487)."""

from __future__ import annotations

from aigm.dice import Dice
from aigm.ruleset import IntentError
from aigm.rulesets.d20_dr import casting, sheet
from aigm.rulesets.d20_dr.creation import ABILITY_IDS, Table
from aigm.rulesets.d20_dr.levels import Levels
from aigm.rulesets.d20_dr.pack import RulesPack
from aigm.rulesets.d20_dr.sheet import Changes

ABILITY_DIE = 6
TRIES = 20  # rerolls for a feature not yet at its limit, before giving up


def milestone(levels: Levels, asked: object) -> str:
    wanted = str(asked or "").strip().casefold()
    found = next((m for m in levels.milestones if m.casefold() == wanted), None)
    if found is None:
        raise IntentError(f"a level up needs one of these moments: {', '.join(levels.milestones)}")
    return found


def level_up(pack: RulesPack, levels: Levels, changes: Changes, eid: str, dice: Dice) -> None:
    """One character gets better: abilities, max HP and a new class feature."""
    char, who = changes[eid], changes.name(eid)
    low, high = pack.ability_range
    for ability in ABILITY_IDS:
        now = char.get(ability, 0)
        now = now if type(now) is int else 0
        label = pack.abilities[ability].name
        (rolled,) = dice.roll(1, ABILITY_DIE, label=f"{who} {label}")
        up = rolled != 1 if now <= levels.sure_up_to else rolled >= now
        after = min(high, now + 1) if up else max(low, now - 1)
        if after != now:
            changes.set(eid, ability, after)
            changes.notes.append(f"{who}'s {label} goes from {now:+d} to {after:+d}.")
    gained = max(0, sheet.roll(dice, levels.hp, f"{who} HP"))
    top = char.get("max_hp", 0)
    top = top if type(top) is int else 0
    if gained:
        changes.set(eid, "max_hp", top + gained)
        changes.notes.append(f"{who}'s max HP goes from {top} to {top + gained}.")
    klass = pack.creation.classes.get(str(char.get("class", "")))
    for tid in klass.level_features if klass else ():
        _new_feature(pack, changes, eid, pack.creation.tables[tid], dice)


def _new_feature(pack: RulesPack, changes: Changes, eid: str, table: Table, dice: Dice) -> None:
    who = changes.name(eid)
    for _ in range(TRIES):
        (n,) = dice.roll(1, table.die, label=f"{who} {table.id}")
        row = table.row(n)
        have = list(changes[eid].get("features") or ())
        feature = pack.features.get(row.feature)
        if feature is None or have.count(feature.name) < feature.most:
            break
    else:
        changes.notes.append(f"{who} has every feature from {table.id} already.")
        return
    if feature is not None:
        changes.set(eid, "features", [*have, feature.name])
        if feature.text:
            text = {**(changes[eid].get("feature_text") or {}), feature.name: feature.text}
            changes.set(eid, "feature_text", text)
    changes.notes.append(f"{who} gains: {row.text or row.feature}.")


def find(pack: RulesPack, levels: Levels, changes: Changes, eid: str, dice: Dice) -> None:
    """What turns up among the dead, given to ``eid``."""
    if not levels.find:
        return
    table, depth, who = pack.creation.tables[levels.find], 0, changes.name(eid)
    while True:
        (n,) = dice.roll(1, table.die, label=table.id)
        row = table.row(n)
        found = f"{who} finds {row.text}." if row.text else f"{who} finds nothing."
        changes.notes.append(found)
        for item, spec in row.items.items():
            _give(changes, eid, item, max(0, sheet.roll(dice, spec, item)))
        for name in (row.weapon, row.armor, row.hat):
            _give(changes, eid, name, 1 if name else 0)
        if row.silver is not None:
            silver = max(0, sheet.roll(dice, row.silver, "silver")) * row.silver_times
            coins = dict(changes[eid].get("coins") or {})
            have = coins.get("silver", 0)
            coins["silver"] = (have if type(have) is int else 0) + silver
            changes.set(eid, "coins", coins)
            changes.notes.append(f"{who} counts {silver} silver.")
        if row.relic and pack.magic and pack.magic.relics:
            names = list(pack.magic.relics)
            (pick,) = dice.roll(1, len(names), label="relic")
            _give(changes, eid, names[pick - 1], 1)
            changes.notes.append(f"{who} finds the {names[pick - 1]}.")
        if row.ritual and pack.magic and pack.magic.rituals:
            try:
                casting.learn_random(pack, changes, eid, dice)
            except IntentError as why:  # a class that can't use rituals finds no use for it
                changes.notes.append(f"It is no use: {why}.")
        if not row.table or depth >= 2:
            return
        table, depth = pack.creation.tables[row.table], depth + 1


def _give(changes: Changes, eid: str, item: str, count: int) -> None:
    if count <= 0:
        return
    items = dict(changes[eid].get("items") or {})
    key = sheet.carried_key(changes[eid], (item,)) or item
    items[key] = items.get(key, 0) + count
    changes.set(eid, "items", items)
