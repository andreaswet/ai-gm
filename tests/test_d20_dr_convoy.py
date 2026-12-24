"""A captured ship brought to port with some of the party's crew, and sold (D-293, #1018)."""

from __future__ import annotations

import copy

import pytest
from test_d20_dr_prizes import _button, _press, _ship, _state
from test_d20_dr_seafight import SAMPLE

from aigm.core import GameState, apply_delta
from aigm.dice import Dice
from aigm.ruleset import Action, IntentError
from aigm.rulesets.d20_dr import D20DR, captives, convoy, seafight, with_rules_pack
from aigm.rulesets.d20_dr.sheet import Changes


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


CARGO = {"hold": {"Barley": 2}, "cargo": 2}
SEARCHED = {"looted": ["cabin"]}


def _brought(rs: D20DR, mine: dict | None = None, theirs: dict | None = None) -> dict:
    """The Raven sails along with three of the Gull's twenty."""
    theirs = {"hp": 21, "crew": 9, **SEARCHED, **CARGO, **(theirs or {})}
    return _press(rs, _state(rs, mine, theirs), "prize:cast_off", "bring")


def _in_port(rs: D20DR, state: dict) -> dict:
    state = copy.deepcopy(state)
    state["entities"]["isle"] = {
        "kind": "place",
        "name": "Port Rot",
        "scale": "location",
        "inside": "sea",
    }
    state["entities"]["gull"]["inside"] = "isle"
    state["entities"]["gull"].pop("at", None)
    for pc in ("ann", "bo"):
        state["entities"][pc]["coins"] = {"silver": 100}
    return state


def test_casting_off_asks_whether_to_bring_her_in(rs):
    state = _state(rs, None, {"hp": 21, **SEARCHED, **CARGO})
    ask = _button(rs, state, "prize:cast_off")
    assert ask.confirm == (
        "She is damaged and sells for 280 silver in port, cargo included. "
        "Bringing her in takes 3 of your 20 crew."
    )
    assert ask.options == (
        ("bring", "Yes, and bring her in"),
        ("adrift", "Yes, and leave her adrift"),
    )
    assert "prize:bring" not in {b.id for b in rs.panel("ann", state).buttons}


@pytest.mark.parametrize(
    ("crew", "why"),
    [(2, "Needs 3 crew, you have 2"), (3, "Takes all 3 of your crew; one must stay")],
)
def test_too_few_hands_can_only_leave_her(rs, crew, why):
    state = _state(rs, {"crew": crew})
    assert not _button(rs, state, "prize:cast_off").options
    assert _button(rs, state, "prize:bring").reason == why
    assert "bring" not in dict(_button(rs, state, "prize:command").options)
    for params in ({"way": "bring"}, {"way": "command", "old": "bring"}):
        with pytest.raises(IntentError, match=why):
            rs.resolve(Action("prize", "ann", params), state, Dice(1))


def test_a_derelict_is_not_brought_in(rs):
    state = _state(rs, None, {"hp": 0})
    assert not _button(rs, state, "prize:cast_off").options
    with pytest.raises(IntentError, match="derelict"):
        rs.resolve(Action("prize", "ann", {"way": "bring"}), state, Dice(1))


def test_some_of_the_crew_sail_her_along(rs):
    after = _brought(rs)
    gull, raven = _ship(rs, after, "gull"), _ship(rs, after, "raven")
    assert (gull["crew"], raven["crew"], gull["brings"]) == (17, 3, "raven")
    assert gull["boarded"] is None and raven["boarded"] is None and raven["broken"] is False
    assert (
        "in_sight_of" not in after["entities"]["raven"] and "at" not in after["entities"]["raven"]
    )
    assert after["scene"]["location"] == "gull" and rs.panel("ann", after) is None
    assert ("Prize", "The Raven · damaged · 280 silver") in rs.helm(after).facts


def test_both_sail_at_the_pace_of_the_slower(rs):
    # In the sample pack a ship is a hex slower to the east, and each feels that itself.
    slow = _brought(rs, {"speed": 5}, {"speed": 3})
    slow["entities"]["isle"] = {"kind": "place", "name": "Far Isle", "scale": "location"}
    for heading, ours, theirs, hexes in (
        ("south", 5, 3, 3),
        ("east", 5, 3, 2),
        ("east", 3, 5, 2),
        ("east", 5, 1, 1),
    ):
        for ship, speed in (("gull", ours), ("raven", theirs)):
            slow["entities"][ship]["ship"]["speed"] = speed
        sail = Action("sail", "ann", {"to": "Far Isle", "hexes": 9, "heading": heading})
        day = rs.resolve(sail, slow, Dice(3))
        assert any(f"sails {hexes} hex(es)" in note for note in day.details["notes"])


def test_bringing_another_leaves_the_first_adrift(rs):
    state = _brought(rs)
    state["entities"]["crow"] = {
        **{"kind": "place", "name": "The Crow", "scale": "area"},
        "ship": {"type": "cog", "hp": 30, "boarded": "gull", "broken": True, **SEARCHED},
    }
    state["entities"]["gull"]["ship"]["boarded"] = "crow"
    ask = _button(rs, state, "prize:cast_off")
    assert ask.confirm.endswith("takes 3 of your 20 crew and leaves The Raven adrift.")
    after = _press(rs, state, "prize:cast_off", "bring")
    assert _ship(rs, after, "gull")["brings"] == "crow"
    crews = [_ship(rs, after, ship)["crew"] for ship in ("gull", "crow", "raven")]
    assert crews == [17, 3, 0]
    assert after["entities"]["raven"]["at"] == after["entities"]["gull"]["at"]


def test_taking_command_can_bring_the_old_ship_along(rs):
    state = _state(rs, {"crew": 15, "hp": 12, "spirits": 0}, {"hp": 21, "crew": 9, **SEARCHED})
    ask = _button(rs, state, "prize:command")
    assert ask.options[0] == ("bring", "Yes, and bring The Gull in")
    assert "Bringing The Gull in takes 3 of your 15 crew." in ask.confirm
    after = _press(rs, state, "prize:command", "bring")
    raven, gull = _ship(rs, after, "raven"), _ship(rs, after, "gull")
    assert (raven["crew"], gull["crew"], raven["brings"]) == (12, 3, "gull")
    assert not gull.get("brings") and after["entities"]["ann"]["own_ship"] == "raven"
    sold = _press(rs, _in_port_as(rs, after, "raven"), "port:sell", "@prize")
    assert sold["entities"]["ann"]["coins"]["silver"] == 100 + 100


def _to_a_skiff(rs: D20DR) -> dict:
    """The party takes a skiff, which holds 4, and brings its old ship with the other 16."""
    state = _state(rs, None, {"type": "skiff", "hp": 9, "crew": 2, **SEARCHED})
    ask = _button(rs, state, "prize:command").confirm
    assert "She has room for only 4 of your 20 crew." in ask
    assert (
        "Bringing The Gull in takes 16 of your 20 crew. 16 of them leave when The Gull is sold."
    ) in ask
    return _press(rs, state, "prize:command", "bring")


def test_crew_without_room_leave_when_the_old_ship_is_sold_and_the_player_is_told(rs):
    after = _to_a_skiff(rs)
    assert (_ship(rs, after, "raven")["crew"], _ship(rs, after, "gull")["crew"]) == (4, 16)
    port = _in_port_as(rs, after, "raven")
    assert ("Your crew", "16 leave, no room") in _button(rs, port, "port:sell").option_lists[0]
    done = rs.resolve(Action("sell_prize", "ann"), port, Dice(1))
    assert ["Crew", "0 back aboard, 16 left"] in done.details["slip"]
    assert any("16 of the crew find no room" in note for note in done.details["notes"])


def test_hands_without_room_cannot_sail_the_next_prize(rs):
    state = _to_a_skiff(rs)
    ships = state["entities"]
    ships["third"] = copy.deepcopy(ships["gull"])
    ships["third"]["name"] = "The Third"
    third = {"type": "cog", "hp": 21, "crew": 0, "crew_min": 9, "crew_max": 20}
    ships["third"]["ship"].update(**third, broken=True, boarded="raven")
    ships["raven"]["ship"]["boarded"] = "third"
    ask = _button(rs, state, "prize:cast_off")
    assert not ask.options
    with pytest.raises(IntentError, match="Needs 5 crew, you have 4"):
        rs.resolve(Action("prize", "ann", {"way": "bring"}), state, Dice(1))
    ships["third"]["ship"].update(type="skiff", hp=12, crew_min=1)
    ask = _button(rs, state, "prize:cast_off").confirm
    assert (
        "Bringing her in takes 1 of your 4 crew and leaves The Gull adrift. "
        "16 more on it have no room with you and leave."
    ) in ask
    after = _press(rs, state, "prize:cast_off", "bring")
    assert (_ship(rs, after, "raven")["crew"], _ship(rs, after, "third")["crew"]) == (3, 1)


def _in_port_as(rs: D20DR, state: dict, ship: str) -> dict:
    out = _in_port(rs, state)
    out["entities"][ship]["inside"] = "isle"
    out["entities"][ship].pop("at", None)
    return out


def test_she_is_sold_in_port_with_what_is_aboard(rs):
    state = _in_port(rs, _brought(rs))
    sell = _button(rs, state, "port:sell")
    assert (sell.label, sell.roll) == ("Sell prize", "280 silver")
    assert sell.option_lists == (
        (
            ("Hull", "Damaged"),
            ("Her cargo", "2 slots"),
            ("Price", "280 silver"),
        ),
    )
    done = rs.resolve(rs.press("ann", "port:sell", "@prize", state), state, Dice(1))
    assert done.details["pays_most"] == 0  # the story pays nothing on top
    assert done.details["slip"] == [["Sold", "The Raven · 280 silver"], ["Crew", "3 back aboard"]]
    after = _press(rs, state, "port:sell", "@prize")
    gull = _ship(rs, after, "gull")
    assert after["entities"]["ann"]["coins"]["silver"] == 380 and gull["unshared"] == 280
    assert gull["crew"] == 20 and gull["brings"] is None
    assert after["entities"]["raven"]["inside"] == "isle"
    assert not _ship(rs, after, "raven")["cargo"]
    with pytest.raises(IntentError, match="brings no prize"):
        rs.resolve(Action("sell_prize", "ann", {}), after, Dice(1))


def test_cargo_and_prize_share_one_button(rs):
    state = _in_port(rs, _brought(rs, CARGO))
    sell = _button(rs, state, "port:sell")
    assert (sell.label, sell.roll) == ("Sell", "Cargo and prize · 360 silver")
    assert [label for _, label in sell.options] == ["Barley", "The Raven"]
    after = _press(rs, state, "port:sell", "Barley")
    assert _ship(rs, after, "gull")["brings"] == "raven"  # the prize is still to sell


def test_a_nation_doesnt_buy_its_own_ship(rs):
    state = _in_port(rs, _brought(rs, CARGO))
    crown = {"kind": "faction", "name": "The Crown", "adjective": "Crown", "ports": ["isle"]}
    state["entities"]["crown"] = crown
    state["entities"]["raven"]["nation_flag"] = "crown"
    buttons = {b.id: b for b in rs.panel("ann", state).buttons}
    assert buttons["port:sell"].label == "Sell cargo"
    assert buttons["port:prize"].reason == "The Crown won't buy its own ship"
    result = rs.resolve(Action("sell_prize", "ann", {}), state, Dice(1))
    assert not result.success and "own ship" in result.summary


def test_a_prize_is_sold_in_port_alone(rs):
    with pytest.raises(IntentError, match="sold in port"):
        rs.resolve(Action("sell_prize", "ann", {}), _brought(rs), Dice(1))


def test_prisoners_dont_take_the_berths_of_the_hands_away(rs):
    state = _brought(rs, {"captives": 9, "willing": 9, "crew": 18})
    changes = Changes(state)
    block = _ship(rs, state, "gull")
    captives.release(changes, "gull", block, "join", None, 3)
    assert changes["gull"]["ship"]["crew"] == 17  # and three more aboard the Raven


def test_when_the_partys_ship_sinks_it_goes_on_aboard_the_prize(rs):
    state = _brought(rs, {"captives": 3, "unshared": 40}, {"crew_max": 20})
    changes = Changes(state)
    sail = seafight.Sail(
        rs.pack, rs.pack.sea, changes, {"ships": {"gull": {}}, "foes": [], "round": 1}, Dice(1)
    )
    convoy.rescue(changes, state, "gull", ["ann", "bo"], rs.pack.ships)
    assert not changes.deltas or changes["ann"]["own_ship"] == "gull"  # she still floats
    sail.sink("gull", 0)
    convoy.rescue(changes, state, "gull", ["ann", "bo"], rs.pack.ships)
    raven = changes["raven"]["ship"]
    assert {changes[pc]["own_ship"] for pc in ("ann", "bo")} == {"raven"}
    assert (raven["crew"], raven["captives"], raven["unshared"]) == (20, 3, 40)
    assert changes["raven"]["at"] == state["entities"]["gull"]["at"]
    assert any(d.path == "location" and d.value == "raven" for d in changes.deltas)


@pytest.mark.parametrize(
    ("hp", "word", "silver"),
    [
        (40, "in good shape", 400),
        (27, "lightly damaged", 400),
        (26, "damaged", 200),
        (14, "damaged", 200),
        (13, "badly damaged", 100),
        (1, "badly damaged", 100),
        (0, "a wreck", 0),
    ],
)
def test_her_price_is_her_types_less_when_she_is_damaged(rs, hp, word, silver):
    block = _ship(rs, _state(rs, None, {"hp": hp}), "raven")
    assert convoy.shape(block)[0] == word and convoy.hull(rs.pack.ships, block) == silver


def test_exactly_a_third_of_the_hull_is_not_more_than_a_third(rs):
    thirds = [_ship(rs, _state(rs, None, {"hp": hp, "max_hp": 12}), "raven") for hp in (4, 5, 8, 9)]
    assert [convoy.shape(block)[1] for block in thirds] == [25, 50, 50, 100]


def test_nobody_buys_a_type_without_a_price(rs):
    state = _state(rs, None, {"type": "ghost_cog"})
    assert not _button(rs, state, "prize:cast_off").options
    assert "prize:bring" not in {b.id for b in rs.panel("ann", state).buttons}


@pytest.mark.parametrize("by", ["shipwright", "crew"])
def test_mending_a_ship_first_never_earns_silver(rs, by):
    state = _in_port(rs, _state(rs, {"hp": 13, "boarded": None}))
    state["entities"]["ann"]["coins"] = {"silver": 10_000}
    for days in (1, 1, 2, 30):
        if _ship(rs, state, "gull")["hp"] == 40:
            break
        before, had = _ship(rs, state, "gull"), state["entities"]["ann"]["coins"]["silver"]
        done = rs.resolve(
            Action("repair_ship", "ann", {"work": "hull", "by": by, "days": days}), state, Dice(1)
        )
        now = GameState.from_json(copy.deepcopy(state))
        for delta in done.deltas:
            assert rs.validate_delta(delta, now.to_json()), delta
            now = apply_delta(now, delta)
        state = now.to_json()
        after = _ship(rs, state, "gull")
        cost = had - state["entities"]["ann"]["coins"]["silver"]
        gain = convoy.hull(rs.pack.ships, after) - convoy.hull(rs.pack.ships, before)
        assert 0 <= gain <= cost
    assert after["hp"] == 40 and convoy.hull(rs.pack.ships, after) == 400


def test_the_hands_on_the_prize_eat_and_share_like_the_rest(rs):
    state = _in_port(rs, _brought(rs, {"unshared": 220, "food": 0, "water": 0, "rum": 0}))
    for pc in ("ann", "bo"):
        state["entities"][pc]["coins"] = {"silver": 110}
    share = _button(rs, state, "port:crew")
    equal = [v for v, _ in share.options].index("equal")
    assert ("Crew (20)", "200 silver") in share.option_lists[equal]
    done = rs.resolve(Action("share_plunder", "ann", {"crew": "equal"}), state, Dice(1))
    assert done.details["slip"] == [["Shared", "200 silver to the crew"]]
    alone = _in_port(rs, _brought(rs, {"food": 0, "water": 0, "rum": 0}))
    alone["entities"]["gull"]["ship"] |= {"brings": None, "crew": 20}
    asked = _button(rs, alone, "port:stores"), _button(rs, state, "port:stores")
    assert asked[0].option_rolls == asked[1].option_rolls != ()
