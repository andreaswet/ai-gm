"""Weeks ashore, up to a season, that pass at once (D-364)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import Entity, GameState, Scene, apply_delta
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts, replay
from aigm.ruleset import Action, IntentError
from aigm.rulesets.d20_dr import yard
from aigm.rulesets.d20_dr.sheet import DAY
from aigm.rulesets.d20_dr.world.captains import CAPTAIN, CAPTAINS, new_captain

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "d20_dr-sample"
RS = registry.load("d20_dr", SAMPLE)
USAGE = Usage(0, 0, 0.0)


def _state(silver: int = 100, ship: dict | None = None, **ann: object) -> GameState:
    state = GameState(scene=Scene("inn", ["ann"]))
    state.add(Entity("sea", "place", {"name": "The sea", "scale": "region"}))
    state.add(Entity("rot", "place", {"name": "Port Rot", "scale": "location", "inside": "sea"}))
    state.add(Entity("inn", "place", {"name": "The Inn", "scale": "area", "inside": "rot"}))
    sheet = {**RS.new_character({"name": "Ann"}), "hp": 3, "max_hp": 9, "luck": 1}
    state.add(Entity("ann", "character", {**sheet, "coins": {"silver": silver}, **ann}))
    if ship is not None:
        gull = {"name": "The Gull", "scale": "area", "inside": "rot"}
        state.add(Entity("gull", "place", {**gull, "ship": {"type": "cog", **ship}}))
        state.entities["ann"].attrs["own_ship"] = "gull"
    state.party, state.clock = ["ann"], 20 * DAY
    return state


def _stay(state: GameState, weeks: object = 13):
    return RS.resolve(Action("stay", "ann", {"weeks": weeks}), state.to_json(), Dice(1))


def _after(state: GameState, result) -> GameState:
    assert result.success, result.summary
    for delta in result.deltas:
        state = apply_delta(state, delta)
    return state


def test_a_season_passes_and_is_paid_for() -> None:
    state = _state(unfed_days=2)
    after = _after(state, _stay(state))
    ann = after.entities["ann"].attrs
    assert after.clock == (20 + 91) * DAY
    assert (ann["hp"], ann["unfed_days"], ann["coins"]["silver"]) == (9, 0, 9)


def test_a_party_pays_together_and_the_dead_eat_nothing() -> None:
    state = _state(silver=10)
    bo = {**state.entities["ann"].attrs, "coins": {"silver": 5}}
    state.add(Entity("bo", "character", bo))
    state.add(Entity("cy", "character", {**bo, "dead": True, "hp": 0}))
    state.party = ["ann", "bo", "cy"]
    after = _after(state, _stay(state, 1))
    left = [after.entities[pc].attrs["coins"]["silver"] for pc in ("ann", "bo", "cy")]
    assert left == [0, 1, 5] and after.entities["cy"].attrs["hp"] == 0


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"silver": 30}, "You have 30, enough for 4 weeks"),
        ({"silver": 6}, "not enough for one week"),
        ({"bleeding": {"dies_at": 40 * DAY, "dr": 12, "last_dr": 14}}, "bleeding out"),
        ({"conditions": ["sick"]}, "is sick"),
        ({"captive": {"by": "x", "at": "rot"}}, "prisoner"),
        ({"ship": {"voyage": {"miles": 3}}}, "moored in port"),
    ],
)
def test_what_keeps_the_party_from_staying(change: dict, why: str) -> None:
    done = _stay(_state(**change))
    assert not done.success and why in done.summary and not done.deltas
    assert done.details["slip"] == [["Not possible now", done.summary]]


def test_nobody_stays_at_sea_or_in_a_fight() -> None:
    state = _state()
    state.scene.location = "sea"
    assert "no town or camp" in _stay(state).summary
    state = _state(ship={})
    state.entities["gull"].attrs["inside"] = "sea"
    state.scene.location = "gull"
    assert "moored in port" in _stay(state).summary
    fight = {**_state().to_json(), "fight": {"round": 1}}
    assert not RS.resolve(Action("stay", "ann", {"weeks": 1}), fight, Dice(1)).success


@pytest.mark.parametrize("weeks", [0, 14, "2", None, True])
def test_the_weeks_have_bounds(weeks: object) -> None:
    with pytest.raises(IntentError):
        _stay(_state(), weeks)


def test_the_crew_waits_ashore_without_losing_heart_but_the_hull_fouls() -> None:
    state = _state(ship={"prize_at": 6 * DAY, "shared_at": 6 * DAY, "careened": -10 * DAY})
    spirits, repair = RS.pack.sea.spirits, RS.pack.sea.repair
    before = yard.spirits_now(spirits, state.entities["gull"].attrs["ship"], state.clock)
    after = _after(state, _stay(state))
    ship = after.entities["gull"].attrs["ship"]
    assert yard.spirits_now(spirits, ship, after.clock) == before
    assert ship["careened"] == -10 * DAY and yard.fouled(repair, ship, after.clock) < 0


@pytest.mark.parametrize("feature", ["gills", "drowned voice", "thirst"])
def test_those_with_needs_of_their_own_see_to_them(feature: str) -> None:
    state = _state(features=[feature], toughness=0, _dawn=19, _soaked=19, _gift="x")
    after = _after(state, _stay(state))
    hp = after.entities["ann"].attrs["hp"]
    done = RS.upkeep(after.to_json(), Dice(1))
    for delta in done.deltas if done else ():
        after = apply_delta(after, delta)
    ann = after.entities["ann"].attrs
    assert not ann.get("dead") and ann["hp"] == hp
    assert (hp == 3) is (feature == "thirst")  # rest does not mend them


def test_a_whole_turn_lives_the_days_and_replays(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("aigm.rulesets.d20_dr.world.captains.MANY", 1)  # nobody new is wanted
    state = _state()
    record, _ = new_captain({"temper": "bold", "ambition": "rich", "vision": "a market"})
    bo = {"name": "Bo", "home": "rot", "hp": 5, "max_hp": 5, CAPTAIN: record}
    state.add(Entity("bo", "character", bo))
    state.campaign = {CAPTAINS: {"day": 20, "news": []}}
    before = GameState.from_json(json.loads(json.dumps(state.to_json())))
    intent = {"kind": "stay", "actor": "ann", "params": {"weeks": 13}}
    narrator = FakeProvider([Completion("The winter goes by.", USAGE)])
    with MemoryStore(":memory:") as memory:
        providers = Providers(
            FakeProvider([Completion(json.dumps(intent), USAGE)]),
            narrator,
            FakeProvider([Completion('{"deltas":[]}', USAGE)]),
            prep=FakeProvider([Completion(t, USAGE) for t in ("{}", '{"developments":[]}')]),
        )
        pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "ann")
        result = pipeline.run("We stay here for the winter.", state, 1)
    assert result.state.clock >= 111 * DAY
    assert result.state.campaign[CAPTAINS]["day"] >= 111
    assert "About 91 days went by" in str(narrator.calls)
    with MemoryStore(":memory:") as scratch:
        again = replay(
            result.event, before, ruleset=RS, memory=scratch, prompts=TurnPrompts.load(),
            player_id="ann",
        )  # fmt: skip
    assert again.state.to_json() == result.state.to_json()
