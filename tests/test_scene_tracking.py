"""Location and who is present persist across turns (issue #49, D-019)."""

import json
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import SCENE_TARGET, DeltaError, Entity, GameState, Scene, apply_delta
from aigm.core.delta import apply_recorded_delta
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts, TurnResult, replay
from aigm.pipeline.extraction import EXTRACTOR_SCHEMA, MISSING_CAME_ALONG
from aigm.pipeline.minds import people_brief
from aigm.ruleset import StateDelta
from aigm.session import CampaignSession

RS = registry.load("simple_d6")
FREE = '{"kind":"freeform"}'
INES = {"kind": "character", "name": "Ines", "description": "A librarian with spectacles."}
ORSOLYA = {"kind": "character", "name": "Orsolya", "description": "Keeps the tavern bar."}


def create(target: str, value: dict) -> dict:
    return {"op": "create", "target": target, "path": "", "value": value}


# Player input -> (narration, extractor output). Narrations avoid each other's words
# so keyword search can't bring a character back by accident.
SCRIPT: dict[str, tuple[str, dict]] = {
    "I enter the library": (
        "Shelves loom. A librarian named Ines peers over her spectacles.",
        {
            "deltas": [
                create("library", {"kind": "place", "name": "Library", "scale": "location"}),
                create("ines", INES),
            ],
            "scene": {"location": "library", "came_along": [], "arrived": ["ines"]},
        },
    ),
    "What is your favourite food?": ("Pears, she answers.", {"deltas": [], "scene": {}}),
    "I walk to the pier": (
        "Gulls wheel over the planks.",
        {
            "deltas": [create("pier", {"kind": "place", "name": "Pier", "scale": "location"})],
            "scene": {"location": "pier", "came_along": []},
        },
    ),
    "I sit down": ("You rest on a bollard.", {"deltas": []}),
    "Ines follows me to the pier": (
        "Gulls cry as Ines joins you.",
        {
            "deltas": [create("pier", {"kind": "place", "name": "Pier", "scale": "location"})],
            "scene": {"location": "pier", "came_along": ["ines"]},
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
    assert scene_of(session) == Scene(
        "pier", ["player", "ines"], scene_of(session).summary, came_from="library"
    )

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


def _run(
    extracted: object, state: GameState | None = None, *, narration: str = "Something happens."
) -> TurnResult:
    text = extracted if isinstance(extracted, str) else json.dumps(extracted)
    usage = Usage(0, 0, 0.0)
    providers = Providers(
        FakeProvider([Completion(FREE, usage)]),
        FakeProvider([Completion(narration, usage)]),
        FakeProvider([Completion(text, usage)]),
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
        return pipeline.run("go", state or _state(), 1)


def _with_stranger() -> GameState:
    state = _state()
    state.add(Entity("stranger", "npc", {"name": "Stranger"}))
    state.scene.present.append("stranger")
    return state


def test_extractor_must_report_came_along() -> None:
    # D-021: the schema forces the model to decide who comes along every turn.
    assert EXTRACTOR_SCHEMA["required"] == ["deltas", "scene", "happened"]
    assert EXTRACTOR_SCHEMA["properties"]["scene"]["required"] == ["came_along", "shown"]
    system = TurnPrompts.load().extractor.system
    assert "`came_along`: always include this list" in system
    assert "must have a `label`" in system


def test_moving_with_empty_came_along_leaves_everyone_behind() -> None:
    result = _run({"deltas": [], "scene": {"location": "dock", "came_along": []}})
    assert result.state.scene.location == "dock"
    assert result.state.scene.present == ["pc"]
    assert result.dropped == []
    assert result.event.extracted == [
        StateDelta("set", SCENE_TARGET, "location", "dock"),
        StateDelta("remove", SCENE_TARGET, "present", "barkeep"),
    ]


def test_companion_in_came_along_comes_along() -> None:
    # The play-test regression (#62): the barmaid goes down to the cellar too.
    result = _run(
        {"deltas": [], "scene": {"location": "dock", "came_along": ["barkeep"]}},
        _with_stranger(),
    )
    assert result.state.scene.location == "dock"
    assert result.state.scene.present == ["pc", "barkeep"]
    assert result.dropped == []
    # No duplicate "add": the companion was already present.
    assert result.event.extracted == [
        StateDelta("set", SCENE_TARGET, "location", "dock"),
        StateDelta("remove", SCENE_TARGET, "present", "stranger"),
    ]


def test_came_along_with_arrivals_and_leavers() -> None:
    state = _with_stranger()
    state.add(Entity("sailor", "npc", {"name": "Sailor"}))
    result = _run(
        {
            "deltas": [],
            "scene": {
                "location": "dock",
                # The player is ignored; someone not present is not added by came_along.
                "came_along": ["barkeep", "stranger", "pc", "sailor"],
                "arrived": ["sailor"],
                "left": ["stranger"],
            },
        },
        state,
    )
    assert result.state.scene.present == ["pc", "barkeep", "sailor"]
    assert result.dropped == []


def test_move_keeps_only_the_companion_and_people_at_the_destination() -> None:
    state = _with_stranger()
    state.add(Entity("sailor", "character", {"label": "the sailor"}))
    result = _run(
        {
            "deltas": [create("farmer", {"kind": "character", "label": "the farmer"})],
            "scene": {
                "location": "dock",
                "came_along": ["stranger"],
                "arrived": ["sailor"],
            },
        },
        state,
        narration=(
            "The barkeep calls goodbye from the inn. A farmer asks you about the road as you "
            "pass. The stranger follows you to the dock, where a sailor waits for you."
        ),
    )
    assert result.state.scene.location == "dock"
    assert result.state.scene.present == ["pc", "stranger", "sailor"]
    assert "farmer" in result.state.entities
    assert result.dropped == []


@pytest.mark.parametrize("came_along", [None, "barkeep", [3]])
def test_move_without_valid_came_along_falls_back_to_arrived(came_along: object) -> None:
    # D-021: dropped and logged; present characters listed in `arrived` come
    # along (D-019's rule), everyone else is left behind.
    scene: dict = {"location": "dock", "arrived": ["barkeep"]}
    if came_along is not None:
        scene["came_along"] = came_along
    result = _run({"deltas": [], "scene": scene}, _with_stranger())
    assert result.state.scene.location == "dock"
    assert result.state.scene.present == ["pc", "barkeep"]
    assert [d.reason for d in result.dropped] == [MISSING_CAME_ALONG]

    alone = _run({"deltas": [], "scene": {"location": "dock"}})
    assert alone.state.scene.present == ["pc"]
    assert [d.reason for d in alone.dropped] == [MISSING_CAME_ALONG]


def test_no_move_with_came_along_changes_nothing() -> None:
    for came_along in ([], ["barkeep"], None, "x"):
        result = _run({"deltas": [], "scene": {"came_along": came_along}})
        assert result.state.scene == _state().scene
        assert result.event.extracted == []
        # Only a move needs came_along, so nothing is reported without one.
        assert result.dropped == []


def test_new_location_and_character_are_created_then_entered() -> None:
    result = _run(
        {
            "deltas": [
                create("pier", {"kind": "place", "name": "Pier"}),
                create("orsolya", ORSOLYA),
            ],
            "scene": {
                "location": "pier",
                "came_along": [],
                "arrived": ["orsolya", "pc"],
                "left": ["pc"],
            },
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
    before.add(Entity("sailor", "character", {"name": "Sailor"}))
    after = apply_delta(before, StateDelta("set", SCENE_TARGET, "location", None))
    after = apply_delta(after, StateDelta("add", SCENE_TARGET, "present", "sailor"))
    assert before.scene == Scene("inn", ["pc", "barkeep"])
    assert after.scene == Scene(None, ["pc", "barkeep", "sailor"])
    removed = apply_delta(before, StateDelta("remove", "inn", "", None))
    assert removed.scene.location is None


def test_opening_summary_goes_only_to_turn_one(tmp_path: Path) -> None:
    """The start's text is sent on turn 1 only; later turns leave it out (#321)."""
    recorded: list[Providers] = []

    def recording(text: str) -> Providers:
        recorded.append(scripted(text))
        return recorded[-1]

    session = CampaignSession.create(
        tmp_path / "c.sqlite3", "simple_d6", "Ash", 3, providers_factory=recording
    )
    summary = scene_of(session).summary
    assert summary
    for text in ("I enter the library", "What is your favourite food?"):
        session.play_turn(text)
    first, second = (
        [
            m["content"]
            for p in (r.intent, r.narrator, r.extractor)
            for c in p.calls
            for m in c.messages
        ]
        for r in recorded
    )
    assert any(summary in content for content in first)
    assert not any(summary in content for content in second)


@pytest.mark.parametrize("kind", ["character", "item", "faction", "job"])
def test_the_scene_cannot_move_to_anything_but_a_place(kind: str) -> None:
    """Moving the scene to a non-place is dropped with a reason; the location stays (#320)."""
    state = _state()
    state.add(Entity("olla", kind, {"name": "Olla"}))
    result = _run({"deltas": [], "scene": {"location": "olla", "came_along": []}}, state)
    assert result.state.scene.location == "inn"
    assert any("must be a place" in d.reason for d in result.dropped)


@pytest.mark.parametrize("kind", ["place", "faction", "job"])
def test_only_people_and_things_can_arrive(kind: str) -> None:
    """A place, faction or job in ``arrived`` is dropped with a reason (#320)."""
    state = _state()
    state.add(Entity("thing", kind, {"name": "Thing"}))
    result = _run({"deltas": [], "scene": {"arrived": ["thing"]}}, state)
    assert "thing" not in result.state.scene.present
    assert any("character or item" in d.reason for d in result.dropped)


def test_old_saves_with_a_person_as_location_still_load() -> None:
    state = _state()
    replayed = apply_recorded_delta(state, StateDelta("set", SCENE_TARGET, "location", "barkeep"))
    assert replayed.scene.location == "barkeep"


def _with_companion(**attrs: object) -> GameState:
    state = _state()
    record = {"agreed_by": "pc", "approves": "a", "disapproves": "b", "goal": "c", "step": 0}
    state.entities["barkeep"].attrs.update(
        {"companion": True, "companionship": record, "hp": 3, **attrs}
    )
    return state


def test_a_companion_follows_a_move_by_code() -> None:
    """An empty ``came_along`` no longer leaves a companion behind (#319)."""
    result = _run(
        {"deltas": [], "scene": {"location": "dock", "came_along": []}}, _with_companion()
    )
    assert result.state.scene.location == "dock"
    assert result.state.scene.present == ["pc", "barkeep"]


@pytest.mark.parametrize(
    "extra",
    [{"scene": {"left": ["barkeep"]}}, {"parts": [{"id": "barkeep"}]}],
    ids=["left", "parts"],
)
def test_a_companion_who_leaves_or_parts_stays_behind(extra: dict) -> None:
    scene = {"location": "dock", "came_along": [], **extra.get("scene", {})}
    report = {"deltas": [], **{k: v for k, v in extra.items() if k != "scene"}, "scene": scene}
    result = _run(report, _with_companion())
    assert result.state.scene.present == ["pc"]


@pytest.mark.parametrize("attrs", [{"hp": 0}, {"dead": True}], ids=["down", "dead"])
def test_a_down_or_dead_companion_stays_where_they_are(attrs: dict) -> None:
    result = _run(
        {"deltas": [], "scene": {"location": "dock", "came_along": []}}, _with_companion(**attrs)
    )
    assert "barkeep" not in result.state.scene.present


def test_the_people_brief_names_a_companion_away_from_the_party() -> None:
    state = _with_companion(last_place="inn")
    state.scene = Scene("dock", ["pc"])
    brief = people_brief(state, ["pc"], {})
    assert brief == "- Barkeep (barkeep) is a companion but away from the party, last seen at Inn."


def test_a_malformed_parts_row_does_not_stop_the_turn() -> None:
    result = _run({"deltas": [], "scene": {}, "parts": [{"id": []}]}, _with_companion())
    assert result.state.scene.present == ["pc", "barkeep"]


def test_a_finished_errand_does_not_hide_the_away_line() -> None:
    state = _with_companion(last_place="inn", errand=None)
    state.scene = Scene("dock", ["pc"])
    assert "away from the party" in people_brief(state, ["pc"], {})


def test_a_companion_without_a_bond_follows_too() -> None:
    """A befriended animal or summoned helper has the flag but no bond record."""
    state = _state()
    state.entities["barkeep"].attrs["companion"] = True
    result = _run({"deltas": [], "scene": {"location": "dock", "came_along": []}}, state)
    assert result.state.scene.present == ["pc", "barkeep"]
