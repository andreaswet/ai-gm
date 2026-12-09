"""Legal choices and rolls for NPC responses to player attacks."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from aigm.core.names import entity_title
from aigm.ruleset import JSON, Action, FoeTurn, Pick
from aigm.rulesets.d20 import equipment, maneuvers

if TYPE_CHECKING:
    from aigm.dice import Dice
    from aigm.rulesets.d20 import D20, D20Roll


@dataclass(frozen=True)
class DefendedAttack(Action):
    defence: str = "take"


def action_choice(rules: D20, action: Action, state: JSON, pick: Pick | None) -> FoeTurn | None:
    if (
        action.kind != "attack"
        or action.params.get("topple")
        or (action.params.get("maneuver") in maneuvers.MANEUVERS)
    ):
        return None
    if pick is not None and pick.choice not in ("crit_attack", "push"):
        return None
    target = pick.option if pick and pick.choice == "crit_attack" else action.params.get("target")
    ranged = rules._is_ranged(state["entities"][action.actor], action.params)
    options = options_for(rules, state, action.actor, target, ranged)
    if options:
        char = state["entities"][target]
        return FoeTurn(
            target,
            entity_title(char) or target,
            options,
            tuple(state["fight"].get("log", [])),
            question="How should this foe react if the incoming strike hits?",
        )
    return None


def with_action_choice(action: Action, option: str) -> Action:
    return DefendedAttack(
        action.kind, action.actor, action.params, action.foes, action.surprise, option
    )


def options_for(
    rules: D20, state: JSON, actor: str, target: object, ranged: bool = False
) -> tuple[tuple[str, str], ...]:
    """How a foe may meet a strike: take it, dodge, or parry. Against a shot only a shield
    parries, so a monster can only dodge (issue #338)."""
    fight = state.get("fight")
    if not fight or not isinstance(target, str) or target not in rules._foes_up(state):
        return ()
    if (
        target not in fight["cards"]
        or any(target in fight.get(key, []) for key in ("acted", "reacted"))
        or maneuvers.partner(state, target)[0]
    ):
        return ()
    char = state["entities"][target]
    monster = char.get("creature") == "monster"
    attacker_is_monster = state["entities"][actor].get("creature") == "monster"
    options = []
    if monster:
        if rules.pack.npc and rules.pack.npc.monster_evade is not None:
            options = [("dodge", "Dodge")]
            if not attacker_is_monster and not ranged:
                options.append(("parry", "Parry"))
    elif "foe_kind" in char:
        if rules.pack.evade_skill:
            options.append(("dodge", "Dodge"))
        if not attacker_is_monster:
            options.extend(
                (f"parry:{w}", f"Parry with {w}")
                for w in equipment.parries(rules, char)
                if not ranged or w == char.get("shield")
            )
    return (("take", "Take the blow"), *options) if options else ()


def defend(
    rules: D20, action: Action, state: JSON, target: str, dice: Dice
) -> tuple[str, D20Roll, str] | None:
    if not isinstance(action, DefendedAttack) or action.defence == "take":
        return None
    ranged = rules._is_ranged(state["entities"][action.actor], action.params)
    if action.defence not in dict(options_for(rules, state, action.actor, target, ranged)):
        return None
    how, _, item = action.defence.partition(":")
    foe = state["entities"][target]
    weapon = rules.pack.weapons.get(item)
    reaction = rules._defend(how, foe, entity_title(foe) or target, dice, weapon, npc=True)
    return (how, reaction, item) if reaction else None
