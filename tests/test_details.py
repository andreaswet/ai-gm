"""Now and then the GM asks the player to add a detail (D-201)."""

from __future__ import annotations

import json
from pathlib import Path

from aigm.core import Entity, GameState
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline.details import (
    ASKED,
    FACTS,
    GAP,
    SAME_PLACE_GAP,
    answer_deltas,
    ask_brief,
    asks,
    facts_text,
    question_due,
    subject,
)
from aigm.pipeline.prep import prep_slots
from aigm.pipeline.turn import Providers, TurnPipeline, TurnPrompts, TurnResult
from aigm.rulesets.simple_d6 import SimpleD6

ASK = "Code asks for one question this turn (D-201)"


def _state(turn: int = 5) -> GameState:
    state = GameState()
    state.add(Entity("pc", "character", {"name": "Richard"}))
    state.add(Entity("olla", "character", {"name": "Olla"}))
    state.add(Entity("mill", "place", {"name": "Mill", "scale": "area"}))
    state.scene.present = ["pc", "olla"]
    state.scene.location = "mill"
    state.party = ["pc"]
    state.turn = turn
    return state


def _turn(tmp_path: Path, state: GameState, intent: dict, narration: str):
    usage = Usage(0, 0, 0.0)
    scene = {"came_along": [], "shown": []}
    providers = Providers(
        FakeProvider([Completion(json.dumps(intent), usage)]),
        FakeProvider([Completion(narration, usage)]),
        FakeProvider([Completion(json.dumps({"deltas": [], "scene": scene}), usage)]),
    )
    with MemoryStore(tmp_path / f"{state.turn}.sqlite") as store:
        pipeline = TurnPipeline(SimpleD6(), providers, store, TurnPrompts.load(), "pc")
        result = pipeline.start("I sit by the fire", state, state.turn + 1)
    assert isinstance(result, TurnResult)
    brief = "\n".join(m["content"] for m in providers.narrator.calls[0].messages)
    schema = providers.intent.calls[0].json_schema["properties"]
    return result.state, brief, schema


CALM = {"kind": "freeform", "foes": [], "surprise": [], "quiet": True, "talking": False}
QUESTION = 'Olla stirs the pot.\n\nOlla: "You never said where you grew up. Where was it?"'


def test_a_calm_turn_asks_and_the_answer_is_kept(tmp_path: Path) -> None:
    state, brief, schema = _turn(tmp_path, _state(), CALM, QUESTION)
    asked = next(line for line in brief.splitlines() if ASK in line)
    assert "about the player's character: their past" in asked and "Richard" not in asked
    assert "detail" not in schema
    assert state.campaign[ASKED] == {
        "turn": 6,
        "about": "pc",
        "place": "mill",
        "open": True,
        "count": 1,
    }
    answer = {**CALM, "detail": "Richard grew up on a fishing boat off the cold coast."}
    state, brief, schema = _turn(tmp_path, state, answer, "You nod.")
    assert "detail" in schema and ASK not in brief  # one question, then a gap
    # The narrator of the answering turn reads the kept fact (Codex review on #788).
    assert "it is now true and is kept: Richard grew up on a fishing boat" in brief
    assert state.entities["pc"].attrs[FACTS] == [
        "Richard grew up on a fishing boat off the cold coast."
    ]
    assert state.campaign[ASKED]["open"] is False
    # Skipped or not, the question is open for one turn only.
    state, _, schema = _turn(tmp_path, state, CALM, "You rest.")
    assert "detail" not in schema


def test_a_skipped_question_changes_nothing_but_closing(tmp_path: Path) -> None:
    state, _, _ = _turn(tmp_path, _state(), CALM, QUESTION)
    state, _, schema = _turn(tmp_path, state, {**CALM, "detail": ""}, "You eat.")
    assert "detail" in schema
    assert FACTS not in state.entities["pc"].attrs
    assert state.campaign[ASKED]["open"] is False


def test_narration_without_a_question_does_not_count_as_asked(tmp_path: Path) -> None:
    state, brief, _ = _turn(tmp_path, _state(), CALM, "You rest by the fire.")
    assert ASK in brief and ASKED not in (state.campaign or {})
    _, brief, schema = _turn(tmp_path, state, CALM, "You rest on.")
    assert ASK in brief and "detail" not in schema  # the next calm turn may ask again


def test_never_in_a_fight_on_a_roll_or_early(tmp_path: Path) -> None:
    fight = {**CALM, "foes": [{"id": "olla", "danger": "weak", "creature": "human"}]}
    _, brief, _ = _turn(tmp_path, _state(), fight, "Olla swings at you.")
    assert ASK not in brief
    _, brief, _ = _turn(tmp_path, _state(turn=1), CALM, "You rest.")
    assert ASK not in brief
    assert not question_due(_state(), 6, calm=False)


def test_one_question_per_place_visit_and_a_gap() -> None:
    state = _state()
    state.campaign = {ASKED: {"turn": 6, "about": "pc", "place": "mill", "count": 1}}
    assert not question_due(state, 6 + GAP, calm=True)  # same place
    assert question_due(state, 6 + SAME_PLACE_GAP, calm=True)
    state.campaign[ASKED]["place"] = "yard"
    assert not question_due(state, 6 + GAP - 1, calm=True)
    assert question_due(state, 6 + GAP, calm=True)


def test_subjects_take_turns_between_the_character_and_the_place() -> None:
    state = _state()
    assert subject(state, "pc") == ("pc", "character")
    state.campaign = {ASKED: {"count": 1}}
    assert subject(state, "pc") == ("mill", "place")
    state.scene.location = None
    assert subject(state, "pc") == ("pc", "character")


def test_a_long_answer_is_refused_and_the_list_is_capped() -> None:
    state = _state()
    deltas, refused = answer_deltas({"detail": "word " * 31}, state, "mill")
    assert refused and len(deltas) == 1
    state.entities["mill"].attrs[FACTS] = [f"fact {n}" for n in range(20)]
    deltas, _ = answer_deltas({"detail": "The mill was built by giants."}, state, "mill")
    kept = deltas[-1].value
    assert len(kept) == 20 and kept[0] == "fact 1" and kept[-1].endswith("giants.")


def test_only_the_last_paragraph_counts_as_the_question() -> None:
    assert asks('Hob asks "why?" and leaves.\n\nWhat was your mother\'s trade?')
    assert not asks("What now? He shrugs.\n\nYou rest.")


def test_prep_reads_the_details_the_player_added() -> None:
    state = _state()
    state.entities["mill"].attrs[FACTS] = ["A drowned miller haunts the race."]
    assert facts_text(state) == "- mill (Mill): A drowned miller haunts the race."
    slots = prep_slots(state, None, ["pc"], 3, "")
    assert slots["player_facts"] == "- mill (Mill): A drowned miller haunts the race."


def test_only_a_party_of_several_names_the_character_asked_about() -> None:
    state = _state()
    assert "Richard" not in ask_brief(state, ("pc", "character"), "$about")
    state.party = ["pc", "olla"]
    assert "the player's character Richard:" in ask_brief(state, ("pc", "character"), "$about")
    assert "Mill, the place" in ask_brief(state, ("mill", "place"), "$about")
