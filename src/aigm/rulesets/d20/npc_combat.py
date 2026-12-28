"""Legal choices and rolls for NPC responses to player attacks."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from aigm.core.names import entity_title
from aigm.ruleset import JSON, Action, FoeTurn, Pick
from aigm.rulesets.d20 import abilities, equipment, lasting, magic, maneuvers, spell_effects
from aigm.rulesets.d20 import fight as fights
from aigm.rulesets.d20.finds import records
from aigm.rulesets.d20.magic import Spell

if TYPE_CHECKING:
    from aigm.dice import Dice
    from aigm.rulesets.d20 import D20, D20Roll
    from aigm.rulesets.d20.pack import Weapon


@dataclass(frozen=True)
class DefendedAttack(Action):
    defence: str = "take"


def action_choice(rules: D20, action: Action, state: JSON, pick: Pick | None) -> FoeTurn | None:
    if action.kind == "cast":
        return _spell_choice(rules, action, state, pick)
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


def _spell_choice(rules: D20, action: Action, state: JSON, pick: Pick | None) -> FoeTurn | None:
    """How a foe meets a spell aimed at it that can be dodged, or parried with a shield like
    a shot (D-101). An area spell's dodges are named in the cast instead."""
    name = action.params.get("spell")
    spell = rules.pack.spells.get(name) if isinstance(name, str) else None
    target = action.params.get("target")
    if spell is None or spell.area or pick is not None:
        return None
    if spell.defence == "none" and (spell.trick or spell.effect not in spell_effects.HOSTILE):
        return None
    options = tuple(
        (key, label)
        for key, label in options_for(rules, state, action.actor, target, ranged=True)
        if "+" not in key
        and (spell.defence == "ranged" or not key.startswith("parry"))
        and spell.defence != "none"
    )
    options += _counters(rules, state, target, spell)
    if options and options[0][0] != "take":
        options = (("take", "Take the blow"), *options)
    if len(options) < 2 or not isinstance(target, str):
        return None
    char = state["entities"][target]
    return FoeTurn(
        target,
        entity_title(char) or target,
        options,
        tuple(state["fight"].get("log", [])),
        question="How should this foe meet the spell if it is cast?",
    )


def _counters(rules: D20, state: JSON, target: object, spell: Spell) -> tuple[tuple[str, str], ...]:
    """Counter-spells the target foe may cast at a player's spell (issue #418): known and
    ready, the WP there, and the caster within range."""
    fight = state.get("fight")
    if (
        spell.trick
        or not fight
        or not isinstance(target, str)
        or target not in rules._foes_up(state)
    ):
        return ()
    char = state["entities"][target]
    out = []
    for name in magic.known(char):
        counter = rules.pack.spells.get(name)
        if counter is None or counter.effect != "counter":
            continue
        reason, _ = lasting.reaction_levels(rules, char, target, counter, state)
        far = fights.distance(fight, target)
        if not reason and (not isinstance(counter.range, int) or far <= counter.range):
            out.append((f"counter:{name}", f"Counter with {name}"))
    return tuple(out)


def with_action_choice(action: Action, option: str) -> Action:
    return DefendedAttack(
        action.kind,
        action.actor,
        action.params,
        action.foes,
        action.surprise,
        option,
        board=action.board,
    )


def options_for(
    rules: D20, state: JSON, actor: str, target: object, ranged: bool = False
) -> tuple[tuple[str, str], ...]:
    """How a foe may meet a strike: take it, dodge, or parry. Against a shot only a shield
    parries, so a monster can only dodge (issue #338)."""
    fight = state.get("fight")
    if not fight or not isinstance(target, str) or target not in rules._foes_up(state):
        return ()
    char = state["entities"][target]
    if target not in fight["cards"] or maneuvers.partner(state, target)[0]:
        return ()
    if any(target in fight.get(key, []) for key in ("acted", "reacted")):
        return free_defences(rules, state, actor, target, ranged)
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
                for w, weapon in equipment.parries(rules, char).items()
                if not ranged or (w == char.get("shield") and not weapon.no_shot_parry)
            )
    return (("take", "Take the blow"), *options) if options else ()


def free_defences(
    rules: D20, state: JSON, actor: str, target: str, ranged: bool
) -> tuple[tuple[str, str], ...]:
    """A foe whose action is spent may still parry or dodge with an ability that doesn't
    use it, while its WP lasts (D-093)."""
    char = state["entities"][target]
    if "foe_kind" not in char or char.get("creature") == "monster":
        return ()
    out: list[tuple[str, str]] = []
    for ability in abilities.held(rules.pack.abilities, char):
        if abilities.wp_short(char, ability.wp, ""):
            continue
        if ability.effect == "free_dodge" and rules.pack.evade_skill:
            out.append((f"dodge+{ability.name}", f"Dodge with {ability.name}"))
        attacker_is_monster = state["entities"][actor].get("creature") == "monster"
        if ability.effect == "free_parry" and not attacker_is_monster:
            out.extend(
                (f"parry+{ability.name}:{w}", f"Parry with {w} ({ability.name})")
                for w, weapon in equipment.parries(rules, char).items()
                if not ranged or (w == char.get("shield") and not weapon.no_shot_parry)
            )
    return (("take", "Take the blow"), *out) if out else ()


def defend(
    rules: D20,
    action: Action,
    state: JSON,
    target: str,
    dice: Dice,
    feint: list[str] | None = None,
    used: Weapon | None = None,
) -> tuple[str, D20Roll, str, abilities.Ability | None] | None:
    if not isinstance(action, DefendedAttack) or action.defence == "take":
        return None
    ranged = rules._is_ranged(state["entities"][action.actor], action.params)
    if action.defence not in dict(options_for(rules, state, action.actor, target, ranged)):
        return None
    how, _, item = action.defence.partition(":")
    how, _, name = how.partition("+")
    struck = used or rules._wielded(state["entities"][action.actor])
    if how == "parry" and struck is not None and struck.no_parry:
        return None  # a blow that can't be parried (D-140)
    foe = state["entities"][target]
    weapon = rules.pack.weapons.get(item)
    banes = rules._song(state, target, True)
    banes += rules._parry_banes(how, struck)
    if action.params.get("drop") and rules.pack.gear.special_attacks:
        banes.append("a drop strike")  # D-140
    banes += feint or []
    reaction = rules._defend(
        how,
        foe,
        entity_title(foe) or target,
        dice,
        weapon,
        npc=True,
        banes=banes,
        found=records(state),
    )
    free = rules.pack.abilities.get(name) if name else None
    return (how, reaction, item, free) if reaction else None
