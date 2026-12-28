"""Summoned helpers, bringing back the dead and magic items (D-101, issue #387).

A summoned helper is a new character copied from a pack foe sheet, on the party's side as a
companion, with ``summoned`` saying who called it and when it leaves. A spell bound to an
item sits in the holder's ``bound_items``; WP stored in an item in ``wp_stores``."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from aigm.core.delta import CAMPAIGN_TARGET, SCENE_TARGET
from aigm.core.names import entity_title
from aigm.dice import BACKGROUND
from aigm.ruleset import JSON, Action, IntentError, Resolution, StateDelta
from aigm.rulesets.d20 import fight as fights
from aigm.rulesets.d20 import lasting, magic, treasure
from aigm.rulesets.d20.finds import HIDDEN, records
from aigm.rulesets.d20.magic import Spell

if TYPE_CHECKING:
    from aigm.dice import Dice
    from aigm.rulesets.d20 import D20, _Changes

SUMMONED = "summoned"
ATTACK_DICE = "attack_dice"
"""A summoned helper's damage dice on each attack that deals damage, set by power (#458)."""
BOUND = "bound_items"
STORES = "wp_stores"
FADES = "wp_stores_fade"
"""Sheet entry: when each item's stored WP fades on the clock (``None``: kept for good)."""
FIELDS = (SUMMONED, ATTACK_DICE, BOUND, STORES, FADES, "died_at", "raised")
EFFECTS = ("summon", "resurrect", "bind", "charge", "permanence")


def bound(char: JSON, item: object, spell: str) -> JSON | None:
    """The binding of ``spell`` to ``item`` the character holds, if any."""
    table = char.get(BOUND)
    row = table.get(item) if isinstance(table, dict) and isinstance(item, str) else None
    items = char.get("items") if isinstance(char.get("items"), dict) else {}
    if isinstance(row, dict) and row.get("spell") == spell and items.get(item, 0) > 0:
        return row
    return None


def stored(char: JSON, item: object) -> int:
    table = char.get(STORES)
    value = table.get(item) if isinstance(table, dict) and isinstance(item, str) else None
    return value if isinstance(value, int) else 0


def land(
    rules: D20,
    spell: Spell,
    changes: _Changes,
    action: Action,
    state: JSON,
    eid: str,
    power: int,
    fight: JSON | None,
    dice: Dice,
    row: JSON,
) -> JSON | None:
    """One of :data:`EFFECTS` on ``eid``; returns the fight, which a summon joins."""
    from aigm.rulesets.d20 import SHIFT

    params, caster = action.params, action.actor
    if spell.effect == "summon":
        return _summon(rules, spell, changes, caster, state, power, fight, dice, row)
    if spell.effect == "resurrect":
        row.update(_resurrect(rules, spell, changes, caster, eid, power, dice))
    elif spell.effect == "bind":
        item, inner = params.get("item"), params.get("bound_spell")
        _held(changes[caster], item)
        if inner not in magic.known(changes[caster]) or inner == spell.name:
            raise IntentError("name another spell the caster knows to bind")
        table = dict(changes[caster].get(BOUND) or {})
        table[str(item)] = {"spell": inner, "power": power}
        changes.set(caster, BOUND, table)
        row["bound"] = {"item": item, "spell": inner}
    elif spell.effect == "charge" and (
        find := treasure.mine(changes[caster], params.get("item"), records(state))
    ):
        _charge_find(spell, changes, caster, state, find, power, params.get("amount"), row)
    elif spell.effect == "charge":
        item = params.get("item")
        _held(changes[caster], item)
        amount = params.get("amount")
        have = changes[caster].get("wp", 0)
        if type(amount) is not int or not 0 < amount <= have:
            raise IntentError(f"store a number of WP the caster has (up to {have})")
        now = stored(changes[caster], item)
        room = (spell.amount * power if spell.amount else have) - now
        amount = max(0, min(amount, room))
        changes.set(caster, "wp", have - amount)
        table = {**(changes[caster].get(STORES) or {}), str(item): now + amount}
        changes.set(caster, STORES, table)
        fades = dict(changes[caster].get(FADES) or {})
        if fades.get(str(item), 0) is not None:  # a permanent store stays so (#419)
            fades[str(item)] = changes.clock + SHIFT
            changes.set(caster, FADES, fades)
        row["charged"] = {"item": item, "wp": stored(changes[caster], item)}
    elif spell.effect == "permanence":
        if params.get("item") is not None:
            row["permanent"] = _lasting_item(changes, caster, params["item"], power)
        else:
            name = params.get("keep")
            running = [e for e in lasting.entries(changes[eid]) if e["spell"] == name]
            if not running:
                raise IntentError(f"no running spell {name!r} on the target to keep")
            if running[0]["power"] != power:
                raise IntentError(f"cast it at {name}'s power level, {running[0]['power']}")
            kept = {k: v for k, v in running[0].items() if k != "concentration"}
            rest = [e for e in lasting.entries(changes[eid]) if e is not running[0]]
            changes.set(eid, lasting.LASTING, [*rest, {**kept, "until": None}])
            row["permanent"] = name
        row["will_lost"] = _lose_will(rules, changes, caster)
    return fight


def _charge_find(
    spell: Spell,
    changes: _Changes,
    caster: str,
    state: JSON,
    find: str,
    power: int,
    amount: object,
    row: JSON,
) -> None:
    """Charge fills a special find that stores WP, up to what it holds; it never fades."""
    found = records(state)[find]
    if found.get("effect") != "store_wp":
        raise IntentError(f"{find} can't store WP")
    have = changes[caster].get("wp", 0)
    if type(amount) is not int or not 0 < amount <= have:
        raise IntentError(f"store a number of WP the caster has (up to {have})")
    now = treasure.stored(found)
    room = min(treasure.STORE - now, spell.amount * power if spell.amount else have)
    amount = max(0, min(amount, room))
    changes.set(caster, "wp", have - amount)
    changes.deltas.append(treasure.record(state, {find: {treasure.STORED: now + amount}}))
    row["charged"] = {"item": find, "wp": now + amount}


def identify(rules: D20, action: Action, state: JSON, dice: Dice) -> Resolution:
    """Roll the study skill or a school to learn the spell a special find holds (p. 59): on
    a success it is known for good, to whoever holds it (D-137)."""
    from aigm.rulesets.d20 import roll_under

    char, actor = state["entities"][action.actor], action.actor
    who = entity_title(char) or actor
    if unknown := treasure.mine(char, action.params.get("item"), unknowns(state)):
        return _examine(rules, action, state, dice, unknown)
    found = records(state)
    key = treasure.mine(char, action.params.get("item"), found)
    if key is None:
        raise IntentError(f"{who} holds no special find called {action.params.get('item')!r}")
    row = found[key]
    if row.get("effect") not in treasure.SPELL_EFFECTS or not row.get("spell"):
        raise IntentError(f"{key} holds no spell to identify")
    if row.get(treasure.IDENTIFIED):
        raise IntentError(f"{key} is already identified: it holds {row['spell']}")
    magic_rules = rules.pack.magic
    if magic_rules is None:
        raise IntentError("these rules have no magic")
    owned = char.get("skills") if isinstance(char.get("skills"), dict) else {}
    tries = [magic_rules.study_skill, *(s for s in magic_rules.schools if s in owned)]
    chances = []
    for skill in (s for s in tries if s):
        try:
            chances.append((rules._target(char, skill, who)[1], skill))
        except IntentError:
            continue
    if not chances:
        raise IntentError(f"{who} has no skill to identify magic with")
    chance, skill = max(chances)
    banes = rules._condition_banes(char, rules._target(char, skill, who)[0], skill)
    boons = treasure.item_boons(char, skill, found)  # a held find's boon (D-137)
    roll = roll_under(chance, boons, banes, dice, f"{skill} roll to identify {key}")
    details: JSON = {
        "skill": skill,
        "target": chance,
        "roll": roll.kept,
        "natural": roll.natural,
        "slip": [
            *(["Boon", b] for b in boons),
            *(["Bane", b] for b in banes),
            ["Roll", f"{skill} {roll.kept} against {chance}"],
        ],
    }
    if not roll.success:
        return Resolution(False, f"{who} can't make out the magic in {key}", [], details)
    delta = treasure.record(state, {key: {treasure.IDENTIFIED: True}})
    return Resolution(
        True, f"{who} identifies the spell in {key}: {row['spell']}", [delta], details
    )


def unknowns(state: JSON) -> dict[str, JSON]:
    """Unknown contents on the campaign record, by item name (issue #593)."""
    table = (state.get("campaign") or {}).get(HIDDEN)
    return {k: v for k, v in table.items() if isinstance(v, dict)} if table else {}


def reveal(state: JSON, holder: str, key: str) -> tuple[str, list[StateDelta]]:
    """The true contents of the unknown ``key`` the holder carries, and the deltas that
    name it so: the item renamed, the record's entry gone."""
    true = str(unknowns(state)[key]["item"])
    items = dict(state["entities"][holder].get("items") or {})
    count = items.pop(key, 0)
    match = next((k for k in items if k.lower() == true.lower()), true)
    items[match] = items.get(match, 0) + count
    campaign = dict(state.get("campaign") or {})
    campaign[HIDDEN] = {k: v for k, v in unknowns(state).items() if k != key}
    return match, [
        StateDelta("set", holder, "items", items),
        StateDelta("set", CAMPAIGN_TARGET, "", campaign),
    ]


def _examine(rules: D20, action: Action, state: JSON, dice: Dice, key: str) -> Resolution:
    """A roll of the card's skill tells what an unknown find holds (issue #593); on a
    failure the GM's secret roll on the card's table says what it seems to be."""
    from aigm.rulesets.d20 import roll_under

    char, actor = state["entities"][action.actor], action.actor
    who = entity_title(char) or actor
    row = unknowns(state)[key]
    if row.get("guess"):
        raise IntentError(f"{who} already thinks the {key} is {row['guess']}")
    skill = str(row.get("skill"))
    attribute, chance = rules._target(char, skill, who)
    banes = rules._condition_banes(char, attribute, skill)
    roll = roll_under(chance, [], banes, dice, f"{skill} roll to tell what the {key} holds")
    details: JSON = {"skill": skill, "target": chance, "roll": roll.kept, "natural": roll.natural}
    if roll.success:
        true, deltas = reveal(state, actor, key)
        return Resolution(True, f"{who} sees what the {key} is: {true}", deltas, details)
    table = [str(t) for t in row.get("table") or [row["item"]]]
    (pick,) = dice.roll(1, len(table), label=f"{BACKGROUND}the GM's secret roll")
    guess = table[pick - 1]
    campaign = dict(state.get("campaign") or {})
    campaign[HIDDEN] = {**unknowns(state), key: {**row, "guess": guess}}
    delta = StateDelta("set", CAMPAIGN_TARGET, "", campaign)
    return Resolution(False, f"{who} thinks the {key} is {guess}", [delta], details)


def _lasting_item(changes: _Changes, caster: str, item: object, power: int) -> str:
    """Permanence on an item: its bound spell may be used any number of times, and its
    stored WP never fade (issue #419)."""
    _held(changes[caster], item)
    char, item = changes[caster], str(item)
    binding = (char.get(BOUND) or {}).get(item)
    if binding is None and stored(char, item) == 0:
        raise IntentError(f"the {item} holds no bound spell or stored WP to keep")
    if binding is not None:
        if binding["power"] != power:
            raise IntentError(f"cast it at the bound spell's power level, {binding['power']}")
        changes.set(caster, BOUND, {**char[BOUND], item: {**binding, "permanent": True}})
    if stored(char, item):
        changes.set(caster, FADES, {**(char.get(FADES) or {}), item: None})
    return f"what the {item} holds"


def _lose_will(rules: D20, changes: _Changes, caster: str) -> bool:
    """The caster gives up a point of the WP attribute for good, and max WP with it."""
    attribute, char = rules.pack.wp_attribute, changes[caster]
    if not isinstance(char.get(attribute), int):
        return False
    changes.set(caster, attribute, max(1, char[attribute] - 1))
    if isinstance(char.get("max_wp"), int):
        top = max(0, char["max_wp"] - 1)
        changes.set(caster, "max_wp", top)
        if char.get("wp", 0) > top:
            changes.set(caster, "wp", top)
    return True


def _held(char: JSON, item: object) -> None:
    items = char.get("items") if isinstance(char.get("items"), dict) else {}
    if not isinstance(item, str) or items.get(item, 0) < 1:
        raise IntentError("name an item the caster carries")


def _summon(
    rules: D20,
    spell: Spell,
    changes: _Changes,
    caster: str,
    state: JSON,
    power: int,
    fight: JSON | None,
    dice: Dice,
    row: JSON,
) -> JSON | None:
    """A helper from the pack's foe sheet, on the caster's side until the spell ends."""
    from aigm.rulesets.d20 import _Changes

    kind = spell.summons or ""
    sheet = rules.pack.foes[kind]
    slug = re.sub(r"[^a-z0-9_-]+", "-", kind.lower()).strip("-") or "helper"
    n = 1
    while f"{slug}-{n}" in state["entities"] or f"{slug}-{n}" in changes._copies:
        n += 1
    eid = f"{slug}-{n}"
    blank = _Changes({"entities": {eid: {}}})
    rules._copy_sheet(blank, eid, kind, sheet)
    value: JSON = {
        "kind": "character",
        "name": kind.replace("-", " ").capitalize(),
        **blank[eid],
        "companion": True,
        SUMMONED: {
            "by": caster,
            "until": lasting.until(spell, changes.clock),
            **({"concentration": True} if spell.duration == "concentration" else {}),
        },
    }
    if spell.amount:
        value.update(hp=spell.amount * power, max_hp=spell.amount * power)
    if spell.level_dice:  # its attacks hit harder at higher power (#458)
        value[ATTACK_DICE] = list(spell.level_dice[min(power, len(spell.level_dice)) - 1])
    changes.deltas.append(StateDelta("create", eid, "", value))
    changes.deltas.append(StateDelta("add", SCENE_TARGET, "present", eid))
    row["summoned"] = value["name"]
    if fight is None:
        return fight
    return fights.place(fights.join(fight, [eid], list(fight["pcs"]), dice), [eid])


def _resurrect(
    rules: D20, spell: Spell, changes: _Changes, caster: str, eid: str, power: int, dice: Dice
) -> JSON:
    """Bring back someone dead within the time the power level allows, one try each: the
    caster gives up a point of the WP attribute for good and the raised lose skill levels."""
    from aigm.rulesets.d20 import DAY, ROUND, SHIFT, STRETCH

    char, who = changes[eid], changes.name(eid)
    if not char.get("dead"):
        return {"note": f"{who} isn't dead"}
    if char.get("raised"):
        return {"note": f"{who} has already had their one try"}
    changes.set(eid, "raised", True)
    died = char.get("died_at")
    window = spell.within[min(power, len(spell.within)) - 1] if spell.within else "round"
    limit = {"round": ROUND, "stretch": STRETCH, "shift": SHIFT, "day": DAY, "week": 7 * DAY}[
        window
    ]
    if not isinstance(died, int) or changes.clock - died > limit:
        return {"note": f"{who} has been dead too long for this power"}
    _lose_will(rules, changes, caster)
    lost = spell.amount
    if spell.loss_dice:  # one roll, taken from each skill in the group (#458)
        lost = sum(dice.roll(*spell.loss_dice, label=f"{who} skill levels lost"))
    group = spell.loss_skills
    skills = {
        k: max(min(v, spell.loss_floor), v - lost)
        if not group or k in group or rules.pack.skills.get(k) in group
        else v
        for k, v in (char.get("skills") or {}).items()
    }
    for key, value in (("dead", None), ("died_at", None), ("death", None), ("hp", 1)):
        changes.set(eid, key, value)
    if skills:
        changes.set(eid, "skills", skills)
    return {"raised": True}


def brief_lines(row: JSON) -> list[str]:
    who = row["name"]
    if row.get("summoned"):
        return [f"A {row['summoned']} answers the call and fights at the caster's side."]
    if row.get("raised"):
        return [f"{who} draws breath again, weakened."]
    if bound_row := row.get("bound"):
        return [f"{bound_row['spell']} is bound into the {bound_row['item']}."]
    if charged := row.get("charged"):
        return [f"The {charged['item']} now holds {charged['wp']} WP."]
    if row.get("permanent"):
        cost = " The caster gives up some of their will for good." if row.get("will_lost") else ""
        if row["permanent"].startswith("what the "):
            return [f"{row['permanent'].capitalize()} will now last.{cost}"]
        return [f"{row['permanent']} on {who} will now last.{cost}"]
    return []


def expire(changes: _Changes, end: int, caster: str | None = None) -> list[str]:
    """Summoned helpers whose time is up, or whose caster's concentration broke, leave;
    WP stored in an item fades when its time is up."""
    lines: list[str] = []
    for eid in list(changes._entities):
        fades = (changes._copies.get(eid) or changes._entities[eid]).get(FADES)
        gone = [k for k, t in (fades or {}).items() if t is not None and t <= end]
        if gone and caster is None:
            keep = {k: v for k, v in fades.items() if k not in gone}
            changes.set(eid, FADES, keep)
            stores = {k: v for k, v in (changes[eid].get(STORES) or {}).items() if k not in gone}
            changes.set(eid, STORES, stores)
            lines += [f"The WP stored in the {k} fade" for k in gone]
        record = (changes._copies.get(eid) or changes._entities[eid]).get(SUMMONED)
        if not isinstance(record, dict):
            continue
        timed = record.get("until") is not None and record["until"] <= end and caster is None
        broken = caster is not None and record.get("concentration") and record["by"] == caster
        if timed or broken:
            changes.set(eid, SUMMONED, None)
            changes.set(eid, "companion", None)
            changes.deltas.append(StateDelta("remove", SCENE_TARGET, "present", eid))
            lines.append(f"{changes.name(eid)} fades away")
    return lines


def schema_fields() -> JSON:
    return {
        "item": {"type": "string", "description": "For a spell on an item: the item's name."},
        "bound_spell": {"type": "string", "description": "The spell to bind into the item."},
        "amount": {"type": "integer", "minimum": 1, "description": "WP to store."},
        "keep": {"type": "string", "description": "The running spell to make last."},
        "from_item": {
            "type": "string",
            "description": "Cast the spell bound into this carried item (its WP, no roll).",
        },
        "wp_from": {
            "type": "string",
            "description": "Pay the WP from the WP stored in this carried item first.",
        },
    }
