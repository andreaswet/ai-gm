"""Who comes into the scene is made by code before the narrator tells it (D-191)."""

from __future__ import annotations

import json
from pathlib import Path

from aigm.core import Entity, GameState, apply_delta
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline.arrivals import GROUP_MAX, TURN_MAX, arrival_deltas, arrivals_brief
from aigm.pipeline.intent import START_FOE, WAITING_FOE, place_foe_deltas, start_foes_in
from aigm.pipeline.turn import Providers, TurnPipeline, TurnPrompts, TurnResult
from aigm.rulesets.simple_d6 import SimpleD6

SIGN = "Foes wait, not yet met, at: $places."


def _state() -> GameState:
    state = GameState()
    state.add(Entity("pc", "character", {"name": "Richard"}))
    state.add(Entity("gate", "place", {"name": "Gate", "scale": "area"}))
    state.scene.present = ["pc"]
    state.scene.location = "gate"
    state.party = ["pc"]
    return state


def _cast(state: GameState, rows: object, kinds: tuple[str, ...] = ()) -> GameState:
    deltas, _, _ = arrival_deltas({"arrivals": rows}, state, ["pc"], kinds)
    for delta in deltas:
        state = apply_delta(state, delta)
    return state


def test_an_arrival_is_made_and_put_in_the_scene() -> None:
    state = _cast(_state(), [{"label": "a toll guard"}])
    assert state.scene.present == ["pc", "toll_guard"]
    assert state.entities["toll_guard"].attrs == {"label": "a toll guard"}


def test_a_group_makes_one_character_each_with_its_foe_kind() -> None:
    state = _cast(_state(), [{"label": "wolf", "count": 3, "kind": "wolf"}], ("wolf",))
    wolves = [e for e in state.scene.present if e != "pc"]
    assert wolves == ["wolf", "wolf_2", "wolf_3"]
    assert {state.entities[e].attrs[START_FOE] for e in wolves} == {"wolf"}
    # Being here starts no fight, even on the first turn (D-180).
    assert {state.entities[e].attrs[WAITING_FOE] for e in wolves} == {"gate"}
    assert start_foes_in(state, ()) == ()


def test_a_kind_the_ruleset_does_not_list_is_left_out() -> None:
    state = _cast(_state(), [{"label": "wolf", "kind": "dire wolf"}], ("wolf",))
    assert START_FOE not in state.entities["wolf"].attrs


def test_bad_rows_are_refused_with_a_reason() -> None:
    state = _state()
    state.add(Entity("toll_guard", "character", {"label": "a toll guard"}))
    state.scene.present.append("toll_guard")
    rows = [{"label": ""}, "x", {"label": "the toll guard"}, {"label": "crowd", "count": 0}]
    deltas, bad, lines = arrival_deltas({"arrivals": rows}, state, ["pc"])
    assert deltas == [] and lines == []
    assert [reason for _, reason in bad] == [
        "an arrival needs a label",
        "an arrival needs a label",
        "already in the scene",
        f"at most {TURN_MAX} beings arrive in a turn",
    ]
    assert arrival_deltas({"arrivals": "wolves"}, state, ["pc"])[1][0][1] == (
        "arrivals must be a list"
    )
    assert arrival_deltas({}, state, ["pc"]) == ([], [], [])


def test_counts_are_capped_per_group_and_per_turn() -> None:
    rows = [{"label": "rat", "count": 50}, {"label": "bat", "count": 50}, {"label": "cat"}]
    deltas, bad, lines = arrival_deltas({"arrivals": rows}, _state(), ["pc"])
    made = [d.target for d in deltas if d.op == "create"]
    assert len(made) == TURN_MAX
    assert len([m for m in made if m.startswith("rat")]) == GROUP_MAX
    assert lines == [f"rat (×{GROUP_MAX})", f"bat (×{TURN_MAX - GROUP_MAX})"]
    assert len(bad) == 1  # the cat: the turn is full


def test_nobody_is_cast_into_a_fight() -> None:
    state = _state()
    state.fight = {"round": 1}
    deltas, bad, _ = arrival_deltas({"arrivals": [{"label": "wolf"}]}, state, ["pc"])
    assert deltas == [] and bad[0][1] == "nobody is cast into a fight under way"


def test_an_id_in_use_gets_a_free_one() -> None:
    state = _state()
    state.add(Entity("wolf", "character", {"label": "wolf", "dead": True}))
    state = _cast(state, [{"label": "wolf"}])
    assert "wolf_2" in state.scene.present


def test_the_brief_names_who_is_new() -> None:
    assert arrivals_brief([]) == ""
    assert arrivals_brief(["a toll guard", "wolf (×3)"]).endswith("a toll guard; wolf (×3)")


def test_the_narrator_and_the_next_turn_see_the_arrival(tmp_path: Path) -> None:
    usage = Usage(0, 0, 0.0)
    intent = {"kind": "freeform", "foes": [], "surprise": [], "arrivals": [{"label": "a guard"}]}
    narrator = FakeProvider([Completion("A guard steps out and bars the gate.", usage)])
    providers = Providers(
        FakeProvider([Completion(json.dumps(intent), usage)]),
        narrator,
        FakeProvider([Completion('{"deltas":[]}', usage)]),
    )
    with MemoryStore(tmp_path / "t.sqlite") as store:
        pipeline = TurnPipeline(SimpleD6(), providers, store, TurnPrompts.load(), "pc")
        result = pipeline.start("I walk up to the gate", _state(), 1)
    assert isinstance(result, TurnResult)
    told = narrator.calls[0].messages[-1]["content"]
    assert "New in the scene this turn" in told and '"guard"' in told
    # The extractor reported nobody, and the guard is still there to speak to or fight.
    assert "guard" in result.state.scene.present


def test_a_cast_being_is_taken_as_the_places_waiting_foe(tmp_path: Path) -> None:
    usage = Usage(0, 0, 0.0)
    intent = {"kind": "freeform", "foes": [], "surprise": [], "arrivals": [{"label": "cultist"}]}
    providers = Providers(
        FakeProvider([Completion(json.dumps(intent), usage)]),
        FakeProvider([Completion("A robed figure chants.", usage)]),
        FakeProvider([Completion('{"deltas":[]}', usage)]),
    )
    waiting = Entity("gate_foe_1", "character", {"name": "Cultist", START_FOE: "cutpurse"})
    with MemoryStore(tmp_path / "t.sqlite") as store:
        pipeline = TurnPipeline(SimpleD6(), providers, store, TurnPrompts.load(), "pc")
        pipeline.place_foes = {"gate": [waiting]}
        result = pipeline.start("I look around", _state(), 1)
    assert isinstance(result, TurnResult)
    others = [e for e in result.state.scene.present if e != "pc"]
    assert others == ["cultist"]
    assert result.state.entities["cultist"].attrs[START_FOE] == "cutpurse"


def test_a_cast_being_with_a_foe_kind_is_still_taken_as_the_waiting_foe() -> None:
    state = _cast(_state(), [{"label": "wolf", "kind": "wolf"}], ("wolf",))
    waiting = {"gate": [Entity("gate_foe_1", "character", {"name": "Wolf", START_FOE: "dire"})]}
    for delta in place_foe_deltas(state, waiting, ["wolf"]):
        state = apply_delta(state, delta)
    assert [e for e in state.scene.present if e != "pc"] == ["wolf"]
    assert state.entities["wolf"].attrs[START_FOE] == "dire"  # the pack's kind wins


def test_someone_met_only_on_success_stays_out_when_the_roll_failed() -> None:
    rows = [{"label": "a prisoner", "on_success": True}, {"label": "a passer-by"}]
    deltas, bad, lines = arrival_deltas({"arrivals": rows}, _state(), ["pc"], failed=True)
    assert lines == ["a passer-by"]
    assert bad == [(rows[0], "the action that would have met them failed")]
    assert arrival_deltas({"arrivals": rows}, _state(), ["pc"])[2] == ["a prisoner", "a passer-by"]


def test_a_cast_group_the_extractor_shows_is_not_made_again(tmp_path: Path) -> None:
    usage = Usage(0, 0, 0.0)
    wolves = [{"label": "wolf", "count": 3}]
    intent = {"kind": "freeform", "foes": [], "surprise": [], "arrivals": wolves}
    shown = [{"id": "wolf", "label": "wolf", "count": 3}]
    report = {"deltas": [], "scene": {"came_along": [], "shown": shown}}
    providers = Providers(
        FakeProvider([Completion(json.dumps(intent), usage)]),
        FakeProvider([Completion("Three wolves pad out of the trees.", usage)]),
        FakeProvider([Completion(json.dumps(report), usage)]),
    )
    with MemoryStore(tmp_path / "t.sqlite") as store:
        pipeline = TurnPipeline(SimpleD6(), providers, store, TurnPrompts.load(), "pc")
        result = pipeline.start("I walk on", _state(), 1)
    assert isinstance(result, TurnResult)
    assert sorted(result.state.scene.present) == ["pc", "wolf", "wolf_2", "wolf_3"]


def test_a_cast_group_stays_whole_when_the_party_moves(tmp_path: Path) -> None:
    usage = Usage(0, 0, 0.0)
    wolves = [{"label": "wolf", "count": 3}]
    intent = {"kind": "freeform", "foes": [], "surprise": [], "arrivals": wolves}
    shown = [{"id": "wolf", "label": "wolf", "count": 3}]
    scene = {"location": "woods", "came_along": [], "shown": shown}
    report = {"deltas": [], "scene": scene}
    providers = Providers(
        FakeProvider([Completion(json.dumps(intent), usage)]),
        FakeProvider([Completion("In the woods three wolves close in.", usage)]),
        FakeProvider([Completion(json.dumps(report), usage)]),
    )
    state = _state()
    state.add(Entity("woods", "place", {"label": "the woods"}))
    with MemoryStore(tmp_path / "t.sqlite") as store:
        pipeline = TurnPipeline(SimpleD6(), providers, store, TurnPrompts.load(), "pc")
        result = pipeline.start("I walk into the woods", state, 1)
    assert isinstance(result, TurnResult)
    assert result.state.scene.location == "woods"
    assert sorted(result.state.scene.present) == ["pc", "wolf", "wolf_2", "wolf_3"]


def test_a_known_character_comes_back_in_by_id() -> None:
    state = _state()
    state.add(Entity("mara", "character", {"name": "Mara", "home": "gate"}))
    state.add(Entity("old_tam", "character", {"name": "Old Tam", "dead": True}))
    rows = [{"id": "mara"}, {"id": "mara"}, {"id": "old_tam"}, {"id": "nobody"}, {"id": "pc"}]
    deltas, bad, lines = arrival_deltas({"arrivals": rows}, state, ["pc"])
    assert [(d.op, d.path, d.value) for d in deltas] == [("add", "present", "mara")]
    assert lines == ["Mara"]
    assert [reason for _, reason in bad] == [
        "already in the scene",
        "the dead don't arrive",
        "an arriving ID must be a known character",
        "an arriving ID must be a known character",
    ]


def test_foes_waiting_next_door_are_named_for_a_sign() -> None:
    from aigm.pipeline.intent import PLACED_FOES, foe_signs

    state = _state()
    state.add(Entity("vale", "place", {"name": "Vale", "scale": "region"}))
    state.entities["gate"].attrs["inside"] = "vale"
    state.add(Entity("altar", "place", {"name": "The Altar", "scale": "area", "inside": "vale"}))
    waiting = {"altar": [Entity("cultist", "character", {"name": "Cultist"})]}
    assert "Foes wait, not yet met, at: The Altar." in foe_signs(state, waiting, SIGN)
    state.campaign = {PLACED_FOES: ["altar"]}
    assert foe_signs(state, waiting, SIGN) == ""
    assert foe_signs(state, {}, SIGN) == ""
