"""Decide before telling: what the player tries is ruled on before the narrator writes
(D-222, #870). A refused move or payment is in the narrator's brief with its reason."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from aigm.core import Entity
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers
from aigm.session import CampaignSession

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
STOPPED = "tried something this turn that the game does not allow, so it does not happen"
USAGE = Usage(0, 0, 0)
BRUTE = {"kind": "character", "label": "brute"}
MILL = {"kind": "place", "name": "Old Mill", "scale": "location"}
LOOK = {
    "deltas": [
        {"op": "create", "target": "brute", "path": "", "value": BRUTE},
        {"op": "create", "target": "mill", "path": "", "value": MILL},
    ],
    "scene": {"came_along": [], "arrived": ["brute"]},
}
INTENTS = {
    "fight": {"kind": "freeform", "foes": [{"id": "brute"}]},
    "run": {"kind": "freeform", "foes": [], "goes_to": "the old mill"},
    "pay": {
        "kind": "freeform",
        "hands_over": [
            {"id": "player", "item": "mark", "count": 9999, "change": "given", "to": "brute"}
        ],
    },
}
EXTRACTED = {
    "look": LOOK,
    # The narration tells the run anyway: the extractor's net refuses it again (D-222).
    "run": {"deltas": [], "scene": {"location": "mill", "came_along": []}},
}


def _session(tmp_path: Path, told: list[Providers]) -> CampaignSession:
    def providers(text: str) -> Providers:
        told.append(
            Providers(
                FakeProvider([Completion(json.dumps(INTENTS.get(text, {})), USAGE)]),
                FakeProvider([Completion("The brute glowers.", USAGE)]),
                FakeProvider([Completion(json.dumps(EXTRACTED.get(text, {"deltas": []})), USAGE)]),
            )
        )
        return told[-1]

    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "rules" / "sample")
    return CampaignSession.create(
        tmp_path / "c.sqlite3",
        "d20",
        "Wren",
        4,
        providers_factory=providers,
        rules_pack="sample",
        data_dir=data,
    )


def _brief(told: list[Providers]) -> str:
    return told[-1].narrator.calls[-1].messages[-1]["content"]


def test_running_from_a_foe_in_reach_is_stopped_before_the_telling(tmp_path: Path) -> None:
    told: list[Providers] = []
    session = _session(tmp_path, told)
    session.play_turn("look")
    session.play_turn("fight")
    where = session._state.scene.location

    view = session.play_turn("run")
    brief = _brief(told)
    assert STOPPED in brief and "brute is still within reach in the fight" in brief
    assert session._state.scene.location == where
    assert session._state.fight is not None
    with MemoryStore(tmp_path / "c.sqlite3") as store:
        (last,) = store.recent_events(1)
    assert last.refused == []  # told already, so the next turn doesn't tell it again
    assert any("within reach" in d.reason for d in view.rejected)  # the net still refused


def test_paying_more_coins_than_carried_is_stopped_before_the_telling(tmp_path: Path) -> None:
    told: list[Providers] = []
    session = _session(tmp_path, told)
    session.play_turn("look")

    session.play_turn("pay")
    brief = _brief(told)
    assert STOPPED in brief and "Wren doesn't carry 9999 mark" in brief


def test_a_turn_that_tries_nothing_refused_has_no_stop_line(tmp_path: Path) -> None:
    told: list[Providers] = []
    session = _session(tmp_path, told)
    session.play_turn("look")
    assert STOPPED not in _brief(told)


def test_a_far_site_without_a_journey_is_stopped(tmp_path: Path) -> None:
    told: list[Providers] = []
    session = _session(tmp_path, told)
    session.play_turn("look")
    state = session._state.copy()
    ford = {"name": "Ford", "scale": "location", "position": {"x": 10, "y": 10}}
    state.add(Entity("ford", "place", ford))
    state.scene.location = "ford"
    state.entities["mill"].attrs["position"] = {"x": 60, "y": 40}
    with session._open() as store:
        stopped = session._pipeline(store, "go")._stopped({"goes_to": "mill"}, state, state)
    assert stopped == ["Old Mill is another site on the map: getting there is a journey (travel)"]


def test_a_task_done_this_turn_opens_the_way_before_the_ruling() -> None:
    """Codex on PR 886: the ruling sees the task this turn's roll finished."""
    from test_tasks import RS, TASKS, _waypoints

    from aigm.pipeline import TurnPipeline, TurnPrompts

    for seed in range(40):
        intent = '{"kind":"freeform","task":"door","goes_to":"altar","foes":[],"surprise":[]}'
        narrator = FakeProvider([Completion("You find the stair and go down.", USAGE)])
        moved = {"deltas": [], "scene": {"location": "altar", "came_along": []}}
        providers = Providers(
            FakeProvider([Completion(intent, USAGE)]),
            narrator,
            FakeProvider([Completion(json.dumps(moved), USAGE)]),
        )
        with MemoryStore(":memory:") as memory:
            pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
            after = pipeline.run(
                "I search for the door and go on.", _waypoints(roll="Mending"), seed
            ).state
        if after.entities["tomb"].attrs[TASKS][0].get("progress"):
            break
    else:
        raise AssertionError("no seed found the door")
    assert after.scene.location == "altar"
    assert STOPPED not in narrator.calls[0].messages[-1]["content"]


def test_a_gate_a_hidden_piece_here_could_open_is_not_stopped() -> None:
    """Codex on PR 886: the third piece may be taken on the way in, which opens the gate,
    so the ruling leaves that move to the extractor's check (D-127)."""
    from test_prepared import GATES, GOAL, RS, _goal_state

    from aigm.pipeline import TurnPipeline, TurnPrompts

    state = _goal_state("alderbank", ["alderbank"], carried=2)
    state.entities["pc"].attrs["items"] = {"crown piece": 2}
    state.scene.present = ["pc"]
    providers = Providers(FakeProvider([]), FakeProvider([]), FakeProvider([]))
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
        pipeline.goal, pipeline.gates = GOAL, GATES
        assert pipeline._stopped({"goes_to": "reedcross"}, state, state) == []
        state.entities["pc"].attrs["items"] = {}
        assert pipeline._stopped({"goes_to": "reedcross"}, state, state)  # still shut


def test_places_the_rules_reached_this_turn_count_for_the_ruling() -> None:
    """Codex on PR 886: the ruling sees the trail as the extractor's check does (D-184)."""
    from test_paths import KNOWN, _Moves, _state

    from aigm.pipeline import TurnPipeline, TurnPrompts
    from aigm.pipeline.paths import Waypoint

    climb = {"kind": "test", "actor": "pc", "params": {"skill": "Climbing"}, "goes_to": "altar"}
    extracted = {"deltas": [], "scene": {"location": "altar", "came_along": []}}
    narrator = FakeProvider([Completion("You climb on.", USAGE)])
    providers = Providers(
        FakeProvider([Completion(json.dumps(climb), USAGE)]),
        narrator,
        FakeProvider([Completion(json.dumps(extracted), USAGE)]),
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(_Moves(), providers, memory, TurnPrompts.load(), "pc")
        pipeline.waypoints = {"altar": Waypoint("tomb", 1)}
        pipeline.pack_places = KNOWN
        result = pipeline.run("I climb over the ledge to the altar.", _state("tomb"), 3)
    assert result.state.scene.location == "altar"
    assert STOPPED not in narrator.calls[0].messages[-1]["content"]


def test_only_what_the_character_carries_is_ruled_after_a_move() -> None:
    """Codex on PR 886: who is there to take a payment is for the story, here or after a
    move; carrying enough is ruled either way; finds and gifts are never ruled."""
    from test_paths import _state

    from aigm import registry
    from aigm.pipeline import TurnPipeline, TurnPrompts

    state = _state("path")
    state.entities["pc"].attrs["items"] = {"rope": 1}
    give = {"id": "pc", "item": "rope", "change": "given", "to": "keeper"}
    rules = registry.load("d20", SAMPLE)
    with MemoryStore(":memory:") as memory:
        providers = Providers(FakeProvider([]), FakeProvider([]), FakeProvider([]))
        pipeline = TurnPipeline(rules, providers, memory, TurnPrompts.load(), "pc")
        # Nobody here to take it: someone may come, so that is for the story (Codex).
        assert pipeline._stopped({"hands_over": [give]}, state, state) == []
        assert pipeline._stopped({"goes_to": "tomb", "hands_over": [give]}, state, state) == []
        for change in ("used", "given"):  # Codex on PR 886: a payment there too
            lots = {**give, "change": change, "count": 5}
            (why,) = pipeline._stopped({"goes_to": "tomb", "hands_over": [lots]}, state, state)
            assert "doesn't carry 5 rope" in why
        state.add(Entity("ash", "character", {"name": "Ash"}))
        state.party = ["pc", "ash"]
        state.scene.present.append("ash")
        hand = [{**give, "to": "ash"}, {"id": "ash", "item": "rope", "change": "dropped"}]
        assert pipeline._stopped({"goes_to": "tomb", "hands_over": hand}, state, state) == []
        pick = {"id": "pc", "item": "gold", "change": "picked up"}
        assert pipeline._stopped({"hands_over": [pick]}, state, state) == []


def test_an_item_the_rules_used_up_is_not_stopped() -> None:
    """Codex on PR 886: the rules' own use of an item is not a refusal to tell."""
    from test_paths import _state

    from aigm import registry
    from aigm.pipeline import TurnPipeline, TurnPrompts

    before = _state("path")
    before.entities["pc"].attrs["items"] = {"bandage": 1}
    after = before.copy()
    after.entities["pc"].attrs["items"] = {}  # the rules' treatment used it
    used = {"hands_over": [{"id": "pc", "item": "bandage", "change": "used"}]}
    rules = registry.load("d20", SAMPLE)
    with MemoryStore(":memory:") as memory:
        providers = Providers(FakeProvider([]), FakeProvider([]), FakeProvider([]))
        pipeline = TurnPipeline(rules, providers, memory, TurnPrompts.load(), "pc")
        assert pipeline._stopped(used, before, after) == []


def test_a_payment_the_rules_already_took_is_not_stopped() -> None:
    """Codex on PR 886: a purchase the rules resolved has paid; the ruling leaves it be."""
    from test_paths import _state

    from aigm import registry
    from aigm.pipeline import TurnPipeline, TurnPrompts

    before = _state("path")
    before.entities["pc"].attrs["coins"] = {"mark": 10}
    after = before.copy()
    after.entities["pc"].attrs["coins"] = {"mark": 4}  # the rules took six for the lanterns
    paid = {"hands_over": [{"id": "pc", "item": "mark", "count": 6, "change": "given"}]}
    rules = registry.load("d20", SAMPLE)
    with MemoryStore(":memory:") as memory:
        providers = Providers(FakeProvider([]), FakeProvider([]), FakeProvider([]))
        pipeline = TurnPipeline(rules, providers, memory, TurnPrompts.load(), "pc")
        assert pipeline._stopped(paid, before, after) == []
        assert pipeline._stopped(paid, after, after)  # with no trade this turn: four marks


def test_what_could_come_to_hand_this_turn_is_not_stopped() -> None:
    """Codex on PR 886: picking up the rope here and giving it away may both happen."""
    from test_paths import _state

    from aigm import registry
    from aigm.pipeline import TurnPipeline, TurnPrompts

    state = _state("tomb")
    state.add(Entity("keeper", "character", {"name": "Keeper"}))
    state.scene.present.append("keeper")
    give = {"hands_over": [{"id": "pc", "item": "rope", "change": "given", "to": "keeper"}]}
    rules = registry.load("d20", SAMPLE)
    with MemoryStore(":memory:") as memory:
        providers = Providers(FakeProvider([]), FakeProvider([]), FakeProvider([]))
        pipeline = TurnPipeline(rules, providers, memory, TurnPrompts.load(), "pc")
        assert pipeline._stopped(give, state, state) == ["pc doesn't carry 1 rope"]
        state.entities["tomb"].attrs["items"] = {"rope": 1}
        assert pipeline._stopped(give, state, state) == []


def test_a_story_word_for_coins_the_payer_has_is_not_stopped() -> None:
    """Play-test 2026-12-23, turn 14: the ferryman asked "a copper" and the intent paid "1
    copper", which is no coin of the game; the hero had pennies, so that is not sure."""
    from test_paths import _state

    from aigm import registry
    from aigm.pipeline import TurnPipeline, TurnPrompts

    state = _state("path")
    fare = {"hands_over": [{"id": "pc", "item": "copper", "change": "given", "to": "osk"}]}
    rules = registry.load("d20", SAMPLE)
    with MemoryStore(":memory:") as memory:
        providers = Providers(FakeProvider([]), FakeProvider([]), FakeProvider([]))
        pipeline = TurnPipeline(rules, providers, memory, TurnPrompts.load(), "pc")
        assert pipeline._stopped(fare, state, state) == ["pc doesn't carry 1 copper"]
        state.entities["pc"].attrs["coins"] = {"penny": 12}
        assert pipeline._stopped(fare, state, state) == []
        many = {"hands_over": [{"id": "pc", "item": "penny", "count": 20, "change": "used"}]}
        assert pipeline._stopped(many, state, state) == ["pc doesn't carry 20 penny"]
        rope = {"hands_over": [{"id": "pc", "item": "rope", "change": "used"}]}
        assert pipeline._stopped(rope, state, state) == ["pc doesn't carry 1 rope"]  # Codex
