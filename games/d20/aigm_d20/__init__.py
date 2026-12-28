"""d20 — a general roll-under ruleset (D-024, D-033 step 2).

A roll is one d20 against a skill, or an attribute when no skill fits: equal to
or under succeeds. A natural 1 always succeeds and a natural 20 always fails;
both are special results. Each boon or bane adds a d20: keep the lowest for a
boon, the highest for a bane. Boons and banes cancel one for one, and each one
carries a reason. Every condition gives a bane on its attribute and that
attribute's skills.

The intent model, as the GM, picks the skill, any boons and banes with a reason
each, one helper and an opponent (D-035, D-037). Code adds the rule-given ones
(conditions, help), nets them and rolls. In an opposed roll both sides roll:
the active side wins when it succeeds and the opponent fails, or both succeed
and its number is equal or lower. In an open roll (no active side) both
re-roll while both fail or both succeed with the same number. An NPC without a
skill or its attribute on its sheet uses the pack's ``npc_skill``; an attribute it
lacks comes from the pack's ``[npc]`` rule when there is one (D-052). A monster can't
be persuaded unless its sheet says so. A passive roll (the GM calls for it) can't be
pushed or helped; a group attempt fails for all if any one of them fails (D-052).

Pushing (D-035, D-038): after the player's own failed roll that isn't a
natural 20, the player may push once. They take a condition they don't have,
with a reason the AI as GM may reject, and re-roll with the same boons and
banes; the new result stands. In an opposed roll only the player's dice are
re-rolled. With every condition, there is no pushing.

Characters have six attributes, skills (a base chance from the attribute,
double when trained), HP, WP and conditions. The skill list, attribute links,
base-chance table, conditions and starting character come from a rules pack.

Fights (D-035, issue #149): a fight starts when the intent model lists foes. Code keeps
it in ``GameState.fight`` (see :mod:`aigm_d20.fight`): who is in it, numbered
cards dealt each round, who has fled, surrendered or been bound, and the end. Foes act
in card order and a foe who is down, out or bound doesn't attack; someone joining waits
for the next round. The fight ends, won or lost, when no foe or no player character can
fight. A foe's first fight copies the pack's sheet for the kind the AI names (D-054): HP,
WP, the attributes and skills it lists, weapon, armor, damage bonus and creature word. A
sheet foe attacks with its weapon like a player character. A monster's sheet has a D6
attack table instead (issue #211): code rolls the row, never the one it used last, and the
attack hits without a roll; it can be dodged but not parried unless the row says so, and a
fear row can't be dodged either. Its damage dice less armor (unless the row ignores it), then
the row's effect: knock down, push, a condition, a fear attack or a pack poison (D-094);
held is narrated. Natural armor works like armor; a resisted damage type is halved, an immune one
does nothing. A monster with Ferocity draws that many cards a round and takes a turn on
each; its defences use up cards too, and an area row hits everyone the AI as GM names
(D-062). In a pack with foe sheets a foe with no known kind gets the pack's first sheet that
isn't a monster; only a pack without foe sheets still gives the stopgap numbers of a danger
word (D-033).

Waiting (D-042, D-044, D-048, D-049): on their turn a player character, or a non-player
character the AI as GM runs, may swap cards with someone later who hasn't acted or
waited. A character tagged ``monster`` (the creature word from its first fight) never
waits; a player character who waits with one picks which of its cards to take (D-062).

Distances (D-035, issue #151): code keeps how far each foe stands from the party, in
meters, with no map; a foe not listed is at 0. A pack with a ``[combat]`` table gives the
meters moved in a turn, the melee reach and the skill rolled to leave
melee. A character can move closer to one foe or away from all of them; moving away from
foes within reach takes an evade roll, and on a failure each of them gets a free attack
that can't be parried or dodged before the character moves. Moving is not an action, so
an attack on a foe within a move plus reach closes in first. A foe out of reach closes in
on its turn and attacks only if it gets within reach. Without a ``movement`` entry there
are no distances and every foe stays in melee, as before.

A player character's turn (D-056): one movement and one action, in any order, with the
movement split around the action if the player likes, and the free actions (crouch, stand
up) once each. Moving doesn't end the turn while the action is unused, and the action
doesn't while movement is left: the player ends it with Hold back / Done, and the foes
after them act then. A dash is the action and doubles the movement. A character's own
``movement`` replaces the pack's. A foe moves on each of its turns.

Attacks (D-035, D-036, issue #152): a character attacks with the weapon in hand, or unarmed
with the pack's unarmed entry when the hand is empty (issue #201), rolling
the weapon's skill (a bane for a damaged weapon or one heavier than the character's
strength allows, and no use at all under half of it; a boon against someone prone).
A hit does the weapon's damage dice, plus the pack's bonus die when the weapon allows one
and the skill's attribute gives one, plus an extra die against a prone target, less
protection from body armor and helmet (including bonuses against the chosen damage type).
A natural 1 is a critical hit: the player picks double weapon
dice, or ignoring armor with a piercing weapon. A natural 20 draws a mishap from the pack.
Topple is the weapon's skill against the foe's evade skill; a win knocks the foe prone,
and standing up is free on its turn. When a foe's attack hits a player character the
turn waits for Parry (the weapon's skill), Dodge (the pack's evade skill) or Take it;
code rolls the defence, and only a natural 1 stops a critical hit. Only code writes harm.

At 0 HP (D-035, issue #153): a player character drops, can't act except to rally, and rolls
under the HP attribute each turn: enough successes bring them back with a die of HP (and a
roll for a severe injury), enough failures kill them; a natural 1 counts twice and so does a
natural 20 the other way. More damage at 0 HP is a failed roll, and a blow that takes HP to
minus the full HP kills anyone outright. A rally (the pack's skill, or the attribute with a
bane for oneself) lets them act again but they keep rolling; saving a life takes the healing
skill, with a bane without bandages. A character alone may rally and save themselves. Other
foes make no death rolls: the AI as GM decides, with a reason. When no player character is
left, the player plays on as a companion or a new character (D-055, issue #406).

Game clock (D-057): fights advance a round at a time. Outside fights the rules
advance time for activities, rests and injury care.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import accumulate
from pathlib import Path
from typing import Any

from aigm.core.board import Board, parse_square
from aigm.core.delta import CAMPAIGN_TARGET, CLOCK_TARGET, FIGHT_TARGET, SCENE_TARGET
from aigm.core.names import entity_label, entity_name, entity_title
from aigm.dice import BACKGROUND, Dice
from aigm.ruleset import (
    CREATURE_WORDS,
    DANGER_WORDS,
    JSON,
    START_FOE,
    AbilityRow,
    Action,
    AttackRecord,
    Bar,
    Button,
    Choice,
    ClockUnit,
    CreationStep,
    Foe,
    FoeTurn,
    GearView,
    IntentError,
    Panel,
    PanelRow,
    Pick,
    Resolution,
    RollCard,
    RollPreview,
    SheetView,
    StateDelta,
    StoryOnly,
    UnknownTargetError,
)
from aigm_d20 import (
    abilities,
    answers,
    arcana,
    camp,
    carry,
    casting,
    crafts,
    creation,
    equipment,
    experience,
    fear,
    food,
    gear,
    hazards,
    journey,
    kit,
    knacks,
    lasting,
    lights,
    maneuvers,
    monsters,
    needs,
    npc_combat,
    perils,
    person_stats,
    prisoners,
    riding,
    sheet_view,
    study,
    surroundings,
    tools,
    trade,
    treasure,
)
from aigm_d20 import fight as fights
from aigm_d20.cards import roll_cards
from aigm_d20.finds import (
    DROPPED,
    IN_USE,
    SLOTS,
    Find,
    FindLines,
    in_use,
    records,
)
from aigm_d20.hoard import SPECIALS, TRAPS, TREASURE, Hoard
from aigm_d20.pack import (
    RANGED_BANE,
    SIDES,
    WEAPON_MISHAPS,
    Armor,
    FoeSheet,
    Mishap,
    MonsterAttack,
    RulesPack,
    Weapon,
    load_rules_pack,
    shields,
)
from aigm_d20.placed import PACK_FIELDS as PACK_FIELDS
from aigm_d20.placed import local_kin

logger = logging.getLogger(__name__)

NATURAL_SUCCESS = 1
NATURAL_FAILURE = 20
SENTENCES = {"minor": (50, 1), "serious": (300, 7), "grave": (1000, 30)}
ERRAND_LEAD = 5
"""How far over the chance an errand's roll still brings back a lead (D-149)."""
"""What the law asks for a crime of each size: a fine in the smallest coin, and days in
the cells (D-143)."""
CLOCK_UNITS = (
    ClockUnit("round", 1),
    ClockUnit("stretch", 90),
    ClockUnit("shift", 90 * 24, ("morning", "afternoon", "evening", "night")),
    ClockUnit("day", 90 * 24 * 4),
)
"""Rounds of 10 seconds; 90 make a stretch, 24 stretches a shift, 4 shifts a day, named
morning, afternoon, evening and night (D-204)."""
ROUND, STRETCH, SHIFT, DAY = (unit.size for unit in CLOCK_UNITS)
ACTIVITY_TIME = {"stretch": STRETCH, "shift": SHIFT}
SHIFT_NAMES = CLOCK_UNITS[2].names
TIME_FIELDS = {
    "unit": {"enum": list(ACTIVITY_TIME)},
    "reason": {"type": "string", "description": "Why this activity takes that long."},
}


@dataclass(frozen=True)
class Danger:
    hp: tuple[int, int]
    """Lowest and highest starting HP, rolled with seeded dice."""
    attack: int
    """The chance a foe's attack roll must be equal to or under."""
    damage: int
    """Sides of the damage die."""


# Our own stopgap numbers for foes' first fights (D-033), until d20 combat is built.
DANGER = {
    "weak": Danger((2, 6), 8, 4),
    "normal": Danger((5, 10), 11, 6),
    "tough": Danger((10, 18), 14, 8),
}
DEFAULT_DANGER = "normal"
NOT_FIGHTERS = ("place", "item")
CODE_ONLY = (
    "fear_effect",
    "movement",
    "dead",
    "death",
    "rallied",
    "injuries",
    "bandages",
    "weapon_damaged",
    "broken_weapons",
    "dropped_weapon",
    "persuadable",
    "rested",
    "foe_kind",
    "nature",
    "abilities",
    "natural_armor",
    "resist",
    "immune",
    "ferocity",
    "size",
    "last_attack",
    "hurt_by",
    "prey",
    "ready",
    "frenzy",
    # fight numbers and gear (issue #315): only the rules and the sheets set them
    "hp",
    "max_hp",
    "wp",
    "max_wp",
    "attack",
    "damage",
    "damage_bonus",
    "weapon",
    "armor",
    "helmet",
    "shield",
    "danger",
    "creature",
    "skills",
    "conditions",
    "knocked_out",
    "peacekeeper",
    "weapon_stuck",
    "weapon_away",
    "never_breaks",
    "surrendered",
    "leader",
    "aim",
    prisoners.PRISONER_OF,
    camp.LODGING,
    journey.JOURNEY,
    journey.TRAVELLED,
    "coins",
    carry.CARRYING,
    gear.AT_HAND,
    gear.RECALLED,
    trade.BARGAIN,
    trade.PAID_CARE,
    trade.DRINKS,
    trade.GROOMED,
    trade.HIRED,
    equipment.MARBLED,
    equipment.BLEEDING,
    abilities.DAZED,
    abilities.ORDERED,
    abilities.WARDING,
    equipment.UNLOADED,
    equipment.AIMING,
    equipment.DENTS,
    equipment.DONNING,
    equipment.VISOR,
    equipment.MOUNT_ARMOR,
    *kit.FIELDS,
    *hazards.FIELDS,
    "spells",
    "prepared",
    casting.AGAIN,
    casting.CASTING,
    *perils.FIELDS,
    *monsters.FIELDS,
    *needs.FIELDS,
    *experience.FIELDS,
    casting.CURSES,
    lasting.LASTING,
    study.UNRECORDED,
    study.TALENT_SCHOOLS,
    crafts.WORK,
    crafts.SHARP,
    crafts.OBJECTS,
    "tanned",
    knacks.PET_OF,
    knacks.DISGUISE,
    lights.LIT,
    riding.RIDING,
    riding.MOUNT_HP,
    *arcana.FIELDS,
    IN_USE,
    TREASURE,
    SPECIALS,
    TRAPS,
)
"""Sheet entries the rules write; the extractor may not create them (D-036). The pack's
attributes are code-only too (issue #315)."""
DEFENCES = ("parry", "dodge", "take", "sacrifice")
MASTER_FEATURES = (
    "piercing",
    "toppling",
    "subtle",
    "no_parry",
    "wounding",
    "articulated",
    "entangling",
    "penetrating",
)
"""The features a weapon-mastery ability may lend a weapon for one attack (D-140)."""
ABILITY = "ability:"
"""A push option that uses a ``free_push`` ability instead of a condition (D-108)."""
CLOSE_SHOT = 2
"""Meters within which a shot at the target has a bane (issue #338)."""
ACTIONS = (
    "test",
    "attack",
    "rally",
    "save_life",
    "pick_up",
    "marbles",
    "rest",
    "escape",
    "use_item",
    "identify",
    "ability",
    "carry",
    "take_off",
    "put_on",
    "visor",
    "cast",
    "break_free",
    "pull_barb",
    "reel",
    "strike_object",
    "climb_on",
    "light",
    "ride",
)
"""What takes a character's action on their turn in a fight (D-056). A cast that is a
reaction or a second spell doesn't (D-101)."""
GM_CALLS = (
    "poison",
    "disease",
    "fall",
    "water",
    "cold",
    "npc_cast",
    "see_through",
    "sunlight",
    "lay_to_rest",
)
"""Hazards the GM calls (issues #363, #364): like fear, they don't use anyone's action."""
# How the fight panel groups its buttons (D-200); every other button is listed last.
PANEL_GROUPS = {
    **dict.fromkeys(
        ("attack", "shoot", "topple", "weak_spot", "disarm", "grapple", "attack_close"), "attack"
    ),
    **dict.fromkeys(("move_away", "dash_away", "crouch", "escape"), "defend"),
}
FREE_ACTIONS = {"crouch": "drops prone", "stand": "gets back on their feet"}
"""Free actions a player character may take once each on their own turn (D-056)."""
SHOVES = {"farther": 2, "same": 0, "closer": -2}
"""A shove's change to the foe's distance, in meters."""
SHOVE_WORDS = {"farther": "back 2 m", "same": "2 m to the side", "closer": "2 m closer"}
REASONS = "Circumstances in the scene that {verb} the attempt, one short plain reason each \
(no numbers). Leave out conditions and help: the rules add those."


@dataclass(frozen=True)
class D20Roll:
    target: int
    dice: tuple[int, ...]
    kept: int
    success: bool
    banes: tuple[str, ...] = ()
    dragon: int = NATURAL_SUCCESS
    """The highest roll that counts as a dragon (an enchanted weapon widens it, #419)."""

    @property
    def natural(self) -> int | None:
        if self.kept <= self.dragon:
            return NATURAL_SUCCESS
        return self.kept if self.kept == NATURAL_FAILURE else None


def _damage_roll(
    damage: tuple[int, int], net: int, dice: Dice, label: str, by: str | None = None
) -> int:
    """Damage dice with a boon (``net`` 1: one more die, the lowest dropped) or a bane (-1:
    the highest dropped), D-140."""
    count, sides = damage
    rolled = sorted(dice.roll(count + abs(net), sides, label=label, by=by))
    return sum(rolled[abs(net) :] if net > 0 else rolled[:count])


def _penetrates(weapon: Weapon, kind: str | None) -> bool:
    """Whether a penetrating weapon halves armor with this damage type (D-140)."""
    pen = weapon.penetrating
    return pen is not None and (not pen or kind in pen)


def roll_under(
    target: int,
    boons: list[str],
    banes: list[str],
    dice: Dice,
    label: str,
    dragon: int = NATURAL_SUCCESS,
    by: str | None = None,
) -> D20Roll:
    """Roll a d20 against ``target``, one extra die per boon or bane left after netting.
    Rolls up to ``dragon`` count as a dragon."""
    net = len(boons) - len(banes)
    results = dice.roll(1 + abs(net), SIDES, label=label, by=by)
    kept = min(results) if net >= 0 else max(results)
    success = kept <= dragon or (kept != NATURAL_FAILURE and kept <= target)
    return D20Roll(target, results, kept, success, tuple(banes), dragon)


def _is_step(pick: JSON) -> bool:
    """A move pick, or a skipped pause that offered one."""
    return pick["choice"] == "step" or (pick["choice"] is None and "step" in pick.get("asked", []))


def _rolled(target: int, kept: int) -> D20Roll:
    """A roll already made, from its kept die."""
    success = kept == NATURAL_SUCCESS or (kept != NATURAL_FAILURE and kept <= target)
    return D20Roll(target, (kept,), kept, success)


def _setback(result: Resolution, state: JSON) -> Resolution:
    """``result`` with its ``setback`` for the rolls that stand (D-187): 1 for a failed roll
    outside a fight, 2 when any of its rolls (the actor's, a group member's, each fear test,
    each roll of a cooking or a camp) is a demon, none otherwise, so a push sets it anew."""
    details = {k: v for k, v in result.details.items() if k != "setback"}
    rows = [r for key in ("group", "fear") for r in details.get(key) or [] if isinstance(r, dict)]
    kept = [details.get("roll"), *(details.get("rolled") or [])]
    kept += [r["roll"] for r in rows if "roll" in r]
    rolled = "roll" in details or bool(details.get("rolled")) or any("roll" in r for r in rows)
    if rolled and not result.success and not state.get("fight"):
        demon = details.get("natural") == NATURAL_FAILURE or NATURAL_FAILURE in kept
        details["setback"] = 2 if demon else 1
    return result if details == result.details else replace(result, details=details)


def _ties(mine: D20Roll, theirs: D20Roll) -> bool:
    """Whether an open opposed roll must be rolled again."""
    return mine.success == theirs.success and (not mine.success or mine.kept == theirs.kept)


def _wins(mine: D20Roll, theirs: D20Roll) -> bool:
    return mine.success and (not theirs.success or mine.kept <= theirs.kept)


def _group_result(success: bool, rows: list[JSON], summary: str) -> tuple[bool, str]:
    """A group attempt succeeds only if everyone does: one failure gives them all away."""
    failed = [r["name"] for r in rows if not r["success"]]
    if success and not failed:
        return True, summary
    return False, f"{summary}. One failure gives the whole group away: they all fail"


def _reasons(params: JSON, key: str) -> list[str]:
    raw = params.get(key, [])
    if not isinstance(raw, list) or not all(isinstance(r, str) and r.strip() for r in raw):
        raise IntentError(f"{key} must be a list of reasons")
    return [reason.strip() for reason in raw]


def _whole(value: object, low: int) -> bool:
    return type(value) is int and value >= low


def _reason(params: JSON, key: str) -> str:
    value = params.get(key)
    if not isinstance(value, str) or not value.strip():
        raise IntentError(f"{key} must name a reason")
    return value.strip()


def _injury_deadline(injury: JSON, clock: int) -> int | None:
    if _whole(injury.get("until"), 0):
        return injury["until"]
    days = injury.get("days")
    return clock + days * DAY if _whole(days, 0) else None


def _push_label(pushed: JSON) -> str:
    if "condition" in pushed:
        return pushed["condition"].capitalize()
    if "ability" in pushed:
        return f"{pushed['ability']}, {pushed['cost']} WP"
    return f"{pushed['cost']} {pushed['resource'].upper()}"


def _gm_call(kind: str):  # noqa: ANN202 - the module that runs a GM call
    if kind == "npc_cast":
        return casting
    if kind in ("sunlight", "lay_to_rest"):
        return monsters
    if kind == "see_through":
        return knacks
    return perils if kind in ("fall", "water") else needs if kind == "cold" else hazards


def _action_spec(kind: str, description: str, fields: JSON, *required: str) -> JSON:
    return {
        "description": description,
        "properties": {
            "kind": {"const": kind},
            "params": {"properties": fields, "required": list(required)},
        },
    }


def _hp(char: JSON, name: str) -> int:
    hp = char.get("hp")
    if not _whole(hp, 0):
        raise ValueError(f"{name} has no HP")
    return hp


SIZE_WORDS = (
    (10, "a scratch"),
    (25, "a light wound"),
    (50, "a solid wound"),
    (75, "a heavy wound"),
    (100, "a terrible wound"),
)
"""How big a hit is, by its share of the target's full HP: the narrator hears the word, not
the number (D-035)."""

FIGHT_RULES = (
    "Narrate this fight by these rules. Anyone who falls, dies, flees or surrenders does "
    "nothing more after that moment. Each fighter keeps the weapon they started with: a "
    "shooter stands off, a melee fighter closes in. An attack this brief gives no result "
    "for is shown starting, never landing. Describe harm only with the size words given "
    "here, never as numbers. These rules are no reason to start or prolong a fight."
)


def _items(char: JSON) -> dict[str, int]:
    """The items a character carries, as code keeps them (issue #271)."""
    held = char.get("items")
    return {k: n for k, n in held.items() if _whole(n, 1)} if isinstance(held, dict) else {}


def _size(damage: int, top: int) -> str:
    """The size word for ``damage`` against a target of ``top`` full HP."""
    if damage <= 0:
        return "no harm"
    share = damage * 100 / max(top, 1)
    return next((word for limit, word in SIZE_WORDS if share <= limit), SIZE_WORDS[-1][1])


def _top(char: JSON) -> int:
    """A character's full HP, for judging how big a hit is."""
    return max(char.get("max_hp", 0), char.get("hp", 0), 1)


def _comeback(row: JSON) -> list[str]:
    lines = [f"{row['name']} is back above 0 HP and no longer making death rolls."]
    if row["injury"]:
        lines.append(f"{row['name']} has a severe injury: {row['injury']}.")
    if row.get("play"):
        lines.append(row["play"])
    return lines


def _action_lines(resolution: Resolution | None, actor: str) -> list[str]:
    """The round log lines for the character's own action (D-043): an attack and a critical
    hit's free extra attack from their final records (a choice after the roll may change the
    damage), anything else from its summary; then the foes' free attacks on ``actor`` as they
    leave melee, and this turn's death rolls."""
    if resolution is None:
        return []
    details = resolution.details
    attack = resolution.player_attack
    if attack is None or details.get("defended"):
        lines = [resolution.summary] if resolution.summary else []
    else:
        rows = [attack, AttackRecord.from_json(details.get("free_attack"))]
        lines = [_hit_line(r.attacker, r.target, r.hit, r.damage) for r in rows if r]
    for row in details.get("free", []):
        lines.append(_hit_line(row["name"], actor, row["hit"], row["damage"]))
    for row in details.get("deaths", []):
        word = "passes" if row["success"] else "fails"
        end = {"dead": " and dies", "recovered": " and recovers"}.get(row.get("outcome", ""), "")
        lines.append(f"{row['name']} {word} a death roll{end}")
    return lines


def _groups(changes: _Changes, foes: list[Foe]) -> dict[str, str]:
    """The group key of each common foe: foes the story hasn't named, by their label, so
    three "goblin"s share a card (D-046). A named foe acts on its own card."""
    keys = {}
    for foe in foes:
        char = changes[foe.id]
        label = entity_label(char)
        if label and not entity_name(char):
            keys[foe.id] = " ".join(label.lower().split())
    return keys


def _swap(fight: JSON, who: str, other: str, card: int | None = None) -> JSON:
    """The fight after ``who`` waits and swaps cards with ``other`` (D-042, D-049). A group of
    foes sharing a card moves as one; ``who`` (with its group) is marked as having waited.
    ``card`` is the one of a monster's cards ``who`` picked (D-062); by default its next."""
    cards, pcs = fight["cards"], fight["pcs"]
    theirs_card = cards[other] if card is None else card

    def group(e: str, n: int) -> list[str]:
        if e in pcs:
            return [e]
        return [f for f in cards if f not in pcs and n in fights.all_cards(fight, f)]

    mine, theirs = group(who, cards[who]), group(other, theirs_card)
    more = dict(fight.get("more", {}))
    swapped = {**cards, **dict.fromkeys(mine, theirs_card)}
    for e in theirs:  # each of them trades the picked card for the waiting one's
        held = sorted(cards[who] if n == theirs_card else n for n in fights.all_cards(fight, e))
        swapped[e] = held[0]
        if len(held) > 1:
            more[e] = held[1:]
    waited = [*dict.fromkeys([*fight.get("waited", []), *mine])]
    return {**fight, "cards": swapped, "waited": waited, **({"more": more} if more else {})}


def _standing(word: str) -> str:
    """The panel row's state word, left out when the HP beside it already says it (D-200)."""
    return "" if word in ("unhurt", "wounded") else f", {word}"


def _cards_word(cards: list[int]) -> str:
    """``card 3``, or ``cards 3, 8`` for a monster with several still to use (D-062)."""
    return f"card{'s' if len(cards) > 1 else ''} {', '.join(map(str, cards))}"


def _hit_line(attacker: str, target: str, hit: bool, damage: int) -> str:
    if hit and damage:
        return f"{attacker} hits {target} for {damage} damage"
    if hit:
        return f"{attacker} hits {target}, but the armor takes it all"
    return f"{attacker} attacks {target} and misses"


def _attack_line(row: JSON, defender: str) -> str:
    """One round log line for a foe's attack (D-043)."""
    if row["defended"]:
        line = f"{row['name']} attacks {defender}, who stops it with a {row['defence']}"
        if row.get("counter") is not None:
            line += f" and strikes back for {row['counter']} damage"
        if row.get("broken"):
            line += f"; the {row['broken']} breaks"
        return line
    return _hit_line(row["name"], defender, row["hit"], row["damage"])


def _condition(char: JSON) -> str:
    hp = char["hp"]
    max_hp = char.get("max_hp", hp)
    return "at 0 HP" if hp == 0 else "wounded" if hp < max_hp else "unhurt"


def _fight_marks_end(changes: _Changes, fight: JSON) -> None:
    """A guard, an order, a daze, a barb or a recall lasts no longer than the fight."""
    for eid in dict.fromkeys([*fight["pcs"], *fight["fighters"]]):
        if eid in changes._entities:
            marks = (abilities.WARDING, abilities.ORDERED, abilities.DAZED, kit.BARBED)
            for key in (*marks, gear.RECALLED):
                if changes[eid].get(key):
                    changes.set(eid, key, None)


def _come_to(changes: _Changes, chars: dict[str, JSON]) -> None:
    """When a fight ends, everyone a brawl knocked out comes to with 1 HP (issue #226)."""
    for eid, char in chars.items():
        if char.get(fights.KNOCKED_OUT):
            changes.set(eid, fights.KNOCKED_OUT, False)
            if char.get("hp") == 0 and not char.get("dead"):
                changes.set(eid, "hp", 1)


class _Changes:
    """Working copies of the characters a resolution changes, and the deltas it makes."""

    def __init__(self, state: JSON) -> None:
        self._entities: dict[str, JSON] = state["entities"]
        self._copies: dict[str, JSON] = {}
        self.deltas: list[StateDelta] = []
        self.clock: int = state.get("clock", 0)
        self.found: dict[str, JSON] = records(state)  # special finds, for held boons (D-137)

    def __getitem__(self, entity_id: str) -> JSON:
        if entity_id not in self._copies:
            self._copies[entity_id] = dict(self._entities[entity_id])
        return self._copies[entity_id]

    def name(self, entity_id: str) -> str:
        return entity_title(self[entity_id]) or entity_id

    def set(self, entity_id: str, path: str, value: object) -> None:
        if path == "dead" and value is True and not self[entity_id].get("dead"):
            self.set(entity_id, "died_at", self.clock)  # for bringing back the dead (D-101)
        self[entity_id][path] = value
        self.deltas.append(StateDelta("set", entity_id, path, value))


class D20:
    id = "d20"
    version = "0.1.0"

    def __init__(self, pack: RulesPack) -> None:
        self.pack = pack
        self.name = f"d20 roll-under ({pack.name})"

    def character_schema(self) -> JSON:
        attr = {"type": "integer", "minimum": 1, "maximum": self.pack.max_attribute}
        return {
            "type": "object",
            "required": [
                "name",
                *self.pack.attributes,
                "skills",
                "hp",
                "max_hp",
                "wp",
                "max_wp",
                "conditions",
            ],
            "properties": {
                "name": {"type": "string"},
                **{a: attr for a in self.pack.attributes},
                "skills": {
                    "type": "object",
                    "properties": dict.fromkeys(self.pack.skills, attr),
                    "additionalProperties": False,
                },
                "hp": {"type": "integer", "minimum": 0},
                "max_hp": {"type": "integer", "minimum": 1},
                "wp": {"type": "integer", "minimum": 0},
                "max_wp": {"type": "integer", "minimum": 1},
                "conditions": {
                    "type": "array",
                    "items": {"enum": list(self.pack.conditions)},
                    "uniqueItems": True,
                },
                "attack": {"type": "integer", "minimum": 1},
                "damage": {"type": "integer", "minimum": 1},
                "danger": {"enum": list(DANGER_WORDS)},
                "creature": {"enum": list(CREATURE_WORDS)},
                "foe_kind": {"enum": list(self.pack.foes)},
                "nature": {"type": "array", "items": {"type": "string"}},
                "abilities": {"type": "array", "items": {"type": "string"}},
                "damage_bonus": {"type": "integer", "minimum": 0},
                "persuadable": {"type": "boolean"},
                "peacekeeper": {"type": "boolean"},
                "weapon": {
                    "enum": [*(w for w in self.pack.weapons if w != self.pack.unarmed), None]
                },
                "armor": {"enum": [*self.pack.armor, None]},
                "helmet": {"enum": [*self.pack.helmets, None]},
                "shield": {"enum": [*self.pack.weapons, None]},
                "crafting_tools": {"type": "boolean"},
                "broken_weapons": {"type": "array", "items": {"enum": list(self.pack.weapons)}},
                "weapon_damaged": {"type": "boolean"},
                "death": {"type": ["object", "null"]},
                "dead": {"type": "boolean"},
                "rallied": {"type": "boolean"},
                "bandages": {"type": "boolean"},
                "injuries": {"type": "array"},
                "movement": {"type": "integer", "minimum": 0},
                "items": {
                    "type": "object",
                    "additionalProperties": {"type": "integer", "minimum": 1},
                },
                gear.AT_HAND: {"type": "array", "items": {"enum": list(self.pack.weapons)}},
                "coins": {
                    "type": "object",
                    "properties": dict.fromkeys(self.pack.money, {"type": "integer"}),
                    "additionalProperties": False,
                },
                carry.CARRYING: {"type": ["string", "null"]},
                "spells": {"type": "array", "items": {"enum": list(self.pack.spells)}},
                "prepared": {"type": "array", "items": {"enum": list(self.pack.spells)}},
            },
        }

    def session_of(self, actor: str, state: JSON) -> int | None:
        return experience.session_of(self, actor, state)

    def coin_units(self) -> dict[str, int]:
        return dict(self.pack.money)

    def order_test(self, actor: str, companion: str) -> Action | None:
        """A risky order is a persuasion roll (D-035, D-146)."""
        skill = self.pack.npc.persuasion if self.pack.npc else None
        return Action("test", actor, {"skill": skill}) if skill else None

    def errand(self, person: str, kind: str, state: JSON, dice: Dice) -> tuple[str, str]:
        """Roll under the person's skill for the kind (the pack's ``[errands]``), else the
        NPC chance: a 1 or under is done, up to 5 over is a lead, a 20 has them caught
        (D-149)."""
        char = state["entities"].get(person, {})
        skill = self.pack.errands.get(kind)
        chance = self.pack.npc_skill
        if skill is not None:
            try:
                chance = self._target(char, skill, entity_title(char) or person, npc=True)[1]
            except (IntentError, ValueError):  # a school they have no rank in (D-101)
                chance = self.pack.npc_skill
        (roll,) = dice.roll(1, SIDES, label=f"errand: {kind}")
        if roll == SIDES:
            outcome = "held"
        elif roll == 1 or roll <= chance:
            outcome = "done"
        else:
            outcome = "part" if roll <= chance + ERRAND_LEAD else "failed"
        return outcome, f"rolled {roll} against {chance}"

    def hired(self, person: str, state: JSON) -> bool:
        """A bodyguard whose hire still runs (D-149)."""
        hire = state["entities"].get(person, {}).get(trade.HIRED)
        return isinstance(hire, dict) and hire.get("until", 0) > state.get("clock", 0)

    def task_action(self, actor: str, roll: str) -> Action | None:
        """A task's try is an ordinary test of the skill or attribute (D-145)."""
        rolls = (*self.pack.skills, *self.pack.attributes)
        return Action("test", actor, {"skill": roll}) if roll in rolls else None

    def task_points(
        self, actor: str, points: Mapping[str, int], state: JSON, most: bool = False
    ) -> list[StateDelta] | None:
        """HP (never to 0) or WP a task's try costs (D-145)."""
        sheet_ = state["entities"].get(actor, {})
        deltas = []
        for key, amount in points.items():
            have, floor = sheet_.get(key), int(key == "hp")
            if key not in ("hp", "wp") or type(have) is not int:
                return None
            if have - amount < floor and not most:
                return None
            if (left := max(have - amount, min(have, floor))) != have:
                deltas.append(StateDelta("set", actor, key, left))
        return deltas

    def task_time(
        self, actor: str, amount: int, state: JSON, dice: Dice
    ) -> tuple[list[StateDelta], list[str]]:
        """A task's time runs the clock like any activity: injuries, lights, effects."""
        changes = _Changes(state)
        details = self._elapse(state, changes, amount, dice, actor)
        lines = [*details.get("injuries_healed", []), *details.get("hazard_lines", [])]
        return changes.deltas, [str(line) for line in lines]

    def sentence(self, size: str) -> tuple[int, int]:
        """The law's fine in the smallest coin and the days in the cells (D-143). Our own
        amounts, sized for a pack whose smallest coin is a tenth of the next."""
        fine, days = SENTENCES.get(size, SENTENCES["minor"])
        return fine, days * CLOCK_UNITS[-1].size

    def own_systems(self) -> Hoard:
        return Hoard(self)

    def draw_treasure(self, count: int, drawn: Sequence[str], dice: Dice) -> list[Find]:
        pack = self.pack
        schools = pack.magic.schools if pack.magic else ()
        return treasure.draw(pack.treasures, count, drawn, dice, pack.spells, schools)

    def treasure_card(self, card_id: str) -> Find | None:
        return treasure.placed(self.pack.treasures, card_id)

    def spring_trap(self, trap: JSON, victim: str, state: JSON, dice: Dice) -> Resolution:
        return hazards.spring_trap(self, trap, victim, state, dice)

    def check_find(self, special: JSON) -> str | None:
        pack = self.pack
        wear = {*pack.armor, *pack.helmets, *shields(pack.weapons, pack.unarmed)}
        healers = {k for k, r in pack.items.items() if r.heal}
        poisons = pack.poison.poisons if pack.poison else ()
        natures = {n for f in pack.foes.values() for n in f.nature}
        known = treasure.Known(
            pack.weapons, wear, pack.spells, pack.skills, healers, poisons,
            pack.abilities, natures, pack.disease.diseases if pack.disease else (),
        )  # fmt: skip
        return treasure.check(special, known)

    def used_up(self, special: JSON) -> bool:
        return special.get("effect") in treasure.USED_UP

    def find_lines(self, special: JSON, character: JSON | None) -> FindLines:
        return treasure.lines(self.pack, special, character or {})

    def describe_find(self, special: JSON) -> str:
        return treasure.describe(special)

    def item_names(self) -> set[str]:
        pack = self.pack
        plain = {c.item for c in pack.treasures if c.category is None and c.item}
        plain |= {i for c in pack.treasures if c.category is None for i, _ in c.table}
        return {*pack.weapons, *pack.armor, *pack.helmets, *pack.items, *pack.objects, *plain}

    def loot_refusal(self, holder: str, state: JSON) -> str | None:
        """Beaten means dead, down at 0 HP, out of the fight, surrendered or a prisoner
        (issue #569); anyone else keeps what they carry."""
        char, fight = state["entities"].get(holder) or {}, state.get("fight")
        down = char.get("hp", 1) <= 0 and char.get("rallied") is not True
        if down or char.get("dead") or char.get("surrendered") or char.get("prisoner_of"):
            return None
        if fight and fights.is_out(fight, holder):
            return None
        name = entity_title(char) or holder
        if fight and holder in fight["fighters"]:
            return f"{name} is still fighting"
        return f"{name} is not beaten"

    def worn_gear(self, holder: str, state: JSON) -> dict[str, list[StateDelta]]:
        """A person's weapon, shield, armor and helmet: taking one empties its slot, so a
        looted foe is disarmed and stripped, not left with a copy (issue #569)."""
        char = state["entities"].get(holder) or {}
        if char.get("creature", "humanoid") != "humanoid":
            return {}  # a beast's fangs and hide are not gear
        gear: dict[str, list[StateDelta]] = {}
        named = in_use(char)
        for slot in ("weapon", "shield", "armor", "helmet"):
            name = char.get(slot)
            if isinstance(name, str) and name and name != self.pack.unarmed:
                name = named[slot]["find"] if slot in named else name  # by its name (D-136)
                gear.setdefault(name, []).append(StateDelta("set", holder, slot, None))
        return gear

    def person_stats_schema(self) -> JSON | None:
        return person_stats.schema(self.pack)

    def person_stats(self, picks: object) -> tuple[JSON, str | None]:
        return person_stats.stats(self.pack, picks)

    def creation_steps(self, draft: JSON) -> list[CreationStep]:
        draft = creation.with_defaults(self.pack, draft)
        return creation.with_load_warning(self.pack, draft, creation.steps(self.pack, draft))

    def apply_creation_choice(self, draft: JSON, step: str, choice: str, dice: Dice) -> JSON:
        return creation.apply(
            self.pack, creation.with_defaults(self.pack, draft), step, choice, dice
        )

    def roll_rest(self, draft: JSON, dice: Dice) -> JSON:
        return creation.roll_rest(self.pack, creation.with_defaults(self.pack, draft), dice)

    def finish(self, draft: JSON) -> JSON:
        sheet = creation.finish(self.pack, creation.with_defaults(self.pack, draft))
        # Passive abilities, such as more max HP, apply as they're added (D-093).
        return abilities.grant(self.pack.abilities, {**sheet, "abilities": []}, sheet["abilities"])

    def join_late(self, sheet: JSON, state: JSON, dice: Dice) -> tuple[JSON, list[str]]:
        return experience.join_late(self, sheet, state, dice)

    def new_character(self, spec: JSON) -> JSON:
        """The pack's starting character with the given name (D-024)."""
        pack = self.pack
        values: dict[str, int] = pack.character["attributes"]
        trained = pack.character["trained"]
        skills = {
            skill: min(
                pack.max_attribute, pack.base(values[attribute]) * (2 if skill in trained else 1)
            )
            for skill, attribute in pack.skills.items()
            if skill not in pack.schools or skill in trained  # schools only when trained
        }
        hp, wp = values[pack.hp_attribute], values[pack.wp_attribute]
        gear = {
            k: v
            for k, v in pack.character.items()
            if k in ("weapon", "armor", "helmet", "shield", "crafting_tools")
        }
        if pack.character.get("items"):  # carried items, kept by code (issue #271)
            gear["items"] = {name: 1 for name in pack.character["items"]}
        sheet = {
            "name": spec.get("name", "Nameless"),
            **values,
            "skills": skills,
            "hp": hp,
            "max_hp": hp,
            "wp": wp,
            "max_wp": wp,
            "conditions": [],
            **gear,
        }
        return abilities.grant(pack.abilities, sheet, pack.character.get("abilities", []))

    def action_schema(self) -> JSON:
        improvised = [k for k, w in self.pack.weapons.items() if w.improvised]
        skill = {"enum": [*self.pack.skills, *self.pack.attributes]}
        costly = ""
        if self.pack.npc and self.pack.npc.persuasion:
            costly = (
                f" Someone asked with {self.pack.npc.persuasion} for something that costs them "
                f"dearly resists with {self.pack.wp_attribute}."
            )
        multi_type = {
            name: weapon.types
            for name, weapon in self.pack.weapons.items()
            if len(weapon.types) > 1
        }
        unarmed = self.pack.unarmed
        unarmed_hint = f" Use {unarmed!r} for an unarmed strike." if unarmed in multi_type else ""
        damage_type = {
            "enum": sorted({kind for kinds in multi_type.values() for kind in kinds}),
            "description": (
                "For a strike with a weapon that has multiple damage types, choose one based "
                "on how the player describes the strike. Leave this out for toppling. "
                f"Choices by weapon: {json.dumps(multi_type, sort_keys=True)}.{unarmed_hint}"
            ),
        }
        trader: JSON = (
            {
                "trader": {
                    "type": "string",
                    "description": f"For a {self.pack.trade.skill} roll before a deal: the "
                    "exact ID of who the deal is with.",
                }
            }
            if self.pack.trade.skill and self.pack.money
            else {}
        )
        return {
            "oneOf": [
                {
                    "description": "Roll a d20 equal to or under a skill, or under an "
                    "attribute when no skill fits.",
                    "properties": {
                        "kind": {"const": "test"},
                        "params": {
                            "required": ["skill"],
                            "properties": {
                                "skill": skill,
                                "time": {
                                    "type": "object",
                                    "description": "Outside a fight, when the attempt takes time.",
                                    "properties": TIME_FIELDS,
                                    "required": list(TIME_FIELDS),
                                },
                                "boons": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                    "description": REASONS.format(verb="help"),
                                },
                                **self._roll_ability_fields(),
                                **self._finery_field(),
                                "banes": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                    "description": REASONS.format(verb="hinder"),
                                },
                                "helper": {
                                    "type": "string",
                                    "description": "One character present who helps "
                                    "the actor with this attempt, if any: their exact ID.",
                                },
                                **trader,
                                **self._item_params(),
                                "passive": {
                                    "type": "boolean",
                                    "description": "True when the game master calls for "
                                    "the roll rather than the player trying something, such "
                                    "as noticing a threat in time. It can't be pushed and "
                                    "nobody helps; each player character concerned rolls "
                                    "on their own (the others in also).",
                                },
                                "group": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                    "description": "Outside fights: the exact IDs of the "
                                    "other player characters who make the same attempt "
                                    "together with the actor in one go, such as sneaking "
                                    "past as a group. Each rolls; one failure fails them all.",
                                },
                                "opponent": {
                                    "type": "object",
                                    "required": ["id", "skill"],
                                    "description": "Only when a character present "
                                    "actively works against the attempt, such as a guard "
                                    "searching for a sneaking thief: their exact ID and "
                                    "the skill or attribute they roll. Set open to true "
                                    "when neither side acts first, such as a race." + costly,
                                    "properties": {
                                        "id": {"type": "string"},
                                        "skill": skill,
                                        "open": {"type": "boolean", "default": False},
                                    },
                                },
                            },
                        },
                    },
                },
                {
                    "description": "Attack a foe in a fight, in melee or with a shot or "
                    "throw. Choose topple, or select disarm, grapple or find weak spot when "
                    "the player attempts it.",
                    "properties": {
                        "kind": {"const": "attack"},
                        "params": {
                            "required": ["target"],
                            "properties": {
                                "target": {
                                    "type": "string",
                                    "description": "The exact ID of the foe.",
                                },
                                "topple": {
                                    "type": "boolean",
                                    "description": "True to topple instead of striking.",
                                },
                                "maneuver": {"enum": ["disarm", "grapple", "weak_spot"]},
                                **self._attack_ability_field(),
                                **self._special_fields(),
                                **kit.attack_fields(self),
                                "helper": {
                                    "type": "string",
                                    "description": "One character present, not a foe, who "
                                    "helps with this attack, if any: their exact ID. It "
                                    "uses up their own turn this round.",
                                },
                                "ranged": {
                                    "type": "boolean",
                                    "description": "True to shoot or throw the weapon in "
                                    "hand instead of striking in melee.",
                                },
                                "from_above": {
                                    "type": "boolean",
                                    "description": "For a shot only, as game master: true "
                                    "when the shooter is up high and aims at a huge foe's "
                                    "weak spot on top (a bane, double damage).",
                                },
                                "obscured": {
                                    "enum": ["partly", "hidden"],
                                    "description": "For a shot only, as game master: "
                                    "partly when a friend, foe or cover is in the way, "
                                    "hidden when the target can't be seen at all. Leave out "
                                    "for a clear shot.",
                                },
                                "obscured_reason": {"type": "string"},
                                **surroundings.schema(),
                                "shield": {
                                    "type": "boolean",
                                    "description": "True when the player strikes with their "
                                    "shield instead of the weapon in hand.",
                                },
                                "armed": {
                                    "type": "boolean",
                                    "description": "True only when the player's words send "
                                    "a companion in with weapons drawn. Otherwise companions "
                                    "fight a brawl bare-handed.",
                                },
                                **({"damage_type": damage_type} if multi_type else {}),
                            },
                        },
                    },
                },
                {
                    "description": "Rally a character at 0 HP so they can act again (the "
                    "actor, or another player character).",
                    "properties": {
                        "kind": {"const": "rally"},
                        "params": {
                            "properties": {
                                "target": {"type": "string", "description": "Their exact ID."},
                                "too_far": {
                                    "type": "boolean",
                                    "description": "As game master: true when the actor is "
                                    "out of earshot (beyond a shout across a room), with "
                                    "too_far_reason.",
                                },
                                "too_far_reason": {"type": "string"},
                            }
                        },
                    },
                },
                {
                    "description": "Tend a character at 0 HP to save their life, or stanch "
                    "a bleeding wound.",
                    "properties": {
                        "kind": {"const": "save_life"},
                        "params": {
                            "required": ["target"],
                            "properties": {
                                "target": {"type": "string", "description": "Their exact ID."},
                                "too_far": {
                                    "type": "boolean",
                                    "description": "As game master: true when the actor is "
                                    "not right beside them, with too_far_reason.",
                                },
                                "too_far_reason": {"type": "string"},
                            },
                        },
                    },
                },
                *(
                    [
                        {
                            "description": "Use up one item the character carries on "
                            "themselves or on someone present, such as drinking or giving "
                            "a potion, oiling worn armor or the weapon in hand, or fixing a "
                            "fitting to the weapon or shield in hand. A torch, lamp or "
                            "candle is lit or put out with the light action.",
                            "properties": {
                                "kind": {"const": "use_item"},
                                "params": {
                                    "required": ["item"],
                                    "properties": {
                                        "item": {
                                            "type": "string",
                                            "description": "The item's name as carried: "
                                            "one of the rules' items, or a special find.",
                                        },
                                        "condition": {
                                            "type": "string",
                                            "description": "For a potion that cures: the "
                                            "condition to end, when not poisoned.",
                                        },
                                        "wp_from": {
                                            "type": "string",
                                            "description": "For a spell potion: a carried "
                                            "find that stores WP, to pay from.",
                                        },
                                        "spell_item": {
                                            "type": "string",
                                            "description": "For a spell potion whose spell "
                                            "works on an item: that item. Any other field "
                                            "of the cast action (power, target, direction, "
                                            "keep...) is passed to the spell as is.",
                                        },
                                        "targets": {
                                            "type": "array",
                                            "items": {"type": "string"},
                                            "description": "The exact IDs of who gets "
                                            "one each, when not only the actor: one to "
                                            "Kerri and one to Ilse names both.",
                                        },
                                        **(
                                            {"fire_near": kit.FIRE_NEAR}
                                            if any(r.oil for r in self.pack.items.values())
                                            else {}
                                        ),
                                    },
                                },
                            },
                        }
                    ]
                    if any(r.heal or r.oil or r.fitting for r in self.pack.items.values())
                    or (self.pack.poison and self.pack.poison.antidote)
                    or self.pack.treasures
                    else []
                ),
                *(
                    [
                        _action_spec(
                            "identify",
                            "Roll to identify the spell a special find the character holds "
                            "(a magic weapon, ring, staff, scroll, potion), needed before "
                            "casting it with cast from_item; or to tell what an unknown find "
                            "(such as an unknown bottle) holds.",
                            {"item": {"type": "string", "description": "The find's name."}},
                            "item",
                        )
                    ]
                    if self.pack.treasures
                    else []
                ),
                _action_spec(
                    "pick_up",
                    "Pick up a weapon or item from the ground in a fight, or take a weapon "
                    "out of the inventory into hand: an action. With no item, the weapon "
                    "a mishap knocked away."
                    + (
                        " When you judge the scene has something to hand (a stool, a bottle, "
                        f"a rock), it can be grabbed as one of: {', '.join(improvised)}."
                        if improvised
                        else ""
                    ),
                    {"item": {"type": "string", "description": "Its name."}},
                ),
                *gear.schema(self),
                *equipment.marbles_spec(self),
                *kit.specs(self),
                _action_spec(
                    "carry",
                    "Lift a person to carry them, such as a fallen friend. A carrier can't "
                    "fight and is over-encumbered.",
                    {"target": {"type": "string", "description": "Their exact ID."}},
                    "target",
                ),
                _action_spec("put_down", "Put down the person the actor carries.", {}),
                *prisoners.action_specs(),
                {
                    "description": "End the character's turn in a fight (only while a fight "
                    "is on): they hold back, or are done after moving or acting.",
                    "properties": {"kind": {"const": "hold"}, "params": {"properties": {}}},
                },
                *(
                    {
                        "description": f"In a fight, the character {words}: free, on their "
                        "own turn, once a turn.",
                        "properties": {"kind": {"const": kind}, "params": {"properties": {}}},
                    }
                    for kind, words in FREE_ACTIONS.items()
                ),
                {
                    "description": "Move in a fight (only while a fight is on): toward one "
                    "foe, or away from all of them when no foe is named, with the movement "
                    "left this turn. Moving doesn't end the turn: the character can move, "
                    "act and move again. Leaving melee takes a roll, which the rules call "
                    "for.",
                    "properties": {
                        "kind": {"const": "move"},
                        "params": {
                            "properties": {
                                "toward": {
                                    "type": "string",
                                    "description": "The exact ID of the foe to close in on.",
                                },
                                "to": {
                                    "type": "string",
                                    "description": "Only on a fight board: the square to "
                                    "move to, like D8, from the board in the scene. Code "
                                    "finds the way and checks the movement left.",
                                },
                                "dash": {
                                    "type": "boolean",
                                    "description": "True to dash: twice as far, using "
                                    "the character's action.",
                                },
                                **(
                                    {
                                        "retreat": {
                                            "type": "boolean",
                                            "description": "With a shield: back away from "
                                            "melee as the action, with no free attacks.",
                                        }
                                    }
                                    if self.pack.gear.special_attacks
                                    else {}
                                ),
                                **tools.DOOR_FIELDS,
                                "leap": {
                                    "type": "integer",
                                    "description": "Meters of a leap on the way, over a "
                                    "gap or an obstacle; code calls the roll.",
                                },
                                **surroundings.schema(),
                            },
                        },
                    },
                },
                *self._recovery_actions(),
                *self._ability_action(),
                *casting.schema(self),
                *lights.schema(self),
                *tools.mend_schema(self),
                *riding.schema(self),
                *study.schema(self),
                *self._trade_actions(),
                _action_spec("escape", "Try to escape a grapple.", {}),
                *(
                    [
                        _action_spec(
                            "break_free",
                            "Try to break free of a spell or a monster that holds the actor.",
                            {"helper": {"type": "string"}},
                        )
                    ]
                    if self.pack.spells
                    or any(a.effect == "held" for f in self.pack.foes.values() for a in f.attacks)
                    else []
                ),
                _action_spec("release", "Release the foe the actor is grappling.", {}),
                _action_spec(
                    "repair",
                    "Repair a weapon or shield in hand outside combat, mend dented armor, or "
                    "refit carried armor made for another body. For mishap damage, provide "
                    "the exact ID of a present artisan doing the work.",
                    {"item": {"type": "string"}, "artisan": {"type": "string"}},
                    "item",
                ),
            ],
            **self._foe_kinds(),
        }

    def _roll_ability_fields(self) -> JSON:
        """Test fields for abilities that change the roll (D-093); none without abilities."""
        names = [a.name for a in self.pack.abilities.values() if a.effect in abilities.ON_TEST]
        if not names:
            return {}
        return {
            "abilities": {
                "type": "array",
                "items": {"enum": names},
                "description": "Only when the player says their character uses one of "
                "their own abilities on this roll (see their sheet). Code checks and pays it.",
            },
            "instead_of": {
                "type": "string",
                "description": "With an ability that lets another skill stand in: the skill "
                "the roll would normally use. As a lenient game master, allow it when the "
                "player's reason is plausible.",
            },
        }

    def _attack_ability_field(self) -> JSON:
        names = [
            a.name
            for a in self.pack.abilities.values()
            if a.effect in (*abilities.ON_ATTACK, *abilities.VARIANTS)
            or (
                a.effect == "boon"
                and self.pack.unarmed in self.pack.weapons
                and set(a.skills) & {self.pack.weapons[self.pack.unarmed].skill}
            )
        ]
        if not names:
            return {}
        master = any(a.effect == "master" for a in self.pack.abilities.values())
        effects = {a.effect for a in self.pack.abilities.values()}
        return {
            **(
                {
                    "step": {
                        "type": "integer",
                        "description": "With an ability that moves both fighters after a hit: "
                        "meters from -2 (closer) to 2 (apart).",
                    }
                }
                if "fence_step" in effects
                else {}
            ),
            **(
                {
                    "throws": {
                        "enum": [2, 3],
                        "description": "With a quick-throwing ability: how many weapons to throw.",
                    }
                }
                if "multi_throw" in effects
                else {}
            ),
            **(
                {
                    "feature": {
                        "enum": list(MASTER_FEATURES),
                        "description": "With a weapon-mastery ability: the feature the "
                        "weapon gets for this attack.",
                    }
                }
                if master
                else {}
            ),
            "abilities": {
                "type": "array",
                "items": {"enum": names},
                "description": "Only when the player says their character uses one of their "
                "own abilities with this attack. Code checks it fits and pays it; extra damage "
                "is paid only on a hit.",
            },
            "also": {
                "type": "string",
                "description": "With an ability that strikes a second foe, or a second arrow "
                "or weapon at another foe: that foe's exact ID.",
            },
            "off_hand": {
                "type": "string",
                "description": "With an ability for a weapon in each hand: the weapon at hand "
                "the off hand uses, if the player names one.",
            },
        }

    def _ability_action(self) -> list[JSON]:
        names = [a.name for a in self.pack.abilities.values() if a.effect in abilities.OWN_ACTION]
        if not names:
            return []
        return [
            _action_spec(
                "ability",
                "Use one of the actor's own abilities on its own, when the player says so: "
                "one the game master answers or that marks a creature. Abilities that change "
                "a roll go on the test instead.",
                {
                    "name": {"enum": names},
                    "target": {
                        "type": "string",
                        "description": "The exact ID of the creature it is used on, if any.",
                    },
                    "question": {
                        "type": "string",
                        "description": "What the player asks or wants to learn, if anything.",
                    },
                    "item": {
                        "type": "string",
                        "description": "An instrument the player says they play with it, if any.",
                    },
                },
                "name",
            )
        ]

    def _foe_kinds(self) -> JSON:
        """The foe kinds the intent AI picks from on a foe's first fight (D-054)."""
        if not self.pack.foes:
            return {}
        return {
            "foe_kinds": {
                "description": "Give each foe's `kind` on its first fight: one of these, "
                "by what the foe is. Its creature word is shown for each.",
                "enum": list(self.pack.foes),
                "creatures": {kind: sheet.creature for kind, sheet in self.pack.foes.items()},
            }
        }

    def _item_params(self) -> JSON:
        """Test params naming the items that matter, when the pack gives items effects."""
        rules = self.pack.items.values()
        if not any(r.boon or r.bane or r.needed or r.required or r.reach for r in rules):
            return {}
        listed = [
            k
            for k, r in self.pack.items.items()
            if r.boon or r.bane or r.needed or r.required or r.reach
        ]
        return {
            "items": {
                "type": "array",
                "items": {"enum": listed},
                "description": "Every listed item whose having or lacking matters for this "
                "attempt, carried or not, such as lockpicks for a lock or a blanket in the "
                "cold. The rules add the boons and banes; leave them out of the reasons.",
            },
            "meters": {
                "type": "integer",
                "description": "Only when a listed item's range matters, such as a "
                "grappling hook: how far, in meters.",
            },
        }

    def _trade_actions(self) -> list[JSON]:
        """Buying and selling with someone present, when the pack has money (#326)."""
        if not self.pack.money:
            return []
        priced = [k for k, r in self.pack.items.items() if r.price is not None]
        fields: JSON = {
            "item": {"enum": [*priced, *self.pack.services]},
            "trader": {"type": "string", "description": "The exact ID of who they deal with."},
            "count": {"type": "integer", "minimum": 1},
            "price_percent": {
                "type": "integer",
                "description": "Only when local supply or demand changes the usual price: "
                "the GM's percent of it, with price_reason.",
            },
            "price_reason": {"type": "string"},
        }
        buying: JSON = {
            "maker": {"type": "boolean", "description": "True when the trader makes it."},
            "special_order": {
                "type": "boolean",
                "description": "True when it is ordered specially and the wait is accepted.",
            },
            "patient": {"type": "string", "description": "For a healer: who is tended."},
            **(
                {
                    "condition": {
                        "enum": list(self.pack.trade.drunk),
                        "description": "For a drink past the limit: the condition the "
                        "drinker picks, if they said.",
                    }
                }
                if len(self.pack.trade.drunk) > 1
                else {}
            ),
            "guard": {
                "type": "string",
                "description": "For a bodyguard: the exact ID of who is hired, if not the trader.",
            },
        }
        return [
            _action_spec(
                "buy",
                "Buy an item or a service from someone present, outside fights. Code "
                "checks the price, the supply and the coins.",
                {**fields, **buying},
                "item",
                "trader",
            ),
            _action_spec(
                "sell",
                "Sell a carried item to someone present, outside fights.",
                fields,
                "item",
                "trader",
            ),
        ]

    def _recovery_actions(self) -> list[JSON]:
        actions = [
            _action_spec(
                "pass_time",
                "An activity outside fights takes time without a skill roll.",
                {
                    **TIME_FIELDS,
                    **tools.time_fields(self),
                    "travel": {
                        "type": "boolean",
                        "description": "True when the time is spent walking on.",
                    },
                },
                "unit",
                "reason",
            ),
        ]
        if self.pack.hazards:
            actions.append(
                _action_spec(
                    "hazard",
                    "The actor suffers harm from the scene outside a fight.",
                    {"source": {"enum": list(self.pack.hazards)}, "reason": {"type": "string"}},
                    "source",
                    "reason",
                )
            )
        if self.pack.rest:
            actions.append(
                _action_spec(
                    "rest",
                    'A requested rest. Going to sleep for the night ("we take rooms for the '
                    'night", "I go to bed", "I sleep until dawn") is a shift rest. '
                    "Round rests are for fights. Outside fights judge whether "
                    "something interrupts the rest and explain why it completes or stops. For a "
                    "shift rest also judge whether the place is safe, with a reason. Always fill "
                    "interrupted, reason, safe and safety_reason; a round rest is never "
                    "interrupted, and safety only counts for a shift rest.",
                    {
                        "unit": {"enum": ["round", "stretch", "shift"]},
                        "safe": {"type": "boolean"},
                        **(
                            {
                                "where": {
                                    "enum": list(camp.WHERE),
                                    "description": "For a shift rest: out in the wild "
                                    "(making camp takes a roll) or under a roof.",
                                }
                            }
                            if self.pack.camp
                            else {}
                        ),
                        "safety_reason": {"type": "string"},
                        "interrupted": {"type": "boolean"},
                        "reason": {"type": "string"},
                        "condition": {
                            "enum": list(self.pack.conditions),
                            "description": "The condition the player chooses to clear, if any.",
                        },
                        "carer": {
                            "type": "string",
                            "description": "Exact ID of a separate character present who "
                            "tends the actor during a stretch rest, if any.",
                        },
                        "memento": {
                            "type": "boolean",
                            "description": "True when the player draws comfort from their "
                            "memento during a stretch rest.",
                        },
                        **self._rest_ability_field(),
                    },
                    "unit",
                    "interrupted",
                    "reason",
                    "safe",
                    "safety_reason",
                )
            )
        if self.pack.rest or self.pack.death:
            actions.append(
                _action_spec(
                    "care_injury",
                    "Spend a day tending one temporary injury of another character. "
                    "Use the injury's exact text if the player names one.",
                    {"target": {"type": "string"}, "injury": {"type": "string"}},
                    "target",
                )
            )
        return [
            *actions,
            *experience.action_spec(self),
            *experience.train_spec(self),
            *fear.action_specs(self),
            *hazards.action_specs(self),
            *perils.action_specs(self),
            *monsters.action_specs(self),
            *journey.action_specs(self),
            *needs.action_specs(self),
            *food.action_specs(self),
            *crafts.action_specs(self),
            *knacks.action_specs(self),
        ]

    def _target(self, char: JSON, skill: str, name: str, npc: bool = False) -> tuple[str, int]:
        """The attribute a roll uses and the chance to roll under.

        With ``npc``, a character without the skill or its attribute uses the
        pack's ``npc_skill`` instead of failing, and a roll of an attribute the sheet
        doesn't list uses the pack's ``[npc]`` rule when it has one (issue #201).
        """
        pack = self.pack
        if skill in pack.attributes:
            attribute = skill
        elif skill in pack.skills:
            attribute = pack.skills[skill]
            value = char.get("skills", {}).get(skill)
            if _whole(value, 1):
                return attribute, value
            if skill in pack.schools:  # no base chance in a school (D-101)
                raise IntentError(f"{name} has no skill in {skill}")
        else:
            raise IntentError(f"unknown skill {skill!r}")
        value = char.get(attribute)
        if not _whole(value, 1):
            if npc and skill == attribute and pack.npc is not None:
                return attribute, self._npc_attribute(char, attribute)
            if npc:
                return attribute, pack.npc_skill
            raise ValueError(f"{name} has no {attribute}")
        return attribute, value if skill == attribute else min(pack.base(value), pack.max_attribute)

    def _npc_attribute(self, char: JSON, attribute: str) -> int:
        """An attribute a non-player character's sheet doesn't list: the HP attribute from
        its max HP, the WP attribute from its max WP, a damage-bonus attribute from its
        ``damage_bonus`` die (none listed is no bonus), anything else the pack's default."""
        pack, rules = self.pack, self.pack.npc
        assert rules is not None
        value = rules.attribute
        if attribute == pack.hp_attribute and _whole(char.get("max_hp"), 1):
            value = char["max_hp"]
        elif attribute == pack.wp_attribute and _whole(char.get("max_wp"), 1):
            value = char["max_wp"]
        elif attribute in pack.bonus_attributes and rules.from_bonus:
            die = char.get("damage_bonus", 0)
            value = next((v for sides, v in rules.from_bonus if sides == die), value)
        return min(value, pack.max_attribute)

    def _condition_banes(self, char: JSON, attribute: str, skill: str | None = None) -> list[str]:
        return (
            [
                f"{condition} condition"
                for condition in char.get("conditions", [])
                if self.pack.conditions.get(condition) == attribute
            ]
            + [
                f"{injury['text']} (injury)"
                for injury in char.get("injuries", [])
                if attribute in injury.get("bane", [])
                or (skill and skill in injury.get("bane", []))
            ]
            + [
                f"{name} {slot}"
                for name, slot, armor in self._worn_armor(char)
                if skill in armor.bane and skill not in kit.cleared(self, char)
            ]
            + monsters.sun_banes(char)
            + ([f"dazed ({char[abilities.DAZED]})"] if char.get(abilities.DAZED) else [])
            + [  # a legendary item's drawback, such as a blade's glow (D-140)
                name
                for name, p in treasure.named_powers(char, "skill_bane")
                if skill and p.get("skill") == skill
            ]
        )

    def _present(self, state: JSON, eid: object, role: str, taken: tuple[str, ...]) -> str:
        """Check that a helper or opponent is a character present in the scene."""
        if not isinstance(eid, str):
            raise IntentError(f"the {role} needs an ID")
        entity = state["entities"].get(eid)
        if entity is None:
            raise UnknownTargetError(eid)
        if entity.get("kind") in NOT_FIGHTERS or eid in taken:
            raise IntentError(f"{eid!r} can't be the {role}")
        if eid not in state.get("scene", {}).get("present", []):
            raise IntentError(f"the {role} {eid!r} isn't present")
        return eid

    def resolve(self, action: Action, state: JSON, dice: Dice) -> Resolution:
        """Resolve an action; a dragon or demon marks the skill rolled (D-099)."""
        held = lasting.concentrating(state, action.actor) if action.kind in ACTIONS else []
        result = self._resolve(action, state, dice)
        result = lasting.after_action(self, action, state, held, result)
        result = self._injury_hurts(action, state, result, dice)
        me = state["entities"].get(action.actor) or {}
        if me.get(abilities.DAZED):  # the bane lasts one roll's action (D-140)
            clear = StateDelta("set", action.actor, abilities.DAZED, None)
            result = replace(result, deltas=[*result.deltas, clear])
        aiming = me.get(equipment.AIMING)
        if aiming is not None and action.kind not in ("attack", "wait", "move"):  # D-140
            lost = StateDelta("set", action.actor, equipment.AIMING, None)
            result = replace(result, deltas=[*result.deltas, lost])
        me = state["entities"].get(action.actor) or {}
        if result.deltas and (me.get(kit.FITTED) or me.get(kit.UNFITTED)):  # D-140
            now = _applied(state, result.deltas)["entities"].get(action.actor) or {}
            if gone := kit.tidy(now, action.actor):
                result = replace(result, deltas=[*result.deltas, *gone])
        return experience.on_roll(self, action, state, _setback(result, state))

    def _injury_hurts(
        self, action: Action, state: JSON, result: Resolution, dice: Dice
    ) -> Resolution:
        """An injury that hurts deals its dice each time the actor rolls one of its
        attributes or their skills (issue #407)."""
        details, char = result.details, state["entities"].get(action.actor) or {}
        skill = details.get("skill")
        if not isinstance(skill, str) or details.get("roll") is None or char.get("dead"):
            return result
        attribute = self.pack.skills.get(skill, skill)
        hurts = [
            i
            for i in char.get("injuries") or []
            if i.get("hurt") and {attribute, skill} & set(i.get("bane") or [])
        ]
        if not hurts:
            return result
        changes, harm = _Changes(_applied(state, result.deltas)), []
        name, pc = changes.name(action.actor), self._party(state.get("fight"), action.actor, char)
        hurt = []
        for injury in hurts:
            damage = sum(dice.roll(*injury["hurt"], label=f"{name} {injury['text']}"))
            self._hurt(changes, action.actor, damage, pc, True, harm)
            hurt.append({"name": name, "injury": injury["text"], "damage": damage})
        slip = [*details.get("slip", []), *([h["injury"], f"{h['damage']} damage"] for h in hurt)]
        return replace(
            result,
            deltas=[*result.deltas, *changes.deltas],
            details={
                **details,
                "slip": slip,
                "injury_hurt": hurt,
                "harm": [*details.get("harm", []), *harm],
            },
        )

    def _resolve(self, action: Action, state: JSON, dice: Dice) -> Resolution:
        if action.kind == "end_session":
            return experience.end_session(self, action, state, dice)
        if action.kind == "train":
            return experience.train(self, action, state, dice)
        if action.kind == "fear":
            return fear.resolve_action(self, action, state, dice)
        if action.kind == "hazard":
            return self._hazard(action, state, dice)
        if action.kind in GM_CALLS:
            return _gm_call(action.kind).resolve(self, action, state, dice)
        if (reason := self.cannot_act(action, state)) is not None:
            raise IntentError(reason)
        if action.kind == "pass_time":
            changes = _Changes(state)
            unit, reason = self._activity_time(action, state, action.params)
            if action.params.get("travel") and (stuck := self._laden(action.actor, state, dice)):
                return stuck
            name = entity_title(state["entities"][action.actor]) or action.actor
            quick = tools.halved(self, state["entities"][action.actor], action.params, name)
            rounds = ACTIVITY_TIME[unit] // (2 if quick else 1)  # issue #412
            details = self._elapse(state, changes, rounds, dice, action.actor)
            told = f"Half a {unit}, as {quick}," if quick else f"A {unit}"
            return Resolution(True, f"{told} passes because {reason}", changes.deltas, details)
        if action.kind == "rest":
            return self._rest(action, state, dice)
        if action.kind == "care_injury":
            return self._care_injury(action, state, dice)
        if action.kind == "forage":
            return food.resolve(self, action, state, dice)
        if action.kind == "strike_object":
            return crafts.strike(self, action, state, dice)
        if action.kind == "craft":
            return crafts.craft(self, action, state, dice)
        if action.kind == "travel":
            return journey.travel(self, action, state, dice)
        if action.kind == "tend_sick":
            return hazards.tend(self, action, state, dice)
        if action.kind == "take_prisoner":
            return prisoners.take(self, action, state)
        if action.kind == "free_prisoner":
            return prisoners.free(self, action, state, dice)
        if action.kind == "repair":
            return equipment.repair(self, action, state, dice)
        if action.kind in ("escape", "release"):
            return self._grapple_action(action, state, dice)
        if action.kind in ("rally", "save_life"):
            return self._tend(action, state, dice)
        if action.kind == "hold":
            char = state["entities"][action.actor]
            return Resolution(True, f"{entity_title(char) or action.actor} holds back and watches")
        if action.kind in ("move", "attack") and state.get("fight"):
            lit = surroundings.with_area(state["fight"], action.params)  # issue #411
            if lit != state["fight"]:
                done = self._resolve(action, {**state, "fight": lit}, dice)
                return replace(
                    done, deltas=[StateDelta("set", FIGHT_TARGET, "", lit), *done.deltas]
                )
        if action.kind == "move":
            return self._move(action, state, dice)
        if action.kind in FREE_ACTIONS:
            return self._free(action, state)
        if action.kind == "attack":
            sent = knacks.pay_command(self, action, state)  # an animal companion (D-112)
            done = self._attack_variant(action, state, dice) or self._attack(action, state, dice)
            return replace(done, deltas=[*sent, *done.deltas]) if sent else done
        if action.kind == "pick_up" and not action.params.get("item"):
            return self._pick_up(action, state, dice)
        if action.kind in (*gear.FREE, "pick_up", "take_off", "put_on"):
            return gear.resolve(self, action, state)
        if action.kind == "pull_barb":
            return kit.pull_barb(action, state)
        if action.kind == "reel":
            return kit.reel(self, action, state, dice)
        if action.kind == "marbles":
            return equipment.marbles(self, action, state)
        if action.kind == "light":
            return lights.resolve(self, action, state, dice)
        if action.kind == "mend":
            return tools.mend(self, action, state, dice)
        if action.kind == "ride":
            return riding.resolve(self, action, state)
        if action.kind in ("buy", "sell"):
            self._outside_fight(action, state)
            return trade.resolve(self, action, state, dice)
        if action.kind in ("carry", "put_down"):
            return self._carry(action, state)
        if action.kind == "use_item":
            return self._use_item(action, state, dice)
        if action.kind == "identify":
            return arcana.identify(self, action, state, dice)
        if action.kind == "wait":
            return self._wait(action, state)
        if action.kind == "ability":
            return self._ability(action, state, dice)
        if action.kind == "cast":
            return casting.cast(self, action, state, dice)
        if action.kind == "prepare":
            return casting.prepare(self, action, state, dice)
        if action.kind == "break_free":
            return lasting.break_free(self, action, state, dice)
        if action.kind == "climb_on":
            return monsters.climb(self, action, state, dice)
        if action.kind == "learn_spell":
            return study.learn_spell(self, action, state, dice)
        if action.kind == "record_spell":
            return study.record_spell(self, action, state, dice)
        if action.kind == "learn_school":
            return study.learn_school(self, action, state, dice)
        if action.kind != "test":
            raise ValueError(f"unknown action kind {action.kind!r}")
        entities = state["entities"]
        char = entities[action.actor]
        name = entity_title(char) or action.actor
        params = action.params
        time = self._activity_time(action, state, params["time"]) if "time" in params else None
        skill = params.get("skill")
        if not isinstance(skill, str):
            raise IntentError("a test needs a skill or attribute")
        attribute, target = self._target(char, skill, name)
        boons, banes = _reasons(params, "boons"), _reasons(params, "banes")
        found, lacking, refusal = carry.item_effects(
            self.pack, char, skill, params.get("items"), params.get("meters")
        )
        if refusal is not None:  # issue #327: code, not the AI, judges what items do
            return Resolution(False, f"{name} can't: {refusal}", [], {"refused": True})
        boons, banes = [*boons, *found], [*banes, *lacking]
        opponent = params.get("opponent")
        if opponent is not None and not isinstance(opponent, dict):
            raise IntentError("the opponent must be an object")
        taken = (action.actor,)
        if opponent is not None:
            taken += (self._present(state, opponent.get("id"), "opponent", taken),)
            if (refused := self._unswayed(char, skill, entities[opponent["id"]])) is not None:
                return refused
            if hard := monsters.persuasion_bane(self, skill, entities[opponent["id"]]):
                banes.append(hard)  # D-109
        passive = params.get("passive") is True
        group = self._group(params.get("group"), state, taken, opponent, passive)
        taken += tuple(group)
        shared = (list(boons), list(banes))  # the scene's reasons, before help and conditions
        helper, helped = None, []
        if params.get("helper") is not None and not passive:  # no help on a passive roll
            helper = self._present(state, params["helper"], "helper", taken)
            boons.append(f"help from {entity_title(entities[helper]) or helper}")
            fight = state.get("fight")
            if fight:  # in a fight, helping uses up the helper's turn this round
                if helper in fight.get("reacted", []) or helper in fight.get("acted", []):
                    who = entity_title(entities[helper]) or helper
                    raise IntentError(f"{who} has already used their action this round")
                spent = {**fight, "reacted": [*fight.get("reacted", []), helper]}
                helped = [StateDelta("set", FIGHT_TARGET, "", spent)]
        banes += self._condition_banes(char, attribute, skill)
        if state.get("fight") and action.actor in state["fight"].get("pcs", []):
            boons += self._song(state, action.actor, False)
        boons += lasting.boons(char, skill)
        boons += treasure.item_boons(char, skill, records(state))  # D-135
        if params.get("finery") is True:  # decorated armor, once a session (D-140)
            fine = self._finery(char, attribute)
            if fine is None:
                raise IntentError(f"{name} wears nothing that gives a boon on {skill}")
            session = experience.this_session(char)
            if session.get(equipment.FINERY):
                raise IntentError(f"{name}'s {fine} has already given its boon this session")
            boons.append(fine)
            session[equipment.FINERY] = True
            helped = [*helped, StateDelta("set", action.actor, "session", session)]
        use = abilities.on_test(
            self.pack.abilities, char, params, skill, attribute, name, opposed=opponent is not None
        )
        boons += use.boons
        if use.armor_ease:  # one bane from worn armor goes for this roll (D-140)
            worn = [
                f"{n} {slot}" for n, slot, piece in self._worn_armor(char) if skill in piece.bane
            ]
            if not worn:
                raise IntentError(f"{name}'s armor gives no bane on {skill}")
            banes.remove(worn[0])
        helped += abilities.pay(action.actor, char, use.cost)
        if use.condition:
            helped.append(StateDelta("add", action.actor, "conditions", use.condition))
        if use.no_roll is not None:
            if group:
                raise IntentError(f"{use.no_roll.name} works for {name} alone, not a group")
            return self._no_roll(action, state, use, skill, name, helped, time, dice)

        def mine() -> D20Roll:
            return roll_under(target, boons, banes, dice, f"{skill} roll", by=action.actor)

        slip = [["Boon", r] for r in boons] + [["Bane", r] for r in banes]
        reasons = "".join(
            f"; {word}: {', '.join(items)}"
            for word, items in (("boons", boons), ("banes", banes))
            if items
        )
        details: JSON = {"skill": skill, "target": target, "boons": boons, "banes": banes}
        if use.used:
            details.update(abilities=abilities.record(use.used), ability_user=name)
            slip += [["Ability", f"{a.name} ({a.wp} WP)" if a.wp else a.name] for a in use.used]
        if use.instead_of:
            details["instead_of"] = use.instead_of
            slip.append(["Skill", f"{skill} instead of {use.instead_of}"])
        if use.condition:
            slip.append(["Condition", f"{name} becomes {use.condition}"])
        if helper:
            details["helper"] = helper
        if passive:
            details["passive"] = True
        theirs: D20Roll | None = None
        if opponent is None:
            roll = mine()
            success = roll.success
            summary = (
                f"{name} {'succeeds' if success else 'fails'} at {skill} "
                f"(rolled {roll.kept} against {target}{reasons})"
            )
            slip.append(["Roll", f"{roll.kept} against {target}"])
        else:
            roll, theirs, rerolls, oname, oskill, is_open = self._opposed(
                opponent, entities, mine, dice, found=records(state)
            )
            success = _wins(roll, theirs)
            details["opponent"] = {
                "id": opponent["id"],
                "skill": oskill,
                "target": theirs.target,
                "roll": theirs.kept,
                "banes": list(theirs.banes),
                "open": is_open,
                "rerolls": rerolls,
            }
            their_reasons = f"; banes: {', '.join(theirs.banes)}" if theirs.banes else ""
            summary = (
                f"{name} {'wins' if success else 'loses'} at {skill} against {oname}'s "
                f"{oskill}{' in an open roll' if is_open else ''} (rolled {roll.kept} "
                f"against {target}{reasons}; {oname} rolled {theirs.kept} against "
                f"{theirs.target}{their_reasons})"
            )
            slip += [["Bane", f"{oname}: {r}"] for r in theirs.banes]
            slip += [
                [name, f"{skill} {roll.kept} against {target}"],
                [oname, f"{oskill} {theirs.kept} against {theirs.target}"],
            ]
            if rerolls:
                slip.append(["Re-rolls", f"{rerolls}, after a tie in an open roll"])
        if group:
            rows = self._group_rolls(group, entities, skill, shared, theirs, dice, records(state))
            details["group"] = rows
            details["acting"] = group
            for row in rows:
                slip.extend(["Bane", f"{row['name']}: {reason}"] for reason in row["banes"])
                slip.append([row["name"], f"{skill} {row['roll']} against {row['target']}"])
            summary += "".join(
                f"; {r['name']} {'succeeds' if r['success'] else 'fails'} "
                f"(rolled {r['roll']} against {r['target']})"
                for r in rows
            )
            success, summary = _group_result(success, rows, summary)
        details.update(roll=roll.kept, dice=list(roll.dice), natural=roll.natural, slip=slip)
        if skill == self.pack.trade.skill and self.pack.money:  # haggling (issue #326)
            deal = trade.bargain(self, action.actor, params.get("trader"), success, roll.natural)
            helped = [*helped, StateDelta("set", action.actor, trade.BARGAIN, deal)]
        if time:
            unit, reason = time
            changes = _Changes(state)
            details.update(self._elapse(state, changes, ACTIVITY_TIME[unit], dice, action.actor))
            helped += changes.deltas
            summary += f". A {unit} passes because {reason}"
        return Resolution(success=success, summary=summary, deltas=helped, details=details)

    def _no_roll(
        self,
        action: Action,
        state: JSON,
        use: abilities.TestUse,
        skill: str,
        name: str,
        deltas: list[StateDelta],
        time: tuple[str, str] | None,
        dice: Dice,
    ) -> Resolution:
        """A test an ability makes succeed without a roll (D-093)."""
        ability = use.no_roll
        assert ability is not None
        details: JSON = {
            "skill": skill,
            "abilities": abilities.record(use.used),
            "ability_user": name,
            "no_roll": ability.name,
            "slip": [["Ability", f"{ability.name}: no roll needed"]],
        }
        summary = f"{name} succeeds at {skill} without a roll, using {ability.name}"
        if time:
            unit, reason = time
            changes = _Changes(state)
            details.update(self._elapse(state, changes, ACTIVITY_TIME[unit], dice, action.actor))
            deltas = [*deltas, *changes.deltas]
            summary += f". A {unit} passes because {reason}"
        return Resolution(True, summary, deltas, details)

    def _ability(self, action: Action, state: JSON, dice: Dice) -> Resolution:
        """An ability used on its own: the GM tells what it reveals, or prey is marked
        (D-093)."""
        char = state["entities"][action.actor]
        name = entity_title(char) or action.actor
        (ability,) = abilities.pick(self.pack.abilities, char, [action.params.get("name")], name)
        if reason := self._ability_reason(action.actor, ability, state):
            raise IntentError(reason)
        cost, reach, instrument = self._song_gear(char, ability, action.params.get("item"))
        if short := abilities.wp_short(char, cost, ability.name):
            raise IntentError(short)
        deltas = abilities.pay(action.actor, char, cost)
        details: JSON = {
            "abilities": abilities.record([ability]),
            "ability_user": name,
            "own_ability": True,
        }
        slip = [["Ability", f"{ability.name} ({cost} WP)" if cost else ability.name]]
        if instrument:
            slip.append(["Instrument", instrument])
        summary = f"{name} uses {ability.name}"
        success = True
        fight = state.get("fight")
        if ability.effect in ("rally_cry", "inspire", "frenzy") and not fight:
            raise IntentError(f"{ability.name} is used only in a fight")
        if ability.effect == "rally_cry":
            for pc in fight["pcs"]:
                held = state["entities"].get(pc, {}).get("conditions") or []
                if pc != action.actor and held:
                    deltas.append(StateDelta("remove", pc, "conditions", held[0]))
                    who = entity_title(state["entities"][pc]) or pc
                    summary += f"; {who} is no longer {held[0]}"
        elif ability.effect == "inspire":
            on = action.params.get("target") or "allies"
            if on not in ("allies", "foes"):
                raise IntentError(f"{ability.name} is for allies or foes")
            song = {"by": action.actor, "on": on, "round": fight["round"], "name": ability.name}
            if reach:
                song["reach"] = reach
            deltas.append(StateDelta("set", FIGHT_TARGET, "", {**fight, "song": song}))
            summary += " and " + (
                "lifts every ally until their next turn"
                if on == "allies"
                else "throws every foe off until their next turn"
            )
        elif ability.effect == "frenzy":
            deltas.append(StateDelta("set", action.actor, "frenzy", ability.name))
            if ability.condition and ability.condition not in char.get("conditions", []):
                deltas.append(StateDelta("add", action.actor, "conditions", ability.condition))
            summary += " and fights on in a frenzy"
        elif ability.effect in abilities.AT_ROUND:  # paid as the next round's cards are dealt
            readied = [*dict.fromkeys([*char.get("ready", []), ability.name])]
            deltas = [StateDelta("set", action.actor, "ready", readied)]
            details["free_ability"] = True
            summary += " when the next round begins"
        elif ability.effect == "water_safe":
            if not char.get("in_water"):
                raise IntentError(f"{ability.name} is used in the water")
            deltas.append(StateDelta("set", action.actor, perils.SAFE, True))
            details["free_ability"] = True
            summary += " and is safe from the water this round"
        elif ability.effect in ("animal_companion", "disguise"):
            target = action.params.get("target")
            if ability.effect == "disguise" and target is None and char.get(knacks.DISGUISE):
                deltas = [StateDelta("set", action.actor, knacks.DISGUISE, None)]
                summary = f"{name} drops the disguise"
            else:
                made = (
                    knacks.befriend if ability.effect == "animal_companion" else knacks.disguise
                )(self, ability, action.actor, state, target)
                deltas += made["deltas"]
                summary += made["summary"]
                changes = _Changes(state)
                details.update(self._elapse(state, changes, STRETCH, dice, action.actor))
                deltas += changes.deltas
        elif ability.effect == "warden":  # a free blow at the next foe to come in (D-140)
            weapon = self._weapon(char)
            if not fight or weapon is None or not weapon.long:
                raise IntentError(f"{ability.name} needs a long weapon in hand, in a fight")
            if ability.skills and weapon.skill not in ability.skills:
                raise IntentError(f"{ability.name} works only with {', '.join(ability.skills)}")
            deltas = [StateDelta("set", action.actor, abilities.WARDING, ability.name)]
            details["free_ability"] = True
            summary += " and stands guard: the next foe to step into reach is struck"
        elif ability.effect == "spur":  # the mount runs its movement again (D-140)
            animal, meters = riding.mount(self, char), riding.movement(self, char)
            if not fight or animal is None or not animal.trained or not meters:
                raise IntentError(f"{ability.name} needs a combat-trained mount, in a fight")
            self._once(fight, action.actor, ability.name)
            details.update(free_ability=True, spurred=meters, once=ability.name)
            summary += f": the mount may run {meters} m more this turn"
        elif ability.effect == "order":  # a boon on an ally's next attack (D-140)
            ally = action.params.get("target")
            if not fight or ally == action.actor or ally not in fight.get("pcs", []):
                raise IntentError(f"{ability.name} orders another of the party in a fight")
            deltas.append(StateDelta("set", ally, abilities.ORDERED, ability.name))
            details["free_ability"] = True
            ally_name = entity_title(state["entities"][ally]) or ally
            summary += f": {ally_name} gets a boon on their next attack"
        elif ability.effect == "mark_prey":
            prey = action.params.get("target")
            present = (state.get("scene") or {}).get("present", [])
            if prey not in state["entities"] or prey not in present or prey == action.actor:
                raise IntentError(f"{ability.name} needs a creature present to mark")
            deltas.append(
                StateDelta("set", action.actor, "prey", {"id": prey, "at": state.get("clock", 0)})
            )
            summary += f" and marks {entity_title(state['entities'][prey]) or prey} as prey"
        elif ability.roll is not None:
            skill = ability.roll
            attribute, target = self._target(char, skill, name)
            banes = self._condition_banes(char, attribute, skill)
            roll = roll_under(
                target,
                treasure.item_boons(char, skill, records(state)),
                banes,
                dice,
                f"{skill} roll",
                by=action.actor,
            )
            success = roll.success
            slip += [["Bane", b] for b in banes]
            slip.append(["Roll", f"{roll.kept} against {target}"])
            details.update(
                skill=skill,
                target=target,
                boons=[],
                banes=banes,
                roll=roll.kept,
                dice=list(roll.dice),
                natural=roll.natural,
            )
            summary += f" and {'succeeds' if success else 'fails'} at {skill}"
            summary += f" (rolled {roll.kept} against {target})"
        if question := action.params.get("question"):
            details["question"] = str(question)
        details["slip"] = slip
        details["gm_tells"] = ability.effect in ("gm", "far_shot") and success
        return Resolution(success, summary, deltas, details)

    def _ability_reason(self, actor: str, ability: abilities.Ability, state: JSON) -> str:
        """Why ``actor`` can't use ``ability`` on its own now, or ``""``."""
        char = state["entities"][actor]
        if reason := abilities.not_built(ability):
            return reason
        if ability.effect not in abilities.OWN_ACTION:
            return f"{ability.name} is used on a roll, not on its own."
        if ability.effect == "water_safe" and not char.get("in_water"):
            return f"{ability.name} is used in the water."
        return abilities.wp_short(char, self._song_gear(char, ability)[0], ability.name)

    def _on_own(self, eid: str, chars: Any, state: JSON) -> bool:
        """No other player character or companion, alive, is here with ``eid`` (the solo
        rules, D-108). ``chars`` gives each entity's current sheet."""
        party = state.get("party") or []
        for other in (state.get("scene") or {}).get("present", []):
            if other == eid or other not in state["entities"]:
                continue
            sheet = chars[other]
            if (other in party or sheet.get("companion") is True) and not sheet.get("dead"):
                return False
        return True

    def _fits_alone(self, ability: abilities.Ability, eid: str, chars: Any, state: JSON) -> bool:
        return ability.when != "alone" or self._on_own(eid, chars, state)

    def _lone_cards(self, pcs: list[str], chars: Any, state: JSON) -> dict[str, int]:
        """Two cards a round for each player character an ``extra_card`` ability fits."""
        return {
            pc: 2
            for pc in pcs
            if pc in state["entities"]
            and any(
                a.effect == "extra_card" and self._fits_alone(a, pc, chars, state)
                for a in abilities.held(self.pack.abilities, chars[pc])
            )
        }

    def _song_gear(
        self, char: JSON, ability: abilities.Ability, item: object = None
    ) -> tuple[int, int, str | None]:
        """An ``inspire`` ability's WP cost and reach with a carried instrument (an item with
        ``inspire_wp`` or ``inspire_reach``): the one named, else the cheapest, then the
        farthest. Other abilities cost their WP."""
        if ability.effect != "inspire":
            return ability.wp, ability.reach, None
        held = char.get("items") if isinstance(char.get("items"), dict) else {}
        gear = [
            (k, r)
            for k, n in held.items()
            if type(n) is int
            and n > 0
            and (r := self.pack.items.get(k)) is not None
            and (r.inspire_wp is not None or r.inspire_reach)
        ]
        if item is not None:
            gear = [(k, r) for k, r in gear if k.lower() == str(item).lower()]
            if not gear:
                raise IntentError(f"{entity_title(char) or 'The singer'} carries no {item}")
        options = [(ability.wp, ability.reach, None)] if item is None else []
        for name, rule in gear:
            cost = ability.wp if rule.inspire_wp is None else min(ability.wp, rule.inspire_wp)
            reach = max(ability.reach, rule.inspire_reach) if ability.reach else 0
            options.append((cost, reach, name))
        return min(options, key=lambda o: (o[0], -(o[1] or 10**9)))

    def _unswayed(self, char: JSON, skill: str, other: JSON) -> Resolution | None:
        """A failed roll without dice when the skill is the pack's persuasion and the other
        side is a monster whose sheet doesn't say it can be persuaded (issue #201)."""
        rules = self.pack.npc
        if rules is None or skill != rules.persuasion:
            return None
        sway = other.get("persuadable")
        if sway is not False and (other.get("creature") != "monster" or sway in (True, "bane")):
            return None
        name, oname = entity_title(char) or "The character", entity_title(other) or "the monster"
        what = "a monster" if other.get("creature") == "monster" else "beyond words"
        why = f"{oname} is {what} and can't be persuaded"
        return Resolution(
            False,
            f"{name} can't sway {oname} with {skill}: {why}, so there is no roll",
            details={"skill": skill, "refused": why, "slip": [["No roll", why]]},
        )

    def _group(
        self,
        raw: object,
        state: JSON,
        taken: tuple[str, ...],
        opponent: JSON | None,
        passive: bool,
    ) -> list[str]:
        """The other player characters who make the attempt together with the actor."""
        if raw is None or raw == []:
            return []
        if not isinstance(raw, list):
            raise IntentError("the group must be a list of IDs")
        if state.get("fight"):
            raise IntentError("a group roll is not for fights")
        if passive:
            raise IntentError("on a passive roll each character rolls on their own")
        if opponent is not None and opponent.get("open") is True:
            raise IntentError("a group roll can't be an open roll")
        party = state.get("party") or []
        group: list[str] = []
        for eid in raw:
            self._present(state, eid, "group member", (*taken, *group))
            if eid not in party:
                raise IntentError(f"{eid!r} isn't a player character")
            if (reason := self.cannot_act(Action("test", eid), state)) is not None:
                raise IntentError(reason)  # dead, or at 0 HP and not rallied
            group.append(eid)
        return group

    def _group_rolls(
        self,
        group: list[str],
        entities: JSON,
        skill: str,
        shared: tuple[list[str], list[str]],
        theirs: D20Roll | None,
        dice: Dice,
        found: Mapping[str, JSON] | None = None,
    ) -> list[JSON]:
        """Each group member rolls the same skill with the scene's boons and banes and their
        own conditions; against an opponent, each must beat the opponent's one roll."""
        rows = []
        for eid in group:
            char = entities[eid]
            name = entity_title(char) or eid
            attribute, target = self._target(char, skill, name)
            banes = self._condition_banes(char, attribute, skill)
            boons = [*shared[0], *treasure.item_boons(char, skill, found or {})]  # D-137
            roll = roll_under(
                target, boons, [*shared[1], *banes], dice, f"{name} {skill} roll", by=eid
            )
            ok = roll.success if theirs is None else _wins(roll, theirs)
            rows.append(
                {
                    "id": eid,
                    "name": name,
                    "target": target,
                    "roll": roll.kept,
                    "success": ok,
                    "banes": banes,
                }
            )
        return rows

    def _opposed(
        self,
        opponent: JSON,
        entities: JSON,
        mine: Callable[[], D20Roll],
        dice: Dice,
        chance: int | None = None,
        found: Mapping[str, JSON] | None = None,
    ) -> tuple[D20Roll, D20Roll, int, str, str, bool]:
        """Roll both sides; in an open roll, again while they tie. ``chance`` fixes the
        opponent's number instead of reading it from their sheet."""
        oid, oskill = opponent["id"], opponent.get("skill")
        if not isinstance(oskill, str):
            raise IntentError("the opponent needs a skill or attribute")
        char = entities[oid]
        oname = entity_title(char) or oid
        attribute, target = self._target(char, oskill, oname, npc=True)
        target = target if chance is None else chance
        banes = self._condition_banes(char, attribute, oskill)
        is_open = opponent.get("open") is True
        rerolls = -1
        while True:
            roll = mine()
            boons = treasure.item_boons(char, oskill, found or {})  # D-137
            theirs = roll_under(target, boons, banes, dice, f"{oname} {oskill} roll", by=oid)
            rerolls += 1
            if not (is_open and _ties(roll, theirs)):
                return roll, theirs, rerolls, oname, oskill, is_open

    def choices(self, action: Action, resolution: Resolution, state: JSON) -> list[Choice]:
        """Push, under the player's own failed roll that isn't a natural 20."""
        action = self._potion_cast(action, state)  # a spell potion is a cast
        if action.kind in ("end_session", "train"):
            return experience.choices(self, resolution, state)
        if action.kind == "fear":
            return fear.choices(self, resolution, state)
        details = resolution.details
        if action.kind in ("attack", "escape"):
            return self._attack_choices(action, details, state)
        if action.kind == "cast":
            return casting.choices(self, action, resolution, state)
        if action.kind == "npc_cast":
            return answers.choices(self, resolution, state)
        if action.kind != "test" or "pushed" in details or "roll" not in details:
            return []
        if details.get("passive"):
            return []  # a roll the GM called for can't be pushed (issue #201)
        if _rolled(details["target"], details["roll"]).success:
            return []  # won, or lost an opposed roll with a success: nothing to push
        if details["natural"] == NATURAL_FAILURE:
            return []
        return self._push_choice(action, state)

    def _push_choice(self, action: Action, state: JSON) -> list[Choice]:
        """The Push choice and its condition or resource cost."""
        char = state["entities"][action.actor]
        free = [c for c in self.pack.conditions if c not in char.get("conditions", [])]
        if not free:
            if self.pack.rest is None:
                return []
            resource, cost = self._last_push_cost(char)
            return [Choice("push", "Push", f"Roll again once, spending {cost} {resource.upper()}.")]
        spare = tuple(
            (f"{ABILITY}{a.name}", f"{a.name}: no condition, {a.wp} WP")
            for a in self._free_pushes(action.actor, char, state)
        )
        return [
            Choice(
                id="push",
                label="Push",
                hint="Roll again; the new roll stands. Costs a condition"
                + (" or WP." if spare else "."),
                options=(
                    *((c, f"{c.capitalize()}: {self.pack.conditions[c]} rolls") for c in free),
                    *spare,
                ),
            )
        ]

    def _free_pushes(self, actor: str, char: JSON, state: JSON) -> list[abilities.Ability]:
        """The ``free_push`` abilities that fit now and that the character can pay for."""
        return [
            a
            for a in abilities.held(self.pack.abilities, char)
            if a.effect == "free_push"
            and self._fits_alone(a, actor, state["entities"], state)
            and not abilities.wp_short(char, a.wp, a.name)
        ]

    def _last_push_cost(self, char: JSON) -> tuple[str, int]:
        rules = self.pack.rest
        assert rules is not None
        wp = char.get("wp", 0)
        return ("wp", min(wp, rules.push_wp)) if wp else ("hp", rules.push_hp)

    def _pay_push(
        self, actor: str, pick: Pick, offered: Choice, state: JSON
    ) -> tuple[list[StateDelta], JSON, str, list[JSON]]:
        pushed: JSON = {}  # a button press is enough: no reason is asked (D-170)
        harm: list[JSON] = []
        if offered.options:
            if pick.option not in dict(offered.options):
                raise IntentError(f"{pick.option!r} isn't a condition you can take")
            if pick.option.startswith(ABILITY):  # a push without a condition (D-108)
                char = state["entities"][actor]
                ability = self.pack.abilities[pick.option.removeprefix(ABILITY)]
                pushed.update(resource="wp", cost=ability.wp, ability=ability.name)
                return (
                    abilities.pay(actor, char, ability.wp),
                    pushed,
                    f"using {ability.name} ({ability.wp} WP)",
                    harm,
                )
            return (
                [StateDelta("add", actor, "conditions", pick.option)],
                {**pushed, "condition": pick.option},
                f"becoming {pick.option}",
                harm,
            )
        if pick.option is not None:
            raise IntentError("this push spends a resource")
        changes = _Changes(state)
        char = changes[actor]
        resource, cost = self._last_push_cost(char)
        if resource == "wp":
            changes.set(actor, "wp", char["wp"] - cost)
        else:
            self._hurt(changes, actor, cost, True, True, harm)
        pushed.update(resource=resource, cost=cost, down=char["hp"] == 0)
        return changes.deltas, pushed, f"spending {cost} {resource.upper()}", harm

    def _attack_choices(self, action: Action, details: JSON, state: JSON) -> list[Choice]:
        """After a hit: the critical hit's pick, and a shove when the rules allow one. After a
        failed attack or topple that isn't a natural 20: Push."""
        if (details.get("pushed") or {}).get("down"):
            return []
        if details.get("crit_pick") == "crit_damage":
            return []  # Double dice stands in for Continue, which ends the pauses (D-163)
        if "maneuver" in details:  # push only if the player's own roll failed (D-038)
            own = _rolled(details["target"], details["roll"]).success
            if own or "pushed" in details or details["natural"] == NATURAL_FAILURE:
                return []
            return self._push_choice(action, state)
        if "foe" not in details or "variant" in details:
            return []
        if not details["attack"]["hit"]:
            if (
                "pushed" in details
                or details.get("defended")
                or details.get("natural") == NATURAL_FAILURE
            ):
                return []
            return self._push_choice(action, state)
        out: list[Choice] = []
        chars = state["entities"]
        weapon = self._struck_with(chars[action.actor], details)
        if details.get("crit"):
            fight = state.get("fight") or {}
            others = tuple(
                (f, entity_title(chars[f]) or f)
                for f in self._foes_up(state)
                if f != details["foe"]
                and fights.distance(fight, f, action.actor) <= self._reach(weapon)
                and not maneuvers.partner(state, action.actor)[0]
            )
            if not others and _felled(details):
                return []  # the doubled dice already felled the foe: nothing left to pick
            out += [
                Choice(
                    "crit_damage",
                    "Double dice",
                    "Keep the doubled weapon dice already rolled.",
                    default=True,
                ),
                Choice(
                    "crit_attack",
                    "Extra attack",
                    "A free attack on another foe within reach.",
                    options=others,
                    enabled=bool(others) and "ranged" not in details,
                    reason="A shot gives no extra attack."
                    if "ranged" in details
                    else "No other foe is within reach.",
                ),
                Choice(
                    "crit_armor",
                    "Ignore armor",
                    "The blow goes straight through the foe's armor.",
                    enabled=bool(weapon and weapon.piercing and not details.get("no_harm")),
                    reason="This blow does no harm."
                    if details.get("no_harm")
                    else "Only a piercing weapon can ignore armor.",
                ),
            ]
        if (
            "shoved" not in details
            and "ranged" not in details
            and not _felled(details)  # nobody left standing to shove (#562)
            and self._can_shove(state, action.actor, details["foe"])
            and not (
                maneuvers.partner(state, action.actor)[0]
                or maneuvers.partner(state, details["foe"])[0]
            )
        ):
            out.append(
                Choice(
                    "shove",
                    "Shove",
                    "Push the foe 2 m. No free attacks.",
                    options=(
                        ("farther", "Farther away"),
                        ("same", "To the side"),
                        ("closer", "Closer"),
                    ),
                )
            )
        return out

    def choose(
        self, action: Action, resolution: Resolution, pick: Pick, state: JSON, dice: Dice
    ) -> Resolution:
        action = self._potion_cast(action, state)  # a spell potion is a cast
        if action.kind in ("end_session", "train"):
            return experience.choose(self, action, resolution, pick, state, dice)
        chosen = self._choose(action, resolution, pick, state, dice)
        return experience.on_roll(self, action, state, _setback(chosen, state))

    def _choose(
        self, action: Action, resolution: Resolution, pick: Pick, state: JSON, dice: Dice
    ) -> Resolution:
        if action.kind == "fear":
            return fear.continue_fear(self, resolution, state, dice, pick)
        if action.kind == "cast":
            return casting.choose(self, action, resolution, pick, state, dice)
        if action.kind == "npc_cast":
            return answers.choose(self, action, resolution, pick, state, dice)
        offered = self.choices(action, resolution, state)
        if (
            action.kind in ("attack", "escape")
            and pick.choice == "push"
            and offered
            and offered[0].id == "push"
        ):
            return self._push_attack(action, resolution, pick, state, dice, offered[0])
        if (
            offered
            and action.kind == "attack"
            and pick.choice in dict.fromkeys(c.id for c in offered)
        ):
            if pick.choice == "shove":
                return self._shove(resolution, state, pick.option, action.actor)
            return self._crit(action, resolution, pick, state, dice)
        if not offered or offered[0].id != "push" or pick.choice != "push":
            raise IntentError(f"no choice {pick.choice!r} now")
        paid, pushed, cost, harm = self._pay_push(action.actor, pick, offered[0], state)
        details = resolution.details
        entities = state["entities"]
        name = entity_title(entities[action.actor]) or action.actor
        skill, target = details["skill"], details["target"]
        boons, banes = details["boons"], details["banes"]
        first = details["roll"]
        roll = roll_under(target, boons, banes, dice, f"{skill} push", by=action.actor)
        slip = [*details["slip"], ["Pushed", _push_label(pushed)]]
        new: JSON = {"pushed": {**pushed, "first_roll": first}}
        if harm:
            new["harm"] = [*details.get("harm", []), *harm]
        theirs_json = details.get("opponent")
        if theirs_json is None:
            success = roll.success
            outcome = "succeeds" if success else "fails"
            slip.append(["Re-roll", f"{roll.kept} against {target}"])
        else:
            oname = entity_title(entities[theirs_json["id"]]) or theirs_json["id"]
            theirs = _rolled(theirs_json["target"], theirs_json["roll"])
            rerolls = 0
            while theirs_json["open"] and _ties(roll, theirs):
                rerolls += 1
                roll = roll_under(target, boons, banes, dice, f"{skill} roll", by=action.actor)
                found = records(state)  # the opponent keeps a held find's boon (D-137)
                held = treasure.item_boons(entities[theirs_json["id"]], theirs_json["skill"], found)
                theirs = roll_under(
                    theirs.target,
                    held,
                    theirs_json["banes"],
                    dice,
                    f"{oname} roll",
                    by=theirs_json["id"],
                )
            success = _wins(roll, theirs)
            outcome = f"{'wins' if success else 'loses'} against {oname}"
            slip.append(["Re-roll", f"{skill} {roll.kept} against {target}"])
            if rerolls:
                slip.append([oname, f"{theirs.kept} against {theirs.target} after a tie"])
                new["opponent"] = {**theirs_json, "roll": theirs.kept}
        summary = (
            f"{resolution.summary}. {name} pushes the roll, {cost}, "
            f"and re-rolls: {outcome} (rolled {roll.kept} against {target}). "
            "The pushed result stands"
        )
        if details.get("group"):  # the others' rolls stand; one failure still fails them all
            if all(r["success"] for r in details["group"]) and success:
                summary += ". With the pushed roll the whole group gets through"
            else:
                success, summary = _group_result(success, details["group"], summary)
        new.update(roll=roll.kept, dice=list(roll.dice), natural=roll.natural, slip=slip)
        deltas = [*resolution.deltas, *paid]
        return Resolution(success, summary, deltas, {**details, **new})

    def decline_choice(
        self, action: Action, resolution: Resolution, state: JSON, dice: Dice
    ) -> Resolution | None:
        action = self._potion_cast(action, state)  # a spell potion is a cast
        if action.kind == "fear" and "fear_pending" in resolution.details:
            return _setback(fear.continue_fear(self, resolution, state, dice), state)
        if action.kind == "npc_cast" and answers.ANSWER in resolution.details:
            return _setback(answers.choose(self, action, resolution, None, state, dice), state)
        if action.kind in ("end_session", "train"):
            return experience.decline(self, action, resolution, state, dice)
        return None

    def resolve_compelled(self, action: Action, state: JSON, dice: Dice) -> Resolution | None:
        return fear.compelled_turn(self, action, state, dice)

    def _push_attack(
        self,
        action: Action,
        resolution: Resolution,
        pick: Pick,
        state: JSON,
        dice: Dice,
        offered: Choice,
    ) -> Resolution:
        """Push a failed attack or topple: take the condition and make the attack once more.
        The new result stands."""
        paid, pushed, cost, push_harm = self._pay_push(action.actor, pick, offered, state)
        for delta in reversed(resolution.deltas):  # the first try may have closed in
            if delta.target == FIGHT_TARGET and isinstance(delta.value, dict):
                state = {**state, "fight": delta.value}
                break
        name = entity_title(state["entities"][action.actor]) or action.actor
        if "maneuver" in resolution.details:
            topped = self._push_topple(resolution, state, dice, name, pushed, cost)
            harm = [*topped.details.get("harm", []), *push_harm]
            return replace(
                topped, deltas=[*topped.deltas, *paid], details={**topped.details, "harm": harm}
            )
        again = self._attack(action, state, dice, again=True)
        hurt = {d.path: d.value for d in again.deltas if d.op == "set" and d.target == action.actor}
        if hurt:  # a counterattack on the retry: pay the push on top of it, keeping both losses
            me = {**state["entities"][action.actor], **hurt}
            after = {**state, "entities": {**state["entities"], action.actor: me}}
            paid, pushed, cost, push_harm = self._pay_push(action.actor, pick, offered, after)
        summary = (
            f"{resolution.summary}. {name} pushes the roll, {cost}, "
            f"and tries again: {again.summary}. The pushed result stands"
        )
        deltas = [
            *resolution.deltas,
            *again.deltas,
            *paid,
        ]
        slip = [*resolution.details["slip"], ["Pushed", _push_label(pushed)]]
        # Keep what the turn had already added (earlier foes' attacks and harm), and replace
        # the player's own attack result.
        harm = [*resolution.details.get("harm", []), *again.details.get("harm", []), *push_harm]
        details = {
            **resolution.details,
            **again.details,
            "harm": harm,
            "pushed": pushed,
            "first_try": resolution.summary,
            "slip": [*slip, *again.details["slip"]],
        }
        return Resolution(again.success, summary, deltas, details)

    def _push_topple(
        self,
        resolution: Resolution,
        state: JSON,
        dice: Dice,
        name: str,
        pushed: JSON,
        cost: str,
    ) -> Resolution:
        """Push an opposed maneuver against the foe's original roll (D-038)."""
        d = resolution.details
        move, actor, target = d["maneuver"], d["maneuver_actor"], d["foe"]
        roll = roll_under(
            d["target"], d["boons"], d["banes"], dice, f"{d['skill']} {move} push", by=actor
        )
        theirs = _rolled(d["foe_roll"]["target"], d["foe_roll"]["roll"])
        won = _wins(roll, theirs)
        deltas = list(resolution.deltas)
        if won:
            fight = state["fight"]
            for delta in reversed(resolution.deltas):  # the first try may have closed in
                if delta.target == FIGHT_TARGET and isinstance(delta.value, dict):
                    fight = delta.value
                    break
            deltas.extend(maneuvers.effect(move, fight, actor, target, state["entities"][target]))
        slip = [
            *d["slip"],
            ["Pushed", _push_label(pushed)],
            ["Re-roll", f"{d['skill']} {roll.kept} against {d['target']}"],
        ]
        word = maneuvers.VERBS[move][not won]
        foe_name = entity_title(state["entities"][target]) or target
        summary = (
            f"{resolution.summary}. {name} pushes the roll, {cost}, "
            f"and tries again: {name} {word} {foe_name}. The pushed result stands"
        )
        new = {
            move: won,
            "pushed": pushed,
            "roll": roll.kept,
            "natural": roll.natural,
            "slip": slip,
        }
        return Resolution(won, summary, deltas, {**d, **new})

    def _first_fight(self, changes: _Changes, foe: Foe, dice: Dice) -> None:
        """Give a character its fight numbers, once. Characters that have them keep them.

        A kind from the pack copies its foe sheet (D-054). A pack with foe sheets never uses
        danger words: a foe the AI gave no kind, or one the pack lacks, gets the pack's first
        sheet that isn't a monster, its ordinary person (D-062). Only a pack without foe
        sheets still gives the stopgap numbers of a danger word (D-033).
        """
        char = changes[foe.id]
        if "attack" in char or "foe_kind" in char:
            return
        kind = foe.kind or ""
        if self.pack.foes and kind not in self.pack.foes:
            fallback = next(k for k, s in self.pack.foes.items() if s.creature != "monster")
            logger.warning("no foe sheet %r for %r; using %r", foe.kind, foe.id, fallback)
            kind = fallback
        sheet = self.pack.foes.get(kind)
        if sheet is not None:
            self._copy_sheet(changes, foe.id, kind, sheet)
            return
        word = foe.danger if foe.danger in DANGER else DEFAULT_DANGER
        danger = DANGER[word]
        low, high = danger.hp
        (roll,) = dice.roll(1, high - low + 1, label=f"{changes.name(foe.id)} HP")
        hp = low + roll - 1
        changes.set(foe.id, "hp", hp)
        changes.set(foe.id, "max_hp", hp)
        changes.set(foe.id, "attack", danger.attack)
        changes.set(foe.id, "damage", danger.damage)
        changes.set(foe.id, "danger", word)
        if foe.creature in CREATURE_WORDS:
            changes.set(foe.id, "creature", foe.creature)

    @staticmethod
    def _copy_sheet(changes: _Changes, eid: str, kind: str, sheet: FoeSheet) -> None:
        """Copy a foe sheet onto a new foe. The sheet, not the AI, sets the creature word."""
        values: JSON = {
            "foe_kind": kind,
            "creature": sheet.creature,
            "hp": sheet.hp,
            "max_hp": sheet.hp,
            **sheet.attributes,
            "skills": dict(sheet.skills),
            "damage_bonus": sheet.damage_bonus,
        }
        if sheet.wp is not None:
            values.update(wp=sheet.wp, max_wp=sheet.wp)
        optional = {
            "weapon": sheet.weapon,
            "armor": sheet.armor,
            "helmet": sheet.helmet,
            "movement": sheet.movement,
            "persuadable": sheet.persuadable,
            "nature": list(sheet.nature) or None,
            "abilities": list(sheet.abilities) or None,
            "spells": list(sheet.spells) or None,
            "natural_armor": sheet.natural_armor or None,
            "resist": list(sheet.resist) or None,
            "immune": list(sheet.immune) or None,
            "ferocity": sheet.ferocity,
            "size": sheet.size,
            "peacekeeper": sheet.peacekeeper or None,
            "never_breaks": sheet.never_breaks or None,
            "leader": sheet.leader or None,
            "aim": sheet.aim,
            "fearless": sheet.fearless or None,
            "cowardly": sheet.cowardly or None,
            "sunlight": sheet.sunlight,
            "harmed_by": list(sheet.harmed_by) or None,
            "returns": sheet.returns or None,
            "high_spot": list(sheet.high_spot) if sheet.high_spot else None,
            "fly": sheet.fly,
            "airborne": sheet.airborne or None,
            "swim": sheet.swim or None,
        }
        if sheet.flock:  # a swarm: each member's HP, Ferocity as many as are up (D-109)
            values.update(hp=sheet.hp * sheet.flock, max_hp=sheet.hp * sheet.flock)
            optional.update(flock_hp=sheet.hp, ferocity=sheet.flock)
        values.update({k: v for k, v in optional.items() if v is not None})
        for path, value in values.items():
            changes.set(eid, path, value)

    def resolve_attacks(
        self,
        action: Action,
        resolution: Resolution | None,
        state: JSON,
        dice: Dice,
        phase: str = "after",
    ) -> Resolution:
        action = self._potion_cast(action, state)  # a spell potion is a cast
        return self._attacks(action, resolution, state, dice, ask=False, phase=phase)[0]

    def defence_choices(
        self,
        action: Action,
        resolution: Resolution,
        state: JSON,
        dice: Dice,
        phase: str = "after",
    ) -> list[Choice]:
        """Parry, Dodge and Take it, if the next foe's attack hits and has no answer yet.

        Plays the attacks on ``dice`` up to that hit; the caller passes a copy (D-035).
        """
        action = self._potion_cast(action, state)  # a spell potion is a cast
        pending = self._attacks(action, resolution, state, dice, ask=True, phase=phase)[1]
        if pending is None:
            return []
        offered = self._defence_offer(pending, action, state)
        return [replace(c, heroes=c.heroes or (pending["target"],)) for c in offered]

    def _defence_offer(self, pending: JSON, action: Action, state: JSON) -> list[Choice]:
        if pending["kind"] == "card":  # a surprise attack (D-047)
            return [
                Choice(
                    "card",
                    "Pick a card",
                    f"Surprise! {pending['name']} picks any initiative card for this first "
                    "round; the lower the card, the sooner they act.",
                    options=tuple((str(n), str(n)) for n in pending["free"]),
                )
            ]
        if pending["kind"] == "step":
            return [self._step_choice(pending)]
        if pending["kind"] != "defence":
            return []
        char, attacker = pending["defender"], pending["attacker"]
        parries = equipment.parries(self, char)
        if pending.get("shot"):  # only a shield stops a shot (issue #339)
            parries = {
                k: w for k, w in parries.items() if k == char.get("shield") and not w.no_shot_parry
            }
        weapon = next(iter(parries.values()), None)
        who = entity_title(char) or "The character"
        # Say who is hit when it isn't the character whose turn it is (D-045).
        mine = entity_title(state["entities"][action.actor]) or action.actor
        whom = "" if who == mine else f"{attacker} goes for {who}. "
        spent = pending.get("unavailable", "")
        no_parry = spent or self._parry_reason(char, who)
        if pending.get("no_parry") and not no_parry:
            no_parry = f"{attacker}'s attack can be dodged, not parried."
        if pending.get("shot") and not parries and not no_parry:
            what = "attack" if pending.get("shield_only") else "shot"
            no_parry = f"Only a shield can parry {attacker}'s {what}."
        dodge = not spent and bool(self.pack.evade_skill) and not pending.get("no_dodge")
        no_dodge = spent or (
            f"{attacker}'s attack can't be dodged."
            if pending.get("no_dodge")
            else "This rules pack has no dodge rule."
        )
        crit = " A critical hit: only a 1 stops it." if pending["crit"] else ""
        # A move the rules can never accept in this pause is not offered (issue #619).
        parry_shown = not spent and not pending.get("no_parry")
        dodge_shown = not spent and not pending.get("no_dodge") and bool(self.pack.evade_skill)
        offered = [
            Choice(
                "parry",
                "Parry",
                f"{whom}Roll {weapon.skill if weapon else 'the weapon skill'} "
                "to turn the blow aside." + crit,
                options=tuple((item, item) for item in parries) if len(parries) > 1 else (),
                enabled=not no_parry,
                reason=no_parry,
            ),
            Choice(
                "dodge",
                "Dodge",
                f"{whom}Roll {self.pack.evade_skill} to get out of the way.{crit}",
                enabled=dodge,
                reason=no_dodge,
            ),
        ]
        offered = [
            c
            for c in offered
            if (c.id == "parry" and parry_shown) or (c.id == "dodge" and dodge_shown)
        ]
        return [
            *offered,
            *self._ability_defences(pending, state, whom),
            *(
                Choice(
                    c["id"],
                    c["label"],
                    c["hint"],
                    options=c["options"],
                    enabled=not c["reason"],
                    reason=c["reason"],
                )
                for c in lasting.protect_choices(
                    self, char, pending["target"], state, whom, bool(pending.get("magic"))
                )
            ),
            *(self._sacrifice_choice(char, pending, whom, no_parry) if parry_shown else []),
            Choice(
                "take",
                "Take it",
                # The attacker is named here once, so the pause always says whose blow it is.
                f"{whom}{spent + ' ' if spent else ''}Let "
                + (f"{attacker}'s blow land." if not whom else "the blow land."),
                default=True,
            ),
        ]

    def _sacrifice_choice(self, char: JSON, pending: JSON, whom: str, why: str) -> list[Choice]:
        """Block the blow for sure with a shield that breaks doing it (D-140)."""
        shield = char.get("shield")
        if not self.pack.gear.special_attacks or shield not in equipment.parries(self, char):
            return []
        return [
            Choice(
                "sacrifice",
                "Sacrifice shield",
                f"{whom}The {shield} stops the blow, then is broken until repaired.",
                enabled=not why,
                reason=why,
            )
        ]

    def _ability_parries(self, char: JSON, pending: JSON, used: list[abilities.Ability]) -> dict:
        """What ``char`` may parry with when using ``used`` (D-093)."""
        parries = equipment.parries(self, char)
        shield = char.get("shield")
        if pending.get("shot") and not any(a.effect == "parry_ranged" for a in used):
            parries = {k: w for k, w in parries.items() if k == shield and not w.no_shot_parry}
        if any(a.effect == "defence_boon" and a.when == "shield" for a in used):
            parries = {k: w for k, w in parries.items() if k == shield}
        return parries

    def _ability_defences(self, pending: JSON, state: JSON, whom: str) -> list[Choice]:
        """Parries and dodges with abilities, and passing the blow on (D-093)."""
        char, attacker, table = pending["defender"], pending["attacker"], self.pack.abilities
        if not table:
            return []
        out: list[Choice] = []
        grappling = pending.get("unavailable") and not pending.get("spent_action")
        crit = " A critical hit: only a 1 stops it." if pending["crit"] else ""
        for how in ("parry", "dodge"):
            if how == "dodge" and not self.pack.evade_skill:
                continue
            for used in abilities.defence_combos(
                table, char, how, bool(pending.get("shot")), self._body_armor(char)
            ):
                free = any(a.effect == f"free_{how}" for a in used)
                shield = (
                    any(a.effect == "defence_boon" and a.when == "shield" for a in used)
                    and how == "parry"
                )
                if grappling or (pending.get("spent_action") and not free):
                    continue  # never accepted in this pause: not offered (issue #619)
                if how == "dodge" and pending.get("no_dodge"):
                    continue
                if (
                    how == "parry"
                    and pending.get("no_parry")
                    and not (shield and not pending.get("area"))
                ):
                    continue
                reason = ""
                if how == "parry":
                    parries = self._ability_parries(char, pending, used)
                    if not parries:
                        reason = reason or "Nothing in hand can parry that way."
                    options = tuple((i, i) for i in parries) if len(parries) > 1 else ()
                else:
                    options = ()
                names = [a.name for a in used]
                cost = sum(a.wp for a in used)
                out.append(
                    Choice(
                        "+".join([how, *names]),
                        f"{how.capitalize()} with {' and '.join(names)}",
                        f"{whom}{cost} WP."
                        + (" It doesn't use your action." if free else "")
                        + crit,
                        options=options,
                        enabled=not reason,
                        reason=reason,
                    )
                )
        if pending.get("area"):
            return out
        target = pending["target"]
        chars = state["entities"]
        others = [p for p in pending.get("pcs", []) if p != target]
        for ability in abilities.held(table, char):
            if ability.effect != "redirect":
                continue
            short = abilities.wp_short(char, ability.wp, ability.name)
            options = tuple((p, entity_title(chars[p]) or p) for p in others)
            out.append(
                Choice(
                    f"swap:{ability.name}",
                    ability.name,
                    f"{whom}{ability.wp} WP: the blow lands on someone next to you instead.",
                    options=options,
                    enabled=bool(options) and not short,
                    reason=short or "Nobody of the party is next to you.",
                )
            )
        guards: dict[str, list[str]] = {}
        for p in others:
            for ability in abilities.held(table, chars[p]):
                if ability.effect == "guard" and not abilities.wp_short(chars[p], ability.wp, ""):
                    guards.setdefault(ability.name, []).append(p)
        for name, who in guards.items():
            out.append(
                Choice(
                    f"swap:{name}",
                    name,
                    f"{table[name].wp} WP: a guardian draws {attacker}'s blow onto themselves.",
                    options=tuple((p, entity_title(chars[p]) or p) for p in who),
                    heroes=tuple(who),
                )
            )
        return out

    @staticmethod
    def _step_choice(pending: JSON) -> Choice:
        """After a good parry (both move 2 m) or dodge (you move 2 m): change the distance to the
        attacker. No movement cost and no free attacks."""
        parry = pending["move"] == "parry"
        reach, apart = (4 if parry or pending.get("far") else 2), pending["apart"]
        gaps = [c for c in range(-reach, reach + 1, 2) if apart + c >= 0]
        label = {0: "Stay put"}
        options = tuple(
            (
                str(c),
                label.get(c, f"{'Farther' if c > 0 else 'Closer'} by {abs(c)} m")
                + f" ({apart + c} m apart)",
            )
            for c in gaps
        )
        who = "you move 2 m and so may the attacker" if parry else f"you may move up to {reach} m"
        return Choice(
            "step",
            "Move",
            f"{pending['attacker']}'s blow is turned aside; {who}. No free attacks.",
            options=options,
        )

    def foe_target(
        self,
        action: Action,
        resolution: Resolution,
        state: JSON,
        dice: Dice,
        phase: str = "after",
    ) -> FoeTurn | None:
        """The next foe to attack when it has more than one character to choose from and no
        pick yet (D-045). Plays the attacks on ``dice`` up to it; the caller passes a copy."""
        action = self._potion_cast(action, state)  # a spell potion is a cast
        pending = self._attacks(action, resolution, state, dice, ask=True, phase=phase)[1]
        if pending is None or pending["kind"] not in (
            "target",
            "critical",
            "area",
            "fate",
            "morale",
            "spoils",
        ):
            return None
        return FoeTurn(
            pending["foe"],
            pending["name"],
            pending["options"],
            pending["log"],
            pending["waits"],
            pending.get("question", ""),
            maneuvers.guide(pending["options"]) if pending["kind"] == "target" else "",
        )

    def _attacks(
        self,
        action: Action,
        resolution: Resolution | None,
        state: JSON,
        dice: Dice,
        ask: bool,
        phase: str = "after",
    ) -> tuple[Resolution, JSON | None]:
        """The foes' attacks. With ``ask``, stop at the first hit on the defender that has no
        defence pick yet, and return what is pending instead of going on.

        The round runs in card order around the defender's own action (D-041): in the
        ``before`` phase the foes with a lower card than the defender's attack first and the
        round goes on; in the ``after`` phase the rest attack and the round ends.
        """
        details_in = resolution.details if resolution else {}
        picks = [p for p in details_in.get("picks", []) if p.get("phase", "after") == phase]
        # A surprise by the party as a fight begins: the first picks before anyone acts are
        # the surprising characters' cards (D-047), the rest are defences.
        party_surprise = tried = self._party_surprise(action, state)
        sneaks: list[JSON] = []
        if phase == "before" and party_surprise and self.pack.sneak_skill:
            party_surprise, sneaks = self._sneaking(party_surprise, state, dice)
        card_picks = picks[: len(party_surprise)] if phase == "before" else []
        picks = picks[len(card_picks) :]
        # A defence skipped without a pick takes the blow.
        defences = [
            (p["choice"] or "take", p.get("option"))
            for p in picks
            if (p["choice"] in DEFENCES or abilities.is_defence(p["choice"]) or p.get("defence"))
            and not _is_step(p)
        ]
        # After a good parry or dodge the player may move: one pick each, skipped means none.
        steps = [
            int(p["option"] or 0) if p["choice"] == "step" else 0 for p in picks if _is_step(p)
        ]
        stepped = 0
        # The AI as GM's pick of each foe's target, in the order the foes act (D-045).
        chosen = [t for t in details_in.get("targets", []) if t.get("phase", "after") == phase]
        before = phase == "before"
        waited = not before and bool(details_in.get("wait"))  # it applied
        hits = 0
        changes = _Changes(state)
        actor = action.actor
        actor_name = changes.name(actor)
        _hp(changes[actor], actor_name)
        attacks: list[JSON] = []
        defence_slip: list[list[str]] = []
        foes = [f for f in action.foes if changes[f.id].get("kind") not in NOT_FIGHTERS]
        if state.get("fight"):
            foes = self._newcomers(action, state, foes)
            if not foes:  # naming no foes doesn't end a fight (D-133)
                foes = [Foe(e) for e in self._still_up(state)]
        fighting = foes
        for foe in foes:
            self._first_fight(changes, foe, dice)
        pcs: list[str] = state.get("party") or [actor]
        fight = None
        existing = state.get("fight")
        if existing and foes:
            existing = fights.reconcile(existing, state["scene"]["present"])
        if before and not foes:
            return Resolution(True, ""), None
        round_over = False
        done: list[str] = []
        surprise: list[str] = []  # who attacked by surprise as the fight began (D-047)
        groping: list[str] = []  # foes who found no one in the dark (issue #411)
        ambush: list[JSON] = []  # the party's rolls to notice an ambush (D-118)
        mounts: list[str] = []  # blows on the riders' mounts (issue #413)
        turn: JSON | None = None  # what the character has used of a turn that goes on (D-056)
        extra_turn = False  # a lone hero spent one of two cards (D-108)

        def chars_of(fight: JSON) -> dict[str, JSON]:
            return {p: changes[p] for p in fight["pcs"] if p in fight["cards"]}

        if foes:
            # Every player character present fights, whoever the player commands (D-044).
            here = (state.get("scene") or {}).get("present", pcs)
            party = [
                p for p in pcs if p in here and "hp" in changes[p] and not changes[p].get("dead")
            ]
            ids = [*dict.fromkeys([actor, *party]), *(f.id for f in foes)]
            groups = _groups(changes, foes)
            taken: dict[str, int] = {}
            if existing is None and action.surprise:
                taken, pending = self._surprise_cards(
                    action, party_surprise, card_picks, groups, ask, sum(e in pcs for e in ids)
                )
                if pending is not None:
                    return Resolution(True, ""), {
                        **pending,
                        "name": changes.name(pending["pc"]),
                        "target": pending["pc"],
                    }
                if not tried and before and taken:  # foes spring an ambush (D-118)
                    ambush = self._ambush(changes, [e for e in ids if e in party], taken, dice)
                surprise = [changes.name(e) for e in (party_surprise if tried else action.surprise)]
            ferocity = {
                f.id: changes[f.id]["ferocity"]
                for f in foes
                if changes[f.id].get("creature") == "monster"
                and (changes[f.id].get("ferocity") or 1) > 1
            }
            ferocity |= self._lone_cards(pcs, changes, state)
            fight = fights.join(existing, ids, pcs, dice, groups, taken, ferocity)
            if existing is None:  # heavy gear draws two cards and keeps the worse (D-140)
                slow = [e for e in ids if e not in taken and self._slow(changes[e])]
                fight = fights.slow_cards(fight, slow, dice)
            if existing is None and action.board is not None:  # D-120
                board = Board.from_json(action.board)
                fight = fights.on_board(fight, board, self.pack.reach or 2, ids)
            else:
                fight = fights.place(fight, ids)
                for foe in foes if existing is None else ():  # foes away at the start (#620)
                    if foe.distance:
                        fight = fights.with_distance(fight, foe.id, foe.distance)
            if existing is None and sneaks and party_surprise:  # their first blow (issue #410)
                fight = {**fight, "sneak": list(party_surprise)}
            if existing is None and self._starts_brawl(action, changes, foes):
                fight = {**fight, "brawl": True}  # issue #226
            if not before and not waited and fights.next_pc(fight, chars_of(fight)) == actor:
                turn = self._turn_after(fight, action, resolution, changes)
            if turn is not None:  # the character's turn goes on: nobody else acts yet
                foes, done = [], list(fight.get("acted", []))
            else:
                again = (
                    not before
                    and not waited
                    and actor in fight["pcs"]
                    and fights.next_pc(fight, chars_of(fight)) == actor
                    and (later := fights.use_card(fight, actor)) is not None
                )
                if again:  # a lone hero's first card is spent; their second waits (D-108)
                    fight = later
                    extra_turn = True
                foes, done, round_over = self._turns(
                    fight, actor, foes, changes, before, waited or again
                )
        # Who can no longer parry or dodge this round: they have had their turn or spent it
        # (D-041, D-044). A character who waits has not had their turn yet.
        spent = {*(existing or {}).get("reacted", []), *(existing or {}).get("acted", [])}
        if not before and not waited and not extra_turn:
            spent.add(actor)
        reacted: list[str] = []  # who parried or dodged now, spending their turn
        hit: list[str] = []  # the characters the foes went for
        moves: list[JSON] = []
        stood: list[str] = []
        harm: list[JSON] = []
        log: list[str] = []  # the round so far (D-043): the action's result, then the foes'
        fear_reactions: list[str] = []
        gave_up: list[JSON] = []  # foes who fled or surrendered this turn (issue #317)
        turned: list[str] = []  # who turned a brawl into a real fight (issue #226)
        if not before:
            log += _action_lines(resolution, actor_name)

        def use_card(eid: str) -> None:
            """``eid`` has had a turn on its card: on to its next card, if it has one (D-062)."""
            nonlocal fight
            later = fights.use_card(fight, eid) if fight is not None else None
            if later is None:
                done.append(eid)
            else:
                fight = later

        queue: list[tuple[Foe, str | None, MonsterAttack | None]] = [(f, None, None) for f in foes]
        while queue:
            npc_extra: list[abilities.Ability] = []
            npc_used: list[str] = []
            foe, extra_target, area_row = queue.pop(0)
            char = changes[foe.id]
            name = changes.name(foe.id)
            shot: int | None = None  # the range of a foe's shot this turn (issue #339)
            options = self._targets(fight, actor, changes, state)
            if fight is not None and (fight.get("brawl") or char.get("peacekeeper")):
                # nobody hits someone already down (issue #226)
                options = [p for p in options if changes[p].get("hp", 1) > 0]
            if not options:
                break  # no one to attack, no roll: the foes left keep their turn for later
            up = fights.can_fight(fight, foe.id, char) and _hp(char, name) > 0
            up = up and hazards.cannot_act(char) is None
            if not up and extra_target:
                continue
            grapples = fight.get("grapples", {})
            grapple_state = {
                **state,
                "fight": fight,
                "entities": {eid: changes[eid] for eid in (*grapples, *grapples.values())},
            }
            partner, grabbed = maneuvers.partner(grapple_state, foe.id)
            if up and grabbed:
                escape = self._grapple_action(Action("escape", foe.id), grapple_state, dice)
                log.append(escape.summary)
                defence_slip.extend(escape.details["slip"])
                if escape.deltas:
                    fight = escape.deltas[-1].value
                use_card(foe.id)
                continue
            rage_hit = None
            if up and fight and char.get("fear_effect") and char.get("creature") != "monster":
                fight, reaction = fear.npc_turn(self, state, fight, changes, foe.id, dice, options)
                log.append(reaction.summary)
                fear_reactions.append(reaction.summary)
                defence_slip.extend(reaction.details.get("slip", []))
                harm.extend(reaction.details.get("harm", []))
                rage_hit = reaction.details.get("rage_hit")
                if reaction.details.get("fear_turn") and rage_hit is None:
                    use_card(foe.id)
                    continue
            if extra_target:  # a critical's extra attack, or someone caught in an area attack
                monster = area_row
                target = extra_target
                if target not in options:
                    continue
                target_name = changes.name(target)
                low = fights.is_prone(fight, target)
                boons = [f"{target_name} is prone"] if low else []
                if area_row is None:
                    roll = self._foe_roll(
                        char, boons, dice, name, f"{name} extra attack", found=records(state)
                    )
                else:  # the same row hits everyone caught, without a roll (D-062)
                    roll = D20Roll(SIDES, (), 0, True)
            elif rage_hit is None:
                waits = (
                    self._npc_waits(fight, foe.id, changes, done, fighting, before) if up else []
                )
                # A non-player character who may wait first chooses: wait, or whom to attack
                # (D-049). The pick also stands as the target when it attacks.
                planned: JSON | None = None
                if waits:
                    if not chosen and ask:
                        held = self._weapon(char)
                        moves = (
                            self._foe_specials(changes, state, fight, foe.id, options, done)
                            if len(options) > 1 and (held is None or held.range is None)
                            else ()
                        )
                        return Resolution(True, ""), {
                            "kind": "target",
                            "foe": foe.id,
                            "name": name,
                            "options": (*((t, changes.name(t)) for t in options), *moves),
                            "log": (*(fight or {}).get("log", []), *log),
                            "waits": tuple((w, changes.name(w)) for w in waits),
                        }
                    planned = chosen.pop(0) if chosen else {}
                    other = planned.get("wait")
                    if fight is not None and other in waits:
                        fight = _swap({**fight, "acted": done}, foe.id, other)
                        log.append(f"{name} waits and lets {changes.name(other)} go first")
                        remaining, done, round_over = self._turns(
                            fight, actor, fighting, changes, before, True
                        )
                        queue = [(f, None, None) for f in remaining]
                        continue
                use_card(foe.id)
                if not up:
                    continue  # down, fled, surrendered or bound: no attack
                if healed := monsters.regenerate(self, changes, foe.id, dice):
                    log.append(healed)  # D-109
                dropping: JSON = {}
                if dropped := monsters.drop(
                    self, state, changes, foe.id, dice, actor, harm, dropping
                ):
                    log.extend(dropped)  # instead of an attack (D-111)
                    defence_slip.extend(dropping.get("slip", []))
                    continue
                if fight is not None and monsters.cowardly(char):
                    why = "cowardly, it runs once half is lost"
                    if char.get(monsters.BREAKS):  # the setting's breaking point (D-198)
                        why = "it has had enough"
                    flee = {"target": "flee", "reason": why}
                    fight = self._give_up(
                        changes, state, fight, foe.id, flee, dice, harm, defence_slip
                    )
                    gave_up.append({"name": name, "how": "flee", "reason": flee["reason"]})
                    log.append(f"{name} flees")
                    continue
                if (why := self._morale(fight, changes, foe.id)) is not None:
                    # Morale may break: the AI as GM picks fight on, flee or surrender (D-035).
                    if not chosen and ask:
                        return Resolution(True, ""), {
                            "kind": "morale",
                            "foe": foe.id,
                            "name": name,
                            "options": (
                                ("fight", "Fight on"),
                                ("flee", "Flee"),
                                ("surrender", "Surrender"),
                            ),
                            "log": (*(fight or {}).get("log", []), *log),
                            "waits": (),
                            "question": f"{name}'s morale may break: {why}. Does it fight "
                            "on, flee or surrender? Give a short reason.",
                        }
                    pick = chosen.pop(0) if chosen else {}
                    asked = fight.get("morale", {})
                    fight = {**fight, "morale": {**asked, foe.id: [*asked.get(foe.id, []), why]}}
                    if pick.get("target") in ("flee", "surrender"):
                        fight = self._give_up(
                            changes, state, fight, foe.id, pick, dice, harm, defence_slip
                        )
                        gave_up.append(
                            {"name": name, "how": pick["target"], "reason": pick.get("reason")}
                        )
                        log.append(
                            f"{name} {'flees' if pick['target'] == 'flee' else 'surrenders'}"
                        )
                        continue
                struck = fight.get("struck", [])
                if foe.id not in struck:
                    if len(struck) >= self._crowd(fight, changes, state):
                        log.append(f"{name} circles, waiting for an opening")
                        continue  # issue #227: only so many attack in a round
                    fight = {**fight, "struck": [*struck, foe.id]}
                if fights.is_prone(fight, foe.id):
                    fight = fights.with_prone(fight, foe.id, False)
                    stood.append(name)  # standing up is free: the foe still acts
                    log.append(f"{name} gets up")
                apart = start = fights.distance(fight, foe.id)
                stride = self._movement(char)
                reach = self._foe_reach(char)
                shot = self._foe_shot(char, name, apart)
                if shot is not None and apart > 2 * shot and stride:
                    # A shooter comes only as close as its range (issue #339).
                    apart = max(shot, apart - stride)
                    fight = fights.with_distance(fight, foe.id, apart)
                    apart = fights.distance(fight, foe.id)  # walls may keep it farther (D-120)
                    moves.append({"name": name, "meters": apart})
                    log.append(f"{name} moves in, now {apart} m away")
                    if barb := kit.barb_hurt(self, changes, foe.id, False, harm):
                        log.append(barb[0].upper() + barb[1:])  # D-140
                if shot is not None:
                    if apart > 2 * shot:
                        continue
                    held_key, now = changes[foe.id].get("weapon"), self._weapon(changes[foe.id])
                    loaded = changes[foe.id].get(equipment.UNLOADED) or []
                    if now is not None and now.reload and held_key in loaded:  # D-140
                        left = [w for w in loaded if w != held_key]
                        changes.set(foe.id, equipment.UNLOADED, left or None)
                        log.append(f"{name} reloads the {held_key}")
                        continue
                    reach = apart  # in range: it shoots from where it stands
                elif apart > reach and stride is not None:
                    # A foe out of reach closes in on each of its turns; it attacks only if it
                    # gets there.
                    if stride and changes[foe.id].get(equipment.MARBLED):
                        changes.set(foe.id, equipment.MARBLED, None)
                        if not self._keeps_feet(
                            changes[foe.id], name, dice, log, found=changes.found
                        ):
                            fight = fights.with_prone(fight, foe.id, True)
                            continue
                    if stride and surroundings.rough(fight, foe.id):  # issue #411
                        if not self._keeps_feet(
                            changes[foe.id], name, dice, log, footing=True, found=changes.found
                        ):
                            fight = fights.with_prone(fight, foe.id, True)
                            continue
                    if stride:  # a long-reach row attacks from its reach (D-115)
                        far = monsters.row_reach(self, char)
                        apart = max(far if far > self.pack.reach else 0, apart - stride)
                        fight = fights.with_distance(fight, foe.id, apart)
                        apart = fights.distance(fight, foe.id)  # D-120
                        moves.append({"name": name, "meters": apart})
                        log.append(
                            f"{name} moves in, now {apart} m away" if apart else f"{name} closes in"
                        )
                        if barb := kit.barb_hurt(self, changes, foe.id, False, harm):
                            log.append(barb[0].upper() + barb[1:])  # D-140
                        if apart <= reach:  # a guard's long weapon strikes first (D-140)
                            fight = self._warden(
                                changes, fight, foe.id, options, dice, log, before, harm
                            )
                            if _hp(changes[foe.id], name) == 0:
                                continue
                    if apart > reach:
                        continue
                if fights.board_of(fight) is not None:  # only those it reaches (D-120)
                    options = [
                        t
                        for t in options
                        if fights.distance(fight, foe.id, t)
                        <= (reach if shot is None else 2 * shot)
                        and (shot is None or fights.sight(fight, foe.id, t) != "blocked")
                    ]
                    if not options:
                        log.append(f"{name} can't reach anyone from where it stands")
                        continue
                # A monster's row first: a row that names its target needs no GM (D-107).
                monster = self._monster_row(changes, foe.id, dice, name, apart)
                aimed = monsters.aim(self, monster, options, changes) if monster else None
                # Moves besides a plain strike: special attacks and helping (issue #409).
                # They ride on the GM's pick of a target, so a lone target costs no extra call.
                rider = any(riding.strikable(self, changes[t]) for t in options)
                specials = (
                    self._foe_specials(changes, state, fight, foe.id, options, done)
                    if monster is None and shot is None and (len(options) > 1 or rider)
                    else ()
                )
                # The target: the only one there is, else the AI as GM's pick (D-045).
                if planned is None and (len(options) > 1 or specials) and aimed is None:
                    if not chosen and ask:
                        return Resolution(True, ""), {
                            "kind": "target",
                            "foe": foe.id,
                            "name": name,
                            "options": (
                                *((t, changes.name(t)) for t in options),
                                *specials,
                            ),
                            "log": (*(fight or {}).get("log", []), *log),
                            "waits": (),
                        }
                    planned = chosen.pop(0) if chosen else None
                pick = planned.get("target") if planned else None
                move = None
                if isinstance(pick, str) and pick in dict(specials):
                    move, pick = pick.split(":", 1)
                if move == "mount":
                    fight = self._foe_on_mount(changes, fight, foe.id, pick, dice, log)
                    mounts.append(log[-1])
                    continue
                if move == "help":
                    fight = {**fight, "helped": [*fight.get("helped", []), pick]}
                    log.append(f"{name} helps {changes.name(pick)}")
                    continue
                target = aimed or (pick if pick in options else options[0])
                if out := lights.shake(self, changes, target, dice, "fight"):  # a candle (#411)
                    log.append(out)
                if move is not None:
                    fight = self._foe_maneuver(changes, state, fight, foe.id, target, move, dice)
                    log.append(fight.pop("said"))
                    continue
                target_name = changes.name(target)
                low = fights.is_prone(fight, target) and shot is None  # easier to hit in melee
                boons = [f"{target_name} is prone"] if low else []
                if foe.id in fight.get("helped", []):  # an ally gave up its turn (issue #409)
                    helped = list(fight["helped"])
                    helped.remove(foe.id)
                    fight = {**fight, "helped": helped}
                    boons.append("an ally's help")
                if monster is None and abilities.held(self.pack.abilities, char):
                    moved = any(m["name"] == name for m in moves)
                    npc_extra, npc_used = self._npc_attack_abilities(
                        changes, foe.id, target, boons, shot is not None, moved
                    )
                if monster is None and surroundings.in_dark(
                    fight, char, monsters.sheet(self, char)
                ):
                    if shot is not None or not self._sees(
                        changes[foe.id], name, dice, log, changes.found
                    ):
                        log.append(f"{name} can't find {target_name} in the dark")  # #411
                        groping.append(name)
                        continue
                if shot is not None:
                    apart = fights.distance(fight, foe.id, target)
                    shot_banes = self._shot_banes(
                        surroundings.shot_params(fight), char, self._weapon(char), apart, name
                    )
                    if fights.sight(fight, foe.id, target) == "partly":  # D-120
                        shot_banes.append(f"{target_name} is partly hidden behind someone")
                    roll = self._foe_roll(
                        char, boons, dice, name, f"{name} shot", shot_banes, records(state)
                    )
                elif monster is None:
                    banes = riding.from_ground(self, changes[target], char)
                    banes += self._song(state, foe.id, True) + surroundings.cramped(
                        fight, self._weapon(char), foe.id
                    )
                    roll = self._foe_roll(
                        char, boons, dice, name, f"{name} attack", banes, records(state)
                    )
                else:  # a monster attack always hits (D-054)
                    roll = D20Roll(SIDES, (), 0, True)
                if char.get(abilities.DAZED):  # its one roll with the bane is made (D-140)
                    changes.set(foe.id, abilities.DAZED, None)
                if monster is not None and (monster.area or monster.targets > 1):
                    # The AI as GM names who else the area attack catches, or who else a row
                    # that hits several is aimed at; code applies the row to each (D-062, D-107).
                    caught = []
                    for other in options:
                        if other == target or len(caught) + 1 >= (
                            monster.targets if not monster.area else len(options)
                        ):
                            continue
                        if not chosen and ask:
                            return Resolution(True, ""), {
                                "kind": "area",
                                "foe": foe.id,
                                "name": name,
                                "options": (("clear", "Not caught"), ("caught", "Caught")),
                                "log": (*(fight or {}).get("log", []), *log),
                                "waits": (),
                                "question": f"{name} attacks {target_name}: {monster.text} "
                                f"Does the attack also catch {changes.name(other)}?",
                            }
                        if chosen and chosen.pop(0).get("target") == "caught":
                            caught.append(other)
                    queue[0:0] = [(foe, other, monster) for other in caught]
                if monster is not None and monster.strikes is not None:
                    # Several strikes, each defended on its own (D-107).
                    many = sum(dice.roll(*monster.strikes, label=f"{name} strikes"))
                    queue[0:0] = [(foe, target, monster)] * (many - 1)
                    log.append(f"{name} strikes {many} times")
            else:
                monster = None
                use_card(foe.id)
                target = rage_hit["target"]
                target_name = changes.name(target)
                low = fights.is_prone(fight, target)
                roll = _rolled(rage_hit["chance"], rage_hit["roll"])
            foe_mishap: JSON = {}
            if (
                monster is None
                and rage_hit is None
                and roll.dice
                and roll.natural == NATURAL_FAILURE
                and (mishaps := self._mishaps(char, self._wielded(char), shot is not None))
            ):  # foes draw mishaps too (s3-26, issue #177)
                scratch = {**state, "fight": fight}
                fight = self._mishap(changes, scratch, foe.id, target, mishaps, dice, foe_mishap)[1]
                harm.extend(foe_mishap.pop("harm", []))
                defence_slip.extend(foe_mishap.pop("slip", []))
            hit.append(target)
            capture = bool(char.get("peacekeeper")) and target not in (fight or {}).get(
                "deadly", []
            )  # a peacekeeper captures anyone who hasn't used a weapon (issue #226)
            if fight is not None and fight.get("brawl") and fights.brawler(char) and not capture:
                held_weapon = self._weapon(char)
                if held_weapon is not None and not held_weapon.brawl:
                    fight = {**fight, "brawl": False}
                    turned.append(f"{name} draws a weapon: the brawl turns deadly")
                    log.append(turned[-1])
            brawl_blow = capture or (bool(fight and fight.get("brawl")) and fights.brawler(char))
            damage, defence, defended, counter_damage, moved_by = 0, None, False, None, 0
            ward_cut = fewer_dice = 0
            dent: JSON = {}  # a demon's dent lands after this blow (D-140)
            critical = "double"
            effects: list[str] = []
            broken = None
            reaction: D20Roll | None = None
            if roll.success:
                if (
                    roll.natural == NATURAL_SUCCESS
                    and "foe_kind" in char
                    and char.get("creature") != "monster"
                    and not extra_target
                ):
                    at_hand = self._wielded(char)
                    critical_options = [("double", "Double the weapon dice")]
                    if at_hand and at_hand.piercing:
                        critical_options.append(("armor", "Ignore armor"))
                    if not partner and shot is None:
                        critical_options.extend(
                            (f"extra:{p}", f"Extra attack on {changes.name(p)}")
                            for p in options
                            if p != target
                        )
                    if len(critical_options) > 1:
                        if not chosen and ask:
                            return Resolution(True, ""), {
                                "kind": "critical",
                                "foe": foe.id,
                                "name": name,
                                "options": tuple(critical_options),
                                "log": (*(fight or {}).get("log", []), *log),
                                "waits": (),
                                "question": f"Choose a critical effect against {target_name}.",
                            }
                        selected = chosen.pop(0).get("target") if chosen else None
                        if selected in dict(critical_options):
                            critical = selected
                # Someone down (at 0 HP and not rallied) can't parry or dodge: no pause.
                down = _hp(changes[target], target_name) == 0 and not changes[target].get("rallied")
                terror = monster is not None and monster.effect == "fear"
                parry_item = None
                no_parry = char.get("creature") == "monster" and (
                    monster is None or not monster.parry
                )
                area = monster is not None and monster.area
                shield_only = monster is not None and monster.shield_only
                no_dodge = monster is not None and not monster.dodge
                swapped = False
                while True:  # passing the blow on to someone else asks them anew (D-093)
                    unavailable = ""
                    if target in spent:
                        unavailable = f"{target_name} has already used their action this round."
                    elif maneuvers.partner({**grapple_state, "fight": fight}, target)[0]:
                        unavailable = f"{target_name} is grappling."
                    if down or terror or changes[target].get("frenzy"):
                        defence = "take"  # nobody in a frenzy parries or dodges (D-093)
                    elif hits < len(defences):
                        defence, parry_item = defences[hits]
                    elif ask:
                        return Resolution(True, ""), {
                            "kind": "defence",
                            "attacker": name,
                            "defender": changes[target],
                            "target": target,
                            "crit": roll.natural == NATURAL_SUCCESS,
                            "unavailable": unavailable,
                            "spent_action": target in spent,
                            "no_parry": no_parry,
                            "no_dodge": no_dodge,
                            "shield_only": shield_only,
                            "shot": shot is not None or shield_only,
                            "area": area or swapped,
                            "magic": monster is not None and monster.magic,
                            "pcs": [
                                p
                                for p in pcs
                                if p != target
                                and fights.can_fight(fight, p, changes[p])
                                and _hp(changes[p], p) > 0
                            ],
                        }
                    if not down and not terror and not changes[target].get("frenzy"):
                        hits += 1  # only hits that paused count against the picks
                    if defence and defence.startswith("swap:") and not (swapped or area):
                        new = self._pass_blow(changes, fight, pcs, target, defence, parry_item)
                        if new is not None:
                            defence_slip.append(
                                [
                                    "Ability",
                                    f"{defence.removeprefix('swap:')}: "
                                    f"{changes.name(new)} takes the blow",
                                ]
                            )
                            target, target_name, swapped = new, changes.name(new), True
                            down = _hp(changes[target], target_name) == 0 and not changes[
                                target
                            ].get("rallied")
                            continue
                    break
                if defence and defence.startswith("spell:"):  # a reaction spell (D-101)
                    spell_name = defence.removeprefix("spell:")
                    reacting = self.pack.spells.get(spell_name)
                    fits = reacting is not None and (
                        reacting.effect == "protect"
                        or (reacting.effect == "counter" and monster is not None and monster.magic)
                    )
                    if fits and reacting and spell_name in casting.magic.known(changes[target]):
                        power = int(parry_item) if (parry_item or "").isdigit() else 1
                        warded = lasting.react(
                            self, changes, target, spell_name, power, dice, target in pcs
                        )
                        defence_slip.extend(warded["slip"])
                        if reacting.effect == "counter":
                            fewer_dice = warded["cut"]
                        else:
                            ward_cut = warded["cut"]
                    defence = "take"
                how, names = abilities.split_defence(defence or "take")
                used = self._defence_abilities(changes[target], how, names, shot, area)
                defence = how if how in DEFENCES else "take"
                free = any(a.effect == f"free_{defence}" for a in used)
                if (defence in ("parry", "dodge") and unavailable and not free) or (
                    defence == "dodge" and (not self.pack.evade_skill or no_dodge)
                ):
                    defence = "take"  # the character's turn is spent: no reaction left
                parrying = None
                if defence == "parry":
                    eligible = self._ability_parries(
                        changes[target], {"shot": shot is not None or shield_only}, used
                    )
                    parry_item = parry_item or next(iter(eligible), None)
                    parrying = eligible.get(parry_item)
                    shield_block = (
                        any(a.effect == "defence_boon" and a.when == "shield" for a in used)
                        and not area
                    )
                    if (no_parry and not shield_block) or parrying is None:
                        defence = "take"
                if defence == "sacrifice":  # the shield takes the blow and breaks (D-140)
                    parry_item = changes[target].get("shield")
                    parrying = equipment.parries(self, changes[target]).get(parry_item or "")
                    if (
                        not self.pack.gear.special_attacks
                        or unavailable
                        or no_parry
                        or parrying is None
                    ):
                        defence, parry_item, parrying = "take", None, None
                if defence == "take":
                    used = []
                sharp = changes[target].get(crafts.SHARP)
                if defence == "parry" and isinstance(sharp, dict) and not sharp.get("used"):
                    if parry_item == sharp.get("weapon"):  # it wears off after this fight
                        changes.set(target, crafts.SHARP, {**sharp, "used": True})
                if defence in ("parry", "dodge", "sacrifice") and not free:
                    spent.add(target)  # a parry or dodge uses up the character's turn
                    if target in fight["pcs"] and (later := fights.use_card(fight, target)):
                        fight = later  # a lone hero's second card is still to come (D-108)
                    else:
                        reacted.append(target)
                now_paid = [a for a in used if a.effect not in abilities.STRIKE_BACK]
                if now_paid:
                    wp_now = changes[target].get("wp", 0)
                    changes.set(target, "wp", wp_now - sum(a.wp for a in now_paid))
                    defence_slip.extend(["Ability", f"{target_name}: {a.name}"] for a in now_paid)
                reaction = (
                    self._defend(
                        defence,
                        changes[target],
                        target_name,
                        dice,
                        parrying,
                        boons=[a.name for a in used if a.effect == "defence_boon"]
                        + self._song(state, target, False),
                        banes=self._parry_banes(defence, self._wielded(char)),
                        found=changes.found,
                        by=target,
                    )
                    if defence in ("parry", "dodge")
                    else None
                )
                if reaction is not None:
                    defence_slip.extend(["Bane", f"{target_name}: {r}"] for r in reaction.banes)
                    fight, dent, lines = self._defence_after(
                        defence, reaction, changes[target], target, fight
                    )
                    defence_slip.extend(["Demon", line] for line in lines)
                    crit = roll.natural == NATURAL_SUCCESS
                    natural = reaction.natural == NATURAL_SUCCESS
                    defended = reaction.success and (not crit or natural)
                    if defended and parrying and natural and not crit and shot is None:
                        counter_damage = self._counter(
                            changes[target], char, dice, target_name, parrying, by=target
                        )
                        self._hurt(
                            changes,
                            foe.id,
                            counter_damage,
                            False,
                            before,
                            harm,
                            brawl_blow and parrying.brawl,
                        )
                        if fight is not None:  # its hit effects too (D-140)
                            fight = self._counter_effects(
                                changes, fight, target, foe.id, parrying, counter_damage,
                                dice, defence_slip,
                            )  # fmt: skip
                    back = next((a for a in used if a.effect in abilities.STRIKE_BACK), None)
                    if defended and parrying and back and shot is None and not counter_damage:
                        counter_damage = self._strike_back(
                            changes, target, char, back, parrying, parry_item, dice, defence_slip
                        )
                        if counter_damage:
                            self._hurt(
                                changes, foe.id, counter_damage, False, before, harm,
                                brawl_blow and parrying.brawl,
                            )  # fmt: skip
                            if fight is not None:  # its hit effects too (D-140)
                                fight = self._counter_effects(
                                    changes, fight, target, foe.id, parrying, counter_damage,
                                    dice, defence_slip,
                                )  # fmt: skip
                    foe_weapon = (
                        None
                        if monster is not None
                        or ("damage" in char and not char.get("dropped_weapon"))
                        else self._wielded(char)
                    )
                    piercing = foe_weapon is not None and foe_weapon.piercing
                    if defended and parrying and parrying.durability is not None and not piercing:
                        if monster is not None:
                            force = self._monster_damage(
                                replace(monster, ignore_armor=True),
                                changes[target],
                                dice,
                                name,
                                char,
                                low,
                            )
                        else:
                            force = self._foe_damage(
                                char,
                                changes[target],
                                roll,
                                dice,
                                name,
                                low,
                                weapon_only=rage_hit is not None,
                                raw=True,
                                critical=critical,
                            )
                        broken = equipment.break_parry(
                            target, changes[target], parry_item, parrying, force
                        )
                        if broken:
                            changes.set(target, broken.path, broken.value)
                if defence == "sacrifice" and parry_item:
                    defended = True
                    broken = StateDelta(
                        "set",
                        target,
                        "broken_weapons",
                        [*changes[target].get("broken_weapons", []), parry_item],
                    )
                    changes.set(target, broken.path, broken.value)
                if defended:
                    if stepped < len(steps):
                        apart = fights.distance(fight, foe.id, target)
                        step = max(-apart, steps[stepped])
                        stepped += 1
                        if step:
                            fight = fights.with_distance(fight, foe.id, apart + step, walker=target)
                            moved_by = step
                    elif ask:
                        return Resolution(True, ""), {
                            "kind": "step",
                            "target": target,
                            "move": "parry" if defence == "sacrifice" else defence,
                            "attacker": name,
                            "apart": fights.distance(fight, foe.id, target),
                            "far": defence == "dodge"
                            and self.pack.gear.defence_rolls
                            and reaction is not None
                            and reaction.natural == NATURAL_SUCCESS,
                        }
                if not defended and monster is not None:
                    damage, meters = monsters.blow(
                        self, monster, char, changes[target], dice, name, low, fewer_dice
                    )
                    fight, effect = self._monster_effect(
                        monster, state, fight, changes, foe.id, target, dice, actor,
                        damage, meters, harm,
                    )  # fmt: skip
                    effects = effect.get("log", [])
                    defence_slip.extend(effect.get("slip", []))
                    if monster.weapon and monsters.has_weapon(self, char) and fight is not None:
                        for d in self._weapon_effects(  # an armed row's weapon (D-140)
                            foe.id, target, changes[target], self._wielded(char),
                            max(0, damage - ward_cut), dice, defence_slip, fight,
                        ):  # fmt: skip
                            if d.target == FIGHT_TARGET:
                                fight = d.value
                            else:
                                changes.set(d.target, d.path, d.value)
                elif not defended:  # the defence is declared before the damage roll
                    damage = self._foe_damage(
                        char,
                        changes[target],
                        roll,
                        dice,
                        name,
                        low,
                        weapon_only=rage_hit is not None,
                        critical=critical,
                        extra_dice=tuple(a.dice for a in npc_extra if a.dice),
                    )
                    used_weapon = (
                        self._wielded(char)
                        if rage_hit is not None
                        or "damage" not in char
                        or char.get("dropped_weapon")
                        else None
                    )
                    if used_weapon is not None and fight is not None:  # D-140
                        for d in self._weapon_effects(
                            foe.id, target, changes[target], used_weapon,
                            max(0, damage - ward_cut), dice, defence_slip, fight,
                        ):  # fmt: skip
                            if d.target == FIGHT_TARGET:
                                fight = d.value
                            else:
                                changes.set(d.target, d.path, d.value)
                    if npc_extra:  # extra damage costs its WP only on a hit (D-093)
                        cost = sum(a.wp for a in npc_extra)
                        changes.set(foe.id, "wp", changes[foe.id].get("wp", 0) - cost)
                        npc_used += [a.name for a in npc_extra]
                    if (
                        damage
                        and foe.id not in changes[target].get("hurt_by", [])
                        and abilities.keeps_grudges(self.pack.abilities, changes[target])
                    ):
                        changes.set(
                            target, "hurt_by", [*changes[target].get("hurt_by", []), foe.id]
                        )
                    if critical.startswith("extra:"):
                        queue.insert(0, (foe, critical.removeprefix("extra:"), None))
            attacks.append(
                {
                    "attacker": foe.id,
                    "name": name,
                    "target": target_name,
                    "hit": roll.success and not defended,
                    "damage": damage,
                    "defence": defence if defence != "take" else None,
                    "defended": defended,
                    "counter": counter_damage,
                    "step": moved_by,
                    **({"broken": parry_item} if broken else {}),
                    "foe_max": _top(changes[foe.id]),
                    "target_max": _top(changes[target]),
                    "hp_before": changes[target].get("hp"),
                    "phase": phase,
                }
            )
            if roll.success and npc_used:
                attacks[-1]["abilities"] = npc_used
            if roll.dice:  # a monster's attack hits with no roll (D-054)
                attacks[-1].update(roll=roll.kept, chance=roll.target, dice=list(roll.dice))
                attacks[-1]["banes"] = list(roll.banes)
            if reaction is not None:
                attacks[-1]["reaction"] = {"roll": reaction.kept, "target": reaction.target}
            attacks[-1].update(foe_mishap)
            if monster is not None:
                attacks[-1].update(move=monster.text, effects=effects)
                log.append(f"{name}: {monster.text}")
            if shot is not None:
                attacks[-1]["shot"] = apart
                thrown = self._weapon(changes[foe.id])
                if thrown is not None and thrown.reload:  # it needs reloading (D-140)
                    loaded = changes[foe.id].get(equipment.UNLOADED) or []
                    changes.set(foe.id, equipment.UNLOADED, [*loaded, changes[foe.id]["weapon"]])
                if thrown is not None and thrown.thrown is not None:  # it lands by the target
                    changes.set(foe.id, "dropped_weapon", changes[foe.id]["weapon"])
                    changes.set(foe.id, "weapon", None)
            log.append(_attack_line(attacks[-1], target_name))
            log.extend(effects)
            log.extend(_mishap_lines(foe_mishap, name))
            if ward_cut and damage:
                damage = max(0, damage - ward_cut)
                attacks[-1].update(damage=damage, softened=ward_cut)
            for path, value in dent.items():
                changes.set(target, path, value)
            # A fall before this turn's upkeep waits a turn for its first death roll.
            self._hurt(changes, target, damage, True, before, harm, brawl_blow)
            if monster is not None and monster.drain and damage:
                if healed := monsters.drain(changes, foe.id, damage):  # D-107
                    log.append(healed)
            attacks[-1]["hp_after"] = changes[target].get("hp")
            if fight is not None and monster is not None and not extra_target:
                fight, off = monsters.back_off(self, fight, changes[foe.id], foe.id, monster, start)
                if off:
                    moves.append({"name": name, "meters": off})
                    log.append(f"{name} backs off, now {off} m away")
        shown = [
            {
                "id": eid,
                "name": changes.name(eid),
                "state": fights.state_word(fight, eid, changes[eid]),
            }
            for eid in dict.fromkeys([actor, *hit, *(foe.id for foe in action.foes)])
            if "hp" in changes[eid]
        ]
        details: JSON = {}
        base = resolution or Resolution(success=True, summary="")
        if fight is not None:
            details["round"] = fight["round"]
            if surprise:
                details["surprise"] = surprise
            if sneaks:
                details["sneaking"] = sneaks
            if groping:
                details["groping"] = groping
            if ambush:
                details["ambush"] = ambush
            if mounts:
                details["mounts"] = mounts
            details["order"] = [changes.name(e) for e in fights.acting_order(fight)]
            details["moves"] = [*base.details.get("moves", []), *moves]
            details["stood"] = [*base.details.get("stood", []), *stood]
            details["distances"] = [
                {"name": changes.name(f.id), "meters": fights.distance(fight, f.id)}
                for f in action.foes
                if fights.distance(fight, f.id)
            ]
            here = (state.get("scene") or {}).get("present", [])
            fight = {
                **fight,
                "acted": done,
                "bystanders": [  # who looked on (issue #227)
                    e
                    for e in here
                    if e not in (*fight["fighters"], *fight.get("joining", []), *fight["pcs"])
                    and changes[e].get("kind") not in (*NOT_FIGHTERS, "faction")
                ],
                "log": [*fight.get("log", []), *log],
                "reacted": [*dict.fromkeys([*fight.get("reacted", []), *reacted])],
            }
            if not before:
                fight["turn"] = turn
                if turn is not None:
                    details["goes_on"] = actor_name
            if before:  # the round goes on with the character's own action
                changes.deltas.append(StateDelta("set", FIGHT_TARGET, "", fight))
            else:
                if not round_over:  # the PC whose turn was next may have fallen just now
                    alive = {p: changes[p] for p in fight["pcs"] if p in fight["cards"]}
                    round_over = fights.next_pc(fight, alive) is None
                chars = {
                    e: changes[e]
                    for e in (*pcs, *fight["fighters"], *fight["joining"])
                    if "hp" in changes[e]
                }
                result = fights.outcome(fight, chars, pcs)
                if result is not None:
                    details["outcome"] = result
                if result == "won":
                    experience.won(self, changes, fight)
                if round_over or result is not None:  # the fight's last round counts
                    elapsed = self._elapse(state, changes, ROUND, dice, action.actor)
                    if changes.clock // SHIFT == (changes.clock + ROUND) // SHIFT:
                        elapsed.pop("time_of_day")
                    details.update(elapsed)
                if round_over and not result:  # a flock deals cards for those left (D-109)
                    fight = monsters.flock_cards(fight, changes)
                if round_over and not result:  # a lone hero's extra card (D-108)
                    lone = self._lone_cards(pcs, changes, state)
                    kept = {e: n for e, n in fight.get("ferocity", {}).items() if e not in pcs}
                    fight = {**fight, "ferocity": kept | lone}
                after = (
                    None if result else (fights.next_round(fight, dice) if round_over else fight)
                )
                if after is not None and round_over:  # D-140
                    slow = [e for e in after["fighters"] if self._slow(changes[e])]
                    after = fights.slow_cards(after, slow, dice)
                for pc in pcs if after is None else ():  # a fight's sharpening wears off
                    sharp = changes[pc].get(crafts.SHARP)
                    if isinstance(sharp, dict) and sharp.get("used"):
                        changes.set(pc, crafts.SHARP, None)
                if after is None:
                    _fight_marks_end(changes, fight)
                for pc in pcs:  # a frenzy ends with the fight or at 0 HP (D-093)
                    mad = changes[pc].get("frenzy")
                    if mad and (after is None or changes[pc].get("hp") == 0):
                        changes.set(pc, "frenzy", None)
                        tired = getattr(self.pack.abilities.get(mad), "after", None)
                        if tired and tired not in changes[pc].get("conditions", []):
                            changes.set(pc, "conditions", [*changes[pc]["conditions"], tired])
                if after is not None and round_over:  # round-start abilities (D-093)
                    after, readied, lines = abilities.round_start(
                        self.pack.abilities, fight, after, {e: changes[e] for e in pcs}, dice
                    )
                    for eid, values in readied.items():
                        for path, value in values.items():
                            changes.set(eid, path, value)
                    if lines:
                        after = {**after, "log": lines}
                if after is None:
                    _come_to(changes, chars)
                    pending = self._fates(changes, fight, chosen, ask, [*fight["log"]], details)
                    if pending is not None:
                        return Resolution(True, ""), pending
                    beaten = result == "lost" and prisoners.party_down(fight, changes)
                    foe = prisoners.captor(fight, changes) if beaten else None
                    if foe is not None:  # foes stand over the beaten party (issue #370)
                        if not chosen and ask:
                            log_now = [*fight["log"]]
                            return Resolution(True, ""), prisoners.question(
                                fight, changes, foe, log_now
                            )
                        pick = chosen.pop(0) if chosen else {}
                        details["spoils"] = prisoners.apply(self, changes, fight, foe, pick, dice)
                changes.deltas.append(StateDelta("set", FIGHT_TARGET, "", after))
        elif existing and not before:
            # Nobody fights this turn: a fight left over from earlier is over.
            details["outcome"] = "ended"
            ids = [e for e in (*existing["pcs"], *existing["fighters"]) if e in state["entities"]]
            _come_to(changes, {e: changes[e] for e in ids})
            _fight_marks_end(changes, existing)
            pending = self._fates(
                changes, existing, chosen, ask, [*existing.get("log", [])], details
            )
            if pending is not None:
                return Resolution(True, ""), pending
            changes.deltas.append(StateDelta("set", FIGHT_TARGET, "", None))
        for row in shown:  # a foe settled just now is dead or up again, no longer at 0 HP
            if row["state"] == "at 0 HP":
                row["state"] = fights.state_word(fight, row["id"], changes[row["id"]])
        if turned:
            details["brawl_turned"] = [*base.details.get("brawl_turned", []), *turned]
        details = {
            **base.details,
            **details,
            "defender": actor_name,
            "attacks": [*base.details.get("attacks", []), *attacks],  # the first phase's, then ours
            "fight": shown,
            "harm": [*base.details.get("harm", []), *harm],  # the action's, then the foes'
            "pc_max": _top(changes[actor]),
        }
        if fear_reactions:
            details["fear_reactions"] = [*base.details.get("fear_reactions", []), *fear_reactions]
        if gave_up:
            details["gave_up"] = [*base.details.get("gave_up", []), *gave_up]
        if before and defence_slip:
            details["defence_slip"] = defence_slip
        elif not before and (defence_slip or base.details.get("defence_slip")):
            details["slip"] = [
                *details.pop("defence_slip", []),
                *base.details.get("slip", []),
                *defence_slip,
            ]
        full = Resolution(base.success, base.summary, [*base.deltas, *changes.deltas], details)
        return full, None

    def _morale(self, fight: JSON, changes: _Changes, eid: str) -> str | None:
        """Why a foe's morale may break now, or ``None`` (D-035, issue #317): it is badly hurt,
        most of its side is down, or its leader is down (issue #370). Each reason is put to the
        AI as GM once a fight; a foe the pack marks ``never_breaks`` never gives up."""
        char = changes[eid]
        if char.get("never_breaks") or eid in fight["pcs"] or char.get("companion") is True:
            return None
        if char.get(monsters.BREAKS) in ("never", "first_blood", "half"):
            return None  # the setting says when it breaks, and code applies it (D-198)
        reasons = []
        if "max_hp" in char and 0 < char["hp"] * 2 <= char["max_hp"]:
            reasons.append("it is badly hurt")
        side = [
            f
            for f in fight["fighters"]
            if f not in fight["pcs"] and changes[f].get("companion") is not True
        ]
        down = [f for f in side if not fights.can_fight(fight, f, changes[f])]
        if len(side) > 1 and len(down) * 2 > len(side):
            reasons.append("most of its side is down")
        if not char.get("leader") and any(changes[f].get("leader") for f in down):
            reasons.append("its leader is down")  # issue #370
        asked = fight.get("morale", {}).get(eid, [])
        return next((r for r in reasons if r not in asked), None)

    def _give_up(
        self,
        changes: _Changes,
        state: JSON,
        fight: JSON,
        eid: str,
        pick: JSON,
        dice: Dice,
        harm: list[JSON],
        slip: list[list[str]],
    ) -> JSON:
        """A foe surrenders, or flees: it breaks away with its movement, and the rule for
        leaving melee applies; once away it leaves the scene (D-035, issue #317)."""
        char, name = changes[eid], changes.name(eid)
        if pick.get("target") == "surrender":
            changes.set(eid, "surrendered", True)  # kept after the fight record is gone
            return {**fight, "out": {**fight.get("out", {}), eid: "surrendered"}}
        apart = fights.distance(fight, eid)
        near = [
            p
            for p in dict.fromkeys([*fight["pcs"], *fight["fighters"]])
            if p != eid
            and self._party(fight, p, changes[p])
            and fights.can_fight(fight, p, changes[p])
            and self._wielded(changes[p]) is not None
            and fights.distance(fight, eid, p) <= self._reach(self._wielded(changes[p]))
        ]
        evade = self._defend("dodge", char, name, dice, npc=True) if near else None
        if evade is not None and not evade.success:
            details: JSON = {}
            for pc in near:  # each one it breaks away from strikes at it
                fight, blow = self._free_blow(
                    changes, {**state, "fight": fight}, fight, pc, eid, dice, harm, details
                )
                if blow is not None:
                    slip.append([blow["name"], f"free attack on {name}: {blow['damage']} damage"])
            slip.extend(details.get("slip", []))
            if not fights.can_fight(fight, eid, changes[eid]):
                return fight  # cut down as it ran
        fight = fights.with_distance(fight, eid, apart + (self._movement(char) or 0))
        changes.deltas.append(StateDelta("remove", SCENE_TARGET, "present", eid))
        return {**fight, "out": {**fight.get("out", {}), eid: "fled"}}

    @staticmethod
    def _fates(
        changes: _Changes,
        fight: JSON,
        chosen: list[JSON],
        ask: bool,
        log: list[str],
        details: JSON,
    ) -> JSON | None:
        """As a fight ends, every foe left at 0 HP dies or lives (D-035, issue #316): the AI as
        GM picks with a reason, and a missing pick means death. A survivor gets 1 HP back.
        With ``ask``, return the first pick still to make instead."""
        fates: list[JSON] = []
        for eid in dict.fromkeys([*fight["fighters"], *fight.get("joining", [])]):
            char = changes[eid]
            if (
                eid in fight["pcs"]
                or char.get("companion") is True
                or char.get("hp") != 0
                or char.get("dead")
                or char.get(fights.KNOCKED_OUT)
                or char.get(monsters.BANISHED)  # it comes back on its own (D-113)
            ):
                continue
            name = changes.name(eid)
            if not chosen and ask:
                return {
                    "kind": "fate",
                    "foe": eid,
                    "name": name,
                    "options": (("dies", "Dies of their wounds"), ("lives", "Lives, badly hurt")),
                    "log": tuple(log),
                    "waits": (),
                    "question": f"The fight is over and {name} lies at 0 HP. Do they die or "
                    "live? Give a short reason.",
                }
            pick = chosen.pop(0) if chosen else {}
            lives = pick.get("target") == "lives"
            if lives:
                changes.set(eid, "hp", 1)
            else:
                changes.set(eid, "dead", True)
            fate: JSON = {"name": name, "fate": "lives" if lives else "dies"}
            if isinstance(pick.get("reason"), str) and pick["reason"].strip():
                fate["reason"] = pick["reason"].strip()
            fates.append(fate)
        if fates:
            details["fates"] = fates
        return None

    @staticmethod
    def _party_surprise(action: Action, state: JSON) -> list[str]:
        """The player characters who attack by surprise as a new fight begins (D-047): in
        the party, present, alive and with HP. Empty when foes surprise, or a fight is on."""
        if not action.foes or state.get("fight"):
            return []
        party = state.get("party") or [action.actor]
        here = (state.get("scene") or {}).get("present", party)
        ents = state["entities"]
        return [
            e
            for e in action.surprise
            if e in party
            and (e == action.actor or e in here)
            and "hp" in ents[e]
            and not ents[e].get("dead")
        ]

    def _sneaking(self, party: list[str], state: JSON, dice: Dice) -> tuple[list[str], list[JSON]]:
        """Each player character attacking by surprise first rolls the pack's sneak skill
        (book p. 43, issue #410): who succeeds keeps the surprise, who fails draws a card as
        usual. Returns those who succeeded, and each roll for the narrator."""
        skill = self.pack.sneak_skill
        assert skill is not None
        kept: list[str] = []
        rolls: list[JSON] = []
        for pc in party:
            char = state["entities"][pc]
            name = entity_title(char) or pc
            attribute, chance = self._target(char, skill, name)
            banes = self._condition_banes(char, attribute, skill)
            boons = treasure.item_boons(char, skill, records(state))
            roll = roll_under(chance, boons, banes, dice, f"{name} {skill} to sneak up", by=pc)
            if roll.success:
                kept.append(pc)
            rolls.append(
                {"name": name, "roll": roll.kept, "chance": chance, "success": roll.success}
            )
        return kept, rolls

    def _ambush(
        self, changes: _Changes, party: list[str], taken: dict[str, int], dice: Dice
    ) -> list[JSON]:
        """Each player character caught in an ambush rolls the pack's awareness skill (book
        p. 43, D-118); who fails gets one of the bottom cards left, drawn at random, written
        into ``taken``. Returns each roll for the narrator."""
        look = self.pack.awareness_skill
        if look is None:
            return []
        rolls, caught = [], []
        for pc in party:
            char, name = changes[pc], changes.name(pc)
            attribute, chance = self._target(char, look, name)
            banes = self._condition_banes(char, attribute, look)
            boons = treasure.item_boons(char, look, changes.found)
            roll = roll_under(
                chance, boons, banes, dice, f"{name} {look} to notice an ambush", by=pc
            )
            rolls.append(
                {"name": name, "roll": roll.kept, "chance": chance, "success": roll.success}
            )
            if not roll.success:
                caught.append(pc)
        free = [n for n in range(1, fights.CARDS + 1) if n not in taken.values()]
        bottom = free[len(free) - len(caught) :] if caught else []
        for pc in caught:
            (pick,) = dice.roll(1, len(bottom), label=f"{changes.name(pc)} bottom card")
            taken[pc] = bottom.pop(pick - 1)
        return rolls

    @staticmethod
    def _surprise_cards(
        action: Action,
        party: list[str],
        picks: list[JSON],
        groups: dict[str, str],
        ask: bool,
        heroes: int = 0,
    ) -> tuple[dict[str, int], JSON | None]:
        """The round 1 cards of those who attack by surprise (book p. 41, D-047).

        Each surprising player character picks any card still free, in the order the AI as
        GM named them; a pick skipped, or not a free card, takes the lowest free card. With
        ``ask``, the first one without a pick is returned as pending instead. Surprising
        foes take the lowest free cards, a group of common foes one card together, but leave
        one card for each of the ``heroes`` player characters in the fight; any left over
        draw as usual (and share the last card past ten, D-046).
        """
        free = list(range(1, fights.CARDS + 1))
        chosen: dict[str, int] = {}
        if party:
            for i, pc in enumerate(party):
                if i >= len(picks):
                    if ask:
                        return chosen, {"kind": "card", "pc": pc, "free": free}
                    option = None
                else:
                    option = picks[i].get("option")
                card = int(option) if option in [str(n) for n in free] else free[0]
                chosen[pc] = card
                free.remove(card)
            return chosen, None
        foe_ids = [f.id for f in action.foes]
        dealt: dict[str, int] = {}
        for foe in (e for e in action.surprise if e in foe_ids):
            group = groups.get(foe)
            if group in dealt:
                chosen[foe] = dealt[group]
                continue
            if len(free) <= heroes:
                break  # every player character still gets a card of their own
            chosen[foe] = free.pop(0)
            if group is not None:
                dealt[group] = chosen[foe]
        return chosen, None

    @staticmethod
    def _still_up(state: JSON) -> list[str]:
        """The foes still up and in the scene in the fight going on, those waiting to join
        included (D-133)."""
        fight, chars = state["fight"], state["entities"]
        here = (state.get("scene") or {}).get("present", [])
        return [
            e
            for e in dict.fromkeys([*fight["fighters"], *fight.get("joining", [])])
            if e not in fight["pcs"]
            and e in chars
            and e in here
            and fights.can_fight(fight, e, chars[e])
        ]

    @staticmethod
    def _newcomers(action: Action, state: JSON, foes: list[Foe]) -> list[Foe]:
        """The foes named during a fight, without accidental side changes (issue #227). A
        newcomer joins the party's foes when the player attacks them, or a foe of the same
        sort (a person, or an animal or monster) is still up in the fight. Otherwise only
        someone who wasn't looking on during the fight may start a new one."""
        fight, chars = state["fight"], state["entities"]
        here = (state.get("scene") or {}).get("present", [])
        known = {*fight["fighters"], *fight.get("joining", [])}
        up = [
            e
            for e in known
            if e not in fight["pcs"]
            and e in chars
            and e in here
            and fights.can_fight(fight, e, chars[e])
            and chars[e].get("hp", 1) > 0
        ]
        target = action.params.get("target") if action.kind == "attack" else None

        def beast(foe: Foe | str) -> bool:
            eid = foe if isinstance(foe, str) else foe.id
            word = chars[eid].get("creature") or (None if isinstance(foe, str) else foe.creature)
            return word in fights.BEASTS

        watched = fight.get("bystanders", [])
        kept = [
            f
            for f in foes
            if f.id in known
            or f.id == target
            or any(beast(f) == beast(e) for e in up)
            or (not up and f.id not in watched)
        ]
        for f in foes:
            if f not in kept:
                logger.info("%s stays out of the fight: no reason to side against the party", f.id)
        return kept

    @staticmethod
    def _crowd(fight: JSON, changes: _Changes, state: JSON) -> int:
        """How many foes may attack in a round (issue #227): two when one player character
        or companion is left on their feet, so the rest circle and wait, else five."""
        here = (state.get("scene") or {}).get("present", [])
        side = [
            *fight["pcs"],
            *(e for e in here if e not in fight["pcs"] and changes[e].get("companion") is True),
        ]
        standing = [
            e
            for e in dict.fromkeys(side)
            if e in state["entities"]
            and fights.can_fight(fight, e, changes[e])
            and changes[e].get("hp", 1) > 0
        ]
        return 2 if len(standing) <= 1 else 5

    def _starts_brawl(self, action: Action, changes: _Changes, foes: list[Foe]) -> bool:
        """Whether a new fight is a brawl (issue #226): a person is in it, and the first
        blow is the player's with bare hands or something to hand, or the foes' when every
        person among them holds such a thing. Animals and monsters never brawl."""
        people = [f for f in foes if fights.brawler(changes[f.id])]
        if not people:
            return False
        if action.kind == "attack":
            weapon = self._wielded(changes[action.actor])
            return weapon is not None and weapon.brawl
        held = [self._weapon(changes[f.id]) for f in people]
        return all(w is not None and w.brawl for w in held)

    @staticmethod
    def _targets(fight: JSON | None, actor: str, changes: _Changes, state: JSON) -> list[str]:
        """The player characters a foe may attack: in the fight, present, alive and still in
        it; the character whose turn it is first (the default when no pick is made)."""
        here = (state.get("scene") or {}).get("present", [actor])
        pcs = [actor, *((fight or {}).get("pcs") or state.get("party") or [])]
        return [
            p
            for p in dict.fromkeys(pcs)
            if (p == actor or p in here)
            and "hp" in changes[p]
            and not changes[p].get("dead")
            and not fights.is_out(fight, p)
        ]

    @staticmethod
    def _npc_waits(
        fight: JSON | None,
        foe: str,
        changes: _Changes,
        done: list[str],
        fighting: list[Foe],
        before: bool,
    ) -> list[str]:
        """Who a non-player character may swap cards with on its turn (D-049): someone with
        a later card who hasn't acted, reacted or waited, a group sharing a card once. A
        monster never waits, nor does anyone sharing its card, nor a group once one of it has
        acted. Before
        the player character's own action it swaps only with other foes, so that character's
        turn stays theirs."""
        if fight is None:
            return []
        cards = fight["cards"]
        mine = cards.get(foe)
        # Everyone on the card moves with it (``_swap``), so one monster among them, or one
        # who has acted, keeps the whole card where it is.
        card = [e for e, n in cards.items() if n == mine and e not in fight["pcs"]]
        if mine is None or any(
            e in done or e in fight.get("reacted", []) or changes[e].get("creature") == "monster"
            for e in card
        ):
            return []
        foes = {f.id for f in fighting}
        firsts: dict[int, str] = {}
        for e in fights.acting_order(fight):
            if cards[e] <= mine or e in done or e in fight.get("waited", []):
                continue
            if e in fight.get("reacted", []):
                continue  # a parry, dodge or help used up their turn: they have had it
            if e in fight["pcs"]:
                ok = not before and fights.takes_turn(fight, e, changes[e])
            else:
                ok = e in foes and fights.can_fight(fight, e, changes[e])
            if ok:
                firsts.setdefault(cards[e], e)
        return list(firsts.values())

    @staticmethod
    def _turns(
        fight: JSON,
        defender: str,
        foes: list[Foe],
        changes: _Changes,
        before: bool,
        waited: bool,
    ) -> tuple[list[Foe], list[str], bool]:
        """The foes who act now, who has had their turn, and whether the round ends (D-044).

        ``before`` the defender's action: the foes still to act with a lower card than the
        first player character still to act, normally the defender. After it: the defender has
        had their turn if it was theirs (not when they waited, or when a fight they started
        has another character's card first, D-046), and the foes still to act go in card
        order until a player character who still has a turn is next. When none is, the round
        ends. A foe who has just joined has no card until the next round.
        """
        named = {f.id: f for f in foes}
        done = list(fight.get("acted", []))
        order = fights.slots(fight)  # a monster with Ferocity once for each card (D-062)
        chars = {p: changes[p] for p in fight["pcs"] if p in fight["cards"]}
        first = fights.next_pc(fight, chars)
        reacted = set(fight.get("reacted", []))
        if before:
            mine = fight["cards"].get(first or defender)
            now = [
                e
                for n, e in order
                if e in named
                and e not in done
                and e not in reacted
                and mine is not None
                and n < mine
            ]
            return [named[e] for e in now], done, False
        if not waited and defender not in done and first == defender:
            done.append(defender)
        now = []
        for _, eid in order:
            if eid in done:
                continue
            if eid in fight["pcs"]:
                if fights.takes_turn(fight, eid, changes[eid]):
                    return [named[e] for e in now], done, False  # their turn is next
                continue
            if eid in named and eid not in reacted:
                now.append(eid)
        return [named[e] for e in now], done, True

    def _once(self, fight: JSON | None, actor: str, ability: str) -> None:
        """A free ability that works once a turn (D-140)."""
        if ability in fights.turn_used(fight, actor)["free"]:
            raise IntentError(f"{ability} can be used only once a turn")

    def _turn_after(
        self, fight: JSON, action: Action, resolution: Resolution | None, changes: _Changes
    ) -> JSON | None:
        """What the character whose turn it is has used of it after this action, or ``None``
        when the turn is over (D-056): they held back or are done, did something with no
        rule (said or tried something the rules don't cover), can no longer act, or have used
        their action and have no movement left."""
        actor, kind = action.actor, action.kind
        details = resolution.details if resolution else {}
        used = fights.turn_used(fight, actor)
        if details.get("fear_turn"):
            return None
        if kind in ("fear", *GM_CALLS) and fights.can_fight(fight, actor, changes[actor]):
            return used
        if details.get("refused") and fights.can_fight(fight, actor, changes[actor]):
            return used  # a refused order uses nothing and ends nothing
        if kind in ("release", "put_down", *gear.FREE) or details.get("free_ability"):
            used["moved"] += details.get("closed", 0) - details.get("spurred", 0)  # D-140
            if details.get("once"):  # a free blow or a spur, once a turn (D-140)
                used["free"] = [*used["free"], details["once"]]
            return used
        if details.get("stuck"):  # too laden to move this round (#323)
            used["moved"] += details["stuck"]
            used["stuck"] = True
            return used
        if kind not in (*ACTIONS, *FREE_ACTIONS, "move"):
            return None
        if kind == "move":
            used["moved"] += details.get("moved", 0)
            if details.get("dash"):
                used.update(dash=True, action=True)
            if details.get("retreat"):
                used["action"] = True
        elif kind == "cast" and details.get("free_cast"):
            if details["free_cast"] == "second":
                used["second"] = True
        elif kind in ACTIONS:
            if kind == "cast" and details.get("spell"):
                used["cast"] = details["spell"]["name"]
            used["action"] = True
            used["moved"] += details.get("closed", 0)
        elif kind in FREE_ACTIONS:
            used["free"] = [*used["free"], kind]
        char = changes[actor]
        if not fights.can_fight(fight, actor, char) or actor in fight.get("reacted", []):
            return None
        if used["action"] and self._left({**fight, "turn": used}, actor, char) <= 0:
            return None
        return used

    def _foe_roll(
        self,
        char: JSON,
        boons: list[str],
        dice: Dice,
        name: str,
        label: str,
        extra: list[str] | None = None,
        found: Mapping[str, JSON] | None = None,
    ) -> D20Roll:
        """A foe's attack roll: its stopgap chance (D-033), else its sheet's weapon skill
        with the same banes a player character would get (D-054), plus ``extra``."""
        if "attack" in char and not char.get("dropped_weapon"):
            dazed = [f"dazed ({char[abilities.DAZED]})"] if char.get(abilities.DAZED) else []
            return roll_under(char["attack"], boons, [*(extra or []), *dazed], dice, label)
        weapon = self._wielded(char)
        if weapon is None or equipment.unusable(char, weapon, char.get("weapon")):
            return _rolled(0, NATURAL_FAILURE)
        attribute, chance = self._target(char, weapon.skill, name, npc=True)
        banes = self._condition_banes(char, attribute, weapon.skill)
        banes += self._weapon_banes(char, weapon) + (extra or [])
        banes += perils.melee_banes(char)
        boons = [*boons, *treasure.item_boons(char, weapon.skill, found or {})]  # D-137
        return roll_under(chance, boons, banes, dice, label)

    def _npc_attack_abilities(
        self,
        changes: _Changes,
        foe: str,
        target: str,
        boons: list[str],
        ranged: bool,
        moved: bool,
    ) -> tuple[list[abilities.Ability], list[str]]:
        """An NPC uses its fitting attack abilities on its own while its WP lasts (D-093):
        boons now, and extra damage kept for a hit. Returns the extra damage and the names
        of the boons used."""
        char = changes[foe]
        weapon = self._wielded(char)
        wp = char.get("wp", 0) if type(char.get("wp")) is int else 0
        strike = abilities.Strike(
            target,
            changes[target],
            weapon.skill if weapon else "",
            bool(weapon and weapon.grip == 2),
            bool(weapon and weapon.subtle),
            weapon is None or weapon is self.pack.weapons.get(self.pack.unarmed),
            ranged,
            moved,
            False,
            changes.clock,
            DAY,
        )
        extra: list[abilities.Ability] = []
        used: list[str] = []
        for ability in abilities.held(self.pack.abilities, char):
            if ability.effect not in ("attack_boon", "extra_damage") or ability.wp > wp:
                continue
            if abilities.attack_reason(ability, char, strike):
                continue
            wp -= ability.wp
            if ability.effect == "extra_damage":
                extra.append(ability)
            else:
                boons.append(ability.name)
                used.append(ability.name)
        if used:
            changes.set(foe, "wp", wp + sum(a.wp for a in extra))
        return extra, used

    def _foe_damage(
        self,
        char: JSON,
        target: JSON,
        roll: D20Roll,
        dice: Dice,
        name: str,
        prone: bool = False,
        *,
        weapon_only: bool = False,
        raw: bool = False,
        critical: str = "double",
        extra_dice: tuple[tuple[int, int], ...] = (),
    ) -> int:
        """A foe's hit: its damage die (a sheet's weapon dice and damage bonus), doubled on a
        critical hit, plus the pack's die against someone prone, less the target's armor."""
        weapon = (
            None
            if "damage" in char and not weapon_only and not char.get("dropped_weapon")
            else self._wielded(char)
        )
        dice_of = (1, char["damage"]) if weapon is None else weapon.damage
        kind = char.get("damage_type") if weapon is None else next(iter(weapon.types), None)
        net = 0 if weapon is None else weapon.damage_boon - _penetrates(weapon, kind)  # D-140
        damage = _damage_roll(dice_of, net, dice, f"{name} damage")
        if roll.natural == NATURAL_SUCCESS and critical == "double":
            damage += _damage_roll(dice_of, net, dice, f"{name} critical")
        if weapon is not None:
            damage += self._bonus(char, weapon, dice, name)
            if weapon.harmless:
                return 0
            if weapon.unarmed or weapon is self.pack.weapons.get(self.pack.unarmed or ""):
                for piece, _, armor in self._worn_armor(char):  # spikes on armor (D-140)
                    if armor.unarmed_die:
                        damage += sum(dice.roll(1, armor.unarmed_die, label=f"{name} {piece}"))
        if prone and self.pack.prone_damage:
            damage += sum(dice.roll(1, self.pack.prone_damage, label=f"{name} prone damage"))
        for more in extra_dice:  # an NPC's extra-damage ability (D-093)
            damage += sum(dice.roll(*more, label=f"{name} ability damage"))
        if raw or critical == "armor":
            return damage
        armor = (
            self._armor(target, kind)
            if weapon is None
            else self._armor_against(target, kind, weapon, 0, 1)
        )
        return max(0, damage - armor)

    def _movement(self, char: JSON) -> int | None:
        """A character's movement in meters: their own, else the pack's; ``None`` when the
        pack has no movement rules (D-056)."""
        if self.pack.movement is None:
            return None
        own = riding.movement(self, char) or char.get("fly") or char.get("movement")  # D-115
        own = lasting.movement(char, own if _whole(own, 0) else self.pack.movement)
        for injury in char.get("injuries") or []:  # a broken leg or a lost toe (issue #407)
            if injury.get("movement") == "half":
                own //= 2
            elif _whole(injury.get("movement"), 1):
                own = max(0, own - injury["movement"])
        return perils.movement(self, char, own)

    def _left(self, fight: JSON | None, eid: str, char: JSON) -> int:
        """The meters of movement left in the character's turn (D-056)."""
        used = fights.turn_used(fight, eid)
        if used.get("stuck") or lasting.held(char) or char.get(monsters.CARRIED):
            return 0  # stuck (#323), held by a spell or a monster, or carried aloft (D-111)
        full = (self._movement(char) or 0) * (2 if used["dash"] else 1)
        return max(0, full - used["moved"])

    def _move(self, action: Action, state: JSON, dice: Dice) -> Resolution:
        """Move toward one foe or away from all of them, with the movement left this turn;
        leaving melee takes an evade roll each time. A dash takes the action and doubles the
        movement (D-056)."""
        fight, chars, pack = state.get("fight"), state["entities"], self.pack
        if not fight or not pack.movement:
            raise IntentError("there is nowhere to move in this fight")
        char = chars[action.actor]
        name = entity_title(char) or action.actor
        if not fights.can_fight(fight, action.actor, char):
            raise IntentError(f"{name} can't move now")
        if fights.is_prone(fight, action.actor):
            raise IntentError(f"{name} is prone: stand up first (a free action)")
        dash = bool(action.params.get("dash"))
        used = fights.turn_used(fight, action.actor)
        retreat = bool(action.params.get("retreat")) and pack.gear.special_attacks  # D-140
        shield = char.get("shield")
        whole = shield and shield not in (char.get("broken_weapons") or [])
        if retreat and (not whole or used["action"]):
            raise IntentError(f"{name} needs a whole shield and their action to retreat")
        if retreat and dash:
            raise IntentError(f"{name} can't retreat and dash with one action")
        if dash and used["action"]:
            raise IntentError(f"{name} has already used their action this turn and can't dash")
        if dash and monsters.blind(char, state.get("clock", 0)):
            raise IntentError(f"{name} is blinded and can't dash")  # D-111
        if dash and surroundings.in_dark(fight, char, monsters.sheet(self, char)):
            raise IntentError(f"{name} can't dash in the dark")  # issue #411
        if dash:
            used = {**used, "dash": True}
        meters = self._left({**fight, "turn": used}, action.actor, char)
        if meters <= 0:
            raise IntentError(f"{name} has no movement left this turn")
        if door := tools.door_cost(action.params, self._movement(char) or 0, name):
            if door >= meters:  # opening it takes half the movement (issue #412)
                raise IntentError(f"{name} has too little movement left to open the door")
            meters -= door
        if not used["moved"] and (stuck := self._laden(action.actor, state, dice)):
            # Too laden to move this round: the rest of the movement is gone.
            return replace(stuck, details={**stuck.details, "stuck": meters})
        if fell := self._footing(action, state, dice, meters):
            return fell
        toward = action.params.get("toward")
        up = self._foes_up(state)
        if toward is not None and toward not in up:
            raise IntentError(f"{toward!r} is not a foe to move toward")
        if toward is not None:
            meters = min(meters, fights.distance(fight, toward, action.actor))  # never past
            if meters <= 0:
                raise IntentError(
                    f"{name} is already next to {entity_title(chars[toward]) or toward}"
                )
        walked: JSON | None = None
        to = action.params.get("to")
        if fights.at(fight, action.actor) is not None and isinstance(to, str):  # D-120
            square = parse_square(to)
            if square is None:
                raise IntentError(f"{to!r} is not a square name like D8")
            try:
                walked = fights.walk_to(fight, action.actor, square, meters)
            except ValueError as exc:
                raise IntentError(f"{name} can't move to {to.upper()}: {exc}") from None
        elif fights.at(fight, action.actor) is not None:  # on a board the character walks
            walked = self._walk(fight, action.actor, toward, meters)
        if walked is not None:
            if walked == fight:
                raise IntentError(f"{name} has no free square to move to")
            way = fights.route(fight, walked, action.actor)[:-1]  # moving past counts too
            close = [
                f
                for f in up
                if any(fights.meters_from(fight, sq, f) <= self._foe_reach(chars[f]) for sq in way)
            ]
            leaving = [
                f
                for f in close
                if fights.distance(walked, f, action.actor) > self._foe_reach(chars[f])
            ]
            meters = fights.walked(fight, walked, action.actor)
        else:
            close = [f for f in up if fights.distance(fight, f) <= self._foe_reach(chars[f])]
        if walked is not None:
            pass  # who it leaves behind is known already
        elif toward is not None:  # closing on one foe leaves the others in reach behind (#177)
            close = [f for f in close if f != toward]
            leaving = [
                f for f in close if fights.distance(fight, f) + meters > self._foe_reach(chars[f])
            ]
        else:
            leaving = close
        deltas: list[StateDelta] = []
        free: list[JSON] = []
        harm: list[JSON] = []
        details: JSON = {"free": free, "harm": harm, "pc_max": _top(char)}
        if leaving and not retreat and (evade := riding.skill(self, char) or pack.evade_skill):
            attribute, chance = self._target(char, evade, name)
            banes = self._condition_banes(char, attribute, evade) + riding.banes(self, char)
            if banes:
                details["slip"] = [["Bane", r] for r in banes]
            roll = roll_under(
                chance,
                treasure.item_boons(char, evade, records(state)),
                banes,
                dice,
                f"{evade} roll",
                by=action.actor,
            )
            if not roll.success:
                # Each foe left behind gets a free attack that can't be parried or dodged.
                changes = _Changes(state)
                for foe in leaving:
                    fight, blow = self._free_blow(
                        changes, state, fight, foe, action.actor, dice, harm, details
                    )
                    if blow is not None:
                        free.append(blow)
                deltas = changes.deltas
                down = changes[action.actor]
                if down.get("dead") or (char["hp"] > 0 and down["hp"] == 0):  # felled by the blows
                    return Resolution(
                        False,
                        f"{name} fails to break away and falls",
                        [*deltas, StateDelta("set", FIGHT_TARGET, "", fight)]
                        if fight != state.get("fight")  # a row's effect moved someone
                        else deltas,
                        details,
                    )
        if walked is not None:
            fight = {**fight, "board": walked["board"]}  # after any free blows
        elif toward:
            fight = fights.with_distance(fight, toward, fights.distance(fight, toward) - meters)
        if walked is None:
            for foe in close if toward else up:
                fight = fights.with_distance(fight, foe, fights.distance(fight, foe) + meters)
        word = "closes in on" if toward else "moves away from"
        target = (entity_title(chars[toward]) or toward) if toward else "the foes"
        if walked is not None and isinstance(to, str):
            word, target = "moves to", to.strip().upper()
        failed = " after failing to evade" if free else ""
        barb = None
        if char.get(kit.BARBED) and meters:  # a barbed arrow tears (D-140)
            torn = _Changes(_applied(state, deltas))
            barb = kit.barb_hurt(self, torn, action.actor, True, harm)
            deltas = [*deltas, *torn.deltas]
        return Resolution(
            not free,
            f"{name} {word} {target}{failed}"
            + (" behind their shield, using their action" if retreat else "")
            + (f"; {barb}" if barb else ""),
            [*deltas, StateDelta("set", FIGHT_TARGET, "", fight)],
            {**details, "moved": meters + door, "dash": dash, "retreat": retreat},
        )

    @staticmethod
    def _walk(fight: JSON, eid: str, toward: str | None, meters: int) -> JSON:
        """The fight with ``eid`` walked ``meters`` on the board: toward a foe, or away from
        the nearest ones (D-120)."""
        if toward is not None:
            apart = fights.distance(fight, toward, eid)
            return fights.with_distance(fight, toward, apart - meters, walker=eid)
        return fights.with_distance(fight, eid, fights.distance(fight, eid) + meters)

    @staticmethod
    def _party(fight: JSON | None, eid: str, char: JSON) -> bool:
        """Whether a fighter is on the player's side: a player character or a companion."""
        return eid in (fight or {}).get("pcs", [eid]) or char.get("companion") is True

    def _free_blow(
        self,
        changes: _Changes,
        state: JSON,
        fight: JSON | None,
        attacker: str,
        target: str,
        dice: Dice,
        harm: list[JSON],
        details: JSON,
    ) -> tuple[JSON | None, JSON | None]:
        """A free attack that can't be parried or dodged: a monster's row hits, anyone else
        rolls. ``None`` for someone with nothing to attack with."""
        char, victim = changes[attacker], changes[target]
        name = changes.name(attacker)
        if (
            not self._party(fight, attacker, char)
            and "attack" not in char
            and ("foe_kind" not in char)
        ):
            return fight, None  # a foe with no fight numbers yet
        if self._party(fight, attacker, char) and self._wielded(char) is None:
            return fight, None
        monster = self._monster_row(changes, attacker, dice, name)
        effects: list[str] = []
        if monster is not None:  # it hits, with its row's damage and effect
            hit = D20Roll(SIDES, (), 0, True)
            low = fights.is_prone(fight, target)
            damage, meters = monsters.blow(self, monster, char, victim, dice, name, low)
            fight, effect = self._monster_effect(
                monster, state, fight, changes, attacker, target, dice, target, damage, meters,
                harm,
            )  # fmt: skip
            effects = [monster.text, *effect.get("log", [])]
            details.setdefault("slip", []).extend(effect.get("slip", []))
            if monster.weapon and monsters.has_weapon(self, char) and fight is not None:
                slip = details["slip"]
                for d in self._weapon_effects(  # an armed row's weapon (D-140)
                    attacker, target, victim, self._wielded(char), damage, dice, slip, fight
                ):
                    if d.target == FIGHT_TARGET:
                        fight = d.value
                    else:
                        changes.set(d.target, d.path, d.value)
        else:
            hit = self._foe_roll(char, [], dice, name, f"{name} free attack", found=changes.found)
            damage = self._foe_damage(char, victim, hit, dice, name) if hit.success else 0
            used = (
                None if "damage" in char and not char.get("dropped_weapon") else self._wielded(char)
            )
            if hit.success and used is not None and fight is not None:  # D-140
                slip = details.setdefault("slip", [])
                for d in self._weapon_effects(
                    attacker, target, victim, used, damage, dice, slip, fight
                ):
                    if d.target == FIGHT_TARGET:
                        fight = d.value
                    else:
                        changes.set(d.target, d.path, d.value)
        self._hurt(changes, target, damage, self._party(fight, target, victim), True, harm)
        blow: JSON = {"name": name, "hit": hit.success, "damage": damage}
        if effects:
            blow["effects"] = effects
        return fight, blow

    def _hurt(
        self,
        changes: _Changes,
        eid: str,
        damage: int,
        pc: bool,
        fresh: bool,
        harm: list[JSON],
        brawl: bool = False,
    ) -> None:
        """Damage lands on ``eid``: HP goes down, and the rules for 0 HP follow (D-035).

        ``pc`` marks a player character, who drops and rolls for death; anyone else only dies
        outright. ``fresh`` says the first death roll is not due until next turn. A ``brawl``
        blow knocks out at 0 HP instead: no death rolls, no instant death (issue #226)."""
        char, rules, name = changes[eid], self.pack.death, changes.name(eid)
        hp = _hp(char, name)
        if not damage or char.get("dead"):
            return
        if hp - damage <= 0 and monsters.banish(changes, eid, harm):
            return  # it returns after a shift (D-113)
        if char.get("flock_hp"):  # a blow fells one of a flock at most (D-109)
            damage = min(damage, hp - (monsters.members(char) - 1) * char["flock_hp"])
        if char.get("asleep") and not char["asleep"].get("deep"):
            changes.set(eid, "asleep", None)  # a blow wakes a sleeper (issue #363)
        lasting.end_concentration(changes, eid)  # pain breaks concentration (D-101)
        if brawl:
            if hp > 0:
                changes.set(eid, "hp", max(0, hp - damage))
                if damage >= hp:
                    changes.set(eid, fights.KNOCKED_OUT, True)
                    harm.append({"name": name, "what": "is knocked out"})
            return
        changes.set(eid, "hp", max(0, hp - damage))
        if rules is None:
            return
        if damage - hp >= char.get("max_hp", hp):  # down to minus the full HP: dead at once
            changes.set(eid, "dead", True)
            harm.append({"name": name, "what": "dies instantly"})
        elif not pc:
            return
        elif hp > damage:
            return
        elif hp > 0:
            changes.set(eid, "death", {"ok": 0, "fail": 0, "fresh": fresh})
            harm.append({"name": name, "what": "falls"})
        else:  # more damage at 0 HP is a failed death roll
            death = {"ok": 0, **(char.get("death") or {})}
            death["fail"] = death.get("fail", 0) + 1
            changes.set(eid, "death", death)
            died = death["fail"] >= rules.rolls
            if died:
                changes.set(eid, "dead", True)
            harm.append({"name": name, "what": "dies" if died else "fails a death roll"})

    def _hit_deltas(
        self, eid: str, char: JSON, damage: int, brawl: bool = False
    ) -> list[StateDelta]:
        """What a hit does to a foe: HP down, and dead if it takes them to minus the full HP.
        A ``brawl`` blow knocks them out at 0 HP instead (issue #226)."""
        hp = char["hp"]
        deltas = [StateDelta("set", eid, "hp", max(0, hp - damage))]
        if damage and char.get("asleep") and not char["asleep"].get("deep"):
            deltas.append(StateDelta("set", eid, "asleep", None))
        if brawl:
            if damage and damage >= hp > 0:
                deltas.append(StateDelta("set", eid, fights.KNOCKED_OUT, True))
            return deltas
        if self.pack.death and damage and damage - hp >= char.get("max_hp", hp):
            deltas.append(StateDelta("set", eid, "dead", True))
        return deltas

    @staticmethod
    def _downed(state: JSON) -> list[str]:
        """Player characters at 0 HP who are still alive and rolling for death."""
        return [
            eid
            for eid, char in state["entities"].items()
            if char.get("death") is not None and char.get("hp") == 0 and not char.get("dead")
        ]

    @staticmethod
    def _alone(state: JSON, pc: str) -> bool:
        """Whether no other living player character is with ``pc`` (the solo rules)."""
        chars, here = state["entities"], state["scene"]["present"]
        return not any(
            o != pc and o in here and not chars[o].get("dead") for o in state.get("party", [])
        )

    def _death_buttons(self, actor: str, state: JSON) -> tuple[Button, ...]:
        """Rally and Save life, offered while someone is at 0 HP or bleeding (D-140)."""
        downed = self._downed(state)
        chars, me = state["entities"], state["entities"][actor]
        present = (state.get("scene") or {}).get("present", [])
        bleeding = [
            e
            for e in present
            if e in chars
            and e not in downed
            and chars[e].get(equipment.BLEEDING)
            and (e in state.get("party", []) or chars[e].get("companion") is True)
        ]
        if not (downed or bleeding) or self.pack.death is None:
            return ()
        acts = fights.can_fight(state.get("fight"), actor, me)
        alone = self._alone(state, actor)
        rally = [t for t in downed if not chars[t].get("rallied") and (t == actor or acts)]
        save = [t for t in downed if (t == actor and alone) or (t != actor and acts)]
        save += [t for t in bleeding if acts]  # stanch a bleeding wound
        who = entity_title(me) or actor

        def named(ids: list[str]) -> tuple[tuple[str, str], ...]:
            return tuple((e, entity_title(chars[e]) or e) for e in ids)

        stuck = f"{who} can't act now." if not acts and actor not in downed else ""
        return (
            Button("rally", "Rally", bool(rally), stuck or "No one can be rallied.", named(rally)),
            Button(
                "save_life",
                "Save life",
                bool(save),
                stuck or f"{who} can't save anyone now.",
                named(save),
            ),
        )

    def _tend(self, action: Action, state: JSON, dice: Dice) -> Resolution:
        """Rally or save the life of a player character at 0 HP; either takes the action."""
        rules = self.pack.death
        if rules is None:
            raise IntentError("this rules pack has no death rules")
        chars, actor_id = state["entities"], action.actor
        actor = chars[actor_id]
        name = entity_title(actor) or actor_id
        rally = action.kind == "rally"
        target = action.params.get("target") or (actor_id if rally else None)
        stanch = (
            not rally
            and target not in self._downed(state)
            and isinstance(target, str)
            and bool((chars.get(target) or {}).get(equipment.BLEEDING))
        )  # a bleeding wound (D-140)
        if target not in self._downed(state) and not stanch:
            raise IntentError(f"{target!r} is not at 0 HP")
        theirs = entity_title(chars[target]) or target
        alone = self._alone(state, actor_id)
        if rally and chars[target].get("rallied"):
            raise IntentError(f"{theirs} has already rallied")
        if target != actor_id and not fights.can_fight(state.get("fight"), actor_id, actor):
            raise IntentError(f"{name} can't act now")
        if target == actor_id and not rally and not alone and not stanch:
            raise IntentError(f"{name} can't save their own life with others around")
        if target != actor_id and action.params.get("too_far") is True:
            # A rally needs earshot and saving a life needs to be beside them: the GM judges
            # it, there being no positions between friends (issue #409).
            why = _reason(action.params, "too_far_reason")
            verb = "rally" if rally else "save"
            return Resolution(False, f"{name} is too far away to {verb} {theirs}: {why}")
        boons: list[str] = []
        used: list[StateDelta] = []
        if not rally and rules.bandage:  # a counted item, one used each try (issue #327)
            skill, banes = rules.heal_skill, []
            items = carry.carried(actor)
            key = next((k for k in items if k.lower() == rules.bandage.lower()), None)
            if key is None:
                banes.append(f"no {rules.bandage.lower()}")
            else:
                left = {k: n - (k == key) for k, n in items.items()}
                used.append(
                    StateDelta("set", actor_id, "items", {k: n for k, n in left.items() if n})
                )
            boons = [  # carried items that help this skill, such as surgical tools
                k for k in items if (r := carry._rule(self.pack, k)) and skill in r.boon
            ]
        elif not rally:
            skill, banes = (
                rules.heal_skill,
                [] if actor.get("bandages") is True else ["no bandages"],
            )
        elif target == actor_id:
            skill, banes = self.pack.wp_attribute, [] if alone else ["rallying without help"]
        else:
            skill, banes = rules.rally_skill, []
        attribute, chance = self._target(actor, skill, name)
        banes += self._condition_banes(actor, attribute, skill)
        boons = [*boons, *treasure.item_boons(actor, skill, records(state))]  # D-137
        roll = roll_under(
            chance, boons, banes, dice, f"{name} {'rally' if rally else 'save'} roll", by=actor_id
        )
        slip = [["Boon", r] for r in boons] + [["Bane", r] for r in banes]
        slip.append(["Roll", f"{roll.kept} against {chance}"])
        details: JSON = {"slip": slip, "natural": roll.natural, "roll": roll.kept}
        details |= {"skill": skill, "chance": chance, "boons": boons, "banes": banes}  # D-165
        deltas: list[StateDelta] = list(used)
        verb = "rallies" if rally else "tends the bleeding wound of" if stanch else "tries to save"
        if roll.success and rally:
            deltas.append(StateDelta("set", target, "rallied", True))
        elif roll.success and stanch:
            deltas.append(StateDelta("set", target, equipment.BLEEDING, None))
        elif roll.success:
            changes = _Changes(state)
            details["saved"] = self._recover(changes, target, dice)
            if chars[target].get(equipment.BLEEDING):  # saving a life stanches it (D-140)
                changes.set(target, equipment.BLEEDING, None)
            deltas = [*used, *changes.deltas]
        details["tend"] = {"name": name, "target": theirs, "rally": rally, "ok": roll.success}
        word = "succeeds" if roll.success else "fails"
        return Resolution(roll.success, f"{name} {verb} {theirs} and {word}", deltas, details)

    def _recover(self, changes: _Changes, eid: str, dice: Dice) -> JSON:
        """A character back from 0 HP: a die of HP, and a roll for a severe injury."""
        rules, char, name = self.pack.death, changes[eid], changes.name(eid)
        assert rules is not None
        (back,) = dice.roll(1, rules.recover, label=f"{name} HP back", by=eid)
        changes.set(eid, "hp", min(back, char.get("max_hp", back)))
        changes.set(eid, "death", None)
        changes.set(eid, "rallied", False)
        attribute, chance = self._target(char, self.pack.hp_attribute, name)
        banes = self._condition_banes(char, attribute)
        check = roll_under(chance, [], banes, dice, f"{name} injury check", by=eid)
        out: JSON = {"name": name, "injury": None}
        if not check.success:
            (draw,) = dice.roll(1, SIDES, label=f"{name} injury", by=eid)
            row = next(r for r in rules.injuries if draw <= r.up_to)
            days = (
                sum(dice.roll(*row.days, label=f"{name} healing time", by=eid))
                if row.days
                else None
            )
            injury = {"text": row.text, "days": days, "bane": list(row.bane)}
            if days is not None:
                injury["until"] = changes.clock + days * DAY
            if row.play is not None:
                injury["play"] = row.play
                out["play"] = row.play
            if row.hurt is not None:
                injury["hurt"] = list(row.hurt)
            if row.movement is not None:
                injury["movement"] = row.movement
            for flag in ("one_hand", "nightmares"):
                if getattr(row, flag):
                    injury[flag] = True
            creation = self.pack.creation
            if row.weakness and not char.get("companion") and creation and creation.weaknesses:
                fresh = [w for w in creation.weaknesses if w != char.get("weakness")]
                if fresh:  # a changed personality: a new weakness (issue #407)
                    (pick,) = dice.roll(1, len(fresh), label=f"{name} new weakness")
                    changes.set(eid, "weakness", fresh[pick - 1])
                    out["weakness"] = fresh[pick - 1]
            for path, amount in row.loss.items():
                levels = char.get("skills")
                if path in self.pack.skills and isinstance(levels, dict):  # for good (#454)
                    if _whole(levels.get(path), 1):
                        levels = {**levels, path: max(1, levels[path] - amount)}
                        changes.set(eid, "skills", levels)
                elif _whole(char.get(path), 1):
                    changes.set(eid, path, max(1, char[path] - amount))
                    if path in ("max_hp", "max_wp"):
                        resource = path.removeprefix("max_")
                        if char.get(resource, 0) > char[path]:
                            changes.set(eid, resource, char[path])
            changes.set(eid, "injuries", [*char.get("injuries", []), injury])
            out["injury"] = row.text
        return out

    def cannot_act(self, action: Action, state: JSON) -> str | None:
        """A dead character, or one at 0 HP who hasn't rallied, can only rally or be tended."""
        if action.kind in ("fear", *GM_CALLS):
            return None
        actor = state["entities"].get(action.actor)
        if actor is None:
            return None
        who = entity_title(actor) or action.actor
        idle = ("freeform", "hold", *(("rest", "pass_time") if actor.get("asleep") else ()))
        if action.kind not in idle and (why := hazards.cannot_act(actor)):
            return why
        if (bound := prisoners.bound(state, action.actor, action.kind)) is not None:
            return bound
        partner, held = maneuvers.partner(state, action.actor)
        if action.kind == "move" and lasting.held(actor):
            return f"{who} is held fast"
        busy = actor.get(equipment.DONNING)
        if busy and state.get("fight") and action.kind not in (*gear.FREE, "freeform", "wait"):
            return f"{who} is busy with their {busy['slot']}"  # D-140
        if action.kind in ("move", "attack") and actor.get(monsters.CARRIED):
            return f"{who} is carried aloft"
        if (held and action.kind not in ("escape", "freeform", "hold")) or (
            partner and action.kind in ("stand", "move", "wait")
        ):
            return f"{who} is in a grapple"
        if (
            actor.get("frenzy")
            and state.get("fight")
            and action.kind not in ("attack", "move", "freeform")
        ):
            return f"{who} is in a frenzy and can only attack"
        if action.kind == "ability" and abilities.is_free(self.pack.abilities, action.params):
            anywhere = self.pack.abilities[action.params["name"]].effect in abilities.FREE
            return (
                None if state.get("fight") or anywhere else "that ability is used only in a fight"
            )
        if action.kind not in ("freeform", "hold") and action.actor in (
            state.get("fight") or {}
        ).get("reacted", []):
            return f"{who} used their action this round (to parry, dodge or help)"
        if action.kind == "attack" and actor.get(carry.CARRYING):
            return f"{who} is carrying someone and can't fight"
        used = fights.turn_used(state.get("fight"), action.actor)
        spell = self._potion_cast(action, state, False)  # a spell potion is a cast too
        free = spell.kind == "cast" and casting.free_cast(self, action.actor, spell.params, state)
        if action.kind in ACTIONS and used["action"] and not free:
            return f"{who} has already used their action this turn"
        if action.kind in FREE_ACTIONS and action.kind in used["free"]:
            return f"{who} can do that only once a turn"
        if action.kind == "wait" and (used["action"] or used["moved"] or used["free"]):
            return f"{who} has already started their turn and can't wait now"
        due = self.turn_of(state)
        cards = (state.get("fight") or {}).get("cards", {})
        if action.kind != "freeform" and action.actor in cards and due not in (None, action.actor):
            # A fight this character's order started: everyone acts on their card (D-046).
            first = entity_title(state["entities"][due]) or due
            return f"the fight begins, and {first}'s card comes before {who}'s"
        if self.pack.death is None or action.kind in ("rally", "save_life"):
            return None
        if actor.get("dead"):
            return f"{who} is dead"
        if actor.get("hp") == 0 and not fights.can_fight(None, action.actor, actor):
            return f"{who} is at 0 HP and can only try to rally"
        return None

    def upkeep(self, state: JSON, dice: Dice) -> Resolution | None:
        """Death rolls: each player character at 0 HP rolls once a turn, from the turn after
        they fell (D-035). A poison works on the same beat (issue #363)."""
        rules = self.pack.death
        extra = (
            self.pack.poison,
            self.pack.water,
            self.pack.hunger,
            self.pack.experience,
            self.pack.sunlight,
            self.pack.gear.don_time,  # armor half on ticks each round (D-140)
            any(r.oil for r in self.pack.items.values()),  # flames burn down (D-140)
            any(r.light for r in self.pack.items.values()),  # a dropped light goes out
        )
        if rules is None and not any(extra):
            return None
        fight = state.get("fight")
        if fight and fight.get("upkept") == fight["round"]:
            return None  # a round split by a Wait runs its death rolls once (D-042)
        changes, rows, harm = _Changes(state), [], []
        experience.track(self, state, changes)
        poisoned = hazards.upkeep(self, state, changes, dice, harm)
        poisoned += perils.upkeep(self, state, changes, dice, harm)
        poisoned += monsters.upkeep(self, state, changes, dice, harm)
        poisoned += equipment.bleed(self, state, changes, harm)
        poisoned += kit.upkeep(self, state, changes, dice, harm)  # flames (D-140)
        equipment.don_tick(state, changes)
        lights.tidy(state, changes)
        poisoned += needs.upkeep(self, state, changes)
        for eid in self._downed(state) if rules else []:
            char, name = changes[eid], changes.name(eid)  # after bleeding this turn (D-140)
            if char.get("dead"):
                continue
            death = char["death"]
            if death.get("fresh"):
                changes.set(eid, "death", {**death, "fresh": False})
                continue
            attribute, chance = self._target(char, self.pack.hp_attribute, name)
            banes = self._condition_banes(char, attribute)
            roll = roll_under(chance, [], banes, dice, f"{name} death roll", by=eid)
            twice = roll.natural in (NATURAL_SUCCESS, NATURAL_FAILURE)
            if roll.success and perils.drowning(changes[eid]):
                continue  # drowning, only failures count (issue #364)
            key = "ok" if roll.success else "fail"
            new = {**death, key: death[key] + (2 if twice else 1)}
            row: JSON = {"name": name, "success": roll.success, "twice": twice, **new}
            if new["fail"] >= rules.rolls:
                changes.set(eid, "death", new)
                changes.set(eid, "dead", True)
                row["outcome"] = "dead"
            elif new["ok"] >= rules.rolls:
                row.update(self._recover(changes, eid, dice), outcome="recovered")
            else:
                changes.set(eid, "death", new)
            rows.append(row)
        if not changes.deltas:
            return None
        if fight:
            changes.deltas.append(
                StateDelta("set", FIGHT_TARGET, "", {**fight, "upkept": fight["round"]})
            )
        details: JSON = {"deaths": rows} if rules else {}
        if poisoned:  # its own key: the action's harm lines stay as they are
            fell = [line.rstrip(".") for line in self._death_lines({"harm": harm})]
            details["hazard_lines"] = [*poisoned, *fell]
        return Resolution(True, "", changes.deltas, details)

    def campaign_over(self, state: JSON, pcs: list[str]) -> bool:
        """The campaign ends when every player character is dead."""
        chars = state["entities"]
        return bool(pcs) and all(chars[p].get("dead") is True for p in pcs if p in chars)

    def _weapon(self, char: JSON) -> Weapon | None:
        """The weapon in the character's hand, if any. The unarmed entry is never one."""
        name = char.get("weapon")
        return None if name == self.pack.unarmed else self.pack.weapons.get(name)

    def _wielded(self, char: JSON) -> Weapon | None:
        """What the character attacks with: the weapon in hand, else the pack's unarmed
        entry (issue #201). Unarmed can't parry, so defences use ``_weapon``."""
        return self._weapon(char) or self.pack.weapons.get(self.pack.unarmed or "")

    def _foe_reach(self, char: JSON) -> int:
        """How far a foe attacks: a sheet foe's weapon reach, else the pack's (D-054)."""
        if "attack" in char:
            return self.pack.reach
        # A monster row may reach further (D-115).
        return max(self._reach(self._wielded(char)), monsters.row_reach(self, char))

    def _reach(self, weapon: Weapon | None) -> int:
        return weapon.reach if weapon is not None and weapon.reach is not None else self.pack.reach

    def sheet_view(self, character: JSON) -> SheetView:
        """The character sheet's layout (D-157), with each attribute's damage bonus."""
        return sheet_view.view(self.pack, character, lambda a: self._bonus_sides(character, a))

    def _bonus_sides(self, char: JSON, attribute: str | None) -> int | None:
        """The sides of the damage bonus die an attribute gives (0 for none), or ``None`` when
        the character has no such attribute or it gives no bonus."""
        value = char.get(attribute or "")
        if attribute not in self.pack.bonus_attributes:
            return None
        own = char.get("damage_bonus")
        if "foe_kind" in char and _whole(own, 0):  # a foe sheet gives its die (D-054)
            return own
        if not _whole(value, 1):
            return None
        rows = self.pack.bonus
        return next((die for up_to, die in rows if value <= up_to), rows[-1][1] if rows else 0)

    def _bonus(
        self, char: JSON, weapon: Weapon, dice: Dice, name: str, by: str | None = None
    ) -> int:
        """The damage bonus die for the attribute the weapon's skill uses, rolled, or 0."""
        if weapon.no_damage_bonus:
            return 0
        total = 0
        for attribute in weapon.bonus_from or (self.pack.skills.get(weapon.skill),):
            sides = self._bonus_sides(char, attribute)
            total += sum(dice.roll(1, sides, label=f"{name} damage bonus", by=by)) if sides else 0
        return total

    def _can_shove(self, state: JSON, actor: str, target: str) -> bool:
        """Shove (optional rule): the attacker's strength damage bonus must be at least the
        target's. A target with no known strength can't be shoved."""
        strength = self.pack.strength
        attacker, defender = (state["entities"][eid] for eid in (actor, target))
        if any(c.get("creature") == "monster" for c in (attacker, defender)):
            return False
        mine = self._bonus_sides(attacker, strength)
        theirs = self._bonus_sides(defender, strength)
        return mine is not None and theirs is not None and mine >= theirs

    def _worn_armor(self, char: JSON) -> list[tuple[str, str, Armor]]:
        """Worn pieces, by name and slot. A piece still being put on doesn't count yet, a
        lowered visor counts as its other helmet, and a dented piece counts less (D-140)."""
        out = []
        donning = char.get(equipment.DONNING) or {}
        dents = char.get(equipment.DENTS) or {}
        for slot, table in (("armor", self.pack.armor), ("helmet", self.pack.helmets)):
            if (name := char.get(slot)) not in table:
                continue
            if donning.get("slot") == slot and donning.get("on"):
                continue
            piece = table[name]
            if slot == "helmet" and piece.visor in table and char.get(equipment.VISOR):
                piece = table[piece.visor]
            if dents.get(name):
                piece = replace(piece, value=max(0, piece.value - dents[name]))
            out.append((name, slot, piece))
        return out

    def _body_armor(self, char: JSON) -> int:
        """The worn body armor's rating, for abilities that need heavy armor (D-140)."""
        return next((p.value for _, slot, p in self._worn_armor(char) if slot == "armor"), 0)

    def _finery_field(self) -> JSON:
        if not any(a.boon for a in (*self.pack.armor.values(), *self.pack.helmets.values())):
            return {}
        text = "True when the actor's decorated armor or helmet impresses here (once a session)."
        return {"finery": {"type": "boolean", "description": text}}

    def _finery(self, char: JSON, attribute: str) -> str | None:
        """The worn decorated piece that gives a boon on a skill of ``attribute`` (D-140)."""
        worn = self._worn_armor(char)
        return next((n for n, _, a in worn if a.boon is not None and a.boon == attribute), None)

    def _special_fields(self) -> JSON:
        """Attack fields for the special attacks a pack switches on (D-140, issue #598)."""
        if not self.pack.gear.special_attacks:
            return {}
        return {
            "aim": {
                "type": "boolean",
                "description": "True to take aim with a ranged weapon instead of shooting "
                "now: the actor swaps turns with the target and gets a boon on the first shot "
                "at it, unless they do something else first.",
            },
            "drop": {
                "type": "integer",
                "description": "Meters the actor drops onto the target from above, as game "
                "master, for a drop strike.",
            },
            "knock_out": {
                "type": "boolean",
                "description": "On a sneak attack: try to knock the target out, not harm it.",
            },
            "charge": {
                "type": "boolean",
                "description": "A mounted charge, after riding at least 10 m this turn.",
            },
        }

    def _special_attack(
        self,
        action: Action,
        state: JSON,
        dice: Dice,
        char: JSON,
        ranged: bool,
        steps: int,
        sneak: bool,
    ) -> JSON:
        """The special attacks a pack switches on (D-140, issue #598): a mounted charge (a
        bane, one more damage die), a drop strike (a footing roll first: failing it, the
        attacker falls and takes the whole fall) and knocking out on a sneak attack."""
        out: JSON = {"banes": []}
        params, pack = action.params, self.pack
        if not pack.gear.special_attacks:
            return out
        name = entity_title(char) or action.actor
        fight = state["fight"]
        if params.get("charge"):
            animal = riding.mount(self, char)
            rode = fights.turn_used(fight, action.actor)["moved"] + steps
            need = pack.movement or 10
            if ranged or animal is None or not animal.trained or rode < need:
                raise IntentError(
                    f"{name} must ride a combat-trained mount at least {need} m this turn"
                )
            out["banes"].append("mounted charge")
            out["charge"] = True
        if params.get("knock_out"):
            foe = state["entities"][params["target"]]
            if not sneak or foe.get("creature") == "monster":
                raise IntentError("only a sneak attack on someone who isn't a monster knocks out")
            out["knock_out"] = True
        drop = params.get("drop")
        if drop is not None:
            if ranged or type(drop) is not int or drop < 1 or pack.footing_skill is None:
                raise IntentError(f"{name} can only drop onto a foe in melee from above")
            footing = pack.footing_skill
            attribute, chance = self._target(char, footing, name)
            banes = self._condition_banes(char, attribute, footing)
            leap = roll_under(chance, [], banes, dice, f"{name} {footing}", by=action.actor)
            out["drop"] = drop
            if not leap.success:
                changes, harm = _Changes(state), []
                fall = self._fall_total(drop, dice, name, by=action.actor)
                if fall:
                    self._hurt(changes, action.actor, fall, True, True, harm)
                down = fights.with_prone(state["fight"], action.actor, True)
                out["missed"] = Resolution(
                    False,
                    f"{name} misjudges the drop and falls, taking {fall} damage",
                    [*changes.deltas, StateDelta("set", FIGHT_TARGET, "", down)],
                    {"harm": harm, "slip": [["Roll", f"{footing} {leap.kept} against {chance}"]]},
                )
        return out

    def _fall_total(self, meters: int, dice: Dice, name: str, by: str | None = None) -> int:
        """The damage of a fall of ``meters``, or 0 without falling rules."""
        falling = self.pack.falling
        count = perils.fall_dice(self, meters) if falling else 0
        return (
            sum(dice.roll(count, falling.sides, label=f"{name} fall", by=by))
            if falling and count
            else 0
        )

    def _drop_hit(
        self,
        actor: str,
        target: str,
        foe: JSON,
        damage: int,
        meters: int,
        dice: Dice,
        slip: list,
        state: JSON,
        fight: JSON,
    ) -> tuple[int, list[StateDelta]]:
        """A drop strike that lands (D-140): a D6 more, the fall shared (each half, rounded
        up), and the target rolls the evade skill's attribute or falls down."""
        name = entity_title(state["entities"][actor]) or actor
        foe_name = entity_title(foe) or target
        (more,) = dice.roll(1, 6, label=f"{name} drop strike", by=actor)
        fall = self._fall_total(meters, dice, name, by=actor)
        half = -(-fall // 2)
        changes, harm = _Changes(state), []
        if half:
            self._hurt(changes, actor, half, True, True, harm)
        deltas = list(changes.deltas)
        evade = self.pack.evade_skill
        attribute = self.pack.skills.get(evade or "")
        if attribute is not None:
            _, chance = self._target(foe, attribute, foe_name, npc=attribute not in foe)
            if not roll_under(chance, [], [], dice, f"{foe_name} keeps their feet").success:
                down = fights.with_prone(fight, target, True)
                deltas.append(StateDelta("set", FIGHT_TARGET, "", down))
                slip.append(["Drop strike", f"{foe_name} is knocked down"])
        slip.append(["Drop strike", f"{more} more damage; the fall's {fall} damage is shared"])
        return damage + more + half, deltas

    def _find_hit(
        self,
        actor: str,
        target: str,
        foe: JSON,
        damage: int,
        dice: Dice,
        slip: list,
        state: JSON,
    ) -> list[StateDelta]:
        """What the special find in hand does on a hit that harms (D-140): its poison works
        on the target, and a kill drains life back into the wielder."""
        char = state["entities"][actor]
        changes = _Changes(state)
        hit = state["entities"][target]
        down = bool(hit.get("dead")) or hit.get("hp", 1) <= 0  # the state after the blow
        for found, power in treasure.named_powers(char, "poison"):
            if power["slot"] == "weapon" and self.pack.poison is not None and not down:
                pc = target in (state.get("party") or [])
                row = hazards.apply_poison(self, changes, target, power["poison"], dice, pc)
                slip.append([found, row["line"]])
        killed = foe.get("hp", 0) > 0 and down
        for found, power in treasure.named_powers(char, "life_drain") if killed else []:
            if power["slot"] != "weapon":
                continue
            back = sum(dice.roll(*power["dice"], label=f"{found} drains life", by=actor))
            me = changes[actor]
            changes.set(actor, "hp", min(me.get("max_hp", me["hp"]), me["hp"] + back))
            changes.set(actor, "wp", min(me.get("max_wp", me.get("wp", 0)), me.get("wp", 0) + back))
            slip.append([found, f"drains {back} HP and WP from the slain"])
        return changes.deltas

    def _stun_shot(
        self,
        target: str,
        foe: JSON,
        total: int,
        dice: Dice,
        slip: list,
        fight: JSON,
        by: str | None = None,
    ) -> list[StateDelta]:
        """A stunning shot (D-140, issue #600): its damage after armor is the chance, against
        the target's HP attribute; winning costs the target its next action, unhurt."""
        foe_name = entity_title(foe) or target
        hp = self.pack.hp_attribute
        mine = roll_under(max(0, total), [], [], dice, "stun", by=by)
        _, chance = self._target(foe, hp, foe_name, npc=hp not in foe)
        theirs = roll_under(chance, [], [], dice, f"{foe_name} {hp}")
        # One readable line: who rolls what, and how it ends (issue #622).
        rolls = (
            f"the shot rolls {mine.kept} against {total}; "
            f"{foe_name} rolls {theirs.kept} against {hp} {chance}"
        )
        if not _wins(mine, theirs):
            slip.append(["Stun", f"{rolls}, and shrugs it off"])
            return []
        slip.append(["Stun", f"{rolls}, and is stunned, losing their next action"])
        done = target in fight.get("acted", []) or target in fight.get("reacted", [])
        key = lasting.STUNNED if done else "reacted"
        stunned = {**fight, key: [*fight.get(key, []), target]}
        return [StateDelta("set", FIGHT_TARGET, "", stunned)]

    def _knock_out(
        self,
        target: str,
        foe: JSON,
        total: int,
        dice: Dice,
        slip: list,
        state: JSON,
        by: str | None = None,
    ) -> list[StateDelta]:
        """Knocking out (D-140): the blow's damage after armor is the chance, against the
        target's HP attribute; winning leaves them out for D4 rounds and unhurt."""
        foe_name = entity_title(foe) or target
        hp = self.pack.hp_attribute
        mine = roll_under(max(0, total), [], [], dice, "knock out", by=by)
        _, chance = self._target(foe, hp, foe_name, npc=hp not in foe)
        theirs = roll_under(chance, [], [], dice, f"{foe_name} {hp}")
        slip.append(
            ["Knock out", f"{mine.kept} against {total}; {foe_name} {theirs.kept} against {chance}"]
        )
        if not _wins(mine, theirs):
            slip.append(["Knock out", f"{foe_name} shrugs it off"])
            return []
        (rounds,) = dice.roll(1, 4, label=f"{foe_name} knocked out", by=by)
        until = state.get("clock", 0) + rounds * ROUND
        slip.append(["Knock out", f"{foe_name} is knocked out for {rounds} rounds"])
        out = {"until": until, "deep": True, "knocked_out": True}
        return [StateDelta("set", target, "asleep", out)]

    def _slow(self, char: JSON) -> bool:
        """Whether worn gear or a heavy weapon gives a bane on initiative (D-140)."""
        heavy = (weapon := self._weapon(char)) is not None and weapon.heavy is not None
        return heavy or any(armor.slow for _, _, armor in self._worn_armor(char))

    def _weapon_effects(
        self,
        actor: str,
        target: str,
        foe: JSON,
        weapon: Weapon,
        damage: int,
        dice: Dice,
        slip: list,
        fight: JSON,
    ) -> list[StateDelta]:
        """What a hit does besides damage (D-140): a wounding weapon that harms makes the
        target bleed, a heavy one may knock them down, an entangling one holds them. Monsters
        don't bleed or get entangled."""
        deltas: list[StateDelta] = []
        foe_name = entity_title(foe) or target
        monster = foe.get("creature") == "monster"
        if weapon.wounding and damage and not monster:
            (rounds,) = dice.roll(1, 4, label=f"{foe_name} bleeding", by=actor)
            deltas.append(StateDelta("set", target, equipment.BLEEDING, rounds))
            slip.append(["Wound", f"{foe_name} bleeds for {rounds} rounds (1 damage each round)"])
        if weapon.heavy is not None and not foe.get("dead"):
            _, chance = self._target(foe, weapon.heavy, foe_name, npc=weapon.heavy not in foe)
            kept = roll_under(chance, [], [], dice, f"{foe_name} keeps their feet")
            if not kept.success:
                prone = fights.with_prone(fight, target, True)
                deltas.append(StateDelta("set", FIGHT_TARGET, "", prone))
                slip.append(["Heavy", f"{foe_name} is knocked down"])
        if weapon.entangling and not monster and self.pack.evade_skill:
            key = next((k for k, w in self.pack.weapons.items() if w is weapon), None)
            thing = f"the {key.lower()}" if key else "the weapon"
            hold = {
                "spell": thing,
                "effect": "hold",
                "power": 2,
                "caster": actor,
                "until": None,
                "skill": self.pack.evade_skill,
                "escape": "action",
            }
            kept = [e for e in lasting.entries(foe) if e.get("effect") != "hold"]
            deltas.append(StateDelta("set", target, lasting.LASTING, [*kept, hold]))
            slip.append(["Entangled", f"{foe_name} is caught in {thing}"])
        return deltas

    def _defence_after(
        self, how: str, reaction: D20Roll, char: JSON, eid: str, fight: JSON | None
    ) -> tuple[JSON | None, JSON, list[str]]:
        """A demon on a parry or dodge (D-140): a dodger falls down, and worn armor (else the
        helmet) loses a point until mended. Returns the fight, sheet changes and log lines."""
        gear, who = self.pack.gear, entity_title(char) or eid
        sets: JSON = {}
        lines: list[str] = []
        if reaction.natural != NATURAL_FAILURE:
            return fight, sets, lines
        if how == "dodge" and gear.defence_rolls and fight is not None:
            fight = fights.with_prone(fight, eid, True)
            lines.append(f"{who} stumbles and falls")
        worn = {slot: name for name, slot, piece in self._worn_armor(char) if piece.value}
        slot = next((s for s in ("armor", "helmet") if s in worn), None)
        if gear.armor_wear and slot is not None:
            dents = dict(char.get(equipment.DENTS) or {})
            dents[worn[slot]] = dents.get(worn[slot], 0) + 1  # by the piece, not the slot
            sets[equipment.DENTS] = dents
            lines.append(f"{who}'s {worn[slot].lower()} is dented")
        return fight, sets, lines

    @staticmethod
    def _parry_banes(how: str, attacker_weapon: Weapon | None) -> list[str]:
        """A parry against an articulated weapon has a bane (D-140)."""
        articulated = how == "parry" and attacker_weapon and attacker_weapon.articulated
        return ["articulated weapon"] if articulated else []

    def _armor_against(
        self, foe: JSON, kind: str | None, weapon: Weapon, cut: int, times: int
    ) -> int:
        """What the foe's armor stops of this weapon's hit: less a sharpened edge's cut, more
        against stone, times cheap ammo, wood or a wounding edge, halved by a penetrating
        weapon (D-140)."""
        armor = max(0, self._armor(foe, kind) - cut)
        if armor:
            armor += weapon.armor_plus
        armor *= times * weapon.armor_times * (2 if weapon.wounding else 1)
        return armor // 2 if _penetrates(weapon, kind) else armor

    def _armor(self, char: JSON, kind: str | None) -> int:
        """What the character's armor takes off a hit of this kind of damage, natural armor
        included (D-054)."""
        natural = char.get("natural_armor", 0)
        worn = (natural if _whole(natural, 0) else 0) + sum(
            armor.value + armor.bonus.get(kind or "", 0) for _, _, armor in self._worn_armor(char)
        )
        worn += treasure.bonus(char, "armor_bonus")  # a special armor's +1 (D-135)
        worn += kit.oil_armor(self, char, kind)  # an oil on the armor (D-140)
        return lasting.armor(char, worn)

    @staticmethod
    def _resisted(char: JSON, kind: str | None, damage: int, magic: bool = False) -> int:
        """Damage after the target's resistance (half, rounded up) or immunity (none)."""
        return monsters.resisted(char, kind, damage, magic)

    def _monster_row(
        self, changes: _Changes, eid: str, dice: Dice, name: str, apart: int = 0
    ) -> MonsterAttack | None:
        """A monster's attack for this turn: a D6 on its table, never the row it used last
        (a repeat takes the next row, 6 wraps to 1). ``None`` for a foe without a table."""
        char = changes[eid]
        sheet = self.pack.foes.get(char.get("foe_kind") or "")
        if sheet is None or not sheet.attacks:
            return None
        armed = monsters.has_weapon(self, char)
        # A row that needs the weapon is rolled again without one (D-107), and one that
        # doesn't reach this far is rolled again (D-115).
        usable = [n for n, a in enumerate(sheet.attacks, 1) if armed or not a.weapon]
        base = self._reach(self._wielded(char))
        near = [n for n in usable if max(base, sheet.attacks[n - 1].reach) >= apart]
        usable = near or usable
        while True:
            (row,) = dice.roll(1, len(sheet.attacks), label=f"{name} monster attack")
            if row == char.get("last_attack") and len(usable) > 1:
                row = row % len(sheet.attacks) + 1
            if row in usable:
                break
        changes.set(eid, "last_attack", row)
        return sheet.attacks[row - 1]

    def _monster_damage(
        self,
        row: MonsterAttack,
        target: JSON,
        dice: Dice,
        name: str,
        attacker: JSON | None = None,
        prone: bool = False,
    ) -> int:
        """A monster attack's damage dice, less armor unless the row ignores it."""
        return monsters.blow(self, row, attacker or {}, target, dice, name, prone)[0]

    def _monster_effect(
        self,
        row: MonsterAttack,
        state: JSON,
        fight: JSON | None,
        changes: _Changes,
        eid: str,
        target: str,
        dice: Dice,
        actor: str,
        damage: int | None = None,
        meters: int = 0,
        harm: list[JSON] | None = None,
    ) -> tuple[JSON | None, JSON]:
        """What a monster attack does besides damage: knock down, push, a throw, a condition,
        a fear attack, a pack poison (issue #363) or disease (D-107). A poison or disease from
        a row with damage dice takes hold only on at least 1 damage (``damage``). Held is
        narrated until its rule exists (D-054)."""
        out: JSON = {"log": []}
        name = changes.name(target)
        harm = harm if harm is not None else []
        if row.condition:
            out["log"].append(
                monsters.suffer_condition(self, changes, target, row.condition, dice, harm)
            )
        hurts = damage is None or damage > 0 or (row.damage is None and not row.weapon)
        if row.thrown is not None and fight is not None:
            apart = fights.distance(fight, eid, target) + meters
            fight = fights.with_distance(fight, eid, apart, target, walker=target)
            fight = fights.with_prone(fight, target, True)
            apart = fights.distance(fight, eid, target)
            out["log"].append(f"{name} is hurled {meters} m and lands prone, {apart} m away")
        if row.effect == "knock_down" and fight is not None:
            fight = fights.with_prone(fight, target, True)
            out["log"].append(f"{name} is knocked down")
        elif row.effect == "push" and fight is not None:
            apart = fights.distance(fight, eid, target) + row.push
            fight = fights.with_distance(fight, eid, apart, target, walker=target)
            apart = fights.distance(fight, eid, target)
            out["log"].append(f"{name} is thrown back, now {apart} m away")
        elif row.effect == "disease" and row.disease and self.pack.disease and hurts:
            caught = hazards.expose(self, changes, target, row.disease, dice)
            out["log"].append(caught["line"])
            out["slip"] = [[caught["name"], caught["roll"]]] if "roll" in caught else []
        elif row.effect == "poison" and row.poison and self.pack.poison and hurts:
            pc = self._party(fight, target, changes[target])
            hit = hazards.apply_poison(self, changes, target, row.poison, dice, pc)
            out["log"].append(hit["line"])
            out["slip"] = [[hit["name"], hit["roll"]]] if "roll" in hit else []
        elif row.effect in ("held", "carry", "possess", "frozen", "blind", "curse"):
            fight = monsters.grip(
                self, row, state, fight, changes, eid, target, dice, actor, out, harm
            )  # D-111
        elif row.effect == "fear":
            scratch = {
                **state,
                "fight": fight,
                "entities": {e: changes[e] for e in state["entities"]},
            }
            try:
                scared = fear.resolve_fear_attack(
                    self,
                    scratch,
                    dice,
                    target,
                    reason=row.text,
                    bane="an extra frightening attack" if row.fear_bane else None,
                    source=eid,
                    player=actor,
                )
            except IntentError:
                scared = None  # a pack without a fear table: narrated only
            for delta in scared.deltas if scared else ():
                if delta.target == FIGHT_TARGET:
                    fight = delta.value
                elif delta.op == "remove":
                    changes[delta.target].pop(delta.path, None)
                    changes.deltas.append(delta)
                else:
                    changes.set(delta.target, delta.path, delta.value)
            if scared is not None:
                out["log"].append(scared.summary)
                out["slip"] = scared.details.get("slip", [])
        if row.chill:
            monsters.chill(changes, target, out)
        if not out["log"]:
            del out["log"]
        return fight, out

    def _defence_abilities(
        self, char: JSON, how: str, names: list[str], shot: int | None, area: bool
    ) -> list[abilities.Ability]:
        """The abilities a defence pick names, if they fit and can be paid (D-093);
        otherwise none."""
        if how not in ("parry", "dodge") or not names:
            return []
        for combo in abilities.defence_combos(
            self.pack.abilities, char, how, shot is not None, self._body_armor(char)
        ):
            if [a.name for a in combo] == names:
                return combo
        return []

    def _pass_blow(
        self,
        changes: _Changes,
        fight: JSON | None,
        pcs: list[str],
        target: str,
        pick: str,
        other: str | None,
    ) -> str | None:
        """Who takes a blow passed on with an ability, paying its WP; ``None`` when the
        pick doesn't hold (D-093)."""
        ability = self.pack.abilities.get(pick.removeprefix("swap:"))
        if ability is None or other == target or other not in pcs or fight is None:
            return None
        if not fights.can_fight(fight, other, changes[other]) or _hp(changes[other], other) == 0:
            return None
        holder = {"redirect": target, "guard": other}.get(ability.effect)
        if holder is None or ability not in abilities.held(self.pack.abilities, changes[holder]):
            return None
        if abilities.wp_short(changes[holder], ability.wp, ability.name):
            return None
        changes.set(holder, "wp", changes[holder].get("wp", 0) - ability.wp)
        return other

    def _parry_reason(self, char: JSON, name: str) -> str:
        if equipment.parries(self, char):
            return ""
        weapon = self._weapon(char)
        if weapon is None:
            return f"{name} has no weapon to parry with."
        if weapon.no_parry:
            return f"{name}'s weapon cannot parry."
        if reason := equipment.unusable(char, weapon, char.get("weapon")):
            return reason
        if self._too_weak(char, weapon):
            return f"{name} is not strong enough to use that weapon."
        return ""

    def _defend(
        self,
        how: str,
        char: JSON,
        name: str,
        dice: Dice,
        weapon: Weapon | None = None,
        *,
        npc: bool = False,
        boons: list[str] | None = None,
        banes: list[str] | None = None,
        found: Mapping[str, JSON] | None = None,
        by: str | None = None,
    ) -> D20Roll | None:
        """Roll a parry (the weapon's skill) or a dodge (the pack's evade skill); ``found``
        lets a held special find's boon count (D-137)."""
        if npc and char.get("creature") == "monster":
            fixed = self.pack.npc.monster_evade if self.pack.npc else None
            if fixed is None:
                return None
            return roll_under(fixed, [], list(banes or []), dice, f"{name} {how}", by=by)
        evade = riding.skill(self, char) or self.pack.evade_skill  # a rider (issue #413)
        skill = weapon.skill if how == "parry" and weapon else evade
        if how == "parry" and weapon and weapon is self.pack.weapons.get(char.get("shield") or ""):
            skill = self._shield_skill(char, name, npc) or skill
        if skill is None:
            return None
        attribute, chance = self._target(char, skill, name, npc=npc)
        boons = [*(boons or []), *treasure.item_boons(char, skill, found or {})]
        banes = self._condition_banes(char, attribute, skill) + list(banes or [])
        banes += riding.banes(self, char) if skill == riding.skill(self, char) else []
        dragon = NATURAL_SUCCESS
        if how == "parry" and weapon:
            banes += self._weapon_banes(char, weapon)
            held = next((k for k, w in self.pack.weapons.items() if w is weapon), None)
            dragon = max(lasting.dragon(char, held), weapon.parry_dragon)
        return roll_under(chance, boons, banes, dice, f"{name} {how}", dragon, by=by)

    def _foe_specials(
        self,
        changes: _Changes,
        state: JSON,
        fight: JSON,
        eid: str,
        options: list[str],
        done: list[str],
    ) -> tuple[tuple[str, str], ...]:
        """What a humanoid foe may do on its turn besides a plain strike (issue #409):
        topple, disarm or grapple a character in reach, or help another foe who is yet to
        act. Monsters fight by their attack table instead."""
        char = changes[eid]
        if char.get("creature") != "humanoid" or self._party(fight, eid, char):
            return ()
        out: list[tuple[str, str]] = [  # strike the mount instead (issue #413)
            (f"mount:{t}", f"Strike {changes.name(t)}'s {changes[t][riding.RIDING].lower()}")
            for t in options
            if riding.strikable(self, changes[t])
        ]
        busy = {p for pair in fight.get("grapples", {}).items() for p in pair}
        for t in options:
            who = changes.name(t)
            if self.pack.evade_skill:
                out.append((f"topple:{t}", f"Topple {who}"))
            if self._weapon(changes[t]) is not None:
                out.append((f"disarm:{t}", f"Disarm {who}"))
            if eid not in busy and t not in busy and self._weapon(char) is None:
                out.append((f"grapple:{t}", f"Grapple {who}"))
        for ally in fight.get("fighters", []):
            other = changes[ally] if ally in state["entities"] else None
            if (
                ally != eid
                and other is not None
                and ally not in done
                and not self._party(fight, ally, other)
                and other.get("creature") != "monster"
                and fights.can_fight(fight, ally, other)
            ):
                out.append((f"help:{ally}", f"Help {changes.name(ally)}"))
        return tuple(out)

    def _foe_on_mount(
        self, changes: _Changes, fight: JSON, eid: str, rider: str, dice: Dice, log: list[str]
    ) -> JSON:
        """A foe strikes a rider's mount (issue #413): its attack roll, then the weapon's
        damage on the mount, which can't parry or dodge."""
        char, name = changes[eid], changes.name(eid)
        roll = self._foe_roll(
            char, [], dice, name, f"{name} attack on a mount", found=changes.found
        )
        weapon = self._wielded(char) or self.pack.weapons.get(self.pack.unarmed or "")
        if not roll.success or weapon is None:
            log.append(f"{name} misses {changes.name(rider)}'s mount")
            return fight
        base, _, extra = self._weapon_damage(char, weapon, dice, name, False, False)
        fight, line = riding.hurt(self, changes, fight, rider, base + extra)
        log.append(line)
        return fight

    def _foe_maneuver(
        self,
        changes: _Changes,
        state: JSON,
        fight: JSON,
        eid: str,
        target: str,
        move: str,
        dice: Dice,
    ) -> JSON:
        """A foe topples, disarms or grapples a character (issue #409): the same opposed
        rolls as the player's. The fight comes back with the line said under ``said``."""
        pack, char = self.pack, changes[eid]
        weapon = self._wielded(char) or pack.weapons.get(pack.unarmed or "")
        name, target_name = changes.name(eid), changes.name(target)
        if move == "grapple":
            weapon = pack.weapons.get(pack.unarmed or "")
        view = {
            **state,
            "fight": fight,
            "entities": {**state["entities"], eid: changes[eid], target: changes[target]},
        }
        params: JSON = {"target": target, **({"topple": True} if move == "topple" else {})}
        if move != "topple":
            params["maneuver"] = move
        if weapon is None:
            return {**fight, "said": f"{name} can't {move} {target_name}"}
        try:
            result = self._maneuver(
                move, Action("attack", eid, params), view, dice, weapon, name, target_name, []
            )
        except IntentError as why:
            return {**fight, "said": f"{name} can't {move} {target_name}: {why}"}
        for delta in result.deltas:
            if delta.target == FIGHT_TARGET:
                fight = delta.value
            else:
                changes.set(delta.target, delta.path, delta.value)
        return {**fight, "said": result.summary}

    def _friends(self, changes: _Changes, state: JSON, eid: str) -> list[str]:
        """Who fights on ``eid``'s side and could be struck by a stray shot."""
        fight = state.get("fight")
        side = self._party(fight, eid, changes[eid])
        return list(
            dict.fromkeys(
                f
                for f in (*(fight or {}).get("pcs", []), *(fight or {}).get("fighters", []))
                if f != eid
                and f in state["entities"]
                and self._party(fight, f, changes[f]) == side
                and fights.can_fight(fight, f, changes[f])
            )
        )

    def _sees(
        self,
        char: JSON,
        name: str,
        dice: Dice,
        log: list[str],
        found: Mapping[str, JSON],
        by: str | None = None,
    ) -> bool:
        """A foe's Awareness roll before a melee attack in the dark (issue #411)."""
        look = self.pack.awareness_skill
        if look is None:
            return True
        attribute, chance = self._target(char, look, name, npc=True)
        banes = self._condition_banes(char, attribute, look)
        boons = treasure.item_boons(char, look, found)  # D-137
        return roll_under(chance, boons, banes, dice, f"{name} {look} in the dark", by=by).success

    def _footing(self, action: Action, state: JSON, dice: Dice, meters: int) -> Resolution | None:
        """A footing roll to move on rough ground or to leap (issue #411). A failure is a
        fall: prone, the rest of the movement gone, the action kept. A leap is up to half
        the movement; a quarter or less needs no roll."""
        fight, char = state["fight"], state["entities"][action.actor]
        name = entity_title(char) or action.actor
        leap, full = action.params.get("leap"), self._movement(char) or 0
        if leap is not None and (type(leap) is not int or leap < 1 or 2 * leap > full):
            raise IntentError(f"{name} can leap at most {full // 2} m")
        why = [
            *(["the rough ground"] if surroundings.rough(fight, action.actor) else []),
            *([f"a {leap} m leap"] if leap and 4 * leap > full else []),
        ]
        log: list[str] = []
        if not why or self._keeps_feet(
            char, name, dice, log, footing=True, found=records(state), by=action.actor
        ):
            return None
        fight = fights.with_prone(fight, action.actor, True)
        return Resolution(
            False,
            f"{name} falls on {' and '.join(why)}",
            [StateDelta("set", FIGHT_TARGET, "", fight)],
            {"stuck": meters, "fell": why},
        )

    def _keeps_feet(
        self,
        char: JSON,
        name: str,
        dice: Dice,
        log: list[str],
        footing: bool = False,
        found: Mapping[str, JSON] | None = None,
        by: str | None = None,
    ) -> bool:
        """An evade roll to move over marbles (issue #408), or the pack's footing roll on
        rough ground or a leap (issue #411); a failure is a fall."""
        skill = (footing and self.pack.footing_skill) or self.pack.evade_skill
        if skill is None:
            return True
        attribute, chance = self._target(char, skill, name, npc=True)
        boons = treasure.item_boons(char, skill, found or {})  # D-137
        roll = roll_under(
            chance, boons, self._condition_banes(char, attribute, skill), dice, name, by=by
        )
        log.append(f"{name} {'keeps their feet' if roll.success else 'slips and falls'}")
        return roll.success

    def _shield_skill(self, char: JSON, name: str, npc: bool) -> str | None:
        """A shield parries with the best strength-based melee skill (issue #408)."""
        pack = self.pack
        melee = {w.skill for w in pack.weapons.values() if w.range is None and not w.improvised}
        fits = sorted(s for s in melee if pack.skills.get(s) == pack.strength)
        return max(fits, key=lambda s: self._target(char, s, name, npc=npc)[1], default=None)

    def _counter_effects(
        self,
        changes: _Changes,
        fight: JSON,
        attacker: str,
        target: str,
        weapon: Weapon,
        damage: int,
        dice: Dice,
        slip: list,
    ) -> JSON:
        """A counterattack's weapon hit effects (D-140); the fight after them."""
        for d in self._weapon_effects(
            attacker, target, changes[target], weapon, damage, dice, slip, fight
        ):
            if d.target == FIGHT_TARGET:
                fight = d.value
            else:
                changes.set(d.target, d.path, d.value)
        return fight

    def _warden(
        self,
        changes: _Changes,
        fight: JSON,
        foe: str,
        party: list[str],
        dice: Dice,
        log: list[str],
        before: bool,
        harm: list[JSON],
    ) -> JSON:
        """A foe stepping into reach meets a free attack from one who stands guard with a
        long weapon, paid now (D-140). The foe has no defence against it. The fight after
        the weapon's hit effects."""
        for eid in party:
            char = changes[eid]
            ability = self.pack.abilities.get(char.get(abilities.WARDING) or "")
            weapon = self._weapon(char)
            if ability is None or weapon is None or not weapon.long:
                continue
            if char.get("wp", 0) < ability.wp or not fights.can_fight(fight, eid, char):
                continue
            if fights.distance(fight, foe, eid) > self._reach(weapon):  # a guard far off
                continue
            changes.set(eid, abilities.WARDING, None)
            changes.set(eid, "wp", char.get("wp", 0) - ability.wp)
            name, foe_name = changes.name(eid), changes.name(foe)
            attribute, chance = self._target(changes[eid], weapon.skill, name)
            banes = self._condition_banes(changes[eid], attribute, weapon.skill)
            hit = roll_under(chance, [], banes, dice, f"{name} {ability.name}", by=eid)
            if not hit.success:
                log.append(f"{name} thrusts at {foe_name} as they come in, and misses")
                return fight
            damage = self._counter(changes[eid], changes[foe], dice, name, weapon, by=eid)
            brawl = bool(fight.get("brawl")) and fights.brawler(changes[foe]) and weapon.brawl
            self._hurt(changes, foe, damage, False, before, harm, brawl)
            log.append(f"{name} strikes {foe_name} as they come in, for {damage} damage")
            slip: list = []
            return self._counter_effects(changes, fight, eid, foe, weapon, damage, dice, slip)
        return fight

    def _strike_back(
        self,
        changes: _Changes,
        eid: str,
        foe: JSON,
        ability: abilities.Ability,
        parrying: Weapon,
        item: str | None,
        dice: Dice,
        slip: list,
    ) -> int:
        """An attack back after a parry that holds (D-140): a riposte with the parrying
        weapon or a bash with the shield, paid now, rolled as an attack; the foe has no
        defence left against it. Its damage, or 0."""
        char = changes[eid]
        name = changes.name(eid)
        if ability.effect == "shield_bash" and item != char.get("shield"):
            slip.append(["Ability", f"{ability.name} needs a parry with the shield"])
            return 0
        if ability.skills and parrying.skill not in ability.skills:
            slip.append(["Ability", f"{ability.name} works only with {', '.join(ability.skills)}"])
            return 0
        if char.get("wp", 0) < ability.wp:
            return 0
        changes.set(eid, "wp", char.get("wp", 0) - ability.wp)
        attribute, chance = self._target(changes[eid], parrying.skill, name)
        banes = self._condition_banes(changes[eid], attribute, parrying.skill)
        hit = roll_under(chance, [], banes, dice, f"{name} {ability.name}", by=eid)
        slip.append(["Ability", f"{name}: {ability.name}, {hit.kept} against {chance}"])
        return self._counter(changes[eid], foe, dice, name, parrying, by=eid) if hit.success else 0

    def _counter(
        self, char: JSON, foe: JSON, dice: Dice, name: str, weapon: Weapon, by: str | None = None
    ) -> int:
        """A parry's dragon counterattack: the weapon's dice and bonus against the attacker,
        with no attack roll and nothing to parry or dodge."""
        if weapon.harmless:  # a net or a dart (D-140)
            return 0
        kind = next(iter(weapon.types), None)
        net = weapon.damage_boon - _penetrates(weapon, kind)  # boons on damage (D-140)
        rolled = _damage_roll(weapon.damage, net, dice, f"{name} counterattack", by=by)
        rolled += self._bonus(char, weapon, dice, name, by=by)
        armor = self._armor_against(foe, kind, weapon, 0, 1)
        return self._resisted(foe, kind, max(0, rolled - armor))

    @staticmethod
    def _one_hand(char: JSON) -> str:
        """The injury that leaves only one hand free, if any (issue #407)."""
        arm = next((i["text"] for i in char.get("injuries") or [] if i.get("one_hand")), "")
        return arm or lights.in_hand(char)  # a lit light takes a hand (issue #411)

    def _too_weak(self, char: JSON, weapon: Weapon) -> bool:
        """Under half the weapon's requirement, a character can't use it at all. A foe
        sheet without the strength attribute wields its own weapon."""
        strength = char.get(self.pack.strength or "")
        if strength is None and "foe_kind" in char:
            return False
        return 2 * (strength or 0) < equipment.requires(self, char, weapon)

    def _weapon_banes(self, char: JSON, weapon: Weapon) -> list[str]:
        """Banes a weapon puts on attacks and parries with it: too heavy, or damaged."""
        banes = []
        strength = char.get(self.pack.strength or "")
        need = equipment.requires(self, char, weapon)
        if (strength is not None or "foe_kind" not in char) and need > (strength or 0):
            banes.append("a weapon too heavy for them")
        if char.get("weapon_damaged") and weapon is self._weapon(char):
            banes.append("a damaged weapon")
        return banes

    def _mishaps(
        self, char: JSON, weapon: Weapon | None, ranged: bool = False
    ) -> tuple[Mishap, ...]:
        """The mishaps a natural 20 on an attack can draw: the ranged table for a shot;
        unarmed, none that harm a weapon; without ammo, none that use it up."""
        table = self.pack.ranged_mishaps if ranged else self.pack.mishaps
        armed = weapon is not None and weapon is self._weapon(char)
        return tuple(
            m
            for m in table
            if (armed or m.effect not in WEAPON_MISHAPS)
            and (m.effect != "out_of_ammo" or (armed and weapon is not None and weapon.ammo))
        )

    def _shot_targets(
        self,
        state: JSON,
        actor: str,
        targets: tuple[tuple[str, str], ...],
        partner: str | None,
        weapon: Weapon | None,
    ) -> tuple[tuple[tuple[str, str], ...], str]:
        """The foes a shot can reach (within double range), or why there are none."""
        char = state["entities"][actor]
        name = entity_title(char) or actor
        if partner or weapon is None or weapon is not self._weapon(char):
            return (), f"{name} has no ranged or throwing weapon in hand."
        reach = self._range(char, weapon, name)
        if reach is None:
            return (), f"{name} has no ranged or throwing weapon in hand."
        if weapon.ammo and self._ammo(char, weapon) is None:
            return (), f"{name} has no {weapon.ammo} left."
        fight = state.get("fight")
        shot = tuple(
            t
            for t in targets
            if fights.distance(fight, t[0], actor) <= 2 * reach
            and fights.sight(fight, actor, t[0]) != "blocked"
        )
        return shot, "" if shot else f"No foe is within {2 * reach} m."

    def _foe_shot(self, char: JSON, name: str, apart: int) -> int | None:
        """The range a sheet foe shoots at this turn (issue #339): a ranged weapon always
        shoots; a throwing weapon is thrown at a target out of melee reach. ``None`` for a
        foe that fights in melee."""
        weapon = self._weapon(char)
        if (
            "foe_kind" not in char
            or weapon is None
            or equipment.unusable(char, weapon, char.get("weapon"))
            or perils.no_shooting(char)
        ):
            return None
        if weapon.thrown is not None and apart <= self._reach(weapon):
            return None
        return self._range(char, weapon, name)

    def _ammo(self, char: JSON, weapon: Weapon) -> tuple[str, int] | None:
        """The carried item a shot uses as the weapon's ammo, and how many times it counts
        the target's armor (issue #372): the named ammo first, else an item that counts as
        it. ``None`` without any."""
        if not weapon.ammo:
            return None
        found = []
        for key in _items(char):
            rule = next((r for k, r in self.pack.items.items() if k.lower() == key.lower()), None)
            if key.lower() == weapon.ammo.lower():
                found.insert(0, (key, rule.armor_times if rule else 1))
            elif rule and rule.ammo and rule.ammo.lower() == weapon.ammo.lower():
                found.append((key, rule.armor_times))
        found.sort(key=lambda f: (kit.is_shot(self, f[0]), kit.is_lit(self, f[0])))  # D-140
        return next(iter(found), None)

    def _is_ranged(self, char: JSON, params: JSON) -> bool:
        """Whether an attack is a shot or throw: asked for, or a weapon that only shoots."""
        weapon = self._weapon(char)
        return params.get("ranged") is True or (weapon is not None and weapon.range is not None)

    def _range(self, char: JSON, weapon: Weapon, name: str) -> int | None:
        """How far a weapon shoots with no bane: its range, or a multiple of strength for a
        thrown weapon. ``None`` for a weapon that can't be shot or thrown."""
        if weapon.range is not None:
            return weapon.range
        if weapon.thrown is None or not self.pack.strength:
            return None
        return weapon.thrown * self._target(char, self.pack.strength, name, npc=True)[1]

    def _shot_banes(
        self,
        params: JSON,
        char: JSON,
        weapon: Weapon | None,
        apart: int,
        name: str,
        far: bool = False,
    ) -> list[str]:
        """The banes on a shot from ``apart`` meters, or why it can't be made: range bands,
        the AI as GM's call on cover and light, a helmet, and a player character's ammo
        (issue #338). Foes carry no items, so their ammo isn't counted. ``far``: an ability
        takes away the bane for shooting past the weapon's range (D-093)."""
        reach = None if weapon is None else self._range(char, weapon, name)
        if weapon is None or reach is None:
            raise IntentError(f"{name} can't shoot or throw the {char.get('weapon')}")
        if weapon.ammo and "foe_kind" not in char and self._ammo(char, weapon) is None:
            raise IntentError(f"{name} has no {weapon.ammo} left")
        if apart > 2 * reach:
            raise IntentError(f"the target is {apart} m away, beyond {2 * reach} m")
        cover, light = params.get("obscured"), params.get("light")
        if cover == "hidden":
            raise IntentError("the target is fully hidden: there is no shot")
        if light == "dark":
            raise IntentError("in darkness a ranged attack can't hit")
        banes = []
        if apart <= CLOSE_SHOT:
            banes.append(f"within {CLOSE_SHOT} m of the target")
        elif apart > reach and not far:
            banes.append(f"beyond {reach} m")
        if cover == "partly":
            banes.append(_reason(params, "obscured_reason") or "the target is partly covered")
        if light == "dim":
            banes.append(_reason(params, "light_reason") or "dim light")
        banes += [f"{n} {slot}" for n, slot, a in self._worn_armor(char) if RANGED_BANE in a.bane]
        return banes

    def _mishap(
        self,
        changes: _Changes,
        state: JSON,
        eid: str,
        foe: str,
        mishaps: tuple[Mishap, ...],
        dice: Dice,
        details: JSON,
    ) -> tuple[Mishap, JSON | None]:
        """Draw a mishap for ``eid``'s natural 20 against ``foe`` and apply its effect (issue
        #177). Writes the text, and any free attack or self-inflicted harm, to ``details``."""
        name, char = changes.name(eid), changes[eid]
        fight = state.get("fight")
        friends = self._friends(changes, state, eid)
        sensible = tuple(  # a row that can't happen here is set aside, as a GM would (#409)
            m
            for m in mishaps
            if (m.effect != "friend" or friends)
            and (m.effect != "free_attack" or fights.can_fight(fight, foe, changes[foe]))
        )
        mishaps = sensible or mishaps
        (draw,) = dice.roll(1, len(mishaps), label=f"{name} mishap", by=eid)
        mishap = mishaps[draw - 1]
        details["mishap"] = mishap.text
        weapon = char.get("weapon")
        if mishap.effect == "damaged":
            changes.set(eid, "weapon_damaged", True)
        elif mishap.effect in ("dropped", "stuck", "tossed"):
            changes.set(eid, "dropped_weapon", weapon)
            changes.set(eid, "weapon", None)
            if mishap.effect == "stuck":
                changes.set(eid, "weapon_stuck", True)
            elif mishap.effect == "tossed" and not kit.chained(self, char, weapon):  # D-140
                (away,) = dice.roll(1, 3, label=f"{name} weapon tossed", by=eid)
                changes.set(eid, "weapon_away", away + 3)
                details["tossed"] = away + 3
        elif mishap.effect == "broken":
            changes.set(eid, "broken_weapons", [*char.get("broken_weapons", []), weapon])
        elif mishap.effect == "out_of_ammo" and (shot := self._weapon(char)) and shot.ammo:
            held = _items(char)
            changes.set(
                eid, "items", {k: n for k, n in held.items() if k.lower() != shot.ammo.lower()}
            )
        elif mishap.effect == "friend" and (shot := self._wielded(char)) is not None:
            if friends:
                (pick,) = dice.roll(1, len(friends), label=f"{name} stray shot")
                friend = friends[pick - 1]
                kind = next(iter(shot.types), None)
                rolled = sum(dice.roll(*shot.damage, label=f"{name} stray shot damage", by=eid))
                rolled += self._bonus(char, shot, dice, name, by=eid)
                victim = changes[friend]
                damage = self._resisted(victim, kind, max(0, rolled - self._armor(victim, kind)))
                harm = details.setdefault("harm", [])
                self._hurt(changes, friend, damage, self._party(fight, friend, victim), True, harm)
                details["friend_hit"] = {
                    "name": changes.name(friend),
                    "damage": damage,
                    "max": _top(victim),
                }
        elif mishap.effect == "free_attack" and fights.can_fight(fight, foe, changes[foe]):
            harm = details.setdefault("harm", [])
            fight, blow = self._free_blow(changes, state, fight, foe, eid, dice, harm, details)
            if blow is not None:
                details["mishap_blow"] = {**blow, "max": _top(changes[eid])}
        elif mishap.effect == "self_hit" and (own := self._wielded(char)) is not None:
            kind = next(iter(own.types), None)
            rolled = sum(dice.roll(*own.damage, label=f"{name} hits themselves", by=eid))
            damage = self._resisted(char, kind, max(0, rolled - self._armor(char, kind)))
            harm = details.setdefault("harm", [])
            self._hurt(changes, eid, damage, self._party(fight, eid, char), True, harm)
            details["self_hit"] = {"name": name, "damage": damage, "max": _top(char)}
        return mishap, fight

    def action_choice(
        self, action: Action, state: JSON, pick: Pick | None = None
    ) -> FoeTurn | None:
        action = self._potion_cast(action, state)
        return npc_combat.action_choice(self, action, state, pick)

    with_action_choice = staticmethod(npc_combat.with_action_choice)

    def _struck_with(self, char: JSON, details: JSON) -> Weapon | None:
        """The weapon an attack was made with: unarmed while grappling, else the one in hand."""
        if details.get("unarmed"):
            return self.pack.weapons.get(self.pack.unarmed or "")
        return self._wielded(char)

    def _attack(
        self,
        action: Action,
        state: JSON,
        dice: Dice,
        again: bool = False,
        *,
        defer_damage: bool = False,
        roll_as: D20Roll | None = None,
        weapon_as: Weapon | None = None,
        extra_banes: tuple[str, ...] = (),
    ) -> Resolution:
        """Strike a foe in reach with the weapon in hand, or topple them. ``again`` is a
        pushed or free attack, whose helper has already been counted. An ability's attack
        may reuse a roll (``roll_as``), strike with another weapon (``weapon_as``, a throw
        when it has ``thrown``) or add banes (D-093)."""
        fight, chars, pack = state.get("fight"), state["entities"], self.pack
        if not fight:
            raise IntentError("there is no fight to attack in")
        char = chars[action.actor]
        name = entity_title(char) or action.actor
        if not fights.can_fight(fight, action.actor, char):
            raise IntentError(f"{name} can't attack now")
        target = action.params.get("target")
        if target not in self._foes_up(state):
            raise IntentError(f"{target!r} is not a foe to attack")
        foe = chars[target]
        foe_name = entity_title(foe) or target
        move = action.params.get("maneuver") or ("topple" if action.params.get("topple") else None)
        if move is not None and move not in (*maneuvers.MANEUVERS, "weak_spot"):
            raise IntentError("choose a supported special attack")
        held, holds_me = maneuvers.partner(state, action.actor)
        holding = held is not None and not holds_me  # the holder's blow (issue #408)
        if held and (held != target or move or action.params.get("weak_spot")):
            raise IntentError("while grappling, attack only the held foe with an unarmed strike")
        weapon = self._wielded(char)
        fit_damage = 0  # a spiked shield (D-140, issue #600)
        if action.params.get("shield"):  # a shield is a weapon too (issue #408)
            if char.get("shield") not in pack.weapons:
                raise IntentError(f"{name} has no shield to strike with")
            weapon = pack.weapons[char["shield"]]
            weapon, fit_damage = kit.fitted(self, char, char["shield"], weapon)
        if move == "grapple":
            if (weapon and weapon.grip == 2) or (self._weapon(char) and char.get("shield")):
                raise IntentError("grappling needs a free hand")
        if move == "grapple" or held:
            weapon = pack.weapons.get(pack.unarmed)
        if weapon_as is not None:
            weapon = weapon_as
        if weapon is None:
            raise IntentError(f"{name} has no weapon in hand and this pack has no unarmed attack")
        if weapon.grip == 2 and (arm := self._one_hand(char)):
            raise IntentError(f"{name} can't wield a two-handed weapon with {arm}")
        if self._too_weak(char, weapon):
            raise IntentError(f"{name} is not strong enough to use that weapon")
        if weapon is self._weapon(char) and (
            reason := equipment.unusable(char, weapon, char.get("weapon"))
        ):
            raise IntentError(reason)
        ranged = self._is_ranged(char, action.params)
        shot_banes: list[str] = []
        lit = {**action.params, "light": None, **surroundings.shot_params(fight)}  # issue #411
        if ranged and perils.no_shooting(char):
            raise IntentError(f"{name} can't shoot or throw while in the water")
        if ranged:
            if move or held or (weapon is not self._weapon(char) and weapon_as is None):
                raise IntentError(f"{name} needs a ranged or throwing weapon in hand to shoot")
            apart = fights.distance(fight, target, action.actor)
            shot_banes = self._shot_banes(lit, char, weapon, apart, name)
            seen = fights.sight(fight, action.actor, target)  # D-120
            if seen == "blocked":
                raise IntentError(f"{name} has no clear shot at {foe_name}: a wall is in the way")
            if seen == "partly":
                shot_banes.append("partly hidden behind someone")
        elif weapon.range is not None:
            raise IntentError(f"{name} can't strike in melee with the {char.get('weapon')}")
        elif foe.get("airborne") and not weapon.long:  # D-115
            raise IntentError(f"{foe_name} is in the air: only a shot or a long weapon reaches it")
        dark = surroundings.in_dark(fight, char, monsters.sheet(self, char))  # issue #411
        if monsters.blind(char, state.get("clock", 0)) or (dark and not ranged):
            if ranged:  # as in darkness (D-111)
                raise IntentError(f"{name} is blinded and can't hit anything with a shot")
            if (look := pack.awareness_skill) is not None and not again and roll_as is None:
                attribute, chance = self._target(char, look, name)
                banes = self._condition_banes(char, attribute, look)
                why = "in the dark" if dark else "while blinded"
                boons = treasure.item_boons(char, look, records(state))
                seen = roll_under(
                    chance, boons, banes, dice, f"{name} {look} {why}", by=action.actor
                )
                if not seen.success:
                    line = f"{look} {seen.kept} against {chance}"
                    return Resolution(
                        False,
                        f"{name} {'gropes in the dark' if dark else 'is blinded'} and swings at "
                        f"nothing ({line})",
                        [],
                        {"blind": True, "slip": [["Roll", line]]},
                    )
        held_key = char.get("weapon")
        if action.params.get("aim") and pack.gear.special_attacks:  # D-140
            if not ranged:
                raise IntentError(f"{name} can only aim with a shot or a throw")
            waited = self._wait(Action("wait", action.actor, {"with": target}), state)
            mark = StateDelta("set", action.actor, equipment.AIMING, target)
            return replace(
                waited,
                summary=f"{name} takes aim at {foe_name} and waits for the moment",
                deltas=[*waited.deltas, mark],
            )
        if ranged and weapon.reload and held_key in (char.get(equipment.UNLOADED) or []):
            left = [w for w in char[equipment.UNLOADED] or [] if w != held_key]  # D-140
            return Resolution(
                True,
                f"{name} reloads the {held_key} instead of shooting",
                [StateDelta("set", action.actor, equipment.UNLOADED, left or None)],
                {"reloaded": held_key},
            )
        ammo = self._ammo(char, weapon) if ranged else None
        times = ammo[1] if ammo else 1  # cheap ammo counts armor more (issue #372)
        if ranged and weapon.thrown is not None and kit.chained(self, char, held_key):
            raise IntentError(f"the {held_key} is chained to {name} and can't be thrown")
        shot = None  # a special arrow, named or the only ammo left (D-140, issue #600)
        if ranged and ammo is not None:
            only = ammo[0] if kit.is_shot(self, ammo[0]) else None
            asked = {**action.params, "ammo": action.params.get("ammo") or only}
            shot = kit.special_shot(self, char, weapon, asked, name)
            if shot is not None:  # the shot's own head counts the armor (D-140)
                times = next(
                    (
                        r.armor_times
                        for k, r in self.pack.items.items()
                        if k.lower() == shot[0].lower()
                    ),
                    times,
                )
        closed: list[StateDelta] = []
        person = fights.brawler(foe)
        brawl, turned, bare = bool(fight.get("brawl")) and person, "", False
        if (
            brawl
            and not weapon.brawl
            and char.get("companion") is True
            and not action.params.get("armed")
            and pack.unarmed in pack.weapons
        ):  # companions brawl bare-handed unless the player sends them in armed (issue #226)
            weapon, bare = pack.weapons[pack.unarmed], True
        if brawl and not weapon.brawl and fights.brawler(char):  # issue #226
            brawl, turned = False, f"{name} draws a weapon: the brawl turns deadly"
            fight = {**fight, "brawl": False}
        keepers = any(chars.get(f, {}).get("peacekeeper") for f in fight["fighters"])
        if keepers and person and not weapon.brawl and action.actor not in fight.get("deadly", []):
            # Peacekeepers use deadly force on anyone who attacks a person with a weapon.
            fight = {**fight, "deadly": [*fight.get("deadly", []), action.actor]}
        if fight is not state["fight"]:
            state = {**state, "fight": fight}
            closed.append(StateDelta("set", FIGHT_TARGET, "", fight))
        apart = fights.distance(fight, target, action.actor)
        reach = self._reach(weapon)
        movement = self._left(fight, action.actor, char)
        steps = 0
        if not ranged and apart > reach and (pack.movement or weapon.reach is not None):
            if apart - movement > reach:
                raise IntentError(f"{foe_name} is out of reach")
            if fights.is_prone(fight, action.actor):
                raise IntentError(f"{name} is prone: stand up first (a free action)")
            used = fights.turn_used(fight, action.actor)
            if not used["moved"] and (stuck := self._laden(action.actor, state, dice)):
                # Too laden to close in: the movement is gone, the action is not (#323).
                return replace(stuck, details={**stuck.details, "stuck": movement})
            if fell := self._footing(action, state, dice, movement):
                return fell  # a fall on rough ground: the same (issue #411)
            # Movement is not an action: close in with the movement left, then strike.
            steps = min(apart, movement)
            fight = fights.with_distance(fight, target, apart - steps, walker=action.actor)
            if fights.distance(fight, target, action.actor) > reach:  # walls in the way (D-120)
                raise IntentError(f"{foe_name} is out of reach")
            state = {**state, "fight": fight}
            closed.append(StateDelta("set", FIGHT_TARGET, "", fight))
        helper = action.params.get("helper")
        help_boon: list[str] = []
        if helper is not None:
            helper = self._present(state, helper, "helper", (action.actor, target))
            if helper in self._foes_up(state):
                raise IntentError(f"{helper!r} is a foe and can't help")
            if not fights.can_fight(fight, helper, {"hp": 1, **chars[helper]}):
                raise IntentError(f"{entity_title(chars[helper]) or helper} can't help now")
            help_boon = [f"help from {entity_title(chars[helper]) or helper}"]
            if not again:  # helping uses up the helper's turn this round
                if helper in fight.get("reacted", []) or helper in fight.get("acted", []):
                    who = entity_title(chars[helper]) or helper
                    raise IntentError(f"{who} has already used their action this round")
                fight = {**fight, "reacted": [*fight.get("reacted", []), helper]}
                state = {**state, "fight": fight}
                closed = [StateDelta("set", FIGHT_TARGET, "", fight)]
        unarmed_now = bool(
            held or bare or weapon.unarmed or weapon is pack.weapons.get(pack.unarmed)
        )
        in_hand = weapon is self._weapon(char)  # mastery makes a copy of it (D-140)
        weapon = self._mastered(char, weapon, action.params, name)
        strike = self._strike(state, action.actor, target, weapon, ranged, steps, unarmed_now)
        use = abilities.on_attack(
            pack.abilities,
            char,
            action.params.get("abilities"),
            strike,
            name,
            move in maneuvers.MANEUVERS,
        )
        if use.free is not None:
            self._once(fight, action.actor, use.free.name)
        step = action.params.get("step")
        for a in use.on_hit_effects or []:
            if a.effect == "fence_step" and not (type(step) is int and -2 <= step <= 2 and step):
                raise IntentError(
                    f"{a.name} moves you both up to 2 m: say how far, and closer or apart"
                )
        stealth = (  # the first blow after sneaking up (book p. 43, issue #410)
            not again
            and move not in maneuvers.MANEUVERS
            and action.actor in fight.get("sneak", [])
            and target not in fight.get("sneaked", [])
        )
        if action.actor in fight.get("sneak", []) and not again:
            fight = {
                **fight,
                "sneak": [e for e in fight["sneak"] if e != action.actor],
                "sneaked": [*fight.get("sneaked", []), *([target] if stealth else [])],
            }
            state = {**state, "fight": fight}
            closed.append(StateDelta("set", FIGHT_TARGET, "", fight))
        if stealth and use.sneak is None:
            use.boons.append("sneak attack")
        if use.far is not None:
            shot_banes = self._shot_banes(lit, char, weapon, apart, name, far=True)
        if ranged and monsters.high_hit(char, target, foe, True, action.params):
            shot_banes.append("aiming at a weak spot from above")  # D-113
        if move in maneuvers.MANEUVERS:
            toppled = self._maneuver(
                move, action, state, dice, weapon, name, foe_name, help_boon + use.boons
            )
            paid = abilities.pay(action.actor, char, use.now)
            toppled = replace(toppled, deltas=[*closed, *toppled.deltas, *paid])
            if use.used:
                toppled.details.update(abilities=abilities.record(use.used), ability_user=name)
            return self._closed(toppled, steps, helper)
        kind = None if bare else action.params.get("damage_type")
        if kind is None and len(weapon.types) < 2:
            kind = next(iter(weapon.types), None)
        elif kind not in weapon.types:
            raise IntentError(f"choose a damage type for this weapon: {', '.join(weapon.types)}")
        if shot is not None and shot[1].type:  # a fire arrow, a hammer arrow (D-140)
            kind = shot[1].type
        elif not (ranged or bare or action.params.get("shield")) and (
            flame := kit.flame_type(char, held_key)
        ):
            kind = flame  # a weapon set alight
        attribute, chance = self._target(char, weapon.skill, name)
        banes = self._condition_banes(char, attribute, weapon.skill) + self._weapon_banes(
            char, weapon
        )
        riding.lance(self, char, name, weapon.mounted)
        if ride := riding.skill(self, char):  # the lower of riding and the weapon (#413)
            chance = min(chance, self._target(char, ride, name)[1])
            banes += riding.banes(self, char)
        banes += shot_banes + list(extra_banes)
        banes += (
            []
            if ranged
            else perils.melee_banes(char) + surroundings.cramped(fight, weapon, action.actor)
        )
        weak = bool(action.params.get("weak_spot") or move == "weak_spot")
        if weak:  # a special attack, declared before the roll: a bane, then armor is ignored
            if not weapon.piercing:
                raise IntentError("only a piercing weapon can find a weak spot")
            banes = [*banes, "Weak spot"]
        prone = fights.is_prone(fight, target) and not ranged  # a boon in melee only
        boons = [*(["prone"] if prone else []), *help_boon, *use.boons]
        if holding:
            boons.append("you hold them")
        boons += self._song(state, action.actor, False) + lasting.boons(char, weapon.skill)
        boons += treasure.item_boons(char, weapon.skill, records(state))
        if shot is not None and shot[1].hit:  # a target arrow, a lit one (D-140)
            (boons if shot[1].hit > 0 else banes).append(shot[0])
        if char.get("frenzy") and not ranged:
            boons.append(str(char["frenzy"]))
        if (aimed := char.get(equipment.AIMING)) is not None and not again:  # D-140
            closed.append(StateDelta("set", action.actor, equipment.AIMING, None))
            if ranged and aimed == target:
                boons.append("aimed")
        if (order := char.get(abilities.ORDERED)) and not again:  # a tactician's order (D-140)
            closed.append(StateDelta("set", action.actor, abilities.ORDERED, None))
            boons.append(str(order))
        special = self._special_attack(
            action, state, dice, char, ranged, steps, stealth or use.sneak is not None
        )
        banes += special.pop("banes")
        if use.free is not None:  # an armored blow that doesn't use the action (D-140)
            banes.append(use.free.name)
        if special.get("missed") is not None:  # a drop strike gone wrong (D-140)
            missed = special["missed"]
            return self._closed(replace(missed, deltas=[*closed, *missed.deltas]), steps, helper)
        held_name = next((k for k, w in pack.weapons.items() if w is weapon), None)
        roll = roll_as or roll_under(
            chance,
            boons,
            banes,
            dice,
            f"{weapon.skill} attack",
            lasting.dragon(char, held_name),
            by=action.actor,
        )
        slip = [["Boon", r] for r in boons] + [["Bane", r] for r in banes]
        if len(weapon.types) > 1:
            slip.append(["Damage type", kind])
        slip.append(["Roll", f"{roll.kept} against {chance}"])
        if defer_damage and roll.success:
            hit = Resolution(True, "", closed, {"roll": roll.kept, "chance": chance, "slip": slip})
            return self._closed(hit, steps, helper)
        hp = _hp(foe, foe_name)
        damage = 0
        deltas: list[StateDelta] = list(closed)
        details: JSON = {"skill": weapon.skill, "foe": target, "hp_before": hp, "slip": slip}
        if turned:
            details["brawl_turned"] = [turned]
        details.update(chance=chance, dice=list(roll.dice), boons=boons, banes=banes)
        details["weapon"] = next((k for k, w in pack.weapons.items() if w is weapon), "")
        if ranged:
            details["ranged"] = apart  # meters to the target
        if held or bare:
            details["unarmed"] = True  # crit picks and mishaps use the fists, not the weapon
        if len(weapon.types) > 1 or (kind and kind not in weapon.types):  # a fire arrow
            details["damage_type"] = kind
        details["foe_max"] = _top(foe)
        feint = [use.feint.name] if use.feint else []
        reaction = (
            npc_combat.defend(self, action, state, target, dice, feint, weapon)
            if roll.success
            and use.sneak is None
            and not stealth
            and not holding
            and not use.no_defence  # no defence
            else None
        )
        stopped, parrying, item = False, None, ""
        summary = ""
        if reaction:
            how, rolled, item, free = reaction
            parrying = pack.weapons.get(item)
            if free is not None:  # an ability's parry or dodge leaves the card (D-093)
                deltas.append(StateDelta("set", target, "wp", foe.get("wp", 0) - free.wp))
                slip.append([foe_name, f"uses {free.name}"])
            else:
                # The defence uses up a card; a monster with Ferocity may have more (D-062).
                fight = fights.use_card(fight, target) or {
                    **fight,
                    "reacted": [*fight.get("reacted", []), target],
                }
                deltas.append(StateDelta("set", FIGHT_TARGET, "", fight))
            slip.append([foe_name, f"{how}: {rolled.kept} against {rolled.target}"])
            after, worn, lines = self._defence_after(how, rolled, foe, target, fight)
            deltas += [StateDelta("set", target, k, v) for k, v in worn.items()]
            if after is not fight:
                fight = after
                deltas.append(StateDelta("set", FIGHT_TARGET, "", fight))
            slip.extend(["Demon", line] for line in lines)
            details["reaction"] = {"how": how, "roll": rolled.kept, "target": rolled.target}
            slip.extend(["Bane", f"{foe_name}: {b}"] for b in rolled.banes)
            dragon = rolled.natural == NATURAL_SUCCESS
            stopped = rolled.success and (roll.natural != NATURAL_SUCCESS or dragon)
            if stopped:
                summary = f"{foe_name} stops {name}'s attack with a {how}"
                if dragon and parrying and roll.natural != NATURAL_SUCCESS and not ranged:
                    changes = _Changes(state)
                    harm: list[JSON] = []
                    counter = self._counter(foe, char, dice, foe_name, parrying, by=target)
                    brawl = (bool(fight.get("brawl")) and parrying.brawl) or (
                        bool(foe.get("peacekeeper")) and action.actor not in fight.get("deadly", [])
                    )
                    self._hurt(changes, action.actor, counter, True, True, harm, brawl)
                    after = self._counter_effects(
                        changes, fight, target, action.actor, parrying, counter, dice, slip
                    )
                    deltas.extend(changes.deltas)
                    if after is not fight:  # its hit effects too (D-140)
                        fight = after
                        deltas.append(StateDelta("set", FIGHT_TARGET, "", fight))
                    details["harm"] = harm
                    summary += f"; {foe_name} strikes back"
                details["defended"] = True
        if ranged:  # the shot's own features, or armor that counts more (D-140)
            plus = kit.ammo_plus(self, ammo[0]) if ammo and not shot else 0
            weapon = kit.shot_weapon(weapon, shot[1] if shot else None, plus)
        if roll.success and (not stopped or (parrying and parrying.durability is not None)):
            dealt = weapon if use.unarmed is None else replace(weapon, damage=use.unarmed.dice)
            more_dice = bool(special.get("charge")) + sum(  # one more weapon die (D-140)
                a.effect == "extra_die" for a in use.on_hit_effects or []
            )
            if more_dice:
                dealt = replace(dealt, damage=(dealt.damage[0] + more_dice, dealt.damage[1]))
            mark = len(dice.log)
            weapon_dice, doubled, extra = self._weapon_damage(
                char, dealt, dice, name, prone, roll.natural == NATURAL_SUCCESS, kind,
                bare=use.unarmed is not None, by=action.actor)  # fmt: skip
            if stopped and not weapon.piercing:  # piercing never harms a parry (#408)
                if broken := equipment.break_parry(
                    target, foe, item, parrying, weapon_dice + doubled + extra
                ):
                    deltas.append(broken)
                    summary += f"; the {item} breaks"
            elif not stopped:
                if use.sneak is not None or (stealth and weapon.subtle):  # one more weapon die
                    extra += sum(
                        dice.roll(
                            1, weapon.damage[1], label=f"{name} sneak attack", by=action.actor
                        )
                    )
                through = 0  # extra damage that armor doesn't stop (D-140)
                extra += fit_damage
                own = weapon is self._weapon(char)  # the find in hand, not a shield or fists
                for found, power in treasure.named_powers(char, "slayer") if own else []:
                    if power["slot"] == "weapon" and power["against"] in (foe.get("nature") or []):
                        extra += sum(
                            dice.roll(*power["dice"], label=f"{name} {found}", by=action.actor)
                        )
                for more in use.extra:
                    assert more.dice is not None
                    rolled = sum(
                        dice.roll(*more.dice, label=f"{name} {more.name}", by=action.actor)
                    )
                    if more.ignore_armor:
                        through += rolled
                    else:
                        extra += rolled
                # Every damage die of the blow, bonus dice included, for its card (D-155).
                damage_dice = [[r.sides, face] for r in dice.log[mark:] for face in r.results]
                held = char.get("weapon") if in_hand else None
                cut = crafts.sharp_cut(char, held)  # a sharpened weapon (D-110)
                armor = 0 if weak else self._armor_against(foe, kind, weapon, cut, times)
                if cut and not char[crafts.SHARP]["used"]:
                    used = {**char[crafts.SHARP], "used": True}
                    deltas.append(StateDelta("set", action.actor, crafts.SHARP, used))
                damage = self._resisted(
                    foe, kind, max(0, weapon_dice + doubled + extra - armor) + through
                )
                damage = 0 if weapon.harmless else damage  # a net or a dart (D-140)
                if special.get("drop"):  # a drop strike: a D6 more and half the fall
                    latest = next(
                        (d.value for d in reversed(deltas) if d.target == FIGHT_TARGET), fight
                    )
                    damage, more = self._drop_hit(
                        action.actor,
                        target,
                        foe,
                        damage,
                        special["drop"],
                        dice,
                        slip,
                        state,
                        latest,
                    )
                    deltas += more
                if special.get("knock_out"):  # damage as blunt decides, but harms nothing
                    out = (
                        weapon_dice
                        + doubled
                        + extra
                        - self._armor_against(foe, self.pack.gear.blunt or kind, weapon, cut, times)
                    )
                    knocked = self._knock_out(target, foe, out, dice, slip, state, by=action.actor)
                    deltas += knocked
                    details["knocked_out"] = bool(knocked)
                    details.update(knock_out=True, no_harm=True)
                    damage = 0
                if shot and shot[1].stun and foe.get("creature") != "monster":  # D-140
                    deltas += self._stun_shot(
                        target, foe, damage, dice, slip, fight, by=action.actor
                    )
                    details["no_harm"] = True  # a critical pick can't add harm back
                    damage = 0
                if shot and shot[1].barbed and damage:  # a hunting arrow's barbs stick
                    deltas.append(StateDelta("set", target, kit.BARBED, action.actor))
                if monsters.high_hit(char, target, foe, ranged, action.params):
                    damage *= 2  # its weak spot high up (D-113)
                    details["high_spot"] = True
                if (
                    damage
                    and action.actor not in foe.get("hurt_by", [])
                    and abilities.keeps_grudges(pack.abilities, foe)
                ):
                    deltas.append(
                        StateDelta(
                            "set", target, "hurt_by", [*foe.get("hurt_by", []), action.actor]
                        )
                    )
                deltas += self._hit_deltas(target, foe, damage, brawl)
                if own and damage:  # a legendary weapon's poison and life drain (D-140)
                    after = _applied(state, deltas)
                    deltas += self._find_hit(action.actor, target, foe, damage, dice, slip, after)
                now = next((d.value for d in reversed(deltas) if d.target == FIGHT_TARGET), fight)
                deltas += self._weapon_effects(
                    action.actor, target, foe, weapon, damage, dice, slip, now
                )
                deltas += self._hit_abilities(use, target, foe, damage, dice, slip, action.actor)
                raw = weapon_dice + doubled + extra
                held_name = char.get("weapon")
                if (
                    not damage
                    and armor
                    and not special.get("knock_out")
                    and not ranged
                    and in_hand
                    and isinstance(held_name, str)
                    and (
                        broken := equipment.break_parry(action.actor, char, held_name, weapon, raw)
                    )
                ):  # armor that stops a blow whole harms the weapon (issue #408)
                    deltas.append(broken)
                    details["weapon_broken"] = held_name
                details.update(
                    weapon_dice=weapon_dice,
                    extra=extra,
                    crit=bool(doubled),
                    weak_spot=weak,
                    armor_times=times,
                    armor_cut=cut,
                )
                details.update(crit_dice=doubled, armor=armor, damage_dice=damage_dice)
                details["harm"] = self._killed(deltas, foe_name)
        elif roll.natural == NATURAL_FAILURE and (mishaps := self._mishaps(char, weapon, ranged)):
            changes = _Changes({**state, "fight": fight})
            _, fight = self._mishap(
                changes, {**state, "fight": fight}, action.actor, target, mishaps, dice, details
            )
            deltas += changes.deltas
            if fight is not state["fight"]:
                deltas.append(StateDelta("set", FIGHT_TARGET, "", fight))
        if (
            ranged
            and weapon.thrown is not None
            and not any(d.target == action.actor and d.path == "weapon" for d in deltas)
        ):  # a thrown weapon lands by the target
            deltas.append(StateDelta("set", action.actor, "dropped_weapon", char["weapon"]))
            deltas.append(StateDelta("set", action.actor, "weapon", None))
            if apart:
                deltas.append(StateDelta("set", action.actor, "weapon_away", apart))
        if ranged and weapon.reload and isinstance(held_key, str):  # it needs reloading
            emptied = [*(char.get(equipment.UNLOADED) or []), held_key]
            deltas.append(StateDelta("set", action.actor, equipment.UNLOADED, emptied))
        if roll.natural == NATURAL_FAILURE and not ranged and weapon is self._weapon(char):
            deltas += kit.ignite(char, action.actor)  # a burning weapon (D-140)
        if shot is not None:  # a special arrow is spent (D-140)
            deltas.append(kit.spend(char, deltas, action.actor, shot[0]))
            details["shot"] = shot[0]
        hit = roll.success and not stopped
        shaken = _Changes(_applied(state, deltas))  # a torch that hits, a candle (#411)
        swung = in_hand and char.get("weapon") == lights.held(char)
        for when in ("fight", *(["hit"] if hit and swung else [])):
            if out := lights.shake(self, shaken, action.actor, dice, when):
                deltas += shaken.deltas
                details["light_out"] = out
        if stealth:
            details["sneak"] = True
        if use.free is not None:
            details.update(free_ability=True, once=use.free.name)
        after_blow = _applied(state, deltas)["entities"][target]
        standing = not after_blow.get("dead") and after_blow.get("hp", 1) > 0
        if use.hook is not None and roll.success and standing:  # D-140
            now = next((d.value for d in reversed(deltas) if d.target == FIGHT_TARGET), fight)
            deltas += self._topple_try(target, foe, now, dice, slip, use.hook.name)
        fence = action.params.get("step")
        stepper = next((a for a in use.on_hit_effects or [] if a.effect == "fence_step"), None)
        if hit and stepper is not None and type(fence) is int and -2 <= fence <= 2 and fence:
            now = next((d.value for d in reversed(deltas) if d.target == FIGHT_TARGET), fight)
            apart = fights.distance(now, target, action.actor)
            moved = fights.with_distance(now, target, max(0, apart + fence), walker=action.actor)
            deltas.append(StateDelta("set", FIGHT_TARGET, "", moved))
            slip.append([stepper.name, f"{name} and {foe_name} move {abs(fence)} m"])
        if use.used:
            feinted = use.feint is not None and reaction is not None
            spent = [
                a
                for a in use.used
                if (hit or a.effect not in abilities.ON_HIT) and (a.effect != "feint" or feinted)
            ]
            cost = use.now + (use.on_hit if hit else 0) + (use.feint.wp if feinted else 0)
            wp_now = next(  # after a life drain on this blow (D-140)
                (d.value for d in reversed(deltas) if d.target == action.actor and d.path == "wp"),
                char["wp"],
            )
            deltas += abilities.pay(action.actor, {**char, "wp": wp_now}, cost)
            if spent:
                details.update(abilities=abilities.record(spent), ability_user=name)
                slip.extend(["Ability", f"{a.name} ({a.wp} WP)" if a.wp else a.name] for a in spent)
            if use.sneak is not None:
                details["sneak"] = True
        details.update(
            roll=roll.kept,
            natural=roll.natural,
            attack={"name": name, "target": foe_name, "hit": hit, "damage": damage},
        )
        word = f"hits {foe_name} for {damage} damage" if hit else f"misses {foe_name}"
        if hit and details.get("knock_out"):
            out = "knocks them out" if details.get("knocked_out") else "fails to knock them out"
            word = f"hits {foe_name} and {out}"
        summary = summary or f"{name} {word} (rolled {roll.kept} against {chance})"
        if details.get("weapon_broken"):
            summary += f"; the armor stops the blow and the {details['weapon_broken']} breaks"
        if details.get("light_out"):
            summary += f"; {details['light_out']}"
        return self._closed(Resolution(hit, summary, deltas, details), steps, helper)

    def _attack_variant(self, action: Action, state: JSON, dice: Dice) -> Resolution | None:
        """An attack an ability changes (D-093): one roll on two foes, two arrows with a
        bane, a second weapon's extra attack with a bane, or a one-handed melee weapon thrown.
        ``None`` when the attack names no such ability."""
        names = action.params.get("abilities")
        char = state["entities"][action.actor]
        name = entity_title(char) or action.actor
        named = abilities.pick(self.pack.abilities, char, names, name)
        variants = [a for a in named if a.effect in abilities.VARIANTS]
        if not variants:
            return None
        if len(variants) > 1 or action.params.get("maneuver") or action.params.get("topple"):
            raise IntentError("use one such attack ability at a time, on a plain attack")
        (ability,) = variants
        rest = [a for a in named if a is not ability]
        if short := abilities.wp_short(char, ability.wp + sum(a.wp for a in rest), ability.name):
            raise IntentError(short)
        weapon = self._wielded(char)
        if weapon is None:
            raise IntentError(f"{name} has no weapon for {ability.name}")
        if weapon.reload:  # one shot, then a reload (D-140)
            raise IntentError(f"{ability.name} can't be used with a weapon that needs reloading")
        if ability.skills and weapon.skill not in ability.skills:
            raise IntentError(f"{ability.name} works only with {', '.join(ability.skills)}")
        target = action.params.get("target")
        also = action.params.get("also") or target
        params: JSON = {**action.params, "abilities": [a.name for a in rest]}
        params.pop("also", None)
        params.pop("off_hand", None)
        first_kw: JSON = {}
        if (
            ability.effect in ("twin_shot", "quick_shot")
            and also != target
            and also not in self._foes_up(state)
        ):  # the second arrow is not lost without a word (issue #622)
            who = entity_title(state["entities"].get(also) or {}) or "That foe"
            raise IntentError(
                f"{who} can't be the second target of {ability.name}: pick a foe still standing"
            )
        second_weapon: Weapon | None = None
        reuse, banes = True, ()
        melee = weapon.range is None and not action.params.get("ranged")
        if ability.effect == "cleave":
            if not melee or "slash" not in weapon.types:
                raise IntentError(f"{ability.name} needs a slashing melee weapon")
            if also == target or also not in self._foes_up(state):
                raise IntentError(f"{ability.name} needs a second foe (also)")
            if len(weapon.types) > 1:
                params["damage_type"] = "slash"
        elif ability.effect == "twin_shot":
            if weapon.range is None:
                raise IntentError(f"{ability.name} needs a bow or other shooting weapon")
            params["ranged"] = True
            first_kw["extra_banes"] = banes = (ability.name,)
        elif ability.effect == "dual_wield":
            if arm := self._one_hand(char):
                raise IntentError(f"{ability.name} needs both arms, not {arm}")
            off_name = action.params.get("off_hand") or next(
                (w for w in gear.ready(char) if self._one_handed_melee(w)), None
            )
            if not melee or weapon.grip != 1 or weapon is self.pack.weapons.get(self.pack.unarmed):
                raise IntentError(f"{ability.name} needs a one-handed melee weapon in hand")
            if off_name not in gear.ready(char) or not self._one_handed_melee(off_name):
                raise IntentError(f"{ability.name} needs a second one-handed weapon at hand")
            off = self.pack.weapons[off_name]
            second_weapon = replace(off, requires=off.requires + 3)  # the off hand is weaker
            reuse, banes = False, (ability.name,)
        elif ability.effect == "quick_shot":  # two shots, the second with a bane (D-140)
            if weapon.range is None:
                raise IntentError(f"{ability.name} needs a shooting weapon")
            if fights.turn_used(state.get("fight"), action.actor)["moved"]:
                raise IntentError(f"{ability.name} works only before moving this round")
            params["ranged"] = True
            reuse, banes = False, (ability.name,)
        elif ability.effect == "multi_throw":
            return self._throws(action, state, dice, ability, rest, weapon)
        elif ability.effect == "ram":
            return self._ram(action, state, dice, ability, rest)
        else:  # throw_melee: up to the thrower's strength in meters
            if not melee or weapon.grip != 1 or weapon is self.pack.weapons.get(self.pack.unarmed):
                raise IntentError(f"{ability.name} needs a one-handed melee weapon in hand")
            params["ranged"] = True
            first_kw["weapon_as"] = replace(weapon, thrown=1)
        paid = {**char, "wp": char["wp"] - ability.wp}
        state1 = {**state, "entities": {**state["entities"], action.actor: paid}}
        first = self._attack(replace(action, params=params), state1, dice, **first_kw)
        deltas = [StateDelta("set", action.actor, "wp", paid["wp"]), *first.deltas]
        details = {**first.details, "variant": ability.name}
        details["abilities"] = [*abilities.record([ability]), *first.details.get("abilities", [])]
        details["ability_user"] = name
        details["slip"] = [*first.details["slip"], ["Ability", f"{ability.name} ({ability.wp} WP)"]]
        summary = f"{name} uses {ability.name}. {first.summary}"
        success = first.success
        state2 = _applied(state1, first.deltas)
        if ability.effect in ("cleave", "twin_shot", "dual_wield", "quick_shot") and (
            also in self._foes_up(state2)  # no second blow at a foe that is down
        ):
            roll = _rolled(first.details["chance"], first.details["roll"]) if reuse else None
            plain = Action(
                "attack",
                action.actor,
                {
                    "target": also,
                    **({"ranged": True} if ability.effect in ("twin_shot", "quick_shot") else {}),
                    **({"damage_type": params["damage_type"]} if "damage_type" in params else {}),
                },
                action.foes,
            )
            second = self._attack(
                plain,
                state2,
                dice,
                again=True,
                roll_as=roll,
                weapon_as=second_weapon,
                extra_banes=banes,
            )
            deltas += second.deltas
            hit = second.details["attack"]
            details["ability_attack"] = {
                **hit,
                "foe_max": second.details["foe_max"],
                "why": ability.name,
                "mishap": second.details.get("mishap"),
            }
            details["slip"] += second.details["slip"]
            details["harm"] = [*first.details.get("harm", []), *second.details.get("harm", [])]
            summary += f" {second.summary}"
            success = success or second.success
        return Resolution(success, summary, deltas, details)

    def _throws(
        self,
        action: Action,
        state: JSON,
        dice: Dice,
        ability: abilities.Ability,
        rest: list[abilities.Ability],
        weapon: Weapon,
    ) -> Resolution:
        """Two or three throwing weapons thrown as one action (D-140): the one in hand, then
        ones at hand. Two throws: a bane on the second; three: a bane on each. The ones
        thrown after the first land with the rest of the party's gear (carried again)."""
        char = state["entities"][action.actor]
        name = entity_title(char) or action.actor
        count = action.params.get("throws")
        if count not in (2, 3):
            raise IntentError(f"{ability.name} throws 2 or 3 weapons: say how many")
        if weapon.thrown is None or char.get("weapon") is None:
            raise IntentError(f"{ability.name} needs a throwing weapon in hand")
        spare = [w for w in gear.ready(char) if (rule := self.pack.weapons.get(w)) and rule.thrown]
        if len(spare) < count - 1:
            raise IntentError(f"{name} needs {count - 1} more throwing weapons at hand")
        wp = char["wp"] - ability.wp
        now = _applied(state, [StateDelta("set", action.actor, "wp", wp)])
        deltas = [StateDelta("set", action.actor, "wp", wp)]
        targets = [action.params.get("target"), action.params.get("also")]
        summary, slip, harm = f"{name} uses {ability.name}.", [], []
        success = False
        at_hand = gear.ready(char)
        for i in range(count):
            banes = (ability.name,) if count == 3 or i == 1 else ()
            target = targets[1] if i and targets[1] else targets[0]
            if i and target not in self._foes_up(now):  # the foe is down: no more throws
                break
            if i:  # the next one from at hand into the hand
                key = spare[i - 1]
                at_hand.remove(key)
                draw = [
                    StateDelta("set", action.actor, gear.AT_HAND, list(at_hand)),
                    StateDelta("set", action.actor, "weapon", key),
                ]
                now = _applied(now, draw)
                deltas += draw
            params = {**action.params, "target": target, "ranged": True}
            dropped = ("also", "throws", *(("feature", "step") if i else ()))
            params = {k: v for k, v in params.items() if k not in dropped}
            params["abilities"] = [a.name for a in rest] if not i else []
            one = self._attack(
                replace(action, params=params), now, dice, again=bool(i), extra_banes=banes
            )
            if i < count - 1:  # an earlier throw: picked up again, so not left by the foe
                one_deltas = [
                    d for d in one.deltas if d.path not in ("dropped_weapon", "weapon_away")
                ]
                thrown = now["entities"][action.actor]["weapon"]
                items = dict(_items(_applied(now, one_deltas)["entities"][action.actor]))
                items[thrown] = items.get(thrown, 0) + 1
                one_deltas.append(StateDelta("set", action.actor, "items", items))
            else:
                one_deltas = list(one.deltas)
            now = _applied(now, one_deltas)
            deltas += one_deltas
            summary += f" {one.summary}"
            slip += one.details.get("slip", [])
            harm += one.details.get("harm", [])
            success = success or one.success
        details = {
            "variant": ability.name,
            "abilities": abilities.record([ability, *rest]),
            "ability_user": name,
            "slip": [*slip, ["Ability", f"{ability.name} ({ability.wp} WP)"]],
            "harm": harm,
        }
        return Resolution(success, summary, deltas, details)

    def _ram(
        self,
        action: Action,
        state: JSON,
        dice: Dice,
        ability: abilities.Ability,
        rest: list[abilities.Ability],
    ) -> Resolution:
        """A mount rams a foe on foot as part of the rider's move (D-140): a riding roll,
        the ability's dice as blunt damage, the foe falls unless they keep their feet, it
        can be dodged but not parried, and it doesn't use the action."""
        char = state["entities"][action.actor]
        name = entity_title(char) or action.actor
        animal, skill = riding.mount(self, char), riding.skill(self, char)
        fight = state["fight"]
        need = self.pack.movement or 10
        if animal is None or not animal.trained or skill is None or ability.dice is None:
            raise IntentError(f"{ability.name} needs a combat-trained mount")
        if fights.turn_used(fight, action.actor)["moved"] < need:
            raise IntentError(f"{name} must ride at least {need} m this turn first")
        self._once(fight, action.actor, ability.name)
        foe = state["entities"].get(action.params.get("target"), {})
        if riding.mount(self, foe) is not None or foe.get("creature") == "monster":
            raise IntentError(f"{ability.name} is for a foe on foot")
        attribute = self.pack.skills.get(self.pack.evade_skill or "")
        ram = Weapon(skill, ability.dice, types=("blunt",), no_parry=True, heavy=attribute)
        wp = char["wp"] - ability.wp
        now = _applied(state, [StateDelta("set", action.actor, "wp", wp)])
        params = {**action.params, "abilities": [a.name for a in rest]}
        hit = self._attack(replace(action, params=params), now, dice, weapon_as=ram)
        details = {
            **hit.details,
            "variant": ability.name,
            "free_ability": True,
            "once": ability.name,
            "abilities": [*abilities.record([ability]), *hit.details.get("abilities", [])],
            "ability_user": name,
        }
        details["slip"] = [*hit.details["slip"], ["Ability", f"{ability.name} ({ability.wp} WP)"]]
        deltas = [StateDelta("set", action.actor, "wp", wp), *hit.deltas]
        return Resolution(
            hit.success, f"{name} uses {ability.name}. {hit.summary}", deltas, details
        )

    @staticmethod
    def _song(state: JSON, eid: str, foe: bool) -> list[str]:
        """The boon or bane a song gives ``eid`` until its singer's next turn (D-093)."""
        fight = state.get("fight") or {}
        song = fight.get("song")
        if not isinstance(song, dict):
            return []
        rounds = fight.get("round", 0) - song.get("round", 0)
        if rounds > 1 or (rounds == 1 and song.get("by") in fight.get("acted", [])):
            return []
        if foe and song.get("reach") and fights.distance(fight, eid) > song["reach"]:
            return []
        return [song["name"]] if (song.get("on") == "foes") == foe else []

    def _one_handed_melee(self, name: str) -> bool:
        weapon = self.pack.weapons.get(name)
        return weapon is not None and weapon.grip == 1 and weapon.range is None

    def _strike(
        self,
        state: JSON,
        actor: str,
        target: str,
        weapon: Weapon,
        ranged: bool,
        steps: int,
        unarmed: bool,
    ) -> abilities.Strike:
        """What attack abilities check about this attack (D-093)."""
        fight, chars = state.get("fight") or {}, state["entities"]
        moved = bool(steps or fights.turn_used(fight, actor)["moved"])
        # Party members share one distance to each foe: another one up stands by it in melee.
        near = fights.distance(fight, target, actor) <= max(self._reach(weapon), self.pack.reach)
        ally = any(
            p != actor and p in chars and fights.can_fight(fight, p, chars[p])
            for p in fight.get("pcs", [])
        )
        reach = self._range(chars[actor], weapon, actor) if ranged else None
        beyond = reach is not None and fights.distance(fight, target, actor) > reach
        return abilities.Strike(
            target,
            chars[target],
            weapon.skill,
            weapon.grip == 2,
            weapon.subtle,
            unarmed,
            ranged,
            moved,
            near and ally,
            state.get("clock", 0),
            DAY,
            beyond,
            ranged and chars[actor].get(equipment.AIMING) == target,
            self._body_armor(chars[actor]),
        )

    def _topple_try(
        self, target: str, foe: JSON, fight: JSON, dice: Dice, slip: list, why: str
    ) -> list[StateDelta]:
        """The target rolls the evade skill's attribute or falls (D-140)."""
        attribute = self.pack.skills.get(self.pack.evade_skill or "")
        if attribute is None or foe.get("creature") == "monster":
            return []
        foe_name = entity_title(foe) or target
        _, chance = self._target(foe, attribute, foe_name, npc=attribute not in foe)
        if roll_under(chance, [], [], dice, f"{foe_name} keeps their feet").success:
            slip.append([why, f"{foe_name} keeps their feet"])
            return []
        slip.append([why, f"{foe_name} is knocked down"])
        return [StateDelta("set", FIGHT_TARGET, "", fights.with_prone(fight, target, True))]

    def _hit_abilities(
        self,
        use: abilities.AttackUse,
        target: str,
        foe: JSON,
        damage: int,
        dice: Dice,
        slip: list,
        by: str,
    ) -> list[StateDelta]:
        """A bleeding wound or a dazing blow from an ability, on a hit that harms (D-140)."""
        out: list[StateDelta] = []
        foe_name = entity_title(foe) or target
        for ability in use.on_hit_effects or []:
            if not damage or foe.get("creature") == "monster":
                continue
            if ability.effect == "bleed" and ability.dice:
                rounds = sum(dice.roll(*ability.dice, label=f"{foe_name} {ability.name}", by=by))
                out.append(StateDelta("set", target, equipment.BLEEDING, rounds))
                slip.append([ability.name, f"{foe_name} bleeds for {rounds} rounds"])
            elif ability.effect == "daze":
                out.append(StateDelta("set", target, abilities.DAZED, ability.name))
                slip.append([ability.name, f"{foe_name} has a bane on their next roll"])
        return out

    def _mastered(self, char: JSON, weapon: Weapon, params: JSON, name: str) -> Weapon:
        """The weapon with the one feature a ``master`` ability lends it (D-140)."""
        feature = params.get("feature")
        named = params.get("abilities") if isinstance(params.get("abilities"), list) else []
        table = self.pack.abilities
        master = any(table[n].effect == "master" for n in named if n in table)
        if feature is None and not master:
            return weapon
        if not master or feature not in MASTER_FEATURES:
            raise IntentError(
                f"{name} lends a weapon a feature with a weapon-mastery ability: one of "
                + ", ".join(
                    "can't be parried" if f == "no_parry" else f.replace("_", " ")
                    for f in MASTER_FEATURES
                )
            )
        if feature == "penetrating":
            return replace(weapon, penetrating=weapon.types)
        return replace(weapon, **{feature: True})

    def _weapon_damage(
        self,
        char: JSON,
        weapon: Weapon,
        dice: Dice,
        name: str,
        prone: bool,
        double: bool,
        kind: str | None = None,
        bare: bool = False,
        by: str | None = None,
    ) -> tuple[int, int, int]:
        """``kind``: the damage type, for a penetrating weapon; ``bare``: an unarmed strike
        whose dice an ability changed."""
        net = weapon.damage_boon - _penetrates(weapon, kind)  # boons on damage (D-140)
        base = _damage_roll(weapon.damage, net, dice, f"{name} damage", by=by)
        crit = _damage_roll(weapon.damage, net, dice, f"{name} critical", by=by) if double else 0
        extra = self._bonus(char, weapon, dice, name, by=by)
        held = self._weapon(char)  # the weapon in hand, thrown too (D-135)
        if held is not None and (weapon is held or replace(held, thrown=weapon.thrown) == weapon):
            extra += treasure.bonus(char, "damage_bonus")
        if bare or weapon.unarmed or weapon is self.pack.weapons.get(self.pack.unarmed or ""):
            extra += lasting.unarmed(char, dice, name, by=by)
            for piece, _, armor in self._worn_armor(char):  # spikes on armor (D-140)
                if armor.unarmed_die:
                    extra += sum(dice.roll(1, armor.unarmed_die, label=f"{name} {piece}", by=by))
        if prone and self.pack.prone_damage:
            extra += sum(dice.roll(1, self.pack.prone_damage, label=f"{name} prone damage", by=by))
        return base, crit, extra

    @staticmethod
    def _closed(resolution: Resolution, steps: int, helper: str | None) -> Resolution:
        """The attack with the meters it closed in (they use up movement, D-056) and the
        helper who spent their turn on it."""
        details = dict(resolution.details)
        if steps:
            details["closed"] = steps
        if helper is not None:
            details["helper"] = helper
            details["acting"] = [*details.get("acting", []), helper]
        return replace(resolution, details=details)

    def _grapple_action(self, action: Action, state: JSON, dice: Dice) -> Resolution:
        target, held = maneuvers.partner(state, action.actor)
        name = entity_title(state["entities"][action.actor]) or action.actor
        weapon = self.pack.weapons.get(self.pack.unarmed)
        if target is None or held != (action.kind == "escape") or weapon is None:
            raise IntentError(f"{name} cannot {action.kind} a grapple now")
        foe = state["entities"][target]
        who = entity_title(foe) or target
        if not held:
            return Resolution(
                True,
                f"{name} releases {who}",
                maneuvers.effect("release", state["fight"], action.actor, target, foe),
            )
        order = replace(action, params={"target": target})
        return self._maneuver("escape", order, state, dice, weapon, name, who, [])

    def _maneuver(
        self,
        move: str,
        action: Action,
        state: JSON,
        dice: Dice,
        weapon: Weapon,
        name: str,
        foe_name: str,
        help_boon: list[str],
    ) -> Resolution:
        chars, target = state["entities"], action.params["target"]
        char = chars[action.actor]
        foe = chars[target]
        opposing_weapon = self._weapon(foe)
        if move in ("disarm", "grapple") and foe.get("creature") == "monster":
            raise IntentError(f"a monster cannot be the target of {move}")
        if move == "grapple" and maneuvers.partner(state, target)[0]:
            raise IntentError(f"{foe_name} is already in a grapple")
        if move == "disarm" and opposing_weapon is None:
            raise IntentError(f"{foe_name} has no weapon to disarm")
        opposed = (
            self.pack.evade_skill
            if move == "topple"
            else opposing_weapon.skill
            if move == "disarm"
            else weapon.skill
        )
        if opposed is None:
            raise IntentError(f"this rules pack has no {move}")
        attribute, chance = self._target(
            char, weapon.skill, name, npc=action.actor not in state["fight"]["pcs"]
        )
        banes = self._condition_banes(char, attribute, weapon.skill) + self._weapon_banes(
            char, weapon
        )

        boons = [*(["Toppling weapon"] if move == "topple" and weapon.toppling else []), *help_boon]
        boons += treasure.item_boons(char, weapon.skill, records(state))  # D-137
        legs = self.pack.gear.many_legs
        if move == "topple" and legs and legs in (foe.get("nature") or []):
            banes.append("stands on many legs")  # issue #408
        if move == "disarm" and opposing_weapon is not None and opposing_weapon.grip == 2:
            banes.append("they hold it in both hands")

        def mine() -> D20Roll:
            return roll_under(chance, boons, banes, dice, f"{name} {move}", by=action.actor)

        fixed = self.pack.npc.monster_evade if self.pack.npc else None
        if chars[target].get("creature") != "monster":
            fixed = None  # a monster keeps its feet on the pack's fixed number (issue #201)
        roll, theirs, *_ = self._opposed(
            {"id": target, "skill": opposed}, chars, mine, dice, chance=fixed, found=records(state)
        )
        won = _wins(roll, theirs)
        slip = [
            *(["Boon", b] for b in boons),
            *(["Bane", b] for b in banes),
            *(["Bane", f"{foe_name}: {b}"] for b in theirs.banes),
            [name, f"{weapon.skill} {roll.kept} against {chance}"],
            [foe_name, f"{opposed} {theirs.kept} against {theirs.target}"],
        ]
        word = maneuvers.VERBS[move][not won]
        deltas = maneuvers.effect(move, state["fight"], action.actor, target, foe) if won else []
        away = self.pack.gear.disarm_away
        chain = kit.chained(self, foe, foe.get("weapon"))  # it falls at their feet (D-140)
        if won and move == "disarm" and away and not chain:  # it lands meters off (#408)
            (meters,) = dice.roll(1, away, label=f"{foe_name}'s weapon lands", by=action.actor)
            deltas.append(StateDelta("set", target, "weapon_away", meters))
        if not won and move == "grapple":  # a failed grapple leaves the grappler down
            prone = fights.with_prone(state["fight"], action.actor, True)
            deltas.append(StateDelta("set", FIGHT_TARGET, "", prone))
        return Resolution(
            won,
            f"{name} {word} {foe_name}",
            deltas,
            {
                "slip": slip,
                move: won,
                "maneuver": move,
                "maneuver_actor": action.actor,
                "skill": weapon.skill,
                "natural": roll.natural,
                "target": chance,
                "roll": roll.kept,
                "boons": boons,
                "banes": banes,
                "foe": target,
                "foe_roll": {"target": theirs.target, "roll": theirs.kept},
            },
        )

    def _crit(
        self, action: Action, resolution: Resolution, pick: Pick, state: JSON, dice: Dice
    ) -> Resolution:
        """The attacker's pick on a critical hit: double the weapon's dice, or ignore armor
        with a piercing weapon."""
        details = resolution.details
        target = details["foe"]
        weapon = self._struck_with(state["entities"][action.actor], details)
        if weapon is None:
            raise IntentError("no weapon for a critical hit")
        if pick.choice == "crit_attack":
            return self._free_attack(
                action, self._single(weapon, resolution, state), pick, state, dice
            )
        if pick.choice == "crit_damage":  # already rolled with the attack: keep it
            return replace(
                resolution,
                summary=f"{resolution.summary}. A critical hit: the weapon's dice are doubled",
                details={**details, "crit": False, "crit_pick": pick.choice},
            )
        if not weapon.piercing or details.get("no_harm"):
            raise IntentError("only a piercing weapon that harms can ignore armor")
        weapon_dice, word = details["weapon_dice"], "it pierces the armor"
        foe = state["entities"][target]
        kind = details.get("damage_type", next(iter(weapon.types), None))
        damage = self._resisted(foe, kind, weapon_dice + details["extra"])
        deltas = [
            d
            for d in resolution.deltas
            if not (d.target == target and d.path in ("hp", "dead", fights.KNOCKED_OUT))
        ] + self._hit_deltas(target, foe, damage, _brawl_after(resolution, state))
        bled = any(d.target == target and d.path == equipment.BLEEDING for d in deltas)
        if weapon.wounding and damage and not bled and state.get("fight"):  # D-140
            slip = details.get("slip", [])
            wound = replace(weapon, heavy=None, entangling=False)
            deltas += self._weapon_effects(
                action.actor, target, foe, wound, damage, dice, slip, state["fight"]
            )
        new: JSON = {
            "harm": self._killed(deltas, entity_title(foe) or target),
            "crit": False,
            "crit_pick": pick.choice,
            "attack": {**details["attack"], "damage": damage},
            "armor": 0,
            "crit_dice": 0,
        }
        summary = f"{resolution.summary}. A critical hit: {word}, {damage} damage in all"
        return Resolution(resolution.success, summary, deltas, {**details, **new})

    def _single(self, weapon: Weapon, resolution: Resolution, state: JSON) -> Resolution:
        """The critical hit again with the weapon's dice counted once, not doubled."""
        details = resolution.details
        target = details["foe"]
        foe = state["entities"][target]
        kind = details.get("damage_type", next(iter(weapon.types), None))
        times = details.get("armor_times", 1)
        cut = details.get("armor_cut", 0)
        weak = details.get("weak_spot")
        armor = 0 if weak else self._armor_against(foe, kind, weapon, cut, times)
        damage = self._resisted(
            foe, kind, max(0, details["weapon_dice"] + details["extra"] - armor)
        )
        damage = 0 if weapon.harmless or details.get("no_harm") else damage
        deltas = [
            d
            for d in resolution.deltas
            if not (d.target == target and d.path in ("hp", "dead", fights.KNOCKED_OUT))
            and not (not damage and d.target == target and d.path == equipment.BLEEDING)
        ] + self._hit_deltas(target, foe, damage, _brawl_after(resolution, state))
        new: JSON = {
            "harm": self._killed(deltas, entity_title(foe) or target),
            "attack": {**details["attack"], "damage": damage},
            "armor": armor,
            "crit_dice": 0,
        }
        return replace(resolution, deltas=deltas, details={**details, **new})

    def _free_attack(
        self, action: Action, resolution: Resolution, pick: Pick, state: JSON, dice: Dice
    ) -> Resolution:
        """A critical hit's free attack on another foe within reach: an ordinary attack that
        costs nothing and offers no further critical pick."""
        allowed = [
            o
            for c in self.choices(action, resolution, state)
            if c.id == "crit_attack"
            for o, _ in c.options
        ]
        if pick.option not in allowed:
            raise IntentError("pick another foe within reach for the free attack")
        if condition := (resolution.details.get("pushed") or {}).get("condition"):
            me = state["entities"][action.actor]
            held = [*me.get("conditions", []), condition]
            state = {
                **state,
                "entities": {**state["entities"], action.actor: {**me, "conditions": held}},
            }
        params = {"target": pick.option, "damage_type": resolution.details.get("damage_type")}
        for delta in reversed(resolution.deltas):
            if delta.target == FIGHT_TARGET and isinstance(delta.value, dict):
                state = {**state, "fight": delta.value}
                break
        extra = self._attack(replace(action, params=params), state, dice)
        hit = extra.details["attack"]
        free = {**hit, "foe_max": extra.details["foe_max"], "mishap": extra.details.get("mishap")}
        new: JSON = {
            "crit": False,
            "crit_pick": pick.choice,
            "free_attack": free,
            "slip": [*resolution.details["slip"], *extra.details["slip"]],
            "harm": [*resolution.details.get("harm", []), *extra.details.get("harm", [])],
        }
        summary = f"{resolution.summary}. A critical hit: a free extra attack. {extra.summary}"
        deltas = [*resolution.deltas, *extra.deltas]
        return Resolution(resolution.success, summary, deltas, {**resolution.details, **new})

    def _shove(
        self, resolution: Resolution, state: JSON, way: str | None, shover: str
    ) -> Resolution:
        """Push the foe just hit 2 m, farther away, to the side or closer: no movement cost
        and no free attacks."""
        if way not in SHOVES:
            raise IntentError(f"shove {', '.join(SHOVES)}")
        target = resolution.details["foe"]
        fight = state["fight"]
        for delta in reversed(resolution.deltas):  # the attack may already have closed in
            if delta.target == FIGHT_TARGET and isinstance(delta.value, dict):
                fight = delta.value
                break
        apart = fights.distance(fight, target, shover)
        moved = fights.with_distance(fight, target, apart + SHOVES[way], shover)
        foe = state["entities"][target]
        name = entity_title(foe) or target
        deltas = [*resolution.deltas, StateDelta("set", FIGHT_TARGET, "", moved)]
        summary = f"{resolution.summary}. {name} is shoved {SHOVE_WORDS[way]}"
        details = {**resolution.details, "shoved": name, "shove": way}
        return Resolution(resolution.success, summary, deltas, details)

    @staticmethod
    def _killed(deltas: list[StateDelta], name: str) -> list[JSON]:
        if any(d.path == fights.KNOCKED_OUT for d in deltas):
            return [{"name": name, "what": "is knocked out"}]
        return (
            [{"name": name, "what": "dies instantly"}]
            if any(d.path == "dead" for d in deltas)
            else []
        )

    def _pick_up(self, action: Action, state: JSON, dice: Dice) -> Resolution:
        """Pick up the weapon a mishap knocked away; it takes the character's action. A
        tossed weapon is first walked to with the movement left; a stuck one takes a roll of
        the strength attribute to pull free (issue #177)."""
        char = state["entities"][action.actor]
        name = entity_title(char) or action.actor
        dropped = char.get("dropped_weapon")
        if dropped is None:
            raise IntentError(f"{name} has no dropped weapon to pick up")
        if not fights.can_fight(state.get("fight"), action.actor, char):
            raise IntentError(f"{name} can't act now")
        weapon = self.pack.weapons.get(dropped)
        if self._weapon(char) or (weapon and weapon.grip == 2 and char.get("shield")):
            raise IntentError(f"{name} does not have enough free hands")
        details: JSON = {}
        away = char.get("weapon_away") or 0
        if away:
            if away > self._left(state.get("fight"), action.actor, char):
                raise IntentError(f"the {dropped} lies {away} m away: not enough movement left")
            details["closed"] = away  # walking there uses the movement (D-056)
        deltas = [
            StateDelta("set", action.actor, "weapon", dropped),
            StateDelta("set", action.actor, "dropped_weapon", None),
        ]
        row = (char.get(IN_USE) or {}).get(DROPPED)
        if isinstance(row, dict) and row.get("item") == dropped:  # the find again (D-136)
            table = {k: v for k, v in char[IN_USE].items() if k != DROPPED}
            deltas.append(StateDelta("set", action.actor, IN_USE, {**table, "weapon": row}))
        if away:
            deltas.append(StateDelta("set", action.actor, "weapon_away", None))
        if char.get("weapon_stuck") and self.pack.strength:
            attribute = self.pack.strength
            _, chance = self._target(char, attribute, name)
            banes = self._condition_banes(char, attribute)
            roll = roll_under(chance, [], banes, dice, f"{attribute} roll", by=action.actor)
            details.update(roll=roll.kept, chance=chance, natural=roll.natural, skill=attribute)
            details["banes"] = banes  # with the skill and chance: shown on the button (D-165)
            details["slip"] = [*(["Bane", b] for b in banes), ["Roll", f"{roll.kept} vs {chance}"]]
            if not roll.success:
                return Resolution(False, f"{name} can't pull the {dropped} free", [], details)
            deltas.append(StateDelta("set", action.actor, "weapon_stuck", False))
            return Resolution(True, f"{name} pulls the {dropped} free", deltas, details)
        return Resolution(True, f"{name} picks up the {dropped}", deltas, details)

    def _laden(self, eid: str, state: JSON, dice: Dice) -> Resolution | None:
        """An over-encumbered character rolls the pack's carry attribute to move on; a
        failed roll is the resolution (they stay, or drop things first), else ``None``."""
        char, rules = state["entities"][eid], self.pack.carry
        if rules is None or not carry.over(self.pack, char):
            return None
        name = entity_title(char) or eid
        attribute, chance = self._target(char, rules.attribute, name)
        banes = self._condition_banes(char, attribute, attribute)
        roll = roll_under(chance, [], banes, dice, f"{attribute} roll to carry the load", by=eid)
        details: JSON = {"roll": roll.kept, "target": chance, "laden": True}
        if banes:
            details["slip"] = [["Bane", r] for r in banes]
        if roll.success:
            return None
        why = "carrying someone" if char.get(carry.CARRYING) else "carrying too much"
        return Resolution(
            False, f"{name} is {why} and can't move on: drop something, or stay", [], details
        )

    def _carry(self, action: Action, state: JSON) -> Resolution:
        """Pick up a person to carry (an action in a fight) or put them down (free)."""
        chars = state["entities"]
        char = chars[action.actor]
        name = entity_title(char) or action.actor
        held = char.get(carry.CARRYING)
        if action.kind == "put_down":
            if not held:
                raise IntentError(f"{name} isn't carrying anyone")
            who = entity_title(chars.get(held, {})) or held
            delta = StateDelta("set", action.actor, carry.CARRYING, None)
            return Resolution(True, f"{name} puts {who} down", [delta])
        target = action.params.get("target")
        if held:
            raise IntentError(f"{name} is already carrying someone")
        if (
            target == action.actor
            or target not in chars
            or chars[target].get("kind", "character") != "character"
            or target not in (*state["scene"]["present"], *(state.get("party") or []))
        ):
            raise IntentError("name a person present to carry")
        who = entity_title(chars[target]) or target
        delta = StateDelta("set", action.actor, carry.CARRYING, target)
        return Resolution(True, f"{name} lifts {who} to carry", [delta])

    def _use_item(self, action: Action, state: JSON, dice: Dice) -> Resolution:
        """Use up carried items with a rule effect, such as healing potions (#228): one for
        each person named. Without one left, nothing is rolled or changed for that person,
        and the brief says so plainly."""
        chars = state["entities"]
        name = entity_title(chars[action.actor]) or action.actor
        wanted = str(action.params.get("item", ""))
        if key := treasure.mine(chars[action.actor], wanted, records(state)):
            return self._drink(action, state, dice, key)
        if key := treasure.mine(chars[action.actor], wanted, arcana.unknowns(state)):
            return self._open_unknown(action, state, dice, key)
        rule = next((r for k, r in self.pack.items.items() if k.lower() == wanted.lower()), None)
        antidote = self.pack.poison.antidote if self.pack.poison else None
        if antidote and antidote.lower() == wanted.lower():
            return self._antidote(action, state, antidote)
        mine = chars[action.actor].get("items") or {}
        own = next((k for k in mine if k.lower() == wanted.lower() and mine[k]), None)
        if rule is not None and (rule.oil or rule.fitting) and own:  # D-140, issue #600
            return kit.use(self, action, state, dice, own, rule)
        item = next((k for k in self.pack.items if k.lower() == wanted.lower()), "")
        wielded = item and chars[action.actor].get("weapon") == item
        if rule is not None and rule.light is not None and (own or wielded):  # lit or put out
            out = lights.held(chars[action.actor]) == item
            light = Action("light", action.actor, {"item": item, "out": out})
            return lights.resolve(self, light, state, dice)
        if rule is None or rule.heal is None:
            raise StoryOnly(f"the rules give {wanted} no effect to use")
        targets = action.params.get("targets") or [action.actor]
        here = (*state["scene"]["present"], action.actor)
        if not isinstance(targets, list) or any(t not in chars or t not in here for t in targets):
            raise IntentError("name who it is for: the exact IDs of people present")
        carried = dict(chars[action.actor].get("items") or {})
        key = next((k for k in carried if k.lower() == wanted.lower()), wanted)
        deltas: list[StateDelta] = []
        lines: list[str] = []
        healed_all: list[JSON] = []
        for target in targets:
            whom = "themselves" if target == action.actor else entity_title(chars[target]) or target
            if carried.get(key, 0) < 1:
                lines.append(f"{name} has no {wanted} left for {whom}: nothing is used")
                continue
            carried[key] -= 1
            who = chars[target]
            count, sides = rule.heal
            healed = sum(dice.roll(count, sides, label=f"{key} for {whom}", by=action.actor))
            if "hp" in who:
                hp = min(who.get("max_hp", who["hp"]), who["hp"] + healed)
                deltas.append(StateDelta("set", target, "hp", hp))
                if hp > 0 and who.get("death") is not None:
                    deltas.append(StateDelta("set", target, "death", None))
                if hp > 0 and who.get(fights.KNOCKED_OUT):
                    deltas.append(StateDelta("set", target, fights.KNOCKED_OUT, False))
            lines.append(f"{name} uses {key} on {whom}: {healed} HP back")
            healed_all.append({"target": whom, "healed": healed})
        if healed_all:
            left = {k: n for k, n in carried.items() if n}
            deltas.insert(0, StateDelta("set", action.actor, "items", left))
        details = {"item": key, "used": healed_all}
        return Resolution(bool(healed_all), "; ".join(lines), deltas, details)

    def _potion_cast(self, action: Action, state: JSON, spent_ok: bool = True) -> Action:
        """A spell potion used with ``use_item`` as the ``cast`` it is (D-138), so foes
        react to it like any spell; any other action is returned as it is."""
        if action.kind != "use_item" or action.actor not in state.get("entities", {}):
            return action
        found = records(state)
        wanted = action.params.get("item")
        key = treasure.mine(state["entities"][action.actor], wanted, found)
        if key is None and spent_ok:  # after the turn the potion is gone; its record stays
            key = next(
                (k for k in found if isinstance(wanted, str) and k.lower() == wanted.lower()), None
            )
        if key is None or found[key].get("effect") != "spell_once":
            return action
        skip = ("item", "condition", "spell", "from_item", "spell_item")
        params = {k: v for k, v in action.params.items() if k not in skip}
        if "spell_item" in action.params:  # the spell's own item, not the potion
            params["item"] = action.params["spell_item"]
        whom = action.params.get("targets")
        if "target" not in params and isinstance(whom, list) and len(whom) == 1:
            params["target"] = whom[0]  # the one it is given to (use_item's targets)
        params.update(spell=found[key].get("spell"), from_item=key)
        return replace(action, kind="cast", params=params)

    def _open_unknown(self, action: Action, state: JSON, dice: Dice, key: str) -> Resolution:
        """Using an unknown find shows what it is, then uses it as that (issue #593)."""
        true, shown = arcana.reveal(state, action.actor, key)
        after = _applied(state, shown)
        name = entity_title(state["entities"][action.actor]) or action.actor
        try:
            used = self._use_item(
                replace(action, params={**action.params, "item": true}), after, dice
            )
        except IntentError:
            return Resolution(False, f"{name} opens the {key}: it is {true}", shown)
        summary = f"{name} opens the {key}: it is {true}. {used.summary}"
        return Resolution(used.success, summary, [*shown, *used.deltas], used.details)

    def _drink(self, action: Action, state: JSON, dice: Dice, key: str) -> Resolution:
        """A special potion (D-135): heals as its base item, cures a poison or else one
        condition, or casts its spell once; then it is gone."""
        find = records(state)[key]
        effect = find.get("effect")
        if effect == "spell_once":
            return casting.cast(self, self._potion_cast(action, state, False), state, dice)
        if effect not in ("heal", "cure"):
            raise IntentError(f"{key} is not drunk or used up: its power works while held")
        changes = _Changes(state)
        whom = action.params.get("targets") or [action.actor]
        if len(whom) > 1:
            raise IntentError(f"{key} is one potion: name one person to use it on")
        target = whom[0]
        target = self._present(state, target, "target", ())
        name = changes.name(action.actor)
        whom = "themselves" if target == action.actor else changes.name(target)
        who, line = changes[target], ""
        if effect == "heal":
            rule = self.pack.items.get(str(find.get("item")))
            if rule is None or rule.heal is None or "hp" not in who:
                raise IntentError(f"{key} has no healing the rules know")
            healed = sum(dice.roll(*rule.heal, label=f"{key} for {whom}", by=action.actor))
            hp = min(who.get("max_hp", who["hp"]), who["hp"] + healed)
            changes.set(target, "hp", hp)
            if hp > 0 and who.get("death") is not None:
                changes.set(target, "death", None)
            if hp > 0 and who.get(fights.KNOCKED_OUT):
                changes.set(target, fights.KNOCKED_OUT, False)
            line = f"{healed} HP back"
        elif hazards.cure(changes, target):
            line = "the poison stops working"
        else:
            had = [c for c in who.get("conditions") or [] if isinstance(c, str)]
            pick = action.params.get("condition")
            gone = pick if pick in had else had[0] if had else None
            if gone is None:
                return Resolution(False, f"{whom} has no poison or condition for {key} to cure")
            changes.set(target, "conditions", [c for c in had if c != gone])
            line = f"no longer {gone}"
        items = _items(changes[action.actor])
        items[key] -= 1
        changes.set(action.actor, "items", {k: n for k, n in items.items() if n > 0})
        details = {"item": key, "slip": [["Item", f"{key}: {line}"]]}
        return Resolution(True, f"{name} uses {key} on {whom}: {line}", changes.deltas, details)

    def _antidote(self, action: Action, state: JSON, item: str) -> Resolution:
        """An antidote ends a poison on the person it is given to (issue #363)."""
        changes = _Changes(state)
        target = (action.params.get("targets") or [action.actor])[0]
        target = self._present(state, target, "target", ())
        name, whom = changes.name(action.actor), changes.name(target)
        carried = _items(changes[action.actor])
        key = next((k for k in carried if k.lower() == item.lower()), None)
        if key is None:
            return Resolution(False, f"{name} has no {item} left: nothing is used")
        left = {k: n - (k == key) for k, n in carried.items()}
        changes.set(action.actor, "items", {k: n for k, n in left.items() if n})
        cured = hazards.cure(changes, target)
        what = "the poison stops working" if cured else "nothing changes"
        return Resolution(True, f"{name} gives {whom} the {key}: {what}", changes.deltas)

    def _free(self, action: Action, state: JSON) -> Resolution:
        """Crouch or stand up: a free action on the character's own turn (D-056)."""
        fight, char = state.get("fight"), state["entities"][action.actor]
        name = entity_title(char) or action.actor
        if not fight or action.actor not in fight.get("pcs", []):
            raise IntentError(f"{name} is not in a fight")
        if not fights.can_fight(fight, action.actor, char):
            raise IntentError(f"{name} can't act now")
        prone = action.kind == "crouch"
        if fights.is_prone(fight, action.actor) == prone:
            raise IntentError(f"{name} is already {'prone' if prone else 'on their feet'}")
        deltas = [
            StateDelta("set", FIGHT_TARGET, "", fights.with_prone(fight, action.actor, prone))
        ]
        return Resolution(True, f"{name} {FREE_ACTIONS[action.kind]}", deltas)

    def _helpers(self, state: JSON, actor: str) -> list[str]:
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

    def _waitable(self, state: JSON, actor: str) -> list[str]:
        """Who the character may swap cards with: a foe or another player character still to
        act this round (not one whose turn went on a parry, dodge or help), with a later card,
        who hasn't waited. A character who has waited
        may wait again (the Wait rule, D-042, D-044, D-048)."""
        fight = state.get("fight") or {}
        mine = fight.get("cards", {}).get(actor)
        if mine is None:
            return []
        chars, here = state["entities"], state["scene"]["present"]
        pcs = [
            p
            for p in fight["pcs"]
            if p != actor and p in here and p in chars and fights.takes_turn(fight, p, chars[p])
        ]
        later = [
            (n, f)
            for n, f in fights.slots(fight)
            if (f in pcs or f in self._foes_up(state))
            and n > mine
            and f not in fight.get("acted", [])
            and f not in fight.get("reacted", [])  # a reaction or help used up their turn
            and f not in fight.get("waited", [])
        ]
        # A group sharing a card is one choice: the swap moves the whole group (D-046). With
        # a monster that has several cards the character picks which one (D-062): that
        # choice names the card too.
        firsts: dict[int, str] = {}
        for n, f in later:
            several = len(fights.all_cards(fight, f)) > 1
            firsts.setdefault(n, json.dumps([f, n]) if several else f)
        return list(firsts.values())

    def _wait(self, action: Action, state: JSON) -> Resolution:
        """Wait: swap cards with someone who acts later, so they act now and the character
        later in the round. It is not the character's action; they still have it."""
        fight, chars = state.get("fight"), state["entities"]
        name = entity_title(chars[action.actor]) or action.actor
        if not fight:
            raise IntentError("there is no fight to wait in")
        other, card = action.params.get("with"), action.params.get("card")
        waitable = self._waitable(state, action.actor)
        picks = {o: (o, None) for o in waitable if not o.startswith("[")}
        for o in waitable:
            if o.startswith("["):
                eid, n = json.loads(o)
                picks[o] = (eid, n)
                picks.setdefault(eid, (eid, n))  # a monster named alone: its next later card
        if isinstance(other, str) and card is not None:
            other = json.dumps([other, card])
        if other not in picks:
            raise IntentError(f"{name} can't swap cards with {other!r} now")
        other, card = picks[other]
        deltas = [StateDelta("set", FIGHT_TARGET, "", _swap(fight, action.actor, other, card))]
        who = entity_title(chars[other]) or other
        return Resolution(True, f"{name} waits and lets {who} go first", deltas, {"wait": other})

    def _foes_up(self, state: JSON) -> list[str]:
        """The foes of the fight in progress who can still fight."""
        fight = state["fight"]
        chars = state["entities"]
        here = state["scene"]["present"]  # someone left behind is no longer in the fight
        return [
            eid
            for eid in fight["fighters"]
            if eid not in fight["pcs"]
            and eid in here
            and eid in chars
            and fights.can_fight(fight, eid, chars[eid])
        ]

    def panel(self, actor: str, state: JSON) -> Panel | None:
        fight = state.get("fight")
        chars = state["entities"]
        if actor not in chars:
            return None
        if not fight:  # no fight, but someone may be at 0 HP
            tend = self._death_buttons(actor, state)
            ids = dict.fromkeys([*(state.get("party") or [actor]), *self._downed(state)])
            rows = tuple(
                PanelRow(
                    e,
                    entity_title(chars[e]) or e,
                    fights.state_word(None, e, chars[e]),
                    self.health(chars[e]),
                )
                for e in ids
                if e in chars and "hp" in chars[e]
            )
            if tend:
                return Panel("Someone is down", rows, tend)
            session = experience.button(self, actor, state)
            if self.pack.rest and _whole(chars[actor].get("hp"), 1):
                return Panel(
                    "Rest",
                    rows,
                    (
                        *(self._rest_button(actor, unit, state) for unit in ACTIVITY_TIME),
                        *self._rest_ability_buttons(actor, state),
                        *((session,) if session else ()),
                    ),
                )
            return Panel("Session", rows, (session,)) if session else None
        used = fights.turn_used(fight, actor)
        left = self._left(fight, actor, chars[actor]) if self.pack.movement else 0
        started = bool(used["action"] or used["moved"] or used["free"])
        doing = ""  # what the character whose turn goes on still has (D-056)
        if (fight.get("turn") or {}).get("pc") == actor:
            doing = ", action used" if used["action"] else ""
            doing += f", {left} m left to move" if self.pack.movement else ""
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
                self.health(chars[eid]),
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
        targets = tuple((eid, entity_title(chars[eid]) or eid) for eid in self._foes_up(state))
        prone = fights.is_prone(fight, actor)
        can_move = up and bool(self.pack.movement) and left > 0 and not prone
        no_move = why or (
            "This rules pack has no movement rules."
            if not self.pack.movement
            else f"{who} is prone: stand up first."
            if prone
            else f"{who} has no movement left this turn."
        )
        can_dash = up and acts and bool(self.pack.movement) and not prone
        far = tuple(t for t in targets if fights.distance(fight, t[0], actor) > 0)

        def no_far(can: bool, reason: str) -> str:
            return "Every foe is already close." if can and not far else reason

        no_dash = no_move if not self.pack.movement or prone else no_act
        char = chars[actor]
        partner, held = maneuvers.partner(state, actor)
        unarmed = self.pack.weapons.get(self.pack.unarmed)
        weapon = unarmed if partner else self._wielded(char)
        span = self._reach(weapon) + (0 if prone else left)  # moving first is free
        has_distance = self.pack.movement is not None or (
            weapon is not None and weapon.reach is not None
        )
        reach = tuple(
            t
            for t in targets
            if (not partner or t[0] == partner)
            and (not has_distance or fights.distance(fight, t[0], actor) <= span)
        )
        kinds: tuple[str | None, ...] = (None,)
        if weapon is not None and len(weapon.types) > 1:
            kinds = tuple(weapon.types)
        helpers = [(None, "")] + [
            (h, f", helped by {entity_title(chars[h]) or h}") for h in self._helpers(state, actor)
        ]

        def options(
            kinds: tuple[str | None, ...], eligible: tuple[tuple[str, str], ...] = reach
        ) -> tuple[tuple[str, str], ...]:
            """Each target, with each damage type and each helper (D-056)."""
            return tuple(
                (
                    target
                    if kind is None and helper is None
                    else json.dumps([target, kind, helper]),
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
                if chars[t[0]].get("creature") != "monster" and self._weapon(chars[t[0]])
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
                <= self._reach(unarmed) + (0 if prone else left)
            ),
        )
        weak = weapon is not None and self._too_weak(chars[actor], weapon)
        unusable = (
            equipment.unusable(char, weapon, char.get("weapon"))
            if weapon and weapon is self._weapon(char)
            else ""
        )
        no_attack = (
            no_act
            if up and not acts
            else why
            or unusable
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

        later = tuple((o, card_of(o)) for o in self._waitable(state, actor))
        no_wait = "Nobody acts later this round."
        can_hit = (
            acts and weapon is not None and not weak and not unusable and bool(reach) and not held
        )
        bow = weapon is not None and weapon.range is not None and not partner
        if bow:  # a ranged weapon only shoots (issue #338)
            can_hit, no_attack = False, f"{who} can't strike in melee with a ranged weapon."
        shot, no_shot = self._shot_targets(state, actor, targets, partner, weapon)
        can_shoot = acts and not weak and not unusable and not held and bool(shot)
        no_shot = (no_act if up and not acts else why) or unusable or no_shot
        free_hand = (not weapon or weapon.grip == 1) and not (
            self._weapon(char) and char.get("shield")
        )
        no_topple = no_attack if self.pack.evade_skill else "This rules pack has no topple."
        piercing = bool(weapon and weapon.piercing)
        no_weak = no_attack if piercing else "Only a piercing weapon can find a weak spot."
        no_wait = f"{who} has already started their turn." if started else no_wait
        free = [
            Button(
                kind,
                {"crouch": "Crouch", "stand": "Stand up"}[kind],
                up and not partner and kind not in used["free"] and prone != (kind == "crouch"),
                why
                or (
                    f"{who} can do that only once a turn."
                    if kind in used["free"]
                    else f"{who} is {'already prone' if prone else 'on their feet'}."
                ),
            )
            for kind in FREE_ACTIONS
        ]
        ability_buttons = []
        for ability in abilities.held(self.pack.abilities, char):
            if ability.effect not in abilities.ON_ATTACK or weapon is None:
                continue
            pool = shot if bow else reach
            fits = []
            for t in pool:
                strike = self._strike(
                    state, actor, t[0], weapon, bool(bow), 0, weapon is unarmed or bool(partner)
                )
                sneaking = ability.when == "sneak" and any(
                    a.effect == "sneak" and not abilities.attack_reason(a, char, strike, True)
                    for a in abilities.held(self.pack.abilities, char)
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
        for ability in abilities.held(self.pack.abilities, char):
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
                spare = any(self._one_handed_melee(w) for w in gear.ready(char))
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
                    f"{'Throw' if ability.effect == 'throw_melee' else 'Attack'} "
                    f"with {ability.name}",
                    bool(can) and not short,
                    short or why_not,
                    picks,
                )
            )
        buttons = (
            Button("attack", "Attack", can_hit, no_attack, strikes),
            *ability_buttons,
            Button("shoot", "Shoot or throw", can_shoot, no_shot, options(kinds, shot)),
            Button(
                "topple",
                "Topple",
                can_hit and not partner and bool(self.pack.evade_skill),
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
                "Requires an armed foe in reach that isn't a monster.",
                disarm,
            ),
            Button(
                "grapple",
                "Grapple",
                acts and not partner and free_hand and bool(grapple) and bool(self.pack.unarmed),
                "Requires a free hand and a foe you can grapple.",
                grapple,
            ),
            *(
                (
                    Button("escape", "Break free", acts, no_act)
                    if held
                    else Button("release", "Release", up, why),
                )
                if partner
                else ()
            ),
            Button(
                "move_in", "Move closer", can_move and bool(far), no_far(can_move, no_move), far
            ),
            Button(
                "dash_in", "Dash closer", can_dash and bool(far), no_far(can_dash, no_dash), far
            ),
            Button("move_away", "Move away", can_move, no_move),
            Button("dash_away", "Dash away", can_dash, no_dash),
            Button(
                "pick_up",
                "Pull weapon free" if char.get("weapon_stuck") else "Pick up weapon",
                acts
                and not partner
                and not self._weapon(char)
                and bool(char.get("dropped_weapon"))
                and (char.get("weapon_away") or 0) <= self._left(fight, actor, char),
                no_act
                if up and not acts
                else why
                or (
                    f"The weapon lies {char['weapon_away']} m away: not enough movement left."
                    if char.get("dropped_weapon") and char.get("weapon_away")
                    else "No dropped weapon to pick up."
                ),
            ),
            *free,
            *gear.buttons(self, char, state, up and not partner, acts and not partner, why),
            Button(
                "wait",
                "Wait",
                up and not partner and not started and bool(later),
                why or no_wait,
                later,
            ),
            Button("hold", "End my turn" if started else "End turn", can, why),
            *(
                (self._rest_button(actor, "round", state, "" if acts else no_act),)
                if self.pack.rest
                else ()
            ),
            *self._death_buttons(actor, state),
        )
        buttons = tuple(replace(b, group=PANEL_GROUPS.get(b.id, "")) for b in buttons)
        return Panel(f"Round {fight['round']}", rows, buttons, tuple(fight.get("log", [])))

    def asks(self, action: Action, state: JSON) -> tuple[str, ...]:
        """Who gives up a turn to help, an initiative card in a swap, or WP to a spell or
        to send in an animal companion (D-410)."""
        params, asked = action.params, []
        if action.kind == "attack" and (
            sent := knacks.command_cost(self, state["entities"][action.actor], state)
        ):
            asked.append(sent[0])
        if state.get("fight"):  # out of a fight, helping costs nothing
            if action.kind not in ("break_free", "put_on", "take_off"):  # that help is free
                asked.append(params.get("helper"))
            if action.kind == "wait":
                asked.append(params.get("with"))
            if params.get("aim"):
                asked.append(params.get("target"))
        if params.get("direction") == "take":
            targets = params.get("targets")
            asked += [params.get("target"), *(targets if isinstance(targets, list) else ())]
        return tuple(pc for pc in asked if isinstance(pc, str))

    def turn_of(self, state: JSON) -> str | None:
        """The player character whose card is next this round, in a fight (D-044)."""
        fight = state.get("fight")
        return fights.next_pc(fight, state["entities"]) if fight and "cards" in fight else None

    def ability_rows(self, actor: str, state: JSON) -> tuple[AbilityRow, ...]:
        """The Abilities drawer for ``actor`` (D-093)."""
        char = state["entities"].get(actor)
        if char is None:
            return ()
        rows: list[AbilityRow] = []
        present = (state.get("scene") or {}).get("present", [])
        party = set(state.get("party") or [actor])
        for ability in abilities.held(self.pack.abilities, char):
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
                    "Say what you make, sharpen or tan with it."
                    if ability.effect == "craft"
                    else ""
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
                note = (
                    "Pick Stretch rest with it." if ability.wp else "Works on every stretch rest."
                )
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
                reason = self._ability_reason(actor, ability, state)
                fight = state.get("fight")
                if (
                    not reason
                    and fight
                    and (why := self.cannot_act(Action("ability", actor), state))
                ):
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
        rows += [AbilityRow(*row) for row in casting.rows(self, actor, state)]
        return tuple(rows)

    def roll_preview(
        self, actor: str, button: str, option: str | None, state: JSON
    ) -> RollPreview | None:
        """The skill roll a press makes, read from a trial run on throwaway dice, so it is
        the very roll that the press then makes (D-165)."""
        try:
            action = self.press(actor, button, option, state)
            details = self.resolve(action, state, Dice(0)).details
        except Exception:  # a press that can't resolve now shows no roll, never an error
            return None
        skill, target = details.get("skill"), details.get("chance", details.get("target"))
        if not isinstance(skill, str) or type(target) is not int:
            return None
        boons, banes = details.get("boons") or [], details.get("banes") or []
        counts = [
            word if n == 1 else f"{n} {word}s"
            for word, n in (("boon", len(boons)), ("bane", len(banes)))
            if n
        ]
        reasons = [f"Boon: {r}" for r in boons] + [f"Bane: {r}" for r in banes]
        return RollPreview((f"{skill} {target}", *counts), tuple(reasons))

    def press(self, actor: str, button: str, option: str | None, state: JSON) -> Action:
        if button.startswith("cast:"):
            return casting.press(self, actor, button, option, state)
        if button.startswith("ability:"):
            row = next(
                (r for r in self.ability_rows(actor, state) if r.use and r.use.id == button),
                None,
            )
            if row is None or row.use is None:
                raise IntentError(f"there is no button {button!r} now")
            if not row.use.enabled:
                raise IntentError(row.use.reason)
            if row.use.options and option not in dict(row.use.options):
                raise IntentError(f"pick one of {', '.join(dict(row.use.options))}")
            params = {"name": row.name, **({"target": option} if option else {})}
            return Action("ability", actor, params)
        chars = state["entities"]
        up = self._foes_up(state) if state.get("fight") else []
        foes = tuple(
            Foe(
                eid,
                chars[eid].get("danger"),
                chars[eid].get("creature"),
                chars[eid].get("foe_kind"),
            )
            for eid in up
        )
        if button.startswith("gear:"):  # Take in hand or Put away in the Items drawer (#582)
            kind, params = gear.press_move(self, actor, button, state)
            return Action(kind, actor, params, foes)
        panel = self.panel(actor, state)
        offered = {b.id: b for b in panel.buttons} if panel else {}
        pressed = offered.get(button)
        if pressed is None:
            raise IntentError(f"there is no button {button!r} now")
        if not pressed.enabled:
            raise IntentError(pressed.reason)
        if pressed.options and option not in dict(pressed.options):
            raise IntentError(f"pick one of {', '.join(dict(pressed.options))}")
        if button in ("hold", "pick_up", "escape", "release"):
            return Action(button, actor, foes=foes)
        if button == "end_session" and (end := experience.button(self, actor, state)):
            if not end.enabled:
                raise IntentError(end.reason)
            return Action("end_session", actor, {})
        if button.startswith("rest_"):
            unit, _, ability = button.removeprefix("rest_").partition("+")
            params = {"unit": unit, "condition": option}
            return Action(
                "rest", actor, params | ({"abilities": [ability]} if ability else {}), foes
            )
        if button in ("rally", "save_life"):
            return Action(button, actor, {"target": option}, foes)
        if button == "wait":
            return Action("wait", actor, {"with": option}, foes)
        if button in FREE_ACTIONS:
            return Action(button, actor, foes=foes)
        if button in (*gear.FREE, "pick_up_item", "take_off", "put_on"):
            kind, params = gear.press(self, actor, button, option, state)
            return Action(kind, actor, params, foes)
        ability = None
        also = None
        if button.startswith("attack_ability:"):  # Attack with an ability (D-093)
            ability = button.removeprefix("attack_ability:")
            bow = self._weapon(chars[actor])
            button = "shoot" if bow is not None and bow.range is not None else "attack"
            if option is not None and "|" in option:  # two foes at once
                option, also = option.split("|", 1)
            effect = getattr(self.pack.abilities.get(ability), "effect", None)
            if effect == "throw_melee":
                button = "attack"
        if button in ("attack", "shoot", "topple", "weak_spot", "disarm", "grapple"):
            target, kind, helper = option, None, None
            if option is not None and option.startswith("["):  # [target, damage type, helper]
                target, kind, helper = json.loads(option)
            params = {
                "target": target,
                "topple": button == "topple",
                "weak_spot": button == "weak_spot",
            }
            if kind is not None:
                params["damage_type"] = kind
            if helper is not None:
                params["helper"] = helper
            if button in ("disarm", "grapple"):
                params["maneuver"] = button
            if button == "shoot":
                params["ranged"] = True
            if ability is not None:
                params["abilities"] = [ability]
            if also is not None:
                params["also"] = also
            return Action("attack", actor, params, foes)
        params = {
            "dash": button.startswith("dash"),
            "toward": option if button.endswith("_in") else None,
        }
        return Action("move", actor, params, foes)

    def clock_units(self) -> tuple[ClockUnit, ...]:
        return CLOCK_UNITS

    def person_seed(self, dice: Dice, places: Sequence[JSON]) -> dict[str, str]:
        """A new person's kin (weighted, the place's own weights first) and age, rolled from
        the pack's ``[people]`` tables (D-068)."""
        people = self.pack.people
        if people is None:
            return {}
        local = local_kin(places)
        weights = {k: local.get(k, w) for k, w in people.kin.items()}
        weights = {k: w for k, w in weights.items() if w > 0} or dict(people.kin)
        (roll,) = dice.roll(1, sum(weights.values()), f"{BACKGROUND}person kin")
        totals = accumulate(weights.values())
        seed = {"kin": next(k for k, top in zip(weights, totals, strict=True) if roll <= top)}
        (age,) = dice.roll(1, len(people.ages), f"{BACKGROUND}person age")
        seed["age"] = people.ages[age - 1]
        return seed

    @staticmethod
    def _outside_fight(action: Action, state: JSON) -> None:
        if state.get("fight") or action.foes:
            raise IntentError("this action is only for time outside a fight")

    def _activity_time(self, action: Action, state: JSON, params: object) -> tuple[str, str]:
        self._outside_fight(action, state)
        if not isinstance(params, dict) or params.get("unit") not in ("stretch", "shift"):
            raise IntentError("choose a stretch or a shift of activity")
        return params["unit"], _reason(params, "reason")

    def _elapse(self, state: JSON, changes: _Changes, rounds: int, dice: Dice, actor: str) -> JSON:
        """Advance the clock and expire injuries at their deadlines, even away from the party;
        diseases and timed effects run on the same clock (issue #363)."""
        end = changes.clock + rounds
        changes.deltas.append(StateDelta("add", CLOCK_TARGET, "", rounds))
        healed: list[str] = []
        for eid, before in state["entities"].items():
            if not before.get("injuries"):
                continue
            char = changes[eid]
            injuries = []
            for injury in char["injuries"]:
                until = _injury_deadline(injury, changes.clock)
                if until is None:
                    injuries.append(injury)
                elif until > end:
                    days = (until - end + DAY - 1) // DAY
                    injuries.append({**injury, "days": days, "until": until})
                elif eid in state.get("scene", {}).get("present", []):
                    healed.append(f"{changes.name(eid)} recovers from {injury['text']}")
            if injuries != char["injuries"]:
                changes.set(eid, "injuries", injuries)
        day, shift = end // DAY + 1, (end // SHIFT) % len(SHIFT_NAMES)
        hazard_lines = needs.elapse(self, state, changes, end, dice, actor)
        hazard_lines += hazards.elapse(self, state, changes, end, dice)
        hazard_lines += perils.elapse(self, state, changes, rounds, dice)
        hazard_lines += monsters.elapse(self, state, changes, rounds, dice)
        hazard_lines += lights.elapse(self, state, changes, rounds, dice)
        hazard_lines += food.daily(self, state, changes, rounds, dice)  # milk (ch6-63)
        hazard_lines += trade.expire(state, changes, end)  # bodyguards (ch6-59)
        hazard_lines += casting.mornings(self, changes, changes.clock, end, dice)
        party = list(state.get("party") or [])
        hazard_lines += lasting.expire(self, changes, end, rounds, dice, party)
        hazard_lines += kit.expire(self, changes, end)  # armor oils (D-140)
        return {
            "time_of_day": f"Day {day}, {SHIFT_NAMES[shift]}",
            **({"injuries_healed": healed} if healed else {}),
            **({"hazard_lines": hazard_lines} if hazard_lines else {}),
        }

    def failure_cost(self, actor: str, state: JSON, dice: Dice) -> Resolution | None:
        """A failed roll that took no time costs a stretch (D-197): lights burn down and
        everything else on the clock moves with it."""
        if state.get("fight") or actor not in state["entities"]:
            return None
        changes = _Changes(state)
        details = self._elapse(state, changes, STRETCH, dice, actor)
        lines = ["The failed attempt cost a stretch of time.", *details.get("hazard_lines", [])]
        lines += details.get("injuries_healed", [])
        return Resolution(True, " ".join(lines), changes.deltas, details)

    def _hazard(self, action: Action, state: JSON, dice: Dice) -> Resolution:
        self._outside_fight(action, state)
        changes = _Changes(state)
        char, name = changes[action.actor], changes.name(action.actor)
        if char.get("dead"):
            raise IntentError(f"{name} is dead")
        source = action.params.get("source")
        if not isinstance(source, str) or source not in self.pack.hazards:
            raise IntentError("choose a source of harm from the rules pack")
        reason = _reason(action.params, "reason")
        damage = sum(dice.roll(*self.pack.hazards[source], label=f"{name} {source} damage"))
        harm: list[JSON] = []
        top = _top(char)
        self._hurt(changes, action.actor, damage, True, True, harm)
        return Resolution(
            True,
            f"{name} suffers {_size(damage, top)} because {reason}",
            changes.deltas,
            {"harm": harm, "slip": [["Damage", str(damage)]]},
        )

    def resolve_followup(
        self, action: Action, state: JSON, dice: Dice, earlier: Sequence[tuple[JSON, Resolution]]
    ) -> Resolution:
        """Party members declaring rests together start at the same game time."""
        if action.kind == "fear":
            return fear.resolve_action(self, action, state, dice, offer_push=False)
        if action.kind in GM_CALLS:
            return _gm_call(action.kind).resolve(self, action, state, dice)
        if (reaction := self.resolve_compelled(action, state, dice)) is not None:
            return reaction
        if action.kind == "rest" and action.params.get("unit") in ("stretch", "shift"):
            clock = state.get("clock", 0)
            for _, result in reversed(earlier):
                interval = result.details.get("rest_interval")
                if interval is not None and interval["end"] == clock:
                    start_state = next(
                        before
                        for before, prior in earlier
                        if before.get("clock", 0) == interval["start"]
                        and "rest_interval" in prior.details
                    )
                    return self._rest(
                        action, state, dice, interval=interval, start_state=start_state
                    )
        return self.resolve(action, state, dice)

    def _rest_ability_field(self) -> JSON:
        names = [
            n for n, a in self.pack.abilities.items() if a.effect in ("rest_heal", "camp") and a.wp
        ]
        if not names:
            return {}
        return {
            "abilities": {
                "type": "array",
                "items": {"enum": names},
                "description": "Abilities the player says they use on the rest, if any: "
                "healing ones on a stretch rest, camp ones on a shift rest in the wild.",
            }
        }

    def _rest_reason(
        self, actor: str, unit: object, state: JSON, *, start: int | None = None
    ) -> str:
        if unit not in ("round", "stretch", "shift") or self.pack.rest is None:
            return "This rules pack does not offer that rest."
        char = state["entities"][actor]
        if char.get("dead") or not _whole(char.get("hp"), 1) or not _whole(char.get("wp"), 0):
            return "The character cannot rest now."
        if (unit == "round") != bool(state.get("fight")):
            return "Round rests are for fights. Stretch and shift rests are outside fights."
        if unit != "round" and (foe := self._foe_nearby(state)):
            return f"No rest with {foe} close by."
        shift = (state.get("clock", 0) if start is None else start) // SHIFT
        if char.get("rested", {}).get(unit) == shift:
            return f"The character already took a {unit} rest this shift."
        return ""

    @staticmethod
    def _foe_nearby(state: JSON) -> str | None:
        """The name of a foe the start placed here who still fights: up, and neither
        surrendered nor a prisoner (#561, D-129)."""
        chars = state["entities"]
        for eid in (state.get("scene") or {}).get("present", []):
            char = chars.get(eid) or {}
            if START_FOE not in char or char.get("surrendered") or char.get("prisoner_of"):
                continue
            if not char.get("dead") and char.get("hp", 1) > 0:  # no HP yet before a fight
                return str(char.get("name") or eid)
        return None

    def _rest_button(self, actor: str, unit: str, state: JSON, why: str = "") -> Button:
        reason = why or self._rest_reason(actor, unit, state)
        conditions = state["entities"][actor].get("conditions", []) if unit == "stretch" else []
        return Button(
            f"rest_{unit}",
            f"{unit.capitalize()} rest",
            not reason,
            reason,
            tuple((c, c.capitalize()) for c in conditions),
            intent=unit != "round",
        )

    def _rest_ability_buttons(self, actor: str, state: JSON) -> list[Button]:
        """A stretch rest that also uses a paid ``rest_heal`` ability (D-093)."""
        char = state["entities"][actor]
        out = []
        for ability in abilities.held(self.pack.abilities, char):
            if ability.effect == "rest_heal" and ability.wp:
                plain = self._rest_button(actor, "stretch", state)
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

    def _rest(
        self,
        action: Action,
        state: JSON,
        dice: Dice,
        *,
        interval: JSON | None = None,
        start_state: JSON | None = None,
    ) -> Resolution:
        actor, params = action.actor, action.params
        unit = params.get("unit")
        changes = _Changes(state)
        start = interval["start"] if interval is not None else changes.clock
        participants = interval["participants"] if interval is not None else []
        if why := self._rest_reason(actor, unit, state, start=start):
            raise IntentError(why)
        rules = self.pack.rest
        assert rules is not None
        char, name = changes[actor], changes.name(actor)
        reason = ""
        if unit != "round":
            self._outside_fight(action, state)
            if type(params.get("interrupted")) is not bool:
                raise IntentError("the GM must say whether the rest is interrupted")
            reason = _reason(params, "reason")
            if unit == "shift":
                if type(params.get("safe")) is not bool:
                    raise IntentError("the GM must say whether the place is safe")
                safety = _reason(params, "safety_reason")
                if not params["safe"]:
                    return Resolution(False, f"{name} can't take a shift rest because {safety}")
                reason = f"{safety}. {reason}"
            if params["interrupted"]:
                return Resolution(False, f"{name}'s {unit} rest is interrupted. {reason}")
        details: JSON = {"slip": []}
        summary_note, slept = "", unit == "shift" and self.pack.sleep is None
        shared = dict(interval or {"start": start, "end": start, "participants": []})
        camper = self._camp_ability(actor, params, state) if unit == "shift" else None
        if unit == "shift" and params.get("where") == "wild" and "encounter" not in shared:
            # one encounter roll for the whole camp (D-119)
            met = journey.encounter(self, dice, details["slip"], "at the camp")
            shared["encounter"] = met is not None
            details["encounter"] = met is not None
            summary_note = f". {met}" if met else ""
        camp_rolls: list[int] = []
        if unit == "shift" and (
            why := camp.sleep(
                self,
                actor,
                start_state or state,
                params.get("where"),
                shared,
                dice,
                details["slip"],
                camper,
                camp_rolls,
            )
        ):  # no sleep: no shift rest, but the camp and the room are shared (issue #374)
            if actor in participants:
                raise IntentError("a character can only rest once in the interval")
            details["rest_interval"] = {**shared, "participants": [*participants, actor]}
            if camp_rolls:  # a failed camp roll is a setback (D-187)
                details["rolled"] = camp_rolls
            return Resolution(False, f"{name} gets no shift rest: {why}{summary_note}", [], details)
        if camper is not None and shared.pop("camp_ability", {}).get(actor) and camper.wp:
            changes.set(actor, "wp", char["wp"] - camper.wp)
            details.update(abilities=abilities.record([camper]), ability_user=name)
        conditions = char.get("conditions", [])
        condition = params.get("condition")
        if unit == "stretch":
            if condition is None:
                condition = next(iter(conditions), None)
            if condition is not None and condition not in conditions:
                raise IntentError("choose a condition the resting character has")
        if params.get("carer") is not None and unit != "stretch":
            raise IntentError("a carer can help with a stretch rest")
        if actor in participants or params.get("carer") in participants:
            raise IntentError("a character can only rest or care for someone once in the interval")
        if unit == "shift":
            recovery = (("hp", None), ("wp", None))
        elif unit == "stretch":
            recovery = (("hp", rules.stretch_hp), ("wp", rules.stretch_wp))
        else:
            recovery = (("wp", rules.round_wp),)
        bonus, extra = 0, {"hp": 0, "wp": 0}
        if unit == "stretch":
            extra, freed = self._rest_abilities(actor, params, state, changes, dice, details)
            if freed:
                taken = [] if condition is None else [condition]
                more = [c for c in conditions if c not in taken][:freed]
                condition = None if not taken + more else taken + more
        if params.get("carer") is not None:
            carer = self._present(state, params["carer"], "carer", (actor,))
            if char.get(trade.PAID_CARE) == carer:  # a paid healer's care succeeds (#326)
                roll = D20Roll(SIDES, (), 0, True)
                details["slip"].append([changes.name(carer), "paid healer: succeeds"])
                changes.set(actor, trade.PAID_CARE, None)
            else:
                roll = self._care_roll(start_state or state, carer, dice, details["slip"])
            details["acting"] = [carer]
            if roll.success:
                bonus = sum(
                    dice.roll(1, rules.care_hp, label=f"{name} extra HP from care", by=actor)
                )
            outcome = "succeeds" if roll.success else "fails"
            reason += f". {changes.name(carer)} tends {name} and {outcome}"
        gains = []
        blocked = (*hazards.no_healing(char), *needs.no_healing(char))
        recovery = tuple(r for r in recovery if r[0] not in blocked)
        if "conditions" in blocked:
            conditions, condition = [], None
        if blocked:
            details["slip"].append(["No healing", ", ".join(blocked)])
        for resource, sides in recovery:
            current, maximum = char[resource], char[f"max_{resource}"]
            rolled = (
                sum(dice.roll(1, sides, label=f"{name} rest {resource.upper()}", by=actor))
                if sides
                else maximum
            )
            current = changes[actor][resource]
            healed = min(
                maximum, current + rolled + extra[resource] + (bonus if resource == "hp" else 0)
            )
            if healed > current:
                changes.set(actor, resource, healed)
                gains.append(f"{healed - current} {resource.upper()}")
        if unit == "shift" and conditions:
            changes.set(actor, "conditions", [])
            gains.append("recovery from all conditions")
        elif unit == "stretch" and condition is not None:
            cleared = list(condition) if isinstance(condition, list) else [condition]
            left = [c for c in conditions if c not in cleared]
            if params.get("memento") is True and left and experience.memento(self, char):
                cleared.append(left.pop(0))  # once a session, a memento heals one more (D-099)
                changes.set(actor, "memento_used", experience.memento_used(char))
            changes.set(actor, "conditions", left)
            gains.append(f"recovery from {', '.join(cleared)}")
        gains += riding.rest(self, changes, actor, unit, rules.stretch_hp, dice)  # #413
        changes.set(actor, "rested", {**char.get("rested", {}), unit: start // SHIFT})
        if unit == "shift" and params.get("prepare") is not None:  # study as you rest (D-101)
            prepared = casting.check_prepare(self, char, params["prepare"])
            changes.set(actor, "prepared", prepared)
            gains.append(f"{', '.join(prepared) or 'no spells'} prepared")
        if unit == "shift" and self.pack.sleep is not None:
            if char.get("armor"):  # issue #365: no sleep in armor
                summary_note += f". {name} can't sleep in armor, so this rest is not sleep"
            else:
                needs.slept(changes, actor, start + SHIFT)
                slept = True
        if unit != "round":
            end = max(changes.clock, start + ACTIVITY_TIME[unit])
            if end > changes.clock:
                details.update(
                    self._elapse(state, changes, end - changes.clock, dice, action.actor)
                )
            details["rest_interval"] = {
                **shared,
                "start": start,
                "end": end,
                "participants": [*participants, actor, *details.get("acting", [])],
            }
        nightmare = next(
            (i for i in changes[actor].get("injuries") or [] if i.get("nightmares")), None
        )
        if slept and nightmare is not None and self.pack.fear:
            fright = fear.resolve_fear_attack(
                self,
                _applied(state, changes.deltas),
                dice,
                actor,
                reason=f"nightmares from {nightmare['text']}",
                player=actor,
            )  # a fear roll each shift slept (issue #407)
            changes.deltas.extend(fright.deltas)
            details["fear"] = fright.details.get("fear", [])
            details["slip"] += fright.details.get("slip", [])
            summary_note += f". {fright.summary}"
        summary = f"{name} completes a {unit} rest"
        if reason:
            summary += f". {reason}"
        summary += summary_note
        if gains:
            summary += f". {name} gains {', '.join(gains)}"
        return Resolution(True, summary, changes.deltas, details)

    def _camp_ability(self, actor: str, params: JSON, state: JSON) -> abilities.Ability | None:
        """The ``camp`` ability a shift rest uses (D-093): free ones always, paid ones named."""
        named = params.get("abilities") or []
        if not isinstance(named, list) or any(not isinstance(n, str) for n in named):
            raise IntentError("abilities must list ability names")
        char = state["entities"][actor]
        mine = {a.name for a in abilities.held(self.pack.abilities, char)}
        table = self.pack.abilities
        for n in named:
            if n not in mine and n in table and table[n].effect == "camp":
                raise IntentError(f"{entity_title(char) or actor} doesn't have {n}")
        if params.get("where") != "wild" or self.pack.camp is None:
            return None
        npc = actor not in (state.get("party") or [actor]) or char.get("companion") is True
        return abilities.camp_use(self.pack.abilities, char, named, npc)

    def _rest_abilities(
        self,
        actor: str,
        params: JSON,
        state: JSON,
        changes: _Changes,
        dice: Dice,
        details: JSON,
    ) -> tuple[dict[str, int], int]:
        """Extra HP, WP and conditions from ``rest_heal`` abilities on a stretch rest (D-093).
        Their WP is paid before the rest heals."""
        named = params.get("abilities") or []
        if not isinstance(named, list) or any(not isinstance(n, str) for n in named):
            raise IntentError("abilities must list ability names")
        char = state["entities"][actor]
        npc = actor not in (state.get("party") or [actor]) or char.get("companion") is True
        uses = abilities.rest_uses(self.pack.abilities, char, named, npc)
        extra, freed, name = {"hp": 0, "wp": 0}, 0, changes.name(actor)
        if cost := sum(a.wp for a in uses):
            changes.set(actor, "wp", char["wp"] - cost)
        for ability in uses:
            for pool, pair in (("hp", ability.dice), ("wp", ability.wp_dice)):
                if pair is not None:
                    got = sum(
                        dice.roll(*pair, label=f"{name} {ability.name} {pool.upper()}", by=actor)
                    )
                    extra[pool] += got
                    details["slip"].append([ability.name, f"+{got} {pool.upper()}"])
            freed += ability.amount
        if uses:
            details.update(abilities=abilities.record(uses), ability_user=name)
        return extra, freed

    def _care_roll(self, state: JSON, carer: str, dice: Dice, slip: list[list[str]]) -> D20Roll:
        rules = self.pack.rest or self.pack.death
        assert rules is not None
        char = state["entities"][carer]
        name = entity_title(char) or carer
        if char.get("dead") or not _whole(char.get("hp"), 1):
            raise IntentError(f"{name} cannot tend someone now")
        skill = rules.heal_skill
        attribute, chance = self._target(char, skill, name, npc=True)
        banes = self._condition_banes(char, attribute, skill)
        boons = treasure.item_boons(char, skill, records(state))
        roll = roll_under(chance, boons, banes, dice, f"{name} {skill} care", by=carer)
        slip.extend(["Bane", reason] for reason in banes)
        slip.append([name, f"{skill} {roll.kept} against {chance}"])
        return roll

    def _care_injury(self, action: Action, state: JSON, dice: Dice) -> Resolution:
        self._outside_fight(action, state)
        if self.pack.death is None and self.pack.rest is None:
            raise IntentError("this rules pack has no injury care")
        changes = _Changes(state)
        target = self._present(state, action.params.get("target"), "patient", (action.actor,))
        patient, name = changes[target], changes.name(target)
        if patient.get("dead") or not _whole(patient.get("hp"), 1):
            raise IntentError(f"{name} cannot receive injury care now")
        injury_text = action.params.get("injury")
        end = changes.clock + DAY
        injuries = patient.get("injuries", [])
        eligible = (
            (index, injury, until)
            for index, injury in enumerate(injuries)
            if (injury_text is None or injury_text == injury["text"])
            and (until := _injury_deadline(injury, changes.clock)) is not None
            and until > end
            and not injury.get("cared")
        )
        selected = next(eligible, None)
        if selected is None:
            raise IntentError(
                f"{name} has no matching injury that would benefit from a day of care"
            )
        index, injury, until = selected
        slip: list[list[str]] = []
        roll = self._care_roll(state, action.actor, dice, slip)
        if roll.success:
            shortened = {**injury, "until": end + (until - end + 1) // 2, "cared": True}
            changes.set(target, "injuries", [*injuries[:index], shortened, *injuries[index + 1 :]])
        details = self._elapse(state, changes, DAY, dice, action.actor)
        details.update(slip=slip, acting=[target])
        word = (
            "and shortens its recovery time"
            if roll.success
            else "without shortening its recovery time"
        )
        summary = (
            f"{changes.name(action.actor)} spends a day tending {name}'s {injury['text']} {word}"
        )
        return Resolution(roll.success, summary, changes.deltas, details)

    def item_hint(self, name: str) -> str | None:
        """The pack's usage line for an item (issue #229), matched without case."""
        return next((r.say for k, r in self.pack.items.items() if k.lower() == name.lower()), None)

    def gear_view(self, actor: str, state: JSON) -> GearView:
        return gear.view(self, actor, state)

    def bars(self, character: JSON) -> tuple[Bar, ...]:
        """Willpower under the HP bar (issue #282), named by the pack's attribute."""
        wp = character.get("wp")
        if not isinstance(wp, int):
            return ()
        top = character.get("max_wp")
        bars = [Bar("WP", wp, max(wp, top if isinstance(top, int) else wp))]
        room = carry.capacity(self.pack, character)
        if room is not None:  # issue #323: over capacity shows as more than the maximum
            bars.append(Bar("Load", carry.load(self.pack, character), room))
        return tuple(bars)

    def health(self, character: JSON) -> tuple[int, int] | None:
        hp = character.get("hp")
        if hp is None and (sheet := self.pack.foes.get(character.get(START_FOE) or "")):
            return sheet.hp, sheet.hp  # a start's foe, before its first fight copies it (#565)
        if not isinstance(hp, int):
            return None
        max_hp = character.get("max_hp")
        return hp, max(hp, max_hp if isinstance(max_hp, int) else hp)

    def validate_delta(self, delta: StateDelta, state: JSON) -> bool:
        pack, path, value = self.pack, delta.path, delta.value
        if delta.target == FIGHT_TARGET:
            # The whole fight is checked here; its parts arrive as paths and are not.
            return path != "" or (
                delta.op == "set" and (delta.value is None or isinstance(delta.value, dict))
            )
        head = path.split(".")[0]
        if delta.op == "create" and (head in CODE_ONLY or head in pack.attributes):
            return False  # only code writes these; a model can only create what is missing
        if path in ("hp", "wp"):
            return _whole(value, 0)
        if path in ("max_hp", "max_wp", "attack", "damage"):
            return _whole(value, 1)
        if path in ("weapon", "dropped_weapon") and value is not None and value == pack.unarmed:
            return False  # bare hands are not a weapon to hold or drop
        if path in ("weapon", "armor", "helmet"):
            table = {"weapon": pack.weapons, "armor": pack.armor, "helmet": pack.helmets}[path]
            return value is None or (isinstance(value, str) and value in table)
        if path == "dropped_weapon":
            return value is None or value in pack.weapons
        if path == "shield":
            return value is None or (
                isinstance(value, str)
                and value != pack.unarmed
                and value in pack.weapons
                and pack.weapons[value].grip == 1
                and not pack.weapons[value].no_parry
            )
        if path == "broken_weapons":
            return isinstance(value, list) and all(
                isinstance(item, str) and item in pack.weapons for item in value
            )
        if path in ("crafting_tools", "artisan"):
            return isinstance(value, bool)
        if path in ("damage_bonus", "movement"):
            return _whole(value, 0)
        if path == "weapon_away":
            return value is None or _whole(value, 1)
        if path in (
            "weapon_damaged",
            "weapon_stuck",
            "dead",
            "rallied",
            "bandages",
            "surrendered",
            "never_breaks",
        ):
            return isinstance(value, bool)
        if path == "persuadable":
            return value in (True, False, "bane")
        if path in monsters.FIELDS:
            return monsters.valid(path, value)
        if path == "death":
            return value is None or (
                isinstance(value, dict)
                and _whole(value.get("ok"), 0)
                and _whole(value.get("fail"), 0)
            )
        if path == "injuries":
            return isinstance(value, list) and all(isinstance(i, dict) for i in value)
        if path == "rested":
            return isinstance(value, dict) and all(
                unit in ("round", "stretch", "shift") and _whole(shift, 0)
                for unit, shift in value.items()
            )
        if path == "danger":
            return value in DANGER_WORDS
        if path == "foe_kind":
            return value in pack.foes
        if path == "coins":  # kept by code (issue #323)
            return isinstance(value, dict) and all(
                k in pack.money and _whole(n, 1) for k, n in value.items()
            )
        if path == gear.AT_HAND:
            return (
                isinstance(value, list)
                and len(value) < pack.at_hand
                and all(w in pack.weapons for w in value)
            )
        if path == carry.CARRYING:
            return value is None or (isinstance(value, str) and value in state["entities"])
        if path == IN_USE:  # special finds in a slot, kept by code (D-136)
            return isinstance(value, dict) and all(
                k in (*SLOTS, DROPPED) and isinstance(r, dict) and r.get("find")
                for k, r in value.items()
            )
        if path == "items":  # kept by code (issue #271)
            return isinstance(value, dict) and all(
                isinstance(k, str) and _whole(n, 1) for k, n in value.items()
            )
        if path in ("nature", "abilities", "resist", "immune"):
            return isinstance(value, list) and all(isinstance(v, str) and v for v in value)
        if path in ("natural_armor", "ferocity", "last_attack"):
            return _whole(value, 0)
        if path == "creature":
            return value in CREATURE_WORDS
        if path in pack.attributes:
            return _whole(value, 1) and value <= pack.max_attribute
        if path == "skills":
            return isinstance(value, dict) and all(
                skill in pack.skills and _whole(chance, 1) and chance <= pack.max_attribute
                for skill, chance in value.items()
            )
        if path.startswith("skills."):
            skill = path.removeprefix("skills.")
            if skill not in pack.skills or not _whole(value, 1):
                return False
            if delta.op == "add":
                skills = state.get("entities", {}).get(delta.target, {}).get("skills", {})
                current = skills.get(skill, 0) if isinstance(skills, dict) else None
                if type(current) is not int:
                    return False
                value += current
            return 1 <= value <= pack.max_attribute
        if path == "conditions":
            if delta.op in ("add", "remove"):
                return value in pack.conditions
            return (
                isinstance(value, list)
                and all(isinstance(c, str) and c in pack.conditions for c in value)
                and len(set(value)) == len(value)
            )
        return True

    @staticmethod
    def _death_lines(details: JSON) -> list[str]:
        """The facts of 0 HP for the narrator: fixed words, no numbers (D-035)."""
        lines: list[str] = []
        what = {
            "falls": "drops to 0 HP and starts making death rolls",
            "fails a death roll": "takes more damage at 0 HP, which counts as a failed death roll",
            "dies": "is dead",
            "dies instantly": "is killed outright and is dead",
            "is knocked out": "is knocked out, not dead",
        }
        lines += [f"{h['name']} {what[h['what']]}." for h in details.get("harm", [])]
        if (tend := details.get("tend")) is not None:
            if tend["rally"]:
                kept = " They can act again but keep making death rolls." if tend["ok"] else ""
                lines.append(
                    f"{tend['name']} tries to rally {tend['target']}: "
                    f"{'success' if tend['ok'] else 'failure'}.{kept}"
                )
            else:
                lines.append(
                    f"{tend['name']} tries to save {tend['target']}'s life: "
                    + ("success, they are no longer at 0 HP." if tend["ok"] else "failure.")
                )
        if (saved := details.get("saved")) is not None:
            lines += _comeback(saved)
        for row in details.get("deaths", []):
            twice = " and it counts twice" if row["twice"] else ""
            result = "a success" if row["success"] else "a failure"
            lines.append(
                f"{row['name']} makes a death roll: {result}{twice} "
                f"({row['ok']} successes, {row['fail']} failures so far)."
            )
            if row.get("outcome") == "dead":
                lines.append(f"{row['name']} is dead.")
            elif row.get("outcome") == "recovered":
                lines += _comeback(row)
        return lines

    def roll_cards(self, resolution: Resolution) -> list[RollCard]:
        return roll_cards(resolution)

    def fight_board(self, state: JSON) -> tuple[JSON, dict[str, tuple[int, int]]] | None:
        """The board of the fight in progress and where everyone in it stands (D-120)."""
        fight = state.get("fight")
        if fights.board_of(fight) is None:
            return None
        board = {k: v for k, v in fight["board"].items() if k != "at"}
        board["party"] = list(fight.get("pcs", []))
        due = self.turn_of(state)
        if due is not None and self.pack.movement:  # what the page shades as reachable
            board["left"] = {due: self._left(fight, due, state["entities"][due])}
        return board, fights.standing(fight)

    def narration_brief(self, resolution: Resolution) -> str:
        details = resolution.details
        summary = resolution.summary
        if (
            (strike := details.get("attack")) is not None
            and "foe_max" in details
            and not details.get("defended")
        ):
            # The size of the blow in words; the numbers stay on the slip (D-035).
            hit = f"hits {strike['target']}: {_size(strike['damage'], details['foe_max'])}"
            summary = f"{strike['name']} {hit if strike['hit'] else 'misses ' + strike['target']}"
            if strike["hit"] and not strike["damage"]:
                summary = f"{strike['name']} hits {strike['target']} but the armor stops the blow"
        lines = [summary + "."] if summary else []
        lines += casting.brief_lines(details)
        lines += [
            f"{h['name']}'s {h['injury']} hurts with the effort: {h['damage']} damage."
            for h in details.get("injury_hurt", [])
        ]
        lines += [
            f"{line}: concentration broken." for line in details.get("concentration_lost", [])
        ]
        if details.get("abilities"):
            who = details.get("ability_user") or "The character"
            if details.get("gm_tells"):
                lines.append(
                    f"{who}'s ability works: as game master, give what it promises from what "
                    "the game knows, honestly and helpfully"
                    + (f". They ask: {details['question']}." if details.get("question") else ".")
                )
            elif details.get("own_ability") and details.get("roll") is not None:
                lines.append(f"The roll failed: {who} learns nothing from the ability.")
            lines.extend(abilities.brief_lines(who, details["abilities"]))
        if details.get("fear_turn"):
            lines.append("The acting character spends this turn on the fear reaction above.")
        lines.extend(f"{reaction}." for reaction in details.get("fear_reactions", []))
        if (push := details.get("pushed")) and details.get("first_try"):
            cost = (
                f"becoming {push['condition']}"
                if "condition" in push
                else f"spending {push['cost']} {push['resource'].upper()}"
            )
            lines.insert(
                0,
                f"The first try failed ({details['first_try']}). The player pushed, "
                f"{cost}, and tried again.",
            )
        if push and "condition" in push:  # the player gave no reason: the story does (D-170)
            lines.append(f"Show in the story how pushing on leaves them {push['condition']}.")
        natural = details.get("natural")
        if natural == NATURAL_SUCCESS:
            lines.append("A natural 1: a special success, better than a plain one.")
        elif natural == NATURAL_FAILURE:
            lines.append("A natural 20: a special failure, worse than a plain one.")
        if details.get("ranged") is not None and "attack" in details:
            lines.append(f"It is a shot or throw from {details['ranged']} m away.")
        if details.get("mishap"):
            lines.append(f"A natural 20 on the attack, a mishap: {details['mishap']}.")
            name = (details.get("attack") or {}).get("name", "")
            lines.extend(f"{line}." for line in _mishap_lines(details, name)[1:])
        if details.get("weak_spot") and (details.get("attack") or {}).get("hit"):
            lines.append("The blow found a weak spot in the foe's armor.")
        if details.get("crit"):
            lines.append("A critical hit.")
        if details.get("crit_pick") == "crit_damage":
            lines.append("A critical hit: the blow lands with double force.")
        elif details.get("crit_pick") == "crit_armor":
            lines.append("A critical hit: the blow goes through the armor.")
        if (second := details.get("ability_attack")) is not None:
            word = f"hit, {_size(second['damage'], second['foe_max'])}" if second["hit"] else "miss"
            lines.append(
                f"With {second['why']}, {second['name']} also attacks {second['target']}: {word}."
            )
        if (free_hit := details.get("free_attack")) is not None:
            word = (
                f"hit, {_size(free_hit['damage'], free_hit['foe_max'])}"
                if free_hit["hit"]
                else "miss"
            )
            lines.append(
                f"{free_hit['name']} gets a free extra attack on {free_hit['target']}: {word}."
            )
            if free_hit.get("mishap"):
                lines.append(f"A natural 20 on the free attack, a mishap: {free_hit['mishap']}.")
        if details.get("shoved"):
            way = SHOVE_WORDS[details.get("shove", "farther")]
            lines.append(f"{details['shoved']} is shoved {way}.")
        top = details.get("pc_max", 1)
        for row in details.get("free", []):
            outcome = f"hit, {_size(row['damage'], top)}" if row["hit"] else "miss"
            lines.append(f"{row['name']} gets a free attack as they break away: {outcome}.")
            lines.extend(f"{effect.rstrip('.')}." for effect in row.get("effects", []))
        lines += self._death_lines(details)
        traps = [t for t in details.get("traps", []) if isinstance(t, dict)]
        trap_lines = [f"{t['line']}." for t in traps]  # a treasure's trap (issue #622)
        if time := details.get("time_of_day"):
            lines.append(f"Game time is now {time}.")
        lines.extend(f"{healed}." for healed in details.get("injuries_healed", []))
        lines.extend(f"{line}." for line in details.get("hazard_lines", []))
        lines.extend(f"{line}." for line in experience.brief(details))
        if "fight" not in details:
            return _tidy([*lines, *trap_lines])
        rows = details.get("attacks", [])
        for attack, row in zip(resolution.foe_attacks, rows, strict=False):
            size = _size(attack.damage, row.get("target_max", top))
            outcome = f"hit, {size}" if attack.hit else "miss"
            if row.get("defended"):
                outcome = f"{row['defence']} succeeds, no harm"
                if row.get("broken"):
                    outcome += f", and the {row['broken']} breaks"
                if row.get("step"):
                    way = "farther" if row["step"] > 0 else "closer"
                    outcome += f", and they end up {abs(row['step'])} m {way} away"
                if row.get("counter") is not None:
                    outcome += (
                        f", and the parry counterattacks: {_size(row['counter'], row['foe_max'])}"
                    )
            elif row.get("defence") and attack.hit:
                outcome = f"{row['defence']} fails, hit, {size}"
            move = f" ({row['move']})" if row.get("move") else ""
            if row.get("shot") is not None:
                move = f" (a shot or throw from {row['shot']} m)"
            lines.append(f"{attack.attacker} attacks {attack.target}{move}: {outcome}.")
            if row.get("abilities"):
                lines.append(f"{attack.attacker} uses {', '.join(row['abilities'])}.")
            lines.extend(f"{effect}." for effect in row.get("effects", []))
            lines.extend(f"{line}." for line in _mishap_lines(row, attack.attacker))
        for name in details.get("stood", []):
            lines.append(f"{name} gets back on its feet.")
        moves = details.get("moves", [])
        for move in [m for i, m in enumerate(moves) if m not in moves[:i]]:  # once (#622)
            name, meters = move["name"], move["meters"]
            lines.append(
                f"{name} closes in, {meters} m away now."
                if meters
                else f"{name} closes in and reaches melee."
            )
        if details.get("distances"):
            apart = ", ".join(f"{d['name']} {d['meters']} m" for d in details["distances"])
            lines.append(f"Distance from the party: {apart}.")
        for line in details.get("mounts", []):
            lines.append(f"{line[0].upper()}{line[1:]}.")
        if details.get("groping"):
            who = ", ".join(details["groping"])
            lines.append(f"In the dark, {who} can't find anyone to strike this round.")
        for row in details.get("ambush", []):
            how = "notices the ambush in time" if row["success"] else "is caught off guard"
            lines.append(f"{row['name']} {how} ({row['roll']} against {row['chance']}).")
        for sneak in details.get("sneaking", []):
            how = "sneaks up unnoticed" if sneak["success"] else "is noticed while sneaking up"
            lines.append(f"{sneak['name']} {how} ({sneak['roll']} against {sneak['chance']}).")
        if details.get("surprise"):
            who = ", ".join(details["surprise"])
            lines.append(
                f"Surprise attack by {who}: the fight begins with the enemy caught off guard."
            )
        if "round" in details:
            lines.append(
                f"Fight, round {details['round']}. Order of action: {', '.join(details['order'])}."
            )
        if details.get("goes_on"):
            lines.append(
                f"{details['goes_on']}'s turn goes on: nobody else acts yet, so tell no one "
                "else's actions."
            )
        if details.get("outcome") == "won":
            lines.append("The fight is over: every foe is down, gone or has given up.")
        elif details.get("outcome") == "ended":
            lines.append("The fight has ended: nobody is fighting now.")
        elif details.get("outcome") == "lost":
            lines.append("The fight is over: nobody on the player's side can fight.")
        for quit in details.get("gave_up", []):
            word = "flees" if quit["how"] == "flee" else "surrenders"
            why = f" ({quit['reason'].rstrip('.')})" if quit.get("reason") else ""
            lines.append(f"{quit['name']} {word}{why}.")
        for fate in details.get("fates", []):
            word = "survives, badly hurt" if fate["fate"] == "lives" else "dies of their wounds"
            why = f" ({fate['reason'].rstrip('.')})" if fate.get("reason") else ""
            lines.append(f"{fate['name']} {word}{why}.")
        if spoils := details.get("spoils"):
            why = f" ({spoils['reason'].rstrip('.')})" if spoils.get("reason") else ""
            lines.append(f"The foes decide what to do with the beaten party{why}.")
            lines.extend(f"{line}." for line in spoils["lines"])
        lines.extend(f"{line}." for line in details.get("brawl_turned", []))
        lines += trap_lines  # it sprang after the exchange, before the status
        if details["fight"]:
            after = {t["id"]: t["state"] for t in traps if "id" in t and "state" in t}
            states = "; ".join(
                f"{f['name']} is {after.get(f.get('id'), f['state'])}" for f in details["fight"]
            )
            lines.append(f"Now: {states}.")
        lines.append(FIGHT_RULES)
        return _tidy(lines)


def _tidy(lines: list[str]) -> str:
    """The brief's lines as one text, each ending in one period (issue #622)."""
    out = []
    for line in lines:
        while line.endswith(".."):
            line = line[:-1]
        out.append(line)
    return " ".join(out)


def _applied(state: JSON, deltas: list[StateDelta]) -> JSON:
    """``state`` with an attack's sheet and fight changes, for a second attack (D-093)."""
    entities = dict(state["entities"])
    out = {**state}
    for delta in deltas:
        if delta.target == FIGHT_TARGET and delta.op == "set":
            out["fight"] = delta.value
        elif delta.target == CAMPAIGN_TARGET and delta.op == "set" and not delta.path:
            out["campaign"] = delta.value  # special finds' WP, spent before a charge (D-137)
        elif delta.op == "set" and delta.target in entities and "." not in delta.path:
            entities[delta.target] = {**entities[delta.target], delta.path: delta.value}
    return {**out, "entities": entities}


def _mishap_lines(details: JSON, name: str) -> list[str]:
    """What a mishap did, in fixed words with no numbers (issue #177)."""
    if not details.get("mishap"):
        return []
    lines = [f"{name} rolls a natural 20, a mishap: {details['mishap']}"]
    if details.get("tossed"):
        lines.append(f"The weapon lands {details['tossed']} m away")
    if blow := details.get("mishap_blow"):
        outcome = f"hit, {_size(blow['damage'], blow['max'])}" if blow["hit"] else "miss"
        lines.append(
            f"{blow['name']} gets a free attack that can't be parried or dodged: {outcome}"
        )
    if friend := details.get("friend_hit"):
        size = _size(friend["damage"], friend["max"])
        lines.append(f"The stray shot hits {friend['name']}: {size}")
    if own := details.get("self_hit"):
        lines.append(f"{own['name']} hits themselves: {_size(own['damage'], own['max'])}")
    return lines


def _felled(details: JSON) -> bool:
    """Whether an attack's damage took the foe to 0 HP."""
    damage, hp = details["attack"].get("damage"), details.get("hp_before")
    return isinstance(damage, int) and isinstance(hp, int) and damage >= hp


def _brawl_after(resolution: Resolution, state: JSON) -> bool:
    """Whether the fight is a brawl once the attack's own fight change applies (#226)."""
    fight = state.get("fight") or {}
    for delta in resolution.deltas:
        if delta.target == FIGHT_TARGET and delta.path == "" and isinstance(delta.value, dict):
            fight = delta.value
    return bool(fight.get("brawl"))


def with_rules_pack(folder: Path) -> D20:
    """The ruleset with the rules pack in ``folder`` (see :mod:`aigm.registry`)."""
    return D20(load_rules_pack(folder))
