"""The narrator reads few, short older turns, and none the story so far covers (D-181)."""

from __future__ import annotations

from aigm.core import Entity, Event, Scene
from aigm.memory import EntityRecord, EventRecord, MemoryStore, RetrievedMemory
from aigm.pipeline.render import NARRATOR_OLD_TURNS, OLD_TURN_WORDS, _narrator_memory

LONG = " ".join(f"Sentence {n} of the dungeon walk." for n in range(40))


def _hit(turn: int) -> EventRecord:
    return EventRecord(Event(turn=turn, seed=turn, narration=LONG))


def test_only_the_best_few_older_turns_are_kept_and_cut_short() -> None:
    place = EntityRecord(Entity("cavern", "place", {"name": "The Cavern"}), 3)
    memory = RetrievedMemory((), (_hit(13), place, _hit(12), _hit(11), _hit(9)))
    hits = _narrator_memory(memory).hits
    turns = [h.event.turn for h in hits if isinstance(h, EventRecord)]
    assert turns == [13, 12][:NARRATOR_OLD_TURNS]
    assert place in hits  # people and places are not cut
    for hit in hits:
        if isinstance(hit, EventRecord):
            assert len(hit.event.narration.split()) <= OLD_TURN_WORDS
            assert hit.event.narration.endswith(".")


def test_turns_the_story_so_far_covers_are_left_out() -> None:
    memory = RetrievedMemory((), (_hit(6), _hit(5), _hit(4), _hit(11)))
    hits = _narrator_memory(memory, story_turn=10).hits
    assert [h.event.turn for h in hits if isinstance(h, EventRecord)] == [11]


def test_search_ignores_common_words() -> None:
    with MemoryStore(":memory:") as store:
        store.save_turn(Event(turn=1, seed=1, narration="You walk into the hall."), [])
        store.save_turn(Event(turn=2, seed=2, narration="A goblin snarls."), [])
        hits = store.retrieve(Scene(None, []), "I go to the goblin", 8).hits
        assert [h.event.turn for h in hits if isinstance(h, EventRecord)] == [2]
        assert store.retrieve(Scene(None, []), "you and the", 8).hits == ()
