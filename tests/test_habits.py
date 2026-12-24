"""One correction a turn for the narrator's worst habit (D-269, #987, #832)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm import registry
from aigm.core import SCENE_TARGET, Entity, Event, GameState, LLMCall, Scene
from aigm.llm import Completion, FakeProvider, Usage, load_fragment
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.habits import habit_brief, latest_events, scene_tellings, used_phrases
from aigm.ruleset import StateDelta

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
BACK = [
    "Marta stands with one hand pressed to the small of her back. Rain drips from the awning.",
    "The apples are sour. Marta keeps a hand pressed to the small of her back, counting coins.",
    "Someone laughs by the well. She turns, hand pressed to the small of her back.",
]
FIXES = load_fragment("habit", 1)
MOVE = StateDelta("set", SCENE_TARGET, "location", "yard")


def _state() -> GameState:
    state = GameState(scene=Scene("market", ["pc", "marta"]))
    state.add(Entity("market", "place", {"name": "Fish Market Square", "scale": "location"}))
    state.add(Entity("yard", "place", {"name": "Yard", "scale": "location"}))
    state.add(Entity("pc", "character", {"name": "Wren Holt"}))
    state.add(Entity("marta", "character", {"name": "Marta"}))
    state.party = ["pc"]
    return state


def _event(turn: int, text: str, said: str = "I wait.", **more: object) -> Event:
    call = LLMCall("narrator", text, 0, 0, 0.0)
    return Event(turn, turn, said, narration=text, llm_calls=[call], **more)


def _brief(*tellings: str, said: str = "I wait.", moved: bool = False) -> str:
    events = [_event(i, text, said) for i, text in enumerate(tellings, 1)][::-1]
    return habit_brief(events, _state(), ["pc"], moved, FIXES)


@pytest.mark.parametrize(
    ("line", "said", "fault"),
    [
        ('You: "I will pay you double."', "I haggle.", True),
        ('Wren (softly): "I will pay you double."', "I haggle.", True),
        ('You: "I\'ll pay double."', 'I say "I\'ll pay double."', False),
        ('Marta: "I will pay you double."', "I haggle.", False),
    ],
)
def test_words_the_player_never_wrote(line: str, said: str, fault: bool) -> None:
    assert ("never wrote" in _brief(f"The rain stops.\n\n{line}", said=said)) is fault


def test_a_repeated_gesture_is_named_but_not_after_the_scene_changes() -> None:
    assert _brief(BACK[0]) == ""
    assert "hand pressed to the small of her back" in _brief(*BACK)
    assert _brief(*BACK, moved=True) == ""


def test_a_gesture_the_latest_telling_dropped_is_not_named() -> None:
    assert _brief(*BACK, "The bell rings twice.") == ""


def test_place_words_names_and_spoken_lines_are_not_gestures() -> None:
    names = {"fish", "market", "square", "marta"}
    assert used_phrases(["Rain on the far bank.", "Gulls on the far bank."], names) == []
    said = 'Marta: "Three silver for the best green apples."'
    assert used_phrases([said, said], names) == []
    crossing = "Marta crosses the Fish Market Square."
    assert used_phrases([crossing, crossing], names) == []


def test_three_tellings_that_open_alike() -> None:
    same = ["You step closer.", "You step back.", "You step aside."]
    assert '"you step"' in _brief(*same)
    assert _brief(*same[:2]) == ""


def test_a_crowd_of_speakers() -> None:
    lines = [f'{who}: "Aye."' for who in ("Marta", "The smith", "Old Bram", "Ada")]
    assert "too many people" in _brief("\n\n".join(lines))
    assert _brief("\n\n".join(lines[:3])) == ""


def test_dashes() -> None:
    assert "dashes" in _brief("The rain \u2014 at last \u2014 stops.")
    assert _brief("A well-kept stall.") == ""


def test_only_the_worst_habit_is_corrected() -> None:
    both = _brief(BACK[0], f'{BACK[1]} The rain \u2014 stops.\n\nYou: "Never."')
    assert "never wrote" in both and "used these again" not in both and "dashes" not in both


def test_the_scene_begins_with_the_turn_the_party_arrived_on() -> None:
    arrived = _event(2, "two", extracted=[MOVE])
    assert scene_tellings([_event(3, "three"), arrived, _event(1, "one")]) == ["two", "three"]


def test_a_fights_presses_do_not_push_the_tellings_out() -> None:
    presses = [Event(n, n, "Attack") for n in range(3, 40)]
    saved = [_event(1, BACK[0]), _event(2, BACK[1]), *presses][::-1]

    class Saved:
        def recent_events(self, limit: int, offset: int = 0) -> list[Event]:
            return saved[offset : offset + limit]

    events = latest_events(Saved())
    assert "small of her back" in habit_brief(events, _state(), ["pc"], False, FIXES)


def test_the_opening_and_other_words_by_code_are_not_judged() -> None:
    opening = Event(1, 1, "", narration="The rain \u2014 stops.")
    assert habit_brief([opening], _state(), ["pc"], False, FIXES) == ""


def test_a_turn_puts_the_correction_in_the_next_brief() -> None:
    usage = Usage(0, 0, 0.0)
    narrator = FakeProvider([Completion(text, usage) for text in (*BACK, "The bell rings.")])
    intent = FakeProvider([Completion('{"kind":"freeform"}', usage)] * 4)
    extractor = FakeProvider([Completion('{"deltas": []}', usage)] * 4)
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(
            registry.load("d20", SAMPLE),
            Providers(intent, narrator, extractor),
            memory,
            TurnPrompts.load(),
            "pc",
        )
        state = _state()
        for turn in range(4):
            state = pipeline.run("I wait.", state, turn).state
    briefs = [c.messages[-1]["content"] for c in narrator.calls]
    assert "small of her back" not in briefs[0]
    assert "One thing to do better" in briefs[3] and "small of her back" in briefs[3]
