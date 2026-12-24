"""What other ships carry and what lies in a captain's cabin (D-268, issue #980)."""

from __future__ import annotations

import copy
import json
from collections.abc import Mapping

import pytest
from test_d20_dr_prizes import _button, _press, _ship, _state, _waits
from test_d20_dr_seafight import SAMPLE, Script, _sail

from aigm.core import GameState, apply_delta
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.ruleset import Action, IntentError
from aigm.rulesets.d20_dr import D20DR, loot, with_rules_pack


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _in_sight(rs: D20DR, **theirs: object) -> dict:
    """The Raven, a trader, is in sight of the Gull, which hasn't touched her."""
    return _state(rs, {"boarded": None}, {"boarded": None, "broken": False, **theirs})


def _fill(rs: D20DR, state: dict, *rows: Mapping[str, object]) -> tuple[dict, list[str]]:
    deltas, refused = rs.fill_holds(state, rows)
    after = GameState.from_json(copy.deepcopy(state))
    for delta in deltas:
        assert rs.validate_delta(delta, after.to_json()), delta
        after = apply_delta(after, delta)
    return after.to_json(), refused


def test_dice_say_how_full_a_ship_is_by_her_kind(rs):
    sea, types = rs.pack.sea, rs.pack.ships
    trader = {"type": "cog"}
    for rolled, laden in ((1, 6), (31, 8)):  # 70 and 100 percent of 8 slots
        assert loot.lade(sea, types, trader, Script(rolled), "a") == {"laden": laden}
    patrol = {"type": "cog", "loot": "warship"}  # a meeting may say what its ships are
    empty = {"hold": {}, "cargo": 0, "laden": 0}
    assert loot.lade(sea, types, patrol, Script(1), "a") == empty
    for known in ({"laden": 2}, {"hold": {}}, {"cargo": 3}):
        assert loot.lade(sea, types, trader | known, Script(), "a") == {}
    assert loot.lade(sea, types, {"type": "sea_beast"}, Script(), "a") == {}


def test_the_gm_picks_listed_goods_for_a_ship_in_sight(rs):
    state = _in_sight(rs, laden=6)
    (hold,) = rs.ship_holds(state)
    assert (hold.ship, hold.captured, hold.waits, hold.exact) == ("raven", False, 6, True)
    assert "low in the water" in hold.rides and hold.tends == (
        "She trades along the coast. She carries only: Barley, Beeswax, Bog amber."
    )
    rows = ({"goods": "beeswax", "slots": 1}, {"goods": "Gold", "slots": 1})
    after, refused = _fill(rs, state, *rows, {"goods": "Barley", "slots": 2})
    # Code rolled that six slots are full: the cheapest goods take what the GM left open.
    assert _ship(rs, after, "raven")["hold"] == {"Beeswax": 1, "Barley": 5}
    assert refused == ["Gold is not one of the trade goods The Raven may carry"]
    (hold,) = rs.ship_holds(after)
    assert not hold.waits and hold.goods == "Barley 5, Beeswax 1"
    assert _waits(rs, _fill(rs, state)[0]) == ["raven"]  # an empty report can't empty her
    assert not rs.ship_holds({**state, "fight": {"foes": []}})


def test_a_ship_carries_only_her_kinds_goods_and_little_that_is_rare(rs):
    state = _in_sight(rs, laden=6)
    rows = ({"goods": "Bog amber", "slots": 5}, {"goods": "Dried herring", "slots": 1})
    after, refused = _fill(rs, state, *rows, {"goods": "Bog amber", "slots": 1})
    assert _ship(rs, after, "raven")["hold"] == {"Bog amber": 2, "Barley": 4}
    assert refused == [
        "Dried herring is not one of the trade goods The Raven may carry",
        "a ship carries at most 2 slots of Bog amber",
    ]
    assert rs.trade_goods()["Bog amber"].endswith("; at most 2 slots")


def test_several_ships_wait_for_their_goods_at_once(rs):
    state = _in_sight(rs, laden=2)
    state["entities"]["wren"] = copy.deepcopy(state["entities"]["raven"])
    assert _waits(rs, state) == ["raven", "wren"]
    rows = [{"ship": s, "goods": "Barley", "slots": 2} for s in ("wren", "gull")]
    after, refused = _fill(rs, state, *rows)
    assert _waits(rs, after) == ["raven"] and refused == ["ship is one of: raven, wren"]


@pytest.mark.parametrize("ship", ["gull", ["raven"], {"id": "raven"}, None])
def test_goods_named_for_another_ship_are_not_laid_in_the_one_that_waits(rs, ship):
    row = {"ship": ship, "goods": "Barley", "slots": 2}
    after, refused = _fill(rs, _in_sight(rs, laden=2), row)
    assert _waits(rs, after) == ["raven"] and refused == ["ship is one of: raven"]


def test_hits_on_her_hull_leave_her_cargo_alone(rs):
    goods = {"hold": {"Barley": 2, "Beeswax": 1}, "cargo": 3}
    fight = {"foes": ["raven"], "ships": {"raven": {}}, "round": 1}
    sail = _sail(rs, _in_sight(rs, **goods), fight, Script())
    sail.hurt("raven", 39, "The Gull's broadsides")
    assert sail.block("raven")["hp"] == 1 and sail.block("raven")["cargo"] == 3


def test_the_dearest_goods_go_first(rs):
    state = _state(rs, {"cargo": 5}, {"hold": {"Barley": 4, "Bog amber": 2}, "cargo": 6})
    button = next(b for b in rs.panel("ann", state).buttons if b.id == "prize:cargo")
    assert button.options == (
        ("all", "Take the most valuable"),
        ("Bog amber", "Bog amber"),
        ("Barley", "Barley"),
    )
    assert button.roll == "Room for 3 of 6 slots"
    assert button.option_rolls == (
        "3 slots · 840 silver",
        "2 slots · 800 silver",
        "3 of 4 slots · 120 silver",
    )
    listed = (
        ("Bog amber", "2 slots · 800 silver"),
        ("Barley", "1 slot · 40 silver"),
        ("Total", "3 slots · 840 silver"),
    )
    assert button.option_lists == (listed, (), ())  # shown before anything moves
    slip = rs.resolve(rs.press("ann", "prize:cargo", "all", state), state, Dice(1)).details["slip"]
    assert slip == [["Taken", "3 slots · worth 840 silver"]]
    after = _press(rs, state, "prize:cargo", "all")
    assert _ship(rs, after, "gull")["hold"] == {"cargo": 5, "Bog amber": 2, "Barley": 1}


def _search(rs: D20DR, state: dict, *rolls: int) -> tuple[dict, list[str]]:
    result = rs.resolve(Action("prize", "ann", {"way": "cabin"}), state, Script(*rolls))
    after = GameState.from_json(copy.deepcopy(state))
    for delta in result.deltas:
        assert rs.validate_delta(delta, after.to_json()), delta
        after = apply_delta(after, delta)
    assert result.details["papers"] is True
    return after.to_json(), result.details["notes"]


def test_a_cabin_holds_silver_a_document_and_rarely_a_relic(rs):
    state = _state(rs)
    button = _button(rs, state, "prize:cabin")
    assert (button.label, button.enabled) == ("Search cabin", True)
    confirm = _button(rs, state, "prize:scuttle").confirm
    assert confirm.endswith("Her cabin is not searched yet.")
    after, notes = _search(rs, state, 3, 4, 2, 11)  # 2d6 times 5, a manifest, no relic
    assert notes[0] == "In the cabin of The Raven: 35 silver and a manifest."
    ann = after["entities"]["ann"]
    assert ann["items"]["manifest from The Raven"] == 1 and len(notes) == 2
    had = state["entities"]["ann"].get("coins", {}).get("silver", 0)
    assert ann["coins"]["silver"] == had + 35
    assert after["entities"]["bo"]["cabins"] == ann["cabins"] == {"since": 1, "relics": []}
    assert "prize:cabin" not in [b.id for b in rs.panel("ann", after).buttons]
    with pytest.raises(IntentError, match="has been searched"):
        rs.resolve(Action("prize", "ann", {"way": "cabin"}), after, Dice(1))


def test_each_cabin_without_a_relic_makes_the_next_chance_better(rs):
    state = _state(rs)
    state["entities"]["bo"]["cabins"] = {
        "since": 4,
        "relics": [],
    }  # 1% and four times half a percent
    assert len(_search(rs, state, 1, 1, 1, 31)[1]) == 2
    after, notes = _search(rs, state, 1, 1, 1, 30, 1)
    relic = next(iter(rs.pack.magic.relics))
    assert notes[1] == f"Among it lies a relic: {relic}."
    assert after["entities"]["ann"]["items"][relic] == 1
    assert after["entities"]["bo"]["cabins"] == {"since": 0, "relics": [relic]}
    after["entities"]["ann"]["items"].pop(relic)  # used up
    after["entities"]["raven"]["ship"].pop("looted")
    _, notes = _search(rs, after, 1, 1, 1, 1, 1)
    assert relic not in notes[1]  # no cabin gives the same one twice


def test_a_boat_without_a_cabin_offers_none(rs):
    state = _state(rs, theirs={"type": "skiff", "crew": 2, "hp": 12, "armor": 0})
    assert "prize:cabin" not in [b.id for b in rs.panel("ann", state).buttons]
    with pytest.raises(IntentError, match="no cabin"):
        rs.resolve(Action("prize", "ann", {"way": "cabin"}), state, Dice(1))


def test_the_narrator_hears_of_the_hold_and_the_papers_when_it_should(rs):
    usage = Usage(0, 0, 0.0)
    found = [{"ship": "raven", "goods": "Barley", "slots": 6}]
    report = json.dumps({"deltas": [], "scene": {}, "happened": "", "cargo_found": found})
    story = FakeProvider([Completion("A sail.", usage)] * 3)
    notes = FakeProvider([Completion(report, usage)] * 3)
    cabin = Completion('{"kind": "prize", "params": {"way": "cabin"}}', usage)
    intent = FakeProvider([Completion('{"kind": "freeform"}', usage)] * 2 + [cabin])
    with MemoryStore(":memory:") as memory:
        providers = Providers(intent, story, notes)
        pipeline = TurnPipeline(rs, providers, memory, TurnPrompts.load(), "ann")
        state = GameState.from_json(_in_sight(rs, laden=6))
        first = pipeline.run("I look at her.", state, 1)
        second = pipeline.run("I use my spyglass.", first.state, 2)
        taken = second.state.to_json()
        taken["entities"]["raven"]["ship"].update(boarded="gull", broken=True)
        taken["entities"]["gull"]["ship"]["boarded"] = "raven"
        pipeline.run("I search the cabin.", GameState.from_json(taken), 3)
    told = [c.messages[-1]["content"] for c in story.calls]
    asked = [c.messages[-1]["content"] for c in notes.calls]
    assert "raven: The Raven (Cog), exactly 6 cargo slots filled" in asked[0]
    assert "Bog amber: rare" in asked[0] and "Ships' holds" not in asked[1]
    assert "lies low in the water" in told[0] and "Barley" not in told[0]
    assert "Her cargo: Barley 6. The player does not know" in told[1]
    assert "lies: Barley 6" in told[2] and "searched a captain's cabin" in told[2]
    assert "searched a captain's cabin" not in told[1]


def test_the_pack_is_checked(rs):
    good = {"goods": {"Rope": {"price": 5}}, "loot": {"a": {"full": [0, 10], "relic": 0.5}}}
    good["loot"]["a"]["goods"] = ["Rope"]
    assert loot.read(good)["loot"]["a"].relic == 5
    for bad, why in (
        ({"goods": {"Rope": {"price": 0}}}, "price"),
        ({"goods": {"slaves": {"price": 5}}}, "never cargo"),
        ({"goods": {"Rope": {"price": 5, "most": -1}}}, "most"),
        ({"loot": {"a": {"full": [50, 10]}}}, "in percent"),
        ({"loot": {"a": {"full": [0, 10], "goods": ["Rope"]}}}, "names from"),
        ({**good, "goods": {"Rope": {"price": 5, "most": 1}}}, "without a most"),
        (  # the same when the ship may carry anything on the list
            {"goods": {"Rope": {"price": 5, "most": 1}}, "loot": {"a": {"full": [0, 10]}}},
            "without a most",
        ),
        ({"loot": {"a": {"full": [0, 10], "relic": 0.25}}}, "one decimal"),
    ):
        with pytest.raises(ValueError, match=why):
            loot.read(bad)


def test_her_stores_go_to_the_partys_ship_and_her_timber_mends_it(rs):
    state = _state(rs, {"food": 2, "hp": 15})
    after, notes = _search(rs, state, 1, 1, 1, 1000, 3, 4, 5, 4, 4)
    gull = _ship(rs, after, "gull")
    assert [gull[store] for store in ("food", "water", "rum")] == [5, 4, 5]
    assert gull["hp"] == 20  # half of 40 is the most that can be mended at sea
    assert notes[1] == "From the stores of The Raven: 3 days of food, 4 of water, 5 of rum."
    assert notes[2] == "Her timber mends 5 hull of The Gull (now 20 of 40; at sea at most half)."


def test_dice_say_who_of_a_captured_crew_would_sign_on(rs):
    state = _state(rs, theirs={"crew": 3})
    result = rs.resolve(Action("prize", "ann", {"way": "crew"}), state, Script(4))
    assert result.details["captured"] is True
    assert result.details["notes"] == [
        "Captured: 3 of the crew of The Raven. The Gull holds 3 prisoners (at most 20).",
        "3 of the prisoners would sign on if the party asks them.",
    ]
