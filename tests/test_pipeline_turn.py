import json
import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import Entity, Event, GameState, LLMCall, NarratorInput, Scene
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Message, Pricing, PromptTemplate
from aigm.llm.fake import Request
from aigm.memory import EntityRecord, MemoryStore, RetrievedMemory
from aigm.pipeline import (
    Providers,
    TurnError,
    TurnPipeline,
    TurnPrompts,
    replay,
    turn_seed,
)
from aigm.ruleset import JSON, Action, Resolution, StateDelta

RS = registry.load("simple_d6")
PRICE = Pricing(1, 2)

# Short test templates so assertions stay readable; test_real_prompts covers prompts/.
PROMPTS = TurnPrompts(
    intent=PromptTemplate("Intent.", "$action_schema\n[$actor @ $scene] $player_input"),
    narrator=PromptTemplate(
        "Narrate.", "Facts: $brief\nMemory:\n$memory\nScene: $scene\n$player_input"
    ),
    extractor=PromptTemplate("Extract.", "Entities: $entities\nScene: $scene\n$narration"),
    judge=PromptTemplate("Judge.", "$question [$option] $answer"),
    foe=PromptTemplate("Foe.", "$foe: $targets\n$log"),
)


def _state() -> GameState:
    state = GameState(scene=Scene(location="hall", present=["pc", "npc"], summary="A cold hall"))
    state.add(Entity("pc", "pc", RS.new_character({"name": "Ash", "reflex": 5})))
    state.add(Entity("npc", "npc", RS.new_character({"name": "Guard", "body": 1})))
    state.add(Entity("hall", "place", {"name": "Hall", "description": "Drafty stone hall."}))
    return state


def _completion(payload: object, tokens: tuple[int, int] = (10, 5)) -> Completion:
    text = payload if isinstance(payload, str) else json.dumps(payload)
    return Completion(text, PRICE.usage(*tokens))


def _providers(intent: object, narration: str, extracted: object) -> Providers:
    return Providers(
        intent=FakeProvider([_completion(intent)]),
        narrator=FakeProvider([_completion(narration, (100, 50))]),
        extractor=FakeProvider([_completion(extracted)]),
    )


ATTACK = {"kind": "attack", "actor": "pc", "params": {"target": "npc"}}
NEW_NPC = {
    "op": "create",
    "target": "innkeeper",
    "path": "",
    "value": {"kind": "character", "name": "Mora", "description": "Runs the Lantern inn."},
}


def _hit_seed() -> int:
    """A seed whose attack hits, so the turn has a resolution delta."""
    for seed in range(100):
        pipeline = TurnPipeline(
            RS, _providers(ATTACK, "x", {"deltas": []}), SpyMemory(), PROMPTS, "pc"
        )
        if pipeline.run("attack", _state(), seed).event.resolution.success:
            return seed
    raise AssertionError("no hitting seed")


@dataclass
class SpyMemory:
    """Records writes; retrieval returns nothing."""

    entities: list[Entity] = field(default_factory=list)
    events: list[Event] = field(default_factory=list)
    narrator_inputs: list[NarratorInput | None] = field(default_factory=list)

    def save_turn(
        self,
        event: Event,
        entities: Iterable[Entity],
        *,
        tokens: int = 0,
        cost: float = 0.0,
        narrator_input: NarratorInput | None = None,
    ) -> None:
        self.entities.extend(entities)
        self.events.append(event)
        self.narrator_inputs.append(narrator_input)

    def retrieve(self, scene: Scene, query: str, k: int) -> RetrievedMemory:
        return RetrievedMemory((), ())

    def recent_events(self, limit: int, offset: int = 0) -> list[Event]:
        return []


def test_full_turn_end_to_end(tmp_path: Path) -> None:
    seed = _hit_seed()
    providers = _providers(ATTACK, "Ash's blade bites.", {"deltas": [NEW_NPC]})
    state = _state()
    with MemoryStore(tmp_path / "c.sqlite") as store:
        for e in state.entities.values():
            store.save_entity(e, last_seen_turn=0)
        result = TurnPipeline(RS, providers, store, PROMPTS, "pc").run("I attack", state, seed)

        res = result.event.resolution
        assert res is not None and res.success
        damage = res.details["damage"]
        guard = result.state.entities["npc"].attrs  # its first fight sets its numbers (D-033)
        assert guard["hp"] == max(0, guard["max_hp"] - damage) and guard["danger"] == "normal"
        assert state.entities["npc"].attrs["hp"] == 8  # input state untouched
        assert result.state.turn == 1 and result.event.turn == 1
        assert result.state.entities["innkeeper"].attrs["name"] == "Mora"
        assert result.event.rolls and result.event.narration == "Ash's blade bites."
        assert [c.role for c in result.event.llm_calls] == ["intent", "narrator", "extractor"]
        assert result.usage.total_tokens == 10 + 5 + 100 + 50 + 10 + 5
        assert result.dropped == []

        # The narrator got the ruleset's facts and the retrieved memory.
        narrator_msgs = providers.narrator.calls[0].messages
        assert RS.narration_brief(res) in narrator_msgs[1]["content"]
        assert "Open threads" not in narrator_msgs[1]["content"]
        assert "Drafty stone hall." in narrator_msgs[1]["content"]
        # Memory shows the guard after the hit, not the stored pre-turn copy.
        new_hp = result.state.entities["npc"].attrs["hp"]
        guard_lines = [
            ln for ln in narrator_msgs[1]["content"].splitlines() if ln.startswith("- npc")
        ]
        assert guard_lines and all(f'"hp": {new_hp}' in ln for ln in guard_lines)
        # The intent model was given the ruleset's action schema and the player.
        intent_call = providers.intent.calls[0]
        assert json.dumps(RS.action_schema(), sort_keys=True) in intent_call.messages[1]["content"]
        # Provider tool schemas reject top-level combinators (Anthropic 400s on them).
        assert not {"oneOf", "anyOf", "allOf"} & intent_call.json_schema.keys()
        assert intent_call.json_schema["type"] == "object"
        assert "[pc @" in providers.intent.calls[0].messages[1]["content"]

        stored = store.retrieve(Scene(present=["npc", "innkeeper"]), "Lantern", 5)
        by_id = {r.entity.id: r for r in stored.scene_entities}
        assert by_id["npc"].entity.attrs["hp"] == result.state.entities["npc"].attrs["hp"]
        assert by_id["npc"].last_seen_turn == 1
        assert by_id["innkeeper"].last_seen_turn == 1
        assert stored.hits == ()  # present records take no search slot (D-085)
        found = store.retrieve(Scene(present=["npc"]), "Lantern", 5).hits
        assert [h.entity.id for h in found] == ["innkeeper"]
        assert store.retrieve(Scene(), "bites", 5).hits[0].event == result.event


@pytest.mark.parametrize(
    ("attrs", "title"),
    [
        ({"label": "the sentry"}, "the sentry"),
        ({"label": "the sentry", "name": "Grik"}, "Grik"),
        ({}, "npc"),
    ],
)
def test_attack_on_story_npc_gives_it_fight_numbers_first(
    tmp_path: Path, attrs: JSON, title: str
) -> None:
    state = _state()
    state.entities["npc"] = Entity("npc", "npc", attrs)
    providers = _providers(ATTACK, "You land a hit.", {"deltas": []})
    with MemoryStore(tmp_path / "c.sqlite") as store:
        store.save_entity(state.entities["npc"], last_seen_turn=0)
        result = TurnPipeline(RS, providers, store, TurnPrompts.load(), "pc").run(
            "I punch the sentry.", state, 1
        )

        resolution = result.event.resolution
        assert result.event.rolls and resolution is not None and resolution.success
        assert resolution.summary.startswith(f"Ash attacks {title}: hit")
        # Not listed as a foe, so the default danger word: being attacked is a fight (D-033).
        fight = result.state.entities["npc"].attrs
        assert 2 <= fight["max_hp"] <= 5 and fight["attack"] == 2 and fight["danger"] == "normal"
        hp = max(0, fight["max_hp"] - resolution.details["damage"])
        assert resolution.deltas[-1] == StateDelta("set", "npc", "hp", hp)
        expected = {**attrs, "hp": hp, "max_hp": fight["max_hp"], "attack": 2, "danger": "normal"}
        assert fight == expected
        stored = store.retrieve(Scene(present=["npc"]), "", 1).scene_entities[0].entity
        assert stored.attrs == expected
        assert "hp" not in state.entities["npc"].attrs


def test_freeform_turn_rolls_nothing() -> None:
    memory = SpyMemory()
    providers = _providers({"kind": "freeform"}, "You look around.", {"deltas": []})
    result = TurnPipeline(RS, providers, memory, PROMPTS, "pc").run("look", _state(), 1)
    assert result.event.action is None and result.event.resolution is None
    assert result.event.rolls == []
    assert "No mechanics apply" in providers.narrator.calls[0].messages[1]["content"]
    assert memory.entities == []  # nothing changed, nothing saved
    assert memory.events == [result.event]


@pytest.mark.parametrize(
    ("attrs", "expected", "reason"),
    [
        (
            {"scale": "area", "inside": "missing"},
            {"scale": "area", "inside": "hall"},
            "existing place",
        ),
        (
            {"scale": "location", "inside": "hall"},
            {"scale": "location"},
            "strictly larger",
        ),
        (
            {"inside": "pc"},
            {"scale": "area", "inside": "hall"},
            "existing place",
        ),
        (
            {"inside": "next_place"},
            {"scale": "area", "inside": "hall"},
            "loop",
        ),
    ],
)
def test_invalid_place_link_keeps_place_and_move(
    attrs: JSON, expected: JSON, reason: str, caplog: pytest.LogCaptureFixture
) -> None:
    state = _state()
    state.entities["hall"].attrs["scale"] = "location"
    providers = _providers(
        {"kind": "freeform"},
        "You arrive at your destination.",
        {
            "deltas": [
                {"op": "create", "target": "next_place", "value": {"kind": "place", **attrs}},
                {"op": "create", "target": "next_place", "path": "name", "value": "Bell Tower"},
            ],
            "scene": {"location": "next_place", "came_along": []},
        },
    )
    result = TurnPipeline(RS, providers, SpyMemory(), TurnPrompts.load(), "pc").run("go", state, 1)

    assert result.state.scene.location == "next_place"
    assert result.state.entities["next_place"].attrs == {**expected, "name": "Bell Tower"}
    assert result.event.extracted[0].value == {"kind": "place", **expected}
    assert result.facts_saved == 2 + int("scale" in attrs)
    (dropped,) = result.dropped
    assert dropped.proposal["path"] == "inside"
    assert reason in dropped.reason and reason in caplog.text


@pytest.mark.parametrize(
    ("attrs", "error"),
    [
        ({"scale": "room", "inside": "hall"}, "invalid place scale 'room'"),
        ({"scale": "area", "inside": "hall"}, "an area cannot contain another area"),
        ({"inside": "hall"}, "an area cannot contain new places"),
    ],
)
def test_rejected_new_place_leaves_the_player_where_they_were(attrs: JSON, error: str) -> None:
    state = _state()
    state.entities["hall"].attrs["scale"] = "area"
    providers = _providers(
        {"kind": "freeform"},
        "You go downstairs.",
        {
            "deltas": [{"op": "create", "target": "cellar", "value": {"kind": "place", **attrs}}],
            "scene": {"location": "cellar", "came_along": []},
        },
    )
    result = TurnPipeline(RS, providers, SpyMemory(), TurnPrompts.load(), "pc").run(
        "Go downstairs", state, 1
    )

    assert result.state.scene == state.scene
    assert "cellar" not in result.state.entities
    assert result.event.extracted == []
    assert error in result.dropped[0].reason


def test_new_area_links_to_nearest_larger_place_and_keeps_its_trimmed_description() -> None:
    state = _state()
    state.entities["hall"].attrs.update(scale="area", inside="town")
    state.add(Entity("town", "place", {"scale": "location", "inside": "vale"}))
    state.add(Entity("vale", "place", {"scale": "region"}))
    words = [f"word{i}" for i in range(65)]
    value = {"kind": "place", "scale": "area", "description": " ".join(words)}
    providers = _providers(
        {"kind": "freeform"},
        "You reach the market.",
        {
            "deltas": [
                {"op": "create", "target": "market", "value": value},
                {"op": "create", "target": "market", "path": "description", "value": "Changed."},
            ],
            "scene": {"location": "market", "came_along": []},
        },
    )
    memory = SpyMemory()
    result = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc").run(
        "Go to the market", state, 1
    )

    assert result.state.scene.location == "market"
    expected = {**value, "inside": "town", "description": " ".join(words[:60])}
    assert result.state.entities["market"].to_json() == expected
    assert result.event.extracted[0].value == expected
    assert memory.entities == [result.state.entities["market"]]


@pytest.mark.parametrize(
    "intent",
    [
        "not json",
        {"no": "kind"},
        {"kind": "attack", "params": {"target": "nobody"}},  # rules can't resolve
        {"kind": "dance"},  # unknown to the ruleset
        {"kind": "attack", "params": ["npc"]},
    ],
)
def test_unusable_intent_becomes_freeform(intent: object) -> None:
    providers = _providers(intent, "Nothing happens.", {"deltas": []})
    result = TurnPipeline(RS, providers, SpyMemory(), PROMPTS, "pc").run("?", _state(), 3)
    assert result.event.action is None and result.event.resolution is None
    assert result.event.rolls == []


def test_intent_actor_defaults_to_player() -> None:
    intent = {"kind": "test", "params": {"attribute": "charm"}}
    providers = _providers(intent, "The guard keeps quiet.", {"deltas": []})
    pipeline = TurnPipeline(RS, providers, SpyMemory(), TurnPrompts.load(), "pc")
    result = pipeline.run("I try to talk the guard into keeping quiet.", _state(), 1)
    assert result.event.action is not None and result.event.action.actor == "pc"
    assert result.event.rolls[0].results == (2, 5)
    assert result.event.resolution is not None and result.event.resolution.success
    assert "charm test (normal odds" in result.event.resolution.summary


def test_invalid_extracted_deltas_are_dropped_logged_and_never_saved(
    caplog: pytest.LogCaptureFixture,
) -> None:
    proposals = [
        NEW_NPC,
        {"op": "create", "target": "innkeeper", "path": "hp", "value": -3},  # fails validate
        {"op": "set", "target": "pc", "path": "hp", "value": 99},  # extractor may only create
        {"op": "create", "target": "npc", "path": "", "value": {"name": "Dup"}},  # exists
        {"op": "create", "target": "ghost", "path": "mood", "value": "sad"},  # no entity
        {"op": "create", "target": "door", "path": "", "value": {"kind": "scenery"}},
        "not an object",
    ]
    memory = SpyMemory()
    providers = _providers({"kind": "freeform"}, "Mora waves.", {"deltas": proposals})
    with caplog.at_level(logging.WARNING, logger="aigm.pipeline.turn"):
        result = TurnPipeline(RS, providers, memory, PROMPTS, "pc").run("hi", _state(), 1)

    assert result.event.extracted == [StateDelta(**NEW_NPC)]
    assert [d.proposal for d in result.dropped] == proposals[1:]
    assert "rejected by ruleset.validate_delta" in result.dropped[0].reason
    assert len([r for r in caplog.records if "dropped extracted delta" in r.message]) == 6
    assert "entity kind 'scenery' is not allowed" in result.dropped[-2].reason
    assert "entity kind 'scenery' is not allowed" in caplog.text

    assert [e.id for e in memory.entities] == ["innkeeper"]
    saved = memory.entities[0]
    assert "hp" not in saved.attrs
    assert result.state.entities["pc"].attrs["hp"] == _state().entities["pc"].attrs["hp"]
    assert result.state.entities["npc"].attrs["name"] == "Guard"


@pytest.mark.parametrize("output", ["{oops", {"facts": []}])
def test_malformed_extractor_output_extracts_nothing(output: object) -> None:
    memory = SpyMemory()
    providers = _providers({"kind": "freeform"}, "Quiet.", output)
    result = TurnPipeline(RS, providers, memory, PROMPTS, "pc").run("wait", _state(), 1)
    assert result.event.extracted == [] and len(result.dropped) == 1
    assert memory.entities == []


@pytest.mark.parametrize("depth", [600, 990])
def test_deeply_nested_extracted_delta_is_dropped_and_the_turn_goes_on(depth: int) -> None:
    deep: object = "x"
    for _ in range(depth):
        deep = [deep]
    bad = {**NEW_NPC, "target": "pit", "value": {"kind": "item", "deep": deep}}
    memory = SpyMemory()
    providers = _providers({"kind": "freeform"}, "Mora waves.", {"deltas": [bad, NEW_NPC]})
    result = TurnPipeline(RS, providers, memory, PROMPTS, "pc").run("hi", _state(), 1)
    assert result.event.extracted == [StateDelta(**NEW_NPC)]
    assert len(result.dropped) == 1 and "nested deeper" in result.dropped[0].reason
    assert [e.id for e in memory.entities] == ["innkeeper"]


def test_extractor_output_too_deep_to_parse_extracts_nothing() -> None:
    providers = _providers({"kind": "freeform"}, "Quiet.", "[" * 100_000 + "]" * 100_000)
    result = TurnPipeline(RS, providers, SpyMemory(), PROMPTS, "pc").run("wait", _state(), 1)
    assert result.event.extracted == [] and len(result.dropped) == 1


def test_resolution_delta_failing_validation_aborts_turn_and_saves_nothing() -> None:
    class Strict:
        """simple_d6 that refuses every hp change, so its own attack delta is invalid."""

        def __getattr__(self, name: str) -> object:
            return getattr(RS, name)

        def validate_delta(self, delta: StateDelta, state: dict) -> bool:
            return delta.path != "hp"

    memory = SpyMemory()
    providers = _providers(ATTACK, "x", {"deltas": []})
    pipeline = TurnPipeline(Strict(), providers, memory, PROMPTS, "pc")  # type: ignore[arg-type]
    with pytest.raises(TurnError, match="bad delta"):
        pipeline.run("attack", _state(), _hit_seed())
    assert memory.entities == [] and memory.events == []


def test_failed_model_call_persists_nothing() -> None:
    memory = SpyMemory()
    providers = Providers(
        intent=FakeProvider([_completion(ATTACK)]),
        narrator=FakeProvider([]),  # runs out: raises
        extractor=FakeProvider([]),
    )
    with pytest.raises(RuntimeError):
        TurnPipeline(RS, providers, memory, PROMPTS, "pc").run("attack", _state(), _hit_seed())
    assert memory.entities == [] and memory.events == []


def test_turn_replays_from_stored_seed_and_llm_log(tmp_path: Path) -> None:
    before = _state()
    seed = turn_seed(campaign_seed=1234, turn=before.turn + 1)
    providers = _providers(ATTACK, "Steel rings.", {"deltas": [NEW_NPC]})
    with MemoryStore(tmp_path / "c.sqlite") as store:
        original = TurnPipeline(RS, providers, store, PROMPTS, "pc").run("attack", before, seed)
        stored = store.retrieve(Scene(), "rings", 1).hits[0].event
    assert stored == original.event
    assert stored.seed == seed

    with MemoryStore(":memory:") as scratch:
        again = replay(stored, before, ruleset=RS, memory=scratch, prompts=PROMPTS, player_id="pc")
    assert again.event == original.event
    assert again.state == original.state


def test_turn_seed_is_stable_and_storable() -> None:
    assert turn_seed(1, 2) == turn_seed(1, 2)
    assert turn_seed(1, 2) != turn_seed(1, 3) != turn_seed(2, 2)
    assert 0 <= turn_seed(2**80, 10**6) < 2**63


def test_llm_call_round_trips_through_event_json() -> None:
    event = Event(
        turn=1,
        seed=5,
        llm_calls=[LLMCall("narrator", "Hi", 3, 4, 0.5)],
        extracted=[StateDelta("create", "x", "", {"name": "X"})],
    )
    assert Event.from_json(json.loads(json.dumps(event.to_json()))) == event


@pytest.mark.parametrize(
    "value",
    [
        {"kind": "character", "name": "X", "hp": -100},  # hp must be >= 0
        {"kind": "character", "name": "X", "reflex": 999},  # attribute must be 1-5
        {"kind": [], "name": "X"},  # not a valid kind
    ],
)
def test_whole_entity_create_validates_every_attribute(value: dict) -> None:
    proposal = {"op": "create", "target": "x", "path": "", "value": value}
    memory = SpyMemory()
    providers = _providers({"kind": "freeform"}, "X appears.", {"deltas": [proposal]})
    result = TurnPipeline(RS, providers, memory, PROMPTS, "pc").run("hi", _state(), 1)
    assert "x" not in result.state.entities
    assert [d.proposal for d in result.dropped] == [proposal]
    assert memory.entities == []


def test_whole_entity_attributes_are_validated_by_dotted_path() -> None:
    seen: list[StateDelta] = []

    class Recording:
        def __getattr__(self, name: str) -> object:
            return getattr(RS, name)

        def validate_delta(self, delta: StateDelta, state: dict) -> bool:
            seen.append(delta)
            return True

    value = {"kind": "character", "name": "X", "gear": {"blade": {"edge": 2}}}
    proposal = {"op": "create", "target": "x", "path": "", "value": value}
    providers = _providers({"kind": "freeform"}, "X.", {"deltas": [proposal]})
    pipeline = TurnPipeline(Recording(), providers, SpyMemory(), PROMPTS, "pc")  # type: ignore[arg-type]
    pipeline.run("hi", _state(), 1)
    assert [(d.op, d.path, d.value) for d in seen] == [
        ("create", "", value),
        ("create", "name", "X"),
        ("create", "gear", {"blade": {"edge": 2}}),
        ("create", "gear.blade", {"edge": 2}),
        ("create", "gear.blade.edge", 2),
    ]


def test_narrator_memory_drops_entities_removed_this_turn(tmp_path: Path) -> None:
    class Removing:
        """simple_d6 whose every test removes the guard."""

        def __getattr__(self, name: str) -> object:
            return getattr(RS, name)

        def resolve(self, action, state, dice):  # type: ignore[no-untyped-def]
            res = RS.resolve(action, state, dice)
            res.deltas.append(StateDelta("remove", "npc", ""))
            return res

    intent = {"kind": "test", "params": {"attribute": "mind"}}
    providers = _providers(intent, "The guard is gone.", {"deltas": []})
    with MemoryStore(tmp_path / "c.sqlite") as store:
        for e in _state().entities.values():
            store.save_entity(e, last_seen_turn=0)
        pipeline = TurnPipeline(Removing(), providers, store, PROMPTS, "pc")  # type: ignore[arg-type]
        pipeline.run("Guard", _state(), 1)
    memory_text = providers.narrator.calls[0].messages[1]["content"]
    assert "Guard" not in memory_text.split("Scene:")[0]


def test_full_turn_with_real_prompts(tmp_path: Path) -> None:
    providers = _providers(ATTACK, "Steel rings.", {"deltas": [NEW_NPC]})
    with MemoryStore(tmp_path / "c.sqlite") as store:
        pipeline = TurnPipeline(RS, providers, store, TurnPrompts.load(), "pc")
        result = pipeline.run("I attack the guard", _state(), 1)
    assert result.event.narration == "Steel rings."
    user = providers.narrator.calls[0].messages[1]["content"]
    assert result.event.resolution and RS.narration_brief(result.event.resolution) in user
    assert "I attack the guard" in providers.intent.calls[0].messages[1]["content"]


class NameMatchingIntent(FakeProvider):
    """Stands in for the intent model: attacks the listed entity the player names.

    It only sees the rendered prompt, so it can only succeed if the prompt maps
    names to IDs.
    """

    def complete(
        self, messages: Sequence[Message], *, json_schema: dict | None = None
    ) -> Completion:
        self.calls.append(Request(tuple(messages), json_schema))
        user = messages[1]["content"]
        listed = user.split("## Known entities\n")[1].split("\n\n## ")[0]
        words = user.split("## Player input\n")[1].lower().split()
        target = next(e["id"] for e in json.loads(listed) if e.get("name", "").lower() in words)
        return _completion({"kind": "attack", "actor": "pc", "params": {"target": target}})


def test_player_names_target_and_intent_resolves_its_id() -> None:
    intent = NameMatchingIntent()
    providers = Providers(
        intent=intent,
        narrator=FakeProvider([_completion("Steel rings.")]),
        extractor=FakeProvider([_completion({"deltas": []})]),
    )
    pipeline = TurnPipeline(RS, providers, SpyMemory(), TurnPrompts.load(), "pc")
    result = pipeline.run("I attack the guard", _state(), 1)

    assert result.intent_error is None
    assert result.event.action is not None
    assert (result.event.action.kind, result.event.action.params) == ("attack", {"target": "npc"})
    assert (
        result.event.resolution is not None and "attacks Guard" in result.event.resolution.summary
    )
    listed = intent.calls[0].messages[1]["content"].split("## Known entities\n")[1]
    entities = json.loads(listed.split("\n\n## ")[0])
    assert {"id": "npc", "kind": "npc", "name": "Guard"} in entities
    assert all("hp" not in e for e in entities)  # stats are not names


def test_intent_entities_include_retrieved_ones_present_first() -> None:
    state = _state()
    state.add(Entity("rowan", "npc", {"name": "Rowan", "description": "Owes Ash.", "hp": 3}))
    state.add(Entity("far", "npc", {"name": "Far"}))

    class Retrieving(SpyMemory):
        def retrieve(self, scene: Scene, query: str, k: int) -> RetrievedMemory:
            ghost = EntityRecord(Entity("ghost", "npc", {"name": "Not in state"}), 0)
            return RetrievedMemory((), (EntityRecord(state.entities["rowan"], 0), ghost))

    providers = _providers({"kind": "freeform"}, "Hm.", {"deltas": []})
    intent_prompt = PromptTemplate("Intent.", "$entities")
    prompts = replace(PROMPTS, intent=intent_prompt)
    TurnPipeline(RS, providers, Retrieving(), prompts, "pc").run("Rowan?", state, 1)
    listed = json.loads(providers.intent.calls[0].messages[1]["content"])
    assert [e["id"] for e in listed] == ["pc", "npc", "hall", "rowan"]
    assert listed[3] == {"id": "rowan", "kind": "npc", "name": "Rowan", "description": "Owes Ash."}


def test_intent_and_narrator_see_the_place_chain_and_local_destinations() -> None:
    state = _state()
    state.scene.location = "tavern"
    for eid, name, scale, parent in (
        ("vale", "Alderhush Valley", "region", None),
        ("city", "Greywick", "location", "vale"),
        ("tavern", "The Salty Dog", "area", "city"),
        ("castle", "Greywick Castle", "area", "city"),
        ("other_city", "Thornby", "location", "vale"),
        ("other_castle", "Thornby Castle", "area", "other_city"),
    ):
        attrs = {"name": name, "scale": scale, "description": f"Description of {name}."}
        if parent:
            attrs["inside"] = parent
        state.add(Entity(eid, "place", attrs))

    providers = _providers({"kind": "freeform"}, "You go to the castle.", {"deltas": []})
    TurnPipeline(RS, providers, SpyMemory(), TurnPrompts.load(), "pc").run(
        "I go to the castle", state, 1
    )

    for provider in (providers.intent, providers.narrator):
        body = provider.calls[0].messages[1]["content"]
        scene = json.loads(body.split("## Current scene\n")[1].split("\n\n## ")[0])
        assert [place["id"] for place in scene["place_chain"]] == [
            "tavern",
            "city",
            "vale",
        ]
        assert [place["scale"] for place in scene["place_chain"]] == [
            "area",
            "location",
            "region",
        ]
        for place in scene["place_chain"]:
            assert place["description"] == f"Description of {place['title']}."
        assert "Description of Greywick Castle." not in body
        assert {place["title"] for place in scene["places_inside_location"]} == {
            "The Salty Dog",
            "Greywick Castle",
        }
    intent_body = providers.intent.calls[0].messages[1]["content"]
    known = json.loads(intent_body.split("## Known entities\n")[1].split("\n\n## ")[0])
    assert "castle" in {entity["id"] for entity in known}
    assert "other_castle" not in {entity["id"] for entity in known}


@pytest.mark.parametrize(
    ("intent", "error"),
    [
        ({"kind": "attack", "actor": "pc", "params": {"target": "troll"}}, "'troll'"),
        ({"kind": "attack", "actor": "guard", "params": {"target": "npc"}}, "actor 'guard'"),
    ],
)
def test_unknown_entity_id_is_a_logged_intent_failure(
    intent: dict, error: str, caplog: pytest.LogCaptureFixture
) -> None:
    memory = SpyMemory()
    providers = _providers(intent, "Ash swings at shadows.", {"deltas": []})
    with caplog.at_level(logging.WARNING, logger="aigm.pipeline.turn"):
        result = TurnPipeline(RS, providers, memory, PROMPTS, "pc").run("attack", _state(), 1)

    assert result.intent_error is not None and error in result.intent_error
    assert not result.resolution_failed
    failures = [r.getMessage() for r in caplog.records if "intent failure" in r.getMessage()]
    assert len(failures) == 1 and error in failures[0]
    # No crash: the turn is narrated without mechanics and saved.
    assert result.event.action is None and result.event.resolution is None
    assert result.event.rolls == []
    assert "No mechanics apply" in providers.narrator.calls[0].messages[1]["content"]
    assert memory.events == [result.event]


@pytest.mark.parametrize("cause", [KeyError("hp"), RuntimeError("broken mechanic")])
def test_resolve_errors_log_the_cause_and_discard_partial_rolls(
    cause: Exception, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken_resolve(action: Action, state: JSON, dice: Dice) -> Resolution:
        dice.roll(1, 6)
        raise cause

    monkeypatch.setattr(RS, "resolve", broken_resolve)
    providers = _providers(ATTACK, "You swing.", {"deltas": []})
    memory = SpyMemory()
    result = TurnPipeline(RS, providers, memory, PROMPTS, "pc").run("attack", _state(), 1)

    assert result.intent_error is None and result.resolution_failed
    assert result.event.action is None and result.event.resolution is None
    assert result.event.rolls == [] and memory.events == [result.event]
    assert "No mechanics apply" in providers.narrator.calls[0].messages[1]["content"]
    (error,) = [record for record in caplog.records if record.levelno == logging.ERROR]
    assert error.exc_info is not None and error.exc_info[1] is cause


def test_freeform_intent_is_not_an_intent_failure() -> None:
    providers = _providers({"kind": "freeform"}, "You look around.", {"deltas": []})
    result = TurnPipeline(RS, providers, SpyMemory(), PROMPTS, "pc").run("look", _state(), 1)
    assert result.intent_error is None


def test_narrator_always_sees_the_last_two_turns_once(tmp_path: Path) -> None:
    state = _state()
    state.turn = 3
    narrations = ["A crow lands on the sill.", "Rain taps the shutters.", "The fire burns low."]
    providers = _providers({"kind": "freeform"}, "You wait.", {"deltas": []})
    with MemoryStore(tmp_path / "c.sqlite") as store:
        for turn, text in enumerate(narrations, 1):
            store.save_event(Event(turn=turn, seed=0, narration=text))
        # Search finds turns 1 and 3; turn 2 is recent but not found.
        result = TurnPipeline(RS, providers, store, PROMPTS, "pc").run("crow fire", state, 1)

    memory = providers.narrator.calls[0].messages[1]["content"].split("Scene:")[0]
    related, recent = memory.split("Recent turns:\n")
    assert "- turn 1: A crow lands on the sill." in related
    assert "turn 2" not in related and "turn 3" not in related
    assert recent.splitlines() == [
        "- turn 2: Rain taps the shutters.",
        "- turn 3: The fire burns low.",
    ]
    assert memory.count("The fire burns low.") == 1
    assert result.narrator_input is not None
    assert sorted(result.narrator_input.memory_turns) == [1, 2, 3]


def test_first_turn_has_no_recent_turns(tmp_path: Path) -> None:
    providers = _providers({"kind": "freeform"}, "You wait.", {"deltas": []})
    with MemoryStore(tmp_path / "c.sqlite") as store:
        TurnPipeline(RS, providers, store, PROMPTS, "pc").run("wait", _state(), 1)
    assert "Recent turns:\n- (none)" in providers.narrator.calls[0].messages[1]["content"]


def test_narrator_input_is_recorded_beside_the_event_and_not_replayed(tmp_path: Path) -> None:
    before = _state()
    seed = _hit_seed()
    providers = _providers(ATTACK, "Steel rings in the hall.", {"deltas": []})
    with MemoryStore(tmp_path / "c.sqlite") as store:
        for e in before.entities.values():
            store.save_entity(e, last_seen_turn=0)
        store.save_event(Event(turn=0, seed=0, narration="The guard eyes the hall."))
        result = TurnPipeline(RS, providers, store, PROMPTS, "pc").run("attack guard", before, seed)
        recorded = store.narrator_input(1)
        stored_event = store.retrieve(Scene(), "rings", 1).hits[0].event

    seen = result.narrator_input
    assert seen is not None and recorded == seen
    assert seen.location == "hall" and seen.present == ("pc", "npc")
    assert seen.names == {"pc": "Ash", "npc": "Guard", "hall": "Hall"}
    assert seen.memory_turns == (0,)
    # Every section is estimated as characters ÷ 4 and they add up to the whole prompt.
    sent = "".join(m["content"] for m in providers.narrator.calls[0].messages)
    assert sum(seen.sections.values()) == -(-len(sent) // 4)
    assert list(seen.sections) == [
        "instructions",
        "player input",
        "scene",
        "rules result",
        "entities",
        "retrieved events",
    ]
    assert seen.sections["player input"] == 3  # "attack guard": 12 chars
    assert all(size > 0 for size in seen.sections.values())

    # The replay record is unchanged: no breakdown in the event, same replay result.
    assert "narrator_input" not in stored_event.to_json()
    with MemoryStore(":memory:") as scratch:
        again = replay(
            stored_event, before, ruleset=RS, memory=scratch, prompts=PROMPTS, player_id="pc"
        )
    assert again.event == result.event and again.state == result.state


# Foes fight back (D-033)


def _tough_guard() -> GameState:
    state = _state()
    state.entities["npc"].attrs.update(hp=6, max_hp=6, attack=6, danger="tough")
    return state


def test_foes_attack_after_the_players_action_and_replay(tmp_path: Path) -> None:
    intent = {**ATTACK, "foes": [{"id": "npc", "danger": "weak"}]}
    before = _tough_guard()
    with MemoryStore(tmp_path / "c.sqlite") as store:
        providers = _providers(intent, "Blades clash.", {"deltas": []})
        result = TurnPipeline(RS, providers, store, PROMPTS, "pc").run("attack", before, 5)
    event = result.event
    assert event.action is not None and event.action.foes[0].id == "npc"
    res = event.resolution
    assert res is not None and res.summary.startswith("Ash attacks Guard")
    (attack,) = res.details["attacks"]
    assert attack["attacker"] == "npc" and attack["hit"]
    assert result.state.entities["pc"].attrs["hp"] == 10 - attack["damage"]
    assert result.state.entities["npc"].attrs["danger"] == "tough"  # a later word changes nothing
    brief = providers.narrator.calls[0].messages[1]["content"]
    assert "Guard attacks Ash: hit for" in brief and "Now: Ash is wounded" in brief

    again = replay(event, before, ruleset=RS, memory=SpyMemory(), prompts=PROMPTS, player_id="pc")
    assert again.event == event and again.state == result.state


def test_action_rolls_counts_only_the_players_own_rolls() -> None:
    rest = {"kind": "rest", "foes": [{"id": "npc"}]}
    providers = _providers(rest, "No rest for you.", {"deltas": []})
    result = TurnPipeline(RS, providers, SpyMemory(), PROMPTS, "pc").run("x", _tough_guard(), 5)
    assert not result.event.resolution.success
    assert result.action_rolls == 0 and [r.label for r in result.event.rolls] == ["Guard attack"]

    providers = _providers({**ATTACK, "foes": [{"id": "npc"}]}, "Clash.", {"deltas": []})
    result = TurnPipeline(RS, providers, SpyMemory(), PROMPTS, "pc").run("x", _tough_guard(), 5)
    assert result.action_rolls == 1 and result.event.rolls[0].label == "reflex test"


def test_foes_attack_on_a_freeform_turn() -> None:
    intent = {"kind": "freeform", "foes": [{"id": "npc"}]}
    providers = _providers(intent, "The guard lunges.", {"deltas": []})
    result = TurnPipeline(RS, providers, SpyMemory(), PROMPTS, "pc").run("wait", _tough_guard(), 5)
    assert result.event.action is None
    res = result.event.resolution
    assert res is not None and res.summary == "" and len(res.details["attacks"]) == 1
    assert result.event.rolls and result.event.rolls[0].label == "Guard attack"
    assert "No mechanics apply" not in providers.narrator.calls[0].messages[1]["content"]


@pytest.mark.parametrize(
    ("foe", "reason"),
    [
        ({"id": "ghost"}, "unknown ID"),
        ({"id": "hall"}, "not present"),
        ({"id": "pc"}, "not a foe"),
        ({"name": "Guard"}, "no ID"),
        ("npc", "no ID"),
    ],
)
def test_bad_foes_are_dropped_and_logged(
    foe: object, reason: str, caplog: pytest.LogCaptureFixture
) -> None:
    state = _tough_guard()
    intent = {"kind": "freeform", "foes": [foe]}
    providers = _providers(intent, "Nothing happens.", {"deltas": []})
    with caplog.at_level(logging.WARNING, logger="aigm.pipeline.turn"):
        result = TurnPipeline(RS, providers, SpyMemory(), PROMPTS, "pc").run("x", state, 1)
    assert result.event.resolution is None and result.event.rolls == []
    assert result.intent_error is None
    assert any(
        "dropped intent foe" in r.getMessage() and reason in r.getMessage() for r in caplog.records
    )


def test_bad_danger_word_is_dropped_and_the_foe_kept() -> None:
    intent = {"kind": "freeform", "foes": [{"id": "npc", "danger": "deadly"}, {"id": "npc"}]}
    providers = _providers(intent, "The guard swings.", {"deltas": []})
    result = TurnPipeline(RS, providers, SpyMemory(), PROMPTS, "pc").run("x", _state(), 1)
    assert result.state.entities["npc"].attrs["danger"] == "normal"
    assert len(result.event.resolution.details["attacks"]) == 1  # listed twice, attacks once


def test_unknown_target_still_lets_foes_attack() -> None:
    intent = {"kind": "attack", "params": {"target": "ghost"}, "foes": [{"id": "npc"}]}
    providers = _providers(intent, "You swing at nothing.", {"deltas": []})
    result = TurnPipeline(RS, providers, SpyMemory(), PROMPTS, "pc").run("x", _tough_guard(), 1)
    assert result.intent_error is not None and result.event.action is None
    assert result.event.resolution.details["attacks"][0]["attacker"] == "npc"


def test_failed_attack_resolution_is_logged_and_the_turn_goes_on(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(action: Action, resolution: object, state: JSON, dice: Dice) -> Resolution:
        dice.roll(1, 6)
        raise RuntimeError("broken attacks")

    monkeypatch.setattr(RS, "resolve_attacks", broken)
    intent = {"kind": "freeform", "foes": [{"id": "npc"}]}
    providers = _providers(intent, "The guard glares.", {"deltas": []})
    result = TurnPipeline(RS, providers, SpyMemory(), PROMPTS, "pc").run("x", _state(), 1)
    assert result.event.resolution is None and result.event.rolls == []
    assert any(r.levelno == logging.ERROR for r in caplog.records)
    # Reported with the turn, so play-test reports list it under Rejected.
    (dropped,) = result.dropped
    assert dropped.proposal == {"foes": [{"id": "npc", "danger": None}]}
    assert "failed to resolve the foes' attacks: RuntimeError: broken attacks" in dropped.reason


def test_intent_requires_foes_and_sees_the_last_turn(tmp_path: Path) -> None:
    providers = _providers({"kind": "freeform", "foes": []}, "Quiet.", {"deltas": []})
    with MemoryStore(tmp_path / "c.sqlite") as store:
        store.save_event(Event(turn=1, seed=0, narration="The guard draws steel."))
        store.save_event(Event(turn=2, seed=0, narration="The guard circles you."))
        state = _state()
        state.turn = 2
        TurnPipeline(RS, providers, store, TurnPrompts.load(), "pc").run("wait", state, 1)
    request = providers.intent.calls[0]
    assert "foes" in request.json_schema["required"]
    body = request.messages[1]["content"]
    assert "## Last turn\n- turn 2: The guard circles you." in body
    assert "draws steel" not in body
