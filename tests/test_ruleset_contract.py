"""Every registered ruleset must pass these tests."""

import pytest

from aigm import registry
from aigm.dice import Dice
from aigm.ruleset import DANGER_WORDS, Action, Foe, Resolution, Ruleset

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


def _fight(rs: Ruleset) -> dict:
    player = {"kind": "character", **rs.new_character({"name": "Hero"})}
    foe = {"kind": "character", "name": "Brute"}
    return {"entities": {"pc": player, "foe": foe}}


@pytest.mark.parametrize("danger", [*DANGER_WORDS, None])
def test_foes_attacks_are_seeded_valid_and_briefed(rs, danger):
    action = Action("freeform", "pc", foes=(Foe("foe", danger),))
    for seed in range(20):
        result = rs.resolve_attacks(action, None, _fight(rs), Dice(seed))
        assert result == rs.resolve_attacks(action, None, _fight(rs), Dice(seed))
        assert all(rs.validate_delta(d, _fight(rs)) for d in result.deltas)
        assert isinstance(rs.narration_brief(result), str)


def test_attacks_keep_the_actions_resolution_first(rs):
    own = Resolution(success=True, summary="Hero shouts", details={"loud": True})
    action = Action("freeform", "pc", foes=(Foe("foe", "tough"),))
    result = rs.resolve_attacks(action, own, _fight(rs), Dice(3))
    assert (result.success, result.summary) == (True, "Hero shouts")
    assert result.details["loud"] is True


def test_health_is_current_and_max_or_none(rs):
    health = rs.health(rs.new_character({"name": "Test"}))
    assert health is None or (isinstance(health, tuple) and 0 <= health[0] <= health[1])
    assert rs.health({"name": "Nobody"}) is None


def test_same_seed_same_rolls():
    a, b = Dice(42), Dice(42)
    assert [a.roll(3, 6) for _ in range(5)] == [b.roll(3, 6) for _ in range(5)]
