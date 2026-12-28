"""Weapons at hand and the gear actions of a fight turn (issue #324).

A character keeps up to the pack's ``at_hand`` weapons ready: the one in hand, a shield,
and the rest in ``at_hand``. Drawing or swapping one, putting it away and dropping
something are free on the character's own turn. Picking something up from the ground or
taking a weapon out of the inventory, and putting armor or a helmet on or off, take the
action. What is dropped in a fight lies in the fight's ``ground`` list until picked up.

A special weapon or armor (D-136) goes in its slot as the pack's own item, with an
``finds_in_use`` row naming the find; put away, dropped or taken off, it is the find again.
A special weapon is never kept at hand: putting it away puts it in the pack. A special
shield, or a weapon the pack marks as a shield, goes in the shield slot when taken up, if a
hand is free for it: beside a one-handed weapon, never a two-handed one.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from aigm.core.delta import FIGHT_TARGET
from aigm.core.names import entity_title
from aigm.ruleset import (
    JSON,
    Action,
    Bar,
    Button,
    GearRow,
    GearView,
    IntentError,
    Resolution,
    StateDelta,
    StoryOnly,
)
from aigm.rulesets.d20 import carry, equipment, kit, lasting, lights, riding, treasure
from aigm.rulesets.d20 import fight as fights
from aigm.rulesets.d20.finds import DROPPED, IN_USE, in_use, records

if TYPE_CHECKING:
    from aigm.rulesets.d20 import D20
    from aigm.rulesets.d20.pack import Armor

AT_HAND = "at_hand"
GROUND = "ground"
FREE = ("draw", "stow", "drop", "visor", "recall")
"""Gear actions that are free on the character's own turn."""
SLOTS = ("armor", "helmet")
MOUNT = "mount"
"""The slot for armor put on one of the character's mounts (D-140)."""


def ready(char: JSON) -> list[str]:
    """The weapons kept at hand, besides the one in hand and the shield."""
    kept = char.get(AT_HAND)
    return [w for w in kept if isinstance(w, str)] if isinstance(kept, list) else []


def count(rules: D20, char: JSON) -> int:
    """Places at hand used: the rest, plus the one in hand and the shield. Two of the same
    small weapon share a place (D-140)."""
    hand = char.get("weapon") if rules._weapon(char) else None
    kept = [*ready(char), *([hand] if isinstance(hand, str) else [])]
    small = [w for w in kept if (rule := rules.pack.weapons.get(w)) and rule.small]
    pairs = sum(-(-small.count(w) // 2) for w in set(small))
    return len(kept) - len(small) + pairs + bool(char.get("shield"))


def _items(char: JSON) -> dict[str, int]:
    held = char.get("items")
    return dict(held) if isinstance(held, dict) else {}


def _take(items: dict[str, int], name: str) -> str | None:
    key = next((k for k in items if k.lower() == name.lower() and items[k] > 0), None)
    if key is not None:
        items[key] -= 1
        if not items[key]:
            del items[key]
    return key


def _slot(rules: D20, state: JSON, name: str) -> tuple[str, str] | None:
    """The slot and pack key of the special find ``name``, if it is a weapon or armor."""
    found = records(state).get(name)
    return treasure.slot_for(rules.pack, found) if found else None


def _free(rules: D20, char: JSON, slot: str, key: str) -> bool:
    """Room for a special weapon in hand, or a special shield in the other hand."""
    if slot == "weapon":
        return _hands_free(rules, char, key)
    weapon = rules._weapon(char)
    return (
        not char.get("shield")
        and not (weapon and weapon.grip == 2)
        and count(rules, char) < rules.pack.at_hand
    )


def is_shield(rules: D20, name: object) -> bool:
    """The pack marks ``name`` as a shield: it goes in the shield hand when taken up."""
    weapon = rules.pack.weapons.get(name) if isinstance(name, str) else None
    return bool(weapon and weapon.shield)


def _uses(char: JSON, slot: str, row: JSON | None) -> dict[str, JSON]:
    """The character's ``finds_in_use`` with ``slot`` set to ``row`` or emptied."""
    table = char.get(IN_USE)
    rest = {k: v for k, v in (table if isinstance(table, dict) else {}).items() if k != slot}
    return {**rest, slot: row} if row else rest


def _hands_free(rules: D20, char: JSON, name: str) -> bool:
    """A free hand for the weapon ``name``, and room at hand with it in hand (two of the
    same small weapon share a place, D-140)."""
    weapon = rules.pack.weapons.get(name)
    after = {**char, "weapon": name}  # taken up, so at hand keeps what it holds
    return (
        not rules._weapon(char)
        and not (weapon and weapon.grip == 2 and char.get("shield"))
        and count(rules, after) <= rules.pack.at_hand
    )


def resolve(rules: D20, action: Action, state: JSON) -> Resolution:
    chars, fight = state["entities"], state.get("fight")
    char = chars[action.actor]
    who = entity_title(char) or action.actor
    thing = str(action.params.get("item") or "")
    kept, items = ready(char), _items(char)
    held = char.get("weapon") if rules._weapon(char) else None
    special = in_use(char).get("weapon", {}).get("find") if held else None
    guard = in_use(char).get("shield", {}).get("find")

    def done(summary: str, **fields: object) -> Resolution:
        row = (char.get(IN_USE) or {}).get("weapon")
        if (
            fields.get("weapon")
            and isinstance(row, dict)
            and "weapon" not in in_use(char)
            and char.get(DROPPED) == row.get("item")
        ):  # another weapon in hand: a disarmed find waits with the dropped one (D-136)
            table = dict(fields.get(IN_USE, char.get(IN_USE)) or {})
            if table.get("weapon") is row or table.get("weapon") == row:
                del table["weapon"]
            fields[IN_USE] = {**table, DROPPED: row}
        deltas = [StateDelta("set", action.actor, k, v) for k, v in fields.items()]
        return Resolution(True, summary, deltas)

    if action.kind == "draw":
        if thing not in kept:
            raise IntentError(f"{who} has no {thing or 'weapon'} at hand")
        weapon = rules.pack.weapons[thing]
        if is_shield(rules, thing) and not char.get("shield"):  # beside the weapon in hand
            rest, fields = _without(kept, thing), {"shield": thing}
            both = rules._weapon(char)
            if held and both and both.grip == 2:  # a two-handed weapon is put away first
                if special:
                    items[special] = items.get(special, 0) + 1
                    fields |= {"items": items, IN_USE: _uses(char, "weapon", None)}
                else:
                    rest.append(held)
                fields["weapon"] = None
            return done(f"{who} takes up the {thing}", at_hand=rest, **fields)
        if weapon.grip == 2 and char.get("shield"):
            raise IntentError(f"the {thing} needs both hands, and {who} holds a shield")
        rest = _without(kept, thing)
        if special:  # a special find goes back in the pack, never at hand (D-136)
            items[special] = items.get(special, 0) + 1
            fields = {"items": items, IN_USE: _uses(char, "weapon", None)}
            return done(
                f"{who} puts {special} in the pack and draws the {thing}",
                weapon=thing,
                at_hand=rest,
                **fields,
            )
        rest += [held] if held else []
        verb = f"swaps the {held} for" if held else "draws"
        return done(f"{who} {verb} the {thing}", weapon=thing, at_hand=rest)
    if action.kind == "stow":
        shield = char.get("shield")
        names = {str(n).lower() for n in (shield, guard) if n}
        if shield and (thing.lower() in names or (not thing and not held)):
            if guard:  # a special shield goes back in the pack, by its name
                items[guard] = items.get(guard, 0) + 1
                fields = {"shield": None, "items": items, IN_USE: _uses(char, "shield", None)}
                return done(f"{who} puts {guard} away in the pack", **fields)
            if len(kept) + 1 >= rules.pack.at_hand:  # no room left at hand: into the pack
                items[shield] = items.get(shield, 0) + 1
                return done(f"{who} puts the {shield} away in the pack", shield=None, items=items)
            return done(f"{who} puts the {shield} away", shield=None, at_hand=[*kept, shield])
        if not held:
            raise IntentError(f"{who} has no weapon in hand")
        if special:  # a special find goes back in the pack, by its name
            items[special] = items.get(special, 0) + 1
            fields = {"weapon": None, "items": items, IN_USE: _uses(char, "weapon", None)}
            return done(f"{who} puts {special} away in the pack", **fields)
        if len(kept) + 1 >= rules.pack.at_hand:  # no room left at hand: into the pack
            items[held] = items.get(held, 0) + 1
            return done(f"{who} puts the {held} away in the pack", weapon=None, items=items)
        return done(f"{who} puts the {held} away", weapon=None, at_hand=[*kept, held])
    ground = list(fight.get(GROUND, [])) if fight else []
    if action.kind == "drop":
        if not fight:
            raise IntentError("outside a fight, the story says what is dropped")
        fields: dict[str, object] = {}
        if special and thing.lower() in (special.lower(), held.lower()):
            thing, fields["weapon"] = special, None
            fields[IN_USE] = _uses(char, "weapon", None)
        elif guard and thing.lower() in (guard.lower(), str(char.get("shield")).lower()):
            thing, fields["shield"] = guard, None
            fields[IN_USE] = _uses(char, "shield", None)
        elif thing and thing == held:
            fields["weapon"] = None
        elif thing and thing == char.get("shield"):
            fields["shield"] = None
        elif thing in kept:
            fields[AT_HAND] = _without(kept, thing)
        elif key := _take(items, thing):
            thing, fields["items"] = key, items
        else:
            raise IntentError(f"{who} has no {thing or 'such thing'} to drop")
        result = done(f"{who} drops the {thing}", **fields)
        fight = {**fight, GROUND: [*ground, thing]}
        return Resolution(True, result.summary, [*result.deltas, _fight(fight)])
    if action.kind == "pick_up":
        if fight and thing in ground:
            fight = {**fight, GROUND: _without(ground, thing)}
            fields = {}
            place = _slot(rules, state, thing)
            if place and place[0] in ("weapon", "shield") and _free(rules, char, *place):
                fields[place[0]] = place[1]
                fields[IN_USE] = _uses(char, place[0], _row(rules, state, thing, place[1]))
            elif is_shield(rules, thing) and _free(rules, char, "shield", thing):
                fields["shield"] = thing
            elif thing in rules.pack.weapons and _hands_free(rules, char, thing):
                fields["weapon"] = thing
            else:
                items[thing] = items.get(thing, 0) + 1
                fields["items"] = items
            result = done(f"{who} picks up the {thing}", **fields)
            return Resolution(True, result.summary, [*result.deltas, _fight(fight)])
        key = next((k for k in items if k.lower() == thing.lower()), None)
        found = next(
            (k for k, w in rules.pack.weapons.items() if w.improvised and k == thing), None
        )
        if key is None and found is not None:  # the GM says the scene has one (issue #372)
            if not _hands_free(rules, char, found):
                raise IntentError(f"{who} has no free hand for the {found}")
            return done(f"{who} grabs the {found}", weapon=found)
        place = _slot(rules, state, key) if key is not None else None
        if key is not None and place and place[0] == "shield":  # a special shield (D-136)
            if not _free(rules, char, *place):
                raise IntentError(f"{who} has no free hand for {key}")
            _take(items, key)
            fields = {"shield": place[1], "items": items}
            fields[IN_USE] = _uses(char, "shield", _row(rules, state, key, place[1]))
            return done(f"{who} takes up {key}", **fields)
        if place is None and is_shield(rules, key) and _free(rules, char, "shield", str(key)):
            _take(items, str(key))
            return done(f"{who} takes up the {key}", shield=key, items=items)
        weapon = place[1] if place and place[0] == "weapon" else key
        if key is None or weapon not in rules.pack.weapons:
            # Outside a fight, what lies here is the story's to move (D-176).
            raise StoryOnly(f"there is no {thing or 'such weapon'} to pick up")
        swap: dict[str, object] = {}
        if weapon != key and held:  # a special find swaps for the weapon in hand (issue #622)
            if special:
                back = {**items, special: items.get(special, 0) + 1}
                after, swap = {**char, "weapon": None, "items": back}, {"items": back}
                put = special
            else:
                after = {**char, "weapon": None, AT_HAND: [*kept, held]}
                swap, put = {AT_HAND: [*kept, held]}, f"the {held}"
            if _hands_free(rules, after, weapon):
                char, items = after, dict(swap.get("items", items))
            else:
                swap = {}
        if not _hands_free(rules, char, weapon):
            raise IntentError(
                f"{who} has no free hand, or already has {rules.pack.at_hand} weapons at hand"
            )
        _take(items, key)
        if weapon != key:  # a special find, wielded as its pack weapon (D-136)
            row = _row(rules, state, key, weapon)
            fields = {**swap, "weapon": weapon, "items": items, IN_USE: _uses(char, "weapon", row)}
            lead = f"puts {put} away and " if swap else ""
            return done(f"{who} {lead}takes {key} out of the pack", **fields)
        return done(f"{who} takes the {key} out of the pack", weapon=key, items=items)
    if action.kind == "recall":  # a legendary weapon flies back to hand (D-140)
        return _recall(rules, action, state, char, who)
    if action.kind == "visor":  # a two-mode helmet (D-140)
        helmet = rules.pack.helmets.get(char.get("helmet") or "")
        if helmet is None or helmet.visor is None:
            raise IntentError(f"{who} wears no helmet with a visor")
        down = not char.get(equipment.VISOR)
        verb = "lowers" if down else "raises"
        return done(f"{who} {verb} the visor", **{equipment.VISOR: down or None})
    slot = action.params.get("slot")
    if slot == MOUNT and rules.pack.gear.mount_armor:
        return _mount_armor(rules, action, char, who, items, thing)
    if slot not in SLOTS:
        raise IntentError("name armor or helmet")
    worn = char.get(slot)
    table = rules.pack.armor if slot == "armor" else rules.pack.helmets
    if action.kind == "take_off":
        if not worn:
            raise IntentError(f"{who} wears no {slot}")
        if find := in_use(char).get(slot, {}).get("find"):  # back in the pack by its name
            items[find] = items.get(find, 0) + 1
            fields = {slot: None, "items": items, IN_USE: _uses(char, slot, None)}
            busy = _donning(rules, action, state, slot, table.get(worn), on=False)
            extra = {equipment.VISOR: None} if slot == "helmet" else {}
            return done(f"{who} takes off {find}{busy[1]}", **fields, **busy[0], **extra)
        items[worn] = items.get(worn, 0) + 1
        busy = _donning(rules, action, state, slot, table.get(worn), on=False)
        extra = {equipment.VISOR: None} if slot == "helmet" else {}
        return done(
            f"{who} takes off the {worn}{busy[1]}",
            **{slot: None, "items": items},
            **busy[0],
            **extra,
        )
    if worn:
        raise IntentError(f"{who} already wears the {worn}")
    key = next((k for k in items if k.lower() == thing.lower()), None)
    place = _slot(rules, state, key) if key is not None else None
    if key is None or (key not in table and (place is None or place[0] != slot)):
        raise IntentError(f"{who} carries no {thing or slot} to put on")
    unfitted = list(char.get(kit.UNFITTED) or [])
    if key in unfitted:
        raise IntentError(f"the {key} must be refitted for {who} first, with tools and Crafting")
    if action.params.get("misfit") is True and rules.pack.gear.refit and place is None:
        line = f"the {key} was made for another body: it must be refitted before {who} wears it"
        delta = StateDelta("set", action.actor, kit.UNFITTED, [*unfitted, key])
        return Resolution(False, line[0].upper() + line[1:], [delta])  # D-140, issue #600
    _take(items, key)
    if place is not None:  # a special find, worn as its pack armor (D-136)
        fields = {slot: place[1], "items": items}
        fields[IN_USE] = _uses(char, slot, _row(rules, state, key, place[1]))
        busy = _donning(rules, action, state, slot, table.get(place[1]), on=True)
        return done(f"{who} puts on {key}{busy[1]}", **fields, **busy[0])
    busy = _donning(rules, action, state, slot, table[key], on=True)
    return done(f"{who} puts on the {key}{busy[1]}", **{slot: key, "items": items}, **busy[0])


def _donning(
    rules: D20, action: Action, state: JSON, slot: str, piece: Armor | None, on: bool
) -> tuple[JSON, str]:
    """In a fight, armor takes a round per point to put on or off, half (rounded up) with
    a helper present (D-140). The first round is this action; the rest are kept on the
    sheet and the piece counts only once it is on."""
    fight = state.get("fight")
    if not (rules.pack.gear.don_time and fight and piece and piece.value > 1):
        return {}, ""
    helper = action.params.get("helper")
    friends = [*(state.get("party") or []), *fight.get("pcs", [])]
    mate = state["entities"].get(helper) if isinstance(helper, str) else None
    helped = (
        mate is not None
        and helper != action.actor
        and helper in (state.get("scene") or {}).get("present", [])
        and (helper in friends or mate.get("companion") is True)
        and not mate.get("dead")
        and mate.get("hp", 1) > 0
    )  # an ally up and present, not a foe
    rounds = -(-piece.value // 2) if helped else piece.value
    if rounds <= 1:
        return {}, ""
    busy = {"slot": slot, "left": rounds, "on": on}  # this turn's upkeep counts the first
    return {equipment.DONNING: busy}, f" (busy {rounds - 1} more round{'s' * (rounds > 2)})"


def _mount_armor(
    rules: D20, action: Action, char: JSON, who: str, items: dict[str, int], thing: str
) -> Resolution:
    """Put armor on, or take it off, one of the character's mounts (D-140)."""
    owned = [k for k in items if k in rules.pack.mounts]
    ridden = char.get(riding.RIDING)
    mount = action.params.get("mount") or ridden or (owned[0] if len(owned) == 1 else None)
    if mount not in rules.pack.mounts or (mount not in owned and mount != ridden):
        raise IntentError(f"name which of {who}'s mounts")
    worn = dict(char.get(equipment.MOUNT_ARMOR) or {})
    if action.kind == "take_off":
        if mount not in worn:
            raise IntentError(f"the {mount.lower()} wears no armor")
        items[worn[mount]] = items.get(worn[mount], 0) + 1
        piece = worn.pop(mount)
        fields = {equipment.MOUNT_ARMOR: worn or None, "items": items}
        deltas = [StateDelta("set", action.actor, k, v) for k, v in fields.items()]
        return Resolution(True, f"{who} takes the {piece} off the {mount.lower()}", deltas)
    if mount in worn:
        raise IntentError(f"the {mount.lower()} already wears the {worn[mount]}")
    key = next((k for k in items if k in rules.pack.armor and k.lower() == thing.lower()), None)
    if key is None:
        raise IntentError(f"{who} carries no {thing or 'armor'} to put on the {mount.lower()}")
    _take(items, key)
    worn[mount] = key
    fields = {equipment.MOUNT_ARMOR: worn, "items": items}
    deltas = [StateDelta("set", action.actor, k, v) for k, v in fields.items()]
    return Resolution(True, f"{who} puts the {key} on the {mount.lower()}", deltas)


RECALLED = "recalled"
"""The fight round a special weapon was last recalled in: once a round (D-140)."""


def _recall(rules: D20, action: Action, state: JSON, char: JSON, who: str) -> Resolution:
    """The dropped or thrown special weapon whose power calls it back comes to hand, for
    its WP, once a round, wherever it lies (D-140)."""
    table = char.get(IN_USE) if isinstance(char.get(IN_USE), dict) else {}
    row = next(
        (
            r
            for r in (table.get("weapon"), table.get(DROPPED))
            if isinstance(r, dict) and r.get("item") == char.get("dropped_weapon")
        ),
        None,
    )
    power = next((p for p in (row or {}).get("powers") or [] if p.get("effect") == "recall"), None)
    if row is None or power is None:
        raise IntentError(f"{who} has no weapon lying apart that can be called back")
    if not _hands_free(rules, char, row["item"]):
        raise IntentError(f"{who} needs a free hand to catch the {row['find']}")
    fight = state.get("fight") or {}
    if fight and not fights.can_fight(fight, action.actor, char):
        raise IntentError(f"{who} can't act now")
    if fight and char.get(RECALLED) == fight.get("round"):
        raise IntentError(f"the {row['find']} can be called back once a round")
    if char.get("wp", 0) < power["wp"]:
        raise IntentError(f"{who} needs {power['wp']} WP to call the {row['find']} back")
    rest = {k: v for k, v in table.items() if k not in ("weapon", DROPPED)}
    sets: JSON = {
        "weapon": row["item"],
        "dropped_weapon": None,
        "weapon_away": None,
        "weapon_stuck": None,
        "wp": char.get("wp", 0) - power["wp"],
        IN_USE: {**rest, "weapon": row},
        RECALLED: fight.get("round") if fight else None,
    }
    deltas = [StateDelta("set", action.actor, k, v) for k, v in sets.items()]
    return Resolution(True, f"The {row['find']} flies back to {who}'s hand", deltas)


def _row(rules: D20, state: JSON, name: str, key: str) -> JSON:
    """A special find's slot row: its effects copied once, with a spell bound into it made
    ready to run while it is in the slot (D-140)."""
    found = records(state)[name]
    row: JSON = {"find": name, "item": key, "effect": found.get("effect")}
    powers = [dict(p) for p in treasure.effects(found)]  # never the record itself
    for power in powers:
        spell = rules.pack.spells.get(power.get("spell") or "")
        if power["effect"] == "bound_spell" and spell is not None:
            power["entry"] = lasting.make_entry(spell, power["power"], name, None)
    if len(powers) > 1 or any(set(p) - {"effect"} for p in powers):
        row["powers"] = powers
    return row


def _without(names: list[str], name: str) -> list[str]:
    i = names.index(name)
    return names[:i] + names[i + 1 :]


def _fight(fight: JSON) -> StateDelta:
    return StateDelta("set", FIGHT_TARGET, "", fight)


def schema(rules: D20) -> list[JSON]:
    weapons = [w for w in rules.pack.weapons if w != rules.pack.unarmed]

    def spec(kind: str, text: str, fields: JSON, *required: str) -> JSON:
        return {
            "description": text,
            "properties": {
                "kind": {"const": kind},
                "params": {"properties": fields, "required": list(required)},
            },
        }

    item = {"type": "string", "description": "Its name as the character's sheet shows it."}
    mount = rules.pack.gear.mount_armor
    slot = {"enum": [*SLOTS, *([MOUNT] if mount else [])]}
    fields = {
        "slot": slot,
        **(
            {"mount": {"type": "string", "description": "Which mount, for slot mount."}}
            if mount
            else {}
        ),
        **(
            {"helper": {"type": "string", "description": "Exact ID of someone who helps."}}
            if rules.pack.gear.don_time
            else {}
        ),
        **(
            {
                "misfit": {
                    "type": "boolean",
                    "description": "As game master: true when found or looted armor was made "
                    "for another kin or body shape than the wearer's.",
                }
            }
            if rules.pack.gear.refit
            else {}
        ),
    }
    visor = any(h.visor for h in rules.pack.helmets.values())
    return [
        spec(
            "draw",
            "Draw a weapon kept at hand, or swap the one in hand for it: free in a fight.",
            {"item": {"enum": weapons}},
            "item",
        ),
        spec("stow", "Put the weapon in hand away, at hand: free in a fight.", {}),
        spec(
            "drop",
            "In a fight: drop a weapon, a shield or a carried item to the ground (free).",
            {"item": item},
            "item",
        ),
        spec(
            "take_off",
            "Take off worn armor or a helmet (an action in a fight).",
            fields,
            "slot",
        ),
        spec(
            "put_on",
            "Put on armor or a helmet the character carries (an action in a fight).",
            {**fields, "item": item},
            "slot",
            "item",
        ),
        *([spec("visor", "Raise or lower the helmet's visor (free).", {})] if visor else []),
        *(
            [spec("recall", "Call a special weapon that can be recalled back to hand (free).", {})]
            if any(
                c.effect == "recall" or any(m.get("effect") == "recall" for m in c.more)
                for c in rules.pack.treasures
            )
            else []
        ),
    ]


def buttons(rules: D20, char: JSON, state: JSON, up: bool, acts: bool, why: str) -> list[Button]:
    """The fight panel's gear buttons: free ones need the character up, the rest the action."""
    fight = state.get("fight") or {}
    kept, items = ready(char), _items(char)
    held = char.get("weapon") if rules._weapon(char) else None
    held = in_use(char).get("weapon", {}).get("find", held) if held else None
    shield = in_use(char).get("shield", {}).get("find", char.get("shield"))
    slots = {k: _slot(rules, state, k) for k in items}
    loose = [
        *(fight.get(GROUND) or []),
        *(
            k
            for k in items
            if k in rules.pack.weapons or (slots[k] or ("",))[0] in ("weapon", "shield")
        ),
    ]
    droppable = [x for x in (held, shield, *kept, *items) if x]
    wearable = [
        k
        for k in items
        if k in rules.pack.armor or k in rules.pack.helmets or (slots[k] or ("",))[0] in SLOTS
    ]
    worn = [s for s in SLOTS if char.get(s)]
    busy = why or "Uses the action, already used this turn."

    def pick(names: list[str]) -> tuple[tuple[str, str], ...]:
        return tuple((n, n) for n in dict.fromkeys(names))

    return [
        Button(
            "draw", "Take in hand", up and bool(kept), why or "No other weapon at hand.", pick(kept)
        ),  # fmt: skip
        Button("stow", "Put away", up and bool(held or shield), why or "No weapon in hand."),
        Button("drop", "Drop", up and bool(droppable), why or "Nothing to drop.", pick(droppable)),
        Button(
            "pick_up_item",
            "Pick up",
            acts and bool(loose),
            busy if not acts else "Nothing on the ground or in the pack to pick up.",
            pick(loose),
        ),  # fmt: skip
        Button(
            "take_off",
            "Take off armor",
            acts and bool(worn),
            busy if not acts else "Wearing no armor or helmet.",
            tuple((s, s.capitalize()) for s in worn),
        ),  # fmt: skip
        Button(
            "put_on",
            "Put on armor",
            acts and bool(wearable),
            busy if not acts else "Carrying no armor or helmet.",
            pick(wearable),
        ),  # fmt: skip
    ]


def press(rules: D20, actor: str, button: str, option: str | None, state: JSON) -> tuple[str, JSON]:
    """The action kind and params for a pressed gear button."""
    if button == "pick_up_item":
        return "pick_up", {"item": option}
    if button == "take_off":
        return "take_off", {"slot": option}
    if button == "put_on":
        place = _slot(rules, state, option or "")
        slot = place[0] if place else "armor" if option in rules.pack.armor else "helmet"
        return "put_on", {"slot": slot, "item": option}
    return button, ({"item": option} if option else {})


MOVES = {"draw": "draw", "take": "pick_up_item", "stow": "stow"}
"""Items drawer buttons (issue #582) and the fight panel button each one is; both say
"Take in hand" or "Put away"."""


def view(rules: D20, actor: str, state: JSON) -> GearView:
    """The Items drawer by slot: worn, in hand, at hand, pack, with Take in hand and Put
    away on weapon rows. A pack row's button sits behind a tap (``folded``). In a fight a
    button shows only while the panel's would work, and pack rows have none: the panel's
    Pick up takes from the pack and says why it can't."""
    char = state["entities"][actor]
    items, uses = _items(char), in_use(char)
    panel = rules.panel(actor, state) if state.get("fight") else None
    offered = {b.id: b for b in panel.buttons} if panel else None

    def move(kind: str, name: str) -> Button | None:
        panel_id = MOVES[kind]
        label = "Put away" if kind == "stow" else "Take in hand"
        if offered is not None:
            pressed = offered.get(panel_id)
            if not pressed or not pressed.enabled:
                return None
            if pressed.options and name not in dict(pressed.options):
                return None
        return Button(f"gear:{kind}:{name}", label)

    def find(slot: str) -> str:
        return uses.get(slot, {}).get("find") or str(char.get(slot))

    worn = [
        GearRow(find(s), state="down" if s == "helmet" and char.get(equipment.VISOR) else "")
        for s in SLOTS
        if char.get(s)
    ]
    hand: list[GearRow] = []
    if rules._weapon(char):
        broken = "damaged" if char.get("weapon_damaged") else ""
        hand.append(GearRow(find("weapon"), state=broken, move=move("stow", "")))
    if char.get("shield"):
        hand.append(GearRow(find("shield"), move=move("stow", find("shield"))))
    lit = lights.held(char)
    if lit and lit != char.get("weapon") and items.get(lit):
        hand.append(GearRow(lit, state="lit"))
        items[lit] -= 1
    kept = ready(char)
    near = [GearRow(w, kept.count(w), move=move("draw", w)) for w in dict.fromkeys(kept)]
    pack = []
    for name, n in carry.carried({"items": items}).items():
        place = _slot(rules, state, name)
        base = place[1] if place and place[0] == "weapon" else name
        wield = not panel and base in rules.pack.weapons and _hands_free(rules, char, base)
        wield = wield or (
            not panel
            and not place
            and is_shield(rules, name)
            and _free(rules, char, "shield", name)
        )
        pack.append(GearRow(name, n, move=move("take", name) if wield else None, folded=True))
    room = carry.capacity(rules.pack, char)
    load = Bar("Load", carry.load(rules.pack, char), room) if room is not None else None
    slots = (("Worn", worn), ("In hand", hand), ("At hand", near), ("Pack", pack))
    return GearView(load, tuple((t, tuple(rows)) for t, rows in slots if rows))


def press_move(rules: D20, actor: str, button: str, state: JSON) -> tuple[str, JSON]:
    """The action kind and params for an Items drawer button, if the drawer offers it."""
    rows = (r for _, rows in view(rules, actor, state).slots for r in rows)
    row = next((r for r in rows if r.move and r.move.id == button), None)
    if row is None:
        raise IntentError(f"there is no button {button!r} now")
    _, kind, name = button.split(":", 2)
    return press(rules, actor, MOVES[kind], name or None, state)
