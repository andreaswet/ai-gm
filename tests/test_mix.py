"""What kinds of play the player chose lately, for the prep step (#869)."""

from __future__ import annotations

from aigm.core import SCENE_TARGET, Event, LLMCall
from aigm.pipeline.mix import play_mix, turn_kind
from aigm.ruleset import Action, Foe, StateDelta


def _event(turn: int, narration: str = "You wait.", **kw: object) -> Event:
    return Event(turn=turn, seed=1, narration=narration, **kw)  # type: ignore[arg-type]


def test_each_turn_has_one_kind() -> None:
    fight = Action("attack", "player", foes=(Foe("wolf"),))
    move = [StateDelta("set", SCENE_TARGET, "location", "mill")]
    assert turn_kind(_event(1, action=fight)) == "fighting"
    assert turn_kind(_event(2, extracted=move)) == "moving on"
    assert turn_kind(_event(3, 'You ask.\n\nHob (gruff): "No."')) == "talking"
    assert turn_kind(_event(4)) == "other things"


def test_the_mix_counts_back_to_the_last_prep_run() -> None:
    talk = 'Hob: "Aye."'
    prep = _event(1, llm_calls=[LLMCall("prep", "{}")])
    newest_first = [_event(n, talk) for n in range(9, 3, -1)] + [_event(3), prep, _event(0)]
    assert play_mix(newest_first) == "Of the last 7 turns: 6 talking, 1 other things."


def test_too_few_turns_say_nothing() -> None:
    assert play_mix([_event(n) for n in range(4)]) == ""
