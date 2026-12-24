"""The character sheet's layout for a d20 character (D-157): attribute boxes with the damage
bonus, skills under the attribute they use, then abilities, weapons and the rest."""

from __future__ import annotations

from collections.abc import Callable

from aigm.ruleset import JSON, SheetBox, SheetRow, SheetSection, SheetView
from aigm.rulesets.d20.pack import RulesPack

RAISED = "◆"
MARKED = "✓"

TERMS = {
    "STR": "Hitting hard, lifting, holding on. It also sets how much you can carry.",
    "CON": "Holding out against poison, cold, hunger and hard days.",
    "AGL": "Moving fast and quietly, and keeping your balance.",
    "INT": "Knowing things, spotting things and working things out.",
    "WIL": "Keeping your nerve. It feeds the strength your abilities draw on.",
    "CHA": "Talking, bluffing and getting people to like you.",
}


def terms(pack: RulesPack) -> dict[str, str]:
    """The sheet's words in plain ones, for the attributes this pack has (D-281)."""
    return {
        **{a: TERMS[a] for a in pack.attributes if a in TERMS},
        "HP": "How much harm you can take. At 0 you are down.",
        "WP": "What your abilities and spells cost. Rest brings it back.",
        "Load": "How much you carry, and how much you can carry.",
        "Boon": "An extra die on your roll. The best one counts.",
        "Bane": "An extra die on your roll. The worst one counts.",
    }


def view(pack: RulesPack, character: JSON, bonus: Callable[[str], int | None]) -> SheetView:
    """``bonus`` gives the sides of an attribute's damage bonus die, or 0 or ``None``."""
    conditions = [c for c in _strings(character.get("conditions")) if c in pack.conditions]
    harmed = {pack.conditions[c]: c for c in conditions}
    boxes = tuple(
        SheetBox(
            a,
            a,
            str(character[a]),
            note=f"+D{sides}" if (sides := bonus(a)) else "",
            harmed=harmed.get(a, ""),
        )
        for a in pack.attributes
        if type(character.get(a)) is int
    )
    # Abilities have their own drawer and gear the sheet's Items tab (D-175).
    sections = [s for s in (_skills(pack, character),) if s]
    if about := _about(character):
        sections.append(about)
    line = " · ".join(
        _word(v) for k in ("kin", "profession", "age") if isinstance(v := character.get(k), str)
    )
    return SheetView(
        line=line,
        conditions=tuple(f"{c}: bane on {pack.conditions[c]} rolls" for c in conditions),
        boxes=boxes,
        sections=tuple(sections),
    )


def _skills(pack: RulesPack, character: JSON) -> SheetSection | None:
    held = character.get("skills")
    if not isinstance(held, dict) or not held:
        return None
    marks = set(_strings(character.get("marks")))
    school = pack.magic.attribute if pack.magic else None
    groups: dict[str, list[SheetRow]] = {}
    for name, value in held.items():
        attribute = pack.skills.get(name) or school
        if type(value) is not int or attribute not in pack.attributes:
            continue
        score = character.get(attribute)
        top = pack.base_chance[-1][0] if pack.base_chance else 0
        base = pack.base(score) if type(score) is int and score <= top else None
        # Training and practice both raise a skill and the sheet keeps no record of which,
        # so the mark and note say only how far it stands above the base chance.
        raised = base is not None and value > base
        note = f"Base chance {base} from {attribute} {score}" if base is not None else ""
        if raised:
            note += f", +{value - base} from training and practice"
        mark = RAISED if raised else ""
        if name in marks:
            mark += MARKED
        groups.setdefault(attribute, []).append(SheetRow(name, str(value), mark, note))
    legend = f"{RAISED} above base chance" + (f" · {MARKED} marked to improve" if marks else "")
    ordered = tuple((a, tuple(groups[a])) for a in pack.attributes if a in groups)
    return SheetSection("Skills", ordered, legend)


ABOUT = (("weakness", "Weakness"), ("memento", "Memento"), ("looks", "Looks"),
         ("languages", "Languages"), ("movement", "Movement"))  # fmt: skip


def _about(character: JSON) -> SheetSection | None:
    rows = []
    for key, label in ABOUT:
        value = character.get(key)
        if type(value) is int:
            rows.append(SheetRow(label, str(value)))
        elif text := ", ".join(_strings(value)):
            rows.append(SheetRow(label, text))
    return SheetSection("About", (("", tuple(rows)),)) if rows else None


def _strings(value: object) -> list[str]:
    """A string or list of strings as a list; anything else as none."""
    if isinstance(value, str):
        return [value] if value else []
    if isinstance(value, list):
        return [v for v in value if isinstance(v, str) and v]
    return []


def _word(key: str) -> str:
    """A pack key such as ``mallard`` or ``young`` as the player reads it."""
    text = key.replace("_", " ")
    return text[:1].upper() + text[1:]
