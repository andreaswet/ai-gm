"""Things the story puts in the party's way are kept and opened by code (D-192)."""

from __future__ import annotations

import json
from pathlib import Path

from aigm.core import Entity, GameState, apply_delta
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline.barriers import (
    BARRIERS,
    NEW,
    OPEN_MAX,
    barrier_deltas,
    barrier_lines,
    barrier_refusal,
    barrier_schema,
    claimed_deltas,
    gone_deltas,
    met_deltas,
    obstacle_schema,
    open_barriers,
)
from aigm.pipeline.extraction import check_extracted
from aigm.pipeline.turn import Providers, TurnPipeline, TurnPrompts, TurnResult
from aigm.ruleset import StateDelta
from aigm.rulesets.simple_d6 import SimpleD6

GUARD = {"what": "the toll guard at the gate", "past": "pay the toll or talk him round"}


def _state() -> GameState:
    state = GameState()
    state.add(Entity("pc", "character", {"name": "Richard"}))
    state.add(Entity("guard", "character", {"name": "Odo"}))
    state.add(Entity("vale", "place", {"name": "Vale", "scale": "region"}))
    state.add(Entity("road", "place", {"name": "Road", "scale": "area", "inside": "vale"}))
    state.add(Entity("town", "place", {"name": "Town", "scale": "area", "inside": "vale"}))
    state.add(Entity("inn", "place", {"name": "Inn", "scale": "area", "inside": "town"}))
    state.scene.present = ["pc", "guard"]
    state.scene.location = "road"
    state.party = ["pc"]
    return state


def _kept(state: GameState, *rows: dict) -> GameState:
    deltas, bad = barrier_deltas({BARRIERS: list(rows)}, state, ["pc"])
    assert bad == []
    for delta in deltas:
        state = apply_delta(state, delta)
    return state


def test_a_reported_obstacle_is_kept_on_the_partys_place() -> None:
    state = _kept(_state(), {**GUARD, "bars": "town", "who": "guard"})
    ((place, row),) = open_barriers(state)
    assert place == "road"
    assert row == {
        "id": "the_toll_guard_at_the_gate",
        **GUARD,
        "status": "open",
        "bars": "town",
        "who": "guard",
    }
    assert "it bars Town; what gets past it: pay the toll" in barrier_lines(state)
    assert obstacle_schema(state)["obstacle"]["properties"]["id"] == {"enum": [row["id"]]}
    assert obstacle_schema(_state()) is None


def test_it_bars_the_place_it_names_and_all_inside_it() -> None:
    before = _kept(_state(), {**GUARD, "bars": "town"})
    assert barrier_refusal(before, before, "town") == (
        "something is in the way: the toll guard at the gate; "
        "what gets past it: pay the toll or talk him round"
    )
    assert barrier_refusal(before, before, "inn") is not None
    assert barrier_refusal(before, before, "vale") is None  # back out is always open


def test_one_that_names_no_saved_place_bars_only_somewhere_new() -> None:
    # D-301: in the d20 evening "no ferry crossing", with no place named, kept the hero from
    # every house on her own bank.
    before = _kept(_state(), {"what": "a locked door", "past": "the key", "bars": NEW})
    assert "bars" not in open_barriers(before)[0][1]
    assert barrier_refusal(before, before, "town") is None  # a saved place beside this one
    assert barrier_refusal(before, before, "inn") is None
    assert barrier_refusal(before, before, "vale") is None
    now = before.copy()
    now.add(Entity("cellar", "place", {"name": "Cellar", "scale": "area", "inside": "vale"}))
    assert barrier_refusal(before, now, "cellar") is not None  # a place made this turn


def test_the_extractor_picks_what_is_barred_from_the_places_nearby() -> None:
    state = _state()
    state.add(Entity("shed", "place", {"name": "Shed", "scale": "area", "inside": "road"}))
    state.add(Entity("coast", "place", {"name": "Coast", "scale": "region"}))
    item = barrier_schema(state)["items"]
    # Inside the party's place, beside it, the regions, then inside those, such as a door in
    # the town the party walks into this turn; never where the party is.
    assert item["properties"]["bars"] == {"enum": ["shed", "town", "coast", "inn", NEW]}
    assert "bars" in item["required"]
    state = _kept(state, {**GUARD, "bars": "coast"})
    assert barrier_refusal(state, state, "coast") is not None
    assert barrier_refusal(state, state, "town") is None


def test_bad_reports_are_refused_with_a_reason() -> None:
    state = _kept(_state(), GUARD)
    rows = [
        {"what": "", "past": "x"},
        {"what": "a wall", "past": ""},
        {"what": "a wall", "past": "climb", "bars": "road"},
        {"what": "a wall", "past": "climb", "bars": "guard"},
        {"what": "a wall", "past": "climb", "who": "pc"},
        GUARD,
    ]
    deltas, bad = barrier_deltas({BARRIERS: rows}, state, ["pc"])
    assert deltas == []
    assert [reason for _, reason in bad] == [
        "what must be one line of at most 10 words",
        "past must be one line of at most 15 words",
        "bars must be a saved place the party is not in",
        "bars must be a saved place the party is not in",
        "who must be someone present who is not in the party",
        "already kept here",
    ]
    assert barrier_deltas({BARRIERS: "a wall"}, state, ["pc"])[1][0][1] == (
        "in_the_way must be a list"
    )
    assert barrier_deltas({}, state, ["pc"]) == ([], [])


def test_a_place_keeps_a_few_open_obstacles_at_most() -> None:
    rows = [{"what": f"wall {n}", "past": "climb"} for n in range(OPEN_MAX + 1)]
    deltas, bad = barrier_deltas({BARRIERS: rows}, _state(), ["pc"])
    assert len(deltas[0].value) == OPEN_MAX
    assert bad[0][1] == f"a place keeps at most {OPEN_MAX} open obstacles"


def test_only_a_passed_roll_opens_the_way_at_once() -> None:
    state = _kept(_state(), {**GUARD, "bars": "town"})
    eid = "the_toll_guard_at_the_gate"

    def after(how: str, rolled: bool | None) -> tuple[bool, str]:
        deltas, line = met_deltas({"obstacle": {"id": eid, "how": how}}, state, rolled)
        now = state
        for delta in deltas:
            now = apply_delta(now, delta)
        return barrier_refusal(state, now, "town") is None, line

    assert not after("met", None)[0]  # a claim: opened when the turn ends
    assert "on their next turn" in after("met", None)[1]
    assert after("roll", True)[0]
    assert "the way is open" in after("roll", True)[1]
    for how, rolled in (("roll", False), ("roll", None), ("no", True), ("walk", True)):
        opened, line = after(how, rolled)
        assert not opened and "does not get past" in line
    assert met_deltas({"obstacle": {"id": "moat", "how": "met"}}, state, None) == ([], "")
    assert met_deltas({}, state, True) == ([], "")


def test_a_met_condition_opens_the_way_unless_a_handover_was_refused() -> None:
    state = _kept(_state(), {**GUARD, "bars": "town"})
    said = {"obstacle": {"id": "the_toll_guard_at_the_gate", "how": "met"}}
    assert claimed_deltas(said, state, refused=True) == []
    assert claimed_deltas({"obstacle": {**said["obstacle"], "how": "roll"}}, state, False) == []
    (delta,) = claimed_deltas(said, state, refused=False)
    assert barrier_refusal(state, apply_delta(state, delta), "town") is None


def test_an_obstacle_someone_holds_opens_when_they_die() -> None:
    state = _kept(_state(), {**GUARD, "who": "guard"})
    assert gone_deltas(state) == []
    state.entities["guard"].attrs["dead"] = True
    (delta,) = gone_deltas(state)
    assert apply_delta(state, delta).entities["road"].attrs[BARRIERS][0]["status"] == "done"


def test_a_dead_holder_opens_an_obstacle_kept_on_a_place_around_the_party() -> None:
    state = _state()
    state.scene.location = "vale"
    state = _kept(state, {**GUARD, "who": "guard"})
    state.scene.location = "road"
    state.entities["guard"].attrs["dead"] = True
    (delta,) = gone_deltas(state)
    assert delta.target == "vale" and delta.value[0]["status"] == "done"


def test_an_obstacle_dealt_with_is_not_kept_again() -> None:
    state = _kept(_state(), GUARD)
    (delta,) = claimed_deltas(
        {"obstacle": {"id": "the_toll_guard_at_the_gate", "how": "met"}}, state, False
    )
    state = apply_delta(state, delta)
    assert barrier_deltas({BARRIERS: [GUARD]}, state, ["pc"])[1][0][1] == "already kept here"


def test_the_extractor_cannot_write_the_list() -> None:
    state = _state()
    delta = StateDelta("set", "road", BARRIERS, [])
    assert check_extracted(delta, state, ["pc"], "", [], "") is not None


def _turn(tmp_path: Path, state: GameState, intent: dict, report: dict) -> tuple:
    usage = Usage(0, 0, 0.0)
    providers = Providers(
        FakeProvider([Completion(json.dumps(intent), usage)]),
        FakeProvider([Completion("The guard lowers his spear across the gate.", usage)]),
        FakeProvider([Completion(json.dumps(report), usage)]),
    )
    with MemoryStore(tmp_path / f"{state.turn}.sqlite") as store:
        pipeline = TurnPipeline(SimpleD6(), providers, store, TurnPrompts.load(), "pc")
        result = pipeline.start("I walk on", state, 1)
    assert isinstance(result, TurnResult)
    return result, providers


def test_a_turn_keeps_the_obstacle_then_refuses_the_move_past_it(tmp_path: Path) -> None:
    free = {"kind": "freeform", "foes": [], "surprise": []}
    scene = {"came_along": [], "shown": []}
    first, _ = _turn(
        tmp_path,
        _state(),
        free,
        {"deltas": [], "scene": scene, BARRIERS: [{**GUARD, "bars": "town", "who": "guard"}]},
    )
    assert [row["id"] for _, row in open_barriers(first.state)] == ["the_toll_guard_at_the_gate"]

    move = {"deltas": [], "scene": {**scene, "location": "town"}}
    second, providers = _turn(tmp_path, first.state, free, move)
    assert second.state.scene.location == "road"
    assert any("in the way" in d.reason for d in second.dropped)
    assert "obstacle" in providers.intent.calls[0].json_schema["properties"]
    assert "In the way here" in providers.intent.calls[0].messages[-1]["content"]
    assert "Code keeps each way below shut" in providers.narrator.calls[0].messages[-1]["content"]
    assert "In the way here now" in providers.extractor.calls[0].messages[-1]["content"]

    paid = {**free, "obstacle": {"id": "the_toll_guard_at_the_gate", "how": "met"}}
    # The toll is met: the way opens when the turn ends, and the party goes on the turn after.
    third, providers = _turn(tmp_path, second.state, paid, move)
    assert third.state.scene.location == "road"
    assert "on their next turn" in providers.narrator.calls[0].messages[-1]["content"]
    assert open_barriers(third.state) == []
    fourth, _ = _turn(tmp_path, third.state, free, move)
    assert fourth.state.scene.location == "town"


def test_a_character_who_cannot_act_meets_no_condition(tmp_path: Path) -> None:
    class Stunned(SimpleD6):
        def cannot_act(self, action: object, state: object) -> str | None:
            return "Richard is out cold"

    state = _kept(_state(), {**GUARD, "bars": "town"})
    usage = Usage(0, 0, 0.0)
    intent = {"kind": "freeform", "foes": [], "surprise": []}
    intent["obstacle"] = {"id": "the_toll_guard_at_the_gate", "how": "met"}
    report = {"deltas": [], "scene": {"came_along": [], "shown": []}}
    providers = Providers(
        FakeProvider([Completion(json.dumps(intent), usage)]),
        FakeProvider([Completion("Richard lies still.", usage)]),
        FakeProvider([Completion(json.dumps(report), usage)]),
    )
    with MemoryStore(tmp_path / "t.sqlite") as store:
        pipeline = TurnPipeline(Stunned(), providers, store, TurnPrompts.load(), "pc")
        result = pipeline.start("I pay the toll", state, 1)
    assert isinstance(result, TurnResult)
    assert [row["id"] for _, row in open_barriers(result.state)] == ["the_toll_guard_at_the_gate"]


def test_an_action_that_rolled_no_dice_is_no_passed_roll(tmp_path: Path) -> None:
    state = _kept(_state(), {**GUARD, "bars": "town"})
    intent = {"kind": "rest", "actor": "pc", "params": {}, "foes": [], "surprise": []}
    intent["obstacle"] = {"id": "the_toll_guard_at_the_gate", "how": "roll"}
    move = {"deltas": [], "scene": {"came_along": [], "shown": [], "location": "town"}}
    result, _ = _turn(tmp_path, state, intent, move)
    assert result.event.rolls == []
    assert result.state.scene.location == "road"
    assert [row["id"] for _, row in open_barriers(result.state)] == ["the_toll_guard_at_the_gate"]
