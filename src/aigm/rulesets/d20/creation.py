"""d20 character creation, one step at a time (D-055, issue #223).

The steps, in order: a ready-made character (optional), kin, profession, age, name,
gender (optional), nickname (optional), attributes, derived ratings, trained skills, heroic
ability, weakness, gear, gear choices, memento, appearance. Every list comes from the rules
pack's ``[creation]`` table, never from code (golden rule 5), except a plain default for
gender. A draft is plain JSON: ``{"ready", "kin", "profession", "age", "name", "gender",
"nickname", "rolled", "swap_from", "swapped", "skills", "ability", "weakness", "kit",
"picks", "food", "coins", "memento", "look"}``, each set once chosen.
Any list step can be rolled on its own (the ``roll`` option), weighted where the pack
gives weights (issue #325).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from aigm.ruleset import JSON, CreationError, CreationOption, CreationStep
from aigm.rulesets.d20.magic import GENERAL

if TYPE_CHECKING:
    from aigm.dice import Dice
    from aigm.rulesets.d20.pack import RulesPack

GENDERS = ("Female", "Male", "Non-binary")
"""The gender step's options when the pack lists none; there is no typed gender (playtest)."""
TEXT_LIMIT = 30
"""Most words in a typed name, memento or appearance."""
NONE = "none"
"""The weakness option for no weakness."""
ROLL = "roll"
"""The option that rolls a list step at random (weighted where the pack says)."""
ROLLED = ("kin", "profession", "age", "name", "weakness", "gear", "memento", "look")
"""List steps that offer the roll option."""


@dataclass(frozen=True)
class Kin:
    description: str = ""
    facts: tuple[str, ...] = ()
    abilities: tuple[str, ...] = ()
    """Kin abilities every character of this kin starts with (``ability`` or ``abilities``)."""
    weight: int = 1
    names: tuple[str, ...] = ()
    movement: int | None = None
    """The kin's base movement in meters, before the attribute change."""
    languages: tuple[str, ...] = ()


@dataclass(frozen=True)
class Kit:
    weapons: tuple[tuple[str, ...], ...] = ()
    """The first is in hand, the rest at hand. An entry with several weapons is a choice
    of one (#457), picked as a gear line after the ``choose`` lines."""
    armor: str | None = None
    items: tuple[str, ...] = ()
    helmet: str | None = None
    choose: tuple[tuple[str, ...], ...] = ()
    """Lines of items: one item is picked from each."""
    food: tuple[int, int] | None = None
    """Dice of food rations, rolled when the kit is picked."""
    coins: tuple[int, int] | None = None
    """Dice of the creation table's ``coin``, rolled when the kit is picked."""

    @property
    def lines(self) -> tuple[tuple[str, ...], ...]:
        """Gear lines to pick one from: item lines, then weapon choices."""
        return self.choose + tuple(w for w in self.weapons if len(w) > 1)

    def armed(self, picks: dict[str, str]) -> list[str]:
        """The kit's weapons, with each choice replaced by its pick."""
        out, line = [], len(self.choose)
        for options in self.weapons:
            if len(options) == 1:
                out.append(options[0])
            elif str(line) in picks:
                out.append(picks[str(line)])
            line += len(options) > 1
        return out


@dataclass(frozen=True)
class Profession:
    description: str
    key: str
    skills: tuple[str, ...]
    abilities: tuple[str, ...]
    kits: tuple[Kit, ...]
    weight: int = 1
    nicknames: tuple[str, ...] = ()
    schools: tuple[str, ...] = ()
    """A mage's schools to pick from (D-101): a mage gets magic instead of an ability."""
    group: str = ""
    """Professions that share a group are shown as one choice with variants (D-126)."""


@dataclass(frozen=True)
class Age:
    extra_skills: int
    changes: dict[str, int] = field(default_factory=dict)
    weight: int = 1


@dataclass(frozen=True)
class Creation:
    """The pack's ``[creation]`` table."""

    skill_count: int
    kins: dict[str, Kin]
    professions: dict[str, Profession]
    ages: dict[str, Age]
    weaknesses: tuple[str, ...] = ()
    mementos: tuple[str, ...] = ()
    looks: tuple[str, ...] = ()
    names: tuple[str, ...] = ()
    genders: tuple[str, ...] = GENDERS
    attribute_floor: int = 1
    movement_attribute: str | None = None
    movement_rows: tuple[tuple[int, int], ...] = ()
    """(highest attribute value, movement change) rows, rising."""
    food_item: str | None = None
    coin: str | None = None
    ready: dict[str, Any] = field(default_factory=dict)
    """Ready-made characters: name to a finished draft (issue #325)."""
    any_ability: bool = False
    """The optional rule: the starting heroic ability may be any one, not only the
    profession's (D-108)."""
    solo_ability: bool = False
    """A campaign that starts with one player character gives them one more heroic ability
    (the solo rules, D-108). The draft's ``party_size`` says how many start."""
    default_age: str | None = None
    """The age a new character starts with, so the player needn't pick one (D-174)."""


def _texts(value: object, where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        raise ValueError(f"{where} must be a list of texts")
    return tuple(value)


def _weight(row: dict[str, Any], where: str) -> int:
    weight = row.get("weight", 1)
    if type(weight) is not int or weight < 1:
        raise ValueError(f"{where}.weight must be a positive whole number")
    return weight


def _dice(value: object, where: str) -> tuple[int, int] | None:
    if value is None:
        return None
    if not (
        isinstance(value, list) and len(value) == 2 and all(type(n) is int and n > 0 for n in value)
    ):
        raise ValueError(f"{where} must be [dice, sides]")
    return value[0], value[1]


def _table(value: object, where: str) -> dict[str, Any]:
    if not isinstance(value, dict) or not value:
        raise ValueError(f"{where} needs at least one entry")
    return value


def parse_creation(
    table: object,
    attributes: tuple[str, ...],
    skills: dict[str, str],
    weapons: dict[str, Any],
    armor: dict[str, Any],
    helmets: dict[str, Any] | None = None,
) -> Creation | None:
    """The optional ``[creation]`` table, checked against the pack's own lists."""
    if table is None:
        return None
    data = _table(table, "creation")
    count = data.get("skill_count")
    if type(count) is not int or count < 0:
        raise ValueError("creation.skill_count must be a whole number")
    kins = {}
    for k, row in _table(data.get("kins"), "creation.kins").items():
        where = f"creation.kins.{k}"
        movement = row.get("movement")
        if movement is not None and (type(movement) is not int or movement < 1):
            raise ValueError(f"{where}.movement must be a positive whole number")
        if "ability" in row and "abilities" in row:
            raise ValueError(f"{where} needs ability or abilities, not both")
        one = str(row.get("ability", ""))
        kins[k] = Kin(
            str(row.get("description", "")),
            _texts(row.get("facts", []), f"{where}.facts"),
            _texts(row["abilities"], f"{where}.abilities")
            if "abilities" in row
            else ((one,) if one else ()),
            _weight(row, where),
            _texts(row.get("names", []), f"{where}.names"),
            movement,
            _texts(row.get("languages", []), f"{where}.languages"),
        )
    professions = {}
    for name, row in _table(data.get("professions"), "creation.professions").items():
        where = f"creation.professions.{name}"
        key = row.get("key")
        if key not in attributes:
            raise ValueError(f"{where}.key must be an attribute")
        own = _texts(row.get("skills"), f"{where}.skills")
        if any(s not in skills for s in own) or len(own) < count:
            raise ValueError(f"{where}.skills needs at least {count} of the pack's skills")
        kits = []
        for kit in row.get("kits", []):
            held = [
                (w,) if isinstance(w, str) else _texts(w, f"{where}.kits.weapons")
                for w in kit.get("weapons", [kit["weapon"]] if kit.get("weapon") else [])
            ]
            worn, helmet = kit.get("armor"), kit.get("helmet")
            if (
                any(w not in weapons for options in held for w in options)
                or (worn is not None and worn not in armor)
                or (helmet is not None and helmet not in (helmets or {}))
            ):
                raise ValueError(f"{where}.kits name a weapon, armor or helmet the pack lacks")
            choose = tuple(_texts(line, f"{where}.kits.choose") for line in kit.get("choose", []))
            kits.append(
                Kit(
                    tuple(held),
                    worn,
                    _texts(kit.get("items", []), f"{where}.kits"),
                    helmet,
                    choose,
                    _dice(kit.get("food"), f"{where}.kits.food"),
                    _dice(kit.get("coins"), f"{where}.kits.coins"),
                )
            )
        if not kits:
            raise ValueError(f"{where} needs at least one kit")
        abilities = _texts(row.get("abilities", []), f"{where}.abilities")
        schools = _texts(row.get("schools", []), f"{where}.schools")
        if any(s not in skills for s in schools) or (not abilities and not schools):
            raise ValueError(f"{where} needs abilities, or schools from [magic]")
        professions[name] = Profession(
            str(row.get("description", "")),
            key,
            own,
            abilities,
            tuple(kits),
            _weight(row, where),
            _texts(row.get("nicknames", []), f"{where}.nicknames"),
            schools,
            str(row.get("group", "")),
        )
    ages = {}
    for name, row in _table(data.get("ages"), "creation.ages").items():
        extra, changes = row.get("extra_skills", 0), row.get("changes", {})
        if type(extra) is not int or extra < 0:
            raise ValueError(f"creation.ages.{name}.extra_skills must be a whole number")
        if not all(a in attributes and type(n) is int for a, n in changes.items()):
            raise ValueError(f"creation.ages.{name}.changes must map attributes to numbers")
        ages[name] = Age(extra, dict(changes), _weight(row, f"creation.ages.{name}"))
    lists = {
        key: _texts(data.get(key, []), f"creation.{key}")
        for key in ("weaknesses", "mementos", "looks", "names")
    }
    genders = _texts(data["genders"], "creation.genders") if "genders" in data else GENDERS
    default_age = data.get("default_age")
    if default_age is not None and default_age not in ages:
        raise ValueError("creation.default_age must be one of creation.ages")
    floor = data.get("attribute_floor", 1)
    if type(floor) is not int or floor < 1:
        raise ValueError("creation.attribute_floor must be a positive whole number")
    moving = data.get("movement", {})
    by = moving.get("attribute")
    if by is not None and by not in attributes:
        raise ValueError("creation.movement.attribute must be an attribute")
    rows = tuple((int(r["up_to"]), int(r["change"])) for r in moving.get("rows", []))
    ready = data.get("ready", {})
    if not isinstance(ready, dict) or not all(isinstance(v, dict) for v in ready.values()):
        raise ValueError("creation.ready must map names to drafts")
    return Creation(
        count,
        kins,
        professions,
        ages,
        **lists,
        genders=genders,
        attribute_floor=floor,
        movement_attribute=by,
        movement_rows=rows,
        food_item=data.get("food_item"),
        coin=data.get("coin"),
        ready=ready,
        any_ability=_flag(data, "any_ability"),
        solo_ability=_flag(data, "solo_ability"),
        default_age=default_age,
    )


def with_defaults(pack: RulesPack, draft: JSON) -> JSON:
    """The draft with the pack's default age when it has none yet (D-174)."""
    age = pack.creation.default_age if pack.creation else None
    return {**draft, "age": age} if age and draft.get("age") is None else draft


def _flag(data: dict[str, Any], key: str) -> bool:
    value = data.get(key, False)
    if not isinstance(value, bool):
        raise ValueError(f"creation.{key} must be true or false")
    return value


def _attributes(pack: RulesPack, draft: JSON) -> dict[str, int] | None:
    """The attributes after the age changes, or ``None`` before the roll."""
    rolled = draft.get("rolled")
    if not rolled:
        return None
    age = pack.creation.ages.get(draft.get("age") or "") if pack.creation else None
    changes = age.changes if age else {}
    top, floor = pack.max_attribute, pack.creation.attribute_floor if pack.creation else 1
    return {a: max(floor, min(top, rolled[a] + changes.get(a, 0))) for a in pack.attributes}


def _movement(creation: Creation, kin: Kin | None, values: dict[str, int]) -> int | None:
    """The kin's base movement, changed by the movement attribute's row."""
    if kin is None or kin.movement is None:
        return None
    by = creation.movement_attribute
    change = next((c for up_to, c in creation.movement_rows if by and values[by] <= up_to), 0)
    return max(0, kin.movement + change)


def _kit(creation: Creation, draft: JSON) -> Kit | None:
    profession = creation.professions.get(draft.get("profession") or "")
    if profession is None or not draft.get("kit"):
        return None
    return profession.kits[int(draft["kit"].removeprefix("kit")) - 1]


def _own(creation: Creation, draft: JSON) -> int:
    """Trained skills picked from the profession's list; a mage's school is one (D-101)."""
    profession = creation.professions.get(draft.get("profession") or "")
    return max(0, creation.skill_count - (1 if profession and profession.schools else 0))


def _needed(creation: Creation, draft: JSON) -> int:
    age = creation.ages.get(draft.get("age") or "")
    return _own(creation, draft) + (age.extra_skills if age else 0)


def _skill_tallies(creation: Creation, draft: JSON) -> tuple[tuple[str, int, int], ...]:
    """Profession picks count first; any picks past those are the free ones (D-174)."""
    profession = creation.professions[draft["profession"]]
    chosen = draft.get("skills", [])
    own, free = _own(creation, draft), _needed(creation, draft) - _own(creation, draft)
    mine = min(own, sum(1 for s in chosen if s in profession.skills))
    return (("profession", mine, own), ("other", len(chosen) - mine, free))


WHO = "Age and name"
GEAR = "Gear"
"""The kit and its choices share one page (D-174)."""
"""The panel that shows age, name, gender and nickname together (issue #535)."""


def steps(pack: RulesPack, draft: JSON) -> list[CreationStep]:
    creation = pack.creation
    if creation is None:
        return []
    profession = creation.professions.get(draft.get("profession") or "")

    def one(key: str) -> tuple[int, tuple[str, ...]]:
        value = draft.get(key)
        return (0, (str(value),)) if value is not None else (1, ())

    def listed(names: tuple[str, ...]) -> tuple[CreationOption, ...]:
        return tuple(CreationOption(n, n) for n in names)

    kins = tuple(
        CreationOption(
            k,
            k,
            description=v.description,
            facts=(*v.facts, *(_ability_line(pack, a) for a in v.abilities)),
        )
        for k, v in creation.kins.items()
    )
    professions = tuple(
        CreationOption(
            k,
            k,
            tags=(v.key,),
            description=v.description,
            facts=(
                f"Key attribute: {v.key}",
                f"Skills: {', '.join(v.skills)}",
                *(
                    f"Heroic ability{' (pick one)' if len(v.abilities) > 1 else ''}, "
                    + _ability_line(pack, a)
                    for a in v.abilities
                ),
            ),
            variant_of=v.group,
        )
        for k, v in creation.professions.items()
    )
    ages = tuple(
        CreationOption(
            k,
            k,
            facts=(
                f"Extra trained skills: {v.extra_skills}",
                *(f"{a} {n:+d}" for a, n in v.changes.items()),
            ),
        )
        for k, v in creation.ages.items()
    )
    attributes = _attributes(pack, draft)
    rolled = draft.get("rolled")
    # The scores after age changes; the hero card below shows only what follows from them.
    attribute_facts = tuple(f"{a} {attributes[a]}" for a in pack.attributes) if attributes else ()
    # One swap of two rolled scores (D-202): tap a score, then the one to trade it with.
    swaps: tuple[CreationOption, ...] = ()
    if attributes and not draft.get("swapped"):
        marked = draft.get("swap_from")
        # The marked score says so on its card; it is no pick for "Picked so far".
        swaps = tuple(
            CreationOption(
                f"{SWAP}{a}", f"{a} {attributes[a]}", tags=(MARKED,) if a == marked else ()
            )
            for a in pack.attributes
        )
        attribute_facts = (SWAP_HINT,)
    derived: tuple[str, ...] = ()
    kin = creation.kins.get(draft.get("kin") or "")
    if attributes:
        movement = _movement(creation, kin, attributes)
        bonuses = {
            a: next((d for up_to, d in pack.bonus if attributes[a] <= up_to), 0)
            for a in pack.bonus_attributes
            if a in attributes
        }
        derived = (
            f"HP {attributes[pack.hp_attribute]}",
            f"WP {attributes[pack.wp_attribute]}",
            *((f"Movement {movement}",) if movement is not None else ()),
            *(f"Damage bonus {a}: +D{d}" for a, d in bonuses.items() if d),
        )
    kit = _kit(creation, draft)
    picks = draft.get("picks") or {}
    lines = kit.lines if kit else ()
    roll = (CreationOption(ROLL, "Roll for it", family="roll"),)

    def kit_facts(k: Kit) -> tuple[str, ...]:
        return (
            *(" / ".join(w) for w in k.weapons),
            *_counted(x for x in (k.armor, k.helmet, *k.items) if x),
            *(f"One of: {' / '.join(line)}" for line in k.choose),
            *((f"{k.food[0]}D{k.food[1]} {creation.food_item}",) if k.food else ()),
            *((f"{k.coins[0]}D{k.coins[1]} {creation.coin}",) if k.coins else ()),
        )

    chosen = tuple(draft.get("skills", []))
    skills = tuple(
        sorted(  # the profession's skills first (issue #535)
            (
                CreationOption(
                    s,
                    s,
                    family="profession" if profession and s in profession.skills else "other",
                    tags=(a,),
                )
                for s, a in pack.common_skills().items()
            ),
            key=lambda o: o.family != "profession",
        )
    )
    names = kin.names if kin and kin.names else creation.names
    nicknames = profession.nicknames if profession else ()
    ready = (
        [CreationStep("ready", "Ready-made", listed(tuple(creation.ready)), 0, one("ready")[1])]
        if creation.ready
        else []
    )
    return [
        *ready,
        CreationStep("kin", "Kin", kins + roll, *one("kin")),
        CreationStep("profession", "Profession", professions + roll, *one("profession")),
        CreationStep("age", "Age", ages + roll, *one("age"), panel=WHO),
        CreationStep(
            "name",
            "Name",
            listed(names) + (roll if names else ()),
            *one("name"),
            free_text=True,
            panel=WHO,
        ),
        CreationStep(
            "gender",
            "Gender",
            listed(creation.genders),
            0,
            one("gender")[1],
            panel=WHO,
        ),
        CreationStep(
            "nickname",
            "Nickname",
            listed(nicknames),
            0,
            one("nickname")[1],
            free_text=True,
            panel=WHO,
        ),
        CreationStep(
            "attributes",
            "Attributes",
            swaps if rolled else (CreationOption("roll", "Roll the dice"),),
            0 if rolled else 1,
            facts=attribute_facts,
        ),
        CreationStep("derived", "Your hero", facts=derived, summary=True),
        CreationStep(
            "skills",
            "Trained skills",
            skills if profession and draft.get("age") else (),
            (_needed(creation, draft) - len(chosen)) if profession and draft.get("age") else 1,
            chosen,
            tallies=_skill_tallies(creation, draft) if profession and draft.get("age") else (),
        ),
        *(
            _magic_steps(pack, profession, draft)
            if profession and profession.schools
            else [
                CreationStep(
                    "ability",
                    "Heroic ability",
                    abilities := _ability_options(pack, profession) if profession else (),
                    *one("ability"),
                    folded=_folded(abilities),
                )
            ]
        ),
        *(
            [
                CreationStep(
                    "solo_ability",
                    "Heroic ability"
                    if profession and profession.schools
                    else "Second heroic ability",
                    solo := _ability_options(pack, None, draft.get("ability")),
                    *one("solo_ability"),
                    folded=_folded(solo),
                )
            ]
            if creation.solo_ability and draft.get("party_size") == 1
            else []
        ),
        CreationStep(
            "weakness",
            "Weakness",
            (*listed(creation.weaknesses), CreationOption(NONE, "No weakness"), *roll),
            *one("weakness"),
        ),
        CreationStep(
            "gear",
            "Gear",
            tuple(
                # Named by what is in it, so "Picked so far" says more than "Kit 3" (#535).
                CreationOption(f"kit{i + 1}", ", ".join(kit_facts(k)[:3]), facts=kit_facts(k))
                for i, k in enumerate(profession.kits)
            )
            + roll
            if profession
            else (),
            *one("kit"),
            facts=tuple(f"{draft['food']} {creation.food_item}" for _ in [0] if draft.get("food"))
            + tuple(f"{draft['coins']} {creation.coin}" for _ in [0] if draft.get("coins")),
            panel=GEAR,
        ),
        *(
            [  # only when the kit has something to choose (issue #535)
                CreationStep(
                    "picks",
                    "Gear choices",
                    tuple(
                        CreationOption(f"{i}:{item}", item, family=f"Line {i + 1}")
                        for i, line in enumerate(lines)
                        for item in line
                    ),
                    sum(str(i) not in picks for i in range(len(lines))),
                    tuple(f"{i}:{item}" for i, item in sorted(picks.items())),
                    panel=GEAR,
                )
            ]
            if lines
            else []
        ),
        CreationStep(
            "memento",
            "Memento",
            (),  # typed only; Roll the rest still draws from the pack's list (D-174)
            *one("memento"),
            free_text=True,
        ),
        CreationStep(
            "look",
            "Appearance",
            (),
            *one("look"),
            free_text=True,
        ),
    ]


SWAP = "swap:"
SWAP_HINT = "Tap two scores to swap them. One swap only."
MARKED = "Swap with…"


def _swap(pack: RulesPack, draft: JSON, new: JSON, choice: str) -> JSON:
    """The first tap marks a score, a second tap on it unmarks it, a tap on another score
    swaps the two rolled scores, once (D-202). Age changes still apply after the swap."""
    name = choice.removeprefix(SWAP)
    if not choice.startswith(SWAP) or name not in pack.attributes:
        raise CreationError("roll the attributes, then tap two scores to swap them")
    if not draft.get("rolled"):
        raise CreationError("roll the attributes first")
    if draft.get("swapped"):
        raise CreationError("the scores are already swapped; there is one swap")
    first = new.pop("swap_from", None)
    if first is None:
        return {**new, "swap_from": name}
    if first == name:
        return new
    rolled = dict(draft["rolled"])
    rolled[first], rolled[name] = rolled[name], rolled[first]
    return {**new, "rolled": rolled, "swapped": True}


def _ability_line(pack: RulesPack, name: str) -> str:
    """An ability shown whole on a kin or profession card: "Name (3 WP): what it does". An inner
    ": " in the name becomes ", " so the card bolds the whole name."""
    ability = pack.abilities.get(name)
    if ability is None or not ability.text:
        return name
    label = name.replace(": ", ", ") + (f" ({ability.wp} WP)" if ability.wp else "")
    return f"{label}: {ability.text}"


def _ability_options(
    pack: RulesPack, profession: Profession | None, taken: object = None
) -> tuple[CreationOption, ...]:
    """A starting heroic ability: the profession's, then, with the optional rule or for a
    second ability, any other one that isn't a kin's. Requirements are waived at the start."""
    from aigm.rulesets.d20.abilities import REPEATABLE

    own = profession.abilities if profession else ()
    family = "profession" if (pack.creation and pack.creation.any_ability) or not own else ""

    def text(n: str) -> str:  # every card opens its description (D-174)
        return pack.abilities[n].text if n in pack.abilities else ""

    out = [CreationOption(n, n, family=family, description=text(n)) for n in own]
    if profession is None or (pack.creation and pack.creation.any_ability):
        others = (
            (n, a)
            for n, a in pack.abilities.items()
            if not a.kin and n not in own and (n != taken or a.effect in REPEATABLE)
        )
        # Grouped by what they do, the groups in alphabetical order (D-174).
        rows = sorted(enumerate(others), key=lambda r: (r[1][1].group or "other", r[0]))
        out += [
            CreationOption(n, n, family=a.group or "other", description=a.text)
            for _, (n, a) in rows
        ]
    return tuple(out)


def _folded(options: tuple[CreationOption, ...]) -> tuple[str, ...]:
    """The kinds of ability past the profession's own, each opened only on request (D-174)."""
    return tuple(dict.fromkeys(o.family for o in options if o.family not in ("", "profession")))


def _magic_steps(pack: RulesPack, profession: Profession, draft: JSON) -> list[CreationStep]:
    """A mage's school, rank 1 spells and tricks from it or general magic (D-101)."""
    rules = pack.magic
    if rules is None:
        return []
    school = draft.get("school")
    if school is None and len(profession.schools) == 1:
        school = profession.schools[0]
    out = [
        CreationStep(
            "school",
            "School of magic",
            tuple(CreationOption(s, s) for s in profession.schools),
            0 if school else 1,
            (school,) if school else (),
        )
    ]
    for key, title, trick, count in (
        ("spells", "Spells", False, rules.start_spells),
        ("tricks", "Tricks", True, rules.start_tricks),
    ):
        options = tuple(
            CreationOption(n, n, description=sp.text, family=sp.school)
            for n, sp in pack.spells.items()
            if school
            and sp.trick == trick
            and sp.school in (school, GENERAL)
            and (trick or sp.rank == 1)
        )
        chosen = tuple(draft.get(key, []))
        out.append(
            CreationStep(key, title, options, min(count, len(options)) - len(chosen), chosen)
        )
    return out


def apply(pack: RulesPack, draft: JSON, step: str, choice: str, dice: Dice) -> JSON:
    """The draft after one choice, checked (golden rule 7)."""
    creation = pack.creation
    if creation is None:
        raise CreationError("this rules pack has no character creation")
    found = {s.id: s for s in steps(pack, draft)}.get(step)
    if found is None:
        raise CreationError(f"there is no step {step!r}")
    ids = {o.id for o in found.options}
    new = dict(draft)
    if choice == ROLL and step in ROLLED and ROLL in ids:
        options = [o.id for o in found.options if o.id != ROLL]
        table: dict[str, Any] = {"kin": creation.kins, "profession": creation.professions,
                                 "age": creation.ages}.get(step, {})  # fmt: skip
        weights = [table[o].weight if o in table else 1 for o in options]
        (n,) = dice.roll(1, sum(weights), label=f"rolled {step}")
        for option, weight in zip(options, weights, strict=True):
            n -= weight
            if n <= 0:
                return apply(pack, draft, step, option, dice)
    if step == "ready":
        if choice not in creation.ready:
            raise CreationError(f"{choice!r} is not a ready-made character")
        kept = {"party_size": draft["party_size"]} if "party_size" in draft else {}
        return _kit_dice(creation, {**creation.ready[choice], "ready": choice, **kept}, dice)
    if step == "picks":
        if choice not in ids:
            raise CreationError("pick an item from one of the kit's lines")
        line, item = choice.split(":", 1)
        return {**new, "picks": {**(draft.get("picks") or {}), line: item}}
    if step == "attributes":
        if choice == "roll":
            if draft.get("rolled"):
                raise CreationError("the attributes are already rolled")
            new["rolled"] = {
                a: sum(sorted(dice.roll(4, 6, label=f"{a} roll"))[1:]) for a in pack.attributes
            }
            return new
        return _swap(pack, draft, new, choice)
    if step == "skills":
        if choice not in ids:
            raise CreationError("pick a profession and an age first, then a skill from the list")
        chosen = list(draft.get("skills", []))
        if choice in chosen:
            chosen.remove(choice)
        else:
            profession = creation.professions[draft["profession"]]
            others = [s for s in chosen if s not in profession.skills]
            extra = _needed(creation, draft) - _own(creation, draft)
            if len(chosen) >= _needed(creation, draft):
                raise CreationError(f"only {_needed(creation, draft)} skills can be trained")
            if choice not in profession.skills and len(others) >= extra:
                raise CreationError(f"only {extra} skills may come from outside the profession")
            chosen.append(choice)
        return {**new, "skills": chosen}
    if step in ("spells", "tricks"):
        if choice not in ids:
            raise CreationError("pick a school first, then a spell from the list")
        chosen = list(draft.get(step, []))
        if choice in chosen:
            chosen.remove(choice)
        elif found.open <= 0 and len(chosen) == 1:
            chosen = [choice]  # with one pick, another choice replaces it, as in other steps
        elif found.open <= 0:
            raise CreationError(f"{found.title}: that's all you can pick")
        else:
            chosen.append(choice)
        return {**new, step: chosen}
    if step == "derived":
        raise CreationError("derived ratings follow from the attributes")
    if found.free_text:
        text = " ".join(choice.split())
        if not text or len(text.split()) > TEXT_LIMIT:
            raise CreationError(f"{found.title}: {TEXT_LIMIT} words at most.")
        return {**new, step: text}
    if choice not in ids:
        raise CreationError(f"{choice!r} is not an option here")
    key = {"gear": "kit"}.get(step, step)
    new[key] = choice
    if step == "gear" and choice != draft.get("kit"):
        for later in ("picks", "food", "coins"):
            new.pop(later, None)
        new = _kit_dice(creation, new, dice)
    if step == "school" and choice != draft.get("school"):
        new.pop("spells", None)
        new.pop("tricks", None)
    if step == "profession" and choice != draft.get("profession"):
        for later in (
            "skills", "ability", "kit", "picks", "food", "coins", "nickname", "school", "spells",
            "tricks",
        ):  # fmt: skip
            new.pop(later, None)
    if step == "age" and choice != draft.get("age"):
        new.pop("skills", None)
    return new


def _kit_dice(creation: Creation, draft: JSON, dice: Dice) -> JSON:
    """The draft with the kit's food and coins rolled, when it has them."""
    kit = _kit(creation, draft)
    new = dict(draft)
    for key in ("food", "coins"):
        rolled = getattr(kit, key) if kit else None
        if rolled and key not in new:
            new[key] = sum(dice.roll(rolled[0], rolled[1], label=f"kit {key}"))
    return new


def listed_options(names: tuple[str, ...]) -> tuple[CreationOption, ...]:
    return tuple(CreationOption(n, n) for n in names)


def roll_rest(pack: RulesPack, draft: JSON, dice: Dice) -> JSON:
    """Every open choice made at random, in step order (seeded and logged)."""

    def pick(options: tuple[CreationOption, ...], label: str) -> str:
        (n,) = dice.roll(1, len(options), label=label)
        return options[n - 1].id

    creation = pack.creation
    if creation is None:
        raise CreationError("this rules pack has no character creation")
    for _ in range(64):  # a step's choices may open the next ones
        open_steps = [s for s in steps(pack, draft) if s.open > 0]
        if not open_steps:
            return draft
        step = open_steps[0]
        if step.id == "attributes":
            choice = "roll"
        elif step.id == "skills":
            own = creation.professions[draft["profession"]].skills
            left = [o for o in step.options if o.id not in step.picked]
            others = sum(s not in own for s in step.picked)
            if others >= _needed(creation, draft) - _own(creation, draft):
                left = [o for o in left if o.id in own]
            choice = pick(tuple(left), "skill pick")
        elif step.id in ("spells", "tricks"):
            left = [o for o in step.options if o.id not in step.picked]
            choice = pick(tuple(left), f"{step.id} pick")
        elif step.id == "picks":
            done = {p.split(":", 1)[0] for p in step.picked}
            line = next(o.family for o in step.options if o.id.split(":", 1)[0] not in done)
            choice = pick(tuple(o for o in step.options if o.family == line), "gear pick")
        elif step.id == "ability" and any(o.family == "profession" for o in step.options):
            choice = pick(tuple(o for o in step.options if o.family == "profession"), "ability")
        elif any(o.id == ROLL for o in step.options):
            choice = ROLL
        elif typed := {"memento": creation.mementos, "look": creation.looks}.get(step.id):
            choice = pick(listed_options(typed), f"{step.id} pick")
        elif not step.options:
            raise CreationError(f"{step.title} needs typing: the pack offers nothing to pick")
        else:
            choice = pick(step.options, f"{step.id} pick")
        draft = apply(pack, draft, step.id, choice, dice)
    raise CreationError("creation did not finish")


def _counted(items: Iterable[str]) -> list[str]:
    """Items in order, each once, with "× N" when listed more than once (#565)."""
    counts = Counter(items)
    return [f"{item} × {n}" if n > 1 else item for item, n in counts.items()]


def with_load_warning(pack: RulesPack, draft: JSON, out: list[CreationStep]) -> list[CreationStep]:
    """The steps, with a warning on the last one when the finished hero carries more than
    they can (issue #535)."""
    from dataclasses import replace

    from aigm.rulesets.d20 import carry

    if not out or any(s.open for s in out) or pack.creation is None:
        return out
    sheet = finish(pack, draft)
    if not carry.over(pack, sheet):
        return out
    room = carry.capacity(pack, sheet)
    warning = f"Too much to carry: load {carry.load(pack, sheet)} of {room}. Drop something."
    return [*out[:-1], replace(out[-1], facts=(*out[-1].facts, warning))]


def finish(pack: RulesPack, draft: JSON) -> JSON:
    """The finished sheet, in the same shape as ``new_character``."""
    open_steps = [s.title for s in steps(pack, draft) if s.open > 0]
    if open_steps or pack.creation is None:
        raise CreationError(f"choices still open: {', '.join(open_steps) or 'creation'}")
    values = _attributes(pack, draft)
    assert values is not None
    creation = pack.creation
    kit = _kit(creation, draft)
    assert kit is not None
    profession = creation.professions[draft["profession"]]
    school = draft.get("school") or (profession.schools[:1] or [None])[0]
    trained = {*draft["skills"], *([school] if school else [])}
    skills = {
        s: min(pack.max_attribute, pack.base(values[a]) * (2 if s in trained else 1))
        for s, a in pack.skills.items()
        if s not in pack.schools or s == school
    }
    hp, wp = values[pack.hp_attribute], values[pack.wp_attribute]
    kin = creation.kins[draft["kin"]]
    sheet: JSON = {
        "name": draft["name"],
        **values,
        "skills": skills,
        "hp": hp,
        "max_hp": hp,
        "wp": wp,
        "max_wp": wp,
        "conditions": [],
        "kin": draft["kin"],
        "profession": draft["profession"],
        "age": draft["age"],
        "abilities": [
            x for x in (*kin.abilities, draft.get("ability"), draft.get("solo_ability")) if x
        ],
        "memento": draft["memento"],
        "looks": draft["look"],
    }
    if draft["weakness"] != NONE:
        sheet["weakness"] = draft["weakness"]
    if draft.get("gender"):
        sheet["gender"] = draft["gender"]  # the narrator's pronouns follow it
    if draft.get("nickname"):
        sheet["nickname"] = draft["nickname"]
    movement = _movement(creation, kin, values)
    if movement is not None:
        sheet["movement"] = movement
    if kin.languages:
        sheet["languages"] = list(kin.languages)
    picks = draft.get("picks") or {}
    weapons = kit.armed(picks)
    guard = next((w for w in weapons if (r := pack.weapons.get(w)) and r.shield), None)
    first = next((w for w in weapons if w != guard), None)
    two = (w := pack.weapons.get(first or "")) is not None and w.grip == 2
    if guard and not two and (first is None or pack.at_hand > 1):  # room for both
        sheet["shield"] = guard  # a shield goes in the shield hand, beside the weapon
        weapons.remove(guard)
    room = pack.at_hand - bool(sheet.get("shield"))
    if weapons:
        sheet["weapon"] = weapons[0]
    if weapons[1:]:
        sheet["at_hand"] = weapons[1:room]
    for slot in ("armor", "helmet"):
        if getattr(kit, slot):
            sheet[slot] = getattr(kit, slot)
    items: dict[str, int] = {}
    for item in (*kit.items, *(v for k, v in picks.items() if int(k) < len(kit.choose))):
        items[item] = items.get(item, 0) + 1
    if draft.get("food") and creation.food_item:
        items[creation.food_item] = items.get(creation.food_item, 0) + draft["food"]
    if school and pack.magic:  # a mage's spells, all prepared that fit, and a grimoire
        spells = [*draft.get("spells", []), *draft.get("tricks", [])]
        sheet["spells"] = spells
        limit = pack.base(values[pack.magic.attribute])
        sheet["prepared"] = list(draft.get("spells", []))[:limit]
        if pack.magic.grimoire:
            items[pack.magic.grimoire] = 1
    if items:
        sheet["items"] = items
    if draft.get("coins") and creation.coin:
        sheet["coins"] = {creation.coin: draft["coins"]}
    return sheet
