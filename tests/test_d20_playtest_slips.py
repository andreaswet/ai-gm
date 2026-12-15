"""Rule slips from the play-test of 15 December 2026 (issue #536)."""

from __future__ import annotations

from pathlib import Path

from test_d20_attacks import RS, Scripted, _state
from test_d20_npc_combat import setup

from aigm.core import GameState
from aigm.pipeline.intent import _intent_schema
from aigm.rulesets.d20 import with_rules_pack
from aigm.rulesets.d20.npc_combat import DefendedAttack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RULES = with_rules_pack(SAMPLE)


def test_no_critical_pick_when_the_doubled_dice_already_fell_the_foe() -> None:
    state = _state(hp=5, max_hp=5)
    action = RS.press("pc", "attack", "orc", state)
    result = RS.resolve(action, state, Scripted(1, 4, 6, 3))  # 13 damage on 5 HP
    assert result.details["crit"] and result.details["attack"]["damage"] >= 5
    assert RS.choices(action, result, state) == []
    standing = _state(hp=20, max_hp=20)
    result = RS.resolve(action, standing, Scripted(1, 4, 6, 3))
    assert [c.id for c in RS.choices(action, result, standing)][0] == "crit_damage"


def test_a_foe_dodges_a_critical_hit_only_with_a_dragon() -> None:
    state = setup().to_json()  # Rook dodges on 19
    pressed = RULES.press("p", "attack", "rook", state)
    action = DefendedAttack(pressed.kind, pressed.actor, pressed.params, defence="dodge")
    dodged = RULES.resolve(action, state, Scripted(1, 5, 4, 4, 3))  # a crit, a dodge of 5
    assert dodged.details["reaction"]["roll"] == 5 and not dodged.details.get("defended")
    assert dodged.details["attack"]["hit"]
    dragon = RULES.resolve(action, state, Scripted(1, 1, 4, 4, 3))  # a dragon dodges it
    assert dragon.details.get("defended") and not dragon.details["attack"]["hit"]


def test_the_intent_always_answers_whether_anyone_attacks_by_surprise() -> None:
    assert "surprise" in _intent_schema()["required"]


def test_the_vale_map_counts_for_pathfinding() -> None:
    # Pathfinding gives a bane for no map, unless the setting's map is the party's (D-129).
    from aigm.dice import Dice
    from aigm.rulesets.d20 import roll_under
    from aigm.rulesets.d20.journey import Terrain, _guide_roll

    rule = RULES.pack.journey
    assert rule is not None and rule.map
    char = {"kind": "character", **RULES.new_character({"name": "Qwucksum"})}
    slip: list[list[str]] = []
    _guide_roll(RULES, char, "Qwucksum", rule, Terrain(), Dice(1), slip, roll_under)
    assert ["Bane", f"no {rule.map}"] in slip
    slip = []
    _guide_roll(RULES, char, "Qwucksum", rule, Terrain(), Dice(1), slip, roll_under, True)
    assert ["Bane", f"no {rule.map}"] not in slip


def test_the_game_state_tells_the_ruleset_about_the_map() -> None:
    assert GameState(has_map=True).to_json()["has_map"] is True


def test_no_shove_when_the_hit_takes_the_foe_down() -> None:
    """Issue #562: the Shove choice needs a foe still standing."""
    standing = _state(MIG=11)
    action = RS.press("pc", "attack", "orc", standing)
    result = RS.resolve(action, standing, Scripted(5, 4, 3))
    assert "shove" in [c.id for c in RS.choices(action, result, standing)]
    low = _state(MIG=11, hp=1, max_hp=1)
    result = RS.resolve(action, low, Scripted(5, 4, 3))
    assert result.details["attack"]["damage"] >= 1
    assert RS.choices(action, result, low) == []
