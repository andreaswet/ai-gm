"""Rules data packs for the d20_dr ruleset (D-122).

A pack is a folder with a ``rules.toml`` whose top-level ``ruleset`` is ``"d20_dr"``.
It gives the numbers code needs and, beside them, the book's own words (``text``), which
the game shows and narrates. Real packs live under ``AIGM_DATA_DIR``, never on GitHub;
the repo has only the made-up sample pack used by tests.

Tables:
- ``[abilities.<id>]`` for the five abilities: ``name`` and ``text``.
- ``[[difficulty]]``: the DR scale, ``dr`` and ``text``; ``normal_dr`` is the usual DR.
- ``[[scores]]``: a 3d6 total ``up_to`` and its ``modifier``; ``ability_range``: lowest
  and highest modifier.
- ``[rest]``: short and long rests, food, starving and sickness.
- ``unarmed``: the damage dice of a bare-handed blow.
- ``[treatment]``: items that stop bleeding and heal, their uses and what they cure.
- ``[carry]``: items carried without trouble and the DR penalty beyond.
- ``[[broken]]``: the d6 table rolled at exactly 0 HP; each row names an ``effect`` kind.
- ``[[reaction]]``: the 2d6 reaction table, ``up_to`` and ``text``.
- ``[morale]``: the d6 that decides flee or surrender.
- ``[danger.<word>]``: numbers for a foe with no sheet, by its danger word (D-033).
- ``[texts]``: more of the book's words by topic, given to the narrator.
- Weapons, armor, hats, guns and foe sheets: see :mod:`aigm.rulesets.d20_dr.gear`.
- ``[movement]``: land fights on a board, see :mod:`aigm.rulesets.d20_dr.ground`.
- ``[ships.<id>]``: ship types, see :mod:`aigm.rulesets.d20_dr.ships`.
- ``[sea]``: sea fights, see :mod:`aigm.rulesets.d20_dr.sea`.
- ``[magic]``, ``[relics]``, ``[rituals]``, ``[[mishaps]]``: see
  :mod:`aigm.rulesets.d20_dr.magic`.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from aigm.ruleset import DANGER_WORDS, RulesPackError
from aigm.rulesets.d20_dr.creation import Creation
from aigm.rulesets.d20_dr.creation import read as read_creation
from aigm.rulesets.d20_dr.features import Feature
from aigm.rulesets.d20_dr.features import read as read_features
from aigm.rulesets.d20_dr.gear import Gear
from aigm.rulesets.d20_dr.gear import read as read_gear
from aigm.rulesets.d20_dr.ground import Movement
from aigm.rulesets.d20_dr.ground import read as read_movement
from aigm.rulesets.d20_dr.levels import Levels
from aigm.rulesets.d20_dr.levels import read as read_levels
from aigm.rulesets.d20_dr.magic import Magic
from aigm.rulesets.d20_dr.magic import read as read_magic
from aigm.rulesets.d20_dr.rolls import Roll, roll_of
from aigm.rulesets.d20_dr.sea import Sea
from aigm.rulesets.d20_dr.sea import read as read_sea
from aigm.rulesets.d20_dr.ships import ShipType
from aigm.rulesets.d20_dr.ships import read as read_ships

RULESET_ID = "d20_dr"
ABILITIES = ("strength", "agility", "presence", "toughness", "spirit")
BROKEN_EFFECTS = ("dead", "bleeding", "injury", "limb", "out")


@dataclass(frozen=True)
class Ability:
    id: str
    name: str
    text: str


@dataclass(frozen=True)
class Difficulty:
    dr: int
    text: str


@dataclass(frozen=True)
class Rest:
    short_heal: Roll
    short_minutes: int
    long_heal: Roll
    long_hours: int
    text: str
    food: tuple[str, ...]
    """Items eaten on a long rest, the first carried one."""
    starving_after: int
    """Days without food after which each day costs HP."""
    starving_loss: Roll
    sick: tuple[str, ...]
    """Conditions that cost HP each morning instead of healing."""
    sick_loss: Roll


@dataclass(frozen=True)
class Carry:
    base: int
    over_dr: int
    most_times: int
    text: str


@dataclass(frozen=True)
class Treatment:
    items: tuple[str, ...]
    """Items that treat wounds, such as a kit; one is used up after its uses."""
    heal: Roll
    uses: int
    """Uses of one item, plus the user's Presence."""
    cures: tuple[str, ...]
    """Conditions it ends, besides bleeding at 0 HP."""
    text: str


@dataclass(frozen=True)
class BrokenRow:
    """One row of the 0-HP table. Which fields count depends on ``effect``:
    ``dead``; ``bleeding`` (dies in ``hours`` unless treated, tests at ``dr`` then
    ``last_dr``); ``injury`` (out ``out_hours``, ``ability`` changed by ``amount`` for
    ``days``); ``limb`` (``lasting`` rows by weight; out ``out_rounds``, then ``hp``);
    ``out`` (out ``out_rounds``, then ``hp`` and ``luck``)."""

    roll: int
    effect: str
    text: str
    hours: Roll | None = None
    dr: int = 0
    last_dr: int = 0
    out_rounds: Roll | None = None
    out_hours: int = 0
    ability: str = ""
    amount: int = 0
    days: Roll | None = None
    hp: Roll | None = None
    luck: Roll | None = None
    lasting: tuple[tuple[int, str], ...] = ()


@dataclass(frozen=True)
class Reaction:
    up_to: int
    text: str


@dataclass(frozen=True)
class Danger:
    hp: Roll
    morale: int | None
    armor: int
    """Armor tier, 0 to 3."""
    damage: Roll


@dataclass(frozen=True)
class RulesPack:
    name: str
    abilities: dict[str, Ability]
    difficulty: tuple[Difficulty, ...]
    normal_dr: int
    scores: tuple[tuple[int, int], ...]
    ability_range: tuple[int, int]
    unarmed: Roll
    rest: Rest
    treatment: Treatment
    carry: Carry
    broken: dict[int, BrokenRow]
    reaction: tuple[Reaction, ...]
    flee_up_to: int
    morale_text: str
    danger: dict[str, Danger]
    texts: dict[str, str]
    gear: Gear
    """Weapons, armor, hats, guns and foe sheets."""
    features: dict[str, Feature]
    """Class features and the numbers they change."""
    creation: Creation
    """Classes and the tables a new character rolls on."""
    ships: dict[str, ShipType] = field(default_factory=dict)
    """Ship types (D-123)."""
    sea: Sea | None = None
    """The sea-fight board, range, DR and sinking table (D-123); ``None`` without ships."""
    magic: Magic | None = None
    """Relics, rituals and mishaps (issue #486); ``None`` without them."""
    levels: Levels | None = None
    """Milestones and the rolls for getting better (issue #487); ``None`` without them."""
    movement: Movement | None = None
    """How far people walk and strike on a fight board; ``None``: fights have no board."""

    def modifier(self, total: int) -> int:
        """The ability modifier for a 3d6 (or best-of-4d6) total."""
        for up_to, modifier in self.scores:
            if total <= up_to:
                return modifier
        return self.scores[-1][1]

    def reaction_for(self, total: int) -> Reaction:
        return next((r for r in self.reaction if total <= r.up_to), self.reaction[-1])


def load_rules_pack(folder: Path) -> RulesPack:
    manifest = folder / "rules.toml"
    try:
        with manifest.open("rb") as file:
            data = tomllib.load(file)
    except FileNotFoundError as exc:
        raise RulesPackError(f"Rules pack {folder.name!r} is missing its rules.toml.") from exc
    except (OSError, ValueError) as exc:
        raise RulesPackError(f"Rules pack {folder.name!r}: {exc}") from exc
    if data.get("ruleset") != RULESET_ID:
        raise RulesPackError(f"Rules pack {folder.name!r} is not made for {RULESET_ID}.")
    try:
        return parse(data)
    except KeyError as exc:
        raise RulesPackError(f"Rules pack {folder.name!r}: missing {exc}") from exc
    except (AttributeError, TypeError, ValueError) as exc:
        raise RulesPackError(f"Rules pack {folder.name!r}: {exc}") from exc


def _text(value: object, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{where} must be text")
    return value.strip()


def _int(value: object, where: str, low: int | None = None) -> int:
    if type(value) is not int or (low is not None and value < low):
        raise ValueError(f"{where} must be a whole number" + (f" >= {low}" if low else ""))
    return value


def _optional_roll(row: dict[str, Any], key: str, where: str) -> Roll | None:
    return roll_of(row[key], f"{where}.{key}") if key in row else None


def parse(data: dict[str, Any]) -> RulesPack:
    abilities = {}
    for ability in ABILITIES:
        row = data["abilities"][ability]
        abilities[ability] = Ability(ability, _text(row["name"], ability), row.get("text", ""))
    difficulty = tuple(
        Difficulty(_int(r["dr"], "difficulty.dr", 1), _text(r["text"], "difficulty.text"))
        for r in data["difficulty"]
    )
    normal_dr = _int(data["normal_dr"], "normal_dr", 1)
    scores = tuple(
        (_int(r["up_to"], "scores.up_to"), _int(r["modifier"], "scores.modifier"))
        for r in data["scores"]
    )
    if [s[0] for s in scores] != sorted(s[0] for s in scores) or not scores:
        raise ValueError("scores must rise")
    low, high = (_int(v, "ability_range") for v in data["ability_range"])
    rest = data["rest"]
    broken = {}
    for row in data["broken"]:
        parsed = _broken_row(row, abilities)
        broken[parsed.roll] = parsed
    if sorted(broken) != list(range(1, len(broken) + 1)):
        raise ValueError("broken rows must be numbered 1, 2, 3...")
    reaction = tuple(
        Reaction(_int(r["up_to"], "reaction.up_to"), _text(r["text"], "reaction.text"))
        for r in data["reaction"]
    )
    danger = {}
    for word in DANGER_WORDS:
        row = data["danger"][word]
        morale = row.get("morale")
        danger[word] = Danger(
            roll_of(row["hp"], f"danger.{word}.hp"),
            None if morale is None else _int(morale, f"danger.{word}.morale", 2),
            _armor(row.get("armor", 0), f"danger.{word}.armor"),
            roll_of(row["damage"], f"danger.{word}.damage"),
        )
    carry = data["carry"]
    treat = data["treatment"]
    gear = read_gear(data)
    features = read_features(data, set(gear.weapons), gear.conditions)
    creation = read_creation(
        data, set(gear.weapons), set(gear.armor), set(gear.hats), set(features)
    )
    magic = _powers_known(features, read_magic(data, gear.conditions, gear.foes))
    _heroes_fit(creation, magic, (low, high))
    return RulesPack(
        name=_text(data["name"], "name"),
        abilities=abilities,
        difficulty=difficulty,
        normal_dr=normal_dr,
        scores=scores,
        ability_range=(low, high),
        unarmed=roll_of(data["unarmed"], "unarmed"),
        treatment=Treatment(
            items=tuple(_text(i, "treatment.items") for i in treat["items"]),
            heal=roll_of(treat["heal"], "treatment.heal"),
            uses=_int(treat["uses"], "treatment.uses", 1),
            cures=tuple(_text(c, "treatment.cures") for c in treat["cures"]),
            text=treat.get("text", ""),
        ),
        rest=Rest(
            short_heal=roll_of(rest["short_heal"], "rest.short_heal"),
            short_minutes=_int(rest["short_minutes"], "rest.short_minutes", 1),
            long_heal=roll_of(rest["long_heal"], "rest.long_heal"),
            long_hours=_int(rest["long_hours"], "rest.long_hours", 1),
            text=rest.get("text", ""),
            food=tuple(_text(f, "rest.food") for f in rest["food"]),
            starving_after=_int(rest["starving_after"], "rest.starving_after", 0),
            starving_loss=roll_of(rest["starving_loss"], "rest.starving_loss"),
            sick=tuple(_text(s, "rest.sick") for s in rest["sick"]),
            sick_loss=roll_of(rest["sick_loss"], "rest.sick_loss"),
        ),
        carry=Carry(
            _int(carry["base"], "carry.base", 0),
            _int(carry["over_dr"], "carry.over_dr", 0),
            _int(carry["most_times"], "carry.most_times", 1),
            carry.get("text", ""),
        ),
        broken=broken,
        reaction=reaction,
        flee_up_to=_int(data["morale"]["flee_up_to"], "morale.flee_up_to", 0),
        morale_text=data["morale"].get("text", ""),
        danger=danger,
        texts={_text(k, "texts"): _text(v, f"texts.{k}") for k, v in data.get("texts", {}).items()},
        gear=gear,
        features=features,
        creation=creation,
        ships=read_ships(data),
        sea=read_sea(data),
        magic=magic,
        levels=read_levels(data, creation.tables),
        movement=read_movement(data),
    )


def _powers_known(features: dict[str, Feature], magic: Magic | None) -> Magic | None:
    known = magic.powers if magic is not None else {}
    for feature in features.values():
        unknown = [p for p in feature.powers if p not in known]
        if unknown:
            raise ValueError(f"features.{feature.name}.powers: unknown {unknown}")
    return magic


def _heroes_fit(creation: Creation, magic: Magic | None, scores: tuple[int, int]) -> None:
    """A ready-made hero's abilities are in range, and the magic they know is in the pack."""
    for name, hero in creation.ready.items():
        where = f"creation.ready.{name}"
        if any(not scores[0] <= v <= scores[1] for v in hero.draft["abilities"].values()):
            raise ValueError(f"{where}.abilities must be from {scores[0]} to {scores[1]}")
        for kind in ("prayers", "rituals", "spells"):
            known = getattr(magic, kind) if magic is not None else {}
            unknown = [x for x in hero.draft["kit"][kind] if x not in known]
            if unknown:
                raise ValueError(f"{where}.{kind}: unknown {unknown}")


def _armor(value: object, where: str) -> int:
    tier = _int(value, where, 0)
    if tier > 3:
        raise ValueError(f"{where} must be a tier from 0 to 3")
    return tier


def _broken_row(row: dict[str, Any], abilities: dict[str, Ability]) -> BrokenRow:
    where = f"broken row {row.get('roll')}"
    effect = row["effect"]
    if effect not in BROKEN_EFFECTS:
        raise ValueError(f"{where}: effect must be one of {', '.join(BROKEN_EFFECTS)}")
    ability = row.get("ability", "")
    if ability and ability not in abilities:
        raise ValueError(f"{where}: unknown ability {ability!r}")
    lasting = tuple(
        (_int(r["weight"], f"{where}.lasting.weight", 1), _text(r["text"], f"{where}.lasting"))
        for r in row.get("lasting", [])
    )
    parsed = BrokenRow(
        roll=_int(row["roll"], f"{where}.roll", 1),
        effect=effect,
        text=_text(row["text"], f"{where}.text"),
        hours=_optional_roll(row, "hours", where),
        dr=_int(row.get("dr", 0), f"{where}.dr", 0),
        last_dr=_int(row.get("last_dr", 0), f"{where}.last_dr", 0),
        out_rounds=_optional_roll(row, "out_rounds", where),
        out_hours=_int(row.get("out_hours", 0), f"{where}.out_hours", 0),
        ability=ability,
        amount=_int(row.get("amount", 0), f"{where}.amount"),
        days=_optional_roll(row, "days", where),
        hp=_optional_roll(row, "hp", where),
        luck=_optional_roll(row, "luck", where),
        lasting=lasting,
    )
    needs = {
        "bleeding": ("hours",),
        "injury": ("days",),
        "limb": ("out_rounds", "hp"),
        "out": ("out_rounds", "hp"),
    }.get(effect, ())
    for key in needs:
        if getattr(parsed, key) is None:
            raise ValueError(f"{where}: a {effect} row needs {key}")
    if effect == "injury" and not ability:
        raise ValueError(f"{where}: an injury row needs ability")
    if effect == "limb" and not lasting:
        raise ValueError(f"{where}: a limb row needs lasting rows")
    return parsed
