"""Prisoners, and what foes do once the whole party is down (D-035, issue #370).

A prisoner carries ``prisoner_of``: the ID of who holds them. Code sets and clears it; a
prisoner takes no part in a fight (``fight.can_fight``) and a bound player character can't
attack or handle gear until freed. When every player character and companion is down and
foes still stand, the AI as GM picks what the foes do from ``SPOILS`` with a reason, and
code applies it here.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from aigm import coins
from aigm.core.delta import SCENE_TARGET
from aigm.core.names import entity_title
from aigm.ruleset import JSON, Action, IntentError, Resolution, StateDelta
from aigm_d20 import fight as fights
from aigm_d20 import treasure
from aigm_d20.finds import records

if TYPE_CHECKING:
    from aigm.dice import Dice
    from aigm_d20 import D20, _Changes

PRISONER_OF = "prisoner_of"
SPOILS = (
    ("rob", "Rob them and leave"),
    ("capture", "Take them prisoner"),
    ("kill", "Finish them off"),
    ("leave", "Leave them lying"),
)
BOUND = ("attack", "carry", "take_prisoner", "pick_up", "use_item", "buy", "sell", "repair")
"""What a bound character can't do until freed."""


def action_specs() -> list[JSON]:
    def spec(kind: str, text: str, fields: JSON) -> JSON:
        return {
            "description": text,
            "properties": {
                "kind": {"const": kind},
                "params": {"properties": fields, "required": ["target"]},
            },
        }

    return [
        spec(
            "take_prisoner",
            "Outside a fight, bind someone present who surrendered or lies helpless (at 0 HP "
            "or knocked out) and keep them prisoner.",
            {"target": {"type": "string", "description": "Their exact ID."}},
        ),
        spec(
            "free_prisoner",
            "Free a prisoner: someone the actor holds, someone whose captor is gone or down, "
            "or the actor themselves slipping their own bonds (then name the skill to roll).",
            {
                "target": {"type": "string", "description": "The prisoner's exact ID."},
                "skill": {"type": "string", "description": "For slipping one's own bonds."},
            },
        ),
    ]


def bound(state: JSON, actor: str, kind: str) -> str | None:
    char = state["entities"].get(actor) or {}
    if char.get(PRISONER_OF) and kind in BOUND:
        return f"{entity_title(char) or actor} is a prisoner and must get free first"
    return None


def _helpless(char: JSON) -> bool:
    return (
        bool(char.get("surrendered")) or char.get("hp") == 0 or bool(char.get(fights.KNOCKED_OUT))
    )


def take(rules: D20, action: Action, state: JSON) -> Resolution:
    rules._outside_fight(action, state)
    chars = state["entities"]
    target = rules._present(state, action.params.get("target"), "prisoner", (action.actor,))
    char, who = chars[target], entity_title(chars[target]) or target
    name = entity_title(chars[action.actor]) or action.actor
    if char.get("dead"):
        raise IntentError(f"{who} is dead")
    if target in (state.get("party") or []) or char.get("companion") is True:
        raise IntentError(f"{who} is on the player's side")
    if char.get(PRISONER_OF):
        raise IntentError(f"{who} is already a prisoner")
    if not _helpless(char):
        raise IntentError(f"{who} hasn't surrendered and isn't helpless")
    deltas = [
        StateDelta("set", target, PRISONER_OF, action.actor),
        StateDelta("set", target, "surrendered", None),
    ]
    return Resolution(True, f"{name} binds {who} and keeps them prisoner", deltas)


def free(rules: D20, action: Action, state: JSON, dice: Dice) -> Resolution:
    rules._outside_fight(action, state)
    chars, actor = state["entities"], action.actor
    target = action.params.get("target")
    if target != actor:
        target = rules._present(state, target, "prisoner", (actor,))
    char, who = chars[target], entity_title(chars[target]) or target
    name = entity_title(chars[actor]) or actor
    holder = char.get(PRISONER_OF)
    if not holder:
        raise IntentError(f"{who} is not a prisoner")
    delta = [StateDelta("set", target, PRISONER_OF, None)]
    if target == actor:  # slipping one's own bonds takes a roll the GM names
        from aigm_d20 import roll_under

        skill = action.params.get("skill")
        if not isinstance(skill, str) or skill not in (*rules.pack.skills, *rules.pack.attributes):
            raise IntentError("name the skill used to slip free")
        attribute, chance = rules._target(char, skill, name)
        banes = rules._condition_banes(char, attribute, skill)
        boons = treasure.item_boons(char, skill, records(state))
        roll = roll_under(chance, boons, banes, dice, f"{name} {skill} to slip free", by=actor)
        word = "slips free" if roll.success else "fails to slip free"
        details = {
            "skill": skill,
            "target": chance,
            "roll": roll.kept,
            "slip": [*(["Bane", b] for b in banes), ["Roll", f"{roll.kept} against {chance}"]],
        }
        return Resolution(
            roll.success,
            f"{name} {word} ({skill} {roll.kept} against {chance})",
            delta if roll.success else [],
            details,
        )
    guard = chars.get(holder) or {}
    here = state.get("scene", {}).get("present", [])
    if (
        holder != actor
        and holder in here
        and holder not in (state.get("party") or [])
        and not guard.get("dead")
        and guard.get("hp", 1) > 0
        and not guard.get(PRISONER_OF)
    ):
        raise IntentError(f"{entity_title(guard) or holder} still guards {who}")
    return Resolution(True, f"{name} frees {who}", delta)


def party_down(fight: JSON, changes: _Changes) -> list[str]:
    """The player characters and companions in the fight who are alive."""
    side = [*fight["pcs"], *(f for f in fight["fighters"] if changes[f].get("companion") is True)]
    return [e for e in dict.fromkeys(side) if not changes[e].get("dead")]


def captor(fight: JSON, changes: _Changes) -> str | None:
    """The foe who decides: a standing leader first, else the first foe still up."""
    up = [
        f
        for f in fight["fighters"]
        if f not in fight["pcs"]
        and changes[f].get("companion") is not True
        and fights.can_fight(fight, f, changes[f])
    ]
    return next((f for f in up if changes[f].get("leader")), next(iter(up), None))


def question(fight: JSON, changes: _Changes, foe: str, log: list[str]) -> JSON:
    name = changes.name(foe)
    aim = changes[foe].get("aim")
    hint = f" Its kind usually wants to {aim}." if aim else ""
    return {
        "kind": "spoils",
        "foe": foe,
        "name": name,
        "options": SPOILS,
        "log": tuple(log),
        "waits": (),
        "question": f"Nobody on the player's side can fight. What do {name} and the other "
        f"foes do with them?{hint} Give a short reason.",
    }


def apply(rules: D20, changes: _Changes, fight: JSON, foe: str, pick: JSON, dice: Dice) -> JSON:
    """Apply the GM's pick for the beaten party. A missing pick leaves them lying."""
    from aigm_d20 import roll_under

    what = pick.get("target") if pick.get("target") in dict(SPOILS) else "leave"
    name = changes.name(foe)
    lines: list[str] = []
    party = party_down(fight, changes)
    foes = [
        f
        for f in fight["fighters"]
        if f not in party and f not in fight["pcs"] and fights.can_fight(fight, f, changes[f])
    ]
    if what == "rob":
        units = rules.pack.money
        loot = dict(changes[foe].get("items") or {})
        purse = coins.purse(changes[foe], units) if units else {}
        for eid in party:
            char = changes[eid]
            for item, count in (char.get("items") or {}).items():
                loot[item] = loot.get(item, 0) + count
            if units:
                coins.add(purse, coins.worth(coins.purse(char, units), units), units)
                changes.set(eid, coins.COINS, {})
            changes.set(eid, "items", {})
            lines.append(f"{changes.name(eid)} is robbed")
        changes.set(foe, "items", loot)
        if units:
            changes.set(foe, coins.COINS, purse)
    elif what == "capture":
        skill = rules.pack.death.heal_skill if rules.pack.death else None
        for eid in party:
            char, who = changes[eid], changes.name(eid)
            if char.get("hp") == 0 and not char.get(fights.KNOCKED_OUT) and skill:
                attribute, chance = rules._target(changes[foe], skill, name, npc=True)
                boons = treasure.item_boons(changes[foe], skill, changes.found)  # D-137
                roll = roll_under(
                    chance, boons, [], dice, f"{name} {skill} to keep {who} alive", by=foe
                )
                if not roll.success:
                    lines.append(f"{name} fails to keep {who} alive to take ({roll.kept})")
                    continue
                rules._recover(changes, eid, dice)
            changes.set(eid, PRISONER_OF, foe)
            changes.set(eid, fights.KNOCKED_OUT, None)
            lines.append(f"{who} is taken prisoner by {name}")
    elif what == "kill":
        for eid in party:
            changes.set(eid, "dead", True)
            lines.append(f"{changes.name(eid)} is killed")
    if what in ("rob", "leave"):
        for f in foes:
            changes.deltas.append(StateDelta("remove", SCENE_TARGET, "present", f))
        lines.append(f"{name} and the other foes leave")
    out: JSON = {"pick": what, "by": name, "lines": lines}
    if isinstance(pick.get("reason"), str) and pick["reason"].strip():
        out["reason"] = pick["reason"].strip()
    return out
