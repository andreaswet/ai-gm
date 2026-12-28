"""Heroic and kin abilities (D-093).

The rules pack names each ability and picks one of the effects below; code knows only the
effects. A character's sheet keeps the names in ``abilities``. Using one costs WP from the
user's own pool, and code refuses a use that doesn't fit or that the user can't pay for.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from aigm.ruleset import JSON, IntentError, StateDelta
from aigm.rulesets.d20.crafts import Craft, read_craft
from aigm.rulesets.d20.fight import CARDS
from aigm.rulesets.d20.finds import in_use

PASSIVE = ("max_hp", "max_wp", "school")
"""Applied once, when the ability is added to a sheet."""
REPEATABLE = ("max_hp", "max_wp", "school")
"""Abilities a sheet may hold more than once: each ``school`` copy is one more school."""
ON_TEST = ("boon", "no_roll", "swap_skill", "boon_condition", "armor_ease")
"""Named on a test the ability changes."""
OWN_ACTION = (
    "gm",
    "mark_prey",
    "keep_card",
    "two_cards",
    "rally_cry",
    "inspire",
    "frenzy",
    "water_safe",
    "far_shot",
    "animal_companion",
    "disguise",
    "order",
    "spur",
    "warden",
)
"""Used on their own, with the ``ability`` action or the Use button. ``far_shot`` used on its
own is told by the GM (seeing far); named on a shot it removes the range bane."""
ON_ATTACK = (
    "extra_damage",
    "unarmed_dice",
    "attack_boon",
    "sneak",
    "far_shot",
    "extra_die",
    "no_defence",
    "feint",
    "bleed",
    "daze",
    "master",
    "free_unarmed",
    "hook_topple",
    "fence_step",
)
ON_HIT = ("extra_damage", "unarmed_dice", "extra_die", "bleed", "daze", "fence_step")
"""Attack effects paid only on a hit (D-140): more damage dice, the weapon's own die once
more, a bleeding wound for ``dice`` rounds, a bane on the target's next roll."""
WHEN = (
    "monster",
    "sneak",
    "still_two_handed",
    "grudge",
    "prey",
    "dodge",
    "shield",
    "alone",
    "ranged",
    "melee",
    "ally_near",
    "aimed",
    "armored",
)
"""When an attack ability fits: against a monster, on a sneak attack, with a two-handed
weapon when the user hasn't moved this round, against someone who has hurt the user, or
against the user's marked prey. ``alone``: an ``extra_card`` or ``free_push`` that works
only while no other player character or companion is with the user (the solo rules).
For ``defence_boon``: on a dodge, or on a parry with a
shield (which may then parry a monster's attack, but not an area attack). ``ranged`` and
``melee``: a shot or a blow; ``ally_near``: a blow at a foe next to another of the party;
``aimed``: a shot at the target the user took aim at; ``armored``: a ``defence_boon`` on any
parry while the user's worn armor is at least ``amount``, and a ``free_unarmed`` blow the
same (D-140)."""
PREY_DAYS = 1
DAZED = "dazed"
"""Sheet key: a bane on the character's next roll, from a ``daze`` ability (D-140)."""
WARDING = "warding"
"""Sheet key: the ``warden`` ability readied: the next foe to step into reach is struck; WP
is paid then (D-140)."""
ORDERED = "ordered"
"""Sheet key: a boon on the character's next attack, from an ``order`` ability (D-140)."""
AT_DEFENCE = (
    "free_parry",
    "free_dodge",
    "defence_boon",
    "parry_ranged",
    "redirect",
    "guard",
    "riposte",
    "shield_bash",
)
STRIKE_BACK = ("riposte", "shield_bash")
"""After a parry that holds, an attack back as an extra action: ``riposte`` with the parrying
weapon (of ``skills``, if listed), ``shield_bash`` with the shield, which can't be stopped
(D-140)."""
AT_ROUND = ("keep_card", "two_cards")
VARIANTS = ("cleave", "twin_shot", "dual_wield", "throw_melee", "quick_shot", "multi_throw", "ram")
"""Attacks an ability changes: one roll on two foes, two arrows, a second weapon, a throw."""
FIGHT_ACTION = ("rally_cry", "inspire", "frenzy", *VARIANTS)
ELSEWHERE = (
    "rest_heal",
    "fear_immune",
    "fall",
    "water",
    "craft",
    "smash_object",
    "two_spells",
    "camp",
    "cook",
    "extra_card",
    "free_push",
)
"""``camp``: making camp in the wild needs no roll (named on a shift rest when it costs WP);
``cook``: cooking needs no roll (named on the cooking). ``extra_card``: a second initiative
card, and turn, each round. ``free_push``: a push without a condition, paying the WP."""
FREE = ("water_safe", "order", "spur", "warden")
"""Own-action effects that never take the action in a fight."""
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
NEEDS: dict[str, str] = {}
"""Effects that wait on a rule the game doesn't have yet: what each needs."""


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
    after: str | None = None
    """The condition a ``frenzy`` leaves when it ends."""
    wp_dice: tuple[int, int] | None = None
    """Extra WP a ``rest_heal`` gives on a stretch rest; ``dice`` is its extra HP and
    ``amount`` the extra conditions it clears."""
    own_only: bool = False
    """A ``camp`` ability that helps the user only: a tent they carry shelters nobody else."""
    reach: int = 0
    """Meters an ``inspire`` reaches foes; 0 for every foe in the fight."""
    craft: Craft | None = None
    """What a ``craft`` ability makes, sharpens, smashes or tans (D-110)."""
    ignore_armor: bool = False
    """``extra_damage`` that armor doesn't stop (D-140)."""
    group: str = ""
    """What kind of ability it is, such as attack or defence, to sort the creator's list."""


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
        for key in ("wp", "level", "amount", "reach"):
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
        dice, wp_dice = (_dice(row.get(key), where, key) for key in ("dice", "wp_dice"))
        condition = row.get("condition")
        if condition is not None and condition not in conditions:
            raise ValueError(f"{where}: unknown condition {condition!r}")
        if effect == "boon_condition" and condition is None:
            raise ValueError(f"{where}: boon_condition needs a condition")
        roll = row.get("roll")
        if roll is not None and roll not in skills and roll not in attributes:
            raise ValueError(f"{where}: roll must be a skill or attribute")
        after = row.get("after")
        if after is not None and after not in conditions:
            raise ValueError(f"{where}: unknown condition {after!r}")
        when = row.get("when")
        if when is not None and when not in WHEN:
            raise ValueError(f"{where}: when must be one of {', '.join(WHEN)}")
        if effect in ("extra_damage", "unarmed_dice", "bleed") and dice is None:
            raise ValueError(f"{where}: {effect} needs dice")
        craft = read_craft(row.get("craft"), where)
        if effect == "craft" and craft is None:
            raise ValueError(f"{where}: craft needs a craft table")
        if effect == "rest_heal" and dice is None and wp_dice is None and not numbers["amount"]:
            raise ValueError(f"{where}: rest_heal needs dice, wp_dice or amount")
        if effect in ("extra_damage", "attack_boon", "defence_boon") and when is None:
            raise ValueError(f"{where}: {effect} needs when")
        group = row.get("group", "")
        if not isinstance(group, str):
            raise ValueError(f"{where}: group must be text")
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
            after,
            wp_dice,
            _flag(row, "own_only", where),
            numbers["reach"],
            craft,
            _flag(row, "ignore_armor", where),
            group,
        )
    return out


def _dice(value: object, where: str, key: str) -> tuple[int, int] | None:
    if value is None:
        return None
    if (
        not isinstance(value, list)
        or len(value) != 2
        or any(type(d) is not int or d < 1 for d in value)
    ):
        raise ValueError(f"{where}: {key} must be [count, sides]")
    return (value[0], value[1])


def _flag(row: dict[str, Any], key: str, where: str) -> bool:
    value = row.get(key, False)
    if not isinstance(value, bool):
        raise ValueError(f"{where}: {key} must be true or false")
    return value


def held(table: dict[str, Ability], char: JSON) -> list[Ability]:
    """The pack abilities on a sheet, in sheet order, then any a special find in a slot
    grants. Names the pack lacks are skipped."""
    names = char.get("abilities")
    own = list(names) if isinstance(names, list) else []
    lent = [  # granted by a legendary item while wielded or worn (D-140)
        e.get("ability")
        for row in in_use(char).values()
        for e in row.get("powers") or []
        if isinstance(e, dict) and e.get("effect") == "ability"
    ]
    return [table[n] for n in dict.fromkeys(own + lent) if isinstance(n, str) and n in table]


def grant(table: dict[str, Ability], sheet: JSON, names: list[str]) -> JSON:
    """``sheet`` with ``names`` added to its abilities and their passive effects applied."""
    out = dict(sheet)
    have = list(out.get("abilities") or [])
    for name in names:
        ability = table.get(name)
        repeatable = ability is not None and ability.effect in REPEATABLE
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
    return ""


def rest_uses(table: dict[str, Ability], char: JSON, named: list[str], npc: bool) -> list[Ability]:
    """The ``rest_heal`` abilities a stretch rest uses: free ones always, paid ones when named
    (an NPC uses them on its own while its WP lasts). Refuses a named one it can't pay for."""
    have = [a for a in held(table, char) if a.effect == "rest_heal"]
    for name in named:
        if name not in {a.name for a in have}:
            raise IntentError(f"{char.get('name', 'the character')} has no rest ability {name}")
    uses, wp = [], char.get("wp", 0)
    for ability in have:
        if ability.wp and ability.name not in named and not npc:
            continue
        if ability.wp and (type(wp) is not int or wp < ability.wp):
            if ability.name in named:
                raise IntentError(wp_short(char, ability.wp, ability.name))
            continue
        wp -= ability.wp
        uses.append(ability)
    return uses


def camp_use(table: dict[str, Ability], char: JSON, named: list[str], npc: bool) -> Ability | None:
    """The ``camp`` ability a shift rest in the wild uses: a free one always, a paid one when
    named (an NPC uses it on its own while its WP lasts). Refuses one it can't pay for."""
    have = [a for a in held(table, char) if a.effect == "camp"]
    for ability in sorted(have, key=lambda a: a.wp):
        if ability.wp and ability.name not in named and not npc:
            continue
        if short := wp_short(char, ability.wp, ability.name):
            if ability.name in named:
                raise IntentError(short)
            continue
        return ability
    return None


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
    armor_ease: bool = False
    """Worn armor gives no bane on this roll (D-140)."""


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
        elif ability.effect == "armor_ease":
            out.armor_ease = True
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
    beyond: bool = False
    """A shot at a target past the weapon's range, which has a bane."""
    aimed: bool = False
    """A shot at the target the attacker took aim at (D-140)."""
    armor: int = 0
    """The attacker's worn armor rating (D-140)."""


def attack_reason(ability: Ability, char: JSON, strike: Strike, sneaking: bool = False) -> str:
    """Why ``ability`` doesn't fit this attack, or ``""``."""
    name, effect, when = ability.name, ability.effect, ability.when
    if effect == "boon":
        if ability.skills and strike.skill not in ability.skills:
            return f"{name} works only on {', '.join(ability.skills)}."
        return ""
    if effect not in ON_ATTACK:
        return f"{name} doesn't go with an attack."
    if effect == "far_shot" and not (strike.ranged and strike.beyond):
        return f"{name} is for a shot at a target beyond the weapon's range."
    if effect in ("unarmed_dice", "daze", "free_unarmed") and not strike.unarmed:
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
    if when == "ranged" and not strike.ranged:
        return f"{name} works only on a shot or a throw."
    if when in ("melee", "ally_near") and strike.ranged:
        return f"{name} works only in melee."
    if when == "ally_near" and not strike.ally_near:
        return f"{name} needs someone of the party next to the foe."
    if when == "armored" and strike.armor < ability.amount:
        return f"{name} needs worn armor of at least {ability.amount}."
    if when == "aimed" and not strike.aimed:
        return f"{name} works only on a shot at the target you took aim at."
    if effect == "daze" and strike.foe.get("creature") == "monster":
        return f"{name} doesn't work on a monster."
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
    far: Ability | None = None
    """Shoots past the weapon's range without the bane."""
    now: int = 0
    on_hit: int = 0
    on_hit_effects: list[Ability] | None = None
    """``extra_die``, ``bleed`` and ``daze`` abilities, done and paid on a hit (D-140)."""
    no_defence: bool = False
    feint: Ability | None = None
    """A bane on the target's parry or dodge, paid only if it defends (D-140)."""
    master: Ability | None = None
    free: Ability | None = None
    """An unarmed blow that doesn't use the action, with a bane (D-140)."""
    hook: Ability | None = None
    """A free try to topple the target after a blow that lands or is stopped (D-140)."""


def on_attack(
    table: dict[str, Ability], char: JSON, names: object, strike: Strike, who: str, maneuver: bool
) -> AttackUse:
    used = [a for a in pick(table, char, names, who) if a.effect not in VARIANTS]
    sneaking = any(a.effect == "sneak" for a in used)
    out = AttackUse(used, [], [])
    for ability in used:
        if maneuver and ability.effect != "boon":
            raise IntentError(f"{ability.name} doesn't go with that special attack")
        if not maneuver and ability.effect == "boon":
            raise IntentError(f"{ability.name} doesn't go with an attack")
        if reason := attack_reason(ability, char, strike, sneaking):
            raise IntentError(reason.rstrip("."))
        if ability.effect in ON_HIT:
            out.on_hit += ability.wp
            if ability.effect == "unarmed_dice":
                out.unarmed = ability
            elif ability.effect == "extra_damage":
                out.extra.append(ability)
            else:
                out.on_hit_effects = [*(out.on_hit_effects or []), ability]
            continue
        if ability.effect == "feint":
            out.feint = ability
            continue
        out.now += ability.wp
        if ability.effect == "far_shot":
            out.far = ability
            continue
        if ability.effect == "free_unarmed":
            out.free = ability
            continue
        if ability.effect == "hook_topple":
            out.hook = ability
            continue
        if ability.effect in ("no_defence", "master"):
            out.no_defence = out.no_defence or ability.effect == "no_defence"
            out.master = ability if ability.effect == "master" else out.master
            continue
        out.boons.append("sneak attack" if ability.effect == "sneak" else ability.name)
        if ability.effect == "sneak":
            out.sneak = ability
    feint = out.feint.wp if out.feint else 0
    if short := wp_short(char, out.now + out.on_hit + feint, " and ".join(a.name for a in used)):
        raise IntentError(short)
    return out


def keeps_grudges(table: dict[str, Ability], char: JSON) -> bool:
    """Whether code must remember who hurt this character: only for a grudge ability."""
    return any(a.when == "grudge" for a in held(table, char))


def defence_combos(
    table: dict[str, Ability], char: JSON, how: str, shot: bool, armor: int = 0
) -> list[list[Ability]]:
    """The ability combinations that fit a parry or dodge: at most one free one, a boon,
    and for a parry against a shot the ranged parry; each combination the user can pay."""
    mine = held(table, char)
    kind = "dodge" if how == "dodge" else "shield"
    pool = [a for a in mine if a.effect == f"free_{how}"][:1]
    pool += [a for a in mine if a.effect == "defence_boon" and a.when == kind][:1]
    if how == "parry":
        pool += [
            a
            for a in mine
            if a.effect == "defence_boon" and a.when == "armored" and armor >= a.amount
        ][:1]
    if how == "parry" and shot:
        pool += [a for a in mine if a.effect == "parry_ranged"][:1]
    if how == "parry" and not shot:
        pool += [a for a in mine if a.effect == "riposte"][:1]
        pool += [a for a in mine if a.effect == "shield_bash" and char.get("shield")][:1]
    combos = [[a for i, a in enumerate(pool) if mask >> i & 1] for mask in range(1, 2 ** len(pool))]
    return [c for c in combos if not wp_short(char, sum(a.wp for a in c), "")]


def split_defence(choice: str) -> tuple[str, list[str]]:
    """``parry+A+B`` is a parry with abilities A and B; ``swap:A`` passes the blow on."""
    if choice.startswith("swap:"):
        return "swap", [choice.removeprefix("swap:")]
    how, *names = choice.split("+")
    return how, names


def is_defence(choice: object) -> bool:
    return isinstance(choice, str) and (choice.startswith(("parry+", "dodge+", "swap:", "spell:")))


def round_start(
    table: dict[str, Ability], last: JSON, fight: JSON, chars: dict[str, JSON], dice: Any
) -> tuple[JSON, dict[str, JSON], list[str]]:
    """Apply the round-start abilities party members readied (D-093): keep last round's card,
    or draw a second card and keep the lower. Returns the fight, the sheet changes (``wp``
    and ``ready``) and log lines."""
    cards = dict(fight["cards"])
    changed: dict[str, JSON] = {}
    log: list[str] = []
    for eid in fight["pcs"]:
        char = chars.get(eid) or {}
        ready = [table[n] for n in char.get("ready", []) if n in table]
        if not ready:
            continue
        wp = char.get("wp", 0) if type(char.get("wp")) is int else 0
        changed[eid] = {"ready": []}
        name = char.get("name") or eid
        for ability in ready:
            if eid not in cards or ability.wp > wp:
                continue
            if ability.effect == "keep_card" and last["cards"].get(eid) is not None:
                old, new = last["cards"][eid], cards[eid]
                holder = next((e for e, n in cards.items() if n == old and e != eid), None)
                if holder is not None:
                    cards = {e: (new if n == old else n) for e, n in cards.items()}
                cards[eid] = old
            elif ability.effect == "two_cards":
                taken = {*cards.values(), *(n for m in fight.get("more", {}).values() for n in m)}
                deck = [n for n in range(1, CARDS + 1) if n not in taken]
                if not deck:
                    continue
                (pick,) = dice.roll(1, len(deck), label=f"{name} {ability.name}")
                cards[eid] = min(cards[eid], deck[pick - 1])
            else:
                continue
            wp -= ability.wp
            changed[eid]["wp"] = wp
            log.append(f"{name} uses {ability.name}: card {cards[eid]}")
    return {**fight, "cards": cards}, changed, log


def is_free(table: dict[str, Ability], params: JSON) -> bool:
    """Whether an ``ability`` action is free in a fight: readied for the next round, or
    marked free in the pack."""
    ability = table.get(params.get("name")) if isinstance(params.get("name"), str) else None
    return ability is not None and (ability.free or ability.effect in (*AT_ROUND, *FREE))
