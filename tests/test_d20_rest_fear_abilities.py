"""Abilities that work on a stretch rest or against fear (D-093, issue #355)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm.core import GameState
from aigm.core.delta import apply_delta
from aigm.dice import Dice
from aigm.ruleset import JSON, Action, IntentError, Pick, Resolution
from aigm.rulesets.d20 import D20
from aigm.rulesets.d20.pack import load_rules_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RULES = D20(load_rules_pack(SAMPLE))


def _char(name: str, *abilities: str, **extra: object) -> JSON:
    return {
        "kind": "character",
        **RULES.new_character({"name": name}),
        "abilities": list(abilities),
        **extra,
    }


def _state(pc: JSON, **others: JSON) -> JSON:
    entities = {"pc": pc, **others}
    return {
        "entities": entities,
        "party": ["pc"],
        "scene": {"location": None, "present": list(entities), "summary": ""},
        "fight": None,
    }


def _apply(state: JSON, result: Resolution) -> JSON:
    world = GameState.from_json(state)
    for delta in result.deltas:
        world = apply_delta(world, delta)
    return world.to_json()


def _rest(state: JSON, seed: int = 3, **params: object) -> Resolution:
    action = Action(
        "rest", "pc", {"unit": "stretch", "interrupted": False, "reason": "a quiet glade", **params}
    )
    return RULES.resolve(action, state, Dice(seed))


def _hurt(*abilities: str, wp: int = 10) -> JSON:
    return _char("Wren", *abilities, hp=1, wp=wp, conditions=["worn", "glum"])


def test_a_paid_rest_ability_heals_more_only_when_named_and_paid() -> None:
    state = _state(_hurt("Quick mend"))
    plain = _rest(state)
    assert "abilities" not in plain.details
    dice = Dice(3)
    action = Action(
        "rest",
        "pc",
        {"unit": "stretch", "interrupted": False, "reason": "quiet", "abilities": ["Quick mend"]},
    )
    used = RULES.resolve(action, state, dice)
    after = _apply(state, used)["entities"]["pc"]
    rolled = {r.label: sum(r.results) for r in dice.log}
    healed = 1 + rolled["Wren rest HP"] + rolled["Wren Quick mend HP"]
    assert after["hp"] == min(after["max_hp"], healed)
    assert after["wp"] == min(after["max_wp"], 10 - 2 + rolled["Wren rest WP"])
    assert used.details["abilities"][0]["name"] == "Quick mend"
    with pytest.raises(IntentError, match="needs 2 WP"):
        _rest(_state(_hurt("Quick mend", wp=1)), abilities=["Quick mend"])
    with pytest.raises(IntentError, match="no rest ability"):
        _rest(_state(_hurt()), abilities=["Quick mend"])


def test_the_wp_is_paid_before_the_rest_heals() -> None:
    state = _state(_hurt("Quick mend", wp=2))
    dice = Dice(3)
    action = Action(
        "rest",
        "pc",
        {"unit": "stretch", "interrupted": False, "reason": "quiet", "abilities": ["Quick mend"]},
    )
    after = _apply(state, RULES.resolve(action, state, dice))["entities"]["pc"]
    (rest_wp,) = (sum(r.results) for r in dice.log if r.label.endswith("rest WP"))
    assert after["wp"] == min(after["max_wp"], rest_wp)


def test_a_free_kin_rest_ability_always_works_and_clears_another_condition() -> None:
    state = _state(_hurt("Still mind"))
    result = _rest(state)
    after = _apply(state, result)["entities"]["pc"]
    assert after["conditions"] == []
    assert {row[1].split()[1] for row in result.details["slip"] if row[0] == "Still mind"} == {
        "HP",
        "WP",
    }
    assert "recovery from worn, glum" in result.summary


def test_the_rest_buttons_offer_a_paid_rest_ability() -> None:
    state = _state(_hurt("Quick mend"))
    panel = RULES.panel("pc", state)
    assert panel is not None
    button = next(b for b in panel.buttons if b.id == "rest_stretch+Quick mend")
    assert button.enabled
    action = RULES.press("pc", button.id, "glum", state)
    assert action.params == {"unit": "stretch", "condition": "glum", "abilities": ["Quick mend"]}
    poor = RULES.panel("pc", _state(_hurt("Quick mend", wp=1)))
    assert poor is not None
    greyed = next(b for b in poor.buttons if b.id == "rest_stretch+Quick mend")
    assert not greyed.enabled and "2 WP" in greyed.reason


def _fear_state(**pc: object) -> JSON:
    return _state(
        _char("Rin", **pc),
        ash=_char("Ash", "Unshaken", companion=True),
    )


def _fear(state: JSON, *targets: str, seed: int = 6) -> tuple[Action, Resolution]:
    action = Action("fear", "pc", {"targets": list(targets), "reason": "a dark figure"})
    return action, RULES.resolve(action, state, Dice(seed))


def test_a_player_can_resist_fear_with_an_ability_after_failing() -> None:
    state = _fear_state(abilities=["Unshaken"])
    action, result = _fear(state, "pc")
    offered = [c.id for c in RULES.choices(action, result, state)]
    assert offered == ["push", "fearless"]
    done = RULES.choose(action, result, Pick("fearless"), state, Dice(6))
    row = done.details["fear"][0]
    assert row["fearless"] == "Unshaken" and row["success"]
    assert "draw" not in row
    assert _apply(state, done)["entities"]["pc"]["wp"] == state["entities"]["pc"]["wp"] - 3


def test_fear_ability_needs_the_wp_and_the_ability() -> None:
    state = _fear_state(abilities=["Unshaken"], wp=2)
    action, result = _fear(state, "pc")
    assert [c.id for c in RULES.choices(action, result, state)] == ["push"]
    with pytest.raises(IntentError):
        RULES.choose(action, result, Pick("fearless"), state, Dice(6))


def test_a_companion_with_the_ability_resists_without_rolling() -> None:
    state = _fear_state()
    _, result = _fear(state, "ash")
    row = result.details["fear"][0]
    assert row == {"id": "ash", "name": "Ash", "success": True, "fearless": "Unshaken"}
    assert _apply(state, result)["entities"]["ash"]["wp"] == state["entities"]["ash"]["wp"] - 3


def test_the_drawer_says_where_rest_and_fear_abilities_work() -> None:
    state = _state(_char("Wren", "Quick mend", "Still mind", "Unshaken"))
    notes = {row.name: row.note for row in RULES.ability_rows("pc", state)}
    assert notes == {
        "Quick mend": "Pick Stretch rest with it.",
        "Still mind": "Works on every stretch rest.",
        "Unshaken": "Offered when fear strikes.",
    }
