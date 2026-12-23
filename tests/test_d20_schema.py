"""The d20 action schema lives in its own module (issue #804) and keeps its shape."""

from __future__ import annotations

from pathlib import Path

from aigm import registry
from aigm.rulesets.d20 import ACTIVITY_TIME, D20, schema

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"


def test_time_fields_offer_the_activity_units_the_rules_know() -> None:
    assert schema.TIME_FIELDS["unit"]["enum"] == list(ACTIVITY_TIME)


def test_the_ruleset_hands_out_the_module_s_schema() -> None:
    rules = registry.load("d20", SAMPLE)
    assert isinstance(rules, D20)
    built = schema.action_schema(rules)
    assert rules.action_schema() == built
    kinds = [option["properties"]["kind"]["const"] for option in built["oneOf"]]
    assert len(kinds) == len(set(kinds)) and "test" in kinds and "attack" in kinds
