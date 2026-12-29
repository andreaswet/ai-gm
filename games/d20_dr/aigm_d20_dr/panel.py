"""The fight panel, its buttons and the luck bar for d20_dr (D-035, D-122, issue #481).

The party acts in any order, so there is no turn order: the panel shows the actor's
buttons whenever they may act. Every button maps to an action ``resolve`` already knows.
"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from aigm.core.names import entity_title
from aigm.ruleset import JSON, Action, Bar, Button, Foe, IntentError, Panel, PanelRow
from aigm_d20_dr import aims, crew, effects, fight, sheet
from aigm_d20_dr.ground import UNIT, Ground
from aigm_d20_dr.sheet import Changes

if TYPE_CHECKING:
    from aigm_d20_dr import D20DR

Options = tuple[tuple[str, str], ...]
MOVES = {"move_in": ("toward",), "cover": ("behind",), "climb": ("onto",), "move_away": ()}
"""The buttons that move a character, and the field of the action their option fills."""


DOES = {
    aims.ATTACK: ("attacks {}", "attack {}"),
    aims.HOLD: ("holds here", "hold here"),
    aims.PROTECT: ("protects {}", "protect {}"),
    aims.KEEP_DISTANCE: ("keeps a distance", "keep a distance"),
    aims.RUN: ("falls back", "fall back"),
}
"""What one, or more, who follow an order do."""


def order_words(order: str, whom: str, many: bool = False) -> str:
    return DOES[order][many].format(whom)


def ordered(who: str) -> str:
    """Why a hero can give no more orders."""
    return f"{who} has given this round's order. The next can be given next round."


def luck_bar(char: JSON) -> tuple[Bar, ...]:
    luck, most = char.get("luck"), char.get("luck_die")
    if type(luck) is not int or type(most) is not int or most < 1:
        return ()
    return (Bar("Luck", luck, max(luck, most)),)


def state_word(rules: D20DR, char: JSON, clock: int) -> str:
    if sheet.is_dead(char):
        return "dead"
    if char.get("fled") is True:
        return "fled"
    if char.get("surrendered") is True:
        return "surrendered"
    if sheet.is_out(char, clock):
        return "out cold"
    if isinstance(char.get("bleeding"), dict):
        return "bleeding out"
    if sheet.hp(char) == 0:
        return "down"
    held = [c for c in effects.active(char, clock) if c in rules.pack.gear.conditions]
    return ", ".join(["standing", *held])


def person_fight(state: JSON) -> JSON | None:
    """The fight in progress when it is one between people, not a sea fight (D-124)."""
    fight_now = state.get("fight")
    return fight_now if isinstance(fight_now, dict) and not fight_now.get("sea") else None


def _foes_up(rules: D20DR, state: JSON) -> list[str]:
    fight_now = person_fight(state) or {}
    chars = state["entities"]
    clock = int(state.get("clock", 0))
    return [
        eid
        for eid in fight_now.get("foes") or ()
        if isinstance(chars.get(eid), dict)
        and sheet.can_fight(chars[eid], clock)
        and chars[eid].get("fled") is not True
        and chars[eid].get("surrendered") is not True
    ]


def party_here(state: JSON, actor: str) -> list[str]:
    """The player characters in the scene: the party members present, or the actor."""
    party = list(state.get("party") or [])
    present = (state.get("scene") or {}).get("present") or []
    here = [pc for pc in party if pc in present or pc == actor]
    return here or [actor]


def _treat_button(rules: D20DR, actor: str, state: JSON) -> Button | None:
    chars = state["entities"]
    allies = (state.get("fight") or {}).get("allies") or ()
    hurt = [
        (eid, entity_title(chars[eid]) or eid)
        for eid in (*party_here(state, actor), *allies)
        if isinstance(chars.get(eid), dict)
        and not sheet.is_dead(chars[eid])
        and (sheet.hp(chars[eid]) or 0) < (sheet.max_hp(chars[eid]) or 0)
    ]
    if not hurt:
        return None
    kit = any(sheet.carries(chars[actor], item) for item in rules.pack.treatment.items)
    return Button(
        "treat",
        "Treat wounds",
        enabled=kit,
        reason="" if kit else "Nothing to treat wounds with",
        options=tuple(hurt),
    )


def _targets(rules: D20DR, ground: Ground, actor: str, state: JSON, foes: Options) -> Options:
    """The foes the character can attack this turn, a shot from here or a blow after a walk,
    each with what the d20 must show and what the ground has to do with it."""
    changes = Changes(state)
    limit = fight.hand_feet(rules.pack, ground.move, changes[actor])
    shot = fight.hand_shoots(rules.pack, changes[actor])
    steps = 0 if shot else rules.steps_left(changes, ground, actor)
    out = []
    for foe, name in foes:
        if actor in ground.at and foe in ground.at:
            spot = ground.spot_for(actor, foe, [limit], steps)
            if spot is None:
                continue
            walk = ground.spots(actor, steps)[spot]
        else:
            spot, walk = None, 0
        told = []
        shifts = ground.shifts(actor, foe, shot, spot=spot)
        for word, shift in shifts:
            higher = "you stand higher" if shift < 0 else f"{name} stands higher"
            told.append(f"in cover {word.lower()}" if shot else higher)
        if walk:
            told.append(f"walk {walk} {UNIT}")
        need = fight.to_hit(rules.pack, changes, actor, foe, shot, shifts)
        out.append((foe, ", ".join([f"{name}: {need} or more", *told])))
    return tuple(out)


def _move_buttons(
    rules: D20DR, ground: Ground, actor: str, state: JSON, foes: Options
) -> tuple[Button, Button, Button, Button]:
    """Move closer, take cover, climb and move away, each with where it leads."""
    changes = Changes(state)
    who = changes.name(actor)
    held = fight.held(rules.pack, changes[actor], changes.clock)
    left = rules.steps_left(changes, ground, actor)
    why = ""
    if held:
        why = f"{who} is {held} and can't move."
    elif not left:
        why = f"{who} has no movement left this turn."
    closer, behind, onto = [], [], []
    if not why and actor in ground.at:
        here, spots = ground.at[actor], ground.spots(actor, left)
        for foe, name in foes:
            if ground.feet(actor, foe) and (spot := rules.step_to(changes, ground, actor, foe)):
                away = ground.feet(actor, foe, spot)
                end = f"ends {away} {UNIT} away" if away else "within reach"
                closer.append((foe, f"{name}: {end}"))
        for name, spot in ground.covers(actor, left).items():
            if spot != here:
                behind.append((name, f"Behind the {name}: {spots[spot]} {UNIT}"))
        for name, spot in ground.tops(actor, left).items():
            onto.append((name, f"Onto the {name}: {spots[spot]} {UNIT}"))
    near = f"is within {left} {UNIT}."
    rows = (
        ("move_in", "Move closer", closer, "No foe is left to move closer to.", ""),
        ("cover", "Take cover", behind, f"Nothing more that gives cover {near}", "defend"),
        ("climb", "Climb", onto, f"Nothing to climb {near}", ""),
    )
    move_in, cover, climb = (
        Button(key, label, bool(found), "" if found else why or none, tuple(found), group=group)
        for key, label, found, none, group in rows
    )
    corner = why or ("" if ground.away(actor, left) else "Nowhere is farther from the foes.")
    return (
        move_in,
        cover,
        climb,
        Button("move_away", "Move away", not corner, corner, group="defend"),
    )


def _order_buttons(ground: Ground, actor: str, state: JSON, foes: Options) -> list[Button]:
    """One button for everyone, one for the crew and one for each ally who listens; the
    options are the five orders. A hero gives one order a round."""
    changes, fight_now = Changes(state), state["fight"]
    who, up = changes.name(actor), ground.standing()
    allies = list(fight_now.get("allies") or ())
    out = [
        Button(
            f"order_{eid}",
            f"Order {changes.name(eid)}",
            False,
            f"{changes.name(eid)} refuses to fight: {crew.why_not(changes[eid])}",
            group="order",
        )
        for eid in crew.unwilling(changes, state)
    ]
    if not allies:
        return out
    here = [a for a in allies if a in up]
    if not here or actor in (fight_now.get("ordered") or ()):
        reason = ordered(who) if here else "Nobody with you can take orders now."
        return [Button("order_none", "Give an order", False, reason, group="order"), *out]
    options = (
        *((f"{aims.ATTACK}:{foe}", f"Attack {name}") for foe, name in foes),
        (aims.HOLD, "Hold here: stay put and fight whoever comes near"),
        (aims.PROTECT, f"Protect {who}: stay close and fight off attackers"),
        (aims.KEEP_DISTANCE, "Keep your distance: shoot, and stay out of reach"),
        (aims.RUN, "Fall back: get away from the foes"),
    )
    hands = [a for a in here if changes[a].get(crew.HAND_OF)]
    to = [("everyone", "everyone")] if len(here) > 1 else []
    if len(hands) > 1 and len(hands) < len(here):
        to.append(("crew", "the crew"))
    to += [(a, changes.name(a)) for a in here]
    return [
        Button(f"order_{key}", f"Order {name}", options=options, group="order") for key, name in to
    ] + out


def _reload_button(rules: D20DR, char: JSON, weapon: str) -> Button:
    shot = rules.pack.gear.shot
    loaded = bool(sheet.carries(char, shot))
    return Button(
        "reload",
        f"Reload the {weapon}",
        loaded,
        "" if loaded else f"No {shot} left",
        group="attack",
    )


def buttons(
    rules: D20DR, actor: str, state: JSON, ground: Ground | None = None
) -> tuple[Button, ...]:
    """The actor's buttons in a fight. In a place with shapes (``ground``) moving doesn't end
    the turn, so there is a button that does. The first ones show first on a phone."""
    chars = state["entities"]
    char = chars[actor]
    clock = int(state.get("clock", 0))
    out: list[Button] = []
    up = tuple((eid, entity_title(chars[eid]) or eid) for eid in _foes_up(rules, state))
    weapon = fight.weapon_in_hand(rules.pack, char)
    unloaded = weapon is not None and weapon.gun and weapon.name not in (char.get("loaded") or ())
    if up:
        label = f"Attack with the {weapon.name}" if weapon else "Attack"
        reason = f"The {weapon.name} is not loaded" if unloaded and weapon else ""
        targets = up
        if ground is not None and not reason:
            targets = _targets(rules, ground, actor, state, up)
            if not targets:
                shot = fight.hand_shoots(rules.pack, char)
                near = "in range and in sight" if shot else "within reach this turn"
                reason = f"No foe is {near}: move closer first."
        attack = Button("attack", label, not reason, reason, targets or up, group="attack")
        out.append(attack)
        if ground is not None:  # code knows who is close, so one attack button is enough
            if unloaded and weapon is not None:
                out.append(_reload_button(rules, char, weapon.name))
            move_in, cover, climb, away = _move_buttons(rules, ground, actor, state, up)
            orders = _order_buttons(ground, actor, state, up)
            first = 1 if orders and orders[0].enabled else 0
            out += [move_in, cover, Button("end_turn", "End turn"), *orders[:first], climb, away]
            out += orders[first:]
        elif weapon is not None and weapon.close is not None and not unloaded:
            out.append(
                Button(
                    "attack_close", f"Fire the {weapon.name} up close", options=up, group="attack"
                )
            )
    if unloaded and weapon is not None and not any(b.id == "reload" for b in out):
        out.append(_reload_button(rules, char, weapon.name))
    conditions = rules.pack.gear.conditions
    if any(c in conditions and conditions[c].escape for c in effects.active(char, clock)):
        out.append(Button("escape", "Break free", group="defend"))
    treat = _treat_button(rules, actor, state)
    if treat is not None:
        out.append(treat)
    # Someone out cold keeps theirs, and so do the dead when nobody else is left: a press lets
    # the round go on, and a relic may bring its carrier back.
    others = (chars.get(eid) for eid in party_here(state, actor) if eid != actor)
    if sheet.is_dead(char) and any(c and not sheet.is_dead(c) for c in others):
        why = f"{entity_title(char) or actor} is dead"
        return tuple(replace(button, enabled=False, reason=why) for button in out)
    return tuple(out)


def follows(changes: Changes, fight_now: JSON, ally: str) -> str:
    """What a companion or one of the crew does: the order they follow, or as they like."""
    row = (fight_now.get("orders") or {}).get(ally)
    if row is None:
        return "fights freely"
    return order_words(row["aim"], changes.name(row.get("on") or row.get("ward") or ally))


def panel(rules: D20DR, actor: str, state: JSON) -> Panel | None:
    chars = state["entities"]
    if not isinstance(chars.get(actor), dict):
        return None
    if state.get("fight") and person_fight(state) is None:
        return None  # a sea fight is played by ship turns (D-124)
    clock = int(state.get("clock", 0))
    fight_now = person_fight(state)
    party = party_here(state, actor)
    ground = rules.ground(Changes(state), fight_now, party)
    changes = Changes(state)
    fighters = fight_now or {}
    allies = list(fighters.get("allies") or ()) if ground is not None else []
    unwilling = crew.unwilling(changes, state) if ground is not None else []
    ids = [*party, *allies, *unwilling, *(fighters.get("foes") or ())]

    up = ground.standing() if ground is not None else {}

    def detail(eid: str) -> str:
        """How they are; in a place with shapes also what they stand on or behind, how far
        each is from the actor, and what the actor can still walk."""
        word = state_word(rules, chars[eid], clock)
        if ground is not None and eid in unwilling:
            return "refuses to fight" if word == "standing" else word
        if ground is None or eid not in up:
            return word
        if word == "standing":
            if eid in allies:
                word = follows(changes, fighters, eid)
            elif aims.running(fighters, eid):
                word = "running away"
            else:
                word = ground.posture(eid, actor) or word
        word = word.removeprefix("standing, ")  # a condition says enough, and rows are short
        if eid != actor:
            away = ground.feet(actor, eid)
            return f"{word}, {away} {UNIT} away" if away else word
        if fight.held(rules.pack, chars[eid], clock):
            return word
        return f"{word}, {ground.left(actor)} {UNIT} left to move"

    rows = tuple(
        PanelRow(
            eid,
            entity_title(chars[eid]) or eid,
            detail(eid),
            rules.health(chars[eid]),
        )
        for eid in dict.fromkeys(ids)
        if isinstance(chars.get(eid), dict)
    )
    if fight_now:
        return Panel(
            f"Round {fight_now.get('round', 1)}", rows, buttons(rules, actor, state, ground)
        )
    treat = _treat_button(rules, actor, state)
    if treat is None:
        return None
    rest = tuple(Button(f"rest_{kind}", f"{kind.capitalize()} rest") for kind in ("short", "long"))
    return Panel("Wounds", rows, (treat, *rest))


def press(rules: D20DR, actor: str, button: str, option: str | None, state: JSON) -> Action:
    shown = panel(rules, actor, state)
    pressed = next((b for b in shown.buttons if b.id == button), None) if shown else None
    if pressed is None:
        raise IntentError(f"no button {button!r}")
    if not pressed.enabled:
        raise IntentError(pressed.reason)
    if pressed.options and option not in dict(pressed.options):
        raise IntentError(f"pick one of {', '.join(dict(pressed.options))}")
    foes = tuple(Foe(eid) for eid in _foes_up(rules, state)) if state.get("fight") else ()
    if button in ("attack", "attack_close"):
        params: JSON = {"target": option, "close": button == "attack_close"}
        return Action("attack", actor, params, foes)
    if button.startswith("order_"):
        order, _, foe = str(option).partition(":")
        told: JSON = {"to": button.removeprefix("order_"), "order": order}
        return Action("order", actor, {**told, **({"target": foe} if foe else {})}, foes)
    if button in MOVES:
        return Action("move", actor, {key: option for key in MOVES[button]}, foes)
    if button.startswith("rest_"):
        return Action("rest", actor, {"length": button.removeprefix("rest_")}, foes)
    if button == "treat":
        return Action("treat", actor, {"target": option}, foes)
    return Action(button, actor, {}, foes)
