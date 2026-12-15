"""The narrator's memories stay with what is here and now (issue #534)."""

from aigm.core import Entity, Event, GameState
from aigm.memory import EntityRecord, EventRecord, RetrievedMemory
from aigm.pipeline.render import _here_and_now


def _state() -> GameState:
    state = GameState()
    state.add(Entity("vale", "place", {"name": "The Vale", "scale": "region"}))
    state.add(
        Entity("pass", "place", {"name": "Drakmar Pass", "scale": "location", "inside": "vale"})
    )
    state.add(
        Entity("lake", "place", {"name": "Mirror Lake", "scale": "location", "inside": "vale"})
    )
    state.add(Entity("pc", "character", {"name": "Qwucksum"}))
    state.add(Entity("drigel", "character", {"name": "Drigel"}))
    state.add(Entity("annabella", "character", {"name": "Annabella", "label": "the healer"}))
    state.scene.location = "pass"
    state.scene.present = ["pc", "drigel"]
    return state


def _hits(state: GameState) -> RetrievedMemory:
    entities = [EntityRecord(state.entities[e], 0) for e in ("drigel", "annabella", "lake", "vale")]
    return RetrievedMemory((), (*entities, EventRecord(Event(1, 1, "I look", None, None, "Fog."))))


def _ids(memory: RetrievedMemory) -> list[str]:
    return [h.entity.id if isinstance(h, EntityRecord) else "event" for h in memory.hits]


def test_far_people_and_places_stay_out_unless_named() -> None:
    state = _state()
    assert _ids(_here_and_now(_hits(state), state, "I duck behind a rock")) == [
        "drigel",
        "vale",
        "event",
    ]
    asked = _here_and_now(_hits(state), state, "Where is annabella?")
    assert "annabella" in _ids(asked) and "lake" not in _ids(asked)
    by_label = _here_and_now(_hits(state), state, "Where is the healer?")
    assert "annabella" in _ids(by_label)
