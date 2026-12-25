"""Using relics and casting rituals (D-122, issue #486); the pack's side is in ``magic``.

A relic is used as an action: its effect happens, then the user tests Spirit. A failure
stuns them for the next round and the relic sleeps until dawn; a 1 also spends the relic
and costs HP. A ritual is cast from a daily number of casts (rolled at the day's first
cast, plus Spirit): a Spirit test, made easier by taking longer or spilling blood, harder
under duress. A success spends a cast; a failure locks that ritual until dawn and rolls a
mishap. With no casts left, nothing is cast (``None``). The same mishap twice kills the
caster. Kept on the sheet: ``rituals`` (known), ``casts`` (``day`` and ``left``),
``rituals_locked`` and ``relics_asleep`` (name to the clock time it wakes) and
``mishaps`` (the numbers rolled).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace

from aigm.core.delta import SCENE_TARGET
from aigm.core.state import LAST_PLACE
from aigm.dice import Dice
from aigm.ruleset import JSON, IntentError, StateDelta
from aigm.rulesets.d20_dr import defeat, effects, features, fight, rites, sheet
from aigm.rulesets.d20_dr.magic import UNITS, Effect, Magic
from aigm.rulesets.d20_dr.pack import RulesPack
from aigm.rulesets.d20_dr.pets import free_id
from aigm.rulesets.d20_dr.rolls import Roll
from aigm.rulesets.d20_dr.sheet import DAY, HOUR, MINUTE, ROUND, Changes

TIMES = {"action": (0, 0), "minute": (-2, MINUTE), "hour": (-4, HOUR)}
"""How long a ritual takes: the DR change and the time it adds."""
SUMMONED = "_summoned"
"""A summoned creature's record: who called it (``by``) and when it goes (``until``)."""
SPELL_RANKS = "_spells"
"""A character's spells and their ranks; ``sheet_facts`` shows them to the player."""
SHEET_KEYS = (
    "temp_hp",
    "rituals",
    "casts",
    "rituals_locked",
    "relics_asleep",
    "mishaps",
    "returns_at",
    "died_at",
    "prayers",
    "_prayed",
    SPELL_RANKS,
    "_spelled",
    "_lingers",
    SUMMONED,
    "_powers",
    "_fed",
    "_dawn",
    "_gift",
    "_soaked",
)


def _magic(pack: RulesPack) -> Magic:
    if pack.magic is None:
        raise IntentError("this game has no relics or rituals")
    return pack.magic


def blocked(magic: Magic, pack: RulesPack, char: JSON) -> str | None:
    """Why magic won't work for this character now, or ``None``."""
    if int(char.get("armor", 0) or 0) > magic.armor_for(char.get("class")):
        return "magic doesn't work in armor that heavy"
    metal = {m.casefold() for m in magic.metal}
    held = [k for k, n in (char.get("items") or {}).items() if type(n) is int and n > 0]
    if any(str(x).casefold() in metal for x in [char.get("weapon"), *held] if x):
        return "magic fails near cold iron or metal"
    return None


def _dawn(clock: int) -> int:
    return (clock // DAY + 1) * DAY


def named(params: JSON) -> list:
    """Whom an action names, as ``targets`` or as one ``target``."""
    raw = params.get("targets")
    if raw is None and isinstance(params.get("target"), str):
        return [params["target"]]
    return raw if isinstance(raw, list) else []


def _targets(
    effect: Effect, caster: str, params: JSON, changes: Changes, here: set[str]
) -> list[str]:
    if not effect.needs_targets:
        return [caster]
    if effect.target == "foes":
        if not changes.foes:
            raise IntentError(f"{effect.name} is for a fight, and there are no foes here")
        return _suited(effect, changes, changes.foes)
    if effect.target == "random":  # who it is gets rolled when it works
        others = [e for e in sorted(here - {caster}) if _creature(changes[e])]
        if not others:
            raise IntentError(f"there is no one else here for {effect.name}")
        return _suited(effect, changes, others)
    raw = named(params)
    if effect.met:
        if not raw or any(t not in here and not _met(changes, t) for t in raw):
            raise IntentError("name someone the party has met (targets)")
    elif not raw or any(t not in here for t in raw):
        raise IntentError("name the target(s) here (targets)")
    if len(set(raw)) != len(raw):
        raise IntentError("name each target once")
    if effect.target == "one" and len(raw) != 1:
        raise IntentError(f"{effect.name} has one target")
    if effect.most and len(raw) > effect.most:
        raise IntentError(f"{effect.name} reaches {effect.most} at most")
    if effect.effect == "sway" and any(t in (caster, *changes.party) for t in raw):
        raise IntentError(f"{effect.name} is for someone the player doesn't play")
    for target in raw:
        if why := _unsuited(effect, changes, str(target)):
            raise IntentError(why)
    return [str(t) for t in raw]


def _met(changes: Changes, target: object) -> bool:
    """Code keeps a last known place for everyone who has been in a scene with the party."""
    return isinstance(target, str) and target in changes and bool(changes[target].get(LAST_PLACE))


def _creature(char: JSON) -> bool:
    return char.get("kind") == "character" and not sheet.is_dead(char)


def _suited(effect: Effect, changes: Changes, targets: list[str]) -> list[str]:
    """Those of a group the effect can work on. Refused, before anything is spent, when
    there is nobody among them."""
    why = {t: _unsuited(effect, changes, t) for t in targets}
    fit = [t for t in targets if not why[t]]
    if not fit:
        raise IntentError(why[targets[0]])
    return fit


def _unsuited(effect: Effect, changes: Changes, target: str) -> str:
    """Why the effect can't work on them, or an empty text."""
    char, name = changes[target], changes.name(target)
    if effect.living and (defeat.undead(char) or not _creature(char)):
        return f"{effect.name} works only on the living, and {name} isn't"
    if effect.effect != "revive" or not sheet.is_dead(char):
        return ""
    died = char.get("died_at")
    if effect.within and type(died) is int and changes.clock - died > effect.within:
        return f"{name} died too long ago for {effect.name}"
    if any(_walks(changes[e]) for e in changes.ids() if changes[e].get(RISEN_FROM) == target):
        return f"{name}'s body got up and walks"
    return ""


def _walks(risen: JSON) -> bool:
    return not sheet.is_dead(risen) and (sheet.hp(risen) or 0) > 0


RISEN_FROM = "risen_from"
"""On a foe that got up: whose body it was (as under a curse, D-336)."""
ON_TARGET = ("harm", "heal", "condition", "lift", "revive", "temp_hp", "boost", "sway")


def apply(
    effect: Effect,
    pack: RulesPack,
    changes: Changes,
    caster: str,
    targets: list[str],
    dice: Dice,
    party: list[str],
    ritual: str = "",
    wind: object = None,
) -> None:
    """Work one relic, ritual or mishap's effect. ``wind`` is what the caster asks of it."""
    notes, clock = changes.notes, changes.clock
    kind = effect.effect
    # How long a love lasts is rolled only for someone who falls in love.
    rolls = kind != "sway" or any(rites.smitten(pack, changes, t) for t in targets)
    amount = sheet.roll(dice, effect.roll, effect.name) if effect.roll and rolls else 0
    if effect.spirit:
        amount += sheet.ability(changes[caster], "spirit", clock)
    amount = max(0, amount)
    if effect.text:
        notes.append(f"{effect.name}: {effect.text}")
    if effect.count is not None and len(targets) > 1:
        most = sheet.roll(dice, effect.count, f"{effect.name}: how many")
        if effect.count_spirit:
            most += sheet.ability(changes[caster], "spirit", clock)
        spared = [changes.name(t) for t in targets[max(1, most) :]]
        targets = targets[: max(1, most)]
        if spared:
            rest = " and ".join([", ".join(spared[:-1]), spared[-1]] if spared[1:] else spared)
            notes.append(f"It reaches {len(targets)} and spares {rest}.")
    if effect.target == "random" and len(targets) > 1:
        (pick,) = dice.roll(1, len(targets), label=f"{effect.name}: who")
        targets = [targets[pick - 1]]
    if kind == "note":
        if effect.roll is not None:
            lasts = not effect.name.startswith("Mishap ")  # a mishap's roll may count anything
            time = _time(amount, effect.unit)
            notes.append(f"It lasts {time}." if lasts else f"({amount} {effect.unit})")
        return
    if kind == "self_harm":
        spec = effect.roll
        sheet.take_damage(changes, caster, amount, dice, pack, pc=caster in party, spec=spec)
    elif kind == "forget" and ritual:
        known = [r for r in changes[caster].get("rituals") or () if r != ritual]
        changes.set(caster, "rituals", known)
        notes.append(f"{changes.name(caster)} forgets {ritual}.")
    elif kind == "learn":
        learn_random(pack, changes, caster, dice)
    elif kind == "raise":
        now = sheet.ability(changes[caster], effect.ability, clock)
        top = pack.ability_range[1]
        changes.set(
            caster,
            effect.ability,
            min(top, int(changes[caster].get(effect.ability, 0)) + effect.amount),
        )
        notes.append(f"{changes.name(caster)}'s {effect.ability} rises from {now}.")
    elif kind == "summon":
        _summon(effect, pack, changes, caster, max(1, amount) if effect.roll else 1, dice)
    elif kind == "weather":
        until = _until(changes, caster, amount, effect.unit)
        notes.append(
            f"The weather obeys {changes.name(caster)} for {_time(max(1, amount), effect.unit)}."
        )
        rites.command_wind(effect, changes, caster, until, wind)
    elif kind == "call":
        rites.call(effect, pack, changes, caster)
    elif kind == "supply":
        (body,) = targets
        changes.set(body, BUTCHERED, True)
        sheet.set_item(
            changes, caster, effect.item, sheet.carries(changes[caster], effect.item) + amount
        )
        notes.append(f"{changes.name(caster)} gets {amount} {effect.item}.")
    given: dict[str, list[str]] = {}
    for eid in targets if kind in ON_TARGET else ():
        got = _on_target(effect, pack, changes, eid, amount, dice, party)
        if got:
            given.setdefault(got, []).append(changes.name(eid))
    for condition, names in given.items():  # said once for all who got it
        many = len(names) > 1
        who = f"{', '.join(names[:-1])} and {names[-1]}" if many else names[0]
        if effect.target == "foes" and len(names) > 2:
            who = f"All {len(names)} foes"
        time = f" for {_time(amount, effect.unit)}" if effect.roll is not None else ""
        does = pack.gear.conditions[condition].does
        does = f": {does}" if does else ""
        notes.append(f"{who} {'are' if many else 'is'} {condition}{time}{does}.")


def _summon(
    effect: Effect, pack: RulesPack, changes: Changes, caster: str, count: int, dice: Dice
) -> None:
    """``count`` creatures of the effect's foe kind, at the caster's side until dawn or
    sunset."""
    until = _dawn(changes.clock)
    if effect.dusk:
        until = _dawn(changes.clock - DAY // 2) + DAY // 2
    kind = pack.gear.foes[effect.foe]
    made = []
    for _ in range(count):
        eid = free_id(changes, effect.foe)
        name = f"{kind.kind.replace('-', ' ').capitalize()} {eid.rsplit('-', 1)[1]}"
        changes.create(eid, {"kind": "character", "name": name, "companion": True})
        hp = max(1, sheet.roll(dice, kind.hp, f"{name} HP"))
        for key, value in fight.foe_values(kind, hp).items():
            changes.set(eid, key, value)
        changes.set(eid, SUMMONED, {"by": caster, "until": until})
        changes.deltas.append(StateDelta("add", SCENE_TARGET, "present", eid))
        made.append(name)
    changes.notes.append(
        f"{', '.join(made)} {'comes' if count == 1 else 'come'} to "
        f"{changes.name(caster)}'s side until {'sunset' if effect.dusk else 'dawn'}."
    )


def dismiss(changes: Changes, party: list[str], present: list[str]) -> None:
    """Summoned creatures whose time is up leave the scene; one the player took over
    after the party fell stays as the new party."""
    gone, when = [], "dawn"
    for eid in changes.ids():
        record = changes[eid].get(SUMMONED)
        if not isinstance(record, dict) or type(record.get("until")) is not int:
            continue
        if changes.clock < record["until"]:
            continue
        changes.set(eid, SUMMONED, None)
        if eid in party:
            continue
        changes.set(eid, "companion", None)
        if eid not in present:
            continue  # it has already gone elsewhere
        changes.deltas.append(StateDelta("remove", SCENE_TARGET, "present", eid))
        if not sheet.is_dead(changes[eid]):
            gone.append(changes.name(eid))
            when = "sunset" if record["until"] % DAY else when
    if gone:
        verb = "is" if len(gone) == 1 else "are"
        changes.notes.append(f"{', '.join(gone)} {verb} gone with the {when}.")


def _rise(effect: Effect, pack: RulesPack, changes: Changes, body: str, dice: Dice) -> None:
    """The dead get up as a foe; one who is no hero leaves no body behind (D-368)."""
    kind, name = pack.gear.foes[effect.rises_as], changes.name(body)
    up = f"The risen {name.removeprefix('The ').removeprefix('the ')}"
    eid = free_id(changes, up)
    changes.create(eid, {"kind": "character", "name": up, RISEN_FROM: body})
    hp = max(1, sheet.roll(dice, kind.hp, f"{up} HP"))
    for key, value in fight.foe_values(kind, hp).items():
        changes.set(eid, key, value)
    if changes[body].get("companion") or changes[body].get("foe_kind"):
        changes.deltas.append(StateDelta("remove", SCENE_TARGET, "present", body))
    changes.deltas.append(StateDelta("add", SCENE_TARGET, "present", eid))
    changes.notes.append(f"{name} gets up as a foe and attacks.")


def _time(amount: int, unit: str) -> str:
    if unit == "ten minutes":
        amount, unit = (amount // 6, "hours") if amount % 6 == 0 else (amount * 10, "minutes")
    if unit == "rounds" and amount == MINUTE:
        return "1 minute"
    return f"{amount} {unit}" if amount > 1 else f"1 {unit.removesuffix('s')}"


def _until(changes: Changes, eid: str, amount: int, unit: str) -> int:
    """When a timed effect ends. Round-long ones on someone who has had this round's
    turn last through their next."""
    until = changes.clock + max(1, amount) * UNITS[unit]
    return until + 1 if UNITS[unit] == ROUND and eid in changes.acted else until


def _on_target(
    effect: Effect,
    pack: RulesPack,
    changes: Changes,
    eid: str,
    amount: int,
    dice: Dice,
    party: list[str],
) -> str:
    """Work the effect on one target. Returns the condition it gave them, if any."""
    notes, name = changes.notes, changes.name(eid)
    if effect.foe_condition and eid in changes.foes:
        effect = replace(effect, condition=effect.foe_condition)
    if effect.save and effect.effect in ("harm", "condition"):
        mod = (
            sheet.ability(changes[eid], effect.save_ability, changes.clock)
            if effect.save_ability
            else 0
        )
        dr = effect.save
        if effect.save_ability and eid in party:  # a PC's usual test penalties apply
            dr = fight.dr_for(pack, changes[eid], effect.save_ability, dr, changes.clock, [])
        (d20,) = dice.roll(1, 20, label=f"{name} resists {effect.name}")
        if d20 + mod >= dr:
            notes.append(f"{name} resists ({d20 + mod} against DR {dr}).")
            return ""
    if effect.effect == "harm":
        notes.append(f"{name} loses {amount} HP.")
        # The dice are rolled again to reform; a Spirit bonus is not part of them.
        sheet.take_damage(changes, eid, amount, dice, pack, pc=eid in party, spec=effect.roll)
    elif effect.effect == "heal":
        gained = sheet.heal(changes, eid, amount)
        notes.append(f"{name} regains {gained} HP.")
    elif effect.effect == "condition":
        if features.immune(pack.features, changes[eid], effect.condition):
            notes.append(f"{name} can't be {effect.condition}.")
            return ""
        if effect.roll is None:
            fight.give_condition(changes, eid, effect.condition, None, dice)
            notes.pop()
            return effect.condition
        timed = dict(changes[eid].get("effects") or {})
        until = _until(changes, eid, amount, effect.unit)
        timed[effect.condition] = max(until, int(timed.get(effect.condition, 0)))
        changes.set(eid, "effects", timed)
        return effect.condition
    elif effect.effect == "sway":
        got = rites.sway(effect, pack, changes, eid, dice)
        if got:
            timed = {**(changes[eid].get("effects") or {})}
            timed[got] = _until(changes, eid, amount, effect.unit)
            changes.set(eid, "effects", timed)
        return got
    elif effect.effect == "lift":
        held = effects.active(changes[eid], changes.clock)
        if effect.condition in held:
            sheet.lift_condition(changes, eid, effect.condition)
            notes.append(f"{name} is no longer {effect.condition}.")
        else:
            notes.append(f"{name} isn't {effect.condition}.")
    elif effect.effect == "temp_hp":
        before = changes[eid].get("temp_hp", 0)
        total = max(amount, before if type(before) is int else 0)
        changes.set(eid, "temp_hp", total)
        notes.append(f"{name} has {total} extra HP, lost first.")
    elif effect.effect == "boost":
        until = _until(changes, eid, amount, effect.unit)
        boosts = [{"ability": a, "amount": effect.amount, "until": until} for a in effect.abilities]
        changes.set(eid, "injuries", [*(changes[eid].get("injuries") or []), *boosts])
        named = [pack.abilities[a].name for a in effect.abilities]
        names = ", ".join(named[:-1]) + " and " + named[-1] if len(named) > 1 else named[0]
        verb = "are" if len(named) > 1 else "is"
        notes.append(
            f"{name}'s {names} {verb} {effect.amount:+d} for {_time(amount, effect.unit)}."
        )
    elif effect.effect == "revive":
        if not sheet.is_dead(changes[eid]):
            notes.append(f"{name} isn't dead.")
            return ""
        back = max(1, sheet.max_hp(changes[eid]) or 1) if effect.whole else 1
        changes.set(eid, "dead", False)
        changes.set(eid, "hp", back)
        changes.set(eid, "bleeding", None)
        if changes[eid].get("returns_at") is not None:  # a waiting relic return is spent
            changes.set(eid, "returns_at", None)
        notes.append(f"{name} comes back with {back} HP.")
    return ""


def learn(pack: RulesPack, changes: Changes, eid: str, asked: object) -> str:
    magic = _magic(pack)
    if str(changes[eid].get("class")) in magic.no_rituals:
        raise IntentError(f"{changes.name(eid)} can't use rituals")
    found = find(magic.rituals, asked)
    if found is None:
        raise IntentError(f"ritual is one of {', '.join(magic.rituals) or 'none in this game'}")
    known = list(changes[eid].get("rituals") or [])
    if found in known:
        raise IntentError(f"{changes.name(eid)} already knows {found}")
    changes.set(eid, "rituals", [*known, found])
    changes.notes.append(f"{changes.name(eid)} learns {found}.")
    return found


def learn_random(pack: RulesPack, changes: Changes, eid: str, dice: Dice) -> None:
    known = set(changes[eid].get("rituals") or ())
    unknown = [r for r in _magic(pack).rituals if r not in known]
    if not unknown:
        changes.notes.append(f"{changes.name(eid)} knows every ritual already.")
        return
    (pick,) = dice.roll(1, len(unknown), label="new ritual")
    learn(pack, changes, eid, unknown[pick - 1])


def find(table: Mapping[str, Effect], asked: object) -> str | None:
    wanted = str(asked or "").strip().casefold()
    return next((n for n in table if n.casefold() == wanted), None)


def use_relic(
    pack: RulesPack,
    changes: Changes,
    eid: str,
    params: JSON,
    dice: Dice,
    here: set[str],
    party: list[str],
    over: fight.Overrides | None = None,
) -> tuple[bool, fight.Strike]:
    """The relic's power, then a Spirit test; returns whether it passed, and the test."""
    magic = _magic(pack)
    char, who = changes[eid], changes.name(eid)
    name = find(magic.relics, params.get("relic"))
    if name is None or not sheet.carries(char, name):
        raise IntentError(f"{who} carries no such relic")
    relic = magic.relics[name]
    if relic.passive:
        raise IntentError(f"the {name} works on its own, when {who} dies")
    why = blocked(magic, pack, char)
    if why:
        raise IntentError(why)
    asleep = (char.get("relics_asleep") or {}).get(name, 0)
    if type(asleep) is int and asleep > changes.clock:
        raise IntentError(f"the {name} sleeps until dawn")
    targets = _targets(relic, eid, params, changes, here)
    changes.acted.add(eid)  # this is their turn: a round-long effect on them lasts their next
    apply(relic, pack, changes, eid, targets, dice, party)
    if relic.once:
        sheet.use_item(changes, eid, name)
        changes.notes.append(f"The {name} is spent.")
    rows: list[list[str]] = []
    strike = fight.test(pack, changes, eid, "spirit", magic.dr, dice, rows, over)
    changes.notes.append(
        f"Spirit test after the relic: d20 {strike.d20} {strike.modifier:+d} vs DR {strike.dr}."
    )
    if strike.crit:
        changes.notes.append("A natural 20: the GM decides what more comes of it.")
    if strike.hit:
        return True, strike
    if magic.stun:
        fight.give_condition(changes, eid, magic.stun, Roll(0, 1, 1), dice)  # the next round
    sleeping = {**(changes[eid].get("relics_asleep") or {}), name: _dawn(changes.clock)}
    changes.set(eid, "relics_asleep", sleeping)
    changes.notes.append(f"The {name} sleeps until dawn.")
    if strike.fumble:
        if not relic.once and sheet.carries(changes[eid], name):
            sheet.use_item(changes, eid, name)
        lost = sheet.roll(dice, magic.fumble_hp, "relic backlash")
        changes.notes.append(f"The {name} is destroyed, and {who} loses {lost} HP.")
        sheet.take_damage(changes, eid, lost, dice, pack, pc=eid in party, spec=magic.fumble_hp)
    return False, strike


def cast(
    pack: RulesPack,
    changes: Changes,
    eid: str,
    params: JSON,
    dice: Dice,
    here: set[str],
    party: list[str],
    over: fight.Overrides | None = None,
) -> tuple[bool | None, fight.Strike | None]:
    """Cast a known ritual; returns None when no casts are left today, else whether the
    Spirit test passed, and the test (None when the caster fell before it)."""
    magic = _magic(pack)
    char, who, clock = changes[eid], changes.name(eid), changes.clock
    if str(char.get("class")) in magic.no_rituals:
        raise IntentError(f"{who} can't use rituals")
    name = find(magic.rituals, params.get("ritual"))
    if name is not None and name == char.get(GIFT):
        return _gifted(magic, pack, changes, eid, name, params, dice, here, party), None
    if name is None or name not in (char.get("rituals") or ()):
        known = ", ".join(char.get("rituals") or ()) or "none yet"
        raise IntentError(f"{who} knows these rituals: {known}")
    why = blocked(magic, pack, char)
    if why:
        raise IntentError(why)
    locked = (char.get("rituals_locked") or {}).get(name, 0)
    if type(locked) is int and locked > clock:
        raise IntentError(f"{name} can't be cast again until dawn")
    time, duress, blood = (
        params.get("time", "action"),
        params.get("duress", 0),
        params.get("blood", 0),
    )
    if (
        time not in TIMES
        or type(duress) is not int
        or type(blood) is not int
        or min(duress, blood) < 0
    ):
        raise IntentError("time is action, minute or hour; duress and blood are 0 or more")
    hp = sheet.hp(char)
    if blood and (hp is None or blood >= hp):
        raise IntentError(f"{who} has {hp or 0} HP and can spill at most {max(0, (hp or 1) - 1)}")
    ritual = magic.rituals[name]
    targets = _targets(ritual, eid, params, changes, here)
    helper = _helper(magic, pack, changes, eid, params.get("helper"), name, here)
    casts = _today(magic, changes, eid, dice)
    if int(casts.get("left", 0)) <= 0:
        changes.set(eid, "casts", casts)  # a day's roll of none still stands
        changes.notes.append(f"{who} has cast all the rituals they can today.")
        return None, None
    theirs: JSON = {}
    if helper is not None:  # their day is rolled now, so a roll of none still stands
        theirs = _today(magic, changes, helper, dice)
        if theirs != changes[helper].get("casts"):
            changes.set(helper, "casts", theirs)  # a new day's roll stands, used or not
        if int(theirs.get("left", 0)) <= 0:
            changes.notes.append(f"{changes.name(helper)} has no rituals left to help with.")
            helper = None
    shift, minutes = TIMES[time]
    changes.acted.add(eid)  # this is their turn: a round-long effect on them lasts their next
    dawn = _dawn(clock + minutes)  # a failure locks the ritual until the dawn after it ends
    if blood:
        changes.notes.append(f"{who} spills {blood} HP in blood.")
        sheet.take_damage(changes, eid, blood, dice, pack, pc=eid in party)
        if not sheet.can_fight(changes[eid], clock):
            changes.set(eid, "casts", casts)
            changes.notes.append(f"{who} can't finish the ritual.")
            return False, None
    dr = magic.dr + shift + duress - blood
    rows: list[list[str]] = []
    strike = fight.test(pack, changes, eid, "spirit", dr, dice, rows, over)
    if helper is not None and not strike.hit:  # the other caster's test can carry it
        # What a leader's words or a prayer add is for the caster's own roll.
        alone = replace(over, inspired=False, helped=()) if over is not None else None
        second = fight.test(pack, changes, helper, "spirit", dr, dice, rows, alone)
        if second.hit:  # their cast is spent; a failure locks the ritual for them too
            strike = second
            changes.set(helper, "casts", {**theirs, "left": int(theirs["left"]) - 1})
        else:
            changes.set(helper, "casts", theirs)
            locked = {**(changes[helper].get("rituals_locked") or {}), name: dawn}
            changes.set(helper, "rituals_locked", locked)
    changes.tick(minutes)
    changes.notes.append(f"{name}: d20 {strike.d20} {strike.modifier:+d} vs DR {strike.dr}.")
    if strike.crit or strike.fumble:
        changes.notes.append(f"A natural {strike.d20}: the GM decides what more comes of it.")
    if strike.hit:
        changes.set(eid, "casts", {**casts, "left": int(casts["left"]) - 1})
        wind = params.get("wind")
        apply(ritual, pack, changes, eid, targets, dice, party, ritual=name, wind=wind)
        return True, strike
    changes.set(eid, "casts", casts)
    changes.set(eid, "rituals_locked", {**(char.get("rituals_locked") or {}), name: dawn})
    if ritual.rebound:
        changes.notes.append(f"It turns on {who}.")
        apply(ritual, pack, changes, eid, [eid], dice, party, ritual=name)
    else:
        mishap(magic, pack, changes, eid, dice, party, name)
    return False, strike


def _gifted(
    magic: Magic,
    pack: RulesPack,
    changes: Changes,
    eid: str,
    name: str,
    params: JSON,
    dice: Dice,
    here: set[str],
    party: list[str],
) -> bool:
    """The ritual the spirits brought at dawn: cast once, with no Spirit test and no
    daily cast spent."""
    why = blocked(magic, pack, changes[eid])
    if why:
        raise IntentError(why)
    ritual = magic.rituals[name]
    targets = _targets(ritual, eid, params, changes, here)
    changes.acted.add(eid)
    changes.set(eid, GIFT, None)
    changes.notes.append(f"{name}: the spirits cast it through {changes.name(eid)}, then leave.")
    wind = params.get("wind")
    apply(ritual, pack, changes, eid, targets, dice, party, ritual=name, wind=wind)
    return True


@dataclass(frozen=True)
class Daily:
    """How a class's daily power is counted and worded: prayers by day, spells by night."""

    key: str  # the sheet's bookkeeping field
    label: str  # the dice label after the name
    can: str  # "{who} can {can} {times} {when}."
    spent: str  # "{who} has {spent}."
    failed: str  # the note when its Spirit test fails
    when: str
    offset: int = 0  # how far the count's day starts after dawn


PRAYERS = Daily(
    "_prayed",
    "prayers today",
    "pray",
    "said all the prayers they can today",
    "The prayer goes unanswered.",
    "today",
)
SPELLS = Daily(
    "_spelled",
    "spells before sunset",
    "cast spells",
    "cast all the spells they can until the next sunset",
    "The spell fizzles.",
    "before the next sunset",
    DAY // 2,
)


def pray(
    pack: RulesPack,
    changes: Changes,
    eid: str,
    params: JSON,
    dice: Dice,
    here: set[str],
    party: list[str],
    over: fight.Overrides | None = None,
) -> tuple[bool | None, fight.Strike | None]:
    """Say a known prayer from the day's uses; returns None when none are left today,
    else whether it worked, and its Spirit test (None for a prayer with no roll)."""
    magic = _magic(pack)
    char, who = changes[eid], changes.name(eid)
    name = find(magic.prayers, params.get("prayer"))
    if name is None or name not in (char.get("prayers") or ()):
        known = ", ".join(char.get("prayers") or ()) or "none"
        raise IntentError(f"{who} knows these prayers: {known}")
    prayer = magic.prayers[name]
    if prayer.effect == "aid":
        raise IntentError(f"{name} is said after a roll")
    use = (prayer, PRAYERS, magic.prayer_uses)
    return _daily(pack, changes, eid, name, use, params, dice, here, party, over)


def _today_left(char: JSON, daily: Daily, clock: int) -> int | None:
    """The uses left of the day's, or ``None`` when they aren't rolled yet."""
    uses = char.get(daily.key)
    if not isinstance(uses, dict) or uses.get("day") != (clock - daily.offset) // DAY:
        return None
    return max(0, int(uses.get("left", 0)))


def prayers_left(char: JSON, clock: int) -> int | None:
    return _today_left(char, PRAYERS, clock)


def spend_prayer(pack: RulesPack, changes: Changes, eid: str, dice: Dice) -> bool:
    """One of the day's prayers goes; false when there is none."""
    return _spend(changes, eid, PRAYERS, _magic(pack).prayer_uses, dice)


def _spend(changes: Changes, eid: str, daily: Daily, roll: Roll, dice: Dice) -> bool:
    char, who, clock = changes[eid], changes.name(eid), changes.clock
    left = _today_left(char, daily, clock)
    if left is None:  # rolled at the first use of the day
        spirit = sheet.ability(char, "spirit", clock)
        left = max(0, sheet.roll(dice, roll, f"{who}'s {daily.label}") + spirit)
        times = "once" if left == 1 else f"{left} times"
        can = f"can {daily.can} {times}" if left else f"can't {daily.can}"
        changes.notes.append(f"{who} {can} {daily.when}.")
    day = (clock - daily.offset) // DAY
    changes.set(eid, daily.key, {"day": day, "left": max(0, left - 1)})
    return left > 0


def cast_spell(
    pack: RulesPack,
    changes: Changes,
    eid: str,
    params: JSON,
    dice: Dice,
    here: set[str],
    party: list[str],
    over: fight.Overrides | None = None,
) -> tuple[bool | None, fight.Strike | None]:
    """Cast a known spell at its rank, from the casts left before sunset; as ``pray``."""
    magic = _magic(pack)
    char, who = changes[eid], changes.name(eid)
    known = char.get(SPELL_RANKS) if isinstance(char.get(SPELL_RANKS), dict) else {}
    name = find(magic.spells, params.get("spell"))
    if name is None or type(known.get(name)) is not int:
        listed = ", ".join(f"{n} (rank {r})" for n, r in known.items()) or "none"
        raise IntentError(f"{who} knows these spells: {listed}")
    ranks = magic.spells[name]
    spell = ranks[max(1, min(known[name], len(ranks))) - 1]
    use = (spell, SPELLS, magic.spell_casts)
    return _daily(pack, changes, eid, name, use, params, dice, here, party, over)


def _daily(
    pack: RulesPack,
    changes: Changes,
    eid: str,
    name: str,
    use: tuple[Effect, Daily, Roll],
    params: JSON,
    dice: Dice,
    here: set[str],
    party: list[str],
    over: fight.Overrides | None,
) -> tuple[bool | None, fight.Strike | None]:
    effect, daily, roll = use
    char, who, clock = changes[eid], changes.name(eid), changes.clock
    targets = _targets(effect, eid, params, changes, here)
    waits = dict(char.get(LINGERS) or {})
    until = waits.get(name)
    if type(until) is int and clock < until:  # still there from an earlier try
        return _try(pack, changes, eid, name, effect, targets, dice, party, over, waits)
    if not _spend(changes, eid, daily, roll, dice):
        changes.notes.append(f"{who} has {daily.spent}.")
        return None, None
    if effect.tries:
        waits = {**waits, name: clock + effect.tries}
        return _try(pack, changes, eid, name, effect, targets, dice, party, over, waits)
    return _work(pack, changes, eid, name, effect, targets, dice, party, over, daily.failed)


LINGERS = "_lingers"
"""What was called and has not struck yet, and the clock time until which it stays."""


def _try(
    pack: RulesPack,
    changes: Changes,
    eid: str,
    name: str,
    effect: Effect,
    targets: list[str],
    dice: Dice,
    party: list[str],
    over: fight.Overrides | None,
    waits: dict[str, int],
) -> tuple[bool, fight.Strike | None]:
    """One try with something that stays until it strikes or its time is up (D-368)."""
    left = waits[name] - changes.clock
    missed = f"It misses but stays {_time(left, 'rounds')}: trying again is free."
    ok, strike = _work(pack, changes, eid, name, effect, targets, dice, party, over, missed)
    if ok or (strike is not None and strike.fumble):
        waits = {k: v for k, v in waits.items() if k != name}
    if waits != (changes[eid].get(LINGERS) or {}):
        changes.set(eid, LINGERS, waits or None)
    return ok, strike


def _work(
    pack: RulesPack,
    changes: Changes,
    eid: str,
    name: str,
    effect: Effect,
    targets: list[str],
    dice: Dice,
    party: list[str],
    over: fight.Overrides | None,
    failed: str,
) -> tuple[bool, fight.Strike | None]:
    """Take the action: the Spirit test the effect asks for, then the effect."""
    changes.acted.add(eid)  # this is their turn: a round-long effect on them lasts their next
    strike = None
    if effect.dr:
        dr = effect.dr
        if effect.dr_hurt and all(_hurt(changes[t]) for t in targets):
            dr = effect.dr_hurt
        strike = fight.test(pack, changes, eid, "spirit", dr, dice, [], over)
        changes.notes.append(f"{name}: d20 {strike.d20} {strike.modifier:+d} vs DR {strike.dr}.")
        ruled = (effect.crit or effect.whole) if strike.crit else effect.backlash or effect.rises_as
        if (strike.crit or strike.fumble) and not ruled:
            changes.notes.append(f"A natural {strike.d20}: the GM decides what more comes of it.")
        if not strike.hit:
            if strike.fumble and effect.backlash is not None:
                lost = max(0, sheet.roll(dice, effect.backlash, f"{name} backlash"))
                changes.notes.append(f"It turns on {changes.name(eid)} for {lost} damage.")
                spec = effect.backlash
                sheet.take_damage(changes, eid, lost, dice, pack, pc=eid in party, spec=spec)
            elif strike.fumble and effect.rises_as and sheet.is_dead(changes[targets[0]]):
                _rise(effect, pack, changes, targets[0], dice)
            else:
                changes.notes.append(effect.failed or failed)
                if effect.failed:
                    apply(effect, pack, changes, eid, targets, dice, party)
            return False, strike
        effect = replace(effect, whole=effect.whole and strike.crit)
        if effect.passed:
            changes.notes.append(effect.passed)
    apply(effect, pack, changes, eid, targets, dice, party)
    if strike is not None and strike.crit and effect.crit is not None and changes.foes:
        foe = changes.foes[0]
        if len(changes.foes) > 1:
            (pick,) = dice.roll(1, len(changes.foes), label=f"{name}: who")
            foe = changes.foes[pick - 1]
        lost = max(0, sheet.roll(dice, effect.crit, f"{name} strikes"))
        changes.notes.append(f"It strikes {changes.name(foe)} for {lost} damage.")
        sheet.take_damage(changes, foe, lost, dice, pack, pc=False, spec=effect.crit)
    return True, strike


def _hurt(char: JSON) -> bool:
    now, most = sheet.hp(char), sheet.max_hp(char)
    return now is not None and most is not None and now < most


POWERS_USED = "_powers"
"""When each power (or power group) was last used: the night, hour or day's number."""
FED = "_fed"
"""The last few days on which a character with hunger fed."""
DAWN = "_dawn"
"""The last dawn whose hunger and luck were settled for the character."""
SOAKED = "_soaked"
"""The last day the character was in seawater, for a feature that dries out."""
GIFT = "_gift"
"""The ritual the spirits brought at the last dawn, while it is unused."""
PERIODS = {"night": (DAY, DAY // 2), "hour": (HOUR, 0), "day": (DAY, 0)}
"""A period's length and its start: a night runs from sunset."""
PER_WORDS = {"night": "tonight", "hour": "this hour", "day": "today"}


BUTCHERED = "butchered"
"""A dead animal whose meat was taken."""


def _edible(char: JSON) -> bool:
    fresh = sheet.is_dead(char) and char.get(BUTCHERED) is not True
    return fresh and char.get("creature") == "animal" and not defeat.undead(char)


def _period(power: Effect, clock: int) -> int:
    """The number of the night, hour or day it is now, for a limited power."""
    length, start = PERIODS[power.per]
    return (clock - start) // length


def _refill(power: Effect, char: JSON) -> str | None:
    return next((d for d in power.refill if sheet.carries(char, d)), None)


def costs(pack: RulesPack, char: JSON, name: str, clock: int) -> str:
    """What using a power again now takes from their pack, or nothing."""
    power = _magic(pack).powers[name]
    used = (char.get(POWERS_USED) or {}).get(power.group or name)
    drink = _refill(power, char) if power.per and used == _period(power, clock) else None
    return f"Uses 1 {drink}" if drink else ""


def why_not(pack: RulesPack, char: JSON, name: str, clock: int) -> str:
    """Why someone can't use their power now, or nothing."""
    power = _magic(pack).powers[name]
    if power.item and not sheet.carries(char, power.item):
        return f"No {power.item} left."
    used = (char.get(POWERS_USED) or {}).get(power.group or name)
    if power.per and used == _period(power, clock) and _refill(power, char) is None:
        return f"Used {PER_WORDS[power.per]}."
    return ""


def use_power(
    pack: RulesPack,
    changes: Changes,
    eid: str,
    params: JSON,
    dice: Dice,
    here: set[str],
    party: list[str],
    over: fight.Overrides | None = None,
) -> tuple[bool | None, fight.Strike | None]:
    """Use a power one of the character's features gives; returns None when its limit
    for the night, hour or day is used up, else whether it worked, and its Spirit test."""
    magic = _magic(pack)
    char, who, clock = changes[eid], changes.name(eid), changes.clock
    own = features.powers(pack.features, char)
    name = find(magic.powers, params.get("power"))
    if name is None or name not in own:
        raise IntentError(f"{who} has these powers: {', '.join(own) or 'none'}")
    power = magic.powers[name]
    targets = _targets(power, eid, params, changes, here)
    if power.effect == "supply" and not _edible(changes[targets[0]]):
        raise IntentError(f"{changes.name(targets[0])} is no dead animal with meat left on it")
    if power.effect != "supply" and power.item and not sheet.carries(char, power.item):
        raise IntentError(f"{who} has no {power.item}")
    if power.again and own.count(name) > 1:
        power = replace(power, roll=power.again)
    if power.per:
        now, key = _period(power, clock), power.group or name
        used = dict(char.get(POWERS_USED) or {})
        if used.get(key) == now:
            drink = _refill(power, char)
            if drink is None:
                changes.notes.append(
                    f"{who} has used {power.group or name} {PER_WORDS[power.per]}."
                )
                return None, None
            sheet.use_item(changes, eid, drink)
            changes.notes.append(f"{who} drinks the {drink} first.")
        changes.set(eid, POWERS_USED, {**used, key: now})
    if power.effect != "supply" and power.item:
        sheet.use_item(changes, eid, power.item)
    if power.feeds:  # kept for a few days: a dawn may not be settled yet
        old = char.get(FED) if isinstance(char.get(FED), list) else []
        settled = char.get(DAWN) if type(char.get(DAWN)) is int else clock // DAY - 2
        fed = [d for d in old if type(d) is int and d >= settled]  # days not yet settled
        changes.set(eid, FED, sorted({*fed, clock // DAY}))
    if power.soaks:
        changes.set(eid, SOAKED, clock // DAY)
    return _work(pack, changes, eid, name, power, targets, dice, party, over, "It fails.")


def dawn(
    pack: RulesPack, changes: Changes, party: list[str], dice: Dice, harmless: bool = False
) -> None:
    """At each dawn: the hungry who did not feed the day before lose HP, luck that is
    rolled daily is rolled anew, and a ritual left unused costs HP before the spirits bring
    a new one. A character's first check notes the day and brings the first ritual. A
    ``harmless`` dawn passes over those whom one may hurt (D-341)."""
    today = changes.clock // DAY
    for eid in party:
        if eid not in changes:
            continue
        char = changes[eid]
        held = [f for f, _ in features.held(pack.features, char)]
        if harmless and any(f.hunger or f.dawn_ritual or f.dries_out for f in held):
            continue
        if sheet.is_dead(char):
            if any(f.dries_out for f in held) and type(char.get(SOAKED)) is int:
                if char[SOAKED] < today:  # days spent dead are not dry days
                    changes.set(eid, SOAKED, today)
            last = char.get(DAWN)
            if type(last) is int and any(f.hunger for f in held):
                # Days begun dead cost no hunger; the day they died, and those before it,
                # are still settled at the first dawn alive.
                died = char.get("died_at")
                first = max(last, died // DAY + 1) if type(died) is int else last
                old = char.get(FED) if isinstance(char.get(FED), list) else []
                kept = (d for d in old if type(d) is int and d >= last)
                fed = sorted({*kept, *range(first, today + 1)})
                if fed != old:
                    changes.set(eid, FED, fed)
            continue
        hunger = [f.hunger for f in held if f.hunger]
        luck = [f.daily_luck for f in held if f.daily_luck]
        unused = [f.dawn_ritual for f in held if f.dawn_ritual]
        dries = any(f.dries_out for f in held)
        brew = features.brew(pack.features, char)
        if not hunger and not luck and not unused and not dries and not brew:
            continue
        last = char.get(DAWN)
        if type(last) is int and last >= today:
            continue
        changes.set(eid, DAWN, today)
        who = changes.name(eid)
        if type(last) is int:
            for day in range(last, today):
                fed = char.get(FED) if isinstance(char.get(FED), list) else []
                if hunger and day not in fed and not sheet.is_dead(changes[eid]):
                    lost = sheet.roll(dice, hunger[0], f"{who} hunger")
                    changes.notes.append(f"{who} did not feed and loses {lost} HP.")
                    sheet.take_damage(changes, eid, lost, dice, pack, pc=True, spec=hunger[0])
            if luck and not sheet.is_dead(changes[eid]):
                rolled = sheet.roll(dice, luck[0], f"{who} luck")
                changes.set(eid, "luck", rolled)
                changes.notes.append(f"{who} has {rolled} luck today.")
            if unused and char.get(GIFT) and not sheet.is_dead(changes[eid]):
                lost = sheet.roll(dice, unused[0], f"{who} unused ritual")
                changes.notes.append(f"{who} did not cast {char[GIFT]} and loses {lost} HP.")
                sheet.take_damage(changes, eid, lost, dice, pack, pc=True, spec=unused[0])
        if brew is not None and not sheet.is_dead(changes[eid]):
            made = sheet.roll(dice, brew.servings, f"{who} {brew.item}")
            sheet.set_item(changes, eid, brew.item, made)
            changes.notes.append(f"{who} brews {made} servings of {brew.item}.")
        if dries and not sheet.is_dead(changes[eid]):
            _dry_out(changes, eid, today)
        if unused and not sheet.is_dead(changes[eid]):
            _bring_ritual(pack, changes, eid, dice)


def looked_after(pack: RulesPack, changes: Changes, eid: str) -> None:
    """Weeks passed in which the character saw to their own needs: they fed, bathed in the sea
    and cast what the spirits brought. Only the last dawn is still to come."""
    today, char = changes.clock // DAY, changes[eid]
    held = [f for f, _ in features.held(pack.features, char)]
    if type(char.get(DAWN)) is int:
        changes.set(eid, DAWN, today - 1)
    if any(f.hunger for f in held):
        changes.set(eid, FED, [today - 1, today])
    if any(f.dries_out for f in held):
        changes.set(eid, SOAKED, today)
    if char.get(GIFT):
        changes.set(eid, GIFT, None)


def dry_days(char: JSON) -> int:
    """The most whole days one who dries out may go without seawater: 1 + Toughness."""
    toughness = char.get("toughness", 0)
    return max(1, 1 + (toughness if type(toughness) is int else 0))


def last_wet(char: JSON) -> int | None:
    """The day dry days count from: the last day in seawater, or a later death (days
    spent dead don't count)."""
    soaked, died = char.get(SOAKED), char.get("died_at")
    if type(soaked) is not int:
        return None
    return max(soaked, died // DAY) if type(died) is int else soaked


def _dry_out(changes: Changes, eid: str, today: int) -> None:
    """One who must be in seawater dies after 1 + Toughness days (at least 1) without it.
    Their first check counts as a day in the sea."""
    char, who = changes[eid], changes.name(eid)
    last = last_wet(char)
    if last is None:
        changes.set(eid, SOAKED, today)
        return
    dry = today - last - 1  # whole days gone by since the day they were last in seawater
    most = dry_days(char)
    if dry >= most:
        changes.set(eid, "hp", 0)
        sheet.kill(changes, eid)
        days = "1 day" if dry == 1 else f"{dry} days"
        changes.notes.append(f"{who} has gone {days} without seawater and dies.")
    elif dry == most - 1:
        changes.notes.append(f"{who} must be in seawater before the next dawn, or die.")


def _bring_ritual(pack: RulesPack, changes: Changes, eid: str, dice: Dice) -> None:
    rituals = list(pack.magic.rituals) if pack.magic is not None else []
    if not rituals:
        return
    (pick,) = dice.roll(1, len(rituals), label=f"{changes.name(eid)} ritual from the spirits")
    changes.set(eid, GIFT, rituals[pick - 1])
    changes.notes.append(
        f"The spirits bring {changes.name(eid)} a ritual for today: {rituals[pick - 1]}. "
        "Cast it before the next dawn."
    )


def _today(magic: Magic, changes: Changes, eid: str, dice: Dice) -> JSON:
    """The caster's rituals for today, rolled at their first cast of the day (+Spirit)."""
    char, clock = changes[eid], changes.clock
    casts = dict(char.get("casts") or {})
    if casts.get("day") != clock // DAY:
        who = changes.name(eid)
        spirit = sheet.ability(char, "spirit", clock)
        left = max(0, sheet.roll(dice, magic.casts, f"{who} rituals today") + spirit)
        casts = {"day": clock // DAY, "left": left}
        changes.notes.append(f"{who} can cast {left} ritual(s) today.")
    return casts


def _helper(
    magic: Magic,
    pack: RulesPack,
    changes: Changes,
    eid: str,
    helper: object,
    ritual: str,
    here: set[str],
) -> str | None:
    """Another caster here who knows the ritual and can cast it now, or None."""
    if helper is None:
        return None
    if type(helper) is not str or helper == eid or helper not in here or helper not in changes:
        raise IntentError("the helper is another caster here")
    char, who, clock = changes[helper], changes.name(helper), changes.clock
    locked = (char.get("rituals_locked") or {}).get(ritual, 0)
    casts = char.get("casts") or {}
    spent = casts.get("day") == clock // DAY and int(casts.get("left", 0)) <= 0
    if (type(locked) is int and locked > clock) or spent:  # known now; a new day is rolled later
        raise IntentError(f"{who} can't cast {ritual} again today")
    if (
        str(char.get("class")) in magic.no_rituals
        or ritual not in (char.get("rituals") or ())
        or not sheet.can_fight(char, clock)
        or fight.skipping(pack, char, clock)
        or blocked(magic, pack, char)
    ):
        raise IntentError(f"{who} can't cast {ritual} with them")
    return helper


def mishap(
    magic: Magic,
    pack: RulesPack,
    changes: Changes,
    eid: str,
    dice: Dice,
    party: list[str],
    ritual: str,
) -> None:
    if not magic.mishaps:
        changes.notes.append("The ritual fails.")
        return
    (number,) = dice.roll(1, len(magic.mishaps), label="mystical mishap")
    before = [n for n in changes[eid].get("mishaps") or () if type(n) is int]
    changes.set(eid, "mishaps", [*before, number])
    if number in before:
        sheet.kill(changes, eid)
        changes.notes.append(f"The same mishap twice: {changes.name(eid)} melts away and is dead.")
        return
    row = magic.mishaps[number - 1]
    changes.notes.append(f"The ritual fails. Mishap {number}.")
    apply(row, pack, changes, eid, [eid], dice, party, ritual=ritual)


def return_from_death(
    pack: RulesPack, changes: Changes, party: list[str], fighting: bool = True
) -> None:
    """A dead character carrying a passive relic loses it and comes back with 1 HP the
    round after the one they died in; at once outside a fight, or when no one in the
    party is left standing to pass the time. With no party list (one hero), every dead
    carrier counts as alone."""
    magic = pack.magic
    passive = [n for n, r in magic.relics.items() if r.passive] if magic else []
    if magic is None or not passive:
        return
    party = [p for p in party if p in changes]
    for eid in party or changes.ids():
        char, who = changes[eid], changes.name(eid)
        if not isinstance(char, dict) or not sheet.is_dead(char):
            continue
        alone = not fighting or not party or all(sheet.is_dead(changes[p]) for p in party)
        if type(char.get("returns_at")) is not int:
            name = next((n for n in passive if sheet.carries(char, n)), None)
            if name is None or blocked(magic, pack, char):
                continue
            died = char.get("died_at")
            due = (died if type(died) is int else changes.clock) + ROUND
            sheet.use_item(changes, eid, name)
            changes.set(eid, "returns_at", due)
            soon = alone or changes.clock >= due
            later = "" if soon else f" {who} will come back next round."
            changes.notes.append(f"The {name} is spent.{later}")
        if not alone and changes.clock < changes[eid]["returns_at"]:
            continue
        changes.set(eid, "dead", False)
        changes.set(eid, "hp", 1)
        changes.set(eid, "bleeding", None)
        changes.set(eid, "returns_at", None)
        changes.notes.append(f"{who} comes back with 1 HP.")


def will_return(pack: RulesPack, char: JSON) -> bool:
    """A dead character whose passive relic will bring them back."""
    if type(char.get("returns_at")) is int:
        return True
    magic = pack.magic
    if magic is None or blocked(magic, pack, char):
        return False
    return any(r.passive and sheet.carries(char, n) for n, r in magic.relics.items())
