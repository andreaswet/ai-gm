"""The character sheet's layout for a d20_dr character (D-157): ability boxes, then class
features, traits and the figures :meth:`D20DR.sheet_facts` works out."""

from __future__ import annotations

from collections import Counter

from aigm.ruleset import JSON, SheetBox, SheetRow, SheetSection, SheetView
from aigm.rulesets.d20_dr import features as known_features
from aigm.rulesets.d20_dr.pack import ABILITIES, RulesPack

TERMS = {
    "strength": "Swinging a weapon, lifting, forcing a door. It also sets how much you can carry.",
    "agility": "Dodging a blow, sneaking, climbing, keeping your balance.",
    "presence": "Aiming a shot, winning people over, noticing things.",
    "toughness": "Holding out against poison, sickness, cold and pain.",
    "spirit": "Working magic, and standing up to it.",
}


def terms(pack: RulesPack) -> dict[str, str]:
    """The sheet's words in plain ones, the abilities under the pack's names (D-281)."""
    named = {
        pack.abilities[a].name if a in pack.abilities else a.capitalize(): line
        for a, line in TERMS.items()
    }
    return {
        **named,
        "HP": "How much harm you can take. At 0 you are down.",
        "Luck": "Points you can spend after a roll, for example to roll again.",
        "DR": "The number a roll has to reach. Higher is harder.",
    }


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
    held = Counter(_strings(character.get("features")))
    features = tuple(
        SheetRow(
            f"{f} ×{times}" if times > 1 else f,
            note=f"{texts.get(f, '')}{f' Now: {more}.' if more else ''}".strip(),
        )
        for f, times in held.items()
        for more in [known_features.now(pack.features, character, f)]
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
