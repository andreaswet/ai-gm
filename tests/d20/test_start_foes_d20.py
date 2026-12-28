"""The parts of ``tests/test_start_foes.py`` that play with the d20 rules."""

from __future__ import annotations

from pathlib import Path

from aigm.core import Entity, GameState
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline.intent import (
    START_FOE,
)
from aigm.pipeline.turn import Providers, TurnPipeline, TurnPrompts, TurnResult
from aigm.ruleset import Action
from aigm.rulesets.d20 import with_rules_pack

RULES_SAMPLE = Path(__file__).resolve().parents[2] / "playtests" / "rules" / "sample"
USAGE = Usage(0, 0, 0.0)


def _stab(tmp_path: Path, seed: int) -> TurnResult | None:
    rules = with_rules_pack(RULES_SAMPLE)
    state = GameState()
    state.add(Entity("p", "character", rules.new_character({"name": "Qwucksum"})))
    state.add(Entity("t_foe_1", "character", {"name": "Goblin archer", START_FOE: "cutpurse"}))
    state.scene.present = ["p", "t_foe_1"]
    state.party = ["p"]
    intent = '{"kind":"attack","actor":"p","params":{"target":"the goblin"},"foes":[]}'
    gm = FakeProvider([Completion(intent, USAGE)] + [Completion('{"target":"p"}', USAGE)] * 20)
    narrator = FakeProvider([Completion("Steel flashes.", USAGE)] * 5)
    extractor = FakeProvider([Completion('{"deltas":[]}', USAGE)] * 5)
    with MemoryStore(tmp_path / f"{seed}.sqlite") as store:
        pipeline = TurnPipeline(
            rules, Providers(gm, narrator, extractor), store, TurnPrompts.load(), "p"
        )
        result = pipeline.start("I stab the goblin", state, seed)
    return result if isinstance(result, TurnResult) else None  # None: a roll waits


def test_stabbing_the_goblin_on_turn_one_starts_the_fight_with_dice(tmp_path: Path) -> None:
    result = next(r for n in range(1, 40) if (r := _stab(tmp_path, n)) is not None)
    assert result.intent_error is None
    assert result.event.action is not None and result.event.action.params["target"] == "t_foe_1"
    assert result.event.rolls  # a fight began (it may already be over)
    assert result.state.entities["t_foe_1"].attrs["foe_kind"] == "cutpurse"


def test_a_button_on_turn_one_also_starts_the_fight(tmp_path: Path) -> None:
    rules = with_rules_pack(RULES_SAMPLE)
    state = GameState()
    state.add(Entity("p", "character", rules.new_character({"name": "Qwucksum"})))
    state.add(Entity("t_foe_1", "character", {"name": "Goblin archer", START_FOE: "cutpurse"}))
    state.scene.present = ["p", "t_foe_1"]
    state.party = ["p"]
    pressed = Action("attack", "p", {"target": "t_foe_1"})
    for seed in range(1, 40):
        gm = FakeProvider([Completion('{"target":"p"}', USAGE)] * 20)
        narrator = FakeProvider([Completion("Steel flashes.", USAGE)] * 5)
        extractor = FakeProvider([Completion('{"deltas":[]}', USAGE)] * 5)
        with MemoryStore(tmp_path / f"b{seed}.sqlite") as store:
            pipeline = TurnPipeline(
                rules, Providers(gm, narrator, extractor), store, TurnPrompts.load(), "p"
            )
            result = pipeline.start("Attack", state, seed, pressed=pressed)
        if isinstance(result, TurnResult):
            break
    assert isinstance(result, TurnResult) and result.event.rolls
    assert result.state.entities["t_foe_1"].attrs["foe_kind"] == "cutpurse"
