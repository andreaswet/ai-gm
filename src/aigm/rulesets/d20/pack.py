"""Rules data packs for the d20 ruleset (D-024).

A pack is a folder with a ``rules.toml``: the six attribute IDs, which ones give
HP and WP, the skill list with each skill's attribute, the base-chance table,
the six conditions with their attributes, the chance an NPC has in a skill its
stats don't list, the starting character, and an optional ``[combat]`` table: meters
moved in a turn, the skill rolled to leave melee, the attribute for weapon requirements,
the damage bonus dice, the extra die against a prone target and the mishap table, plus
``[weapons]`` and ``[armor]`` (D-035), and an optional ``[death]`` table: how many death
rolls end it either way, the die of HP a character gets back, the skills for rallying and
saving a life, and the table of severe injuries. ``combat.unarmed`` names the weapon entry
used by a character with nothing in hand, and an optional ``[npc]`` table gives the numbers
for non-player characters (issue #201). Optional ``[foes.<kind>]`` tables are foe sheets
(D-054): what a new foe of that kind starts with; a monster's sheet has a D6 ``attacks``
table, natural armor, resistances and immunities (issue #211). An optional ``[people]``
table holds kin weights and ages a new person is rolled on (D-068). Pack content stays off
GitHub, except the made-up sample pack used by tests.
"""

from __future__ import annotations

import math
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from aigm.ruleset import RulesPackError
from aigm.rulesets.d20 import kit, treasure
from aigm.rulesets.d20.abilities import Ability
from aigm.rulesets.d20.abilities import parse as parse_abilities
from aigm.rulesets.d20.camp import Camp
from aigm.rulesets.d20.camp import read as read_camp
from aigm.rulesets.d20.crafts import Thing, read_objects
from aigm.rulesets.d20.crafts import check as check_crafts
from aigm.rulesets.d20.creation import Creation, parse_creation
from aigm.rulesets.d20.equipment import (
    MASTERCRAFTED,
    GearRules,
    made_armor,
    made_weapons,
    mastercrafted,
    read_gear,
    read_materials,
    read_properties,
)
from aigm.rulesets.d20.experience import Experience
from aigm.rulesets.d20.experience import read as read_experience
from aigm.rulesets.d20.fear import FearRow, read_table
from aigm.rulesets.d20.food import Food
from aigm.rulesets.d20.food import read as read_food
from aigm.rulesets.d20.hazards import DiseaseRules, PoisonRules, read_disease, read_poison
from aigm.rulesets.d20.journey import Journey, Mount, read_mounts
from aigm.rulesets.d20.journey import read as read_journey
from aigm.rulesets.d20.kit import Fitting, Oil, Shot
from aigm.rulesets.d20.magic import Magic, MagicMishap, Spell
from aigm.rulesets.d20.magic import parse as parse_magic
from aigm.rulesets.d20.magic import parse_mishap as parse_curse
from aigm.rulesets.d20.needs import Cold, Hunger, Sleep
from aigm.rulesets.d20.needs import read as read_needs
from aigm.rulesets.d20.perils import Falling, Water, read_falling, read_water
from aigm.rulesets.d20.riding import Riding, read_riding

ATTRIBUTE_COUNT = 6
SIDES = 20


@dataclass(frozen=True)
class Weapon:
    skill: str
    """The skill rolled to attack with it."""
    damage: tuple[int, int]
    """Damage dice as (count, sides)."""
    types: tuple[str, ...] = ()
    """Damage types the attacker can choose from."""
    requires: int = 0
    """The least value of the pack's strength attribute that wields it without a bane;
    under half of it, the weapon can't be used."""
    piercing: bool = False
    """A piercing weapon may ignore armor on a critical hit, or find a weak spot."""
    toppling: bool = False
    """A toppling weapon gives a boon when the wielder tries to topple a foe."""
    grip: int = 1
    reach: int | None = None
    durability: int | None = None
    subtle: bool = False
    long: bool = False
    no_parry: bool = False
    no_damage_bonus: bool = False
    metal: bool = False
    mounted: bool = False
    """A lance: used only from a combat-trained mount (issue #413)."""
    brawl: bool = False
    """Bare hands or something to hand: a fight begun with it is a brawl (issue #226)."""
    range: int | None = None
    """Meters a shot reaches with no bane (up to double with one): a ranged weapon that
    can't strike in melee (issue #338)."""
    thrown: int | None = None
    """A melee weapon that can also be thrown: its range is this many times the pack's
    strength attribute (issue #338)."""
    ammo: str | None = None
    """An item the character must carry to shoot, such as a quiver (issue #338)."""
    improvised: bool = False
    """Found in the scene rather than carried: the GM says one is there and a character
    grabs it (issue #372)."""
    # Weapon features from the expanded weapon rules (D-140, issue #596).
    small: bool = False
    """Two of the same small weapon share one place at hand."""
    shield: bool = False
    """A shield: taken in hand, it goes in the shield hand beside a one-handed weapon."""
    penetrating: tuple[str, ...] | None = None
    """Halves the target's armor, with a bane on damage: on every hit (``()``) or only with
    the damage types listed; ``None`` for a weapon that doesn't."""
    wounding: bool = False
    """Armor counts double against it; a hit that harms makes the target bleed."""
    heavy: str | None = None
    """An attribute the target rolls on a hit or falls prone; the wielder draws initiative
    with a bane."""
    articulated: bool = False
    """A parry against it has a bane."""
    entangling: bool = False
    """A hit holds the target (not a monster) until they break free with an evade roll."""
    inferior: bool = False
    """Sells for a tenth of its price."""
    reload: bool = False
    """After each shot, the next action reloads it."""
    harmless: bool = False
    """Its hit deals no damage (a net, a blowpipe): only its other effects count."""
    unarmed: bool = False
    """Counts as an unarmed strike, such as knuckledusters."""
    bonus_from: tuple[str, ...] = ()
    """Attributes whose damage bonus it adds, instead of its skill's (both when two)."""
    parry_dragon: int = 1
    """The highest roll that counts as a dragon when parrying with it."""
    no_shot_parry: bool = False
    """Can't parry a shot or a throw."""
    damage_boon: int = 0
    """A boon (1) or bane (-1) on its damage roll."""
    armor_plus: int = 0
    """Armor counts this much more against it (only when the target wears some)."""
    armor_times: int = 1
    """Armor counts this many times against it."""


@dataclass(frozen=True)
class Armor:
    value: int
    """Damage it takes off every hit."""
    bonus: dict[str, int] = field(default_factory=dict)
    """Extra armor against some damage types, by type."""
    bane: tuple[str, ...] = ()
    """Skills that get a bane when this piece is worn."""
    metal: bool = False
    slow: bool = False
    """A bane on initiative: draw two cards and keep the worse (D-140)."""
    unarmed_die: int = 0
    """Sides of an extra die on the wearer's unarmed hits (D-140)."""
    boon: str | None = None
    """An attribute: once a session, a boon on a skill of it while worn (D-140)."""
    visor: str | None = None
    """A helmet with a visor: the helmet it counts as while the visor is lowered (D-140)."""


@dataclass(frozen=True)
class Mishap:
    text: str
    effect: str = "none"
    """``none``; ``damaged`` (the weapon gives a bane until mended); ``dropped`` (the weapon
    leaves the character's hand; its name is kept as ``dropped_weapon``); ``stuck`` (as
    dropped, but picking it up takes a roll of the strength attribute); ``tossed`` (as
    dropped, D3+3 m away: picking it up uses that much movement); ``free_attack`` (the foe
    gets a free attack that can't be parried or dodged); ``self_hit`` (the attacker takes
    the weapon's damage, without the damage bonus). Issue #177."""


MISHAP_EFFECTS = (
    "none",
    "damaged",
    "dropped",
    "stuck",
    "tossed",
    "free_attack",
    "self_hit",
    "out_of_ammo",
    "broken",
    "friend",
)
"""``out_of_ammo`` (the weapon's ammo item is used up; a weapon with no ammo draws again),
``broken`` (the weapon breaks) and ``friend`` (a random friend in the fight takes the
weapon's damage with the bonus) are for the ranged table (issue #338)."""
WEAPON_MISHAPS = ("damaged", "dropped", "stuck", "tossed", "broken", "out_of_ammo")
RANGED_BANE = "ranged"
"""A word an armor or helmet ``bane`` list may hold: a bane on every ranged attack."""
"""Mishaps that need a weapon in hand: bare hands draw only the others."""


@dataclass(frozen=True)
class Injury:
    """A row of the severe-injury table, rolled on a d20 (the first row whose ``up_to`` fits)."""

    up_to: int
    text: str
    days: tuple[int, int] | None = None
    """Dice of healing time as (count, sides), or ``None`` for a lasting injury."""
    bane: tuple[str, ...] = ()
    """Attributes whose rolls (and their skills') get a bane until the injury heals, or
    single skills that do (#454)."""
    loss: dict[str, int] = field(default_factory=dict)
    """Permanent reductions to attributes, maximum resources or skill levels (#454)."""
    play: str | None = None
    """An effect the narrator needs to carry into later scenes."""
    hurt: tuple[int, int] | None = None
    """Dice of damage every roll of a ``bane`` attribute (or its skills) also deals (#407)."""
    movement: str | int | None = None
    """``"half"`` or meters lost from movement while the injury lasts (issue #407)."""
    one_hand: bool = False
    """No two-handed weapon and no second weapon while it lasts (issue #407)."""
    nightmares: bool = False
    """A fear roll each shift the character sleeps (issue #407)."""
    weakness: bool = False
    """A lasting change: a player character gets a new weakness (issue #407)."""


@dataclass(frozen=True)
class Death:
    rolls: int
    """Successes or failures at which death rolls end the same way."""
    recover: int
    """Sides of the die of HP a character gets back."""
    rally_skill: str
    heal_skill: str
    injuries: tuple[Injury, ...]
    bandage: str | None = None
    """The item a life-saving attempt uses up; without one it has a bane (issue #327)."""


@dataclass(frozen=True)
class Rest:
    round_wp: int
    stretch_hp: int
    stretch_wp: int
    care_hp: int
    heal_skill: str
    push_wp: int
    push_hp: int


@dataclass(frozen=True)
class NpcRules:
    """Numbers for non-player characters whose sheets leave things out (issue #201)."""

    attribute: int
    """An attribute the sheet doesn't list and no other rule gives."""
    from_bonus: tuple[tuple[int, int], ...] = ()
    """(sides of the damage bonus die or 0 for none, attribute value) rows: the value of a
    damage-bonus attribute the sheet doesn't list, read from its ``damage_bonus``."""
    monster_evade: int | None = None
    """The fixed chance a monster rolls under to keep its feet against a topple."""
    persuasion: str | None = None
    """The skill that can't sway a monster unless its sheet says it can be persuaded."""


FOE_CREATURES = ("humanoid", "animal", "monster")
SUNLIGHT = ("bane", "stone")
"""What direct sunlight does to a foe sheet that names it (D-109)."""
"""Creature words a foe sheet may set; a monster's sheet has an attack table (D-054)."""
MONSTER_EFFECTS = (
    "none",
    "knock_down",
    "push",
    "condition",
    "fear",
    "poison",
    "disease",
    "held",
    "carry",
    "possess",
    "frozen",
    "blind",
    "curse",
    "rally",
)
"""What a row of a monster's attack table does besides its damage (D-107, D-111, D-113);
``rally`` gives its side's attacks a boon until its next turn (D-208)."""
ANY_CONDITION = "any"
"""A row's ``condition`` that lets the victim take one they don't have yet (D-107)."""
MONSTER_ROWS = 6


@dataclass(frozen=True)
class MonsterAttack:
    """One row of a monster's D6 attack table. It hits without a roll (D-054)."""

    text: str
    damage: tuple[int, int] | None = None
    """Damage dice as (count, sides), or ``None`` for no damage."""
    type: str | None = None
    effect: str = "none"
    condition: str | None = None
    """The condition an ``effect = "condition"`` row gives."""
    push: int = 0
    """Meters an ``effect = "push"`` row throws the target back."""
    parry: bool = False
    """Whether the row can be parried; a monster attack usually can't."""
    ignore_armor: bool = False
    area: bool = False
    """Whether the row can catch several characters; the AI as GM names who (D-062)."""
    poison: str | None = None
    """The pack poison an ``effect = "poison"`` row gives (issue #363)."""
    disease: str | None = None
    """The pack disease an ``effect = "disease"`` row gives (D-107)."""
    target: str | None = None
    """Who code aims the row at, instead of the GM: an attribute (the highest wins) or
    ``metal`` (who wears the most metal) (D-107)."""
    targets: int = 1
    """How many characters the row can hit; the GM names those after the first (D-107)."""
    strikes: tuple[int, int] | None = None
    """Dice for how many times the row strikes; each strike is defended on its own."""
    shield_only: bool = False
    """The row can be parried, but only with a shield."""
    dodge: bool = True
    thrown: tuple[int, int] | None = None
    """Dice for meters the victim is hurled, taking as much damage and landing prone."""
    weapon: bool = False
    """The row strikes with the monster's own weapon; it is rolled again if it has none."""
    weapon_times: int = 1
    """How many times the weapon's dice are rolled."""
    prone_damage: tuple[int, int] | None = None
    """Extra damage dice when the victim is prone."""
    drain: bool = False
    """The monster heals as much as the row's damage."""
    fear_bane: bool = False
    """The fear roll of a fear row has a bane."""
    magic: bool = False
    """A magical attack: a ward or a counter-spell takes damage dice off it (issue #418)."""
    escape: str | None = None
    """The attribute or skill a ``held`` victim rolls, as an action, to break free (D-111)."""
    escape_bane: bool = False
    avoid: str | None = None
    """A roll (not an action) that keeps a ``held`` row's victim from being caught at all."""
    hold_damage: tuple[int, int] | None = None
    """Damage dice when a held victim fails to break free."""
    lift: tuple[int, int] | None = None
    """Dice for the meters a ``carry`` row lifts its victim, plus ``lift_extra``."""
    lift_extra: int = 0
    drop_now: bool = False
    """A ``carry`` row that drops its victim at once instead of on its next turn."""
    chill: bool = False
    """The victim heals no HP or WP until the GM says they are warm again."""
    curses: tuple[MagicMishap, ...] = ()
    """A ``curse`` row's own table, in the magic mishap format; one is rolled (D-113)."""
    reach: int = 0
    """Meters the row reaches when that is more than the pack's melee reach (D-115)."""


@dataclass(frozen=True)
class FoeSheet:
    """A kind of foe in the pack (D-054). Code copies it onto a new foe of that kind."""

    creature: str
    """``humanoid`` or ``animal`` (D-049): set by the sheet, not by the AI."""
    hp: int
    wp: int | None = None
    attributes: dict[str, int] = field(default_factory=dict)
    """Only the attributes the sheet lists; others come from the ``[npc]`` rules."""
    skills: dict[str, int] = field(default_factory=dict)
    weapon: str | None = None
    armor: str | None = None
    helmet: str | None = None
    damage_bonus: int = 0
    """Sides of the damage bonus die, or 0 for none."""
    movement: int | None = None
    persuadable: bool | str | None = None
    """``True`` or ``"bane"`` (with a bane) lets a monster be persuaded; ``False`` stops
    anyone being persuaded (D-109)."""
    fearless: bool = False
    """Never scared, though not a monster, such as the undead (D-109)."""
    regenerate: tuple[int, int] | None = None
    """Dice of HP it heals on each of its turns in a fight (D-109)."""
    flock: int | None = None
    """A swarm of this many, each with ``hp``; its Ferocity is the members still up (D-109)."""
    cowardly: bool = False
    """It flees once it is down to half its HP, half its flock (D-109)."""
    sunlight: str | None = None
    """``bane`` or ``stone``: what direct sunlight does to it (D-109)."""
    dark_blind: bool = False
    """A monster that can't see in the dark, as others can (issue #411)."""
    returns: bool = False
    """Beaten to 0 HP, it is banished for a shift and then returns (D-113)."""
    high_spot: tuple[int, int] | None = None
    """It has a weak spot high up, reached by climbing on; the dice are the fall (D-113)."""
    fly: int | None = None
    """Meters it flies in a turn, instead of its ``movement`` (D-115)."""
    airborne: bool = False
    """It stays in the air: only shots and long weapons reach it, and it flies off after
    attacking (D-115)."""
    swim: bool = False
    """Water doesn't slow it or hinder its fighting (D-115)."""
    harmed_by: tuple[str, ...] = ()
    """Damage types, or ``magic``, that get past ``immune = ["all"]`` and ``resist =
    ["weapons"]`` (D-109)."""
    nature: tuple[str, ...] = ()
    """Kinds that rules or abilities refer to, such as undead."""
    abilities: tuple[str, ...] = ()
    """A named foe's abilities, kept on the sheet until abilities are built."""
    spells: tuple[str, ...] = ()
    """Spells a foe of this kind casts, with a school among its ``skills`` (D-101)."""
    attacks: tuple[MonsterAttack, ...] = ()
    """A monster's D6 attack table, in row order; empty for other foes."""
    natural_armor: int = 0
    resist: tuple[str, ...] = ()
    """Damage types that do half damage, rounded up."""
    immune: tuple[str, ...] = ()
    """Damage types that do no damage."""
    ferocity: int | None = None
    size: str | None = None
    peacekeeper: bool = False
    """Guards and the like: they capture rather than kill (issue #226)."""
    never_breaks: bool = False
    """It never flees or surrenders, however the fight goes (D-035, issue #317)."""
    leader: bool = False
    """Its side may break when it is down (issue #370)."""
    aim: str | None = None
    """What its kind usually does with a beaten party: rob, capture, kill or leave."""


@dataclass(frozen=True)
class ItemRule:
    """What an item in the pack does when used (issues #228, #229)."""

    heal: tuple[int, int] | None = None
    """Dice of HP it restores, or ``None`` for an item with no rule effect."""
    say: str | None = None
    """One example line of how a player would use it."""
    weight: int = 1
    """Inventory rows one of it takes (0 for a tiny item)."""
    per_row: int = 1
    """How many of it share one row, such as food rations."""
    capacity: int = 0
    """Extra rows it gives, such as a backpack; only one such item counts, and it is free."""
    price: int | None = None
    """What it costs, in the smallest coin; ``None`` when it can't be bought (issue #326)."""
    supply: str = "common"
    """Where it can be bought: one of ``SUPPLY``."""
    boon: tuple[str, ...] = ()
    """Skills it gives a boon on when it matters and is carried (issue #327)."""
    bane: tuple[str, ...] = ()
    """Skills it gives a bane on when carried, such as rags."""
    needed: tuple[str, ...] = ()
    """Skills that get a bane without it when it matters, such as a blanket in the cold."""
    required: tuple[str, ...] = ()
    """Skills that can't be tried without it when it matters."""
    reach: str | None = None
    """An attribute: it works up to that many meters, with a bane up to twice as far."""
    poison: str | None = None
    """A dose of this pack poison, used up when the GM calls the poison (issue #363)."""
    ammo: str | None = None
    """It counts as this ammo item for weapons that need it, such as a cheaper quiver."""
    armor_times: int = 1
    slaughter: tuple[int, int] | None = None
    """A food animal: dice of raw meat rations when slaughtered (issue #375)."""
    raw: str | None = None
    """``meat`` or ``plant`` for food eaten raw; the hunger rules read it (issue #375)."""
    inspire_wp: int | None = None
    """An instrument: an ``inspire`` ability played with it costs at most this much WP."""
    inspire_reach: int = 0
    """An instrument: an ``inspire`` ability played with it reaches this many meters."""
    object_damage: tuple[int, int] | None = None
    """A tool: dice of damage to a door or wall, hitting without a roll, never damaged."""
    light: dict[str, object] | None = None
    """A light (issue #411): ``radius`` meters, ``die`` sides rolled each stretch (out on
    a 1), ``shaken`` (``hit`` or ``fight``) for when else it rolls, ``fuel`` an item it
    burns a dose of each time it is lit."""
    fire: bool = False
    """It lights a light, such as flint and tinder (issue #411)."""
    daily: tuple[str, int, int] | None = None
    """An animal that gives an item each day, such as milk (ch6-63): the item, then the
    dice and sides rolled each day (a fixed ``count`` is that many one-sided dice, #459)."""
    counts_as: tuple[str, ...] = ()
    """Other items it also counts as when one matters, such as better lockpicks (#459)."""
    saddle_bag: int = 0
    """Rows it adds on an animal; at most two bags an animal count (issue #413)."""
    cuts: bool = False
    """A saw: it cuts through a wooden object in a stretch, outside a fight (issue #412)."""
    halves: str | None = None
    """A task it halves the time of, such as digging for a shovel (issue #412)."""
    mends: dict[str, str] = field(default_factory=dict)
    """A needle: torn items it mends back, each into the item it was (issue #412)."""
    shot: Shot | None = None
    """A special arrow or bolt, used up one by one (D-140, issue #600)."""
    holds: int = 0
    """A holder for special shots: how many it holds."""
    armor_plus: int = 0
    """Ammo: armor counts this much more against its shots, such as stone heads."""
    oil: Oil | None = None
    """An oil for worn armor or the weapon in hand."""
    fitting: Fitting | None = None
    """Something fixed to a weapon or shield, such as a spike or a chain."""
    """Shots using it as ammo count the target's armor this many times (issue #372)."""


SUPPLY = ("common", "uncommon", "rare", "unique")
"""Common anywhere, uncommon from its maker, rare by special order, unique never."""


@dataclass(frozen=True)
class Service:
    """Something paid for rather than carried (issue #326)."""

    price: int
    effect: str | None = None
    """``healer`` (their care succeeds), ``drink`` (counts toward ``limit`` a shift),
    ``meal`` (food for the day, issue #365) or ``groom`` (heals one condition, at most once
    in ``limit`` days, issue #407)."""
    limit: int = 0
    snore: int = 0
    """For ``lodging`` in a shared room: the die rolled each shift; on a 1 nobody sleeps."""
    sheet: str | None = None
    """For a ``bodyguard`` (issue #413 leftovers, ch6-59): the foe sheet of the hired guard's
    stats; ``limit`` is the days one payment buys."""


@dataclass(frozen=True)
class Trade:
    """Haggling and selling (issue #326)."""

    skill: str | None = None
    """The skill whose roll moves the next deal's price."""
    haggle: int = 0
    """Percent a won roll takes off a price (or adds when selling)."""
    sell: int = 100
    """Percent of the price a character gets when selling."""
    drunk: tuple[str, ...] = ()
    """Conditions each drink past a service's limit in a shift may give; the drinker picks
    one, the first by default (#459)."""


@dataclass(frozen=True)
class Carry:
    """How much a character carries without trouble (D-055, issue #323)."""

    attribute: str
    """Capacity is this attribute divided by ``divide``, rounded up; over it, this
    attribute is rolled to move in a fight or walk a shift."""
    divide: int
    coins_per_row: int
    """Every this many coins take a row; fewer are free."""


@dataclass(frozen=True)
class People:
    """What a new person's sheet draws from (D-068)."""

    kin: dict[str, int]
    """Each kin's weight among new people."""
    ages: tuple[str, ...]
    professions: tuple[str, ...] = ()
    """Professions only people have (innkeeper, guard), besides creation's (#329)."""
    skill_level: int | None = None
    """The level of each skill a person is good at; ``None`` gives people no skills."""
    schools: tuple[str, ...] = ()
    """Magic schools a person may know (#329; spells have no effect until magic, #331)."""


@dataclass(frozen=True)
class RulesPack:
    name: str
    attributes: tuple[str, ...]
    hp_attribute: str
    wp_attribute: str
    skills: dict[str, str]
    """Skill name → the attribute it uses."""
    base_chance: tuple[tuple[int, int], ...]
    """(highest attribute value, base chance) rows, in rising order."""
    conditions: dict[str, str]
    """Condition name → the attribute it gives a bane on."""
    character: dict[str, Any]
    """The starting character: ``attributes`` and ``trained`` skills."""
    npc_skill: int
    """The chance an NPC without the skill or its attribute on its sheet rolls under."""
    movement: int | None = None
    """Meters a character moves in a turn, or ``None`` for a pack without distances (D-035)."""
    evade_skill: str | None = None
    """The skill rolled to leave melee, or ``None`` when leaving needs no roll."""
    reach: int = 0
    """Meters within which a melee attack reaches; closer than this is melee."""
    strength: str | None = None
    """The attribute a weapon's requirement is measured against."""
    bonus_attributes: tuple[str, ...] = ()
    """Attributes that give a damage bonus to weapons whose skill uses them."""
    bonus: tuple[tuple[int, int], ...] = ()
    """(highest attribute value, sides of the bonus die or 0 for none) rows, rising."""
    prone_damage: int = 0
    """Sides of the extra damage die against a prone target, or 0 for none."""
    weapons: dict[str, Weapon] = field(default_factory=dict)
    armor: dict[str, Armor] = field(default_factory=dict)
    mishaps: tuple[Mishap, ...] = ()
    """What a natural 20 on an attack can cause; one is drawn with seeded dice."""
    death: Death | None = None
    """The rules for 0 HP, or ``None`` for a pack without them."""
    unarmed: str | None = None
    """The weapon entry a character with nothing in hand attacks with, or ``None``."""
    npc: NpcRules | None = None
    """Numbers for non-player characters, or ``None`` to use ``npc_skill`` for everything."""
    fear: tuple[FearRow, ...] = ()
    gear: GearRules = field(default_factory=GearRules)
    """Finer weapon rules (issue #408)."""
    helmets: dict[str, Armor] = field(default_factory=dict)
    rest: Rest | None = None
    hazards: dict[str, tuple[int, int]] = field(default_factory=dict)
    foes: dict[str, FoeSheet] = field(default_factory=dict)
    """Foe sheets by kind (D-054)."""
    sunlight: tuple[int, int] | None = None
    """Damage dice direct sunlight deals to a foe whose sheet names ``sunlight`` (D-109)."""
    awareness_skill: str | None = None
    """What a blinded character rolls before each melee attack (D-111)."""
    sneak_skill: str | None = None
    footing_skill: str | None = None
    """What a character rolls on rough ground or a long leap; the evade skill if none
    (issue #411)."""
    """What a player character rolls to attack by surprise (issue #410)."""
    crafting_skill: str | None = None
    riding: Riding | None = None
    """Mounted combat (issue #413), or ``None``."""
    kindle_skill: str | None = None
    """What a character rolls to make fire by hand over a stretch (issue #411)."""
    people: People | None = None
    """What a new person's sheet draws from (D-068), or ``None``."""
    items: dict[str, ItemRule] = field(default_factory=dict)
    """Items with a rule effect or a usage example, by name."""
    creation: Creation | None = None
    """Step-by-step character creation (D-055), or ``None`` for the fixed sheet."""
    ranged_mishaps: tuple[Mishap, ...] = ()
    """What a natural 20 on a ranged attack draws (optional rule, issue #338)."""
    abilities: dict[str, Ability] = field(default_factory=dict)
    """Heroic and kin abilities by name (D-093)."""
    objects: dict[str, Thing] = field(default_factory=dict)
    """Object kinds that can be struck: armor and HP (D-110)."""
    money: dict[str, int] = field(default_factory=dict)
    """Each coin's worth in the smallest coin (issue #323)."""
    errands: dict[str, str] = field(default_factory=dict)
    """The skill a person sent off rolls, by kind of errand (D-149)."""
    carry: Carry | None = None
    """Carrying capacity, or ``None`` for a pack without encumbrance (issue #323)."""
    at_hand: int = 1
    services: dict[str, Service] = field(default_factory=dict)
    trade: Trade = field(default_factory=Trade)
    """Most weapons a character keeps at hand, the one in hand and a shield included."""
    journey: Journey | None = None
    """Journeys by the shift (issue #373)."""
    mounts: dict[str, Mount] = field(default_factory=dict)
    """Animals and vehicles that carry riders and load (issue #373)."""
    poison: PoisonRules | None = None
    """Poisons and their effects (issue #363), or ``None``."""
    disease: DiseaseRules | None = None
    """Diseases and the sickness rules (issue #363), or ``None``."""
    falling: Falling | None = None
    """Fall damage (issue #364), or ``None``."""
    water: Water | None = None
    """Swimming and drowning (issue #364), or ``None``."""
    hunger: Hunger | None = None
    cold: Cold | None = None
    sleep: Sleep | None = None
    """Food, cold and sleep on the clock (issue #365), each ``None`` when left out."""
    camp: Camp | None = None
    """Making camp in the wild (issue #374)."""
    experience: Experience | None = None
    """Sessions and advancement (issue #366), or ``None``."""
    food: Food | None = None
    """Hunting, fishing, gathering and cooking (issue #375)."""
    magic: Magic | None = None
    """Schools and casting rules (D-101), or ``None`` for a pack without magic."""
    spells: dict[str, Spell] = field(default_factory=dict)
    treasures: tuple[treasure.Card, ...] = ()
    """The treasure deck (D-134), private to the pack."""

    @property
    def schools(self) -> tuple[str, ...]:
        """Magic schools: skills with no base chance, held only when trained (D-101)."""
        return self.magic.schools if self.magic else ()

    def common_skills(self) -> dict[str, str]:
        """Every skill that has a base chance: all but the magic schools."""
        return {s: a for s, a in self.skills.items() if s not in self.schools}

    @property
    def max_attribute(self) -> int:
        return self.base_chance[-1][0]

    def base(self, value: int) -> int:
        """The base chance of a skill whose attribute is ``value``."""
        return next(chance for up_to, chance in self.base_chance if value <= up_to)


def shields(weapons: Mapping[str, Weapon], unarmed: str | None) -> set[str]:
    """What can be held as a shield: a one-handed parrying item, never bare hands."""
    return {k for k, w in weapons.items() if k != unarmed and w.grip == 1 and not w.no_parry}


def load_rules_pack(folder: Path) -> RulesPack:
    manifest = folder / "rules.toml"
    try:
        with manifest.open("rb") as file:
            data = tomllib.load(file)
    except FileNotFoundError as exc:
        raise RulesPackError(f"Rules pack {folder.name!r} is missing its rules.toml.") from exc
    except (OSError, ValueError) as exc:
        raise RulesPackError(f"Rules pack {folder.name!r}: {exc}") from exc
    try:
        return _pack(data)
    except KeyError as exc:
        raise RulesPackError(f"Rules pack {folder.name!r}: missing {exc}") from exc
    except (AttributeError, TypeError, ValueError) as exc:
        raise RulesPackError(f"Rules pack {folder.name!r}: {exc}") from exc


def _pack(data: dict[str, Any]) -> RulesPack:
    name = _text(data["name"], "name")
    attributes = tuple(_text(a, "attributes") for a in data["attributes"])
    if len(attributes) != ATTRIBUTE_COUNT or len(set(attributes)) != ATTRIBUTE_COUNT:
        raise ValueError(f"attributes must be {ATTRIBUTE_COUNT} different IDs")

    def attribute(value: object, where: str) -> str:
        if value not in attributes:
            raise ValueError(f"{where}: unknown attribute {value!r}")
        return str(value)

    hp = attribute(data["hp_attribute"], "hp_attribute")
    wp = attribute(data["wp_attribute"], "wp_attribute")
    skills = {_text(k, "skills"): attribute(v, f"skill {k}") for k, v in data["skills"].items()}
    if not skills or set(skills) & set(attributes):
        raise ValueError("skills must be a non-empty table, with names unlike attribute IDs")
    conditions = {
        _text(k, "conditions"): attribute(v, f"condition {k}")
        for k, v in data["conditions"].items()
    }
    if sorted(conditions.values()) != sorted(attributes):
        raise ValueError("conditions must name one condition for each attribute")
    magic, spells = parse_magic(
        data.get("magic"), data.get("spells"), attributes, skills, conditions
    )

    rows: list[tuple[int, int]] = []
    for row in data["base_chance"]:
        up_to, chance = row["up_to"], row["chance"]
        if type(up_to) is not int or type(chance) is not int or chance < 1:
            raise ValueError("base_chance rows need whole numbers up_to and chance (at least 1)")
        if up_to <= (rows[-1][0] if rows else 0):
            raise ValueError("base_chance rows must rise from an up_to of at least 1")
        rows.append((up_to, chance))
    if not rows:
        raise ValueError("base_chance needs at least one row")
    top = rows[-1][0]

    raw = data["character"]
    values = {attribute(k, "character"): v for k, v in raw["attributes"].items()}
    if set(values) != set(attributes) or not all(
        type(v) is int and 1 <= v <= top for v in values.values()
    ):
        raise ValueError(f"character needs every attribute, each from 1 to {top}")
    trained = list(raw.get("trained", []))
    if not all(skill in skills for skill in trained):
        raise ValueError("character: trained skills must come from the skill list")
    character = {"attributes": values, "trained": trained}
    character.update({k: raw[k] for k in ("weapon", "armor", "helmet", "shield") if k in raw})
    abilities = parse_abilities(data.get("abilities"), skills, conditions)
    if "abilities" in raw:
        if not isinstance(raw["abilities"], list) or any(
            a not in abilities for a in raw["abilities"]
        ):
            raise ValueError("character abilities must name abilities in the pack")
        character["abilities"] = list(raw["abilities"])
    if "crafting_tools" in raw:
        character["crafting_tools"] = _flag(raw, "crafting_tools", "character")
    npc_skill = data["npc_skill"]
    if type(npc_skill) is not int or not 1 <= npc_skill <= SIDES:
        raise ValueError(f"npc_skill must be a whole number from 1 to {SIDES}")
    combat = data.get("combat", {})
    movement = combat.get("movement")
    if movement is not None and (type(movement) is not int or movement < 1):
        raise ValueError("combat.movement must be a whole number of meters, at least 1")
    evade = combat.get("evade_skill")
    if evade is not None and evade not in skills:
        raise ValueError("combat.evade_skill must come from the skill list")
    awareness = combat.get("awareness_skill")
    if awareness is not None and awareness not in skills:
        raise ValueError("combat.awareness_skill must come from the skill list")
    footing = combat.get("footing_skill")
    if footing is not None and footing not in skills:
        raise ValueError("combat.footing_skill must come from the skill list")
    sneak = combat.get("sneak_skill")
    if sneak is not None and sneak not in skills:
        raise ValueError("combat.sneak_skill must come from the skill list")
    crafting = combat.get("crafting_skill")
    if crafting is not None and crafting not in skills:
        raise ValueError("combat.crafting_skill must come from the skill list")
    at_hand = combat.get("at_hand", 1)
    if type(at_hand) is not int or at_hand < 1:
        raise ValueError("combat.at_hand must be a positive whole number")
    reach = combat.get("reach", 0)
    if type(reach) is not int or reach < 0:
        raise ValueError("combat.reach must be a whole number of meters")
    strength, bonus_attributes, bonus, prone, weapons, armor, mishaps, ranged = _combat(
        combat, data, attributes, skills
    )
    gear = read_gear(data.get("gear"))
    materials = read_materials(data.get("weapon_materials"), weapons, SUPPLY)
    of_material = made_weapons(materials, weapons)
    weapons = {**weapons, **{k: w for k, (_, _, w) in of_material.items()}}
    weapons = {**weapons, **mastercrafted(gear, weapons)}
    death = _death(data.get("death"), attributes, skills)
    unarmed = combat.get("unarmed")
    if unarmed is not None and unarmed not in weapons:
        raise ValueError("combat.unarmed must name a weapon in the pack's list")
    helmets = _armor(data.get("helmets", {}), skills)
    if any(a.visor is not None for a in armor.values()) or any(
        h.visor is not None and h.visor not in helmets for h in helmets.values()
    ):
        raise ValueError("only a helmet has a visor, naming another helmet in the pack")
    properties = read_properties(data.get("armor_properties"), attributes)
    worked = made_armor(properties, armor, False)
    worked_helmets = made_armor(properties, helmets, True)
    armor = {**armor, **{k: v[2] for k, v in worked.items()}}
    helmets = {**helmets, **{k: v[2] for k, v in worked_helmets.items()}}
    foes = {
        _text(kind, "foes"): _foe(
            kind, row, attributes, skills, weapons, armor, helmets, top, conditions
        )
        for kind, row in data.get("foes", {}).items()
    }
    if foes and all(s.creature == "monster" for s in foes.values()):
        # A foe the AI gives no known kind falls back to the first other sheet (D-062).
        raise ValueError("foes needs at least one sheet that isn't a monster")
    # Bare hands are not a weapon to hold: a sheet naming them attacks unarmed.
    foes = {k: replace(s, weapon=None) if s.weapon == unarmed else s for k, s in foes.items()}
    if unarmed is None and any(s.weapon is None and not s.attacks for s in foes.values()):
        raise ValueError("a foe sheet without a weapon needs combat.unarmed")
    for kind, sheet in foes.items():
        might = sheet.attributes.get(strength or "")
        weapon = weapons.get(sheet.weapon or unarmed or "")
        if might is not None and weapon is not None and 2 * might < weapon.requires:
            raise ValueError(f"foe {kind}: too weak to use its weapon")
    for key, table in (
        ("weapon", weapons),
        ("armor", armor),
        ("helmet", helmets),
        ("shield", weapons),
    ):
        if key in character and character[key] not in table:
            raise ValueError(f"character {key} {character[key]!r} is not in the pack's list")
    if (shield := character.get("shield")) is not None:
        if shield == unarmed or weapons[shield].grip != 1 or weapons[shield].no_parry:
            raise ValueError("character shield must name a one-handed parrying item")
        if (held := character.get("weapon")) and weapons[held].grip == 2:
            raise ValueError("character cannot start with a shield and a two-handed weapon")
    items = {k: _item(k, row) for k, row in data.get("items", {}).items()}
    for k, rule in items.items():
        if rule.light and rule.light.get("fuel") is not None and rule.light["fuel"] not in items:
            raise ValueError(f"items.{k}.light.fuel must name an item in the pack")
    kindle = (data.get("lights") or {}).get("kindle_skill")
    if kindle is not None and kindle not in skills:
        raise ValueError("lights.kindle_skill must come from the skill list")
    for made_of, (of, word, _) in of_material.items():  # another material (D-140)
        base, mat = items.get(of), materials[word]
        if base and base.price is not None and made_of not in items:
            price = math.ceil(base.price * mat.price)
            items[made_of] = replace(base, price=price, supply=mat.supply or base.supply)
    for made in mastercrafted(gear, weapons):  # ten times the price, or the pack's (#408)
        base = items.get(made.removeprefix(MASTERCRAFTED))
        if gear.mastercrafted and base and base.price is not None and made not in items:
            items[made] = replace(base, price=base.price * gear.mastercrafted[0])
    for piece, (of, times, _) in {
        **worked,
        **worked_helmets,
    }.items():  # armor made with a property (D-140)
        base = items.get(of)
        if base and base.price is not None and piece not in items:
            items[piece] = replace(base, price=base.price * times)
    for item, rule in items.items():  # item skills and reach must be the pack's own (#327)
        named = (*rule.boon, *rule.bane, *rule.needed, *rule.required)
        if any(s not in skills and s not in attributes for s in named):
            raise ValueError(f"items.{item} names a skill the pack lacks")
        if rule.reach is not None and rule.reach not in attributes:
            raise ValueError(f"items.{item}.reach must be an attribute")
    creation = parse_creation(data.get("creation"), attributes, skills, weapons, armor, helmets)
    for job, profession in (creation.professions if creation else {}).items():
        if any(s not in (magic.schools if magic else ()) for s in profession.schools):
            raise ValueError(f"creation.professions.{job}.schools must name [magic] schools")
    for spell in spells.values():
        if spell.summons is not None and spell.summons not in foes:
            raise ValueError(f"spells.{spell.name}.summons must be a foe sheet")
        if spell.summons in foes and spell.level_dice and not foes[spell.summons].attacks:
            # Only a monster's attack table reads the helper's attack dice (#458).
            raise ValueError(f"spells.{spell.name}: level_dice needs a summons with attacks")
    for kind, sheet in foes.items():
        if any(s not in spells for s in sheet.spells):
            raise ValueError(f"foe {kind}: spells must be spells from the pack")
    for row in magic.mishaps if magic else ():
        if any(k not in foes for k in row.kinds):
            raise ValueError("magic.mishaps: an animal row's kinds must be foe sheets")
    for kind, sheet in foes.items():
        if any(k not in foes for a in sheet.attacks for c in a.curses for k in c.kinds):
            raise ValueError(f"foe {kind}: an animal curse's kinds must be foe sheets")
    pack = RulesPack(
        name,
        attributes,
        hp,
        wp,
        skills,
        tuple(rows),
        conditions,
        character,
        npc_skill,
        movement,
        evade,
        reach,
        strength,
        bonus_attributes,
        bonus,
        prone,
        weapons,
        armor,
        mishaps,
        death=death,
        helmets=helmets,
        unarmed=unarmed,
        npc=_npc(data.get("npc"), skills),
        rest=_rest(data.get("rest"), skills),
        fear=read_table(data.get("fear"), conditions),
        hazards={
            name: _dice_pair(dice, f"hazards.{name}")
            for name, dice in data.get("hazards", {}).items()
        },
        foes=foes,
        sunlight=_sunlight(data.get("sunlight"), foes),
        awareness_skill=awareness,
        sneak_skill=sneak,
        footing_skill=footing,
        crafting_skill=crafting,
        kindle_skill=kindle,
        riding=read_riding(data.get("riding"), skills, items),
        at_hand=at_hand,
        people=_people(data.get("people")),
        items=items,
        creation=creation,
        ranged_mishaps=ranged,
        abilities=abilities,
        money=_money(data.get("money")),
        errands=_errands(data.get("errands"), skills),
        services={k: _service(k, v) for k, v in data.get("services", {}).items()},
        trade=_trade(data.get("trade"), skills, conditions),
        carry=_carry(data.get("carry"), attributes),
        journey=read_journey(data.get("journey"), skills, conditions),
        mounts=read_mounts(data.get("mounts")),
        poison=read_poison(data.get("poison"), conditions, data.get("poisons"), items, foes),
        disease=_checked_disease(
            read_disease(data.get("disease"), conditions, data.get("diseases"), items), foes
        ),
        magic=magic,
        spells=spells,
        treasures=treasure.read(
            data.get("treasures"),
            treasure.Known(
                weapons,
                {*armor, *helmets, *shields(weapons, unarmed)},
                spells,
                skills,
                {k for k, r in items.items() if r.heal},
                set(data.get("poisons") or {}),
                abilities,
                {n for f in foes.values() for n in f.nature},
                set(data.get("diseases") or {}),
            ),
        ),
        falling=read_falling(data.get("falling"), skills),
        water=read_water(data.get("water"), skills, armor),
        **dict(zip(("hunger", "cold", "sleep"), read_needs(data, skills, items), strict=True)),
        camp=read_camp(data.get("camp"), skills),
        experience=read_experience(data.get("experience")),
        food=read_food(data.get("food"), skills),
        objects=read_objects(data.get("objects")),
        gear=gear,
    )
    check_crafts(pack)
    return pack


def _money(table: object) -> dict[str, int]:
    """The optional ``[money]`` table: coin name = its worth in the smallest coin."""
    if table is None:
        return {}
    if not isinstance(table, dict) or not table:
        raise ValueError("money must name at least one coin")
    for name, worth in table.items():
        if type(worth) is not int or worth < 1:
            raise ValueError(f"money.{name} must be a positive whole number")
    if 1 not in table.values():
        raise ValueError("money needs a coin worth 1")
    return {_text(k, "money"): v for k, v in table.items()}


def _errands(table: object, skills: dict[str, str]) -> dict[str, str]:
    """The optional ``[errands]`` table: kind of errand = the skill it rolls (D-149)."""
    if table is None:
        return {}
    if not isinstance(table, dict) or any(v not in skills for v in table.values()):
        raise ValueError("errands must name a skill from the skill list for each kind")
    return {_text(k, "errands"): v for k, v in table.items()}


def _carry(table: object, attributes: tuple[str, ...]) -> Carry | None:
    """The optional ``[carry]`` table: capacity from an attribute, and coins per row."""
    if table is None:
        return None
    if not isinstance(table, dict) or table.get("attribute") not in attributes:
        raise ValueError("carry.attribute must be one of the attributes")
    divide, coins = table.get("divide", 1), table.get("coins_per_row", 0)
    if type(divide) is not int or divide < 1 or type(coins) is not int or coins < 0:
        raise ValueError("carry.divide and carry.coins_per_row must be whole numbers")
    return Carry(table["attribute"], divide, coins)


def _people(table: object) -> People | None:
    """The optional ``[people]`` table (D-068): ``kin`` weights and an ``ages`` list."""
    if table is None:
        return None
    if not isinstance(table, dict):
        raise ValueError("people must be a table")
    kin = table.get("kin")
    if not isinstance(kin, dict) or not kin:
        raise ValueError("people.kin needs a weight for at least one kin")
    for name, weight in kin.items():
        if type(weight) is not int or weight < 1:
            raise ValueError(f"people.kin.{name} must be a positive whole number")
    ages = table.get("ages")
    if not isinstance(ages, list) or not ages:
        raise ValueError("people.ages must be a non-empty list")
    level = table.get("skill_level")
    if level is not None and (type(level) is not int or level < 1):
        raise ValueError("people.skill_level must be a positive whole number")
    lists = {
        key: tuple(_text(v, f"people.{key}") for v in table.get(key, []))
        for key in ("professions", "schools")
    }
    return People(
        dict(kin), tuple(_text(a, "people.ages") for a in ages), skill_level=level, **lists
    )


def _combat(
    combat: dict[str, Any],
    data: dict[str, Any],
    attributes: tuple[str, ...],
    skills: dict[str, str],
) -> tuple[Any, ...]:
    """The attack rules of a pack: strength, damage bonus, weapons, armor and mishaps."""
    strength = combat.get("strength")
    if strength is not None and strength not in attributes:
        raise ValueError("combat.strength must be one of the attributes")
    bonus_attributes = tuple(combat.get("bonus_attributes", []))
    if not all(a in attributes for a in bonus_attributes):
        raise ValueError("combat.bonus_attributes must be attributes")
    bonus: list[tuple[int, int]] = []
    for row in combat.get("bonus", []):
        up_to, die = row["up_to"], row["die"]
        if type(up_to) is not int or type(die) is not int or die < 0:
            raise ValueError("combat.bonus rows need whole numbers up_to and die")
        if up_to <= (bonus[-1][0] if bonus else 0):
            raise ValueError("combat.bonus rows must rise from an up_to of at least 1")
        bonus.append((up_to, die))
    prone = combat.get("prone_damage", 0)
    if type(prone) is not int or prone < 0:
        raise ValueError("combat.prone_damage must be the sides of a die, or 0")
    weapons = {
        name: _weapon(name, row, skills, strength) for name, row in data.get("weapons", {}).items()
    }
    for name, w in weapons.items():
        if w.heavy is not None and w.heavy not in attributes:
            raise ValueError(f"weapon {name}: heavy must name an attribute")
        if not set(w.bonus_from) <= set(bonus_attributes):
            raise ValueError(f"weapon {name}: bonus_from must name combat.bonus_attributes")
    armor = _armor(data.get("armor", {}), skills)
    mishaps, ranged = (
        tuple(
            Mishap(_text(row["text"], "mishap"), row.get("effect", "none"))
            for row in combat.get(key, [])
        )
        for key in ("mishaps", "ranged_mishaps")
    )
    if any(m.effect not in MISHAP_EFFECTS for m in (*mishaps, *ranged)):
        raise ValueError(f"mishap effect must be one of {', '.join(MISHAP_EFFECTS)}")
    return strength, bonus_attributes, tuple(bonus), prone, weapons, armor, mishaps, ranged


def _weapon(name: str, row: dict[str, Any], skills: dict[str, str], strength: str | None) -> Weapon:
    where = f"weapon {name}"
    skill, requires = row["skill"], row.get("requires", 0)
    damage = row.get("damage", [1, 1] if row.get("harmless") is True else None)
    if skill not in skills:
        raise ValueError(f"{where}: skill must come from the skill list")
    if type(damage) is int:
        damage = [1, damage]  # older packs gave only the sides
    if not (
        isinstance(damage, list)
        and len(damage) == 2
        and all(type(n) is int and n >= 1 for n in damage)
    ):
        raise ValueError(f"{where}: damage needs [dice, sides], both at least 1")
    if type(requires) is not int or requires < 0 or (requires and strength is None):
        raise ValueError(f"{where}: requires needs a nonnegative integer and combat.strength")
    types = row.get("types")
    if "types" in row:
        if "type" in row or not isinstance(types, list) or not types:
            raise ValueError(f"{where}: give a non-empty types list or a single type")
    else:
        types = [row["type"]] if "type" in row else []
    kinds = tuple(_text(kind, f"{where} damage type") for kind in types)
    if len(set(kinds)) != len(kinds):
        raise ValueError(f"{where}: damage types must be distinct")
    grip, reach, durability = row.get("grip", 1), row.get("reach"), row.get("durability")
    if type(grip) is not int or grip not in (1, 2):
        raise ValueError(f"{where}: grip must be 1 or 2 hands")
    if row.get("shield") is True and (grip != 1 or row.get("no_parry") is True):
        raise ValueError(f"{where}: a shield must be one-handed and able to parry")
    if reach is not None and (type(reach) is not int or reach < 0):
        raise ValueError(f"{where}: reach must be a nonnegative whole number of meters")
    if durability is not None and (type(durability) is not int or durability < 1):
        raise ValueError(f"{where}: durability must be a positive whole number")
    shot, thrown, ammo = row.get("range"), row.get("thrown"), row.get("ammo")
    if shot is not None and (type(shot) is not int or shot < 1 or thrown is not None):
        raise ValueError(f"{where}: range must be a positive whole number of meters, not thrown")
    if thrown is not None and (type(thrown) is not int or thrown < 1 or strength is None):
        raise ValueError(f"{where}: thrown needs a positive multiple and combat.strength")
    if ammo is not None:
        ammo = _text(ammo, f"{where} ammo")
    pen = row.get("penetrating")
    if pen is not None and not (
        pen is True or (isinstance(pen, list) and pen and all(k in kinds for k in pen))
    ):
        raise ValueError(f"{where}: penetrating must be true or a list of its damage types")
    numbers = {
        k: row.get(k, d) for k, d in (("parry_dragon", 1), ("armor_plus", 0), ("armor_times", 1))
    }
    if any(type(n) is not int or n < 0 for n in numbers.values()) or not (
        numbers["parry_dragon"] >= 1 and numbers["armor_times"] >= 1
    ):
        raise ValueError(f"{where}: parry_dragon, armor_plus and armor_times must be whole numbers")
    boon = row.get("damage_boon", 0)
    if boon not in (-1, 0, 1) or type(boon) is not int:
        raise ValueError(f"{where}: damage_boon must be -1, 0 or 1")
    heavy, bonus_from = row.get("heavy"), row.get("bonus_from", [])
    if heavy is not None:
        heavy = _text(heavy, f"{where} heavy")
    if not isinstance(bonus_from, list) or not all(isinstance(a, str) for a in bonus_from):
        raise ValueError(f"{where}: bonus_from must list attributes")
    return Weapon(
        skill=skill,
        damage=(damage[0], damage[1]),
        types=kinds,
        requires=requires,
        piercing=row.get("piercing", False) is True,
        toppling=row.get("toppling", False) is True,
        grip=grip,
        reach=reach,
        durability=durability,
        range=shot,
        thrown=thrown,
        ammo=ammo,
        **{
            key: _flag(row, key, where)
            for key in (
                "subtle",
                "long",
                "no_parry",
                "no_damage_bonus",
                "metal",
                "brawl",
                "improvised",
                "mounted",
                "small",
                "wounding",
                "articulated",
                "entangling",
                "inferior",
                "reload",
                "harmless",
                "unarmed",
                "no_shot_parry",
                "shield",
            )
        },
        penetrating=None if pen is None else (() if pen is True else tuple(pen)),
        heavy=heavy,
        bonus_from=tuple(bonus_from),
        damage_boon=boon,
        **numbers,
    )


def _armor(rows: dict[str, Any], skills: dict[str, str]) -> dict[str, Armor]:
    armor: dict[str, Armor] = {}
    for name, row in rows.items():
        where = f"armor or helmet {name}"
        value, extra, bane = row["value"], row.get("bonus", {}), row.get("bane", [])
        if type(value) is not int or value < 1:
            raise ValueError(f"{where}: value must be a whole number, at least 1")
        if not all(type(v) is int and v > 0 for v in extra.values()):
            raise ValueError(f"{where}: bonus must give whole numbers by damage type")
        if not isinstance(bane, list) or not all(
            isinstance(s, str) and (s in skills or s == RANGED_BANE) for s in bane
        ):
            raise ValueError(f"{where}: bane must list skills from the skill list")
        if len(set(bane)) != len(bane):
            raise ValueError(f"{where}: bane must list distinct skills")
        visor = row.get("visor")
        armor[name] = Armor(
            value,
            {_text(k, where): v for k, v in extra.items()},
            tuple(bane),
            _flag(row, "metal", where),
            visor=None if visor is None else _text(visor, f"{where} visor"),
        )
    return armor


def _flag(row: dict[str, Any], key: str, where: str) -> bool:
    value = row.get(key, False)
    if type(value) is not bool:
        raise ValueError(f"{where}: {key} must be a boolean")
    return value


def _rest(raw: dict[str, Any] | None, skills: dict[str, str]) -> Rest | None:
    if raw is None:
        return None
    skill = raw["heal_skill"]
    if skill not in skills:
        raise ValueError("rest.heal_skill must come from the skill list")
    numbers = {
        key: raw[key]
        for key in ("round_wp", "stretch_hp", "stretch_wp", "care_hp", "push_wp", "push_hp")
    }
    if any(type(n) is not int or n < 1 for n in numbers.values()):
        raise ValueError("rest dice sides and push costs must be positive whole numbers")
    return Rest(heal_skill=skill, **numbers)


def _item(name: str, row: object) -> ItemRule:
    if not isinstance(row, dict):
        raise ValueError(f"items.{name} must be a table")
    heal = row.get("heal")
    say = row.get("say")
    if say is not None and not (isinstance(say, str) and say.strip()):
        raise ValueError(f"items.{name}.say must be a line of text")
    supply = row.get("supply", "common")
    if supply not in SUPPLY:
        raise ValueError(f"items.{name}.supply must be one of {', '.join(SUPPLY)}")
    numbers = {"weight": 0 if row.get("tiny") else row.get("weight", 1)}
    if "price" in row:
        numbers["price"] = row["price"]
    numbers |= {
        k: row[k]
        for k in (
            "per_row",
            "capacity",
            "armor_times",
            "inspire_wp",
            "inspire_reach",
            "holds",
            "armor_plus",
        )
        if k in row
    }
    for key, value in numbers.items():
        if type(value) is not int or value < (1 if key in ("per_row", "armor_times") else 0):
            raise ValueError(f"items.{name}.{key} must be a whole number")
    heal_dice = None if heal is None else _dice_pair(heal, f"items.{name}.heal")
    skills = {
        key: tuple(_text(v, f"items.{name}.{key}") for v in row.get(key, []))
        for key in ("boon", "bane", "needed", "required")
    }
    reach, poison = row.get("reach"), row.get("poison")
    if reach is not None and not isinstance(reach, str):
        raise ValueError(f"items.{name}.reach must name an attribute")
    if poison is not None and not isinstance(poison, str):
        raise ValueError(f"items.{name}.poison must name a poison")
    ammo = row.get("ammo")
    if ammo is not None and not (isinstance(ammo, str) and ammo.strip()):
        raise ValueError(f"items.{name}.ammo must name an ammo item")
    raw = row.get("raw")
    if raw not in (None, "meat", "plant"):
        raise ValueError(f"items.{name}.raw must be meat or plant")
    slaughter = row.get("slaughter")
    slaughter = None if slaughter is None else _dice_pair(slaughter, f"items.{name}.slaughter")
    smash = row.get("object_damage")
    smash = None if smash is None else _dice_pair(smash, f"items.{name}.object_damage")
    return ItemRule(
        heal_dice,
        say,
        supply=supply,
        reach=reach,
        ammo=ammo,
        poison=poison,
        raw=raw,
        slaughter=slaughter,
        object_damage=smash,
        light=_light(name, row.get("light")),
        fire=row.get("fire") is True,
        cuts=row.get("cuts") is True,
        daily=_daily(name, row.get("daily")),
        counts_as=tuple(_text(v, f"items.{name}.counts_as") for v in row.get("counts_as", [])),
        saddle_bag=_whole_at_least(row.get("saddle_bag", 0), 0, f"items.{name}.saddle_bag"),
        halves=_text(row["halves"], f"items.{name}.halves") if "halves" in row else None,
        mends=_mends(name, row.get("mends")),
        shot=kit.read_shot(name, row.get("shot")),
        oil=kit.read_oil(name, row.get("oil")),
        fitting=kit.read_fitting(name, row.get("fitting")),
        **skills,
        **numbers,
    )


def _daily(name: str, row: object) -> tuple[str, int, int] | None:
    if row is None:
        return None
    where = f"items.{name}.daily"
    if not isinstance(row, dict) or not isinstance(row.get("item"), str):
        raise ValueError(f"{where} needs an item and a count or dice")
    if "dice" in row and "count" not in row:
        return (row["item"], *_dice_pair(row["dice"], f"{where}.dice"))
    if "dice" in row or type(row.get("count")) is not int or row["count"] < 1:
        raise ValueError(f"{where} needs an item and a count or dice")
    return row["item"], row["count"], 1


def _whole_at_least(value: object, low: int, where: str) -> int:
    if type(value) is not int or value < low:
        raise ValueError(f"{where} must be a whole number of at least {low}")
    return value


def _mends(name: str, row: object) -> dict[str, str]:
    if row is None:
        return {}
    if not isinstance(row, dict) or not all(
        isinstance(k, str) and isinstance(v, str) and v for k, v in row.items()
    ):
        raise ValueError(f"items.{name}.mends maps a torn item to the item it was")
    return dict(row)


def _light(name: str, row: object) -> dict[str, object] | None:
    if row is None:
        return None
    if not isinstance(row, dict) or set(row) - {"radius", "die", "shaken", "fuel"}:
        raise ValueError(f"items.{name}.light takes radius, die, shaken and fuel")
    radius, die, fuel = row.get("radius"), row.get("die"), row.get("fuel")
    if type(radius) is not int or radius < 1 or type(die) is not int or die < 2:
        raise ValueError(f"items.{name}.light needs a radius in meters and a die")
    if row.get("shaken") not in (None, "hit", "fight"):
        raise ValueError(f"items.{name}.light.shaken must be hit or fight")
    if fuel is not None and not (isinstance(fuel, str) and fuel.strip()):
        raise ValueError(f"items.{name}.light.fuel must name an item")
    return dict(row)


def _service(name: str, row: object) -> Service:
    if not isinstance(row, dict) or type(row.get("price")) is not int or row["price"] < 0:
        raise ValueError(f"services.{name} needs a whole-number price")
    effect, limit, snore = row.get("effect"), row.get("limit", 0), row.get("snore", 0)
    if effect not in (None, "healer", "drink", "meal", "lodging", "groom", "bodyguard") or any(
        type(n) is not int or n < 0 for n in (limit, snore)
    ):
        raise ValueError(
            f"services.{name}: effect is healer, drink, meal, lodging or groom; limit and "
            "snore numbers"
        )
    sheet = row.get("sheet")
    if effect == "bodyguard" and not isinstance(sheet, str):
        raise ValueError(f"services.{name}: a bodyguard names the foe sheet of its stats")
    return Service(row["price"], effect, limit, snore, sheet)


def _trade(table: object, skills: dict[str, str], conditions: dict[str, str]) -> Trade:
    if table is None:
        return Trade()
    if not isinstance(table, dict):
        raise ValueError("trade must be a table")
    skill, drunk = table.get("skill"), table.get("drunk")
    if skill is not None and skill not in skills:
        raise ValueError("trade.skill must be a skill")
    drunk = (drunk,) if isinstance(drunk, str) else tuple(drunk or ())
    if any(c not in conditions for c in drunk):
        raise ValueError("trade.drunk must be a condition or a list of them")
    haggle, sell = table.get("haggle", 0), table.get("sell", 100)
    if type(haggle) is not int or not 0 <= haggle <= 100 or type(sell) is not int or sell < 0:
        raise ValueError("trade.haggle and trade.sell are whole percents")
    return Trade(skill, haggle, sell, drunk)


def _dice_pair(value: object, where: str) -> tuple[int, int]:
    if not (
        isinstance(value, list)
        and len(value) == 2
        and all(type(n) is int and n >= 1 for n in value)
    ):
        raise ValueError(f"{where} needs [dice, sides], both at least 1")
    return value[0], value[1]


def _death(
    raw: dict[str, Any] | None, attributes: tuple[str, ...], skills: dict[str, str]
) -> Death | None:
    """The 0 HP rules of a pack, if it has them."""
    if raw is None:
        return None
    rolls, recover = raw["rolls"], raw["recover"]
    if type(rolls) is not int or rolls < 1 or type(recover) is not int or recover < 1:
        raise ValueError("death.rolls and death.recover must be whole numbers, at least 1")
    for key in ("rally_skill", "heal_skill"):
        if raw[key] not in skills:
            raise ValueError(f"death.{key} must come from the skill list")
    injuries: list[Injury] = []
    for row in raw["injuries"]:
        up_to, days = row["up_to"], row.get("days")
        if type(up_to) is not int or up_to <= (injuries[-1].up_to if injuries else 0):
            raise ValueError("death.injuries rows must rise from an up_to of at least 1")
        bane = tuple(row.get("bane", []))
        if not all(a in attributes or a in skills for a in bane):
            raise ValueError("an injury's bane must name attributes or skills")
        loss, play = row.get("loss", {}), row.get("play")
        if (
            not isinstance(loss, dict)
            or (loss and days is not None)
            or any(
                key not in (*attributes, *skills, "max_hp", "max_wp") or type(n) is not int or n < 1
                for key, n in loss.items()
            )
        ):
            raise ValueError(
                "injury loss must reduce attributes, maxima or skills on a lasting injury"
            )
        hurt, movement = row.get("hurt"), row.get("movement")
        if hurt is not None and not bane:
            raise ValueError("an injury that hurts needs the bane attributes it hurts on")
        if (
            movement is not None
            and movement != "half"
            and not (type(movement) is int and movement >= 1)
        ):
            raise ValueError('injury movement is "half" or whole meters lost')
        flags = {k: row.get(k, False) for k in ("one_hand", "nightmares", "weakness")}
        if any(type(v) is not bool for v in flags.values()):
            raise ValueError("injury one_hand, nightmares and weakness are true or false")
        if flags["weakness"] and days is not None:
            raise ValueError("an injury that gives a weakness is lasting")
        injuries.append(
            Injury(
                up_to,
                _text(row["text"], "injury"),
                None if days is None else _dice_pair(days, "injury days"),
                bane,
                loss,
                None if play is None else _text(play, "injury play"),
                None if hurt is None else _dice_pair(hurt, "injury hurt"),
                movement,
                **flags,
            )
        )
    if not injuries or injuries[-1].up_to < SIDES:
        raise ValueError(f"death.injuries must cover every roll up to {SIDES}")
    bandage = raw.get("bandage")
    if bandage is not None and not (isinstance(bandage, str) and bandage.strip()):
        raise ValueError("death.bandage must name an item")
    return Death(rolls, recover, raw["rally_skill"], raw["heal_skill"], tuple(injuries), bandage)


def _npc(raw: dict[str, Any] | None, skills: dict[str, str]) -> NpcRules | None:
    """The numbers for non-player characters, if the pack has them."""
    if raw is None:
        return None
    attribute = raw["attribute"]
    if type(attribute) is not int or not 1 <= attribute <= SIDES:
        raise ValueError(f"npc.attribute must be a whole number from 1 to {SIDES}")
    rows: list[tuple[int, int]] = []
    for row in raw.get("from_bonus", []):
        die, value = row["die"], row["value"]
        if type(die) is not int or die < 0 or type(value) is not int or not 1 <= value <= SIDES:
            raise ValueError("npc.from_bonus rows need a die (0 for none) and a value")
        rows.append((die, value))
    evade = raw.get("monster_evade")
    if evade is not None and (type(evade) is not int or not 1 <= evade <= SIDES):
        raise ValueError(f"npc.monster_evade must be a whole number from 1 to {SIDES}")
    persuasion = raw.get("persuasion")
    if persuasion is not None and persuasion not in skills:
        raise ValueError("npc.persuasion must come from the skill list")
    return NpcRules(attribute, tuple(rows), evade, persuasion)


def _foe(
    kind: str,
    row: dict[str, Any],
    attributes: tuple[str, ...],
    skills: dict[str, str],
    weapons: dict[str, Weapon],
    armor: dict[str, Armor],
    helmets: dict[str, Armor],
    top: int,
    conditions: dict[str, str],
) -> FoeSheet:
    """A foe sheet, checked against the pack's own lists."""
    where = f"foe {kind}"
    creature = row["creature"]
    if creature not in FOE_CREATURES:
        raise ValueError(f"{where}: creature must be one of {', '.join(FOE_CREATURES)}")

    def whole(key: str, low: int, high: int | None = None) -> int | None:
        value = row.get(key)
        if value is not None and (
            type(value) is not int or value < low or (high is not None and value > high)
        ):
            raise ValueError(f"{where}: {key} must be a whole number of at least {low}")
        return value

    numbers = {"attributes": attributes, "skills": skills}
    sheet: dict[str, dict[str, int]] = {}
    for key, names in numbers.items():
        table = row.get(key, {})
        if not isinstance(table, dict) or not all(
            name in names and type(v) is int and 1 <= v <= top for name, v in table.items()
        ):
            raise ValueError(f"{where}: {key} must map known names to 1-{top}")
        sheet[key] = dict(table)
    gear: dict[str, str | None] = {}
    for key, table in (("weapon", weapons), ("armor", armor), ("helmet", helmets)):
        name = row.get(key)
        if name is not None and name not in table:
            raise ValueError(f"{where}: {key} {name!r} is not in the pack's list")
        gear[key] = name
    persuadable = row.get("persuadable")
    if persuadable is not None and persuadable not in (True, False, "bane"):
        raise ValueError(f"{where}: persuadable must be true, false or bane")
    sunlight = row.get("sunlight")
    if sunlight not in (None, *SUNLIGHT):
        raise ValueError(f"{where}: sunlight must be one of {', '.join(SUNLIGHT)}")
    flock = whole("flock", 2)
    regenerate = row.get("regenerate")
    peacekeeper = row.get("peacekeeper", False)
    never_breaks = row.get("never_breaks", False)
    leader = row.get("leader", False)
    if type(peacekeeper) is not bool or type(never_breaks) is not bool or type(leader) is not bool:
        raise ValueError(f"{where}: peacekeeper, never_breaks and leader must be booleans")
    aim = row.get("aim")
    if aim is not None and aim not in ("rob", "capture", "kill", "leave"):
        raise ValueError(f"{where}: aim must be rob, capture, kill or leave")
    words = {}
    for key in ("nature", "abilities", "spells"):
        items = row.get(key, [])
        if not isinstance(items, list):
            raise ValueError(f"{where}: {key} must be a list")
        words[key] = tuple(_text(item, f"{where} {key}") for item in items)
    hp = whole("hp", 1)
    if hp is None:
        raise ValueError(f"{where}: hp is required")
    rows = row.get("attacks")
    if (creature == "monster") != (rows is not None):
        raise ValueError(f"{where}: a monster, and only a monster, has an attacks table")
    attacks = ()
    if rows is not None:
        if not isinstance(rows, list) or len(rows) != MONSTER_ROWS:
            raise ValueError(f"{where}: attacks needs {MONSTER_ROWS} rows, in D6 order")
        attacks = tuple(
            _monster_attack(f"{where} attack {n}", r, conditions, attributes, skills)
            for n, r in enumerate(rows, 1)
        )
        if any(a.weapon for a in attacks) and gear["weapon"] is None:
            raise ValueError(f"{where}: a weapon row needs the sheet's weapon")
        if all(a.weapon for a in attacks):
            raise ValueError(f"{where}: some rows must work without the weapon")
    for key in ("resist", "immune", "harmed_by"):
        items = row.get(key, [])
        if not isinstance(items, list):
            raise ValueError(f"{where}: {key} must be a list of damage types")
        words[key] = tuple(_text(item, f"{where} {key}") for item in items)
    size = row.get("size")
    fly, airborne = whole("fly", 1), _flag(row, "airborne", where)
    if airborne and fly is None:
        raise ValueError(f"{where}: an airborne foe needs fly movement")
    return FoeSheet(
        attacks=attacks,
        natural_armor=whole("natural_armor", 0) or 0,
        ferocity=whole("ferocity", 1),
        size=None if size is None else _text(size, f"{where} size"),
        creature=creature,
        hp=hp,
        wp=whole("wp", 1),
        attributes=sheet["attributes"],
        skills=sheet["skills"],
        damage_bonus=whole("damage_bonus", 0) or 0,
        movement=whole("movement", 0),
        persuadable=persuadable,
        fearless=_flag(row, "fearless", where),
        regenerate=None if regenerate is None else _dice_pair(regenerate, f"{where} regenerate"),
        flock=flock,
        cowardly=_flag(row, "cowardly", where),
        returns=_flag(row, "returns", where),
        fly=fly,
        airborne=airborne,
        swim=_flag(row, "swim", where),
        dark_blind=_flag(row, "dark_blind", where),
        high_spot=None
        if row.get("high_spot") is None
        else _dice_pair(row["high_spot"], f"{where} high_spot"),
        sunlight=sunlight,
        peacekeeper=peacekeeper,
        never_breaks=never_breaks,
        leader=leader,
        aim=aim,
        **gear,
        **words,
    )


ROW_FIELDS = {
    "text",
    "damage",
    "type",
    "effect",
    "condition",
    "push",
    "parry",
    "dodge",
    "ignore_armor",
    "area",
    "poison",
    "disease",
    "target",
    "targets",
    "strikes",
    "thrown",
    "weapon",
    "weapon_times",
    "prone_damage",
    "drain",
    "fear_bane",
    "magic",
    "escape",
    "escape_bane",
    "avoid",
    "hold_damage",
    "lift",
    "lift_extra",
    "drop_now",
    "chill",
    "curses",
    "reach",
}


def _monster_attack(
    where: str,
    row: object,
    conditions: dict[str, str],
    attributes: tuple[str, ...],
    skills: dict[str, str],
) -> MonsterAttack:
    if not isinstance(row, dict) or set(row) - ROW_FIELDS:
        raise ValueError(f"{where}: unknown fields")
    effect = row.get("effect", "none")
    if effect not in MONSTER_EFFECTS:
        raise ValueError(f"{where}: effect must be one of {', '.join(MONSTER_EFFECTS)}")
    for key in ("poison", "disease"):
        value = row.get(key)
        if value is not None and (effect != key or not isinstance(value, str)):
            raise ValueError(f"{where}: only a {key} row names a {key}")
        if effect == key and value is None:
            raise ValueError(f"{where}: a {key} row names a {key}")
    condition = row.get("condition")
    if effect == "condition" and condition is None:
        raise ValueError(f"{where}: a condition row names a condition")
    if condition is not None and condition not in (*conditions, ANY_CONDITION):
        raise ValueError(f"{where}: a condition row names one of the pack's conditions, or any")
    push = row.get("push", 0)
    if type(push) is not int or push < 0 or (effect == "push") != (push > 0):
        raise ValueError(f"{where}: a push row gives the meters as push")
    damage = row.get("damage")
    kind = row.get("type")
    parry = row.get("parry", False)
    if parry not in (True, False, "shield"):
        raise ValueError(f"{where}: parry must be true, false or shield")
    target = row.get("target")
    if target is not None and target not in (*attributes, "metal"):
        raise ValueError(f"{where}: target must be an attribute or metal")
    targets = row.get("targets", 1)
    if type(targets) is not int or targets < 1:
        raise ValueError(f"{where}: targets must be a whole number of at least 1")
    if targets > 1 and (row.get("area") or target is not None):
        raise ValueError(f"{where}: targets doesn't go with area or target")
    times = row.get("weapon_times", 1)
    if type(times) is not int or times < 1 or (times > 1 and not row.get("weapon")):
        raise ValueError(f"{where}: weapon_times needs a weapon row")
    thrown = row.get("thrown")
    if thrown is not None and (damage is not None or row.get("weapon")):
        raise ValueError(f"{where}: a thrown row's damage is the meters it throws")

    rolls = (*attributes, *skills)
    for key in ("escape", "avoid"):
        if row.get(key) is not None and (effect != "held" or row[key] not in rolls):
            raise ValueError(f"{where}: {key} names an attribute or skill on a held row")
    if effect == "held" and row.get("escape") is None:
        raise ValueError(f"{where}: a held row names the escape roll")
    if (effect == "carry") != (row.get("lift") is not None):
        raise ValueError(f"{where}: a carry row, and only a carry row, gives lift dice")
    curses = row.get("curses", [])
    if not isinstance(curses, list) or (effect == "curse") != bool(curses):
        raise ValueError(f"{where}: a curse row, and only a curse row, lists its curses")
    reach = row.get("reach", 0)
    if type(reach) is not int or reach < 0:
        raise ValueError(f"{where}: reach must be a whole number of meters")
    extra = row.get("lift_extra", 0)
    if type(extra) is not int or extra < 0:
        raise ValueError(f"{where}: lift_extra must be a whole number")

    def dice(key: str) -> tuple[int, int] | None:
        value = row.get(key)
        return None if value is None else _dice_pair(value, f"{where} {key}")

    return MonsterAttack(
        text=_text(row.get("text"), f"{where} text"),
        damage=dice("damage"),
        type=None if kind is None else _text(kind, f"{where} type"),
        effect=effect,
        condition=condition,
        push=push,
        parry=parry is not False,
        shield_only=parry == "shield",
        dodge=_flag({"dodge": row.get("dodge", True)}, "dodge", where),
        ignore_armor=_flag(row, "ignore_armor", where),
        area=_flag(row, "area", where),
        poison=row.get("poison"),
        disease=row.get("disease"),
        target=target,
        targets=targets,
        strikes=dice("strikes"),
        thrown=dice("thrown"),
        weapon=_flag(row, "weapon", where),
        weapon_times=times,
        prone_damage=dice("prone_damage"),
        drain=_flag(row, "drain", where),
        fear_bane=_flag(row, "fear_bane", where),
        magic=_flag(row, "magic", where),
        escape=row.get("escape"),
        escape_bane=_flag(row, "escape_bane", where),
        avoid=row.get("avoid"),
        hold_damage=dice("hold_damage"),
        lift=dice("lift"),
        lift_extra=extra,
        drop_now=_flag(row, "drop_now", where),
        chill=_flag(row, "chill", where),
        reach=reach,
        curses=tuple(
            parse_curse(c, f"{where} curse {i}", conditions) for i, c in enumerate(curses, 1)
        ),
    )


def _sunlight(raw: Any, foes: dict[str, FoeSheet]) -> tuple[int, int] | None:
    """``[sunlight] damage``, needed once a foe sheet names ``sunlight`` (D-109)."""
    if raw is None:
        if any(f.sunlight for f in foes.values()):
            raise ValueError("a foe sheet with sunlight needs [sunlight] damage")
        return None
    if not isinstance(raw, dict):
        raise ValueError("sunlight must be a table")
    return _dice_pair(raw.get("damage"), "sunlight.damage")


def _checked_disease(rules: DiseaseRules | None, foes: dict[str, FoeSheet]) -> DiseaseRules | None:
    """A monster row's disease must be one of the pack's diseases (D-107)."""
    named = {a.disease for f in foes.values() for a in f.attacks if a.disease}
    if named and (rules is None or named - set(rules.diseases)):
        raise ValueError("an attack's disease must be one of the pack's diseases")
    return rules


def _text(value: object, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{where}: expected a non-empty text")
    return value.strip()
