"""Upkeep's notes join the action's for the narrator, not replace them."""

from __future__ import annotations

from types import SimpleNamespace

from aigm.core import GameState
from aigm.dice import Dice
from aigm.pipeline.turn import TurnPipeline
from aigm.ruleset import Resolution


def test_upkeep_notes_are_added_to_the_actions_notes() -> None:
    upkeep = Resolution(True, "", [], {"notes": ["Dawn comes."], "dawn": True})
    fake = SimpleNamespace(
        ruleset=SimpleNamespace(upkeep=lambda state, dice: upkeep),
        _apply_resolution=lambda state, deltas, turn: (state, []),
    )
    action = Resolution(True, "Ann eats", [], {"notes": ["They eat their fill."]})
    state = GameState.from_json({"entities": {}})
    _, merged = TurnPipeline._upkeep(fake, state, action, Dice(1), 1)  # type: ignore[arg-type]
    assert merged.details["notes"] == ["They eat their fill.", "Dawn comes."]
    assert merged.details["dawn"] is True
