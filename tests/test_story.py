"""The story so far the narrator reads (D-085)."""

from __future__ import annotations

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts, replay
from aigm.pipeline.story import STORY_WORDS, capped, latest_story, story_due

RS = registry.load("simple_d6")
USAGE = Usage(10, 5, 0.001)


def _state() -> GameState:
    state = GameState(scene=Scene("inn", ["pc"]))
    state.add(Entity("inn", "place", {"name": "The Inn", "scale": "location"}))
    state.add(Entity("pc", "character", {"name": "Ash"}))
    return state


def _providers(turns: int, stories: list[str | None]) -> Providers:
    """``stories`` are the summary model's answers in order; None makes that call fail."""
    summary = FakeProvider([Completion(s, USAGE) for s in stories if s is not None])
    if None in stories:
        real = summary.complete
        answers = iter(stories)

        def complete(messages, *, json_schema=None):  # type: ignore[no-untyped-def]
            if next(answers) is None:
                raise RuntimeError("summary model down")
            return real(messages, json_schema=json_schema)

        summary.complete = complete  # type: ignore[method-assign]
    return Providers(
        FakeProvider([Completion('{"kind":"freeform"}', USAGE)] * turns),
        FakeProvider([Completion(f"Narration {t}.", USAGE) for t in range(1, turns + 1)]),
        FakeProvider([Completion('{"deltas":[]}', USAGE)] * turns),
        summary=summary,
    )


def _play(memory: MemoryStore, providers: Providers, turns: int) -> GameState:
    state = _state()
    pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
    for _ in range(turns):
        state = pipeline.run("I wait", state, 7 + state.turn).state
    return state


def test_the_story_is_rewritten_every_five_turns_and_read_by_the_narrator() -> None:
    providers = _providers(11, ["You met Olla.", "You met Olla and took the key."])
    with MemoryStore(":memory:") as memory:
        _play(memory, providers, 11)
        events = list(memory.iter_events())
        assert [e.turn for e in events if any(c.role == "summary" for c in e.llm_calls)] == [5, 10]
        assert latest_story(memory, 11) == "You met Olla and took the key."
        assert latest_story(memory, 4) == ""
    assert providers.summary is not None
    first, second = (call.messages[1]["content"] for call in providers.summary.calls)
    assert "(none yet)" in first and "Turn 1: Narration 1." in first
    assert "Turn 5: Narration 5." in first
    assert "You met Olla." in second and "Turn 6: Narration 6." in second
    assert "Turn 10: Narration 10." in second and "Turn 5:" not in second
    narrated = [call.messages[-1]["content"] for call in providers.narrator.calls]
    assert "Story so far" not in narrated[4]
    assert "Story so far:\nYou met Olla.\nPresent:" in narrated[5]
    assert "You met Olla and took the key." in narrated[10]


def test_a_failed_rewrite_keeps_the_turn_and_the_old_story() -> None:
    providers = _providers(10, ["You met Olla.", None])
    with MemoryStore(":memory:") as memory:
        state = _play(memory, providers, 10)
        assert state.turn == 10
        assert latest_story(memory, 10) == "You met Olla."


def test_code_caps_the_story() -> None:
    long = "Olla smiles. " * 200
    with MemoryStore(":memory:") as memory:
        _play(memory, _providers(5, [long]), 5)
        story = latest_story(memory, 5)
    assert len(story.split()) <= STORY_WORDS and story.endswith("smiles.")
    assert capped("one two three", 2) == "one two"
    assert capped("  A b.\n C d. ", 10) == "A b. C d."
    assert [t for t in range(12) if story_due(t)] == [5, 10]


def test_a_turn_with_a_story_replays_from_the_log(tmp_path) -> None:  # type: ignore[no-untyped-def]
    with MemoryStore(":memory:") as memory:
        _play(memory, _providers(5, ["You met Olla."]), 4)
        state = _state()
        for event in memory.iter_events():
            state.turn = event.turn
        before = state
        pipeline = TurnPipeline(
            RS, _providers(1, ["You met Olla."]), memory, TurnPrompts.load(), "pc"
        )
        result = pipeline.run("I wait", before, 99)
    with MemoryStore(":memory:") as scratch:
        again = replay(
            result.event,
            before,
            ruleset=RS,
            memory=scratch,
            prompts=TurnPrompts.load(),
            player_id="pc",
        )
    assert again.event == result.event


def test_search_skips_present_records_and_prefers_newer_turns() -> None:
    from aigm.core import Event

    with MemoryStore(":memory:") as memory:
        memory.save_entity(Entity("olla", "character", {"name": "Olla"}), last_seen_turn=0)
        memory.save_entity(Entity("bram", "character", {"name": "Bram Olla"}), last_seen_turn=0)
        for turn in range(1, 6):
            memory.save_event(Event(turn=turn, seed=turn, player_input="hi", narration="Olla."))
        found = memory.retrieve(Scene("inn", ["olla"]), "Olla", 3).hits
    ids = [getattr(h, "entity", None) and h.entity.id for h in found]
    turns = [h.event.turn for h in found if hasattr(h, "event")]
    assert "olla" not in ids and len(found) == 3
    assert turns == sorted(turns, reverse=True) and 5 in turns
