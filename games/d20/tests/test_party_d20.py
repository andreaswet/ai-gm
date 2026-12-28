"""The parts of ``tests/test_party.py`` that play with the d20 rules."""

import json

from test_party import PRICE, PROMPTS

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.llm import Completion, FakeProvider
from aigm.pipeline import Providers, TurnPipeline


def test_every_character_in_a_grouped_message_can_push_and_it_replays(tmp_path) -> None:
    """Issue #167: with the d20 rules both characters fail, each pushes in written order."""
    from pathlib import Path

    from aigm.memory import MemoryStore
    from aigm.pipeline import Waiting
    from aigm.pipeline.turn import replay
    from aigm.ruleset import Pick

    sample = Path(__file__).resolve().parents[3] / "playtests" / "rules" / "sample"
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
        waiting = run.resume(waiting, Pick("push", condition))
        assert isinstance(waiting, Waiting) and waiting.action.actor == "bram"
        push = next(c for c in waiting.choices if c.id == "push")
        condition = push.options[0][0] if push.options else None
        result = run.resume(waiting, Pick("push", condition))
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
