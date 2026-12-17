"""The narrator reads plain facts about earlier turns, not its own prose (D-194)."""

from __future__ import annotations

import json
from pathlib import Path

from aigm.core import Entity, Event, GameState, LLMCall
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline.render import FACT_WORDS, OLD_TURN_WORDS, _fact_line, fact_of
from aigm.pipeline.turn import Providers, TurnPipeline, TurnPrompts, TurnResult
from aigm.rulesets.simple_d6 import SimpleD6

PROSE = (
    "The cellar door groans like a dying ox, and cold breath rolls up the stairs.\n\n"
    'Olla (dryly): "Mind the third step."\n\n'
    "You take the key from her palm.\n\n"
    'The smith: "And bring the lamp back."'
)
FACT = "You paid Olla two silver for the cellar key. You stand at the cellar stairs."


def _event(turn: int, happened: object = FACT, narration: str = PROSE) -> Event:
    call = LLMCall("extractor", json.dumps({"deltas": [], "happened": happened}))
    return Event(turn=turn, seed=0, narration=narration, llm_calls=[call])


def test_a_turns_fact_is_read_from_its_logged_extractor_call() -> None:
    assert fact_of(_event(1)) == FACT
    assert fact_of(Event(turn=1, seed=0, narration=PROSE)) is None
    assert fact_of(_event(1, happened=["x"])) is None
    assert fact_of(_event(1, happened="  ")) is None
    long = " ".join(["word"] * (FACT_WORDS + 5))
    assert len(fact_of(_event(1, happened=long)).split()) == FACT_WORDS


def test_an_earlier_turn_is_its_fact_and_never_its_prose() -> None:
    assert _fact_line(_event(4)) == f"- turn 4: {FACT}"
    assert "dying ox" not in _fact_line(_event(4), spoken=True)


def test_a_recent_turn_keeps_its_spoken_lines_word_for_word() -> None:
    assert _fact_line(_event(4), spoken=True).splitlines() == [
        f"- turn 4: {FACT}",
        '  Olla (dryly): "Mind the third step."',
        '  The smith: "And bring the lamp back."',
    ]


def test_a_turn_with_no_fact_is_a_short_cut_of_its_narration() -> None:
    long = " ".join(f"Sentence {n} ends here." for n in range(40))
    line = _fact_line(Event(turn=2, seed=0, narration=long))
    assert line.startswith("- turn 2: Sentence 0 ends here.")
    assert len(line.split()) <= OLD_TURN_WORDS + 3


def test_the_narrator_is_sent_facts_and_the_next_turn_logs_its_own(tmp_path: Path) -> None:
    state = GameState()
    state.add(Entity("pc", "character", {"name": "Richard"}))
    state.scene.present = ["pc"]
    state.party = ["pc"]
    state.turn = 2
    usage = Usage(0, 0, 0.0)
    report = {"deltas": [], "scene": {"came_along": [], "shown": []}, "happened": "You waited."}
    narrator = FakeProvider([Completion("You wait.", usage)])
    providers = Providers(
        FakeProvider([Completion('{"kind":"freeform","foes":[],"surprise":[]}', usage)]),
        narrator,
        FakeProvider([Completion(json.dumps(report), usage)]),
    )
    with MemoryStore(tmp_path / "t.sqlite") as store:
        store.save_event(_event(1))
        store.save_event(_event(2, happened="You went down the cellar stairs."))
        pipeline = TurnPipeline(SimpleD6(), providers, store, TurnPrompts.load(), "pc")
        result = pipeline.start("I wait", state, 1)
        saved = store.recent_events(1)[0]
    assert isinstance(result, TurnResult)
    told = narrator.calls[0].messages[-1]["content"]
    assert "dying ox" not in told
    assert f"- turn 1: {FACT}" in told and '  Olla (dryly): "Mind the third step."' in told
    assert "- turn 2: You went down the cellar stairs." in told
    assert fact_of(saved) == "You waited."
    # The intent step still reads the last turn as it was told.
    assert "dying ox" in providers.intent.calls[0].messages[-1]["content"]


def test_speech_in_curly_quotes_is_kept_too() -> None:
    event = _event(2, narration="Rain.\n\nOlla: “The password is turnip.”")
    assert "  Olla: “The password is turnip.”" in _fact_line(event, spoken=True)


def test_a_name_code_swapped_is_swapped_in_the_fact_too() -> None:
    from aigm.ruleset import StateDelta

    made = {
        "op": "create",
        "target": "healer",
        "value": {"kind": "character", "name": "Elara Voss"},
    }
    text = json.dumps({"deltas": [made], "happened": "Elara the healer bound your arm."})
    saved = StateDelta("create", "healer", "", {"kind": "character", "name": "Ysolde Voss"})
    event = Event(
        turn=3, seed=0, narration="x", llm_calls=[LLMCall("extractor", text)], extracted=[saved]
    )
    assert fact_of(event) == "Ysolde the healer bound your arm."
