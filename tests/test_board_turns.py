"""The pipeline's side of fight boards: picking one as a fight begins, and the board as
text for the AI (D-120)."""

from __future__ import annotations

import json
from pathlib import Path

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.core.board import describe, parse_board
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.intent import _intent_schema
from aigm.session.settings import load_setting_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
PACK = load_setting_pack(Path(__file__).parents[1] / "playtests" / "settings" / "board-road")
USAGE = Usage(0, 0, 0.0)


def _state(place: str) -> GameState:
    state = GameState(scene=Scene(place, ["pc", "orc"]))
    for entity in PACK.places:
        state.add(entity)
    state.add(Entity("pc", "character", RS.new_character({"name": "Wren"})))
    orc = {"name": "Orc", "hp": 6, "max_hp": 6, "attack": 20, "damage": 2}
    state.add(Entity("orc", "character", orc))
    state.party = ["pc"]
    return state


def _attack(state: GameState, board: dict | None = None) -> tuple[GameState, FakeProvider]:
    intent = {"kind": "freeform", "foes": [{"id": "orc"}], **({"board": board} if board else {})}
    narrator = FakeProvider([Completion("Steel rings.", USAGE)] * 3)
    providers = Providers(
        FakeProvider([Completion(json.dumps(intent), USAGE)]),
        narrator,
        FakeProvider([Completion('{"deltas":[]}', USAGE)]),
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
        pipeline.boards = PACK.boards
        return pipeline.run("The orc charges!", state, 1).state, narrator


def test_a_fight_at_a_place_with_a_board_uses_it() -> None:
    state, narrator = _attack(_state("forest_road"))
    assert state.fight is not None and state.fight["board"]["id"] == "rutted_road"
    sent = narrator.calls[0].messages[-1]["content"]
    assert "fight_board" in sent and "The rutted road: 14 by 6 squares of 2 m" in sent


def test_elsewhere_the_gm_names_the_environment() -> None:
    state, _ = _attack(_state("beech_hollow"), {"environment": "hall", "reason": "an inn"})
    assert state.fight is not None and state.fight["board"]["id"] == "roadside_inn"


def test_an_environment_without_boards_falls_back_to_any_generic_board() -> None:
    state, _ = _attack(_state("beech_hollow"), {"environment": "swamp", "reason": "mud"})
    assert state.fight is not None and state.fight["board"]["environment"] in ("woods", "hall")


def test_the_board_field_is_offered_only_with_environments() -> None:
    assert "board" not in _intent_schema()["properties"]
    field = _intent_schema(["hall", "woods"])["properties"]["board"]
    assert field["properties"]["environment"] == {"enum": ["hall", "woods"]}


def test_the_board_as_text_marks_everyone_with_a_number() -> None:
    board = parse_board("h", "A hall", "#####\n#P.F#\n#.r.#", {"r": "rough"}, environment="hall")
    text = describe(board, {"pc": (1, 1), "orc": (2, 2)}, {"pc": "Wren", "orc": "Orc"}, 2)
    assert text.splitlines() == [
        "A hall: 5 by 3 squares of 2 m, columns A-E left to right, rows 1-3 top to bottom.",
        "Grid: . open, # wall, + door, ^ ascent, P and F start squares, r rough; numbers are "
        "creatures.",
        "#####",
        "#1.F#",
        "#.2.#",
        "1 Wren at B2; 2 Orc at C3 (rough).",
    ]
