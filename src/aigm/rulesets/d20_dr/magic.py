"""Relics, rituals and mishaps as a d20_dr pack gives them (D-122, issue #486).

- ``[magic]``: ``dr`` (the Spirit test), ``stun`` (the condition a failed relic test
  gives, for one round), ``fumble_hp`` (dice lost when a relic is used up on a 1),
  ``casts`` (dice rolled each day, plus Spirit, for the day's rituals), ``armor`` (the
  heaviest armor tier magic works in), ``armor_by_class`` (classes that may wear more),
  ``no_rituals`` (classes that can't cast rituals) and ``metal`` (carried items or
  weapons that stop rituals and relics).
- ``[relics.<name>]``: a relic, carried as an item of that name; ``once`` when one use
  spends it. A ``passive`` relic (``revive`` only) is never used: when its carrier dies
  it is gone, and they come back with 1 HP the next round.
- ``[rituals.<name>]``: a ritual a character can learn.
- ``[[mishaps]]``: the table rolled when a ritual fails, one row per number.
- ``[prayers.<name>]``: a prayer a class may know (``prayers`` on the class). ``[magic]``
  ``prayer_uses`` (dice, plus Spirit) is how many prayers a day, new at dawn. A prayer
  takes the action and needs no roll, unless it gives ``dr``: a Spirit test against it.
- ``[spells.<name>]``: ``ranks``, one effect row per rank (rank 1 first). ``[magic]``
  ``spell_casts`` (dice, plus Spirit) is how many spells before sunset. Cast as prayers.
- ``[powers.<name>]``: a power a feature gives (the feature's ``powers``), used as an
  action. ``per`` (``night``, ``hour`` or ``day``) limits it to once in that time; powers
  with the same ``group`` share the limit. ``dr`` is a Spirit test, as for prayers.
  ``feeds``: using it counts as the day's meal for a feature with ``hunger``; ``soaks``:
  using it counts as the day's seawater for a feature that ``dries_out``. ``close``: only on
  someone they can touch. ``item``: a carried thing it uses up. ``refill``: things to drink
  that give a used-up power back at once. ``again``: the dice in place of ``roll`` once its
  feature was taken twice. ``button``: what its button in a fight says (none without it).

Each relic, ritual and mishap does one thing (``effect``), with its numbers:

- ``note``: only its words, with ``roll`` (and ``unit``) rolled for how long or how many.
- ``harm``: each target loses ``roll`` HP, armor ignored; ``save`` (a DR) and
  ``save_ability`` let a target test to avoid it.
- ``heal``: each target regains ``roll`` HP.
- ``condition``: each target gets ``condition`` for ``roll`` ``unit`` (or for good);
  ``save`` as for harm.
- ``lift``: each target's ``condition`` ends.
- ``revive``: a dead target comes back with 1 HP.
- ``temp_hp``: each target gains ``roll`` HP that are lost first, before their own.
- ``boost``: each target's ``abilities`` rise by ``amount`` for ``roll`` ``unit``.
- ``self_harm``: the caster loses ``roll`` HP.
- ``forget``: the caster forgets the ritual just cast.
- ``learn``: the caster learns a random ritual it doesn't know.
- ``raise``: the caster's ``ability`` rises by ``amount`` for good.
- ``supply``: ``roll`` of ``item`` made from one dead animal, once for each animal.
- ``summon``: ``roll`` (or one) creatures of the pack's ``foe`` kind come to the caster's
  side until the next dawn. They take orders as the caster's companions and attack with
  their sheet's first attack.
- ``sway``: each target's reaction to the party rises ``amount`` levels, or is rolled anew
  without one. At the top level already they get ``condition`` for ``roll`` ``unit``.
- ``weather``: the weather obeys the caster for ``roll`` ``unit``. The ships there sail
  ``amount`` faster or slower, as the caster asks.
- ``call``: a ship of the kind ``foe`` (such as a sea monster) rises near the party's.
- ``wind``: in a sea fight the wind turns to blow from the side the caster asks for.
- ``aid`` (a prayer only, D-370): said after a roll, without an action. ``roll`` is added to
  any test or attack by a hero there, or a negative ``amount`` lowers the DR of one defence.

``spirit = true`` adds the caster's Spirit to ``roll``. ``target`` is ``self``, ``one``
(the default), ``many`` (up to ``most``, or to the dice ``count``, plus Spirit with
``count_spirit``, rolled when it works), ``foes`` (every foe of the fight going on) or
``random`` (anyone here but the caster, by a roll). ``met``: the target may be anyone the party has
met, wherever they are. ``rebound``: a ``harm`` ritual that fails hits its caster, with no
mishap. ``dusk``: what a ``summon`` brings leaves at sunset, not at dawn.

For a prayer or spell with a ``dr`` (D-368): ``dr_hurt`` is the DR against someone already
hurt; ``passed`` and ``failed`` are what is true after the test when the effect comes either
way;
``tries`` is for how many rounds a failed one may be tried again without a new use. On a
natural 20 ``crit`` dice hit a foe, or a ``revive`` with ``whole`` gives back every HP. On a
natural 1 ``backlash`` dice hit the caster, or the dead rise as a foe of the kind
``rises_as``. ``foe_condition`` is what a foe gets in place of ``condition``; ``living``
keeps the undead out; ``within`` is how many rounds after a death a ``revive`` still works.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from typing import Any

from aigm.rulesets.d20_dr.effects import ABILITY_IDS
from aigm.rulesets.d20_dr.rolls import Roll, roll_of

KINDS = (
    "note",
    "harm",
    "heal",
    "condition",
    "lift",
    "revive",
    "temp_hp",
    "boost",
    "self_harm",
    "forget",
    "learn",
    "raise",
    "summon",
    "supply",
    "wind",
    "aid",
    "sway",
    "weather",
    "call",
)
UNITS = {"rounds": 1, "minutes": 10, "ten minutes": 100, "hours": 600, "days": 14_400}
TARGETS = ("self", "one", "many", "foes", "random")
PERIODS = ("", "night", "hour", "day")
SELF_KINDS = ("self_harm", "forget", "learn", "raise", "summon", "wind", "aid", "weather", "call")


@dataclass(frozen=True)
class Effect:
    name: str
    effect: str
    text: str = ""
    roll: Roll | None = None
    spirit: bool = False
    unit: str = "rounds"
    save: int = 0
    save_ability: str = ""
    condition: str = ""
    ability: str = ""
    amount: int = 0
    target: str = "one"
    once: bool = False
    passive: bool = False
    dr: int = 0
    abilities: tuple[str, ...] = ()
    foe: str = ""
    per: str = ""
    group: str = ""
    feeds: bool = False
    soaks: bool = False
    close: bool = False
    item: str = ""
    refill: tuple[str, ...] = ()
    again: Roll | None = None
    button: str = ""
    most: int = 0
    dr_hurt: int = 0
    passed: str = ""
    failed: str = ""
    tries: int = 0
    crit: Roll | None = None
    whole: bool = False
    backlash: Roll | None = None
    rises_as: str = ""
    foe_condition: str = ""
    living: bool = False
    within: int = 0
    count: Roll | None = None
    count_spirit: bool = False
    met: bool = False
    rebound: bool = False
    dusk: bool = False

    @property
    def needs_targets(self) -> bool:
        return self.target != "self" and self.effect not in SELF_KINDS + ("note",)


@dataclass(frozen=True)
class Magic:
    dr: int = 12
    stun: str = ""
    fumble_hp: Roll = Roll(1, 2)
    casts: Roll = Roll(1, 4)
    armor: int = 1
    armor_by_class: tuple[tuple[str, int], ...] = ()
    no_rituals: tuple[str, ...] = ()
    metal: tuple[str, ...] = ()
    relics: Mapping[str, Effect] = field(default_factory=dict)
    rituals: Mapping[str, Effect] = field(default_factory=dict)
    mishaps: tuple[Effect, ...] = ()
    prayers: Mapping[str, Effect] = field(default_factory=dict)
    prayer_uses: Roll = Roll(1, 2)
    spells: Mapping[str, tuple[Effect, ...]] = field(default_factory=dict)
    spell_casts: Roll = Roll(1, 2)
    powers: Mapping[str, Effect] = field(default_factory=dict)

    def armor_for(self, klass: object) -> int:
        return dict(self.armor_by_class).get(str(klass), self.armor)


def _effect(
    name: str, row: object, where: str, conditions: Mapping[str, Any], foes: Collection[str]
) -> Effect:
    if not isinstance(row, dict) or row.get("effect") not in KINDS:
        raise ValueError(f"{where}.effect must be one of {', '.join(KINDS)}")
    unit, target = row.get("unit", "rounds"), row.get("target", "one")
    if unit not in UNITS or target not in TARGETS:
        raise ValueError(f"{where}: unit is one of {', '.join(UNITS)}; target {TARGETS}")
    condition, ability = str(row.get("condition", "")), str(row.get("ability", ""))
    needed = row["effect"] in ("condition", "lift") or (row["effect"] == "sway" and condition)
    if needed and condition not in conditions:
        raise ValueError(f"{where}: unknown condition {condition!r}")
    if (row["effect"] == "raise" or row.get("save_ability")) and (
        (ability or row.get("save_ability")) not in ABILITY_IDS
    ):
        raise ValueError(f"{where}: unknown ability")
    abilities = row.get("abilities", [])
    if not isinstance(abilities, list) or any(a not in ABILITY_IDS for a in abilities):
        raise ValueError(f"{where}.abilities: a list of abilities")
    refill = row.get("refill", [])
    if not isinstance(refill, list) or (row["effect"] == "supply" and not row.get("item")):
        raise ValueError(f"{where}: refill is a list of items, and supply needs an item")
    foe, rises_as = str(row.get("foe", "")), str(row.get("rises_as", ""))
    foe_condition = str(row.get("foe_condition", ""))
    if (rises_as and rises_as not in foes) or (foe_condition and foe_condition not in conditions):
        raise ValueError(f"{where}: rises_as is a foe kind and foe_condition a condition")
    if row["effect"] == "summon" and foe not in foes:
        raise ValueError(f"{where}: summon needs a foe kind from [foes], not {foe!r}")
    if row["effect"] == "harm" and target == "random":  # it may pick someone with no HP yet
        raise ValueError(f"{where}: harm needs a target the caster names")
    if row["effect"] == "aid":
        shift = row.get("amount", 0)
        if not where.startswith("prayers.") or ("roll" in row) == (shift != 0):
            raise ValueError(f"{where}: an aid is a prayer with either a roll or an amount")
        if type(shift) is int and shift > 0:
            raise ValueError(f"{where}: an aid's amount lowers a DR, so it is below 0")
    if row["effect"] == "boost" and (not abilities or "roll" not in row):
        raise ValueError(f"{where}: a boost needs abilities and a roll for how long")
    if row.get("per", "") not in PERIODS:
        raise ValueError(f"{where}.per is one of {', '.join(p for p in PERIODS if p)}")
    counts = ("save", "amount", "dr", "most", "dr_hurt", "tries", "within")
    numbers = {k: row.get(k, 0) for k in counts}
    yes = ("spirit", "once", "passive", "feeds", "soaks", "close", "whole", "living")
    yes += ("count_spirit", "met", "rebound", "dusk")
    flags = {k: row.get(k, False) for k in yes}
    if any(type(v) is not int for v in numbers.values()) or any(
        type(v) is not bool for v in flags.values()
    ):
        raise ValueError(
            f"{where}: {', '.join(counts)} are whole numbers; {', '.join(yes)} are flags"
        )
    if flags["passive"] and row["effect"] != "revive":
        raise ValueError(f"{where}: only a revive relic can be passive")
    if flags["rebound"] and (row["effect"] != "harm" or not where.startswith("rituals.")):
        raise ValueError(f"{where}: only a harm ritual can rebound")
    if "count" in row and target != "many":
        raise ValueError(f"{where}: count is for an effect with many targets")
    if row["effect"] == "weather" and "roll" not in row:
        raise ValueError(f"{where}: weather needs a roll for how long")
    return Effect(
        name,
        row["effect"],
        str(row.get("text", "")),
        roll_of(row["roll"], f"{where}.roll") if "roll" in row else None,
        unit=unit,
        save_ability=str(row.get("save_ability", "")),
        condition=condition,
        ability=ability,
        target=target,
        abilities=tuple(abilities),
        foe=foe,
        per=str(row.get("per", "")),
        group=str(row.get("group", "")),
        item=str(row.get("item", "")),
        refill=tuple(str(r) for r in refill),
        again=roll_of(row["again"], f"{where}.again") if "again" in row else None,
        button=str(row.get("button", "")),
        passed=str(row.get("passed", "")),
        failed=str(row.get("failed", "")),
        crit=roll_of(row["crit"], f"{where}.crit") if "crit" in row else None,
        backlash=roll_of(row["backlash"], f"{where}.backlash") if "backlash" in row else None,
        rises_as=rises_as,
        foe_condition=foe_condition,
        count=roll_of(row["count"], f"{where}.count") if "count" in row else None,
        **numbers,
        **flags,
    )


def read(
    data: Mapping[str, Any], conditions: Mapping[str, Any], foes: Collection[str] = ()
) -> Magic | None:
    raw = data.get("magic")
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError("magic must be a table")
    for key in ("dr", "armor"):
        if type(raw.get(key, 0)) is not int:
            raise ValueError(f"magic.{key} must be a whole number")
    stun = str(raw.get("stun", ""))
    if stun and stun not in conditions:
        raise ValueError(f"magic.stun: unknown condition {stun!r}")
    by_class = raw.get("armor_by_class", {})
    if not isinstance(by_class, dict) or any(type(v) is not int for v in by_class.values()):
        raise ValueError("magic.armor_by_class gives an armor tier by class")
    lists = {k: raw.get(k, []) for k in ("no_rituals", "metal")}
    if any(
        not isinstance(v, list) or not all(isinstance(x, str) for x in v) for v in lists.values()
    ):
        raise ValueError("magic.no_rituals and magic.metal are lists of names")
    for table in ("relics", "rituals", "mishaps", "prayers", "powers"):
        rows = data.get(table, {})
        for row in rows.values() if isinstance(rows, dict) else rows:
            if row.get("effect") == "call" and row.get("foe") not in data.get("ships", {}):
                raise ValueError(f"{table}: call needs a foe from [ships], not {row.get('foe')!r}")
    return Magic(
        dr=raw.get("dr", 12),
        stun=stun,
        fumble_hp=roll_of(raw.get("fumble_hp", "d2"), "magic.fumble_hp"),
        casts=roll_of(raw.get("casts", "d4"), "magic.casts"),
        armor=raw.get("armor", 1),
        armor_by_class=tuple(by_class.items()),
        no_rituals=tuple(lists["no_rituals"]),
        metal=tuple(lists["metal"]),
        relics={
            n: _effect(n, r, f"relics.{n}", conditions, foes)
            for n, r in data.get("relics", {}).items()
        },
        rituals={
            n: _effect(n, r, f"rituals.{n}", conditions, foes)
            for n, r in data.get("rituals", {}).items()
        },
        mishaps=tuple(
            _effect(f"Mishap {i + 1}", r, f"mishaps[{i}]", conditions, foes)
            for i, r in enumerate(data.get("mishaps", ()))
        ),
        prayers={
            n: _effect(n, r, f"prayers.{n}", conditions, foes)
            for n, r in data.get("prayers", {}).items()
        },
        prayer_uses=roll_of(raw.get("prayer_uses", "d2"), "magic.prayer_uses"),
        spells={n: _ranks(n, r, conditions, foes) for n, r in data.get("spells", {}).items()},
        spell_casts=roll_of(raw.get("spell_casts", "d2"), "magic.spell_casts"),
        powers={
            n: _effect(n, r, f"powers.{n}", conditions, foes)
            for n, r in data.get("powers", {}).items()
        },
    )


def _ranks(
    name: str, row: object, conditions: Mapping[str, Any], foes: Collection[str]
) -> tuple[Effect, ...]:
    ranks = row.get("ranks") if isinstance(row, dict) else None
    if not isinstance(ranks, list) or not ranks:
        raise ValueError(f"spells.{name}.ranks: one effect row per rank")
    return tuple(
        _effect(name, r, f"spells.{name}.ranks[{i}]", conditions, foes) for i, r in enumerate(ranks)
    )
