"""The character sheet's layout for a d20_dr character (D-157): ability boxes, then class
features, weapons and armor, traits and the figures :meth:`D20DR.sheet_facts` works out."""

from __future__ import annotations

from aigm.ruleset import JSON, SheetBox, SheetRow, SheetSection, SheetView
from aigm.rulesets.d20_dr.pack import ABILITIES, RulesPack


def view(pack: RulesPack, character: JSON, facts: tuple[tuple[str, str], ...]) -> SheetView:
    boxes = tuple(
        SheetBox(name[:3].upper(), name, f"{value:+d}" if value else "0")
        for a in ABILITIES
        if type(value := character.get(a)) is int
        for name in [pack.abilities[a].name if a in pack.abilities else a.capitalize()]
    )
    klass = pack.creation.classes.get(str(character.get("class", "")))
    texts = character.get("feature_text")
    texts = texts if isinstance(texts, dict) else {}
    features = tuple(
        SheetRow(f, note=str(texts.get(f, ""))) for f in _strings(character.get("features"))
    )
    gear = tuple(
        SheetRow(label, value)
        for label, value in (
            ("Weapon", character.get("weapon")),
            ("Armor", character.get("armor_item")),
            ("Hat", character.get("hat")),
        )
        if isinstance(value, str) and value
    )
    traits = tuple(
        SheetRow(t["text"])
        for t in character.get("traits") or ()
        if isinstance(t, dict) and isinstance(t.get("text"), str)
    )
    magic = tuple(
        (title, tuple(SheetRow(n) for n in _strings(character.get(key))))
        for key, title in (("prayers", "Prayers"), ("rituals", "Rituals"))
    )
    sections = (
        SheetSection("Features", (("", features), *magic)),
        SheetSection("Weapons and armor", (("", gear),)),
        SheetSection("Traits", (("", traits),)),
        SheetSection("Notes", (("", tuple(SheetRow(k, v) for k, v in facts)),)),
    )
    known = pack.gear.conditions
    # Lasting conditions; timed ones belong to the fight panel, which knows the clock.
    conditions = tuple(
        f"{c}: {known[c].text}" if c in known and known[c].text else c
        for c in _strings(character.get("conditions"))
    )
    return SheetView(
        line=klass.name if klass else "",
        conditions=conditions,
        boxes=boxes,
        sections=tuple(
            SheetSection(s.title, groups)
            for s in sections
            if (groups := tuple((t, rows) for t, rows in s.groups if rows))
        ),
    )


def _strings(value: object) -> list[str]:
    return [v for v in value if isinstance(v, str) and v] if isinstance(value, list) else []
