"""A party of player characters: who acts, who stays passive, solo detection (D-035, D-036)."""

import json
from dataclasses import dataclass, field

import pytest

from aigm import registry
from aigm.core import Entity, Event, GameState, Scene
from aigm.llm import Completion, FakeProvider, Pricing, PromptTemplate
from aigm.memory import RetrievedMemory
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts, replay
from aigm.ruleset import StateDelta

RS = registry.load("simple_d6")
PRICE = Pricing(1, 2)
PROMPTS = TurnPrompts(
    intent=PromptTemplate("Intent.", "$action_schema\n[$actor @ $scene] $player_input"),
    narrator=PromptTemplate("Narrate.", "Facts: $brief\n$memory\n$scene\n$player_input"),
    extractor=PromptTemplate("Extract.", "$entities\n$scene\n$narration"),
    judge=PromptTemplate("Judge.", "$question [$option] $answer"),
    foe=PromptTemplate("Foe.", "$foe: $targets\n$log"),
)


@dataclass
class _Memory:
    events: list[Event] = field(default_factory=list)

    def save_turn(self, event: Event, entities, *, tokens=0, cost=0.0, narrator_input=None) -> None:
        self.events.append(event)

    def retrieve(self, scene: Scene, query: str, k: int) -> RetrievedMemory:
        return RetrievedMemory((), ())

    def recent_events(self, limit: int, offset: int = 0) -> list[Event]:
        return []


def _state(*, party: bool = True, bram_present: bool = True) -> GameState:
    present = ["ash", "bram"] if bram_present else ["ash"]
    state = GameState(scene=Scene(location="hall", present=present, summary="A cold hall"))
    state.add(Entity("ash", "character", RS.new_character({"name": "Ash"})))
    state.add(Entity("bram", "character", RS.new_character({"name": "Bram"})))
    state.add(Entity("hall", "place", {"name": "Hall", "description": "Drafty."}))
    if party:
        state.party = ["ash", "bram"]
    return state


def _run(intent: object, state: GameState, *, actor: str | None = None, scene: object = None):
    def done(payload: object) -> Completion:
        return Completion(json.dumps(payload), PRICE.usage(1, 1))

    providers = Providers(
        intent=FakeProvider([done(intent)]),
        narrator=FakeProvider([Completion("Prose.", PRICE.usage(1, 1))]),
        extractor=FakeProvider([done({"deltas": [], **({"scene": scene} if scene else {})})]),
    )
    result = TurnPipeline(RS, providers, _Memory(), PROMPTS, "ash").run("go", state, 1, actor)
    return result, providers


def test_party_round_trips_and_defaults_to_the_player() -> None:
    state = _state()
    assert GameState.from_json(state.to_json()).party == ["ash", "bram"]
    assert "party" not in _state(party=False).to_json()
    assert _state(party=False).pcs("ash") == ["ash"]
    with pytest.raises(ValueError, match="not an entity"):
        GameState(party=["ghost"])


def test_alone_means_no_other_party_member_in_the_scene() -> None:
    assert not _state().alone("ash")
    assert _state(bram_present=False).alone("ash")
    assert _state(party=False).alone("ash")


def test_the_intent_model_names_who_acts() -> None:
    result, providers = _run({"kind": "freeform", "actor": "bram", "foes": []}, _state())
    assert result.event.action is None  # freeform
    sent = providers.intent.calls[0].messages[1]["content"]
    assert "ash (the default)" in sent and "bram" in sent and "Ash (ash)" in sent


def test_the_players_choice_overrides_the_model() -> None:
    intent = {"kind": "test", "actor": "ash", "params": {"attribute": "body"}, "foes": []}
    result, _ = _run(intent, _state(), actor="bram")
    assert result.event.action is not None and result.event.action.actor == "bram"


def test_only_a_party_member_can_be_chosen_to_act() -> None:
    with pytest.raises(ValueError, match="not a player character"):
        _run({"kind": "freeform", "foes": []}, _state(), actor="hall")


def test_the_party_member_who_does_not_act_is_passive_in_the_brief() -> None:
    _, providers = _run({"kind": "freeform", "foes": []}, _state())
    sent = providers.narrator.calls[0].messages[1]["content"]
    assert "did not act this turn: Bram (bram)" in sent
    assert "no act, gesture, step or word" in sent


def test_a_lone_character_gets_no_passive_line() -> None:
    _, providers = _run({"kind": "freeform", "foes": []}, _state(party=False))
    assert "did not act" not in providers.narrator.calls[0].messages[1]["content"]


def test_the_extractor_cannot_remove_a_party_member_from_the_scene() -> None:
    scene = {"location": "hall", "left": ["bram"], "arrived": [], "came_along": []}
    result, _ = _run({"kind": "freeform", "foes": []}, _state(), scene=scene)
    assert result.state.scene.present == ["ash", "bram"]


def test_a_freeform_turn_keeps_the_actor_the_model_named() -> None:
    _, providers = _run({"kind": "freeform", "actor": "bram", "foes": []}, _state())
    sent = providers.narrator.calls[0].messages[1]["content"]
    assert "did not act this turn: Ash (ash)" in sent


def test_foes_fight_the_character_the_model_named_even_without_an_action() -> None:
    state = _state()
    state.add(Entity("orc", "character", RS.new_character({"name": "Orc", "reflex": 6})))
    state.scene.present.append("orc")
    foe = {"kind": "freeform", "actor": "bram", "foes": [{"id": "orc", "danger": "tough"}]}
    result, _ = _run(foe, state)
    rows = result.event.resolution.foe_attacks
    assert rows and {row.target for row in rows} == {"Bram"}


def test_a_replay_picks_the_character_the_player_chose() -> None:
    state = _state()
    state.add(Entity("orc", "character", RS.new_character({"name": "Orc", "reflex": 6})))
    state.scene.present.append("orc")
    foe = {"kind": "freeform", "actor": "ash", "foes": [{"id": "orc", "danger": "tough"}]}
    result, _ = _run(foe, state, actor="bram")
    assert {row.target for row in result.event.resolution.foe_attacks} == {"Bram"}
    assert result.event.resolution.details["actor"] == "bram"
    again = replay(
        result.event,
        state,
        ruleset=RS,
        memory=_Memory(),
        prompts=PROMPTS,
        player_id="ash",
    )
    assert again.event.resolution == result.event.resolution
    assert again.state.to_json() == result.state.to_json()


# --- Several characters act in one message (issue 164) ---

_TEST = {"kind": "test", "actor": "ash", "params": {"attribute": "body"}, "foes": []}


def _two(also: object) -> dict:
    return {**_TEST, "also": also}


def test_two_characters_each_get_their_own_roll() -> None:
    also = [{"kind": "test", "actor": "bram", "params": {"attribute": "mind"}}]
    result, providers = _run(_two(also), _state())
    rolls = result.event.rolls
    assert len(rolls) == 2
    rows = result.event.resolution.details["also"]
    assert [row["actor"] for row in rows] == ["bram"]
    sent = providers.narrator.calls[0].messages[1]["content"]
    assert "each acted this turn, in this order: Ash (ash), Bram (bram)" in sent
    assert "did not act" not in sent


def test_the_turn_replays_from_its_seed() -> None:
    also = [{"kind": "test", "actor": "bram", "params": {"attribute": "mind"}}]
    state = _state()
    result, _ = _run(_two(also), state)
    again = replay(
        result.event,
        state,
        ruleset=RS,
        memory=_Memory(),
        prompts=PROMPTS,
        player_id="ash",
    )
    assert again.event.rolls == result.event.rolls
    assert again.event.resolution.details["also"] == result.event.resolution.details["also"]


def test_duplicates_unknown_actors_and_freeform_are_dropped() -> None:
    also = [
        {"kind": "test", "actor": "ash", "params": {"attribute": "mind"}},
        {"kind": "test", "actor": "hall", "params": {"attribute": "mind"}},
        {"kind": "freeform", "actor": "bram"},
    ]
    result, _ = _run(_two(also), _state())
    assert len(result.event.rolls) == 1
    assert "also" not in result.event.resolution.details


def test_an_action_the_ruleset_refuses_is_dropped_and_the_others_still_act() -> None:
    also = [{"kind": "no_such_action", "actor": "bram"}]
    result, _ = _run(_two(also), _state())
    assert len(result.event.rolls) == 1
    assert "also" not in result.event.resolution.details


def test_a_refused_first_action_does_not_stop_the_other_character() -> None:
    first = {"kind": "no_such_action", "actor": "ash", "foes": []}
    also = [{"kind": "test", "actor": "bram", "params": {"attribute": "mind"}}]
    result, _ = _run({**first, "also": also}, _state())
    assert result.event.action is not None and result.event.action.actor == "bram"
    assert len(result.event.rolls) == 1


def test_no_other_actions_in_a_fight() -> None:
    state = _state()
    state.add(Entity("orc", "character", RS.new_character({"name": "Orc", "reflex": 6})))
    state.scene.present.append("orc")
    also = [{"kind": "test", "actor": "bram", "params": {"attribute": "mind"}}]
    result, _ = _run({**_two(also), "foes": [{"id": "orc", "danger": "tough"}]}, state)
    assert "also" not in result.event.resolution.details


def test_the_other_characters_deltas_are_saved_with_the_turn(monkeypatch) -> None:
    real = RS.resolve

    def resolve(action, state, dice):
        out = real(action, state, dice)
        if action.actor == "bram":
            out.deltas.append(StateDelta("set", "bram", "mood", "calm"))
        return out

    monkeypatch.setattr(RS, "resolve", resolve)
    also = [{"kind": "test", "actor": "bram", "params": {"attribute": "mind"}}]
    result, _ = _run(_two(also), _state())
    assert any(d.target == "bram" and d.path == "mood" for d in result.event.resolution.deltas)
    assert result.state.entities["bram"].attrs["mood"] == "calm"


def test_a_replay_parses_a_promoted_action_the_same_way() -> None:
    first = {"kind": "no_such_action", "actor": "ash", "foes": []}
    also = [{"kind": "test", "actor": "bram", "params": {"attribute": "mind"}}]
    state = _state()
    result, _ = _run({**first, "also": also}, state)
    again = replay(
        result.event, state, ruleset=RS, memory=_Memory(), prompts=PROMPTS, player_id="ash"
    )
    assert again.event.rolls == result.event.rolls and again.event.rolls
    assert again.event.action == result.event.action


def test_the_lead_keeps_its_choices_and_the_others_act_after_them(monkeypatch) -> None:
    from aigm.pipeline import Waiting
    from aigm.ruleset import Choice

    monkeypatch.setattr(
        RS, "choices", lambda action, resolution, state: [Choice("push", "Push")], raising=False
    )
    also = [{"kind": "test", "actor": "bram", "params": {"attribute": "mind"}}]
    providers = Providers(
        intent=FakeProvider([Completion(json.dumps(_two(also)), PRICE.usage(1, 1))]),
        narrator=FakeProvider([Completion("Prose.", PRICE.usage(1, 1))]),
        extractor=FakeProvider([Completion('{"deltas": []}', PRICE.usage(1, 1))]),
    )
    pipeline = TurnPipeline(RS, providers, _Memory(), PROMPTS, "ash")
    waiting = pipeline.start("go", _state(), 1, None)
    assert isinstance(waiting, Waiting) and waiting.choices[0].id == "push"
    assert [a.actor for a in waiting.pending] == ["bram"]
    assert len(waiting.dice.log) == 1  # only the lead has rolled so far
    second = pipeline.resume(waiting, None)  # Bram rolls next, and may push too (#167)
    assert isinstance(second, Waiting) and second.action.actor == "bram"
    assert second.pending == () and len(second.dice.log) == 2
    result = pipeline.resume(second, None)
    assert len(result.event.rolls) == 2
    assert [row["actor"] for row in result.event.resolution.details["also"]] == ["bram"]
    assert len(result.event.resolution.details["picks"]) == 2  # both skips, for a replay


def test_every_character_in_a_grouped_message_can_push_and_it_replays(tmp_path) -> None:
    """Issue #167: with the d20 rules both characters fail, each pushes in written order."""
    from pathlib import Path

    from aigm.memory import MemoryStore
    from aigm.pipeline import Waiting
    from aigm.pipeline.turn import replay
    from aigm.ruleset import Pick

    sample = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
    d20 = registry.load("d20", sample)
    state = GameState(scene=Scene(location="hall", present=["ash", "bram"], summary="A wall"))
    for eid, name in (("ash", "Ash"), ("bram", "Bram")):
        state.add(Entity(eid, "character", d20.new_character({"name": name})))
    state.add(Entity("hall", "place", {"name": "Hall", "description": "Drafty."}))
    state.party = ["ash", "bram"]
    intent = {
        "kind": "test",
        "params": {"skill": "Lifting"},
        "also": [{"kind": "test", "actor": "bram", "params": {"skill": "Lifting"}}],
    }
    ok = Completion('{"accept": true, "reason": ""}', PRICE.usage(1, 1))

    def pipeline(store) -> TurnPipeline:
        providers = Providers(
            intent=FakeProvider([Completion(json.dumps(intent), PRICE.usage(1, 1)), ok, ok]),
            narrator=FakeProvider([Completion("Prose.", PRICE.usage(1, 1))]),
            extractor=FakeProvider([Completion('{"deltas": []}', PRICE.usage(1, 1))]),
        )
        return TurnPipeline(d20, providers, store, PROMPTS, "ash")

    # A seed where both Lifting rolls fail (chance 6 each).
    for seed in range(1, 200):
        with MemoryStore(tmp_path / f"s{seed}.sqlite") as store:
            first = pipeline(store).start("we lift the beam", state, seed, None)
            if not isinstance(first, Waiting):
                continue
            second = pipeline(store).resume(first, None)
            if isinstance(second, Waiting) and second.action.actor == "bram":
                break
    else:
        raise AssertionError("no seed where both fail")
    with MemoryStore(tmp_path / "run.sqlite") as store:
        run = pipeline(store)
        waiting = run.start("we lift the beam", state, seed, None)
        assert isinstance(waiting, Waiting) and waiting.action.actor == "ash"
        push = next(c for c in waiting.choices if c.id == "push")
        condition = push.options[0][0] if push.options else None
        waiting = run.resume(waiting, Pick("push", condition, "I strain"))
        assert isinstance(waiting, Waiting) and waiting.action.actor == "bram"
        push = next(c for c in waiting.choices if c.id == "push")
        condition = push.options[0][0] if push.options else None
        result = run.resume(waiting, Pick("push", condition, "I heave"))
        assert not isinstance(result, Waiting)
        details = result.event.resolution.details
        assert [p["choice"] for p in details["picks"]] == ["push", "push"]
        assert "pushed" in details and "pushes the roll" in details["also"][0]["summary"]
    with MemoryStore(tmp_path / "replay.sqlite") as store:
        again = replay(
            result.event, state, ruleset=d20, memory=store, prompts=PROMPTS, player_id="ash"
        )
    assert again.event.rolls == result.event.rolls
    assert again.state.to_json() == result.state.to_json()
