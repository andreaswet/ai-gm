"""Class features with numbers code applies (D-122, issue #482).

A feature's words are the pack's; code only reads what it changes. ``[features.<name>]``:

- ``text``: what the feature says.
- ``dr``: DR shifts by situation: ``melee``, ``ranged``, ``defence`` or an ability id, such
  as ``{ melee = -2 }``.
- ``weapons``: the weapons the DR and damage changes need in hand (none = any).
- ``damage``: added to each hit the character deals.
- ``reload``: the actions a gun takes to reload with this feature.
- ``keeps_weapon``: a fumble drops the weapon instead of breaking it.
- ``most``: how many times the feature may be taken (default 1); each time stacks.
- ``powers``: names from ``[powers]`` the character may use as actions.
- ``no_rest_heal``: resting and treatment heal no HP (treatment still stops bleeding).
- ``hunger``: dice of HP lost at each dawn after a day without a power that ``feeds``.
- ``daily_luck``: dice rolled at each dawn for the character's luck.
- ``reform``: when damage kills the character, those damage dice are rolled again; at or
  under this number they come back with 1 HP instead.
- ``dawn_ritual``: at each dawn a random ritual comes to them, cast once with no Spirit
  test and no daily cast spent; if it is still unused at the next dawn they lose these
  dice of HP.
- ``surprise``: ``{dr, damage}`` for an attack on a foe who hasn't noticed them as a fight
  begins (D-357): a DR shift and dice of extra damage.
- ``about``: ``{subjects, dr, again}``: a DR shift to tests about these things, such as
  traps, and what each further time the feature is taken adds to it.
- ``ambush``: ``{ability, dr, again}``: before an attack on a foe who hasn't noticed them, a
  test that makes it a sure critical hit; failed, they attack as usual.
- ``leap``: ``{ability, dr, damage, again}``: an attack out of a leap, which rolls this
  ability against this DR in place of the weapon's and adds the damage.
- ``luck_back``: ``{card, again, jokers}``: each point of luck spent draws a card, and one
  this high gives it back. A joker rolls a d20 on ``jokers``, rows of ``{to}`` with ``add``
  or ``set`` for the luck, or ``dies``, and a ``text``.
- ``brew``: ``{item, servings, ability, dr, damage}``: servings brewed at each dawn; while
  one is left, a melee hit uses it, and the one hit tests or loses this HP too.
- ``cards``: ``{black, red}``: taken again, the feature draws a card. Each black one adds
  ``black`` to the DR of its surprise or brew, each red one takes the next dice from ``red``
  for its damage, and a joker does both (D-365).
- ``dries_out``: they die after 1 + Toughness days (at least 1) without using a power
  that ``soaks``.
- ``crit_from``: the lowest d20 that is a critical hit, attacking or defending.
- ``duel``: damage added to a hit in a fight of one against one.
- ``set_on``: a DR shift against someone an ally has struck at since their last turn.
- ``shot_before``: a DR shift against someone they have shot at in this fight; from the
  second time the feature is taken, ``shot_before_damage`` (dice) is added to the hit too.
- ``frenzy``: damage added for each foe they brought down in this fight, until ten rounds
  pass without one.
- ``unarmed``: the dice their bare hands deal, which never fumble.
- ``armor``: the armor tier they count as wearing when they wear less.
- ``morale``: a shift to the morale of foes close to them.
- ``attacks``: how many attacks a turn with ``weapons``, no more than they carry of the
  weapon in hand; with ``follow_up`` each hit makes the next attack hit as well.
- ``fight_start``: ``{ability, dr, fail, pass}``, a test as each fight starts; the
  condition named by ``fail`` or ``pass`` follows (one that ``fight_only`` ends with it).
  With ``surprise = true`` a pass takes the foes by surprise, or keeps them from doing so.
  Or ``{dice, even}``: dice rolled then, and the condition an even total gives.
- ``inspire``: dice rolled as each fight starts; each of the others may add the number to
  one roll of that fight (D-366).
- ``bayonet``: ``{damage, again}``: a blade on their gun, to strike with in the turn they
  reload it, and its dice once the feature was taken twice.
- ``gain``: ability ids with what each goes up by when the feature is first taken, and
  ``hp``, dice added to their max HP each time it is (D-367).
- ``immune``: conditions that never take hold of them.
- ``soak``: dice taken off each hit that armor would lessen, on top of any armor.
- ``night_pace``: the feet they walk in a round of a fight from dusk to dawn.
- ``avenged``: what befalls whoever kills them, in the pack's words; the killer dies.

A character's ``features`` list names them; a name listed twice counts twice.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field, replace
from typing import Any

from aigm.ruleset import JSON
from aigm.rulesets.d20_dr import cards
from aigm.rulesets.d20_dr.bouts import Bout
from aigm.rulesets.d20_dr.effects import ABILITY_IDS, Condition
from aigm.rulesets.d20_dr.rolls import Roll, roll_of

SITUATIONS = (
    "melee",
    "ranged",
    "defence",
    "strength",
    "agility",
    "presence",
    "toughness",
    "spirit",
)

_NUMBERS = (
    "crit_from",
    "duel",
    "set_on",
    "shot_before",
    "frenzy",
    "armor",
    "morale",
    "attacks",
    "night_pace",
)
_DICE = ("unarmed", "shot_before_damage", "inspire", "soak")


@dataclass(frozen=True)
class Feature:
    name: str
    text: str = ""
    dr: dict[str, int] = field(default_factory=dict)
    weapons: tuple[str, ...] = ()
    damage: int = 0
    reload: int = 0
    keeps_weapon: bool = False
    most: int = 1
    powers: tuple[str, ...] = ()
    no_rest_heal: bool = False
    hunger: Roll | None = None
    daily_luck: Roll | None = None
    reform: int = 0
    dawn_ritual: Roll | None = None
    fight_start: FightStart | None = None
    dries_out: bool = False
    surprise_dr: int = 0
    surprise_damage: Roll | None = None
    crit_from: int = 0
    duel: int = 0
    set_on: int = 0
    shot_before: int = 0
    shot_before_damage: Roll | None = None
    frenzy: int = 0
    unarmed: Roll | None = None
    armor: int = 0
    morale: int = 0
    attacks: int = 0
    follow_up: bool = False
    about: About | None = None
    ambush: Knack | None = None
    leap: Knack | None = None
    luck_back: LuckBack | None = None
    brew: Brew | None = None
    black: int = 0
    red: tuple[Roll, ...] = ()
    inspire: Roll | None = None
    bayonet: Roll | None = None
    bayonet_again: Roll | None = None
    gain: dict[str, int] = field(default_factory=dict)
    gain_hp: Roll | None = None
    immune: tuple[str, ...] = ()
    soak: Roll | None = None
    night_pace: int = 0
    avenged: str = ""

    @property
    def draws(self) -> bool:
        """Taken again, it draws a card."""
        return bool(self.black or self.red)


@dataclass(frozen=True)
class About:
    subjects: tuple[str, ...]
    dr: int
    again: int = 0


@dataclass(frozen=True)
class Knack:
    """A test that goes with an attack. ``again`` is what each further time the feature is
    taken adds: to the DR of an ambush, to the damage of a leap."""

    ability: str
    dr: int
    damage: int = 0
    again: int = 0


@dataclass(frozen=True)
class Joker:
    to: int
    text: str
    add: int = 0
    set: int | None = None
    dies: bool = False


@dataclass(frozen=True)
class LuckBack:
    card: int
    again: int
    jokers: tuple[Joker, ...]


@dataclass(frozen=True)
class Brew:
    item: str
    servings: Roll
    ability: str
    dr: int
    damage: Roll


@dataclass(frozen=True)
class FightStart:
    """A test as each fight starts, and what follows a failure or a pass; or ``dice``, and
    the condition an ``even`` total gives."""

    ability: str = ""
    dr: int = 0
    fail: str = ""
    passed: str = ""
    surprise: bool = False
    dice: Roll | None = None
    even: str = ""


def _fight_start(row: object, where: str, conditions: dict[str, Condition]) -> FightStart:
    if isinstance(row, dict) and "dice" in row:
        if row.get("even") not in conditions:
            raise ValueError(f"{where}.fight_start: even needs a known condition")
        return FightStart(dice=roll_of(row["dice"], f"{where}.fight_start"), even=row["even"])
    if not isinstance(row, dict) or row.get("ability") not in ABILITY_IDS:
        raise ValueError(f"{where}.fight_start needs an ability")
    dr, fail, passed = row.get("dr"), row.get("fail", ""), row.get("pass", "")
    if type(dr) is not int or dr < 1:
        raise ValueError(f"{where}.fight_start needs a dr")
    unknown = [c for c in (fail, passed) if c and c not in conditions]
    if unknown:
        raise ValueError(f"{where}.fight_start: unknown condition {unknown}")
    return FightStart(row["ability"], dr, str(fail), str(passed), row.get("surprise") is True)


def _part(row: JSON, where: str, key: str, numbers: tuple[str, ...], ability: bool) -> JSON:
    """The table ``key`` of a feature with its whole numbers read, or an empty one."""
    part = row.get(key, {})
    if not isinstance(part, dict) or any(type(part.get(n, 0)) is not int for n in numbers):
        raise ValueError(f"{where}.{key}: {', '.join(numbers)} are whole numbers")
    if part and ability and (part.get("ability") not in ABILITY_IDS or not part.get("dr")):
        raise ValueError(f"{where}.{key} needs an ability and a dr")
    return {**part, **{n: part.get(n, 0) for n in numbers}} if part else {}


def _skills(row: JSON, where: str) -> JSON:
    """The skills that need more than a number (D-365)."""
    out: JSON = {}
    if about := _part(row, where, "about", ("dr", "again"), False):
        out["about"] = About(
            tuple(str(s) for s in about.get("subjects", ())), about["dr"], about["again"]
        )
    for key in ("ambush", "leap"):
        if knack := _part(row, where, key, ("dr", "damage", "again"), True):
            out[key] = Knack(knack["ability"], knack["dr"], knack["damage"], knack["again"])
    if back := _part(row, where, "luck_back", ("card", "again"), False):
        jokers = tuple(
            Joker(j["to"], str(j["text"]), j.get("add", 0), j.get("set"), j.get("dies") is True)
            for j in back.get("jokers", ())
        )
        if not jokers or jokers[-1].to != 20:
            raise ValueError(f"{where}.luck_back.jokers must cover a d20")
        out["luck_back"] = LuckBack(back["card"], back["again"], jokers)
    if brew := _part(row, where, "brew", ("dr",), True):
        servings, damage = (roll_of(brew[k], f"{where}.brew.{k}") for k in ("servings", "damage"))
        out["brew"] = Brew(str(brew["item"]), servings, brew["ability"], brew["dr"], damage)
    if blade := _part(row, where, "bayonet", (), False):
        out["bayonet"] = roll_of(blade["damage"], f"{where}.bayonet.damage")
        out["bayonet_again"] = roll_of(
            blade.get("again", blade["damage"]), f"{where}.bayonet.again"
        )
    if gain := dict(_part(row, where, "gain", (), False)):
        if "hp" in gain:
            out["gain_hp"] = roll_of(gain.pop("hp"), f"{where}.gain.hp")
        if any(k not in ABILITY_IDS or type(v) is not int for k, v in gain.items()):
            raise ValueError(f"{where}.gain takes hp and whole numbers for abilities")
        out["gain"] = gain
    if deck := _part(row, where, "cards", ("black",), False):
        out["black"] = deck["black"]
        out["red"] = tuple(roll_of(d, f"{where}.cards.red") for d in deck.get("red", ()))
    return out


def read(
    data: dict[str, Any], weapons: set[str], conditions: dict[str, Condition]
) -> dict[str, Feature]:
    out = {}
    for name, row in data.get("features", {}).items():
        where = f"features.{name}"
        dr = row.get("dr", {})
        if not isinstance(dr, dict) or any(
            k not in SITUATIONS or type(v) is not int for k, v in dr.items()
        ):
            raise ValueError(f"{where}.dr must give whole numbers for {', '.join(SITUATIONS)}")
        named = tuple(row.get("weapons", ()))
        unknown = [w for w in named if w not in weapons]
        if unknown:
            raise ValueError(f"{where}.weapons: unknown {unknown}")
        numbers = {k: row.get(k, 0) for k in ("damage", "reload")}
        most = row.get("most", 1)
        unseen = row.get("surprise", {})
        if not isinstance(unseen, dict) or type(unseen.get("dr", 0)) is not int:
            raise ValueError(f"{where}.surprise takes dr, a whole number, and damage")
        if any(type(v) is not int or v < 0 for v in numbers.values()) or type(most) is not int:
            raise ValueError(f"{where}: damage, reload and most are whole numbers")
        plain = {k: row.get(k, 0) for k in _NUMBERS}
        if any(type(v) is not int for v in plain.values()):
            raise ValueError(f"{where}: {', '.join(_NUMBERS)} are whole numbers")
        if not 0 <= plain["crit_from"] <= 20 or not 0 <= plain["armor"] <= 3:
            raise ValueError(f"{where}: crit_from is a d20's number and armor a tier")
        dice = {k: roll_of(row[k], f"{where}.{k}") for k in _DICE if k in row}
        immune = tuple(row.get("immune", ()))
        if unknown := [c for c in immune if c not in conditions]:
            raise ValueError(f"{where}.immune: unknown condition {unknown}")
        out[name] = Feature(
            name,
            str(row.get("text", "")),
            dict(dr),
            named,
            numbers["damage"],
            numbers["reload"],
            row.get("keeps_weapon") is True,
            max(1, most),
            tuple(str(p) for p in row.get("powers", ())),
            row.get("no_rest_heal") is True,
            roll_of(row["hunger"], f"{where}.hunger") if "hunger" in row else None,
            roll_of(row["daily_luck"], f"{where}.daily_luck") if "daily_luck" in row else None,
            int(row.get("reform", 0)),
            roll_of(row["dawn_ritual"], f"{where}.dawn_ritual") if "dawn_ritual" in row else None,
            _fight_start(row["fight_start"], where, conditions) if "fight_start" in row else None,
            row.get("dries_out") is True,
            unseen.get("dr", 0),
            roll_of(unseen["damage"], f"{where}.surprise.damage") if "damage" in unseen else None,
            follow_up=row.get("follow_up") is True,
            immune=immune,
            avenged=str(row.get("avenged", "")),
            **_skills(row, where),
            **plain,
            **dice,
        )
    return out


def held(known: dict[str, Feature], char: JSON) -> list[tuple[Feature, int]]:
    """The character's features with how many times each counts."""
    names = char.get("features")
    counts = Counter(n for n in names if isinstance(n, str)) if isinstance(names, list) else {}
    return [(known[n], min(c, known[n].most)) for n, c in counts.items() if n in known]


def _fits(feature: Feature, weapon: str | None) -> bool:
    return not feature.weapons or weapon in feature.weapons


def dr_shifts(
    known: dict[str, Feature], char: JSON, situations: tuple[str, ...], weapon: str | None
) -> list[tuple[str, int]]:
    out = []
    for feature, times in held(known, char):
        shift = sum(feature.dr.get(s, 0) for s in situations) * times
        if shift and _fits(feature, weapon):
            out.append((feature.name, shift))
    return out


def damage_bonus(known: dict[str, Feature], char: JSON, weapon: str | None) -> int:
    return sum(f.damage * t for f, t in held(known, char) if _fits(f, weapon))


def _dealt(feature: Feature, char: JSON, dr: int, damage: Roll | None) -> tuple[int, Roll | None]:
    """A DR and dice once the cards drawn for the feature have changed them."""
    black, red = cards.drawn(char, feature.name)
    better = feature.red[min(red, len(feature.red)) - 1] if red and feature.red else damage
    return dr + feature.black * black, better


def by_surprise(
    known: dict[str, Feature], char: JSON, weapon: str | None
) -> list[tuple[str, int, Roll | None]]:
    """What helps an attack on a foe who hasn't noticed the character: a name, a DR shift and
    extra damage each."""
    found = [f for f, _ in held(known, char) if f.surprise_dr or f.surprise_damage]
    return [
        (f.name, *_dealt(f, char, f.surprise_dr, f.surprise_damage))
        for f in found
        if _fits(f, weapon)
    ]


def about(known: dict[str, Feature], char: JSON, subject: object) -> list[tuple[str, int]]:
    """The DR shifts to a test on ``subject``."""
    shifts = [
        (f.name, f.about.dr + f.about.again * (times - 1))
        for f, times in held(known, char)
        if f.about and subject in f.about.subjects
    ]
    return [(name, shift) for name, shift in shifts if shift]


def subjects(known: dict[str, Feature]) -> list[str]:
    """Everything a test can be about, for some feature of the pack."""
    return sorted({s for f in known.values() if f.about for s in f.about.subjects})


def ambush(known: dict[str, Feature], char: JSON) -> tuple[str, Knack] | None:
    for f, times in held(known, char):
        if f.ambush:
            return f.name, replace(f.ambush, dr=f.ambush.dr + f.ambush.again * (times - 1))
    return None


def leap(known: dict[str, Feature], char: JSON) -> tuple[str, Knack] | None:
    for f, times in held(known, char):
        if f.leap:
            return f.name, replace(f.leap, damage=f.leap.damage + f.leap.again * (times - 1))
    return None


def luck_back(known: dict[str, Feature], char: JSON) -> tuple[str, LuckBack] | None:
    for f, times in held(known, char):
        if f.luck_back:
            card = f.luck_back.card + f.luck_back.again * (times - 1)
            return f.name, replace(f.luck_back, card=card)
    return None


def brew(known: dict[str, Feature], char: JSON) -> Brew | None:
    for f, _ in held(known, char):
        if f.brew:
            dr, damage = _dealt(f, char, f.brew.dr, f.brew.damage)
            return replace(f.brew, dr=dr, damage=damage or f.brew.damage)
    return None


def now(known: dict[str, Feature], char: JSON, name: str) -> str:
    """What a feature taken more than once gives by now, in a few words for the sheet."""
    times = next((t for f, t in held(known, char) if f.name == name), 0)
    if times < 2:
        return ""
    f, said = known[name], []
    if f.surprise_dr or f.surprise_damage:
        dr, damage = _dealt(f, char, f.surprise_dr, f.surprise_damage)
        said.append(f"DR {dr:+d}" + (f" and {damage} extra damage" if damage else ""))
    if f.about:
        said.append(f"DR {f.about.dr + f.about.again * (times - 1):+d}")
    if knack := f.ambush and ambush(known, char):
        said.append(f"DR {knack[1].dr}")
    if knack := f.leap and leap(known, char):
        said.append(f"+{knack[1].damage} damage")
    if back := f.luck_back and luck_back(known, char):
        said.append(f"a card of {back[1].card} or higher")
    if made := f.brew and brew(known, char):
        said.append(f"DR {made.dr} or −{made.damage} HP")
    said += [f"{word.capitalize()} DR {shift * times:+d}" for word, shift in f.dr.items()]
    if f.damage:
        said.append(f"+{f.damage * times} damage")
    if f.shot_before_damage:
        said.append(f"DR {f.shot_before:+d} and {f.shot_before_damage} extra damage")
    return "; ".join(said).replace("-", "−")


def reload_actions(known: dict[str, Feature], char: JSON) -> int:
    """The fewest actions a feature lets a gun reload in, or 0 for the gun's own."""
    found = [f.reload for f, _ in held(known, char) if f.reload]
    return min(found) if found else 0


def powers(known: dict[str, Feature], char: JSON) -> list[str]:
    """The powers they may use, each as often as its feature was taken."""
    return [p for f, times in held(known, char) for p in f.powers for _ in range(times)]


def bayonet(known: dict[str, Feature], char: JSON) -> Roll | None:
    """What the blade on their gun deals."""
    for feature, times in held(known, char):
        if feature.bayonet is not None:
            return feature.bayonet_again if times > 1 and feature.bayonet_again else feature.bayonet
    return None


def reform(known: dict[str, Feature], char: JSON) -> Feature | None:
    """The feature that lets the character reform, if any (the highest number)."""
    found = [f for f, _ in held(known, char) if f.reform]
    return max(found, key=lambda f: f.reform) if found else None


def no_rest_heal(known: dict[str, Feature], char: JSON) -> bool:
    return any(f.no_rest_heal for f, _ in held(known, char))


def keeps_weapon(known: dict[str, Feature], char: JSON, weapon: str) -> bool:
    return any(f.keeps_weapon and _fits(f, weapon) for f, _ in held(known, char))


def bout_shifts(
    known: dict[str, Feature], char: JSON, weapon: str | None, bout: Bout
) -> list[tuple[str, int]]:
    """DR shifts to an attack that come from how the fight has gone so far."""
    out = []
    for feature, _ in held(known, char):
        shift = feature.set_on * bout.set_on + feature.shot_before * bout.shot_before
        if shift and _fits(feature, weapon):
            out.append((feature.name, shift))
    return out


def bout_damage(
    known: dict[str, Feature], char: JSON, weapon: str | None, bout: Bout
) -> list[tuple[str, Roll]]:
    """What those features add to a hit, each by its name."""
    out = []
    for feature, times in held(known, char):
        if not _fits(feature, weapon):
            continue
        if flat := feature.duel * bout.duel + feature.frenzy * bout.kills:
            out.append((feature.name, Roll(0, 1, flat)))
        if feature.shot_before_damage and times > 1 and bout.shot_before:
            out.append((feature.name, feature.shot_before_damage))
    return out


def crit_from(known: dict[str, Feature], char: JSON) -> int:
    return min([20, *(f.crit_from for f, _ in held(known, char) if f.crit_from)])


def unarmed(known: dict[str, Feature], char: JSON) -> Roll | None:
    return next((f.unarmed for f, _ in held(known, char) if f.unarmed), None)


def armor(known: dict[str, Feature], char: JSON) -> int:
    return max([0, *(f.armor for f, _ in held(known, char))])


def soaks(known: dict[str, Feature], char: JSON) -> list[tuple[str, Roll]]:
    return [(f.name, f.soak) for f, _ in held(known, char) if f.soak is not None]


def immune(known: dict[str, Feature], char: JSON, condition: str) -> bool:
    return any(condition in f.immune for f, _ in held(known, char))


def night_pace(known: dict[str, Feature], char: JSON) -> int:
    return max([0, *(f.night_pace for f, _ in held(known, char))])


def avenged(known: dict[str, Feature], char: JSON) -> Feature | None:
    return next((f for f, _ in held(known, char) if f.avenged), None)


def morale(known: dict[str, Feature], char: JSON) -> int:
    return sum(f.morale for f, _ in held(known, char))


def attacks(known: dict[str, Feature], char: JSON, weapon: str | None) -> Feature | None:
    """The feature that gives the most attacks a turn with the weapon in hand, if any."""
    found = [f for f, _ in held(known, char) if f.attacks > 1 and weapon and _fits(f, weapon)]
    return max(found, key=lambda f: f.attacks, default=None)
