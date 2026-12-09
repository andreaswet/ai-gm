"""Weapons at hand and the gear actions of a fight turn (issue #324).

A character keeps up to the pack's ``at_hand`` weapons ready: the one in hand, a shield,
and the rest in ``at_hand``. Drawing or swapping one, putting it away and dropping
something are free on the character's own turn. Picking something up from the ground or
taking a weapon out of the inventory, and putting armor or a helmet on or off, take the
action. What is dropped in a fight lies in the fight's ``ground`` list until picked up.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from aigm.core.delta import FIGHT_TARGET
from aigm.core.names import entity_title
from aigm.ruleset import JSON, Action, Button, IntentError, Resolution, StateDelta

if TYPE_CHECKING:
    from aigm.rulesets.d20 import D20

AT_HAND = "at_hand"
GROUND = "ground"
FREE = ("draw", "stow", "drop")
"""Gear actions that are free on the character's own turn."""
SLOTS = ("armor", "helmet")


def ready(char: JSON) -> list[str]:
    """The weapons kept at hand, besides the one in hand and the shield."""
    kept = char.get(AT_HAND)
    return [w for w in kept if isinstance(w, str)] if isinstance(kept, list) else []


def count(rules: D20, char: JSON) -> int:
    """Weapons at hand: the rest, plus the one in hand and the shield."""
    return len(ready(char)) + bool(rules._weapon(char)) + bool(char.get("shield"))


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


def _hands_free(rules: D20, char: JSON, name: str) -> bool:
    """A free hand for the weapon ``name``, and room for one more weapon at hand."""
    weapon = rules.pack.weapons.get(name)
    return (
        not rules._weapon(char)
        and not (weapon and weapon.grip == 2 and char.get("shield"))
        and count(rules, char) < rules.pack.at_hand
    )


def resolve(rules: D20, action: Action, state: JSON) -> Resolution:
    chars, fight = state["entities"], state.get("fight")
    char = chars[action.actor]
    who = entity_title(char) or action.actor
    thing = str(action.params.get("item") or "")
    kept, items = ready(char), _items(char)
    held = char.get("weapon") if rules._weapon(char) else None

    def done(summary: str, **fields: object) -> Resolution:
        deltas = [StateDelta("set", action.actor, k, v) for k, v in fields.items()]
        return Resolution(True, summary, deltas)

    if action.kind == "draw":
        if thing not in kept:
            raise IntentError(f"{who} has no {thing or 'weapon'} at hand")
        weapon = rules.pack.weapons[thing]
        if weapon.grip == 2 and char.get("shield"):
            raise IntentError(f"the {thing} needs both hands, and {who} holds a shield")
        rest = [w for w in kept if w != thing] + ([held] if held else [])
        verb = f"swaps the {held} for" if held else "draws"
        return done(f"{who} {verb} the {thing}", weapon=thing, at_hand=rest)
    if action.kind == "stow":
        if not held:
            raise IntentError(f"{who} has no weapon in hand")
        return done(f"{who} puts the {held} away", weapon=None, at_hand=[*kept, held])
    ground = list(fight.get(GROUND, [])) if fight else []
    if action.kind == "drop":
        if not fight:
            raise IntentError("outside a fight, the story says what is dropped")
        fields: dict[str, object] = {}
        if thing and thing == held:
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
            if thing in rules.pack.weapons and _hands_free(rules, char, thing):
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
        if key is None or key not in rules.pack.weapons:
            raise IntentError(f"there is no {thing or 'such weapon'} to pick up")
        if not _hands_free(rules, char, key):
            raise IntentError(
                f"{who} has no free hand, or already has {rules.pack.at_hand} weapons at hand"
            )
        _take(items, key)
        return done(f"{who} takes the {key} out of the pack", weapon=key, items=items)
    slot = action.params.get("slot")
    if slot not in SLOTS:
        raise IntentError("name armor or helmet")
    worn = char.get(slot)
    if action.kind == "take_off":
        if not worn:
            raise IntentError(f"{who} wears no {slot}")
        items[worn] = items.get(worn, 0) + 1
        return done(f"{who} takes off the {worn}", **{slot: None, "items": items})
    if worn:
        raise IntentError(f"{who} already wears the {worn}")
    table = rules.pack.armor if slot == "armor" else rules.pack.helmets
    key = next((k for k in items if k in table and k.lower() == thing.lower()), None)
    if key is None:
        raise IntentError(f"{who} carries no {thing or slot} to put on")
    _take(items, key)
    return done(f"{who} puts on the {key}", **{slot: key, "items": items})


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
    slot = {"enum": list(SLOTS)}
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
            {"slot": slot},
            "slot",
        ),
        spec(
            "put_on",
            "Put on armor or a helmet the character carries (an action in a fight).",
            {"slot": slot, "item": item},
            "slot",
            "item",
        ),
    ]


def buttons(rules: D20, char: JSON, fight: JSON, up: bool, acts: bool, why: str) -> list[Button]:
    """The fight panel's gear buttons: free ones need the character up, the rest the action."""
    kept, items = ready(char), _items(char)
    held = char.get("weapon") if rules._weapon(char) else None
    loose = [*(fight.get(GROUND) or []), *(k for k in items if k in rules.pack.weapons)]
    droppable = [x for x in (held, char.get("shield"), *kept, *items) if x]
    wearable = [k for k in items if k in rules.pack.armor or k in rules.pack.helmets]
    worn = [s for s in SLOTS if char.get(s)]
    busy = why or "Uses the action, already used this turn."

    def pick(names: list[str]) -> tuple[tuple[str, str], ...]:
        return tuple((n, n) for n in dict.fromkeys(names))

    return [
        Button(
            "draw", "Draw or swap", up and bool(kept), why or "No other weapon at hand.", pick(kept)
        ),  # fmt: skip
        Button("stow", "Put weapon away", up and bool(held), why or "No weapon in hand."),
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


def press(rules: D20, actor: str, button: str, option: str | None) -> tuple[str, JSON]:
    """The action kind and params for a pressed gear button."""
    if button == "pick_up_item":
        return "pick_up", {"item": option}
    if button == "take_off":
        return "take_off", {"slot": option}
    if button == "put_on":
        slot = "armor" if option in rules.pack.armor else "helmet"
        return "put_on", {"slot": slot, "item": option}
    return button, ({"item": option} if option else {})
