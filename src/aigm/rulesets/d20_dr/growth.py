"""Getting better: the rolls when the GM names a milestone (D-122, issue #487)."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import replace

from aigm.dice import Dice
from aigm.ruleset import IntentError
from aigm.rulesets.d20_dr import cards, casting, effects, fight, sheet
from aigm.rulesets.d20_dr.creation import (
    ABILITY_IDS,
    CALLING,
    Row,
    Table,
    calling,
    next_spell,
    random_prayer,
)
from aigm.rulesets.d20_dr.features import Feature
from aigm.rulesets.d20_dr.levels import Levels
from aigm.rulesets.d20_dr.pack import RulesPack
from aigm.rulesets.d20_dr.rolls import roll_of
from aigm.rulesets.d20_dr.sheet import Changes

ABILITY_DIE = 6
TRIES = 20  # rerolls for a feature not yet at its limit, before rolling among those left


def milestone(levels: Levels, asked: object) -> str:
    wanted = str(asked or "").strip().casefold()
    found = next((m for m in levels.milestones if m.casefold() == wanted), None)
    if found is None:
        raise IntentError(f"a level up needs one of these moments: {', '.join(levels.milestones)}")
    return found


def level_up(pack: RulesPack, levels: Levels, changes: Changes, eid: str, dice: Dice) -> list[str]:
    """One character gets better: abilities, max HP and a new class feature. Returns
    short parts for the player's slip."""
    char, who, parts = changes[eid], changes.name(eid), []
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
            parts.append(f"{label} {'up' if after > now else 'down'} to {after:+d}")
    gained = max(0, sheet.roll(dice, levels.hp, f"{who} HP"))
    top = char.get("max_hp", 0)
    top = top if type(top) is int else 0
    if gained:
        changes.set(eid, "max_hp", top + gained)
        changes.notes.append(f"{who}'s max HP goes from {top} to {top + gained}.")
        parts.append(f"max HP {top + gained}")
    klass = pack.creation.classes.get(str(char.get("class", "")))
    for tid in klass.level_features if klass else ():
        parts += _new_feature(pack, changes, eid, pack.creation.tables[tid], dice)
    if klass is not None and klass.prayers:
        known = list(changes[eid].get("prayers") or ())
        prayer = random_prayer(pack, known, dice)
        if prayer:
            changes.set(eid, "prayers", [*known, prayer])
            changes.notes.append(f"{who} learns the prayer {prayer}.")
            parts.append(f"prayer: {prayer}")
    if klass is not None and klass.spells:
        known = dict(changes[eid].get("_spells") or {})
        spell = next_spell(pack, known, dice)
        if spell:
            rank = known.get(spell, 0) + 1
            changes.set(eid, "_spells", {**known, spell: rank})
            changes.notes.append(f"{who} knows {spell} at rank {rank} now.")
            parts.append(f"spell: {spell} rank {rank}")
    return parts


def _open(pack: RulesPack, have: list[str], row: Row) -> bool:
    """A row still gives something: no feature, or one not yet taken as often as allowed."""
    feature = pack.features.get(row.feature)
    return feature is None or have.count(feature.name) < feature.most


def _new_feature(
    pack: RulesPack, changes: Changes, eid: str, table: Table, dice: Dice
) -> list[str]:
    who = changes.name(eid)
    have = list(changes[eid].get("features") or ())
    if not any(_open(pack, have, r) for r in table.up_to(table.die)):
        changes.notes.append(f"{who} has nothing new to learn.")
        return []
    for _ in range(TRIES):
        (n,) = dice.roll(1, table.die, label=f"{who} new feature")
        row = table.row(n)
        if _open(pack, have, row):
            break
    else:  # still unlucky: roll among the rows left, so the feature is never lost
        left = [r for r in table.up_to(table.die) if _open(pack, have, r)]
        (n,) = dice.roll(1, len(left), label=f"{who} new feature")
        row = left[n - 1]
    feature = pack.features.get(row.feature)
    if feature is None or feature.name not in have:  # what comes with it, the first time
        for item, spec in row.items.items():
            _give(changes, eid, item, max(0, sheet.roll(dice, spec, item)))
    more = ""
    if feature is not None:
        changes.set(eid, "features", [*have, feature.name])
        more = _gain(pack, changes, eid, feature, feature.name not in have, dice)
        if feature.draws and feature.name in have:
            card = cards.draw(dice, who)
            changes.set(eid, cards.DRAWN, cards.add(changes[eid], feature.name, card))
            changes.notes.append(f"{who} draws {card} for {feature.name}.")
        if feature.text:
            text = {**(changes[eid].get("feature_text") or {}), feature.name: feature.text}
            changes.set(eid, "feature_text", text)
    gained = (row.text or row.feature) + more
    changes.notes.append(f"{who} gains: {gained}.")
    return [gained]


def _gain(
    pack: RulesPack, changes: Changes, eid: str, feature: Feature, first: bool, dice: Dice
) -> str:
    """What taking a feature does to their numbers (D-367), in words for the slip. What it
    keeps away for good is over at once."""
    low, high = pack.ability_range
    said = []
    for ability, up in feature.gain.items() if first else ():
        now = sheet.ability({ability: changes[eid].get(ability)}, ability, 0)
        changes.set(eid, ability, max(low, min(high, now + up)))
        said.append(f"{pack.abilities[ability].name} up to {changes[eid][ability]:+d}")
    if feature.gain_hp is not None:
        up = max(0, sheet.roll(dice, feature.gain_hp, f"{changes.name(eid)} {feature.name} HP"))
        changes.set(eid, "max_hp", (sheet.max_hp(changes[eid]) or 0) + up)
        said.append(f"max HP {changes[eid]['max_hp']}")
    for condition in effects.active(changes[eid], changes.clock):
        if condition in feature.immune:
            sheet.lift_condition(changes, eid, condition)
            changes.notes.append(f"{changes.name(eid)} is no longer {condition}.")
    return f" ({', '.join(said)})" if said else ""


def find(pack: RulesPack, levels: Levels, changes: Changes, eid: str, dice: Dice) -> list[str]:
    """What turns up among the dead, given to ``eid``. Returns parts for the slip."""
    if not levels.find:
        return []
    table, depth, who = pack.creation.tables[levels.find], 0, changes.name(eid)
    parts: list[str] = []
    while True:
        (n,) = dice.roll(1, table.die, label=f"{who} find")
        row = table.row(n)
        found = f"{who} finds {row.text}." if row.text else f"{who} finds nothing."
        changes.notes.append(found)
        if row.text and not row.table:
            parts.append(row.text)
        for item, spec in row.items.items():
            _give(changes, eid, item, max(0, sheet.roll(dice, spec, item)))
        for name in (row.weapon, row.armor, row.hat):
            _give(changes, eid, name, 1 if name else 0)
        if row.silver is not None:
            silver = max(0, sheet.roll(dice, row.silver, f"{who} silver")) * row.silver_times
            coins = dict(changes[eid].get("coins") or {})
            have = coins.get("silver", 0)
            coins["silver"] = (have if type(have) is int else 0) + silver
            changes.set(eid, "coins", coins)
            changes.notes.append(f"{who} counts {silver} silver.")
        if row.relic and pack.magic and pack.magic.relics:
            names = list(pack.magic.relics)
            (pick,) = dice.roll(1, len(names), label=f"{who} find")
            _give(changes, eid, names[pick - 1], 1)
            changes.notes.append(f"{who} finds the {names[pick - 1]}.")
        if row.ritual and pack.magic and pack.magic.rituals:
            try:
                casting.learn_random(pack, changes, eid, dice)
            except IntentError as why:  # a class that can't use rituals finds no use for it
                changes.notes.append(f"It is no use: {why}.")
                if parts and parts[-1] == row.text:
                    parts[-1] = f"{row.text} (no use)"
        if not row.table or depth >= 2:
            return parts
        table, depth = pack.creation.tables[row.table], depth + 1


def _give(changes: Changes, eid: str, item: str, count: int) -> None:
    if count <= 0:
        return
    items = dict(changes[eid].get("items") or {})
    key = sheet.carried_key(changes[eid], (item,)) or item
    items[key] = items.get(key, 0) + count
    changes.set(eid, "items", items)


RISEN = "_risen"
"""Set once a character has come back after death as the pack's ``after_death`` class."""


def will_rise(pack: RulesPack, char: dict) -> bool:
    """A dead character who will come back as the pack's after-death class."""
    return bool(pack.creation.after_death) and not char.get(RISEN) and not char.get(CALLING)


def rise_again(pack: RulesPack, changes: Changes, party: list[str], dice: Dice) -> None:
    """Dead player characters come back once as the pack's after-death optional class:
    its kind is rolled, they keep their own class, and they return with 1 HP."""
    klass = pack.creation.classes.get(pack.creation.after_death)
    if klass is None:
        return
    for eid in party:
        if eid not in changes or not sheet.is_dead(changes[eid]):
            continue
        char, who = changes[eid], changes.name(eid)
        if not will_rise(pack, char) or casting.will_return(pack, char):
            continue  # a relic that brings them back goes first
        rows = calling(pack.creation, klass, dice)["rows"]
        kinds, have = [], list(char.get("features") or [])
        text = dict(char.get("feature_text") or {})
        low, high = pack.ability_range
        for tid, number in rows:
            row = pack.creation.tables[tid].row(number)
            if row.text:
                kinds.append(row.text)
            feature = pack.features.get(row.feature)
            if feature is not None:
                have.append(feature.name)
                if feature.text:
                    text[feature.name] = feature.text
            for ability, change in row.abilities.items():
                now = int(changes[eid].get(ability, 0) or 0)
                changes.set(eid, ability, max(low, min(high, now + change)))
        changes.set(eid, "features", have)
        changes.set(eid, "feature_text", text)
        changes.set(eid, CALLING, {"class": klass.id, "kinds": kinds})
        changes.set(eid, RISEN, True)
        changes.set(eid, "dead", False)
        changes.set(eid, "hp", 1)
        changes.set(eid, "bleeding", None)
        shown = f": {', '.join(kinds)}" if kinds else ""
        changes.notes.append(f"{who} comes back from death as {klass.name}{shown}, with 1 HP.")


GROWN = "_grown"
"""How often an animal companion has got better with the party."""
MOST = 5
"""The most times it does (D-286)."""
HP_DIE = 4
HARDER = {4: 6, 6: 8, 8: 10}
"""The next damage die up; a d10 or anything else stays as it is."""


def animals(changes: Changes, present: Collection[str]) -> list[str]:
    """The living animals travelling along that can still get better."""
    found = []
    for eid in present:
        char = changes[eid] if eid in changes else {}
        beast = char.get("pet_of") or char.get("creature") == "animal"
        if char.get("companion") is not True or not beast or casting.SUMMONED in char:
            continue
        if not sheet.is_dead(char) and char.get(GROWN, 0) < MOST:
            found.append(eid)
    return found


def animal_grows(changes: Changes, eid: str, dice: Dice) -> str:
    """An animal gets better: more HP, and every second time it hits harder. Returns the
    words for the player's slip."""
    char, times = changes[eid], changes[eid].get(GROWN, 0) + 1
    (gained,) = dice.roll(1, HP_DIE, label=f"{changes.name(eid)} HP")
    top = (sheet.max_hp(char) or 0) + gained
    changes.set(eid, "max_hp", top)
    changes.set(eid, GROWN, times)
    said = f"max HP {top}"
    if times % 2 == 0 and _hits_harder(changes, eid):
        said += ", hits harder"
    changes.notes.append(f"{changes.name(eid)} has grown with the party: {said}.")
    return said


def _hits_harder(changes: Changes, eid: str) -> bool:
    """The next damage die up for each attack; the rest of its row stays as it is written."""
    rows = changes[eid].get("attacks")
    if not isinstance(rows, list) or not rows:
        rows = [fight.attack_json(a) for a in fight.foe_attacks(changes[eid])]
    attacks = [dict(row) if isinstance(row, dict) else row for row in rows]
    better = False
    for row in attacks:
        try:
            roll = roll_of(row["damage"], "attack")
        except (KeyError, TypeError, ValueError):
            continue
        if roll.count and roll.sides in HARDER:
            row["damage"], better = str(replace(roll, sides=HARDER[roll.sides])), True
    if better:
        changes.set(eid, "attacks", attacks)
    return better
