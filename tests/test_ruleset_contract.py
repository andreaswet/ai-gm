"""Every registered ruleset must pass these tests."""

from pathlib import Path

import pytest

from aigm import registry
from aigm.core.clock import check_units
from aigm.dice import Dice
from aigm.ruleset import (
    DANGER_WORDS,
    Action,
    AttackRecord,
    Choice,
    Foe,
    FoeTurn,
    Resolution,
    RollCard,
    Ruleset,
)

IDS = registry.available()
RULES = Path(__file__).resolve().parents[1] / "playtests" / "rules"
"""The made-up rules packs in the repo, for rulesets that read one (D-024): a ruleset's own
``<id>-sample`` folder, else ``sample`` (D-122)."""


def sample_rules(ruleset_id: str) -> Path:
    own = RULES / f"{ruleset_id}-sample"
    return own if own.is_dir() else RULES / "sample"


@pytest.fixture(params=IDS)
def rs(request) -> Ruleset:
    pack = sample_rules(request.param) if registry.uses_rules_pack(request.param) else None
    return registry.load(request.param, pack)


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


def test_roll_cards_for_foe_attacks_and_none_for_nothing(rs):
    assert rs.roll_cards(Resolution(success=True, summary="x")) == []
    action = Action("freeform", "pc", foes=(Foe("foe"),))
    result = rs.resolve_attacks(action, None, _fight(rs), Dice(3))
    cards = rs.roll_cards(result)
    assert cards and all(isinstance(card, RollCard) for card in cards)
    assert cards[-1].title == "Brute → Hero"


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
        (attack,) = result.foe_attacks
        assert (attack.attacker, attack.target) == ("Brute", "Hero")
        assert type(attack.hit) is bool and type(attack.damage) is int
        assert attack.damage >= 0 and (attack.hit or attack.damage == 0)


def test_attacks_keep_the_actions_resolution_first(rs):
    own = Resolution(
        success=True,
        summary="Hero attacks Brute",
        details={
            "attack": {"name": "Hero", "target": "Brute", "hit": True, "damage": 1},
            "loud": True,
        },
    )
    action = Action("freeform", "pc", foes=(Foe("foe", "tough"),))
    result = rs.resolve_attacks(action, own, _fight(rs), Dice(3))
    assert (result.success, result.summary) == (True, "Hero attacks Brute")
    assert result.player_attack == AttackRecord("Hero", "Brute", True, 1)
    assert result.details["loud"] is True


def test_invalid_attack_records_are_skipped():
    valid_foe = {"name": "Brute", "hit": False, "damage": 0}
    resolution = Resolution(
        True,
        "",
        details={
            "attack": {"name": "Hero", "hit": True, "damage": 1},
            "attacks": [{"name": "Scout", "hit": True}, valid_foe],
            "defender": "Hero",
        },
    )
    assert resolution.player_attack is None
    assert resolution.foe_attacks == (AttackRecord("Brute", "Hero", False, 0),)
    del resolution.details["defender"]
    assert resolution.foe_attacks == ()


def test_health_is_current_and_max_or_none(rs):
    health = rs.health(rs.new_character({"name": "Test"}))
    assert health is None or (isinstance(health, tuple) and 0 <= health[0] <= health[1])
    assert rs.health({"name": "Nobody"}) is None


def test_same_seed_same_rolls():
    a, b = Dice(42), Dice(42)
    assert [a.roll(3, 6) for _ in range(5)] == [b.roll(3, 6) for _ in range(5)]


def test_choices_are_a_list_and_empty_without_a_roll(rs):
    state = _fight(rs)
    choices = rs.choices(Action("freeform", "pc"), Resolution(success=True, summary=""), state)
    assert choices == []


def test_defence_choices_are_a_list_and_leave_the_dice_to_the_caller(rs):
    state = _fight(rs)
    action = Action("freeform", "pc", foes=(Foe("foe"),))
    for seed in range(5):
        offered = rs.defence_choices(action, Resolution(True, ""), state, Dice(seed))
        assert isinstance(offered, list) and all(isinstance(c, Choice) for c in offered)


def test_upkeep_and_campaign_over_leave_a_healthy_party_alone(rs):
    state = _fight(rs)
    result = rs.upkeep(state, Dice(1))
    assert result is None or isinstance(result, Resolution)
    assert rs.campaign_over(state, ["pc"]) is False
    assert rs.cannot_act(Action("freeform", "pc"), state) is None


def test_clock_units_are_valid(rs):
    check_units(rs.clock_units())


def test_turn_of_is_none_without_a_fight(rs):
    state = _fight(rs)
    state = {**state, "fight": None}
    assert rs.turn_of(state) is None


def test_foe_target_is_none_or_a_choice_of_characters(rs):
    state = _fight(rs)
    action = Action("freeform", "pc", foes=(Foe("foe"),))
    turn = rs.foe_target(action, Resolution(True, ""), state, Dice(1))
    assert turn is None or (isinstance(turn, FoeTurn) and (len(turn.targets) > 1 or turn.waits))
