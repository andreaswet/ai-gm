"""Every registered ruleset must pass these tests."""

import pytest

from aigm import registry
from aigm.dice import Dice
from aigm.ruleset import Resolution, Ruleset

IDS = registry.available()


@pytest.fixture(params=IDS)
def rs(request) -> Ruleset:
    return registry.load(request.param)


def test_at_least_one_ruleset():
    assert IDS


def test_implements_protocol(rs):
    assert isinstance(rs, Ruleset)
    assert rs.id and rs.name and rs.version


def test_new_character_matches_required_fields(rs):
    char = rs.new_character({"name": "Test"})
    for key in rs.character_schema().get("required", []):
        assert key in char


def test_schemas_are_dicts(rs):
    assert isinstance(rs.character_schema(), dict)
    assert isinstance(rs.action_schema(), dict)


def test_brief_is_text(rs):
    assert isinstance(rs.narration_brief(Resolution(success=True, summary="x")), str)


def test_same_seed_same_rolls():
    a, b = Dice(42), Dice(42)
    assert [a.roll(3, 6) for _ in range(5)] == [b.roll(3, 6) for _ in range(5)]
