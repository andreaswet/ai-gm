"""The fight panel, its buttons and the luck bar for d20_dr (D-035, D-122, issue #481).

The party acts in any order, so there is no turn order: the panel shows the actor's
buttons whenever they may act. Every button maps to an action ``resolve`` already knows.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from typing import TYPE_CHECKING

from aigm.core.names import entity_title
from aigm.ruleset import (
    JSON,
    WALK_TO,
    Action,
    Bar,
    Button,
    Foe,
    IntentError,
    Panel,
    PanelRow,
)
from aigm.rulesets.d20_dr import (
    aims,
    captain,
    captives,
    casting,
    effects,
    features,
    fight,
    hands,
    port,
    prizes,
    pursuit,
    sheet,
)
from aigm.rulesets.d20_dr.ground import UNIT, Ground
from aigm.rulesets.d20_dr.sheet import Changes

if TYPE_CHECKING:
    from aigm.rulesets.d20_dr import D20DR

Options = tuple[tuple[str, str], ...]

NO_RUN_UP = "Too close for a run-up."
FAR = "No foe is within reach this turn: move closer first."
POWER = "power:"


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


def foes_up(rules: D20DR, state: JSON) -> list[str]:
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


def _hurt(actor: str, state: JSON) -> Options:
    """The wounded of the party here."""
    chars = state["entities"]
    return tuple(
        (eid, entity_title(chars[eid]) or eid)
        for eid in party_here(state, actor)
        if isinstance(chars.get(eid), dict)
        and not sheet.is_dead(chars[eid])
        and (sheet.hp(chars[eid]) or 0) < (sheet.max_hp(chars[eid]) or 0)
    )


def _treat_button(rules: D20DR, actor: str, state: JSON) -> Button | None:
    hurt = _hurt(actor, state)
    if not hurt:
        return None
    kit = any(sheet.carries(state["entities"][actor], item) for item in rules.pack.treatment.items)
    return Button(
        "treat",
        "Treat wounds",
        enabled=kit,
        reason="" if kit else "Nothing to treat wounds with",
        options=tuple(hurt),
        icon="treat",
    )


def _in_reach(
    rules: D20DR, ground: Ground, actor: str, state: JSON, foes: Options, touch: bool = False
) -> Options:
    """The foes the character can attack this turn: a shot from here, a blow after walking.
    With ``touch``, those a bare hand can get at."""
    changes = Changes(state)
    char = changes[actor]
    limit = ground.move.square if touch else fight.hand_feet(rules.pack, ground.move, char)
    weapon = None if touch else fight.weapon_in_hand(rules.pack, char)
    shoots = weapon is not None and weapon.ranged
    spots = [None] if shoots else ground.spots(actor, rules.steps_left(changes, ground, actor))
    return tuple(
        f for f in foes if any(ground.in_range(actor, f[0], limit, spot) for spot in spots)
    )


def _move_buttons(
    rules: D20DR, ground: Ground, actor: str, state: JSON, foes: Options
) -> tuple[Button, Button]:
    char = state["entities"][actor]
    who = entity_title(char) or actor
    held = fight.held(rules.pack, char, int(state.get("clock", 0)))
    why = (
        f"{who} is {held} and can't move."
        if held
        else ""
        if ground.left(actor)
        else f"{who} has no movement left this turn."
    )
    far = tuple(f for f in foes if ground.feet(actor, f[0]))
    near = why or ("" if far else "Every foe is already close.")
    return (
        Button("move_in", "Move closer", not near, near, far or foes, group="move"),
        Button("move_away", "Move away", not why, why, group="move"),
    )


def buttons(
    rules: D20DR, actor: str, state: JSON, ground: Ground | None = None
) -> tuple[Button, ...]:
    """The actor's buttons in a fight. On a board (``ground``) moving doesn't end the turn,
    so there is a button that does."""
    chars = state["entities"]
    char = chars[actor]
    clock = int(state.get("clock", 0))
    out: list[Button] = []
    up = tuple((eid, entity_title(chars[eid]) or eid) for eid in foes_up(rules, state))
    weapon = fight.weapon_in_hand(rules.pack, char)
    unloaded = weapon is not None and weapon.gun and weapon.name not in (char.get("loaded") or ())
    if up:
        label = f"Attack with the {weapon.name}" if weapon else "Attack"
        reason = f"The {weapon.name} is not loaded" if unloaded and weapon else ""
        targets = up
        if ground is not None and not reason:
            targets = _in_reach(rules, ground, actor, state, up)
            if not targets:
                shoots = weapon is not None and weapon.ranged
                reason = "No foe is in range and in sight: move closer first." if shoots else FAR
        icon = "shoot" if weapon is not None and weapon.gun else "strike"
        out.append(
            Button("attack", label, not reason, reason, targets or up, group="attack", icon=icon)
        )
        if weapon is not None and weapon.throw is not None:
            far = weapon.throw.range or None
            at = tuple(f for f in up if ground is None or ground.in_range(actor, f[0], far))
            why = "" if at else f"No foe within {far} {UNIT} and in sight."
            label = f"Throw the {weapon.name}"
            out.append(
                Button("attack_thrown", label, not why, why, at or up, group="attack", icon="throw")
            )
        leaps = features.leap(rules.pack.features, char) and not (weapon and weapon.ranged)
        if leaps:
            near = None if ground is None else fight.hand_feet(rules.pack, ground.move, char)
            at = tuple(
                f
                for f in (targets if not reason else ())
                if ground is None
                or ground.moved.get(actor)
                or not ground.in_range(actor, f[0], near)
            )
            why = "" if at else reason or NO_RUN_UP
            out.append(
                Button("attack_leap", "Leap at them", not why, why, at or up, group="attack")
            )
        if ground is not None:  # code knows who is close, so one attack button is enough
            out.extend(_move_buttons(rules, ground, actor, state, up))
        elif weapon is not None and weapon.close is not None and not unloaded:
            out.append(
                Button(
                    "attack_close",
                    f"Fire the {weapon.name} up close",
                    options=up,
                    group="attack",
                    icon="shoot",
                )
            )
    # Someone who fires several in a turn may load the next while the one in hand is ready.
    spare = weapon is not None and weapon.gun and rules.loads_another(char, weapon.name)
    if weapon is not None and (unloaded or spare):
        shot = rules.shot_left(char)
        out.insert(  # above the attack, whose open list of targets would push it out of view
            len(out) if unloaded else 0,
            Button(
                "reload",
                f"Reload the {weapon.name}" if unloaded else "Reload another",
                bool(shot),
                "" if shot else f"No {rules.pack.gear.shot} left",
                group="" if unloaded else "attack",
                icon="reload",
            ),
        )
        if unloaded and shot and up and features.bayonet(rules.pack.features, char):
            at = up if ground is None else _in_reach(rules, ground, actor, state, up, touch=True)
            why = "" if at else FAR
            out.append(
                Button("reload_stab", "Reload and stab", not why, why, at or up, group="attack")
            )
    out.extend(_power_buttons(rules, ground, actor, state, up))
    conditions = rules.pack.gear.conditions
    if any(c in conditions and conditions[c].escape for c in effects.active(char, clock)):
        out.append(Button("escape", "Break free", group="defend"))
    treat = _treat_button(rules, actor, state)
    if treat is not None:
        out.append(treat)
    if ground is not None:
        out.append(Button("end_turn", "End turn", group="end"))
    return tuple(out)


def _power_buttons(
    rules: D20DR, ground: Ground | None, actor: str, state: JSON, foes: Options
) -> list[Button]:
    """The powers the pack gives a button in a fight: on a foe, or on one of the party."""
    chars, clock, out = state["entities"], int(state.get("clock", 0)), []
    for name in dict.fromkeys(features.powers(rules.pack.features, chars[actor])):
        power = rules.pack.magic.powers[name] if rules.pack.magic else None
        if power is None or not power.button:
            continue
        at: Options = ()
        why = casting.why_not(rules.pack, chars[actor], name, clock)
        if power.needs_targets and power.effect in ("harm", "condition"):
            at = foes
            if power.close and ground is not None:
                at = _in_reach(rules, ground, actor, state, foes, touch=True)
            why = why or ("" if at else FAR)
        elif power.needs_targets:
            at = _hurt(actor, state)
            why = why or ("" if at else "No one is hurt.")
        group = "attack" if power.effect in ("harm", "condition") else ""
        uses = casting.costs(rules.pack, chars[actor], name, clock)
        out.append(
            Button(
                POWER + name,
                power.button,
                not why,
                why,
                at,
                roll=uses,
                group=group,
                icon="abilities",
            )
        )
    return out


def panel(rules: D20DR, actor: str, state: JSON) -> Panel | None:
    chars = state["entities"]
    if not isinstance(chars.get(actor), dict):
        return None
    if state.get("fight") and person_fight(state) is None:
        aboard = [
            pc
            for pc in party_here(state, actor)
            if pc in chars and rules.cannot_act(Action("ship_turn", pc), state) is None
        ]
        return captain.panel(rules.pack, state, actor, aboard)  # by ship turns (D-124)
    clock = int(state.get("clock", 0))
    fight_now = person_fight(state)
    party = party_here(state, actor)
    ground = rules.ground(Changes(state), fight_now, party)
    ids = [*party, *((fight_now or {}).get("foes") or ())]

    up = ground.standing() if ground is not None else {}

    def detail(eid: str) -> str:
        """How they are; on a board also how far each is from the actor, and what the actor
        can still walk."""
        word = state_word(rules, chars[eid], clock)
        if ground is None or eid not in up:
            return word
        if aims.running(fight_now or {}, eid):
            word = "fleeing"  # says enough, whatever else ails them
        word = word.removeprefix("standing, ")  # a condition says enough, and rows are short
        if eid != actor:
            away = ground.feet(actor, eid)
            return f"{word}, {away} {UNIT} away" if away else word
        if fight.held(rules.pack, chars[eid], clock):
            return word
        return f"{word}, {ground.left(actor) * ground.move.square} {UNIT} left to move"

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
    if ours := [chars[e] for e in hands.aboard(Changes(state))]:  # one row for them all
        left = sum(1 for c in ours if sheet.can_fight(c, clock))
        row = PanelRow("hands", hands.CREW, f"{left} of {len(ours)} fighting")
        rows = (*rows[: len(party)], row, *rows[len(party) :])
    if fight_now:
        moves = None
        if ground is not None and actor in up and not fight.held(rules.pack, chars[actor], clock):
            left, most = ground.left(actor), ground.pace(actor)
            moves = Bar(UNIT, left * ground.move.square, most * ground.move.square)
        shown = buttons(rules, actor, state, ground)
        return Panel(f"Round {fight_now.get('round', 1)}", rows, shown, moves=moves)
    treat = _treat_button(rules, actor, state)
    prize = prizes.panel(state, actor, rules.pack)
    if prize is not None:  # the wounded are still treated here, but no one rests
        able = (treat,) if treat and treat.enabled else ()
        return replace(prize, buttons=(*prize.buttons, *able))
    rest = tuple(Button(f"rest_{kind}", f"{kind.capitalize()} rest") for kind in ("short", "long"))
    harbour = port.panel(state, actor, rules.pack)
    if harbour is not None:
        return replace(harbour, buttons=(*harbour.buttons, *_wounds(treat, rest)))
    beside = captain.alongside(rules.pack, state, actor)
    if beside is not None:
        changes = Changes(state)  # no one rests while a ship hunts them (D-298)
        hunted = pursuit.hunters(rules.pack, changes, changes[actor]["own_ship"])
        care = [b for b in _wounds(treat, () if hunted else rest) if b.enabled]
        return replace(beside, buttons=(*beside.buttons, *care))
    if treat is None:
        return None
    return Panel("Wounds", rows, (treat, *rest))


def _wounds(treat: Button | None, rest: Sequence[Button]) -> tuple[Button, ...]:
    """Treating and resting as one button, where the ship's needs stand beside them."""
    if treat is None:
        return ()
    if not rest:
        return (treat,)
    options = [(f"treat:{eid}", f"Treat {name}") for eid, name in treat.options if treat.enabled]
    options += [(one.id, one.label) for one in rest]
    hurt = Button("wounds", "Wounds", options=tuple(options), roll=f"{len(treat.options)} hurt")
    return (hurt,) if treat.enabled else (hurt, treat)


def press(rules: D20DR, actor: str, button: str, option: str | None, state: JSON) -> Action:
    shown = panel(rules, actor, state)
    # A click on a square is allowed whenever the character may move at all (D-259).
    wanted = "move_away" if button == WALK_TO else button
    pressed = next((b for b in shown.buttons if b.id == wanted), None) if shown else None
    if pressed is None:
        raise IntentError(f"no button {button!r}")
    if not pressed.enabled:
        raise IntentError(pressed.reason)
    if pressed.options and option not in dict(pressed.options):
        raise IntentError(f"pick one of {', '.join(dict(pressed.options))}")
    if button == "wounds":
        button, _, target = str(option).partition(":")
        option = target or None
    foes = tuple(Foe(eid) for eid in foes_up(rules, state)) if state.get("fight") else ()
    if button in ("attack", "attack_close", "attack_thrown", "attack_leap"):
        params: JSON = {"target": option, "close": button == "attack_close"}
        if button == "attack_thrown":
            params["thrown"] = True
        if button == "attack_leap":
            params["leap"] = True
        return Action("attack", actor, params, foes)
    if button == WALK_TO:
        return Action("move", actor, {"to": option or ""}, foes)
    if button in ("move_in", "move_away"):
        return Action("move", actor, {"toward": option} if button == "move_in" else {}, foes)
    if button.startswith("rest_"):
        return Action("rest", actor, {"length": button.removeprefix("rest_")}, foes)
    if button.startswith(captain.BUTTON):
        return captain.press(actor, button, option)
    if button.startswith(port.BUTTON):
        return port.press(actor, button, option)
    if button.startswith(prizes.BUTTON):
        way = button.removeprefix(prizes.BUTTON)
        if way == captives.JOIN:
            return Action("captives", actor, {"way": way})
        if way == "cast_off" and option == "bring":
            way = option
        key = {"command": "old", "cargo": "what"}.get(way)
        return Action("prize", actor, {"way": way, **({key: option} if key else {})})
    if button == "reload_stab":
        return Action("reload", actor, {"target": option}, foes)
    if button.startswith(POWER):
        aimed = {"targets": [option]} if option else {}
        return Action("use_power", actor, {"power": button.removeprefix(POWER), **aimed}, foes)
    if button == "treat":
        return Action("treat", actor, {"target": option}, foes)
    return Action(button, actor, {}, foes)
