"""What the fight panel and the Abilities drawer offer a character: every button, whether it
can be pressed now, and why not. Pressing one is resolved by the ruleset (issue #816)."""

from __future__ import annotations

import json
from dataclasses import replace
from typing import TYPE_CHECKING

from aigm.core.names import entity_title
from aigm.ruleset import JSON, AbilityRow, Action, Bar, Button, Panel, PanelRow
from aigm.rulesets.d20 import (
    abilities,
    casting,
    crafts,
    equipment,
    experience,
    gear,
    knacks,
    maneuvers,
)
from aigm.rulesets.d20 import fight as fights
from aigm.rulesets.d20.schema import FREE_ACTIONS

if TYPE_CHECKING:
    from aigm.rulesets.d20 import D20

# How the fight panel groups its buttons (D-200); every other button is listed last.
PANEL_GROUPS = {
    "attack": "attack",
    **dict.fromkeys(("shoot", "topple", "weak_spot", "disarm", "grapple"), "special_attacks"),
    **dict.fromkeys(("move_in", "dash_in", "move_away", "dash_away", "crouch", "stand"), "move"),
    **dict.fromkeys(
        ("pick_up", "draw", "stow", "drop", "pick_up_item", "take_off", "put_on"), "gear"
    ),
    "hold": "end",
}
"""Where a fight's buttons stand; one with a ranged weapon in hand shoots instead of attacking."""
ICONS = {
    "attack": "strike",
    "shoot": "shoot",
    "special_attacks": "blades",
    "gear": "inventory",
    "escape": "away",
    "rally": "rally",
    "save_life": "treat",
    "wait": "wait",
    "rest_round": "rest",
}


def _standing(word: str) -> str:
    """The panel row's state word, left out when the HP beside it already says it (D-200)."""
    return "" if word in ("unhurt", "wounded") else f", {word}"


def _cards_word(cards: list[int]) -> str:
    """``card 3``, or ``cards 3, 8`` for a monster with several still to use (D-062)."""
    return f"card{'s' if len(cards) > 1 else ''} {', '.join(map(str, cards))}"


def _helpers(rules: D20, state: JSON, actor: str) -> list[str]:
    """The other player characters who can still help with an attack this round: present,
    able to fight, and their turn not had or spent (D-056)."""
    fight, chars = state.get("fight") or {}, state["entities"]
    here = state["scene"]["present"]
    busy = {*fight.get("acted", []), *fight.get("reacted", [])}
    return [
        p
        for p in fight.get("pcs", [])
        if p != actor
        and p in here
        and p in chars
        and p not in busy
        and fights.can_fight(fight, p, chars[p])
    ]


def _rest_button(rules: D20, actor: str, unit: str, state: JSON, why: str = "") -> Button:
    reason = why or rules._rest_reason(actor, unit, state)
    conditions = state["entities"][actor].get("conditions", []) if unit == "stretch" else []
    return Button(
        f"rest_{unit}",
        f"{unit.capitalize()} rest",
        not reason,
        reason,
        tuple((c, c.capitalize()) for c in conditions),
        intent=unit != "round",
    )


def _rest_ability_buttons(rules: D20, actor: str, state: JSON) -> list[Button]:
    """A stretch rest that also uses a paid ``rest_heal`` ability (D-093)."""
    char = state["entities"][actor]
    out = []
    for ability in abilities.held(rules.pack.abilities, char):
        if ability.effect == "rest_heal" and ability.wp:
            plain = _rest_button(rules, actor, "stretch", state)
            why = plain.reason or abilities.wp_short(char, ability.wp, ability.name)
            out.append(
                replace(
                    plain,
                    id=f"rest_stretch+{ability.name}",
                    label=f"Stretch rest with {ability.name}",
                    enabled=not why,
                    reason=why,
                )
            )
    return out


def panel(rules: D20, actor: str, state: JSON) -> Panel | None:
    from aigm.rulesets.d20 import ACTIVITY_TIME, _whole

    fight = state.get("fight")
    chars = state["entities"]
    if actor not in chars:
        return None
    if not fight:  # no fight, but someone may be at 0 HP
        tend = rules._death_buttons(actor, state)
        ids = dict.fromkeys([*(state.get("party") or [actor]), *rules._downed(state)])
        rows = tuple(
            PanelRow(
                e,
                entity_title(chars[e]) or e,
                fights.state_word(None, e, chars[e]),
                rules.health(chars[e]),
            )
            for e in ids
            if e in chars and "hp" in chars[e]
        )
        if tend:
            return Panel("Someone is down", rows, tend)
        session = experience.button(rules, actor, state)
        if rules.pack.rest and _whole(chars[actor].get("hp"), 1):
            return Panel(
                "Rest",
                rows,
                (
                    *(_rest_button(rules, actor, unit, state) for unit in ACTIVITY_TIME),
                    *_rest_ability_buttons(rules, actor, state),
                    *((session,) if session else ()),
                ),
            )
        return Panel("Session", rows, (session,)) if session else None
    used = fights.turn_used(fight, actor)
    left = rules._left(fight, actor, chars[actor]) if rules.pack.movement else 0
    started = bool(used["action"] or used["moved"] or used["free"])
    doing = ""  # what the character whose turn goes on still has (D-056)
    if (fight.get("turn") or {}).get("pc") == actor:
        doing = ", action used" if used["action"] else ""
        doing += f", {left} m left to move" if rules.pack.movement else ""
    rows = tuple(
        PanelRow(
            eid,
            entity_title(chars[eid]) or eid,
            _cards_word(fights.all_cards(fight, eid))
            + _standing(fights.state_word(fight, eid, chars[eid]))
            + (doing if eid == actor else "")
            + (", has acted" if eid in fight.get("acted", []) else "")
            + (", prone" if fights.is_prone(fight, eid) else "")
            + (
                f", {fights.distance(fight, eid, actor)} m away"
                if eid != actor and fights.distance(fight, eid, actor)
                else ""
            ),
            rules.health(chars[eid]),
            eid in fight.get("acted", []),
        )
        for eid in fights.acting_order(fight)
        if eid in chars and "hp" in chars[eid]
    )
    can = fights.can_fight(fight, actor, chars[actor]) if "hp" in chars[actor] else False
    why = "" if can else f"{entity_title(chars[actor]) or actor} can't act now."
    if can and actor in fight.get("reacted", []):  # only Hold back is left (D-044)
        why = f"{entity_title(chars[actor]) or actor} used their action this round."
    up = can and not why
    who = entity_title(chars[actor]) or actor
    acts = up and not used["action"]
    no_act = why or f"{who} has already used their action this turn."
    targets = tuple((eid, entity_title(chars[eid]) or eid) for eid in rules._foes_up(state))
    prone = fights.is_prone(fight, actor)
    can_move = up and bool(rules.pack.movement) and left > 0 and not prone
    no_move = why or (
        "This rules pack has no movement rules."
        if not rules.pack.movement
        else f"{who} is prone: stand up first."
        if prone
        else f"{who} has no movement left this turn."
    )
    can_dash = up and acts and bool(rules.pack.movement) and not prone
    far = tuple(t for t in targets if fights.distance(fight, t[0], actor) > 0)

    def no_far(can: bool, reason: str) -> str:
        return "Every foe is already close." if can and not far else reason

    no_dash = no_move if not rules.pack.movement or prone else no_act
    char = chars[actor]
    partner, held = maneuvers.partner(state, actor)
    tied = why or ("Not while grappling." if partner else "")
    unarmed = rules.pack.weapons.get(rules.pack.unarmed)
    weapon = unarmed if partner else rules._wielded(char)
    span, steps = rules._reach(weapon), 0 if prone else left  # moving first is free
    has_distance = rules.pack.movement is not None or (
        weapon is not None and weapon.reach is not None
    )
    on_board = fights.at(fight, actor) is not None
    near = (
        fights.in_walking_reach(fight, actor, [t[0] for t in targets], span, steps)
        if has_distance and on_board
        else {
            t[0]
            for t in targets
            if not has_distance or fights.distance(fight, t[0], actor) <= span + steps
        }
    )
    reach = tuple(t for t in targets if (not partner or t[0] == partner) and t[0] in near)
    kinds: tuple[str | None, ...] = (None,)
    if weapon is not None and len(weapon.types) > 1:
        kinds = tuple(weapon.types)
    helpers = [(None, "")] + [
        (h, f", helped by {entity_title(chars[h]) or h}") for h in _helpers(rules, state, actor)
    ]

    def options(
        kinds: tuple[str | None, ...], eligible: tuple[tuple[str, str], ...] = reach
    ) -> tuple[tuple[str, str], ...]:
        """Each target, with each damage type and each helper (D-056)."""
        return tuple(
            (
                target if kind is None and helper is None else json.dumps([target, kind, helper]),
                f"{label}{f' ({kind})' if kind else ''}{helped}",
            )
            for target, label in eligible
            for kind in kinds
            for helper, helped in helpers
        )

    strikes = options(kinds)
    disarm = options(
        (None,),
        tuple(
            t
            for t in reach
            if chars[t[0]].get("creature") != "monster" and rules._weapon(chars[t[0]])
        ),
    )
    grapple = options(
        (None,),
        tuple(
            t
            for t in targets
            if chars[t[0]].get("creature") != "monster"
            and not maneuvers.partner(state, t[0])[0]
            and fights.distance(fight, t[0], actor)
            <= rules._reach(unarmed) + (0 if prone else left)
        ),
    )
    weak = weapon is not None and rules._too_weak(chars[actor], weapon)
    unusable = (
        equipment.unusable(char, weapon, char.get("weapon"))
        if weapon and weapon is rules._weapon(char)
        else ""
    )
    no_attack = (
        no_act
        if up and not acts
        else why
        or unusable
        or (f"{who} is held: break free first." if held else "")
        or (
            f"{who} has no weapon in hand and no unarmed attack."
            if weapon is None
            else f"{who} is not strong enough to use that weapon."
            if weak
            else "No foe is within reach: move closer first."
        )
    )
    cards = fight["cards"]

    def card_of(option: str) -> str:  # a group sharing a card is named once, with its size
        eid, card = json.loads(option) if option.startswith("[") else (option, None)
        name = entity_title(chars[eid]) or eid
        if card is not None:  # one of a monster's cards (D-062)
            return f"{name}, card {card}"
        size = sum(1 for n in cards.values() if n == cards[eid])
        return f"{name} and {size - 1} more" if size > 1 else name

    later = tuple((o, card_of(o)) for o in rules._waitable(state, actor))
    no_wait = "Nobody acts later this round."
    can_hit = acts and weapon is not None and not weak and not unusable and bool(reach) and not held
    bow = weapon is not None and weapon.range is not None and not partner
    if bow:  # a ranged weapon only shoots (issue #338)
        can_hit, no_attack = False, f"{who} can't strike in melee with a ranged weapon."
    shot, no_shot = rules._shot_targets(state, actor, targets, partner, weapon)
    can_shoot = acts and not weak and not unusable and not held and bool(shot)
    no_shot = (no_act if up and not acts else why) or unusable or no_shot
    free_hand = (not weapon or weapon.grip == 1) and not (
        rules._weapon(char) and char.get("shield")
    )
    no_topple = tied or no_attack if rules.pack.evade_skill else "This rules pack has no topple."
    piercing = bool(weapon and weapon.piercing)
    no_weak = tied or no_attack if piercing else "Only a piercing weapon can find a weak spot."
    no_wait = f"{who} has already started their turn." if started else no_wait
    free = [
        Button(
            kind,
            {"crouch": "Crouch", "stand": "Stand up"}[kind],
            up and not partner and kind not in used["free"],
            tied
            or (
                f"{who} can do that only once a turn."
                if kind in used["free"]
                else f"{who} is {'already prone' if prone else 'on their feet'}."
            ),
        )
        for kind in FREE_ACTIONS
    ]
    ability_buttons = []
    for ability in abilities.held(rules.pack.abilities, char):
        if ability.effect not in abilities.ON_ATTACK or weapon is None:
            continue
        pool = shot if bow else reach
        fits = []
        for t in pool:
            strike = rules._strike(
                state, actor, t[0], weapon, bool(bow), 0, weapon is unarmed or bool(partner)
            )
            sneaking = ability.when == "sneak" and any(
                a.effect == "sneak" and not abilities.attack_reason(a, char, strike, True)
                for a in abilities.held(rules.pack.abilities, char)
            )
            if not abilities.attack_reason(ability, char, strike, sneaking):
                fits.append(t)
        usable = (can_shoot if bow else can_hit) and bool(fits)
        short = abilities.wp_short(char, ability.wp, ability.name)
        reason = (
            (no_shot if bow else no_attack)
            if not (can_shoot if bow else can_hit)
            else (short or f"No foe in reach fits {ability.name}.")
        )
        ability_buttons.append(
            Button(
                f"attack_ability:{ability.name}",
                f"{'Shoot' if bow else 'Attack'} with {ability.name}",
                usable and not short,
                reason,
                options(kinds, tuple(fits)),
            )
        )
    for ability in abilities.held(rules.pack.abilities, char):
        if ability.effect not in abilities.VARIANTS or weapon is None:
            continue
        short = abilities.wp_short(char, ability.wp, ability.name)
        one_hand = weapon.grip == 1 and weapon.range is None and weapon is not unarmed
        if ability.effect == "twin_shot":
            can, why_not, picks = bow and can_shoot, no_shot, options(kinds, shot)
            if not bow:
                why_not = f"{ability.name} needs a shooting weapon in hand."
        elif ability.effect == "cleave":
            picks = tuple(
                (f"{a}|{b}", f"{x} and {y}")
                for i, (a, x) in enumerate(reach)
                for b, y in reach[i + 1 :]
            )
            can = can_hit and "slash" in weapon.types and bool(picks)
            why_not = no_attack if not can_hit else "Needs a slashing weapon and two foes."
        elif ability.effect == "dual_wield":
            spare = any(rules._one_handed_melee(w) for w in gear.ready(char))
            can, picks = can_hit and one_hand and spare, strikes
            why_not = no_attack if not can_hit else "Needs a one-handed weapon in each hand."
        else:  # throw_melee
            picks = options((None,), targets)
            can = acts and one_hand and not partner and bool(targets)
            why_not = no_act if not acts else "Needs a one-handed melee weapon in hand."
        if ability.skills and weapon.skill not in ability.skills:
            can, why_not = False, f"{ability.name} works only with {', '.join(ability.skills)}."
        ability_buttons.append(
            Button(
                f"attack_ability:{ability.name}",
                f"{'Throw' if ability.effect == 'throw_melee' else 'Attack'} with {ability.name}",
                bool(can) and not short,
                short or why_not,
                picks,
            )
        )
    buttons = (
        Button("attack", "Attack", can_hit, no_attack, strikes),
        *(
            (
                Button("escape", "Break free", acts, no_act)
                if held
                else Button("release", "Release", up, why),
            )
            if partner
            else ()
        ),
        *rules._death_buttons(actor, state),
        *ability_buttons,
        Button(
            "topple",
            "Topple",
            can_hit and not partner and bool(rules.pack.evade_skill),
            no_topple,
            options((None,)),
        ),
        Button(
            "weak_spot",
            "Find weak spot",
            can_hit and not partner and piercing,
            no_weak,
            strikes,
        ),
        Button(
            "disarm",
            "Disarm",
            can_hit and not partner and bool(disarm),
            tied or "Requires an armed foe in reach that isn't a monster.",
            disarm,
        ),
        Button(
            "grapple",
            "Grapple",
            acts and not partner and free_hand and bool(grapple) and bool(rules.pack.unarmed),
            tied or "Requires a free hand and a foe you can grapple.",
            grapple,
        ),
        Button("shoot", "Shoot or throw", can_shoot, no_shot, options(kinds, shot)),
        Button("move_in", "Move closer", can_move and bool(far), no_far(can_move, no_move), far),
        Button("dash_in", "Dash closer", can_dash and bool(far), no_far(can_dash, no_dash), far),
        Button("move_away", "Move away", can_move, no_move),
        Button("dash_away", "Dash away", can_dash, no_dash),
        Button(
            "pick_up",
            "Pull weapon free" if char.get("weapon_stuck") else "Pick up weapon",
            acts
            and not partner
            and not rules._weapon(char)
            and bool(char.get("dropped_weapon"))
            and (char.get("weapon_away") or 0) <= rules._left(fight, actor, char),
            no_act
            if up and not acts
            else tied
            or (
                f"The weapon lies {char['weapon_away']} m away: not enough movement left."
                if char.get("dropped_weapon") and char.get("weapon_away")
                else "No dropped weapon to pick up."
            ),
        ),
        *free,
        *gear.buttons(rules, char, state, up and not partner, acts and not partner, tied),
        Button(
            "wait",
            "Wait",
            up and not partner and not started and bool(later),
            tied or no_wait,
            later,
        ),
        Button("hold", "End my turn" if started else "End turn", can, why),
        *(
            (_rest_button(rules, actor, "round", state, "" if acts else no_act),)
            if rules.pack.rest
            else ()
        ),
    )
    groups = PANEL_GROUPS | ({"attack": "special_attacks", "shoot": "attack"} if bow else {})
    shown = []
    for button in buttons:
        special = button.id.startswith("attack_ability:")
        group = "special_attacks" if special else groups.get(button.id, "")
        icon = ICONS.get(group) or ICONS.get(button.id, "")
        shown.append(replace(button, group=group, icon=icon))
    most = left + used["moved"]
    moves = Bar("m", left, most) if up and most else None
    log = tuple(fight.get("log", []))
    return Panel(f"Round {fight['round']}", rows, tuple(shown), log, moves=moves)


def ability_rows(rules: D20, actor: str, state: JSON) -> tuple[AbilityRow, ...]:
    """The Abilities drawer for ``actor`` (D-093)."""
    from aigm.rulesets.d20 import NOT_FIGHTERS

    char = state["entities"].get(actor)
    if char is None:
        return ()
    rows: list[AbilityRow] = []
    present = (state.get("scene") or {}).get("present", [])
    party = set(state.get("party") or [actor])
    for ability in abilities.held(rules.pack.abilities, char):
        cost = f"{ability.wp} WP" if ability.wp else ""
        use, note = None, ""
        if ability.effect in abilities.PASSIVE and ability.effect not in abilities.NEEDS:
            note = "Always on."
        elif reason := abilities.not_built(ability):
            note = reason
        elif ability.effect in abilities.ON_TEST:
            note = "Say it when you try something it fits; it is added to the roll."
        elif ability.effect == "camp":
            note = (
                "Name it on a shift rest in the wild."
                if ability.wp
                else "Works on every shift rest in the wild."
            )
        elif ability.effect == "cook":
            note = "Name it when you cook."
        elif ability.effect in ("craft", "smash_object"):
            note = (
                "Say what you make, sharpen or tan with it." if ability.effect == "craft" else ""
            ) + (" Name it when you break an object." if crafts.smash_dice(ability) else "")
            note = note.strip()
        elif (
            ability.effect in (*abilities.ON_ATTACK, *abilities.VARIANTS)
            and ability.effect not in abilities.OWN_ACTION
        ):
            note = f"In a fight, pick Attack with {ability.name}, or say it as you attack."
        elif ability.effect in abilities.AT_DEFENCE:
            note = "Offered when a blow is about to land."
        elif ability.effect == "rest_heal":
            note = "Pick Stretch rest with it." if ability.wp else "Works on every stretch rest."
        elif ability.effect == "fear_immune":
            note = "Offered when fear strikes."
        elif ability.effect in ("extra_card", "free_push"):
            note = (
                "Two cards, and two turns, each round of a fight"
                if ability.effect == "extra_card"
                else "Offered when you push a roll, instead of a condition"
            ) + (" while no one of the party is with you." if ability.when else ".")
        elif ability.effect == "two_spells":
            note = "In a fight, name it as you cast a second, different spell this turn."
        elif ability.effect == "fall":
            note = "Used when you fall: each WP takes off a die."
        elif ability.effect == "water":
            note = "Always on in water."
        else:
            reason = rules._ability_reason(actor, ability, state)
            fight = state.get("fight")
            if not reason and fight and (why := rules.cannot_act(Action("ability", actor), state)):
                reason = why[0].upper() + why[1:] + "."
            options: tuple[tuple[str, str], ...] = ()
            if ability.effect == "inspire":
                options = (("allies", "A boon for allies"), ("foes", "A bane for foes"))
            if ability.effect == "mark_prey":
                options = tuple(
                    (e, entity_title(state["entities"][e]) or e)
                    for e in present
                    if e in state["entities"]
                    and e not in party
                    and state["entities"][e].get("kind") not in NOT_FIGHTERS
                )
                if not options and not reason:
                    reason = "Nobody here to mark."
            if ability.effect in ("animal_companion", "disguise"):
                beast = ability.effect == "animal_companion"
                options = tuple(
                    (e, entity_title(state["entities"][e]) or e)
                    for e in present
                    if e in state["entities"]
                    and e not in party
                    and e != actor
                    and state["entities"][e].get("kind") == "character"
                    and (state["entities"][e].get("creature") == "animal") == beast
                )
                if ability.effect == "disguise" and char.get(knacks.DISGUISE):
                    options = (("", "Drop the disguise"), *options)
                if not options and not reason:
                    reason = "No animal here." if beast else "Nobody here to copy."
            use = Button(
                f"ability:{ability.name}",
                f"Use {ability.name}",
                enabled=not reason,
                reason=reason,
                options=options,
            )
        rows.append(AbilityRow(ability.name, ability.text, cost, use, note))
    rows += [AbilityRow(*row) for row in casting.rows(rules, actor, state)]
    return tuple(rows)
