"""Conditions and what a hit does besides damage, for d20_dr (D-122, issue #482).

- ``[conditions.<name>]`` in the pack: ``text``; ``skip_turn`` (can't act while it lasts);
  ``dr`` (added to every test); ``sick`` (costs HP each morning instead of healing);
  ``escape`` (``{ability, dr}``: an ``escape`` action ends it). For fights:
  ``attack_dr`` (added to the DR of their attacks; below 0 helps), ``hard_to_hit``
  (added to the DR of attacks on them and taken off their defence DR; below 0 makes
  them easier to hit), ``damage`` (added to what their attacks deal), ``soak`` (dice
  taken off each hit on them, on top of armor), ``fixed_dr`` (they attack and defend
  at this DR), ``fragile`` (it ends when they attack or are hurt), ``attacks`` (how
  many attacks they make in a turn), ``no_move`` (they can't walk on a fight board),
  ``hurts`` (dice of HP lost at the start of each of their turns in a fight, armor or not),
  ``armor`` (added to their armor tier), ``melee_dr`` (added to the DR of their attacks in
  melee), ``fight_only`` (it ends with the fight), ``kills`` (whoever still has it when
  its rounds are over dies) and ``fumble_ends`` (a natural 1 in an attack or defence by or
  against them ends it, and gives them that condition for a round). ``around`` (such as a
  light they carry): its ``attack_dr`` counts for every attack where they are. ``does`` is what it
  changes in a few words, for when a prayer or spell gives it. A negative ``dr``
  makes every test easier.
- An ``on_hit`` row on a weapon or a foe's attack: the one hit tests ``ability`` against
  ``dr`` (a creature rolls a plain d20) or suffers ``condition`` (for ``rounds``, or until
  cured) and/or extra ``damage``. ``one_in`` makes it happen only that often. ``text`` is
  the book's wording.
- A foe may ``rise`` again when brought down (``chance`` in ``sides``, back with ``hp``),
  and may ``terrify`` (each player character tests ``ability`` against ``dr`` when the
  fight starts, or suffers ``condition``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from aigm.dice import Dice
from aigm.ruleset import JSON
from aigm.rulesets.d20_dr.rolls import Roll, roll_of

ABILITY_IDS = ("strength", "agility", "presence", "toughness", "spirit")


@dataclass(frozen=True)
class Condition:
    name: str
    text: str = ""
    skip_turn: bool = False
    dr: int = 0
    sick: bool = False
    escape: tuple[str, int] | None = None
    attack_dr: int = 0
    hard_to_hit: int = 0
    damage: int = 0
    soak: Roll | None = None
    fixed_dr: int = 0
    fragile: bool = False
    attacks: int = 0
    fight_only: bool = False
    no_move: bool = False
    hurts: Roll | None = None
    armor: int = 0
    melee_dr: int = 0
    kills: bool = False
    fumble_ends: str = ""
    does: str = ""
    around: bool = False


@dataclass(frozen=True)
class OnHit:
    """A test the one hit must pass, or what befalls them."""

    ability: str = ""
    dr: int = 0
    condition: str = ""
    rounds: Roll | None = None
    damage: Roll | None = None
    text: str = ""
    one_in: int = 1


@dataclass(frozen=True)
class Rise:
    chance: int
    sides: int
    hp: Roll
    text: str = ""


def read_conditions(data: dict[str, Any]) -> dict[str, Condition]:
    out = {}
    for name, row in data.get("conditions", {}).items():
        escape = row.get("escape")
        if escape is not None:
            if escape.get("ability") not in ABILITY_IDS or type(escape.get("dr")) is not int:
                raise ValueError(f"conditions.{name}.escape needs an ability and a dr")
            escape = (escape["ability"], escape["dr"])
        keys = ("dr", "attack_dr", "hard_to_hit", "damage", "fixed_dr", "attacks", "armor")
        keys += ("melee_dr",)
        numbers = {k: row.get(k, 0) for k in keys}
        if (
            any(type(v) is not int for v in numbers.values())
            or min(numbers["fixed_dr"], numbers["attacks"]) < 0
        ):
            raise ValueError(f"conditions.{name}: {', '.join(keys)} are whole numbers")
        soak = roll_of(row["soak"], f"conditions.{name}.soak") if "soak" in row else None
        out[name] = Condition(
            name,
            str(row.get("text", "")),
            row.get("skip_turn") is True,
            sick=row.get("sick") is True,
            escape=escape,
            soak=soak,
            fragile=row.get("fragile") is True,
            fight_only=row.get("fight_only") is True,
            no_move=row.get("no_move") is True,
            kills=row.get("kills") is True,
            does=str(row.get("does", "")),
            around=row.get("around") is True,
            fumble_ends=str(row.get("fumble_ends", "")),
            hurts=roll_of(row["hurts"], f"conditions.{name}.hurts") if "hurts" in row else None,
            **numbers,
        )
    if wrong := [n for n, c in out.items() if c.fumble_ends and c.fumble_ends not in out]:
        raise ValueError(f"conditions.{wrong[0]}.fumble_ends: unknown condition")
    return out


def read_on_hit(row: object, where: str, conditions: dict[str, Condition]) -> OnHit | None:
    if row is None:
        return None
    if not isinstance(row, dict):
        raise ValueError(f"{where}.on_hit must be a table")
    ability = row.get("ability", "")
    if ability and ability not in ABILITY_IDS:
        raise ValueError(f"{where}.on_hit: unknown ability {ability!r}")
    condition = row.get("condition", "")
    if condition and condition not in conditions:
        raise ValueError(f"{where}.on_hit: unknown condition {condition!r}")
    dr = row.get("dr", 0)
    if ability and (type(dr) is not int or dr < 1):
        raise ValueError(f"{where}.on_hit needs a dr with its ability")
    one_in = row.get("one_in", 1)
    if type(one_in) is not int or one_in < 1:
        raise ValueError(f"{where}.on_hit: one_in must be a whole number >= 1")
    return OnHit(
        ability=ability,
        dr=dr if type(dr) is int else 0,
        condition=condition,
        rounds=roll_of(row["rounds"], f"{where}.on_hit.rounds") if "rounds" in row else None,
        damage=roll_of(row["damage"], f"{where}.on_hit.damage") if "damage" in row else None,
        text=str(row.get("text", "")),
        one_in=one_in,
    )


def read_rise(row: object, where: str) -> Rise | None:
    if row is None:
        return None
    if not isinstance(row, dict) or type(row.get("chance")) is not int:
        raise ValueError(f"{where}.rise needs a chance")
    sides = row.get("sides", 6)
    if type(sides) is not int or not 1 <= row["chance"] <= sides:
        raise ValueError(f"{where}.rise: chance must be 1 to sides")
    return Rise(
        row["chance"],
        sides,
        roll_of(row.get("hp", 1), f"{where}.rise.hp"),
        str(row.get("text", "")),
    )


def on_hit_json(hit: OnHit | None) -> JSON | None:
    """An on-hit row as kept on a foe's sheet."""
    if hit is None:
        return None
    out: JSON = {}
    for key in ("ability", "dr", "condition", "text"):
        if getattr(hit, key):
            out[key] = getattr(hit, key)
    if hit.one_in > 1:
        out["one_in"] = hit.one_in
    if hit.rounds is not None:
        out["rounds"] = str(hit.rounds)
    if hit.damage is not None:
        out["damage"] = str(hit.damage)
    return out


def on_hit_from(row: object, conditions: dict[str, Condition]) -> OnHit | None:
    """An on-hit row read back from a sheet; ``None`` when it doesn't fit."""
    try:
        return read_on_hit(row, "sheet", conditions)
    except (ValueError, TypeError, KeyError):
        return None


def active(char: JSON, clock: int) -> list[str]:
    """The conditions a character has now: lasting ones and timed ones not yet over."""
    names = [c for c in char.get("conditions") or () if isinstance(c, str)]
    timed = char.get("effects")
    if isinstance(timed, dict):
        names += [n for n, until in timed.items() if type(until) is int and clock < until]
    return names


def roll_value(dice: Dice, spec: Roll, label: str) -> int:
    if not spec.count:
        return spec.bonus
    return sum(dice.roll(spec.count, spec.sides, label=label)) + spec.bonus
