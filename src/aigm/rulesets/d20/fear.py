"""GM-called fear tests and their consequences, including compelled moves in combat."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from aigm.core.delta import FIGHT_TARGET, apply_delta
from aigm.core.names import entity_title
from aigm.core.state import GameState
from aigm.dice import Dice
from aigm.ruleset import JSON, Action, Choice, IntentError, Pick, Resolution, StateDelta
from aigm.rulesets.d20 import abilities, lasting
from aigm.rulesets.d20 import fight as fights
from aigm.rulesets.d20.acted import MORE, blows

if TYPE_CHECKING:
    from aigm.rulesets.d20 import D20, D20Roll, _Changes


@dataclass(frozen=True)
class FearRow:
    text: str
    condition: str | None = None
    wp: tuple[int, int] | None = None
    effect: str | None = None


def read_table(raw: JSON | None, conditions: dict[str, str]) -> tuple[FearRow, ...]:
    from aigm.rulesets.d20.pack import _dice_pair, _text

    if raw is None:
        return ()
    rows = raw.get("rows")
    if not isinstance(rows, list) or len(rows) != 8:
        raise ValueError("fear.rows needs eight entries, in D8 order")
    table = []
    for index, row in enumerate(rows, 1):
        where = f"fear.rows[{index}]"
        if not isinstance(row, dict) or set(row) - {"text", "condition", "wp", "effect"}:
            raise ValueError(f"{where} has invalid fields")
        text = _text(row.get("text"), f"{where}.text")
        condition = row.get("condition")
        if condition is not None and condition not in conditions:
            raise ValueError(f"{where}.condition must be a condition in the pack")
        effect = row.get("effect")
        if effect not in (None, "share_condition", "scream", "rage", "paralyzed", "panic"):
            raise ValueError(f"{where}.effect is unknown")
        if effect == "share_condition" and condition is None:
            raise ValueError(f"{where} must specify a condition to share")
        wp = _dice_pair(row["wp"], f"{where}.wp") if "wp" in row else None
        if condition is None and effect is None and wp is None:
            raise ValueError(f"{where} needs a fear effect")
        table.append(FearRow(text, condition, wp, effect))
    return tuple(table)


def action_specs(rules: D20) -> list[JSON]:
    from aigm.rulesets.d20.schema import _action_spec

    if not rules.pack.fear:
        return []
    return [
        _action_spec(
            "fear",
            "As GM, call for fear when a new frightening sight or event affects characters "
            "in the scene. The actor is the player character whose turn this is. List everyone "
            "directly exposed in targets. If a present character causes the fear, give its source "
            "ID. Call this once for the event.",
            {
                "targets": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Exact IDs of the affected characters in the scene.",
                },
                "source": {
                    "type": "string",
                    "description": "Exact ID of the source, if a character.",
                },
                "reason": {"type": "string", "description": "What makes the scene frightening."},
                "bane": {
                    "type": "string",
                    "description": "Optional reason why this sight warrants an extra bane.",
                },
            },
            "targets",
            "reason",
        )
    ]


def resolve_fear_attack(
    rules: D20,
    state: JSON,
    dice: Dice,
    target: str,
    *,
    reason: str,
    bane: str | None = None,
    source: str | None = None,
    player: str | None = None,
    offer_push: bool = False,
) -> Resolution:
    """Resolve one fear attack and any spread from it.

    The caller supplies the current state and applies the returned deltas in order.
    Pass the player character's ID for a solo state whose party list is empty.
    Set offer_push when the caller can pause and resume with continue_fear.
    """
    rules._present(state, target, "fear target", ())
    if source is not None:
        rules._present(state, source, "source of fear", ())
    return _begin(rules, state, dice, [target], reason, bane, source, player, offer_push)


def resolve_action(
    rules: D20, action: Action, state: JSON, dice: Dice, *, offer_push: bool = True
) -> Resolution:
    from aigm.rulesets.d20 import _reason

    params = action.params
    targets = params.get("targets")
    if not isinstance(targets, list) or not targets:
        raise IntentError("a fear attack needs at least one target")
    targets = list(dict.fromkeys(rules._present(state, eid, "fear target", ()) for eid in targets))
    source = params.get("source")
    if source is not None:
        source = rules._present(state, source, "source of fear", ())
    reason = _reason(params, "reason")
    bane = _reason(params, "bane") if "bane" in params else None
    return _begin(rules, state, dice, targets, reason, bane, source, action.actor, offer_push)


def _begin(
    rules: D20,
    state: JSON,
    dice: Dice,
    targets: list[str],
    reason: str,
    bane: str | None,
    source: str | None,
    player: str | None,
    offer_push: bool,
) -> Resolution:
    if not rules.pack.fear:
        raise IntentError("this rules pack has no fear table")
    progress = {
        "queue": [[eid, bane] for eid in targets],
        "seen": targets,
        "source": source,
        "pcs": list(state.get("party") or ([player] if player else [])),
        "offer_push": offer_push,
        "deltas": 0,
    }
    start = Resolution(True, f"Fear attack caused by {reason}", details={"fear": [], "slip": []})
    return _run(rules, state, dice, start, progress)


def _name(state: JSON, eid: str) -> str:
    return entity_title(state["entities"][eid]) or eid


def _susceptible(char: JSON) -> bool:
    return (
        char.get("kind") == "character"
        and char.get("creature") != "monster"
        and not char.get("fearless")  # D-109
        and not char.get("dead")
    )


def _resist(rules: D20, state: JSON, eid: str, dice: Dice, bane: str | None = None) -> D20Roll:
    from aigm.rulesets.d20 import roll_under

    char = state["entities"][eid]
    wp = rules.pack.wp_attribute
    _, chance = rules._target(char, wp, _name(state, eid))
    banes = rules._condition_banes(char, wp)
    if bane:
        banes.append(bane)
    return roll_under(chance, [], banes, dice, f"{_name(state, eid)} resists fear")


def _run(
    rules: D20,
    state: JSON,
    dice: Dice,
    result: Resolution,
    progress: JSON,
    settled_roll: JSON | None = None,
) -> Resolution:
    queue, seen = list(progress["queue"]), set(progress["seen"])
    world = GameState.from_json(state)
    while settled_roll is not None or queue:
        if settled_roll is not None:
            row, settled_roll = settled_roll, None
        else:
            eid, bane = queue.pop(0)
            if not _susceptible(state["entities"][eid]):
                continue
            fearless = _fearless(rules, state["entities"][eid])
            npc = eid not in progress["pcs"] or state["entities"][eid].get("companion") is True
            if fearless is not None and npc:  # an NPC uses it on its own (D-093)
                result, _, deltas = _brave(rules, state, result, eid, fearless)
                for delta in deltas:
                    world = apply_delta(world, delta)
                state = world.to_json()
                progress["deltas"] += len(deltas)
                continue
            roll = _resist(rules, state, eid, dice, bane)
            row = {
                "id": eid,
                "name": _name(state, eid),
                "skill": rules.pack.wp_attribute,
                "target": roll.target,
                "roll": roll.kept,
                "dice": list(roll.dice),
                "banes": list(roll.banes),
                "success": roll.success,
            }
            if not roll.success and _push_choices(rules, state, progress, row):
                return _pause(result, row, {**progress, "queue": queue, "seen": sorted(seen)})
        result, spread, deltas = _settle(rules, state, dice, result, progress, row)
        for delta in deltas:
            world = apply_delta(world, delta)
        if deltas:
            state = world.to_json()
        queue.extend([other, None] for other in spread if other not in seen)
        seen.update(spread)
        progress["deltas"] += len(deltas)
    return result


def _pause(result: Resolution, row: JSON, progress: JSON) -> Resolution:
    pending = {
        **progress,
        "roll": row,
        "summary": result.summary,
        "success": result.success,
        "slip_length": len(result.details["slip"]),
    }
    line = f"{row['name']} fails to resist ({row['roll']} against {row['target']})"
    slip = [*result.details["slip"], *([f"{row['name']} bane", r] for r in row["banes"])]
    return replace(
        result,
        success=False,
        summary=f"{result.summary}. {line}",
        details={**result.details, "fear_pending": pending, "slip": [*slip, ["Fear test", line]]},
    )


def _push_choices(rules: D20, state: JSON, progress: JSON, roll: JSON) -> list[Choice]:
    char = state["entities"][roll["id"]]
    if roll["id"] not in progress["pcs"] or char.get("companion") is True:
        return []
    choices: list[Choice] = []
    if progress["offer_push"] and roll["roll"] != 20 and "first_roll" not in roll:
        choices = rules._push_choice(Action("fear", roll["id"]), state)
    if (fearless := _fearless(rules, char)) is not None:  # D-093
        choices.append(
            Choice(
                "fearless",
                f"Use {fearless.name}",
                f"{fearless.wp} WP: resist the fear without the roll.",
            )
        )
    return [replace(choice, hint=f"{roll['name']}: {choice.hint}") for choice in choices]


def _fearless(rules: D20, char: JSON) -> abilities.Ability | None:
    """A fear-immunity ability the character can pay for, if any."""
    return next(
        (
            a
            for a in abilities.held(rules.pack.abilities, char)
            if a.effect == "fear_immune" and not abilities.wp_short(char, a.wp, "")
        ),
        None,
    )


def _brave(
    rules: D20, state: JSON, result: Resolution, eid: str, ability: abilities.Ability
) -> tuple[Resolution, list[str], list[StateDelta]]:
    """``eid`` resists the fear with an ability, paying its WP and rolling nothing."""
    name = _name(state, eid)
    char = state["entities"][eid]
    deltas = [StateDelta("set", eid, "wp", char["wp"] - ability.wp)] if ability.wp else []
    row = {"id": eid, "name": name, "success": True, "fearless": ability.name}
    slip = [*result.details["slip"], [f"{name} fear test", f"{ability.name}: no roll"]]
    return (
        Resolution(
            result.success,
            f"{result.summary}. {name} resists the fear with {ability.name}",
            [*result.deltas, *deltas],
            {**result.details, "fear": [*result.details["fear"], row], "slip": slip},
        ),
        [],
        deltas,
    )


def choices(rules: D20, result: Resolution, state: JSON) -> list[Choice]:
    pending = result.details.get("fear_pending")
    if pending is None:
        return []
    state = _pending_state(result, state, pending)
    return _push_choices(rules, state, pending, pending["roll"])


def _pending_state(result: Resolution, state: JSON, pending: JSON) -> JSON:
    world = GameState.from_json(state)
    count = pending["deltas"]
    for delta in result.deltas[len(result.deltas) - count :]:
        world = apply_delta(world, delta)
    return world.to_json()


def continue_fear(
    rules: D20, result: Resolution, state: JSON, dice: Dice, pick: Pick | None = None
) -> Resolution:
    from aigm.rulesets.d20 import roll_under

    details = dict(result.details)
    pending = details.pop("fear_pending", None)
    if pending is None:
        if pick is not None:
            raise IntentError("there is no fear roll to push")
        return result
    state = _pending_state(result, state, pending)
    row = pending["roll"]
    details["slip"] = details["slip"][: pending["slip_length"]]
    result = replace(
        result, details=details, summary=pending["summary"], success=pending["success"]
    )
    if pick is not None and pick.choice == "fearless":
        fearless = _fearless(rules, state["entities"][row["id"]])
        if fearless is None or row["id"] not in pending["pcs"]:
            raise IntentError("no ability to resist the fear now")
        result, _, deltas = _brave(rules, state, result, row["id"], fearless)
        pending = {**pending, "deltas": pending["deltas"] + len(deltas)}
        world = GameState.from_json(state)
        for delta in deltas:
            world = apply_delta(world, delta)
        return _run(rules, world.to_json(), dice, result, pending)
    if pick is not None:
        offered = [c for c in _push_choices(rules, state, pending, row) if c.id == "push"]
        if pick.choice != "push" or not offered:
            raise IntentError("there is no fear roll to push")
        paid, pushed, cost, harm = rules._pay_push(row["id"], pick, offered[0], state)
        world = GameState.from_json(state)
        for delta in paid:
            world = apply_delta(world, delta)
        state = world.to_json()
        roll = roll_under(row["target"], [], row["banes"], dice, f"{row['name']} pushes fear")
        row = {
            **row,
            "first_roll": row["roll"],
            "roll": roll.kept,
            "dice": list(roll.dice),
            "success": roll.success,
            "pushed": pushed,
        }
        result = replace(
            result,
            summary=f"{result.summary}. {row['name']} pushes, {cost}",
            deltas=[*result.deltas, *paid],
            details={**details, "harm": [*details.get("harm", []), *harm]},
        )
        pending = {**pending, "deltas": pending["deltas"] + len(paid)}
    return _run(rules, state, dice, result, pending, settled_roll=row)


def _settle(
    rules: D20, state: JSON, dice: Dice, result: Resolution, progress: JSON, row: JSON
) -> tuple[Resolution, list[str], list[StateDelta]]:
    name = row["name"]
    slip = [*result.details["slip"], *([f"{name} bane", r] for r in row["banes"])]
    if "first_roll" in row:
        slip.append([f"{name} first roll", f"{row['first_roll']} against {row['target']}"])
    slip.append([f"{name} fear test", f"{row['roll']} against {row['target']}"])
    summary = f"{name} {'resists the fear' if row['success'] else 'gives in to fear'}"
    deltas: list[StateDelta] = []
    spread: list[str] = []
    if not row["success"]:
        (draw,) = dice.roll(1, len(rules.pack.fear), label=f"{name} fear effect")
        effect = rules.pack.fear[draw - 1]
        row = {**row, "draw": draw, "effect": effect.effect, "text": effect.text}
        deltas, spread, facts = _effect(rules, state, dice, progress, row["id"], effect)
        from aigm.rulesets.d20 import _applied, _Changes

        shaken = _Changes(_applied(state, [*result.deltas, *deltas]))
        if lasting.end_concentration(shaken, row["id"]):  # fear breaks concentration (D-101)
            deltas = [*deltas, *shaken.deltas]
        summary += f". {name}: {effect.text}"
        if facts:
            summary += f" ({', '.join(facts)})"
        slip.append([f"{name} fear effect", f"{draw}: {effect.text}"])
    return (
        Resolution(
            result.success and row["success"],
            f"{result.summary}. {summary}",
            [*result.deltas, *deltas],
            {**result.details, "fear": [*result.details["fear"], row], "slip": slip},
        ),
        spread,
        deltas,
    )


def _effect(
    rules: D20, state: JSON, dice: Dice, progress: JSON, eid: str, row: FearRow
) -> tuple[list[StateDelta], list[str], list[str]]:
    char = state["entities"][eid]
    deltas: list[StateDelta] = []
    facts: list[str] = []
    nearby = [
        other
        for other in state["scene"]["present"]
        if other != eid
        and (other in progress["pcs"] or state["entities"][other].get("companion") is True)
        and _susceptible(state["entities"][other])
    ]
    spread = nearby if row.effect == "scream" else []
    if row.wp:
        amount = sum(dice.roll(*row.wp, label=f"{_name(state, eid)} fear WP loss"))
        current = char.get("wp", char.get("max_wp", char.get(rules.pack.wp_attribute, 0)))
        loss = min(current, amount)
        if loss:
            deltas.append(StateDelta("set", eid, "wp", current - loss))
        facts.append(f"{loss} WP lost")
    if row.condition:
        fight = state.get("fight") or {}
        here = fights.distance(fight, eid)
        affected = [eid]
        if row.effect == "share_condition":
            affected.extend(
                other for other in nearby if abs(fights.distance(fight, other) - here) <= 10
            )
        for other in affected:
            conditions = state["entities"][other].get("conditions", [])
            if row.condition not in conditions:
                deltas.append(StateDelta("set", other, "conditions", [*conditions, row.condition]))
                facts.append(f"{_name(state, other)} becomes {row.condition}")
    if row.effect in ("rage", "paralyzed", "panic"):
        deltas.append(
            StateDelta(
                "set",
                eid,
                "fear_effect",
                {
                    "kind": row.effect,
                    "source": progress["source"],
                    "first": True,
                },
            )
        )
    return deltas, spread, facts


def compelled_turn(rules: D20, action: Action, state: JSON, dice: Dice) -> Resolution | None:
    """Apply a pending reaction before a player character's next ordinary action."""
    char = state["entities"][action.actor]
    fight = state.get("fight")
    if (
        not char.get("fear_effect")
        or action.kind == "fear"
        or not fights.can_fight(fight, action.actor, char)
        or rules.turn_of(state) not in (None, action.actor)
        or (fight or {}).get("turn") is not None
    ):
        return None
    return _resolve_reaction(rules, action, state, dice)


def npc_turn(
    rules: D20,
    state: JSON,
    fight: JSON,
    changes: _Changes,
    eid: str,
    dice: Dice,
    defenders: list[str],
) -> tuple[JSON, Resolution]:
    """Resolve a non-player fighter's fear reaction on their card."""
    scratch = {
        **state,
        "fight": fight,
        "entities": {other: changes[other] for other in state["entities"]},
    }
    defer_damage = changes[eid]["fear_effect"]["source"] in defenders
    result = _resolve_reaction(
        rules, Action("freeform", eid), scratch, dice, npc=True, defer_damage=defer_damage
    )
    for delta in result.deltas:
        if delta.target == FIGHT_TARGET:
            fight = delta.value
        elif delta.op == "remove":
            changes[delta.target].pop(delta.path, None)
            changes.deltas.append(delta)
        else:
            changes.set(delta.target, delta.path, delta.value)
    return fight, result


def _resolve_reaction(
    rules: D20,
    action: Action,
    state: JSON,
    dice: Dice,
    *,
    npc: bool = False,
    defer_damage: bool = False,
) -> Resolution:
    eid = action.actor
    effect = state["entities"][eid]["fear_effect"]
    kind, first = effect["kind"], effect["first"]
    name = _name(state, eid)
    slip: list[list[str]] = []
    clear = StateDelta("remove", eid, "fear_effect")
    if not first:
        roll = _resist(rules, state, eid, dice)
        slip = [["Recover from fear", f"{roll.kept} against {roll.target}"]]
        if roll.success:
            before = apply_delta(GameState.from_json(state), clear).to_json()
            try:
                result = (
                    Resolution(True, "")
                    if action.kind == "freeform"
                    else rules.resolve(action, before, dice)
                )
            except IntentError as exc:
                result = Resolution(False, str(exc), details={"refused": True})
            line = f"{name} regains their composure"
            return replace(
                result,
                summary=f"{line}. {result.summary}" if result.summary else line,
                deltas=[clear, *result.deltas],
                details={**result.details, "slip": [*slip, *result.details.get("slip", [])]},
            )

    if kind == "rage":
        result = _rage(
            rules, state, eid, effect["source"], dice, npc=npc, defer_damage=defer_damage
        )
        status = clear
    else:
        status = StateDelta("set", eid, "fear_effect", {**effect, "first": False})
        if kind == "panic":
            result = _flight(rules, state, eid, dice, npc=npc)
        else:
            result = Resolution(False, f"{name} is frozen with fear for this turn")
    return replace(
        result,
        deltas=[status, *result.deltas],
        details={
            **result.details,
            "fear_turn": True,
            "slip": [*slip, *result.details.get("slip", [])],
        },
    )


def _rage(
    rules: D20,
    state: JSON,
    eid: str,
    source: str | None,
    dice: Dice,
    *,
    npc: bool,
    defer_damage: bool,
) -> Resolution:
    from aigm.rulesets.d20 import _Changes

    name = _name(state, eid)
    char = state["entities"][eid]
    target = state["entities"].get(source)
    fight = state.get("fight")
    if (
        source is None
        or source == eid
        or target is None
        or source not in state["scene"]["present"]
        or not fights.can_fight(fight, source, target)
    ):
        return Resolution(False, f"{name} lashes out, but the source is beyond attack")

    # A fear source can be an ally or a bystander. Supply the existing strike code
    # with that one target, preserving its actual distance and armor.
    pc = source in (state.get("party") or (fight or {}).get("pcs", [eid]))
    mover = eid if npc else source
    reach = abs(fights.distance(fight or {}, source) - fights.distance(fight or {}, eid))
    view = {**(fight or {}), "fighters": [source], "pcs": [], "turn": None}
    scratch = {**state, "fight": fights.with_distance(view, source, reach)}
    weapon = rules._wielded(char)
    if npc and weapon:
        _, chance = rules._target(char, weapon.skill, name)
        char = {**char, "skills": {**char.get("skills", {}), weapon.skill: chance}}
        scratch["entities"] = {**state["entities"], eid: char}
    try:
        strike = rules._attack(
            Action(
                "attack",
                eid,
                {
                    "target": source,
                    "damage_type": next(iter(weapon.types), None) if weapon else None,
                },
            ),
            scratch,
            dice,
            defer_damage=defer_damage,
        )
    except IntentError as exc:
        return Resolution(False, f"{name} tries to strike the source in a rage. {exc}")

    deltas = [d for d in strike.deltas if d.target == eid]
    if strike.details.get("reloaded"):  # an unloaded weapon spends the rage reloading (D-140)
        return Resolution(
            True, f"{name} reloads the {strike.details['reloaded']} in a rage", deltas
        )
    if fight and strike.details.get("closed"):
        start = fights.distance(fight, mover)
        end = fights.distance(fight, source if npc else eid)
        step = strike.details["closed"] * (1 if end > start else -1)
        moved = fights.with_distance(fight, mover, start + step)
        deltas.append(StateDelta("set", FIGHT_TARGET, "", moved))
    if defer_damage and strike.success:
        return Resolution(
            True,
            f"{name} attacks {_name(state, source)} in a rage",
            deltas,
            {
                "rage_hit": {
                    "target": source,
                    "roll": strike.details["roll"],
                    "chance": strike.details["chance"],
                },
                "slip": strike.details["slip"],
            },
        )
    if "attack" not in strike.details:  # no blow: too laden, a fall, or blinded and missing
        if fight and strike.details.get("fell"):  # on the real fight, not the strike's own
            down = fights.with_prone(fight, eid, True)
            deltas.append(StateDelta("set", FIGHT_TARGET, "", down))
        slip = strike.details.get("slip", [])
        return Resolution(False, f"In a rage, {strike.summary}", deltas, {"slip": slip})
    hit = strike.details["attack"]
    harm: list[JSON] = []
    changes = _Changes(state)
    rules._hurt(changes, source, hit["damage"], pc or target.get("companion") is True, True, harm)
    wound = f", dealing {hit['damage']} damage" if hit["hit"] else ""
    return Resolution(
        strike.success,
        f"{name} {'hits' if hit['hit'] else 'misses'} {hit['target']} in a rage{wound}",
        [*deltas, *changes.deltas],  # it closes in before the blow lands
        {
            "harm": harm,
            "slip": strike.details["slip"],
            MORE: blows(Action("attack", eid), strike.details),
        },
    )


def _flight(rules: D20, state: JSON, eid: str, dice: Dice, *, npc: bool) -> Resolution:
    name = _name(state, eid)
    fight = state.get("fight")
    if not fight or not rules.pack.movement:
        return Resolution(False, f"{name} spends the turn running from the source of fear")
    stood = fights.with_prone(fight, eid, False)
    if npc:
        meters = 2 * (rules._movement(state["entities"][eid]) or 0)
        away = fights.with_distance(stood, eid, fights.distance(stood, eid) + meters)
        return Resolution(
            True, f"{name} runs {meters} m in panic", [StateDelta("set", FIGHT_TARGET, "", away)]
        )
    scratch = {**state, "fight": stood}
    try:
        moved = rules._move(Action("move", eid, {"dash": True}), scratch, dice)
    except IntentError as exc:  # no movement left, or no way out: the turn is spent all the same
        up = [StateDelta("set", FIGHT_TARGET, "", stood)] if stood != fight else []
        return Resolution(False, f"{name} panics but can't run: {exc}", up)
    if stood != fight and not any(delta.target == FIGHT_TARGET for delta in moved.deltas):
        moved.deltas.insert(0, StateDelta("set", FIGHT_TARGET, "", stood))
    return replace(moved, summary=f"{name} runs in panic. {moved.summary}")
