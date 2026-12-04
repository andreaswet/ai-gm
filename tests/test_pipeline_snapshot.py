"""A saved turn replays exactly as recorded in ``snapshots/turn.json``.

The snapshot was recorded before the turn pipeline was split into files
(issue #129). The turn covers combat, foe checks, memory retrieval, every
rendered prompt, extraction with place links, dropped proposals and a scene
move, so a change in any of them shows up here.
"""

import json
from pathlib import Path

from aigm import registry
from aigm.core import Entity, Event, GameState, LLMCall, Scene
from aigm.llm import Completion, FakeProvider, Pricing
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts, TurnResult, replay, turn_seed

SNAPSHOT = Path(__file__).with_name("snapshots") / "turn.json"
RS = registry.load("simple_d6")
PROMPTS = TurnPrompts.load()
PRICE = Pricing(1, 2)
ROLES = ("intent", "narrator", "extractor")

PLAYER_INPUT = "I draw my sword and attack the goblin before the bandit can act."
INTENT = {
    "kind": "attack",
    "actor": "pc",
    "params": {"target": "goblin"},
    "foes": [
        {"id": "goblin", "danger": "weak"},
        {"id": "bandit", "danger": "tough"},
        {"id": "ghost"},
        {"id": "bandit", "danger": "normal"},
        {"id": "road", "danger": "dire"},
    ],
}
NARRATION = (
    "Steel flashes on the North Road. The goblin shrieks, Vell swears, and the two of "
    "you run for the old mill in the valley, where a miller waits by the wheel."
)
EXTRACTED = {
    "deltas": [
        {
            "op": "create",
            "target": "mill",
            "path": "",
            "value": {"kind": "place", "name": "Old Mill", "scale": "location", "inside": "vale"},
        },
        {
            "op": "create",
            "target": "vale",
            "path": "",
            "value": {"kind": "place", "name": "Green Vale", "scale": "region"},
        },
        {
            "op": "create",
            "target": "shed",
            "path": "",
            "value": {"kind": "place", "name": "Shed", "scale": "area", "inside": "nowhere"},
        },
        {
            "op": "create",
            "target": "miller",
            "path": "",
            "value": {"kind": "character", "label": "a flour-dusted miller"},
        },
        {"op": "create", "target": "brute", "path": "", "value": {"kind": "character", "hp": -3}},
        {"op": "set", "target": "pc", "path": "hp", "value": 99},
        {"op": "create", "target": "", "path": "", "value": {}},
        "not a delta",
    ],
    "scene": {"location": "mill", "came_along": ["bandit"], "arrived": ["miller"], "left": []},
}


def _before() -> GameState:
    state = GameState(
        turn=3, scene=Scene(location="road", present=["pc", "goblin", "bandit"], summary="Dusk")
    )
    state.add(Entity("pc", "character", RS.new_character({"name": "Ash", "reflex": 4})))
    state.add(
        Entity(
            "goblin",
            "character",
            {"label": "a goblin scout", "description": "Small, green, quick with a knife."},
        )
    )
    state.add(Entity("bandit", "character", {"name": "Vell", "description": "A toll bandit."}))
    state.add(
        Entity(
            "road",
            "place",
            {"name": "North Road", "scale": "location", "description": "A muddy road."},
        )
    )
    return state


def _store(path: Path) -> MemoryStore:
    """The campaign as saved after turn 3."""
    store = MemoryStore(path)
    state = _before()
    store.initialize_campaign("simple_d6", 99, "pc", state)
    for turn, narration in enumerate(
        (
            "Ash walks the North Road. A goblin scout watches from the ditch.",
            "Vell the bandit steps out of the trees and demands a toll.",
            "The goblin scout creeps closer while Vell counts coins.",
        ),
        start=1,
    ):
        store.save_event(Event(turn=turn, seed=turn, player_input="go on", narration=narration))
    return store


def _providers(texts: dict[str, list[tuple[str, int, int]]]) -> Providers:
    return Providers(
        *(
            FakeProvider(Completion(text, PRICE.usage(i, o)) for text, i, o in texts[role])
            for role in ROLES
        )
    )


def _scripted(event: Event) -> Providers:
    """Providers that answer with the saved turn's logged model output, as replay does."""
    texts: dict[str, list[tuple[str, int, int]]] = {role: [] for role in ROLES}
    for call in event.llm_calls:
        texts[call.role].append((call.text, call.input_tokens, call.output_tokens))
    return _providers(texts)


def _outcome(result: TurnResult) -> dict:
    return {
        "state": result.state.to_json(),
        "dropped": [{"proposal": d.proposal, "reason": d.reason} for d in result.dropped],
        "narrator_input": result.narrator_input.to_json() if result.narrator_input else None,
        "intent_error": result.intent_error,
        "resolution_failed": result.resolution_failed,
        "facts_saved": result.facts_saved,
        "action_rolls": result.action_rolls,
        "usage": [result.usage.input_tokens, result.usage.output_tokens, result.usage.cost_usd],
    }


def _requests(providers: Providers) -> dict:
    return {
        role: [
            {"messages": list(call.messages), "json_schema": call.json_schema}
            for call in getattr(providers, role).calls
        ]
        for role in ROLES
    }


def record(tmp_path: Path) -> dict:
    """Play the turn from the scripted model output and return a new snapshot."""
    providers = _providers(
        {
            "intent": [(json.dumps(INTENT), 900, 40)],
            "narrator": [(NARRATION, 1200, 80)],
            "extractor": [(json.dumps(EXTRACTED), 1500, 200)],
        }
    )
    with _store(tmp_path / "record.sqlite") as store:
        pipeline = TurnPipeline(RS, providers, store, PROMPTS, "pc")
        result = pipeline.run(PLAYER_INPUT, _before(), turn_seed(99, 4))
    return {
        "event": result.event.to_json(),
        "result": _outcome(result),
        "requests": _requests(providers),
    }


def _snapshot() -> tuple[dict, Event]:
    expected = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    return expected, Event.from_json(expected["event"])


def test_replaying_the_saved_turn_gives_the_recorded_result(tmp_path: Path) -> None:
    expected, event = _snapshot()
    with _store(tmp_path / "c.sqlite") as store:
        result = replay(event, _before(), ruleset=RS, memory=store, prompts=PROMPTS, player_id="pc")
        saved = store.recent_events(1)[0]
    assert result.event == event == saved
    assert _outcome(result) == expected["result"]


def test_the_saved_turn_sends_the_recorded_prompts(tmp_path: Path) -> None:
    expected, event = _snapshot()
    providers = _scripted(event)
    with _store(tmp_path / "c.sqlite") as store:
        TurnPipeline(RS, providers, store, PROMPTS, "pc").run(
            event.player_input, _before(), event.seed
        )
    assert _requests(providers) == expected["requests"]


def test_the_snapshot_turn_covers_the_pipeline() -> None:
    expected, event = _snapshot()
    result = expected["result"]
    assert event.resolution is not None and event.resolution.details["attacks"]
    assert event.action is not None and [f.id for f in event.action.foes] == ["goblin", "bandit"]
    assert result["state"]["scene"]["location"] == "mill"
    assert {"vale", "mill", "shed", "miller"} <= result["state"]["entities"].keys()
    assert len(result["dropped"]) >= 5
    assert result["narrator_input"]["memory_turns"]
    assert all(isinstance(call, LLMCall) for call in event.llm_calls)
