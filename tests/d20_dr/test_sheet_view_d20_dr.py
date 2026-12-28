"""The parts of ``tests/test_sheet_view.py`` that play with the d20_dr rules."""

from __future__ import annotations


def test_d20_dr_sheet_shows_signed_abilities_and_its_facts_as_notes() -> None:
    from aigm.rulesets.d20_dr.effects import Condition
    from aigm.rulesets.d20_dr.sheet_view import view

    class Pack:
        abilities: dict = {}

        class creation:  # noqa: N801
            classes: dict = {}

        class gear:  # noqa: N801
            conditions = {"poisoned": Condition("poisoned", "Tests are harder.")}

    sheet = view(
        Pack(),
        {
            "strength": 2,
            "agility": -1,
            "spirit": 0,
            "luck_die": 4,
            "features": ["Grit"],
            "conditions": ["poisoned", "odd"],
        },
        (("Spells", "Hush (rank 1)"),),
    )
    assert [(b.short, b.value) for b in sheet.boxes] == [("STR", "+2"), ("AGI", "-1"), ("SPI", "0")]
    assert [s.title for s in sheet.sections] == ["Features", "Notes"]
    assert sheet.conditions == ("poisoned: Tests are harder.", "odd")
    assert "luck_die" not in repr(sheet)
