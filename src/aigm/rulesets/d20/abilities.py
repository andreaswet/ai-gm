"""Heroic and kin abilities (D-093).

The rules pack names each ability and picks one of the effects below; code knows only the
effects. A character's sheet keeps the names in ``abilities``. Using one costs WP from the
user's own pool, and code refuses a use that doesn't fit or that the user can't pay for.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from aigm.ruleset import JSON, IntentError, StateDelta

PASSIVE = ("max_hp", "max_wp", "school")
"""Applied once, when the ability is added to a sheet."""
ON_TEST = ("boon", "no_roll", "swap_skill", "boon_condition")
"""Named on a test the ability changes."""
OWN_ACTION = ("gm", "mark_prey")
"""Used on their own, with the ``ability`` action or the Use button."""
ON_ATTACK = ("extra_damage", "unarmed_dice", "attack_boon", "sneak")
WHEN = ("monster", "sneak", "still_two_handed", "grudge", "prey")
"""When an attack ability fits: against a monster, on a sneak attack, with a two-handed
weapon when the user hasn't moved this round, against someone who has hurt the user, or
against the user's marked prey."""
PREY_DAYS = 1
AT_DEFENCE = ("free_parry", "free_dodge", "defence_boon", "parry_ranged", "redirect", "guard")
AT_ROUND = ("keep_card", "two_cards")
FIGHT_ACTION = ("rally_cry", "inspire", "frenzy", "cleave", "twin_shot", "dual_wield")
FIGHT_ACTION += ("throw_melee",)
ELSEWHERE = ("rest_heal", "fear_immune", "fall", "water", "craft", "smash_object", "two_spells")
EFFECTS = (
    *PASSIVE,
    *ON_TEST,
    *OWN_ACTION,
    *ON_ATTACK,
    *AT_DEFENCE,
    *AT_ROUND,
    *FIGHT_ACTION,
    *ELSEWHERE,
)
NEEDS = {
    "school": "magic",
    "two_spells": "magic",
    "fall": "rules for falling",
    "water": "rules for water",
    "craft": "crafting with prices",
    "smash_object": "objects with armor",
}
"""Effects that wait on a rule the game doesn't have yet: what each needs."""
COMING = AT_DEFENCE + AT_ROUND + FIGHT_ACTION + ("rest_heal", "fear_immune")
"""Effects the next ability issues build (#352 to #355); greyed until then."""


@dataclass(frozen=True)
class Ability:
    name: str
    effect: str
    text: str = ""
    wp: int = 0
    """WP per use; 0 for none."""
    requires: tuple[str, ...] = ()
    """Skills, any one of which must be at ``level`` to learn it later."""
    level: int = 0
    kin: bool = False
    """A kin's innate ability: no requirement, and nobody else can learn it."""
    amount: int = 0
    """How much a passive effect adds."""
    dice: tuple[int, int] | None = None
    skills: tuple[str, ...] = ()
    """The skills a roll effect works on; empty for any."""
    except_attribute: str | None = None
    """A roll effect doesn't work on this attribute's skills."""
    condition: str | None = None
    """The condition a ``boon_condition`` gives the user."""
    roll: str | None = None
    """The skill a ``gm`` effect rolls, if any; the GM answers only on a success."""
    free: bool = False
    """Not an action in a fight."""
    when: str | None = None
    """When an attack ability fits, one of :data:`WHEN`."""


def parse(table: object, skills: dict[str, str], conditions: dict[str, str]) -> dict[str, Ability]:
    """The pack's optional ``[abilities]`` table."""
    if table is None:
        return {}
    if not isinstance(table, dict):
        raise ValueError("abilities must be a table")
    out: dict[str, Ability] = {}
    attributes = set(conditions.values())
    for name, row in table.items():
        where = f"abilities.{name}"
        if not isinstance(row, dict):
            raise ValueError(f"{where} must be a table")
        effect = row.get("effect")
        if effect not in EFFECTS:
            raise ValueError(f"{where}: effect must be one of {', '.join(EFFECTS)}")
        numbers: dict[str, int] = {}
        for key in ("wp", "level", "amount"):
            value = row.get(key, 0)
            if type(value) is not int or value < 0:
                raise ValueError(f"{where}: {key} must be a whole number, 0 or more")
            numbers[key] = value
        listed: dict[str, tuple[str, ...]] = {}
        for key in ("requires", "skills"):
            value = row.get(key, [])
            if not isinstance(value, list) or any(s not in skills for s in value):
                raise ValueError(f"{where}: {key} must list skills from the pack")
            listed[key] = tuple(value)
        dice = row.get("dice")
        if dice is not None:
            if (
                not isinstance(dice, list)
                or len(dice) != 2
                or any(type(d) is not int or d < 1 for d in dice)
            ):
                raise ValueError(f"{where}: dice must be [count, sides]")
            dice = (dice[0], dice[1])
        condition = row.get("condition")
        if condition is not None and condition not in conditions:
            raise ValueError(f"{where}: unknown condition {condition!r}")
        if effect == "boon_condition" and condition is None:
            raise ValueError(f"{where}: boon_condition needs a condition")
        roll = row.get("roll")
        if roll is not None and roll not in skills and roll not in attributes:
            raise ValueError(f"{where}: roll must be a skill or attribute")
        when = row.get("when")
        if when is not None and when not in WHEN:
            raise ValueError(f"{where}: when must be one of {', '.join(WHEN)}")
        if effect in ("extra_damage", "unarmed_dice") and dice is None:
            raise ValueError(f"{where}: {effect} needs dice")
        if effect in ("extra_damage", "attack_boon") and when is None:
            raise ValueError(f"{where}: {effect} needs when")
        except_attribute = row.get("except_attribute")
        if except_attribute is not None and except_attribute not in attributes:
            raise ValueError(f"{where}: unknown attribute {except_attribute!r}")
        out[str(name)] = Ability(
            str(name),
            effect,
            str(row.get("text", "")),
            numbers["wp"],
            listed["requires"],
            numbers["level"],
            _flag(row, "kin", where),
            numbers["amount"],
            dice,
            listed["skills"],
            except_attribute,
            condition,
            roll,
            _flag(row, "free", where),
            when,
        )
    return out


def _flag(row: dict[str, Any], key: str, where: str) -> bool:
    value = row.get(key, False)
    if not isinstance(value, bool):
        raise ValueError(f"{where}: {key} must be true or false")
    return value


def held(table: dict[str, Ability], char: JSON) -> list[Ability]:
    """The pack abilities on a sheet, in sheet order. Names the pack lacks are skipped."""
    names = char.get("abilities")
    if not isinstance(names, list):
        return []
    return [table[n] for n in dict.fromkeys(names) if isinstance(n, str) and n in table]


def grant(table: dict[str, Ability], sheet: JSON, names: list[str]) -> JSON:
    """``sheet`` with ``names`` added to its abilities and their passive effects applied."""
    out = dict(sheet)
    have = list(out.get("abilities") or [])
    for name in names:
        ability = table.get(name)
        repeatable = ability is not None and ability.effect in ("max_hp", "max_wp")
        if name in have and not repeatable:
            continue
        have.append(name)
        if ability is not None and ability.effect in ("max_hp", "max_wp") and ability.amount:
            pool = ability.effect.removeprefix("max_")
            out[ability.effect] = out.get(ability.effect, 0) + ability.amount
            out[pool] = out.get(pool, 0) + ability.amount
    out["abilities"] = have
    return out


def not_built(ability: Ability) -> str:
    """Why an ability can't be used yet, or ``""``."""
    if ability.effect in NEEDS:
        return f"{ability.name} needs {NEEDS[ability.effect]}, which the game doesn't have yet."
    if ability.effect in COMING:
        return f"{ability.name} isn't built yet."
    return ""


def wp_short(char: JSON, cost: int, name: str) -> str:
    wp = char.get("wp", 0)
    if cost and (type(wp) is not int or wp < cost):
        return f"{name} needs {cost} WP; {char.get('name', 'the character')} has {wp}."
    return ""


def pick(table: dict[str, Ability], char: JSON, names: object, who: str) -> list[Ability]:
    """The abilities an action names, checked against the sheet."""
    if names is None:
        return []
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise IntentError("abilities must be a list of ability names")
    mine = {a.name: a for a in held(table, char)}
    out: list[Ability] = []
    for name in dict.fromkeys(names):
        if name not in mine:
            raise IntentError(f"{who} doesn't have the ability {name!r}")
        out.append(mine[name])
    return out


@dataclass
class TestUse:
    """What the abilities named on a test change."""

    used: list[Ability]
    boons: list[str]
    no_roll: Ability | None = None
    instead_of: str | None = None
    condition: str | None = None
    cost: int = 0


def on_test(
    table: dict[str, Ability],
    char: JSON,
    params: JSON,
    skill: str,
    attribute: str,
    who: str,
    *,
    opposed: bool,
) -> TestUse:
    """Check the abilities a test names and what they do to it."""
    used = pick(table, char, params.get("abilities"), who)
    out = TestUse(used, [])
    for ability in used:
        if ability.effect not in ON_TEST:
            raise IntentError(f"{ability.name} doesn't change a roll like this")
        if ability.skills and skill not in ability.skills:
            raise IntentError(f"{ability.name} works only on {', '.join(ability.skills)}")
        if ability.except_attribute == attribute:
            raise IntentError(f"{ability.name} doesn't work on {attribute} rolls")
        out.cost += ability.wp
        if ability.effect in ("boon", "boon_condition"):
            out.boons.append(ability.name)
            if ability.condition and ability.condition not in char.get("conditions", []):
                out.condition = ability.condition
        elif ability.effect == "no_roll":
            if opposed:
                raise IntentError(f"{ability.name} can't replace an opposed roll")
            out.no_roll = ability
        else:  # swap_skill: the GM judged that this skill fits instead
            instead = params.get("instead_of")
            if not isinstance(instead, str) or not instead or instead == skill:
                raise IntentError(f"{ability.name} needs the skill it replaces (instead_of)")
            out.instead_of = instead
    if short := wp_short(char, out.cost, " and ".join(a.name for a in used)):
        raise IntentError(short)
    return out


def pay(actor: str, char: JSON, cost: int) -> list[StateDelta]:
    return [StateDelta("set", actor, "wp", char["wp"] - cost)] if cost else []


def record(used: list[Ability]) -> list[JSON]:
    """What the narrator and the roll card are told about the abilities used."""
    return [{"name": a.name, "text": a.text, "wp": a.wp} for a in used]


def brief_lines(who: str, rows: list[JSON]) -> list[str]:
    return [
        f"{who} uses {row['name']}"
        + (f": {row['text'].rstrip('.')}" if row.get("text") else "")
        + "."
        for row in rows
    ]


@dataclass(frozen=True)
class Strike:
    """What an attack ability checks about the attack it is named on."""

    foe_id: str
    foe: JSON
    skill: str
    two_handed: bool
    subtle: bool
    unarmed: bool
    ranged: bool
    moved: bool
    ally_near: bool
    clock: int
    day: int


def attack_reason(ability: Ability, char: JSON, strike: Strike, sneaking: bool = False) -> str:
    """Why ``ability`` doesn't fit this attack, or ``""``."""
    name, effect, when = ability.name, ability.effect, ability.when
    if effect == "boon":
        if ability.skills and strike.skill not in ability.skills:
            return f"{name} works only on {', '.join(ability.skills)}."
        return ""
    if effect not in ON_ATTACK:
        return f"{name} doesn't go with an attack."
    if effect == "unarmed_dice" and not strike.unarmed:
        return f"{name} works only on an unarmed attack."
    if effect == "sneak":
        if strike.ranged:
            return f"{name} works only in melee."
        if not strike.subtle:
            return f"{name} needs a subtle weapon."
        if not strike.ally_near:
            return f"{name} needs someone of the party next to the foe."
    if ability.skills and strike.skill not in ability.skills:
        return f"{name} works only with {', '.join(ability.skills)}."
    if when == "monster" and strike.foe.get("creature") != "monster":
        return f"{name} works only against a monster."
    if when == "sneak" and not sneaking:
        return f"{name} works only on a sneak attack."
    if when == "still_two_handed":
        if strike.ranged or not strike.two_handed:
            return f"{name} needs a two-handed melee weapon."
        if strike.moved:
            return f"{name} works only if you haven't moved this round."
    if when == "grudge" and strike.foe_id not in char.get("hurt_by", []):
        return f"{name} works only against someone who has hurt you."
    if when == "prey":
        prey = char.get("prey")
        if not isinstance(prey, dict) or prey.get("id") != strike.foe_id:
            return f"{name} works only against your marked prey."
        if strike.clock - prey.get("at", 0) > PREY_DAYS * strike.day:
            return f"{name}: the prey's scent is more than a day old."
    return ""


@dataclass
class AttackUse:
    """What the abilities named on an attack do."""

    used: list[Ability]
    boons: list[str]
    extra: list[Ability]
    """Extra damage, paid only on a hit."""
    unarmed: Ability | None = None
    sneak: Ability | None = None
    now: int = 0
    on_hit: int = 0


def on_attack(
    table: dict[str, Ability], char: JSON, names: object, strike: Strike, who: str, maneuver: bool
) -> AttackUse:
    used = pick(table, char, names, who)
    sneaking = any(a.effect == "sneak" for a in used)
    out = AttackUse(used, [], [])
    for ability in used:
        if maneuver and ability.effect != "boon":
            raise IntentError(f"{ability.name} doesn't go with that special attack")
        if not maneuver and ability.effect == "boon":
            raise IntentError(f"{ability.name} doesn't go with an attack")
        if reason := attack_reason(ability, char, strike, sneaking):
            raise IntentError(reason.rstrip("."))
        if ability.effect in ("extra_damage", "unarmed_dice"):
            out.on_hit += ability.wp
            if ability.effect == "unarmed_dice":
                out.unarmed = ability
            else:
                out.extra.append(ability)
            continue
        out.now += ability.wp
        out.boons.append("sneak attack" if ability.effect == "sneak" else ability.name)
        if ability.effect == "sneak":
            out.sneak = ability
    if short := wp_short(char, out.now + out.on_hit, " and ".join(a.name for a in used)):
        raise IntentError(short)
    return out


def keeps_grudges(table: dict[str, Ability], char: JSON) -> bool:
    """Whether code must remember who hurt this character: only for a grudge ability."""
    return any(a.when == "grudge" for a in held(table, char))
