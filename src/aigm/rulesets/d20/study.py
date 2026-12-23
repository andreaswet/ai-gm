"""Learning magic (D-101, issue #387): a spell from a teacher or a found grimoire, a trick,
writing a spell into the caster's own grimoire, and a new school."""

from __future__ import annotations

from typing import TYPE_CHECKING

from aigm.core.names import entity_title
from aigm.finds import GRIMOIRES, records
from aigm.ruleset import JSON, Action, IntentError, Resolution
from aigm.rulesets.d20 import magic, treasure

if TYPE_CHECKING:
    from aigm.dice import Dice
    from aigm.rulesets.d20 import D20, _Changes
    from aigm.rulesets.d20.pack import RulesPack

UNRECORDED = "unrecorded"
"""Sheet entry: spells known but not yet written into the caster's own grimoire."""
TALENT_SCHOOLS = "talent_schools"
"""Sheet entry: schools learned with a ``school`` ability; each copy of it allows one."""
WEEK_DAYS = 7


def unrecorded(char: JSON) -> list[str]:
    value = char.get(UNRECORDED)
    return [s for s in value if isinstance(s, str)] if isinstance(value, list) else []


def _found_grimoires(char: JSON, state: JSON) -> dict[str, list[str]]:
    """The rolled grimoires the character carries and their spells (issue #593)."""
    table = (state.get("campaign") or {}).get(GRIMOIRES) or {}
    items = char.get("items") if isinstance(char.get("items"), dict) else {}
    return {k: list(v) for k, v in table.items() if items.get(k) and isinstance(v, list)}


def _present(state: JSON, eid: object, actor: str) -> JSON:
    if not isinstance(eid, str) or eid == actor or eid not in state["entities"]:
        raise IntentError("name a teacher who is here")
    if eid not in (state.get("scene") or {}).get("present", []):
        raise IntentError(f"{entity_title(state['entities'][eid]) or eid} isn't here")
    return state["entities"][eid]


def learn_spell(rules: D20, action: Action, state: JSON, dice: Dice) -> Resolution:
    """Learn a spell: a trick takes a stretch and no roll; a spell takes a shift, an
    advancement mark on its school, and a roll of the magic attribute (a boon with a
    teacher) or of the pack's study skill from a found grimoire."""
    from aigm.rulesets.d20 import ACTIVITY_TIME, _Changes, roll_under

    rules._outside_fight(action, state)
    pack, params, actor = rules.pack, action.params, action.actor
    char = state["entities"][actor]
    who = entity_title(char) or actor
    name = params.get("spell")
    if pack.magic is None or not isinstance(name, str) or name not in pack.spells:
        raise IntentError(f"there is no spell {name!r}")
    spell = pack.spells[name]
    if name in magic.known(char):
        raise IntentError(f"{who} already knows {name}")
    skills = char.get("skills") or {}
    school = magic.school_of(pack.magic, spell, skills)
    if school is None:
        raise IntentError(f"{who} has no school that casts {name}")
    have = {*magic.known(char), *(s for s in pack.magic.schools if isinstance(skills.get(s), int))}
    if spell.prerequisite and not have & set(spell.prerequisite):
        raise IntentError(f"{name} needs one of {', '.join(spell.prerequisite)} first")
    source = params.get("source")
    if source not in ("teacher", "grimoire"):
        raise IntentError("learn from a teacher or a grimoire")
    books = _found_grimoires(char, state)
    if source == "grimoire" and books and not any(name in held for held in books.values()):
        listed = "; ".join(f"{k}: {', '.join(v) or 'nothing'}" for k, v in books.items())
        raise IntentError(f"{name} is not in a grimoire {who} carries ({listed})")
    boons: list[str] = []
    if source == "teacher":
        teacher = _present(state, params.get("teacher"), actor)
        if name not in magic.known(teacher):
            raise IntentError(f"{entity_title(teacher) or 'The teacher'} doesn't know {name}")
        boons.append("a teacher")
    changes = _Changes(state)
    marks = list(char.get("marks") or [])
    if not spell.trick:
        if school not in marks:
            raise IntentError(f"learning a spell takes an advancement mark on {school}")
        changes.set(actor, "marks", [m for m in marks if m != school])
    unit = "stretch" if spell.trick else "shift"
    details = rules._elapse(state, changes, ACTIVITY_TIME[unit], dice, actor)
    slip = [["Time", f"a {unit}"]]
    if died := _died(changes, actor, details, slip, f"{name} is not learned"):
        return died
    char = changes[actor]  # as the time spent studying left them (issue #799)
    if spell.trick:
        success = True
    else:
        skill = pack.magic.attribute if source == "teacher" else pack.magic.study_skill
        _, chance = rules._target(char, skill, who)
        banes = rules._condition_banes(char, pack.skills.get(skill, skill), skill)
        boons = [*boons, *treasure.item_boons(char, skill, records(state))]  # D-137
        roll = roll_under(chance, boons, banes, dice, f"{who} {skill} roll")
        success = roll.success
        slip += [["Mark used", school], *(["Boon", b] for b in boons)]
        slip += [["Bane", b] for b in banes]
        slip.append(["Roll", f"{skill} {roll.kept} against {chance}"])
        details.update(skill=skill, target=chance, roll=roll.kept, natural=roll.natural)
    if success:
        changes.set(actor, "spells", [*magic.known(char), name])
        if not spell.trick:
            changes.set(actor, UNRECORDED, [*unrecorded(char), name])
    where = "from a teacher" if source == "teacher" else "from a grimoire"
    summary = f"{who} studies {name} {where} for a {unit}: " + (
        "learned" if success else "not learned this time"
    )
    if success and not spell.trick:
        summary += "; it still has to be written into their own grimoire"
    return Resolution(success, summary, changes.deltas, {**details, "slip": slip})


def record_spell(rules: D20, action: Action, state: JSON, dice: Dice) -> Resolution:
    """Write a learned spell into the caster's own grimoire: a shift."""
    from aigm.rulesets.d20 import SHIFT, _Changes, casting

    rules._outside_fight(action, state)
    char = state["entities"][action.actor]
    who = entity_title(char) or action.actor
    name = action.params.get("spell")
    if name not in unrecorded(char):
        raise IntentError(f"{who} has no unwritten spell {name!r}")
    if not casting.has_grimoire(rules, char):
        raise IntentError(f"{who} has no grimoire to write in")
    changes = _Changes(state)
    details = rules._elapse(state, changes, SHIFT, dice, action.actor)
    if died := _died(changes, action.actor, details, [], f"{name} is not written down", "writing"):
        return died
    changes.set(action.actor, UNRECORDED, [s for s in unrecorded(char) if s != name])
    return Resolution(
        True, f"{who} spends a shift writing {name} into their grimoire", changes.deltas, details
    )


def _died(
    changes: _Changes, actor: str, details: JSON, slip: list, lost: str, task: str = "study"
) -> Resolution | None:
    """A student who died while the study time passed learns nothing (issue #799)."""
    if not changes[actor].get("dead"):
        return None
    who = changes.name(actor)
    summary = f"{who} dies before the {task} is done: {lost}"
    return Resolution(False, summary, changes.deltas, {**details, "slip": slip})


def _is_school(pack: RulesPack, name: object) -> bool:
    ability = pack.abilities.get(name) if isinstance(name, str) else None
    return ability is not None and ability.effect == "school"


def learn_school(rules: D20, action: Action, state: JSON, dice: Dice) -> Resolution:
    """A new school, for one with the ability for it: a week with a teacher of the school,
    then a roll of the magic attribute. Learned, it starts at its base chance."""
    from aigm.rulesets.d20 import DAY, _Changes, roll_under

    rules._outside_fight(action, state)
    pack, actor = rules.pack, action.actor
    char = state["entities"][actor]
    who = entity_title(char) or actor
    school = action.params.get("school")
    if pack.magic is None or school not in pack.magic.schools:
        raise IntentError(f"there is no school {school!r}")
    skills = char.get("skills") or {}
    if isinstance(skills.get(school), int):
        raise IntentError(f"{who} already knows {school}")
    talents = [n for n in char.get("abilities") or [] if _is_school(pack, n)]
    learned = char.get(TALENT_SCHOOLS) or []
    if len(learned) >= len(talents):
        raise IntentError(
            f"{who} needs the ability to learn a new school"
            + (", once for each school" if talents else "")
        )
    teacher = _present(state, action.params.get("teacher"), actor)
    if not isinstance((teacher.get("skills") or {}).get(school), int):
        raise IntentError(f"{entity_title(teacher) or 'The teacher'} doesn't know {school}")
    changes = _Changes(state)
    details = rules._elapse(state, changes, WEEK_DAYS * DAY, dice, actor)
    if died := _died(changes, actor, details, [["Time", "a week"]], f"{school} is not learned"):
        return died  # no roll, no skill and no school talent used (issue #799)
    char = changes[actor]
    skills = char.get("skills") or {}
    attribute = pack.magic.attribute
    _, chance = rules._target(char, attribute, who)
    banes = rules._condition_banes(char, attribute, attribute)
    roll = roll_under(chance, [], banes, dice, f"{who} {attribute} roll")
    if roll.success:
        changes.set(actor, "skills", {**skills, school: pack.base(char[attribute])})
        changes.set(actor, TALENT_SCHOOLS, [*learned, school])
    summary = f"{who} studies {school} for a week: " + (
        "they can now cast its magic" if roll.success else "it doesn't come to them this time"
    )
    slip = [["Time", "a week"], *(["Bane", b] for b in banes)]
    slip.append(["Roll", f"{attribute} {roll.kept} against {chance}"])
    details.update(roll=roll.kept, target=chance, natural=roll.natural, slip=slip)
    return Resolution(roll.success, summary, changes.deltas, details)


def schema(rules: D20) -> list[JSON]:
    """The study actions, when the pack has spells."""
    from aigm.rulesets.d20.schema import _action_spec

    pack = rules.pack
    if pack.magic is None or not pack.spells:
        return []
    spell = {"enum": list(pack.spells)}
    return [
        _action_spec(
            "learn_spell",
            "Outside a fight: learn a new spell or trick from a teacher who is here or from "
            "a grimoire the actor has found.",
            {
                "spell": spell,
                "source": {"enum": ["teacher", "grimoire"]},
                "teacher": {"type": "string", "description": "The teacher's exact ID."},
            },
            "spell",
            "source",
        ),
        _action_spec(
            "record_spell",
            "Outside a fight: write a learned spell into the actor's own grimoire (a shift).",
            {"spell": spell},
            "spell",
        ),
        _action_spec(
            "learn_school",
            "Outside a fight: study a new school of magic with a teacher for a week.",
            {
                "school": {"enum": list(pack.magic.schools)},
                "teacher": {"type": "string", "description": "The teacher's exact ID."},
            },
            "school",
            "teacher",
        ),
    ]
