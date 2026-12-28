"""A named person's profession, skills, abilities and magic in d20 (issue #329).

The book's random NPC table is not rolled (Andreas). The sheet AI picks from the pack's
lists what fits the person, the story and the setting; code checks the picks and sets the
skill levels from ``[people] skill_level``. Spells are kept but do nothing until magic
is built (#331).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from aigm.ruleset import JSON

if TYPE_CHECKING:
    from aigm.rulesets.d20.pack import RulesPack

SKILLS = (2, 4)
"""How many skills a person is good at: a few (Andreas, 2026-12-09)."""
SPELLS = 6
"""Most spells a person's record lists."""
WORDS = 6
"""Most words in a spell's name."""


def _professions(pack: RulesPack) -> dict[str, tuple[str, ...]]:
    """Each profession a person may have, with its abilities."""
    own = {k: v.abilities for k, v in (pack.creation.professions if pack.creation else {}).items()}
    people = pack.people.professions if pack.people else ()
    return {**dict.fromkeys(people, ()), **own}


def schema(pack: RulesPack) -> JSON | None:
    people = pack.people
    if people is None or people.skill_level is None or not _professions(pack):
        return None
    professions = _professions(pack)
    abilities = sorted({a for names in professions.values() for a in names})
    low, high = SKILLS
    properties: JSON = {
        "profession": {
            "enum": list(professions),
            "description": "Their profession, fitting them, the story and the setting.",
        },
        "skills": {
            "type": "array",
            "items": {"enum": list(pack.common_skills())},
            "minItems": low,
            "maxItems": high,
            "uniqueItems": True,
            "description": f"{low} to {high} skills the person is clearly good at, fitting "
            "them, the story and the setting.",
        },
    }
    if abilities:
        properties["abilities"] = {
            "type": "array",
            "items": {"enum": abilities},
            "maxItems": 1,
            "description": "Optional: one ability of their profession they have mastered.",
        }
    if people.schools:
        properties["magic"] = {
            "type": "object",
            "required": ["school", "spells"],
            "description": "Only for a person who uses magic: their school and the spells "
            "they know.",
            "properties": {
                "school": {"enum": list(people.schools)},
                "spells": {
                    "type": "array",
                    "items": {"enum": list(pack.spells)} if pack.spells else {"type": "string"},
                    "maxItems": SPELLS,
                    **(
                        {"description": "Spells of their school or general magic."}
                        if pack.spells
                        else {}
                    ),
                },
            },
        }
    return {
        "type": "object",
        "required": ["profession", "skills"],
        "description": "The person's profession and what they are good at, picked to fit "
        "them, the story and the setting.",
        "properties": properties,
    }


def stats(pack: RulesPack, picks: object) -> tuple[JSON, str | None]:
    """The record's ``profession``, ``skills``, ``abilities`` and ``magic`` from the picks."""
    if schema(pack) is None or pack.people is None or pack.people.skill_level is None:
        return {}, "this rules pack gives people no stats"
    if not isinstance(picks, dict):
        return {}, "stats must be an object"
    professions = _professions(pack)
    profession, skills = picks.get("profession"), picks.get("skills")
    if profession not in professions:
        return {}, f"{profession!r} is not a profession in the rules pack"
    low, high = SKILLS
    if (
        not isinstance(skills, list)
        or not low <= len(skills) <= high
        or len(set(skills)) != len(skills)
        or any(s not in pack.common_skills() for s in skills)
    ):
        return {}, f"skills must be {low} to {high} different skills from the rules pack"
    level = min(pack.people.skill_level, pack.max_attribute)
    out: JSON = {"profession": profession, "skills": dict.fromkeys(skills, level)}
    abilities = picks.get("abilities") or []
    if not isinstance(abilities, list) or len(abilities) > 1:
        return {}, "abilities must list at most one ability"
    if any(a not in professions[profession] for a in abilities):
        return {}, f"abilities must come from the {profession}'s list"
    if abilities:
        out["abilities"] = list(abilities)
    magic = picks.get("magic")
    if magic is not None:
        spells = magic.get("spells") if isinstance(magic, dict) else None
        if (
            not isinstance(magic, dict)
            or magic.get("school") not in pack.people.schools
            or not isinstance(spells, list)
            or len(spells) > SPELLS
            or not all(isinstance(s, str) and 0 < len(s.split()) <= WORDS for s in spells)
        ):
            return {}, "magic needs a school from the rules pack and short spell names"
        names = [" ".join(s.split()) for s in spells]
        fits = (magic["school"], "general")
        if pack.spells and any(
            n not in pack.spells or pack.spells[n].school not in fits for n in names
        ):
            return {}, "magic spells must be the pack's spells of their school or general magic"
        out["magic"] = {"school": magic["school"], "spells": names}
        if magic["school"] in pack.schools:  # the school is a skill they cast with (D-101)
            out["skills"][magic["school"]] = level
    return out, None
