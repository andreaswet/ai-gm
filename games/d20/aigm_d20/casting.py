"""Casting and preparing spells (D-101). The spell data is in :mod:`.magic`."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from aigm.core.names import entity_title
from aigm.ruleset import JSON, Action, Button, Choice, IntentError, Pick, Resolution, StateDelta
from aigm_d20 import (
    abilities,
    answers,
    arcana,
    crafts,
    food,
    gear,
    lasting,
    magic,
    spell_effects,
    study,
    treasure,
)
from aigm_d20 import fight as fights
from aigm_d20.finds import records
from aigm_d20.magic import Spell

if TYPE_CHECKING:
    from aigm.dice import Dice
    from aigm_d20 import D20, _Changes

DRAGON_PICKS = (
    ("double", "Double the effect", "Double the spell's damage or range."),
    ("free", "No WP cost", "The WP spent comes back."),
    ("again", "Cast again", "Cast another spell at once, with a bane, without using an action."),
)
AGAIN = "cast_again"
"""Sheet entry: the fight round in which the caster may cast another spell at once, with a
bane (a natural 1's pick)."""
CASTING = "casting"
"""Sheet entry: a spell being read from the grimoire in a fight, cast on the next turn."""


def _again(char: JSON, fight: JSON | None) -> bool:
    return bool(fight) and char.get(AGAIN) == (fight or {}).get("round")


def has_grimoire(rules: D20, char: JSON) -> bool:
    item = rules.pack.magic.grimoire if rules.pack.magic else None
    held = char.get("items")
    return item is None or (isinstance(held, dict) and held.get(item, 0) > 0)


def prepared_limit(rules: D20, char: JSON) -> int:
    magic_rules = rules.pack.magic
    assert magic_rules is not None
    value = char.get(magic_rules.attribute)
    return rules.pack.base(value) if isinstance(value, int) and value > 0 else 0


def check_prepare(rules: D20, char: JSON, names: object) -> list[str]:
    """The new ``prepared`` list, checked: known spells that aren't tricks, within the limit,
    and a grimoire to study."""
    who = entity_title(char) or "The character"
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise IntentError("name the spells to prepare")
    if not has_grimoire(rules, char):
        raise IntentError(f"{who} has no grimoire to prepare spells from")
    spells, have = rules.pack.spells, magic.known(char)
    out = [n for n in dict.fromkeys(names) if not (n in spells and spells[n].trick)]
    for name in out:
        if name not in have:
            raise IntentError(f"{who} doesn't know the spell {name!r}")
        if name in study.unrecorded(char):
            raise IntentError(f"{name} isn't written in {who}'s grimoire yet")
    limit = prepared_limit(rules, char)
    if len(out) > limit:
        raise IntentError(f"{who} can keep only {limit} spells prepared")
    return out


def prepare(rules: D20, action: Action, state: JSON, dice: Dice) -> Resolution:
    """A shift of study with the grimoire; as a shift rest when ``rest`` is true."""
    from aigm_d20 import SHIFT, _Changes

    char = state["entities"][action.actor]
    names = check_prepare(rules, char, action.params.get("spells"))
    who = entity_title(char) or action.actor
    if action.params.get("rest") is True:
        rest = {k: v for k, v in action.params.items() if k not in ("spells", "rest")}
        return rules.resolve(
            Action("rest", action.actor, {**rest, "unit": "shift", "prepare": names}), state, dice
        )
    rules._outside_fight(action, state)
    changes = _Changes(state)
    changes.set(action.actor, "prepared", names)
    details = rules._elapse(state, changes, SHIFT, dice, action.actor)
    summary = f"{who} studies the grimoire for a shift and prepares {', '.join(names) or 'nothing'}"
    return Resolution(True, summary, changes.deltas, details)


def _reason(params: JSON) -> str:
    why = params.get("cannot_reason")
    return f" ({str(why).rstrip('.')})" if why else ""


def check(rules: D20, actor: str, spell_name: object, state: JSON, *, grimoire: bool) -> Spell:
    """The spell, if ``actor`` may cast it now: known, ready or from the grimoire, built,
    no metal, a ritual outside a fight. Raises :class:`IntentError` with the reason."""
    pack = rules.pack
    char = state["entities"][actor]
    who = entity_title(char) or actor
    if pack.magic is None or not isinstance(spell_name, str) or spell_name not in pack.spells:
        raise IntentError(f"there is no spell {spell_name!r}")
    spell = pack.spells[spell_name]
    if spell.name not in magic.known(char):
        raise IntentError(f"{who} doesn't know {spell.name}")
    if reason := magic.not_built(spell):
        raise IntentError(reason)
    if spell.time in magic.RITUALS and state.get("fight"):
        raise IntentError(f"{spell.name} takes a {spell.time}: not in a fight")
    if grimoire:
        if spell.time == "reaction":
            raise IntentError("a reaction spell can't be cast from the grimoire")
        if not has_grimoire(rules, char):
            raise IntentError(f"{who} has no grimoire")
        if spell.name in study.unrecorded(char):
            raise IntentError(f"{spell.name} isn't written in {who}'s grimoire yet")
    elif spell.name not in magic.ready(pack.spells, char):
        raise IntentError(
            f"{spell.name} isn't prepared: cast it from the grimoire (twice as long) or "
            "prepare it first"
        )
    if not spell.trick and not magic.school_of(pack.magic, spell, char.get("skills") or {}):
        raise IntentError(f"{who} has no skill in a school that casts {spell.name}")
    items = char.get("items") if isinstance(char.get("items"), dict) else {}
    for key in ("focus", "ingredient"):
        item = getattr(spell, key)
        if item is not None and items.get(item, 0) < 1:
            raise IntentError(f"{spell.name} needs {item} ({key})")
    worn = [(name, armor) for name, _, armor in rules._worn_armor(char)]
    at_hand = [char.get("weapon"), char.get("shield"), *gear.ready(char)]
    held = [(w, pack.weapons[w]) for w in at_hand if isinstance(w, str) and w in pack.weapons]
    if why := magic.metal_reason(pack.magic, worn, held):
        raise IntentError(f"{who}: {why}")
    return spell


def _find_spell(rules: D20, char: JSON, params: JSON, found: dict[str, JSON]) -> JSON | None:
    """The spell a special find the caster holds lets them cast (D-137): identified first,
    at the power level asked for, paid in WP like any spell."""
    key = treasure.mine(char, params.get("from_item"), found)
    row = found.get(key) if key else None
    if row is None or row.get("effect") not in treasure.SPELL_EFFECTS:
        return None
    if row.get("spell") != params.get("spell") or row["spell"] not in rules.pack.spells:
        raise IntentError(f"{key} holds no spell {params.get('spell')!r}")
    if not row.get(treasure.IDENTIFIED):
        raise IntentError(f"{key}'s spell must be identified first")
    assert rules.pack.magic is not None
    spell = rules.pack.spells[row["spell"]]
    return {
        "spell": spell.name,
        "power": magic.power_level(rules.pack.magic, spell, params.get("power")),
        "find": key,
    }


def cast(rules: D20, action: Action, state: JSON, dice: Dice, hold: bool = False) -> Resolution:
    """Cast a spell; ``hold`` leaves a spell that works waiting to land (issue #418)."""
    from aigm_d20 import ACTIVITY_TIME, SIDES, _Changes, roll_under

    pack, params, actor = rules.pack, action.params, action.actor
    grimoire = params.get("grimoire") is True
    found = records(state)
    item_spell = arcana.bound(
        state["entities"][actor], params.get("from_item"), str(params.get("spell"))
    ) or _find_spell(rules, state["entities"][actor], params, found)
    if item_spell is not None:  # a spell bound into an item: no roll (D-101)
        spell = pack.spells[item_spell["spell"]]
    else:
        spell = check(rules, actor, params.get("spell"), state, grimoire=grimoire)
    assert pack.magic is not None
    changes = _Changes(state)
    char = changes[actor]
    who = changes.name(actor)
    fight = state.get("fight")
    if params.get("cannot") is True and set(spell.requires) & {"word", "gesture"}:
        return Resolution(
            False, f"{who} can't cast {spell.name}: it needs word and gesture{_reason(params)}",
            [], {"refused": True},
        )  # fmt: skip
    items = dict(char.get("items") or {})
    if fight and grimoire:  # twice as long: this turn reads, the next one casts (D-101)
        started = char.get(CASTING)
        if not (
            isinstance(started, dict)
            and started.get("spell") == spell.name
            and started.get("round", fight["round"]) < fight["round"]
        ):
            changes.set(actor, CASTING, {"spell": spell.name, "round": fight["round"]})
            return Resolution(
                True,
                f"{who} starts reading {spell.name} from the grimoire; it can be cast on "
                "their next turn",
                changes.deltas,
                {"spell": {"name": spell.name, "reading": True}},
            )
        changes.set(actor, CASTING, None)
    target = _in_range(rules, spell, params.get("target"), state, actor)
    aimed: list[str] = []
    if spell.effect in spell_effects.EFFECTS:
        aimed = spell_effects.targets(rules, spell, action, state)
        for eid in aimed[1:] if not spell.area else ():
            _in_range(rules, spell, eid, state, actor)
    power = magic.power_level(pack.magic, spell, params.get("power"))
    wp_cost = magic.cost(pack.magic, spell, power)
    if spell.indoors_double and params.get("indoors") is True:
        wp_cost *= 2
    wp = char.get("wp", 0) if isinstance(char.get("wp"), int) else 0
    slip: list[list[str]] = []
    if item_spell is not None:  # the user pays its WP (issue #419)
        power = item_spell["power"]
        wp_cost = magic.cost(pack.magic, spell, power)
        item = str(params["from_item"])
        if item_spell.get("find"):  # a special find (D-137): a scroll or potion is spent
            item = item_spell["find"]
            if found[item].get("effect") in treasure.USED_UP:
                items[item] = items.get(item, 0) - 1
                changes.set(actor, "items", {k: n for k, n in items.items() if n > 0})
        elif not item_spell.get("permanent"):  # used up, unless made permanent
            rest = {k: v for k, v in (char.get(arcana.BOUND) or {}).items() if k != item}
            changes.set(actor, arcana.BOUND, rest)
        slip.append(["Item", f"{spell.name} released from the {item}"])
    from_find: JSON = {}
    source = treasure.mine(char, params.get("wp_from"), found)
    if (
        source
        and spell.effect == "charge"
        and source == treasure.mine(char, params.get("item"), found)
    ):
        raise IntentError(f"{source} can't pay to charge itself")
    if source and (
        store := treasure.stored(found[source])
    ):  # a special find that stores WP (D-137)
        drawn = min(store, wp_cost)
        changes.deltas.append(treasure.record(state, {source: {treasure.STORED: store - drawn}}))
        from_find = {"item": source, "wp": drawn}
        wp_cost -= drawn
        slip.append(["Item", f"{drawn} WP drawn from {source}"])
    elif (store := arcana.stored(char, params.get("wp_from"))) > 0:
        drawn = min(store, wp_cost)
        item = str(params["wp_from"])
        changes.set(actor, arcana.STORES, {**(char.get(arcana.STORES) or {}), item: store - drawn})
        wp_cost -= drawn
        slip.append(["Item", f"{drawn} WP drawn from the {item}"])
    free = ""
    if fight and spell.time == "reaction":
        free = "reaction"
    elif _again(char, fight):
        free = "again"
    elif fight and (second := two_spells(rules, actor, params, state)) is not None:
        free = "second"
        if wp < second.wp + wp_cost:
            raise IntentError(abilities.wp_short(char, second.wp + wp_cost, second.name))
        wp -= second.wp
        changes.set(actor, "wp", wp)
        slip.append(["Ability", f"{second.name} ({second.wp} WP): a second spell"])
    body = 0
    if wp >= wp_cost:
        changes.set(actor, "wp", wp - wp_cost)
    elif wp == 0 and params.get("body_die") is not None and item_spell is None:
        sides = params["body_die"]
        if sides not in magic.BODY_DICE:
            raise IntentError(
                f"power from the body uses one of D{', D'.join(map(str, magic.BODY_DICE))}"
            )
        if spell.effect == "heal":
            raise IntentError("power from the body can't fuel a healing spell")
        (body,) = dice.roll(1, sides, label=f"{who} power from the body", by=actor)
        slip.append(["Power from the body", f"D{sides}: {body} WP and {body} damage"])
    else:
        raise IntentError(
            f"{spell.name} needs {wp_cost} WP; {who} has {wp}"
            + (". At 0 WP, power can be drawn from the body (pick a die)." if wp == 0 else "")
        )
    if spell.ingredient is not None and item_spell is None:  # an item holds its own magic
        left = items[spell.ingredient] - 1
        changes.set(
            actor, "items", {k: v for k, v in {**items, spell.ingredient: left}.items() if v}
        )
        slip.append(["Ingredient", f"{spell.ingredient} used up"])
    details: JSON = {
        "spell": {
            "name": spell.name,
            "text": spell.text,
            "power": power,
            "wp": wp_cost,
            "school": spell.school,
            "effect": spell.effect,
            **({"grimoire": True} if grimoire else {}),
        },
        "caster": who,
        **({"free_cast": free} if free else {}),
        **({"wp_from_find": from_find} if from_find else {}),
        **({"spell_target": changes.name(target)} if target else {}),
        **({"aimed": aimed} if aimed else {}),
    }
    level = f" at power level {power}" if spell.power else ""
    summary = f"{who} casts {spell.name}{level}"
    slip.insert(0, ["Spell", f"{spell.name}{level}, {wp_cost} WP"])
    again = free == "again"
    if again:
        changes.set(actor, AGAIN, None)
        details["again"] = True
    success = True
    if body and body < wp_cost:
        success = False
        summary += f", but the body gives only {body} WP of the {wp_cost} needed: it fails"
    elif spell.trick or item_spell is not None:
        summary += ": a trick, it simply works" if spell.trick else ": from the item, it works"
    else:
        school = magic.school_of(pack.magic, spell, char.get("skills") or {})
        assert school is not None
        attribute, target = rules._target(char, school, who, npc=actor not in _party(state))
        banes = rules._condition_banes(char, attribute, school)
        if again:
            banes.append("a second spell at once")
        if spell.effect == "transfer" and params.get("unwilling") is True:
            banes.append("an unwilling target")
        if spell.area and params.get("sparing") is True:  # issue #419
            banes.append("sparing someone in the area")
        boons = treasure.item_boons(char, school, found)  # a held find's boon (D-137)
        roll = roll_under(target, boons, banes, dice, f"{school} roll", by=actor)
        success = roll.success
        slip += [["Boon", b] for b in boons] + [["Bane", b] for b in banes]
        slip.append(["Roll", f"{school} {roll.kept} against {target}"])
        summary += (
            f" and {'succeeds' if success else 'fails'} (rolled {roll.kept} against {target})"
        )
        details.update(
            skill=school,
            target=target,
            boons=boons,
            banes=banes,
            roll=roll.kept,
            dice=list(roll.dice),
            natural=roll.natural,
        )
        if roll.natural == SIDES:
            details["magic_mishap"] = mishap(
                rules, changes, actor, spell.name, power, dice, actor in _party(state)
            )
            slip += details["magic_mishap"].get("slip", [])
    if body:
        harm: list[JSON] = []
        rules._hurt(changes, actor, body, actor in _party(state), False, harm)
        details["body"] = body
        if harm:
            details["harm"] = harm
    if spell.time in magic.RITUALS:
        times = 2 if grimoire else 1
        details.update(
            rules._elapse(state, changes, ACTIVITY_TIME[spell.time] * times, dice, actor)
        )
        summary += f". It takes {'twice ' if grimoire else ''}a {spell.time}"
    details["slip"] = slip
    resolution = Resolution(success, summary, changes.deltas, details)
    return _effect(rules, action, state, resolution, dice) if success and not hold else resolution


def resolve(rules: D20, action: Action, state: JSON, dice: Dice) -> Resolution:
    """A non-player character casts one of its spells, on the GM's call (issue #331). In a
    fight it takes that character's turn this round."""
    from aigm_d20 import FIGHT_TARGET, _applied, hazards

    params = action.params
    caster = params.get("caster")
    chars = state["entities"]
    present = (state.get("scene") or {}).get("present", [])
    if not isinstance(caster, str) or caster not in chars or caster not in present:
        raise IntentError(f"there is no caster {caster!r} here")
    if caster in (state.get("party") or []):
        raise IntentError("a player character casts with the cast action")
    char = chars[caster]
    who = entity_title(char) or caster
    if char.get("dead"):
        raise IntentError(f"{who} is dead")
    if why := hazards.cannot_act(char):
        raise IntentError(why)
    fight = state.get("fight")
    if fight and caster in fight.get("fighters", []):
        if not fights.can_fight(fight, caster, char):
            raise IntentError(f"{who} can't act now")
        if caster in (*fight.get("acted", []), *fight.get("reacted", [])):
            raise IntentError(f"{who} has had their turn this round")
    keep = ("spell", "power", "target", "also", "targets", "dodging", "sparing", "indoors")
    keep += ("from_item", "wp_from")  # a find the NPC holds (D-137)
    cast_action = Action("cast", caster, {k: params[k] for k in keep if k in params})
    held = lasting.concentrating(state, caster)
    result = cast(rules, cast_action, state, dice, hold=True)
    if result.success:
        waiting = {"caster": caster, "name": who, "params": cast_action.params}
        found = answers.asks(
            rules, _applied(state, result.deltas), {**result.details, answers.ANSWER: waiting}
        )
        if found:  # the players may answer it before it lands (issue #418)
            pending = {**waiting, "asks": found, "answers": {}}
            result = replace(result, details={**result.details, answers.ANSWER: pending})
        else:
            result = _effect(rules, cast_action, state, result, dice)
    result = lasting.after_action(rules, cast_action, state, held, result)
    deltas = list(result.deltas)
    if fight and caster in fight.get("fighters", []):
        now = _applied(state, deltas).get("fight") or fight
        spent = {**now, "reacted": [*now.get("reacted", []), caster]}
        deltas.append(StateDelta("set", FIGHT_TARGET, "", spent))
    return Resolution(result.success, result.summary, deltas, result.details)


def _in_range(rules: D20, spell: Spell, target: object, state: JSON, actor: str) -> str | None:
    """The target, checked: present, and in a fight within the spell's range (a hard limit;
    touch is melee reach). A personal spell has no target but the caster."""
    if target is None or target == actor:
        return None
    who = entity_title(state["entities"][actor]) or actor
    if spell.range == magic.PERSONAL:
        raise IntentError(f"{spell.name} works only on {who}")
    if not isinstance(target, str) or target not in state["entities"]:
        raise IntentError(f"there is no {target!r} here")
    if target not in (state.get("scene") or {}).get("present", []):
        raise IntentError(f"{entity_title(state['entities'][target]) or target} isn't here")
    fight = state.get("fight")
    if fight and target in fight.get("cards", {}) and target not in fight.get("pcs", []):
        meters = fights.distance(fight, target, actor)
        reach = rules.pack.reach if spell.range == magic.TOUCH else spell.range
        if isinstance(reach, int) and meters > reach:
            raise IntentError(f"{spell.name} reaches {reach} m; the target is {meters} m away")
    return target


def _party(state: JSON) -> list[str]:
    return list(state.get("party") or [])


def _effect(
    rules: D20, action: Action, state: JSON, resolution: Resolution, dice: Dice
) -> Resolution:
    """What a spell that worked does: damage, healing and pushes in code, the rest told by
    the GM (D-101)."""
    details = {**resolution.details, "spell_works": True}
    out = Resolution(resolution.success, resolution.summary, resolution.deltas, details)
    spell = rules.pack.spells[details["spell"]["name"]]
    if spell.effect in ("shatter", "cook"):
        return _on_things(rules, action, state, out, spell, dice)
    pick = getattr(action, "defence", "")
    if isinstance(pick, str) and pick.startswith(answers.COUNTER):  # a foe's counter-spell
        out = _foe_counter(rules, action, state, out, pick.removeprefix(answers.COUNTER), dice)
        if out.details["spell"]["power"] <= 0:
            return out
    return spell_effects.apply(rules, action, state, out, dice)


def _on_things(
    rules: D20, action: Action, state: JSON, resolution: Resolution, spell: Spell, dice: Dice
) -> Resolution:
    """A spell on an object or on food (issue #439): ``shatter`` breaks the object the GM
    names, armor ignored, its damage kept on the place like a blow's; ``cook`` cooks the
    caster's raw food at once with no roll."""
    from aigm_d20 import _applied, _Changes

    changes = _Changes(_applied(state, resolution.deltas))
    details = dict(resolution.details)
    if spell.effect == "cook":
        details["things"] = food.cook_now(rules, changes, action.actor)
    else:
        label, thing = crafts.target(rules, action.params)
        count, sides = spell.dice or (0, 0)
        power = details["spell"]["power"]
        damage = sum(
            dice.roll(count + power - 1, sides, label=f"{spell.name} on {label}", by=action.actor)
        )
        broken, left = crafts.hit(state, changes, label, thing, damage)
        details.update(object=label, damage=damage, broken=broken)
        details["things"] = f"{label} " + (
            "breaks apart" if broken else f"cracks ({left} more to break it)"
        )
        details["slip"] = [*details.get("slip", []), ["Object", f"{label}: {damage} damage"]]
    deltas = [*resolution.deltas, *changes.deltas]
    return Resolution(resolution.success, resolution.summary, deltas, details)


def _foe_counter(
    rules: D20, action: Action, state: JSON, resolution: Resolution, name: str, dice: Dice
) -> Resolution:
    """The target foe casts a counter-spell at the player's working spell, on the GM's pick
    (issue #418): at the lowest power level that undoes it, or the highest it can pay for."""
    from aigm_d20 import _applied, _Changes

    foe = action.params.get("target")
    details = dict(resolution.details)
    now = _applied(state, resolution.deltas)
    spell = rules.pack.spells.get(name)
    if not isinstance(foe, str) or spell is None or spell.effect != "counter":
        return resolution
    reason, levels = lasting.reaction_levels(rules, now["entities"][foe], foe, spell, now)
    if reason or not levels:
        return resolution
    power = details["spell"]["power"]
    level = next((p for p in levels if p >= power), levels[-1])
    changes = _Changes(now)
    done = lasting.react(rules, changes, foe, name, level, dice, False)
    left = power - done["cut"]
    details["slip"] = [*details.get("slip", []), *done["slip"]]
    summary = resolution.summary
    if done["cut"]:
        details["spell"] = {**details["spell"], "power": left}
        details["countered"] = {"by": changes.name(foe), "spell": name, "left": left}
        summary += (
            f", but {changes.name(foe)}'s {name} unravels it: no effect"
            if left <= 0
            else f"; {changes.name(foe)}'s {name} weakens it to power level {left}"
        )
    deltas = [*resolution.deltas, *changes.deltas]
    return Resolution(resolution.success, summary, deltas, details)


def choices(rules: D20, action: Action, resolution: Resolution, state: JSON) -> list[Choice]:
    """Push after a failed casting roll that isn't a natural 20; a natural 1's pick."""
    from aigm_d20 import NATURAL_FAILURE, NATURAL_SUCCESS

    details = resolution.details
    if "roll" not in details or details.get("dragon") or details.get("refused"):
        return []
    if resolution.success:
        if details.get("natural") != NATURAL_SUCCESS:
            return []
        fighting = bool(state.get("fight"))
        return [
            Choice(f"dragon_{key}", label, hint)
            for key, label, hint in DRAGON_PICKS
            if key != "again" or fighting
        ]
    if "pushed" in details or details.get("natural") == NATURAL_FAILURE:
        return []
    return rules._push_choice(action, state)


def choose(
    rules: D20, action: Action, resolution: Resolution, pick: Pick, state: JSON, dice: Dice
) -> Resolution:
    from aigm_d20 import SIDES, _applied, _Changes, _push_label, roll_under

    offered = {c.id: c for c in choices(rules, action, resolution, state)}
    if pick.choice not in offered:
        raise IntentError(f"no choice {pick.choice!r} now")
    details = dict(resolution.details)
    deltas = list(resolution.deltas)
    if pick.choice.startswith("dragon_"):
        key = pick.choice.removeprefix("dragon_")
        details["dragon"] = key
        spell = details["spell"]
        summary = resolution.summary
        if key == "free":
            refund = [d for d in deltas if d.target == action.actor and d.path == "wp"]
            deltas = [d for d in deltas if d not in refund]
            if back := details.get("wp_from_find"):  # the find's WP comes back too (D-137)
                now = records(_applied(state, deltas)).get(back["item"]) or {}
                stored = min(treasure.STORE, treasure.stored(now) + back["wp"])
                deltas.append(
                    treasure.record(
                        _applied(state, deltas), {back["item"]: {treasure.STORED: stored}}
                    )
                )
            summary += ". The spell costs no WP"
        elif key == "again":
            round_now = (state.get("fight") or {}).get("round")
            deltas.append(StateDelta("set", action.actor, AGAIN, round_now))
            summary += ". The caster may cast another spell at once, with a bane"
        else:
            summary += f". {spell['name']} goes off with double force"
            return spell_effects.double(rules, state, Resolution(True, summary, deltas, details))
        return Resolution(True, summary, deltas, details)
    paid, pushed, cost, _harm = rules._pay_push(action.actor, pick, offered["push"], state)
    skill, target = details["skill"], details["target"]
    roll = roll_under(
        target, details["boons"], details["banes"], dice, f"{skill} push", by=action.actor
    )
    details.update(
        pushed={**pushed, "first_roll": details["roll"]},
        roll=roll.kept,
        dice=list(roll.dice),
        natural=roll.natural,
        slip=[
            *details["slip"],
            ["Pushed", _push_label(pushed)],
            ["Re-roll", f"{roll.kept} against {target}"],
        ],
        first_try=resolution.summary,
    )
    summary = (
        f"{resolution.summary}. {details['caster']} pushes the roll, {cost}, and re-rolls: "
        f"{'succeeds' if roll.success else 'fails'} (rolled {roll.kept} against {target})"
    )
    deltas = [*deltas, *paid]
    if roll.natural == SIDES:  # a pushed roll can still go terribly wrong (D-081)
        changes = _Changes(_applied(state, deltas))
        spell = details["spell"]
        details["magic_mishap"] = found = mishap(
            rules, changes, action.actor, spell["name"], spell["power"], dice,
            action.actor in _party(state),
        )  # fmt: skip
        details["slip"] = [*details["slip"], *found.get("slip", [])]
        deltas += changes.deltas
    out = Resolution(roll.success, summary, deltas, details)
    return _effect(rules, action, state, out, dice) if roll.success else out


def free_cast(rules: D20, actor: str, params: JSON, state: JSON) -> bool:
    """Whether this cast doesn't use the caster's action: a reaction spell, a natural 1's
    second spell, or a second spell with a ``two_spells`` ability (D-101)."""
    spell = (
        rules.pack.spells.get(params.get("spell")) if isinstance(params.get("spell"), str) else None
    )
    if spell is None:
        return False
    char = state["entities"][actor]
    if spell.time == "reaction" or _again(char, state.get("fight")):
        return True
    return bool(two_spells(rules, actor, params, state))


def two_spells(rules: D20, actor: str, params: JSON, state: JSON) -> abilities.Ability | None:
    """The ``two_spells`` ability a second, different spell in the same action uses."""
    char = state["entities"][actor]
    named = params.get("abilities") or []
    fight = state.get("fight") or {}
    turn = fight.get("turn") or {}
    if turn.get("pc") != actor or not turn.get("cast") or turn.get("second"):
        return None
    if params.get("spell") == turn["cast"]:
        return None
    for ability in abilities.held(rules.pack.abilities, char):
        if ability.effect == "two_spells" and ability.name in named:
            return ability
    return None


def rows(
    rules: D20, actor: str, state: JSON
) -> list[tuple[str, str, str, Button | None, str, str]]:
    """Each spell the character knows for the Abilities drawer: name, text, cost, a Cast
    button, a note and the school it is cast with (issue #584)."""
    pack = rules.pack
    if pack.magic is None:
        return []
    char = state["entities"][actor]
    out = []
    ready = magic.ready(pack.spells, char)
    for name in magic.known(char):
        spell = pack.spells.get(name)
        if spell is None:
            continue
        cost = (
            f"{pack.magic.trick_wp} WP"
            if spell.trick
            else f"{pack.magic.level_wp} WP a level"
            if spell.power
            else f"{pack.magic.level_wp} WP"
        )
        kind = "Trick" if spell.trick else f"Rank {spell.rank}"
        note = f"{kind}, {spell.time}" + ("" if spell.trick or name in ready else ", not prepared")
        grimoire = name not in ready
        reason = ""
        try:
            check(rules, actor, name, state, grimoire=grimoire)
        except IntentError as exc:
            reason = str(exc)
        if not reason and (why := rules.cannot_act(Action("cast", actor, {"spell": name}), state)):
            reason = why[0].upper() + why[1:]
        least = magic.cost(pack.magic, spell, 1)
        if not reason and char.get("wp", 0) < least:
            reason = f"Needs {least} WP; type the cast to draw power from the body."
        options = (
            tuple((str(n), f"Power level {n}") for n in range(1, pack.magic.levels + 1))
            if spell.power
            else ()
        )
        if spell.effect in spell_effects.EFFECTS:  # the button picks a target at level 1
            options = _aims(rules, spell, actor, state)
            if not reason and spell.area and not state.get("fight"):
                reason = "Say in your words who it catches."
            elif not reason and not spell.area and not options:
                reason = "There is no one to cast it at."
        label = f"Cast {name}" + (" from the grimoire" if grimoire else "")
        button = Button(f"cast:{name}", label, enabled=not reason, reason=reason, options=options)
        school = magic.school_of(pack.magic, spell, char.get("skills") or {})
        school = school or ("" if spell.school == magic.GENERAL else spell.school)
        out.append((name, spell.text, cost, button, note, school))
    return out


def _aims(rules: D20, spell: Spell, actor: str, state: JSON) -> tuple[tuple[str, str], ...]:
    """Whom a Cast button may aim a single-target spell at: foes in range in a fight, or
    for healing the caster and the others present who aren't foes."""
    if spell.area:
        return ()
    chars, fight = state["entities"], state.get("fight")
    present = (state.get("scene") or {}).get("present", [])
    foes = rules._foes_up(state) if fight else []
    if spell.effect == "heal":
        ids = [e for e in present if e not in foes and isinstance(chars[e].get("hp"), int)]
        ids = [e for e in ids if not (spell.others_only and e == actor)]
    else:
        ids = foes if fight else [e for e in present if e != actor]
    out = []
    for eid in ids:
        try:
            _in_range(rules, spell, eid, state, actor)
        except IntentError:
            continue
        out.append((eid, entity_title(chars[eid]) or eid))
    return tuple(out)


def press(rules: D20, actor: str, button: str, option: str | None, state: JSON) -> Action:
    name = button.removeprefix("cast:")
    found = next((r for r in rows(rules, actor, state) if r[3] and r[3].id == button), None)
    if found is None or found[3] is None:
        raise IntentError(f"there is no button {button!r} now")
    use = found[3]
    if not use.enabled:
        raise IntentError(use.reason)
    if use.options and option not in dict(use.options):
        raise IntentError(f"pick one of {', '.join(dict(use.options))}")
    char = state["entities"][actor]
    params: JSON = {"spell": name}
    spell = rules.pack.spells[name]
    if spell.effect not in spell_effects.EFFECTS:
        if option:
            params["power"] = int(option)
    elif spell.area:
        params["targets"] = rules._foes_up(state)
    elif option:
        params["target"] = option
    if name not in magic.ready(rules.pack.spells, char):
        params["grimoire"] = True
    return Action("cast", actor, params)


def brief_lines(details: JSON) -> list[str]:
    """What the narrator is told about a spell."""
    spell = details.get("spell")
    if not spell:
        return []
    who = details.get("caster") or "The caster"
    if spell.get("reading"):
        return [f"{who} reads the spell from the grimoire; it isn't cast yet."]
    lines = []
    countered = details.get("countered")
    if countered:  # a counter-spell (issue #418)
        cut = (
            "unravels it before it lands: it has no effect"
            if countered["left"] <= 0
            else f"weakens it to power level {countered['left']}"
        )
        lines.append(f"{countered['by']}'s {countered['spell']} {cut}.")
        if countered["left"] <= 0:
            return lines
    if details.get("spell_works"):
        line = f"{who}'s spell {spell['name']} works"
        if spell.get("text"):
            line += f": {spell['text'].rstrip('.')}"
        lines.append(line + ".")
        if spell.get("effect") == "gm":
            lines.append(
                "As game master, give what the spell promises from what the game knows, "
                "honestly and helpfully."
            )
    elif "roll" in details or details.get("body"):
        lines.append(
            f"{who}'s spell {spell['name']} fails: it has no effect, though the WP is spent. "
            "Describe how freely, without any lasting effect."
        )
    lines += spell_effects.brief_lines(details)
    if details.get("things"):
        lines.append(f"{details['things']}.")
    if details.get("body"):
        lines.append(f"{who} draws power from their own body and is hurt by it.")
    if found := details.get("magic_mishap"):
        lines.append(f"A natural 20 on the spell, a magical mishap: {found['text'].rstrip('.')}.")
        lines += [f"{line}." for line in found.get("lines", [])]
    return lines


def schema(rules: D20) -> list[JSON]:
    """The ``cast`` and ``prepare`` actions, when the pack has spells (D-101)."""
    pack = rules.pack
    if pack.magic is None or not pack.spells:
        return []
    two = [a.name for a in pack.abilities.values() if a.effect == "two_spells"]
    cast = {
        "spell": {"enum": list(pack.spells)},
        "power": {
            "type": "integer",
            "minimum": 1,
            "maximum": pack.magic.levels,
            "description": "The power level the player picks, for a spell that has them; "
            "1 if they don't say.",
        },
        "target": {
            "type": "string",
            "description": "The exact ID of whom it is cast on, if not the caster.",
        },
        "also": {
            "type": "array",
            "items": {"type": "string"},
            "description": "For a spell that can hit more targets at higher power: the "
            "exact IDs of the extra targets, one for each level beyond 1.",
        },
        "targets": {
            "type": "array",
            "items": {"type": "string"},
            "description": "As game master, for an area spell: the exact IDs of everyone "
            "caught in the area.",
        },
        "dodging": {
            "type": "array",
            "items": {"type": "string"},
            "description": "As game master, for an area spell in a fight: the IDs of foes "
            "caught who try to dodge it (it uses their turn).",
        },
        **(
            {
                "object": {
                    "type": "string",
                    "description": "For a spell on an object: what it is, in a few words.",
                },
                **({"kind": {"enum": list(pack.objects)}} if pack.objects else {}),
                "armor": {"type": "integer", "description": "An object not in the list."},
                "hp": {"type": "integer", "description": "An object not in the list."},
                "reason": {"type": "string", "description": "Why the object has that hp."},
            }
            if any(s.effect == "shatter" for s in pack.spells.values())
            else {}
        ),
        "sparing": {
            "type": "boolean",
            "description": "For an area spell: the caster leaves someone in the area out "
            "(they are not in targets). It gives a bane on the casting roll.",
        },
        "indoors": {
            "type": "boolean",
            "description": "True when the spell is cast indoors or underground.",
        },
        **arcana.schema_fields(),
        "direction": {
            "enum": ["give", "take"],
            "description": "For a spell that moves WP: give the caster's WP or take the target's.",
        },
        "unwilling": {
            "type": "boolean",
            "description": "As game master: true when the target of a WP-moving spell refuses it.",
        },
        "grimoire": {
            "type": "boolean",
            "description": "True when the player casts a spell they haven't prepared, reading "
            "it from their grimoire (it takes twice as long).",
        },
        "body_die": {
            "enum": list(magic.BODY_DICE),
            "description": "Only when a caster with 0 WP draws power from their body: the "
            "sides of the die the player picks.",
        },
        "cannot": {
            "type": "boolean",
            "description": "As game master: true when the caster can't speak or move their "
            "hands right now (gagged, bound), which stops spells that need words or gestures.",
        },
        "cannot_reason": {"type": "string"},
        **(
            {
                "abilities": {
                    "type": "array",
                    "items": {"enum": two},
                    "description": "An ability the player names to cast a second spell in "
                    "the same action.",
                }
            }
            if two
            else {}
        ),
    }
    aim = {
        k: cast[k]
        for k in ("power", "target", "also", "targets", "dodging", "sparing", "indoors")
        + ("from_item", "wp_from")
        if k in cast
    }
    return [
        {
            "description": "As GM, call this when a non-player character who knows magic "
            "casts one of its spells (see its sheet or record). In a fight it is that "
            "character's turn this round. Code checks it, spends the WP and rolls.",
            "properties": {
                "kind": {"const": "npc_cast"},
                "params": {
                    "required": ["caster", "spell", "reason"],
                    "properties": {
                        "caster": {"type": "string", "description": "The caster's exact ID."},
                        **aim,
                        "spell": cast["spell"],
                        "reason": {"type": "string", "description": "Why they cast it now."},
                    },
                },
            },
        },
        {
            "description": "Cast one of the actor's own spells or magic tricks (see their "
            "sheet). Code checks it, spends the WP and rolls.",
            "properties": {
                "kind": {"const": "cast"},
                "params": {"required": ["spell"], "properties": cast},
            },
        },
        {
            "description": "Outside a fight: study the grimoire for a shift to choose which "
            "spells the actor keeps prepared (the full new list). With rest true it is "
            "also a shift rest, with the rest's fields.",
            "properties": {
                "kind": {"const": "prepare"},
                "params": {
                    "required": ["spells"],
                    "properties": {
                        "spells": {"type": "array", "items": {"enum": list(pack.spells)}},
                        "rest": {"type": "boolean"},
                        "safe": {"type": "boolean"},
                        "safety_reason": {"type": "string"},
                        "interrupted": {"type": "boolean"},
                        "reason": {"type": "string"},
                    },
                },
            },
        },
    ]


CURSES = "curses"
"""Sheet entry: lasting mishaps that end on a morning roll (D-081)."""


def mishap(
    rules: D20, changes: _Changes, actor: str, spell: str, power: int, dice: Dice, pc: bool
) -> JSON:
    """Roll on the pack's magical mishap table and apply the row (D-081). Returns what the
    narrator and the slip are told: ``text``, ``lines`` and ``slip``."""
    table = rules.pack.magic.mishaps if rules.pack.magic else ()
    if not table:
        return {}
    (n,) = dice.roll(1, len(table), label=f"{changes.name(actor)} magical mishap", by=actor)
    out = befall(rules, changes, actor, table[n - 1], spell, power, dice, pc)
    out["row"] = n
    out["slip"] = [["Magical mishap", f"{n}: {table[n - 1].text}"], *out["slip"][1:]]
    return out


def befall(
    rules: D20,
    changes: _Changes,
    actor: str,
    row: magic.MagicMishap,
    spell: str,
    power: int,
    dice: Dice,
    pc: bool,
    dispel: bool = False,
) -> JSON:
    """Apply one mishap row to ``actor``: a spell's mishap, or a monster's curse (D-113),
    which Dispel can lift unless the row is ``lasting``."""
    from aigm_d20 import hazards

    who = changes.name(actor)
    char = changes[actor]
    lines: list[str] = []
    out: JSON = {"text": row.text, "effect": row.effect}
    if row.effect == "condition" and row.condition:
        if row.condition in char.get("conditions", []):
            lines.append(f"{who} is already {row.condition}")
        else:
            changes.deltas.append(StateDelta("add", actor, "conditions", row.condition))
            lines.append(f"{who} becomes {row.condition}")
    elif row.effect in ("damage", "wp_loss") and row.dice:
        count, sides = row.dice
        rolled = sum(dice.roll(count * power, sides, label=f"{who} mishap {row.effect}", by=actor))
        if row.effect == "damage":
            harm: list[JSON] = []
            rules._hurt(changes, actor, rolled, pc, False, harm)
            out["harm"] = harm
            lines.append(f"{who} takes {rolled} damage")
        else:
            changes.set(actor, "wp", max(0, char.get("wp", 0) - rolled))
            lines.append(f"{who} loses {rolled} WP")
    elif row.effect == "disease" and row.dice:
        virulence = sum(dice.roll(*row.dice, label=f"{who} mishap virulence", by=actor))
        if rules.pack.disease is not None:
            caught = hazards.expose(rules, changes, actor, "magical sickness", dice, virulence)
            lines.append(caught["line"])
        lines.append(
            f"A magical sickness (virulence {virulence}) clings to {who}: as game master, "
            "anyone they touch in the next shift may catch it"
        )
    elif row.effect == "other_spell":
        others = [s for s in magic.known(char) if s != spell]
        if others:
            (k,) = dice.roll(1, len(others), label=f"{who} stray spell")
            out["stray"] = others[k - 1]
            lines.append(f"{others[k - 1]} goes off instead, at the same target and power")
    elif row.effect in ("curse", "animal", "blind"):
        curse: JSON = {"text": row.text, "ends": row.ends}
        if row.every == "shift":
            curse["every"] = "shift"
        if row.effect == "blind":
            curse["blind"] = True  # fights as in darkness while it lasts (D-113)
        if dispel and not row.lasting:
            curse["dispel"] = True
        if row.kinds:
            (k,) = dice.roll(1, len(row.kinds), label=f"{who} turns into")
            curse["kind"] = row.kinds[k - 1]
            lines.append(f"{who} becomes a {row.kinds[k - 1]} and can't speak")
        changes.set(actor, CURSES, [*char.get(CURSES, []), curse])
        when = "shift" if row.every == "shift" else "morning"
        lines.append(f"Each {when} a D{row.ends} roll of 1 ends it")
    elif row.effect in ("younger", "older"):
        lines += _age(rules, changes, actor, 1 if row.effect == "older" else -1)
    elif row.effect == "demon":
        lines.append("As game master, bring a demon into the story within a shift")
    elif row.effect in ("friend", "backfire"):
        lines.append(
            "The spell also strikes a friend or other unintended victim"
            if row.effect == "friend"
            else "The spell turns back on the caster"
        )
    out["lines"] = lines
    out["slip"] = [["Mishap", row.text], *(["Mishap", x] for x in lines)]
    return out


def _age(rules: D20, changes: _Changes, eid: str, step: int) -> list[str]:
    """One age group older or younger for good; attributes follow the creation table."""
    pack = rules.pack
    char, who = changes[eid], changes.name(eid)
    ages = pack.creation.ages if pack.creation else {}
    names = list(ages)
    now = char.get("age")
    if now not in ages:
        return [f"{who} grows {'older' if step > 0 else 'younger'}, as the story tells"]
    at = names.index(now) + step
    top = pack.max_attribute
    beyond = not 0 <= at < len(names)
    if not beyond:
        new = names[at]
        diff = {
            a: ages[new].changes.get(a, 0) - ages[now].changes.get(a, 0) for a in pack.attributes
        }
        changes.set(eid, "age", new)
        line = f"{who} is {new} now"
    else:
        diff = {a: -2 for a in {pack.strength or pack.hp_attribute, pack.hp_attribute}}
        line = f"{who} becomes {'a child' if step < 0 else 'very frail'}"
    for attribute, change in diff.items():
        value = char.get(attribute)
        if not change or not isinstance(value, int):
            continue
        new_value = max(3 if beyond else 1, min(top, value + change))
        changes.set(eid, attribute, new_value)
        for pool, source in (("hp", pack.hp_attribute), ("wp", pack.wp_attribute)):
            if attribute == source and isinstance(char.get(f"max_{pool}"), int):
                most = max(1, char[f"max_{pool}"] + new_value - value)
                changes.set(eid, f"max_{pool}", most)
                changes.set(eid, pool, min(most, max(0, char.get(pool, 0) + new_value - value)))
    return [line]


def mornings(rules: D20, changes: _Changes, start: int, end: int, dice: Dice) -> list[str]:
    """Each morning between ``start`` and ``end``, a cursed character rolls each curse's die;
    a 1 ends it (D-081)."""
    from aigm_d20 import DAY, SHIFT

    days = end // DAY - start // DAY
    shifts = end // SHIFT - start // SHIFT
    lines: list[str] = []
    if shifts <= 0:
        return lines
    for eid in list(changes._entities):
        curses = changes[eid].get(CURSES)
        if not curses or changes[eid].get("dead"):
            continue
        kept = []
        for curse in curses:
            ended = False
            each = "shift" if curse.get("every") == "shift" else "morning"
            for _ in range(shifts if each == "shift" else days):
                (n,) = dice.roll(1, curse["ends"], label=f"{changes.name(eid)} {each} roll", by=eid)
                if n == 1:
                    ended = True
                    break
            if ended:
                lines.append(f"{changes.name(eid)} is free of a curse: {curse['text']}")
            else:
                kept.append(curse)
        if kept != curses:
            changes.set(eid, CURSES, kept)
    return lines
