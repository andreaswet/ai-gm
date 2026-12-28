"""The fight panel, its buttons and the luck bar for d20_dr (D-035, D-122, issue #481).

The party acts in any order, so there is no turn order: the panel shows the actor's
buttons whenever they may act. Every button maps to an action ``resolve`` already knows.
"""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from aigm.core.names import entity_title
from aigm.ruleset import JSON, Action, Bar, Button, Foe, IntentError, Panel, PanelRow
from aigm_d20_dr import effects, fight, sheet

if TYPE_CHECKING:
    from aigm_d20_dr import D20DR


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
    hurt = [
        (eid, entity_title(chars[eid]) or eid)
        for eid in party_here(state, actor)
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


def buttons(rules: D20DR, actor: str, state: JSON) -> tuple[Button, ...]:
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
        out.append(Button("attack", label, not reason, reason, up, group="attack"))
        if weapon is not None and weapon.close is not None and not unloaded:
            out.append(
                Button(
                    "attack_close", f"Fire the {weapon.name} up close", options=up, group="attack"
                )
            )
    if unloaded and weapon is not None:
        shot = sheet.carries(char, rules.pack.gear.shot)
        out.append(
            Button(
                "reload",
                f"Reload the {weapon.name}",
                bool(shot),
                "" if shot else f"No {rules.pack.gear.shot} left",
            )
        )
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


def panel(rules: D20DR, actor: str, state: JSON) -> Panel | None:
    chars = state["entities"]
    if not isinstance(chars.get(actor), dict):
        return None
    if state.get("fight") and person_fight(state) is None:
        return None  # a sea fight is played by ship turns (D-124)
    clock = int(state.get("clock", 0))
    fight_now = person_fight(state)
    ids = [*party_here(state, actor), *((fight_now or {}).get("foes") or ())]
    rows = tuple(
        PanelRow(
            eid,
            entity_title(chars[eid]) or eid,
            state_word(rules, chars[eid], clock),
            rules.health(chars[eid]),
        )
        for eid in dict.fromkeys(ids)
        if isinstance(chars.get(eid), dict)
    )
    if fight_now:
        return Panel(f"Round {fight_now.get('round', 1)}", rows, buttons(rules, actor, state))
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
    if button.startswith("rest_"):
        return Action("rest", actor, {"length": button.removeprefix("rest_")}, foes)
    if button == "treat":
        return Action("treat", actor, {"target": option}, foes)
    return Action(button, actor, {}, foes)
