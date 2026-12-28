"""Torches, lamps and candles (book pp. 83 and 77, issue #411).

A light item names its radius in meters and a die. Lighting one is an action and needs
fire: a carried fire-starter, a fire or light the GM says is at hand, or a stretch and the
pack's kindling roll. A lit light takes a hand, so no two-handed or second weapon unless
the light is the weapon itself. It burns up to a shift; each stretch its die is rolled and
a 1 puts it out. A torch also rolls when it hits as a weapon, a candle when its bearer
attacks or is attacked. A light that goes out is used up, unless it burns fuel: then it
stays and takes a new dose of fuel when lit again.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from aigm.core.names import entity_title
from aigm.ruleset import JSON, Action, IntentError, Resolution
from aigm_d20 import treasure
from aigm_d20.finds import records

if TYPE_CHECKING:
    from aigm.dice import Dice
    from aigm_d20 import D20, _Changes

LIT = "lit"
"""Kept on a character holding a lit light: the item and the clock when it was lit."""
SHAKEN = ("hit", "fight")


def held(char: JSON) -> str | None:
    """The lit light the character holds: none once it is dropped or given away."""
    lit = char.get(LIT)
    item = lit.get("item") if isinstance(lit, dict) else None
    if item and (item == char.get("weapon") or (char.get("items") or {}).get(item)):
        return item
    return None


def tidy(state: JSON, changes: _Changes) -> None:
    """Put out a light its bearer no longer holds, so it isn't lit if picked up again."""
    for eid, char in state["entities"].items():
        if char.get(LIT) is not None and held(char) is None:
            changes.set(eid, LIT, None)


def in_hand(char: JSON) -> str:
    """A lit light that takes a hand besides the weapon, or ``""``."""
    item = held(char)
    return "" if item is None or item == char.get("weapon") else f"the lit {item.lower()}"


def schema(rules: D20) -> list[JSON]:
    from aigm_d20 import _action_spec

    names = [k for k, r in rules.pack.items.items() if r.light is not None]
    if not names:
        return []
    fields: JSON = {
        "item": {"enum": names},
        "out": {"type": "boolean", "description": "True to put the light out."},
        "fire_near": {
            "type": "boolean",
            "description": "As game master: true only when a fire or another light is at hand "
            "to light it from, with fire_reason.",
        },
        "fire_reason": {"type": "string"},
    }
    return [
        _action_spec(
            "light",
            "Light a torch, lamp or candle the character carries, or put it out. Code checks "
            "for fire and fuel; with neither, lighting it by hand takes a stretch and a roll.",
            fields,
            "item",
        )
    ]


def _fire(rules: D20, char: JSON) -> str | None:
    items = char.get("items") or {}
    return next((k for k in items if (r := rules.pack.items.get(k)) and r.fire), None)


def resolve(rules: D20, action: Action, state: JSON, dice: Dice) -> Resolution:
    from aigm_d20 import STRETCH, _Changes, roll_under

    char = state["entities"][action.actor]
    name = entity_title(char) or action.actor
    item = action.params.get("item")
    rule = rules.pack.items.get(item) if isinstance(item, str) else None
    if rule is None or rule.light is None:
        raise IntentError("name a light the pack knows")
    if action.params.get("out"):
        if held(char) != item:
            raise IntentError(f"{name}'s {item.lower()} isn't lit")
        changes = _Changes(state)
        if rule.light.get("fuel"):
            changes.set(action.actor, LIT, None)
            return Resolution(True, f"{name} puts out the {item.lower()}", changes.deltas)
        _out(rules, changes, action.actor, "")  # a torch or candle put out is spent
        return Resolution(True, f"{name} puts out the {item.lower()}: it is spent", changes.deltas)
    if not (char.get("items") or {}).get(item):
        raise IntentError(f"{name} carries no {item.lower()}")
    if held(char):
        raise IntentError(f"{name} already holds a lit {held(char).lower()}")
    changes = _Changes(state)
    fuel = rule.light.get("fuel")
    if fuel:
        if not (char.get("items") or {}).get(fuel):
            raise IntentError(f"the {item.lower()} needs {fuel.lower()}")
        _use(changes, action.actor, fuel)
    details: JSON = {"light": item, "radius": rule.light["radius"]}
    source = _fire(rules, char) or (
        str(action.params.get("fire_reason") or "a fire at hand")
        if action.params.get("fire_near")
        else None
    )
    if source is None:
        skill = rules.pack.kindle_skill
        if skill is None:
            raise IntentError(f"{name} has nothing to light the {item.lower()} with")
        if state.get("fight"):
            raise IntentError("lighting it by hand takes a stretch: not in a fight")
        attribute, chance = rules._target(char, skill, name)
        banes = rules._condition_banes(char, attribute, skill)
        boons = treasure.item_boons(char, skill, records(state))
        roll = roll_under(
            chance, boons, banes, dice, f"{name} {skill} to make fire", by=action.actor
        )
        details.update(rules._elapse(state, changes, STRETCH, dice, action.actor))
        details.update(skill=skill, roll=roll.kept, chance=chance)
        if not roll.success:
            return Resolution(
                False, f"{name} can't get a flame going ({roll.kept} against {chance})",
                changes.deltas, details,
            )  # fmt: skip
    changes.set(action.actor, LIT, {"item": item, "at": changes.clock})
    meters = rule.light["radius"]
    return Resolution(
        True, f"{name} lights the {item.lower()}, which lights {meters} m around", changes.deltas,
        details,
    )  # fmt: skip


def _use(changes: _Changes, eid: str, item: str) -> None:
    items = dict(changes[eid].get("items") or {})
    items[item] = items.get(item, 0) - 1
    if items[item] <= 0:
        del items[item]
    changes.set(eid, "items", items)


def _out(rules: D20, changes: _Changes, eid: str, why: str) -> str:
    item = held(changes[eid]) or ""
    changes.set(eid, LIT, None)
    rule = rules.pack.items[item]
    assert rule.light is not None
    if rule.light.get("fuel"):
        pass
    elif changes[eid].get("weapon") == item:  # the one in hand, not a spare in the pack
        changes.set(eid, "weapon", None)
    else:
        _use(changes, eid, item)
    return f"{changes.name(eid)}'s {item.lower()} goes out {why}"


def shake(rules: D20, changes: _Changes, eid: str, dice: Dice, when: str) -> str | None:
    """Roll a light's die when its bearer fights (``fight``) or a torch hits (``hit``)."""
    item = held(changes[eid])
    rule = rules.pack.items.get(item or "")
    if rule is None or rule.light is None or rule.light.get("shaken") != when:
        return None
    if dice.roll(1, rule.light["die"], label=f"{changes.name(eid)} {item}", by=eid)[0] > 1:
        return None
    return _out(rules, changes, eid, "in the fight")


def elapse(rules: D20, state: JSON, changes: _Changes, rounds: int, dice: Dice) -> list[str]:
    """Each stretch: roll each light's die, out on a 1; after a shift, out."""
    from aigm_d20 import SHIFT, STRETCH

    start, lines = changes.clock, []
    stretches = (start + rounds) // STRETCH - start // STRETCH
    for eid, before in state["entities"].items():
        if held(before) is None:
            continue
        lit, rule = before[LIT], rules.pack.items.get(held(before) or "")
        if rule is None or rule.light is None:
            continue
        for n in range(stretches):
            if (start // STRETCH + n + 1) * STRETCH - lit.get("at", 0) >= SHIFT:
                lines.append(_out(rules, changes, eid, "as it burns down"))
                break
            if (
                dice.roll(
                    1, rule.light["die"], label=f"{changes.name(eid)} {held(before)}", by=eid
                )[0]
                == 1
            ):
                lines.append(_out(rules, changes, eid, "with a gutter"))
                break
    return lines
