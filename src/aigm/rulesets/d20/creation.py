"""d20 character creation, one step at a time (D-055, issue #223).

The steps, in order: kin, profession, age, name, attributes, derived ratings, trained
skills, heroic ability, weakness, gear, memento, appearance. Every list comes from the
rules pack's ``[creation]`` table, never from code (golden rule 5). A draft is plain JSON:
``{"kin", "profession", "age", "name", "rolled", "swapped", "skills", "ability",
"weakness", "kit", "memento", "look"}``, each set once chosen.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from aigm.ruleset import JSON, CreationError, CreationOption, CreationStep

if TYPE_CHECKING:
    from aigm.dice import Dice
    from aigm.rulesets.d20.pack import RulesPack

TEXT_LIMIT = 30
"""Most words in a typed name, memento or appearance."""
NONE = "none"
"""The weakness option for no weakness."""


@dataclass(frozen=True)
class Kin:
    description: str = ""
    facts: tuple[str, ...] = ()
    ability: str = ""


@dataclass(frozen=True)
class Kit:
    weapon: str | None = None
    armor: str | None = None
    items: tuple[str, ...] = ()


@dataclass(frozen=True)
class Profession:
    description: str
    key: str
    skills: tuple[str, ...]
    abilities: tuple[str, ...]
    kits: tuple[Kit, ...]


@dataclass(frozen=True)
class Age:
    extra_skills: int
    changes: dict[str, int] = field(default_factory=dict)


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


def _texts(value: object, where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        raise ValueError(f"{where} must be a list of texts")
    return tuple(value)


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
) -> Creation | None:
    """The optional ``[creation]`` table, checked against the pack's own lists."""
    if table is None:
        return None
    data = _table(table, "creation")
    count = data.get("skill_count")
    if type(count) is not int or count < 0:
        raise ValueError("creation.skill_count must be a whole number")
    kins = {
        k: Kin(
            str(row.get("description", "")),
            _texts(row.get("facts", []), f"creation.kins.{k}.facts"),
            str(row.get("ability", "")),
        )
        for k, row in _table(data.get("kins"), "creation.kins").items()
    }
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
            weapon, worn = kit.get("weapon"), kit.get("armor")
            if (weapon is not None and weapon not in weapons) or (
                worn is not None and worn not in armor
            ):
                raise ValueError(f"{where}.kits name a weapon or armor the pack lacks")
            kits.append(Kit(weapon, worn, _texts(kit.get("items", []), f"{where}.kits")))
        if not kits:
            raise ValueError(f"{where} needs at least one kit")
        abilities = _texts(row.get("abilities"), f"{where}.abilities")
        professions[name] = Profession(
            str(row.get("description", "")), key, own, abilities, tuple(kits)
        )
    ages = {}
    for name, row in _table(data.get("ages"), "creation.ages").items():
        extra, changes = row.get("extra_skills", 0), row.get("changes", {})
        if type(extra) is not int or extra < 0:
            raise ValueError(f"creation.ages.{name}.extra_skills must be a whole number")
        if not all(a in attributes and type(n) is int for a, n in changes.items()):
            raise ValueError(f"creation.ages.{name}.changes must map attributes to numbers")
        ages[name] = Age(extra, dict(changes))
    lists = {
        key: _texts(data.get(key, []), f"creation.{key}")
        for key in ("weaknesses", "mementos", "looks", "names")
    }
    return Creation(count, kins, professions, ages, **lists)


def _attributes(pack: RulesPack, draft: JSON) -> dict[str, int] | None:
    """The attributes after the swap and the age changes, or ``None`` before the roll."""
    rolled = draft.get("rolled")
    if not rolled:
        return None
    age = pack.creation.ages.get(draft.get("age") or "") if pack.creation else None
    changes = age.changes if age else {}
    top = pack.max_attribute
    return {a: max(1, min(top, rolled[a] + changes.get(a, 0))) for a in pack.attributes}


def _needed(creation: Creation, draft: JSON) -> int:
    age = creation.ages.get(draft.get("age") or "")
    return creation.skill_count + (age.extra_skills if age else 0)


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
            k, k, description=v.description, facts=(*v.facts, v.ability) if v.ability else v.facts
        )
        for k, v in creation.kins.items()
    )
    professions = tuple(
        CreationOption(
            k,
            k,
            tags=(v.key,),
            description=v.description,
            facts=(f"Key attribute: {v.key}", f"Skills: {', '.join(v.skills)}"),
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
    attribute_facts = tuple(f"{a} {rolled[a]}" for a in pack.attributes) if rolled else ()
    swaps = (
        tuple(
            CreationOption(f"swap:{a}:{b}", f"Swap {a} and {b}", family="swap")
            for i, a in enumerate(pack.attributes)
            for b in pack.attributes[i + 1 :]
        )
        if rolled and not draft.get("swapped")
        else ()
    )
    derived: tuple[str, ...] = ()
    if attributes:
        derived = (
            f"HP {attributes[pack.hp_attribute]}",
            f"WP {attributes[pack.wp_attribute]}",
            *(f"{a} {attributes[a]}" for a in pack.attributes),
        )
    chosen = tuple(draft.get("skills", []))
    skills = tuple(
        CreationOption(
            s,
            s,
            family="profession" if profession and s in profession.skills else "other",
            tags=(a,),
        )
        for s, a in pack.skills.items()
    )
    return [
        CreationStep("kin", "Kin", kins, *one("kin")),
        CreationStep("profession", "Profession", professions, *one("profession")),
        CreationStep("age", "Age", ages, *one("age")),
        CreationStep("name", "Name", listed(creation.names), *one("name"), free_text=True),
        CreationStep(
            "attributes",
            "Attributes",
            (() if rolled else (CreationOption("roll", "Roll the dice"),)) + swaps,
            0 if rolled else 1,
            (("swapped",) if draft.get("swapped") else ()),
            facts=attribute_facts,
        ),
        CreationStep("derived", "Derived ratings", facts=derived),
        CreationStep(
            "skills",
            "Trained skills",
            skills if profession and draft.get("age") else (),
            (_needed(creation, draft) - len(chosen)) if profession and draft.get("age") else 1,
            chosen,
        ),
        CreationStep(
            "ability",
            "Heroic ability",
            listed(profession.abilities) if profession else (),
            *one("ability"),
        ),
        CreationStep(
            "weakness",
            "Weakness",
            (*listed(creation.weaknesses), CreationOption(NONE, "No weakness")),
            *one("weakness"),
        ),
        CreationStep(
            "gear",
            "Gear",
            tuple(
                CreationOption(
                    f"kit{i + 1}",
                    f"Kit {i + 1}",
                    facts=tuple(x for x in (k.weapon, k.armor, *k.items) if x),
                )
                for i, k in enumerate(profession.kits)
            )
            if profession
            else (),
            *one("kit"),
        ),
        CreationStep(
            "memento", "Memento", listed(creation.mementos), *one("memento"), free_text=True
        ),
        CreationStep("look", "Appearance", listed(creation.looks), *one("look"), free_text=True),
    ]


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
    if step == "attributes":
        if choice == "roll":
            if draft.get("rolled"):
                raise CreationError("the attributes are already rolled")
            new["rolled"] = {
                a: sum(sorted(dice.roll(4, 6, label=f"{a} roll"))[1:]) for a in pack.attributes
            }
            return new
        if choice not in ids:
            raise CreationError("roll first, and swap two attributes only once")
        _, a, b = choice.split(":")
        rolled = dict(draft["rolled"])
        rolled[a], rolled[b] = rolled[b], rolled[a]
        return {**new, "rolled": rolled, "swapped": True}
    if step == "skills":
        if choice not in ids:
            raise CreationError("pick a profession and an age first, then a skill from the list")
        chosen = list(draft.get("skills", []))
        if choice in chosen:
            chosen.remove(choice)
        else:
            profession = creation.professions[draft["profession"]]
            others = [s for s in chosen if s not in profession.skills]
            extra = _needed(creation, draft) - creation.skill_count
            if len(chosen) >= _needed(creation, draft):
                raise CreationError(f"only {_needed(creation, draft)} skills can be trained")
            if choice not in profession.skills and len(others) >= extra:
                raise CreationError(f"only {extra} skills may come from outside the profession")
            chosen.append(choice)
        return {**new, "skills": chosen}
    if step == "derived":
        raise CreationError("derived ratings follow from the attributes")
    if found.free_text:
        text = " ".join(choice.split())
        if not text or len(text.split()) > TEXT_LIMIT:
            raise CreationError(f"type up to {TEXT_LIMIT} words")
        return {**new, step: text}
    if choice not in ids:
        raise CreationError(f"{choice!r} is not an option here")
    key = {"gear": "kit"}.get(step, step)
    new[key] = choice
    if step == "profession" and choice != draft.get("profession"):
        for later in ("skills", "ability", "kit"):
            new.pop(later, None)
    if step == "age" and choice != draft.get("age"):
        new.pop("skills", None)
    return new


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
            if others >= _needed(creation, draft) - creation.skill_count:
                left = [o for o in left if o.id in own]
            choice = pick(tuple(left), "skill pick")
        elif not step.options:
            raise CreationError(f"{step.title} needs typing: the pack offers nothing to pick")
        else:
            choice = pick(step.options, f"{step.id} pick")
        draft = apply(pack, draft, step.id, choice, dice)
    raise CreationError("creation did not finish")


def finish(pack: RulesPack, draft: JSON) -> JSON:
    """The finished sheet, in the same shape as ``new_character``."""
    open_steps = [s.title for s in steps(pack, draft) if s.open > 0]
    if open_steps or pack.creation is None:
        raise CreationError(f"choices still open: {', '.join(open_steps) or 'creation'}")
    values = _attributes(pack, draft)
    assert values is not None
    creation = pack.creation
    profession = creation.professions[draft["profession"]]
    kit = profession.kits[int(draft["kit"].removeprefix("kit")) - 1]
    trained = set(draft["skills"])
    skills = {
        s: min(pack.max_attribute, pack.base(values[a]) * (2 if s in trained else 1))
        for s, a in pack.skills.items()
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
        "abilities": [x for x in (kin.ability, draft["ability"]) if x],
        "memento": draft["memento"],
        "looks": draft["look"],
    }
    if draft["weakness"] != NONE:
        sheet["weakness"] = draft["weakness"]
    if kit.weapon:
        sheet["weapon"] = kit.weapon
    if kit.armor:
        sheet["armor"] = kit.armor
    if kit.items:
        sheet["items"] = dict.fromkeys(kit.items, 1)
    return sheet
