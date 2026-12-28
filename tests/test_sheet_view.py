"""The character sheet drawn from the ruleset's layout (D-157, issue #450)."""

from __future__ import annotations

from aigm.ruleset import SheetLayout
from aigm.rulesets.simple_d6 import SimpleD6


def test_simple_d6_sheet_has_its_four_attributes_as_boxes() -> None:
    rules = SimpleD6()
    assert isinstance(rules, SheetLayout)
    view = rules.sheet_view(rules.new_character({"name": "Rowan", "body": 4}))
    assert [(b.short, b.value) for b in view.boxes] == [
        ("BOD", "4"),
        ("MIN", "2"),
        ("REF", "2"),
        ("CHA", "2"),
    ]
