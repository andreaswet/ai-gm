"""Casting and preparing spells (D-101). The spell data is in :mod:`.magic`."""

from __future__ import annotations

from typing import TYPE_CHECKING

from aigm.core.names import entity_title
from aigm.ruleset import JSON, Action, Button, Choice, IntentError, Pick, Resolution, StateDelta
from aigm.rulesets.d20 import abilities, gear, magic
from aigm.rulesets.d20 import fight as fights
from aigm.rulesets.d20.magic import Spell

if TYPE_CHECKING:
    from aigm.dice import Dice
    from aigm.rulesets.d20 import D20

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
    limit = prepared_limit(rules, char)
    if len(out) > limit:
        raise IntentError(f"{who} can keep only {limit} spells prepared")
    return out


def prepare(rules: D20, action: Action, state: JSON, dice: Dice) -> Resolution:
    """A shift of study with the grimoire; as a shift rest when ``rest`` is true."""
    from aigm.rulesets.d20 import SHIFT, _Changes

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


def cast(rules: D20, action: Action, state: JSON, dice: Dice) -> Resolution:
    from aigm.rulesets.d20 import ACTIVITY_TIME, _Changes, roll_under

    pack, params, actor = rules.pack, action.params, action.actor
    grimoire = params.get("grimoire") is True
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
    power = magic.power_level(pack.magic, spell, params.get("power"))
    wp_cost = magic.cost(pack.magic, spell, power)
    wp = char.get("wp", 0) if isinstance(char.get("wp"), int) else 0
    slip: list[list[str]] = []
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
    elif wp == 0 and params.get("body_die") is not None:
        sides = params["body_die"]
        if sides not in magic.BODY_DICE:
            raise IntentError(
                f"power from the body uses one of D{', D'.join(map(str, magic.BODY_DICE))}"
            )
        if spell.effect == "heal":
            raise IntentError("power from the body can't fuel a healing spell")
        (body,) = dice.roll(1, sides, label=f"{who} power from the body")
        slip.append(["Power from the body", f"D{sides}: {body} WP and {body} damage"])
    else:
        raise IntentError(
            f"{spell.name} needs {wp_cost} WP; {who} has {wp}"
            + (". At 0 WP, power can be drawn from the body (pick a die)." if wp == 0 else "")
        )
    if spell.ingredient is not None:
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
        **({"spell_target": changes.name(target)} if target else {}),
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
    elif spell.trick:
        summary += ": a trick, it simply works"
    else:
        school = magic.school_of(pack.magic, spell, char.get("skills") or {})
        assert school is not None
        attribute, target = rules._target(char, school, who, npc=actor not in _party(state))
        banes = rules._condition_banes(char, attribute, school)
        if again:
            banes.append("a second spell at once")
        roll = roll_under(target, [], banes, dice, f"{school} roll")
        success = roll.success
        slip += [["Bane", b] for b in banes]
        slip.append(["Roll", f"{school} {roll.kept} against {target}"])
        summary += (
            f" and {'succeeds' if success else 'fails'} (rolled {roll.kept} against {target})"
        )
        details.update(
            skill=school,
            target=target,
            boons=[],
            banes=banes,
            roll=roll.kept,
            dice=list(roll.dice),
            natural=roll.natural,
        )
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
    return _effect(rules, action, resolution) if success else resolution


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
        meters = fights.distance(fight, target)
        reach = rules.pack.reach if spell.range == magic.TOUCH else spell.range
        if isinstance(reach, int) and meters > reach:
            raise IntentError(f"{spell.name} reaches {reach} m; the target is {meters} m away")
    return target


def _party(state: JSON) -> list[str]:
    return list(state.get("party") or [])


def _effect(rules: D20, action: Action, resolution: Resolution) -> Resolution:
    """What a spell that worked does. Effects the GM tells are only told (D-101)."""
    details = {**resolution.details, "spell_works": True}
    return Resolution(resolution.success, resolution.summary, resolution.deltas, details)


def choices(rules: D20, action: Action, resolution: Resolution, state: JSON) -> list[Choice]:
    """Push after a failed casting roll that isn't a natural 20; a natural 1's pick."""
    from aigm.rulesets.d20 import NATURAL_FAILURE, NATURAL_SUCCESS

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
    return rules._push_choice(action, details, state)


def choose(
    rules: D20, action: Action, resolution: Resolution, pick: Pick, state: JSON, dice: Dice
) -> Resolution:
    from aigm.rulesets.d20 import _push_label, roll_under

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
            summary += ". The spell costs no WP"
        elif key == "again":
            round_now = (state.get("fight") or {}).get("round")
            deltas.append(StateDelta("set", action.actor, AGAIN, round_now))
            summary += ". The caster may cast another spell at once, with a bane"
        else:
            summary += f". {spell['name']} goes off with double force"
        return Resolution(True, summary, deltas, details)
    paid, pushed, cost, _harm = rules._pay_push(action.actor, pick, offered["push"], state)
    skill, target = details["skill"], details["target"]
    roll = roll_under(target, details["boons"], details["banes"], dice, f"{skill} push")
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
    out = Resolution(roll.success, summary, [*deltas, *paid], details)
    return _effect(rules, action, out) if roll.success else out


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


def rows(rules: D20, actor: str, state: JSON) -> list[tuple[str, str, str, Button | None, str]]:
    """Each spell the character knows for the Abilities drawer: name, text, cost, a Cast
    button and a note."""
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
        label = f"Cast {name}" + (" from the grimoire" if grimoire else "")
        button = Button(f"cast:{name}", label, enabled=not reason, reason=reason, options=options)
        out.append((name, spell.text, cost, button, note))
    return out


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
    if option:
        params["power"] = int(option)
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
    if details.get("body"):
        lines.append(f"{who} draws power from their own body and is hurt by it.")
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
    return [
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
