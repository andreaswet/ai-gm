"""Location and who is present persist across turns (issue #49, D-019)."""

import json
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import SCENE_TARGET, DeltaError, Entity, GameState, Scene, apply_delta
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts, replay
from aigm.ruleset import StateDelta
from aigm.session import CampaignSession

RS = registry.load("simple_d6")
FREE = '{"kind":"freeform"}'
INES = {"kind": "npc", "name": "Ines", "description": "A librarian with spectacles."}
ORSOLYA = {"kind": "npc", "name": "Orsolya", "description": "Keeps the tavern bar."}


def create(target: str, value: dict) -> dict:
    return {"op": "create", "target": target, "path": "", "value": value}


# Player input -> (narration, extractor output). Narrations avoid each other's words
# so keyword search can't bring a character back by accident.
SCRIPT: dict[str, tuple[str, dict]] = {
    "I enter the library": (
        "Shelves loom. A librarian named Ines peers over her spectacles.",
        {
            "deltas": [
                create("library", {"kind": "place", "name": "Library"}),
                create("ines", INES),
            ],
            "scene": {"location": "library", "arrived": ["ines"]},
        },
    ),
    "What is your favourite food?": ("Pears, she answers.", {"deltas": [], "scene": {}}),
    "I walk to the pier": (
        "Gulls wheel over the planks.",
        {
            "deltas": [create("pier", {"kind": "place", "name": "Pier"})],
            "scene": {"location": "pier"},
        },
    ),
    "I sit down": ("You rest on a bollard.", {"deltas": []}),
    "Ines follows me to the pier": (
        "Gulls cry as Ines joins you.",
        {
            "deltas": [create("pier", {"kind": "place", "name": "Pier"})],
            "scene": {"location": "pier", "arrived": ["ines"]},
        },
    ),
    "Ines walks off": ("She heads back.", {"deltas": [], "scene": {"left": ["ines"]}}),
}


def scripted(text: str) -> Providers:
    narration, extracted = SCRIPT[text]
    usage = Usage(0, 0, 0.0)
    return Providers(
        FakeProvider([Completion(FREE, usage)]),
        FakeProvider([Completion(narration, usage)]),
        FakeProvider([Completion(json.dumps(extracted), usage)]),
    )


def new_session(tmp_path: Path) -> CampaignSession:
    return CampaignSession.create(
        tmp_path / "c.sqlite3", "simple_d6", "Ash", 3, providers_factory=scripted
    )


def scene_of(session: CampaignSession) -> Scene:
    return session._state.scene


def test_npc_stays_present_when_not_named(tmp_path: Path) -> None:
    session = new_session(tmp_path)
    session.play_turn("I enter the library")
    assert scene_of(session) == Scene("library", ["player", "ines"], scene_of(session).summary)

    # The regression: an unnamed question still reaches Ines.
    session.play_turn("What is your favourite food?")
    seen = session.narrator_input()
    assert seen is not None
    assert seen.location == "Library (library)"
    assert "Ines (ines)" in seen.present
    assert scene_of(session).present == ["player", "ines"]


def test_player_stays_put_after_moving(tmp_path: Path) -> None:
    session = new_session(tmp_path)
    for text in ("I enter the library", "I walk to the pier", "I sit down"):
        session.play_turn(text)

    assert scene_of(session).location == "pier"
    assert scene_of(session).present == ["player"]
    seen = session.narrator_input()
    assert seen is not None and seen.location == "Pier (pier)"
    assert seen.present == ("Ash (player)",)
    # Ines's record stays in memory, but she isn't sent to the narrator.
    assert "ines" in session._state.entities
    assert "Ines (ines)" not in seen.memories


def test_npc_who_comes_along_or_leaves(tmp_path: Path) -> None:
    session = new_session(tmp_path)
    for text in ("I enter the library", "Ines follows me to the pier"):
        session.play_turn(text)
    assert scene_of(session) == Scene("pier", ["player", "ines"], scene_of(session).summary)

    session.play_turn("Ines walks off")
    assert scene_of(session).location == "pier"
    assert scene_of(session).present == ["player"]


def test_scene_survives_reopening_and_replay(tmp_path: Path) -> None:
    session = new_session(tmp_path)
    for text in ("I enter the library", "I walk to the pier", "I sit down"):
        session.play_turn(text)
    reopened = CampaignSession.open(session.path, providers_factory=scripted)
    assert scene_of(reopened) == scene_of(session)

    with MemoryStore(session.path) as store:
        _, _, player_id, state = store.load_campaign()
        events = list(store.iter_events())
    prompts = TurnPrompts.load()
    with MemoryStore(":memory:") as scratch:
        for event in events:
            again = replay(
                event, state, ruleset=RS, memory=scratch, prompts=prompts, player_id=player_id
            )
            assert again.event == event
            state = again.state
    assert state.scene == scene_of(session)


# --- unit level ---------------------------------------------------------------------


def _state() -> GameState:
    state = GameState(scene=Scene("inn", ["pc", "barkeep"]))
    for eid, kind in (("pc", "pc"), ("barkeep", "npc"), ("inn", "place"), ("dock", "place")):
        state.add(Entity(eid, kind, {"name": eid.title()}))
    return state


def _run(extracted: object, state: GameState | None = None):
    text = extracted if isinstance(extracted, str) else json.dumps(extracted)
    usage = Usage(0, 0, 0.0)
    providers = Providers(
        FakeProvider([Completion(FREE, usage)]),
        FakeProvider([Completion("Something happens.", usage)]),
        FakeProvider([Completion(text, usage)]),
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
        return pipeline.run("go", state or _state(), 1)


def test_moving_leaves_everyone_behind_but_the_player() -> None:
    result = _run({"deltas": [], "scene": {"location": "dock"}})
    assert result.state.scene.location == "dock"
    assert result.state.scene.present == ["pc"]
    assert result.event.extracted == [
        StateDelta("set", SCENE_TARGET, "location", "dock"),
        StateDelta("remove", SCENE_TARGET, "present", "barkeep"),
    ]


def test_present_companion_listed_in_arrived_comes_along() -> None:
    # What extractor.v2 asks for on a move: a companion who is already present
    # is listed in `arrived`, so the move doesn't leave them behind.
    assert (
        "also list every\n  present character who comes along"
        in TurnPrompts.load().extractor.system
    )
    state = _state()
    state.add(Entity("stranger", "npc", {"name": "Stranger"}))
    state.scene.present.append("stranger")
    result = _run({"deltas": [], "scene": {"location": "dock", "arrived": ["barkeep"]}}, state)
    assert result.state.scene.location == "dock"
    assert result.state.scene.present == ["pc", "barkeep"]
    assert result.dropped == []
    # No duplicate "add": the companion was already present.
    assert result.event.extracted == [
        StateDelta("set", SCENE_TARGET, "location", "dock"),
        StateDelta("remove", SCENE_TARGET, "present", "stranger"),
    ]


def test_new_location_and_character_are_created_then_entered() -> None:
    result = _run(
        {
            "deltas": [
                create("pier", {"kind": "place", "name": "Pier"}),
                create("orsolya", ORSOLYA),
            ],
            "scene": {"location": "pier", "arrived": ["orsolya", "pc"], "left": ["pc"]},
        }
    )
    assert result.state.scene.location == "pier"
    assert result.state.scene.present == ["pc", "orsolya"]
    assert result.dropped == []


def test_unknown_or_malformed_scene_changes_are_dropped() -> None:
    result = _run({"deltas": [], "scene": {"location": "nowhere", "arrived": ["ghost"]}})
    assert result.state.scene == _state().scene
    assert [d.reason for d in result.dropped] == [
        "cannot apply: no entity 'nowhere' for the location",
        "cannot apply: no entity 'ghost' to add to the scene",
    ]
    # The failed move leaves nobody behind.
    assert result.event.extracted == []

    for report in ("leave", {"arrived": "barkeep"}, {"location": 3}):
        bad = _run({"deltas": [], "scene": report})
        assert bad.state.scene == _state().scene
        assert bad.dropped


def test_no_scene_report_changes_nothing() -> None:
    for output in ({"deltas": []}, {"deltas": [], "scene": {}}, "not json"):
        assert _run(output).state.scene == _state().scene
    assert _run("null").dropped[0].reason == "extractor output has no deltas list"
    # Naming the current location again is not a move: nobody is left behind.
    staying = _run({"deltas": [], "scene": {"location": "inn"}})
    assert staying.state.scene == _state().scene and staying.event.extracted == []


def test_scene_deltas_are_checked_by_the_ruleset() -> None:
    class NoScene(type(RS)):
        def validate_delta(self, delta, state):  # type: ignore[no-untyped-def]
            return delta.target != SCENE_TARGET

    usage = Usage(0, 0, 0.0)
    providers = Providers(
        FakeProvider([Completion(FREE, usage)]),
        FakeProvider([Completion("x", usage)]),
        FakeProvider([Completion('{"deltas":[],"scene":{"location":"dock"}}', usage)]),
    )
    with MemoryStore(":memory:") as memory:
        result = TurnPipeline(NoScene(), providers, memory, TurnPrompts.load(), "pc").run(
            "go", _state(), 1
        )
    assert result.state.scene == _state().scene
    assert {d.reason for d in result.dropped} == {"rejected by ruleset.validate_delta"}


@pytest.mark.parametrize(
    ("delta", "message"),
    [
        (StateDelta("set", SCENE_TARGET, "location", "ghost"), "no entity 'ghost'"),
        (StateDelta("add", SCENE_TARGET, "present", "barkeep"), "already present"),
        (StateDelta("remove", SCENE_TARGET, "present", "dock"), "not present"),
        (StateDelta("set", SCENE_TARGET, "summary", "x"), "not supported"),
        (StateDelta("create", "@npc", "", {}), "reserved"),
    ],
)
def test_scene_delta_errors(delta: StateDelta, message: str) -> None:
    with pytest.raises(DeltaError, match=message):
        apply_delta(_state(), delta)


def test_scene_deltas_apply_purely() -> None:
    before = _state()
    after = apply_delta(before, StateDelta("set", SCENE_TARGET, "location", None))
    after = apply_delta(after, StateDelta("add", SCENE_TARGET, "present", "dock"))
    assert before.scene == Scene("inn", ["pc", "barkeep"])
    assert after.scene == Scene(None, ["pc", "barkeep", "dock"])
    removed = apply_delta(before, StateDelta("remove", "inn", "", None))
    assert removed.scene.location is None
