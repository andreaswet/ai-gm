"""Rituals that reach past one body: what others feel, the weather and what the sea hides
(D-372). The pack's side is in ``magic``; ``casting`` calls these."""

from __future__ import annotations

from aigm.core.state import IN_SIGHT_OF
from aigm.dice import Dice
from aigm.ruleset import JSON
from aigm.rulesets.d20_dr import yard
from aigm.rulesets.d20_dr.magic import Effect
from aigm.rulesets.d20_dr.pack import RulesPack
from aigm.rulesets.d20_dr.pets import free_id
from aigm.rulesets.d20_dr.sheet import Changes

WINDS = {"stronger": 1, "weaker": -1}
"""What a caster may ask of the wind, and which way it shifts every ship's speed."""


def _level(pack: RulesPack, char: JSON) -> int | None:
    """Where on the reaction table someone stands, or ``None`` before their first reaction."""
    texts = [r.text for r in pack.reaction]
    return texts.index(char["reaction"]) if char.get("reaction") in texts else None


def smitten(pack: RulesPack, changes: Changes, eid: str) -> bool:
    """They already think as well of the party as anyone can."""
    return _level(pack, changes[eid]) == len(pack.reaction) - 1


def sway(effect: Effect, pack: RulesPack, changes: Changes, eid: str, dice: Dice) -> str:
    """One creature's reaction rises by the effect's ``amount``, or is rolled anew without
    one. A foe who now means well stands down. Returns the condition for someone who can't
    like the party better, if the effect has one."""
    name, level = changes.name(eid), _level(pack, changes[eid])
    if effect.amount and smitten(pack, changes, eid):
        if not effect.condition:
            changes.notes.append(f"{name} could not think better of the party.")
        return effect.condition
    if level is None or not effect.amount:
        total = sum(dice.roll(2, 6, label=f"{name} reaction"))
        level = pack.reaction.index(pack.reaction_for(total))
    row = pack.reaction[min(level + effect.amount, len(pack.reaction) - 1)]
    changes.set(eid, "reaction", row.text)
    changes.notes.append(f"{name} is now {row.text}.")
    if row.peace and eid in changes.foes:
        changes.set(eid, "surrendered", True)
        changes.notes.append(f"{name} gives up the fight.")
    return ""


def command_wind(effect: Effect, changes: Changes, caster: str, until: int, asked: object) -> None:
    """Every ship here sails faster or slower until then."""
    shift = effect.amount * WINDS.get(str(asked), 1)
    ship = changes[caster].get("own_ship")
    if not shift or ship not in changes:
        return
    near = [e for e in changes.ids() if changes[e].get(IN_SIGHT_OF) == ship]
    for eid in (ship, *near):
        if isinstance(changes[eid].get("ship"), dict):
            yard.add_boon(changes, eid, "speed", shift, until)
    speed = f"{abs(shift)} {'faster' if shift > 0 else 'slower'}"
    changes.notes.append(f"The wind turns {_word(shift)}: every ship sails {speed}.")


def _word(shift: int) -> str:
    return "stronger" if shift > 0 else "weaker"


def call(effect: Effect, pack: RulesPack, changes: Changes, caster: str) -> None:
    """What the sea hides comes up beside the party's ship. Without a ship the game master
    says where it rises."""
    ship, name = changes[caster].get("own_ship"), pack.ships[effect.foe].name
    if ship not in changes:
        changes.notes.append(f"{name} rises in the nearest water.")
        return
    eid = free_id(changes, effect.foe)
    place = {"kind": "place", "scale": "area", "label": name, IN_SIGHT_OF: ship}
    changes.create(eid, {**place, "ship": {"type": effect.foe}})
    changes.set(eid, "ship", {"type": effect.foe})  # a new ship is made of its type alone
    changes.notes.append(f"{name} rises near {changes.name(ship)}.")
