"""What the player and the captains build together (D-364, issue #1190)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aigm import registry
from aigm.coins import worth
from aigm.core import Entity, GameState, Scene, apply_delta
from aigm.dice import BACKGROUND, Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts, replay
from aigm.pipeline.captains import CAPTAIN, CAPTAINS, new_captain
from aigm.pipeline.errands import ERRAND
from aigm.pipeline.extraction import check_extracted
from aigm.pipeline.items import item_deltas
from aigm.pipeline.works import (
    PLAYER,
    WORKS,
    open_works,
    paid,
    work_deltas,
    work_lines,
    work_schema,
    works_lines,
    works_problem,
    works_upkeep,
)
from aigm.ruleset import StateDelta

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "d20_dr-sample"
RS = registry.load("d20_dr", SAMPLE)
D20 = registry.load("d20", SAMPLE.parent / "sample")
LINES = work_lines()
UNITS = RS.coin_units()
SILVER = UNITS["silver"]
USAGE = Usage(0, 0, 0.0)
QUAY = {
    "id": "quay",
    "name": "a new quay",
    "price": 1000,
    "suits": ["rich"],
    "done": "A town with a stone quay.",
    "news": "ships tie up at a new quay",
}


def _state(purse: int = 2000, score: int | None = None, work: dict | None = None, **more):
    record, why = new_captain(
        {"temper": "careful", "ambition": "rich", "vision": "a market", "silver": 1000, **more}
    )
    assert why is None
    state = GameState(scene=Scene("town", ["pc", "ann"]))
    town = {"name": "Town", "scale": "location", "description": "Mud.", WORKS: [{**QUAY}]}
    state.add(Entity("town", "place", town))
    town[WORKS][0].update(work or {})
    state.add(Entity("pc", "character", {"name": "Wren", "coins": {"silver": purse}}))
    ann = {"name": "Ann", "home": "town", CAPTAIN: record}
    if score is not None:
        ann["relationship"] = {"score": score}
    state.add(Entity("ann", "character", ann))
    state.party = ["pc"]
    state.campaign = {CAPTAINS: {"lived": 5, "news": []}}
    return state


def _do(state: GameState, **row: object) -> tuple[GameState, str]:
    data = {"work": {"id": "quay", **row}}
    deltas, text = work_deltas(data, state, "pc", ["pc"], UNITS, 150, LINES)
    for delta in deltas:
        state = apply_delta(state, delta)
    return state, text


def _purse(state: GameState) -> int:
    return worth(state.entities["pc"].attrs.get("coins", {}), UNITS) // SILVER


def _work(state: GameState) -> dict:
    return state.entities["town"].attrs[WORKS][0]


def test_silver_paid_in_leaves_the_purse_and_is_counted() -> None:
    state, text = _do(_state(), give=300)
    assert _purse(state) == 1700 and _work(state)["gave"] == {PLAYER: 300}
    assert "300 silver" in text and "300 of 1000" in works_lines(state)


def test_nobody_pays_silver_they_do_not_have() -> None:
    state, text = _do(_state(purse=50), give=300)
    assert _purse(state) == 50 and "gave" not in _work(state)
    assert "does not have" in text


def test_the_player_may_pay_nothing_and_ask() -> None:
    state, _ = _do(_state(), ask="ann")
    assert _work(state)["gave"] == {"ann": 200} and _purse(state) == 2000
    assert state.entities["ann"].attrs[CAPTAIN]["silver"] == 800
    again, text = _do(state, ask="ann")
    assert "not long ago" in text and again.to_json() == state.to_json()


def test_the_player_may_pay_for_all_of_it_at_once() -> None:
    state, _ = _do(_state(), give=1000)
    assert _work(state)["gave"] == {PLAYER: 1000} and _purse(state) == 1000
    assert _work(state)["status"] == "done"


@pytest.mark.parametrize(
    ("made", "says"),
    [
        ({"score": -50}, "don't trust"),
        ({"silver": 100}, "no silver to spare"),
        ({"ambition": "fame"}, "to be remembered"),
        ({"temper": "greedy"}, "once the player has paid as much"),
        ({"feels": {"bob": -60}}, "can't stand Bob"),
    ],
)
def test_a_refusal_has_a_reason_and_takes_nothing(made: dict, says: str) -> None:
    more = {k: v for k, v in made.items() if k != "score"}
    gave = {PLAYER: 100, "bob": 100}
    state = _state(score=made.get("score"), work={"gave": gave}, **more)
    state.add(Entity("bob", "character", {"name": "Bob"}))
    after, text = _do(state, ask="ann")
    assert says in text and after.to_json() == state.to_json()


def test_a_friend_pays_for_what_does_not_suit_them() -> None:
    state, _ = _do(_state(score=50, work={"gave": {PLAYER: 100}}, ambition="fame"), ask="ann")
    assert _work(state)["gave"]["ann"] == 200


def test_paid_for_it_changes_the_place_once_and_is_news() -> None:
    state, text = _do(_state(work={"gave": {"ann": 800}}), give=900, ask="ann")
    assert _purse(state) == 1800 and paid(_work(state)) == 1000
    assert state.entities["town"].attrs["description"] == QUAY["done"] and QUAY["done"] in text
    assert [n["text"] for n in state.campaign[CAPTAINS]["news"]] == [QUAY["news"]]
    assert not open_works(state) and not work_schema(state)
    assert _do(state, give=10)[0].to_json() == state.to_json()


def test_captains_it_suits_pay_by_themselves_once_it_has_begun() -> None:
    state = _state(purse=1)
    state.scene.present = ["pc"]
    assert works_upkeep(state, 12, ["pc"], Dice(1)) == []
    state.entities["town"].attrs[WORKS][0]["gave"] = {"ann": 100}
    dice = Dice(1)
    deltas = works_upkeep(state, 60, ["pc"], dice)
    assert deltas == works_upkeep(state, 60, ["pc"], Dice(1))
    assert all(r.label.startswith(BACKGROUND) for r in dice.log)
    assert works_upkeep(state, 60, ["pc", "ann"], Dice(1)) == []
    held = apply_delta(state, StateDelta("set", "ann", ERRAND, {"held": True}))
    assert works_upkeep(held, 60, ["pc"], Dice(1)) == []
    after = state
    for delta in deltas:
        after = apply_delta(after, delta)
    gone = 1000 - after.entities["ann"].attrs[CAPTAIN]["silver"]
    assert _work(after)["gave"]["ann"] == 100 + gone > 100


def test_a_model_can_not_touch_the_works() -> None:

    assert check_extracted(StateDelta("set", "town", WORKS, []), _state(), ["pc"])


def test_a_pack_s_works_are_checked() -> None:
    assert works_problem([QUAY]) is None
    for bad in ({"price": 0}, {"suits": ["x"]}, {"done": ""}, {"gave": {}}, {"id": 3}):
        assert works_problem([{**QUAY, **bad}])
    assert works_problem([QUAY, QUAY]) and works_problem([]) and works_problem("no")


@pytest.mark.parametrize(
    ("ruleset", "coins", "coin", "give"),
    [
        (RS, {"silver": 2000}, "silver", 100),
        (D20, {"crown": 20}, "penny", 100),
        (D20, {"crown": 20}, "penny", 101),  # crowns are broken, and small change comes back
    ],
)
def test_a_turn_pays_once_and_replays(ruleset, coins: dict, coin: str, give: int) -> None:
    units = ruleset.coin_units()
    state = _state()
    state.entities["pc"].attrs["coins"] = coins
    state.clock = 5 * 30 * ruleset.clock_units()[-1].size
    before = GameState.from_json(json.loads(json.dumps(state.to_json())))
    intent = {"kind": "freeform", "work": {"id": "quay", "give": give, "ask": "ann"}}
    # The extractor sees the same silver change hands; it isn't taken twice. What Ann gives
    # is a gift of its own, not the change.
    rows = [
        {"id": "pc", "item": coin, "change": "given", "count": give, "to": "ann"},
        {"id": "pc", "item": coin, "change": "gained", "count": 9, "from": "ann"},
    ]
    narrator = FakeProvider([Completion("Silver on the table.", USAGE)])
    with MemoryStore(":memory:") as memory:
        providers = Providers(
            FakeProvider([Completion(json.dumps(intent), USAGE)]),
            narrator,
            FakeProvider([Completion(json.dumps({"deltas": [], "items": rows}), USAGE)]),
        )
        pipeline = TurnPipeline(ruleset, providers, memory, TurnPrompts.load(), "pc")
        result = pipeline.run("I pay 100 silver for the quay and ask Ann to help.", state, 1)
    assert worth(result.state.entities["pc"].attrs["coins"], units) == 2000 - give + 9
    assert _work(result.state)["gave"] == {PLAYER: give, "ann": 200}
    assert "Ann agrees to pay" in str(narrator.calls)
    with MemoryStore(":memory:") as scratch:
        again = replay(
            result.event, before, ruleset=ruleset, memory=scratch, prompts=TurnPrompts.load(),
            player_id="pc",
        )  # fmt: skip
    assert again.state.to_json() == result.state.to_json()


@pytest.mark.parametrize(
    ("rows", "left"),
    [
        ([("penny", 100)], 1900),
        ([("crown", 1)], 1900),
        ([("penny", 100), ("crown", 1)], 1800),  # the second is a gift of its own
        ([("crown", 2)], 1800),
        ([("penny", 60), ("mark", 5)], 1890),
    ],
)
def test_silver_paid_in_counts_once_whatever_coins_it_is_told_in(rows: list, left: int) -> None:
    units = D20.coin_units()
    state = _state()
    state.entities["pc"].attrs["coins"] = {"crown": 19}
    told = [{"id": "pc", "item": c, "change": "given", "count": n, "to": "ann"} for c, n in rows]
    deltas, _ = item_deltas({"items": told}, state, ["pc"], units, paid_in={"pc": 100})
    for delta in deltas:
        state = apply_delta(state, delta)
    assert worth(state.entities["pc"].attrs["coins"], units) == left
