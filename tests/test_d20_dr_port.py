"""Silver in port: cargo sold, work and stores paid for, the plunder shared (D-292, #1004)."""

from __future__ import annotations

import tomllib

import pytest
from test_d20_dr_voyage import DAY, SAMPLE, _apply, _do, _ship, _silver, _state

from aigm.core.state import GameState
from aigm.dice import Dice
from aigm.pipeline.items import item_deltas
from aigm.ruleset import IntentError
from aigm.rulesets.d20_dr import D20DR, with_rules_pack
from aigm.rulesets.d20_dr.sea import read


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _port(rs: D20DR, silver: int = 1000, **ship: object) -> dict:
    state = _state(rs, **{"crew": 9, "hp": 40, "food": 6, "water": 8, "rum": 7, **ship})
    state["entities"]["ann"]["coins"]["silver"] = silver
    return state


def _buttons(rs: D20DR, state: dict) -> dict:
    return {b.id: b for b in rs.panel("ann", state).buttons}


def _press(rs: D20DR, state: dict, button: str, option: str | None = None) -> tuple[dict, dict]:
    done = rs.resolve(rs.press("ann", button, option, state), state, Dice(1))
    assert done.success
    for delta in done.deltas:
        assert rs.validate_delta(delta, state), delta
    return _apply(state, done), done.details


LAND = ("land", "Take hands ashore")
HOLD = {"hold": {"Barley": 2, "Bog amber": 1}, "cargo": 3}


def test_cargo_sells_at_the_packs_price_and_the_dearest_is_listed_first(rs):
    state = _port(rs, **HOLD)
    sell = _buttons(rs, state)["port:sell"]
    assert sell.roll == "3 slots · 480 silver" and sell.go == "Sell"
    assert [label for _, label in sell.options] == ["Sell all cargo", "Bog amber", "Barley"]
    assert sell.option_lists[0][-1] == ("Total", "3 slots · 480 silver")
    after, told = _press(rs, state, "port:sell", "*")
    assert _silver(after) == 1480 and _ship(after)["cargo"] == 0
    assert told["slip"] == [["Sold", "3 slots · 480 silver"]] and told["pays_most"] == 0
    assert "port:sell" not in _buttons(rs, after)
    one = _apply(state, _do(rs, state, "sell_cargo", what="barley", slots=1))
    assert _ship(one)["hold"] == {"Barley": 1, "Bog amber": 1} and _silver(one) == 1040
    with pytest.raises(IntentError, match="at most its slots"):
        _do(rs, state, "sell_cargo", what="Barley", slots=3)


def test_a_purser_gets_more_for_cargo(rs):
    state = _port(rs, specialists=["purser"], **HOLD)
    after, told = _press(rs, state, "port:sell", "Barley")
    assert _silver(after) == 1000 + 2 * 60
    assert told["slip"] == [["Sold", "Barley, 2 slots · 120 silver"]]


def test_goods_without_a_price_are_left_to_the_gm(rs):
    state = _port(rs, hold={"freight for Olla": 1}, cargo=1)
    assert "port:sell" not in _buttons(rs, state)
    with pytest.raises(IntentError, match="no price for freight"):
        _do(rs, state, "sell_cargo", what="freight for Olla")


def test_trade_goods_dont_come_aboard_for_free(rs):
    state = _port(rs)
    got = _apply(state, _do(rs, state, "stow_cargo", slots=2, what="Bog amber"))
    assert _silver(got) == 200
    assert _silver(_press(rs, got, "port:sell", "Bog amber")[0]) == 1000  # nothing to be made
    with pytest.raises(IntentError, match="costs 1600 silver; you have 1000"):
        _do(rs, state, "stow_cargo", slots=4, what="Bog amber")
    state["entities"]["gull"]["inside"] = "sea"
    with pytest.raises(IntentError, match="bought in port"):
        _do(rs, state, "stow_cargo", slots=1, what="Barley")


def test_mending_stops_where_the_silver_does(rs):
    state = _port(rs, hp=10)
    mend = _buttons(rs, state)["port:mend"]
    assert mend.roll == "Hull 10 of 40"
    rolls = dict(zip([v for v, _ in mend.options], mend.option_rolls, strict=True))
    assert rolls == {
        "hull:shipwright": "1,000 silver · 2 days",
        "hull:crew": "750 silver · 15 days",
    }
    assert dict(mend.options)["hull:shipwright"] == "Hull to 30, shipwright"
    after, told = _press(rs, state, "port:mend", "hull:shipwright")
    assert told["slip"] == [["Hull", "30 of 40"], ["Paid", "1,000 silver"]]
    assert _ship(after)["hp"] == 30 and _silver(after) == 0 and after["clock"] == 2 * DAY
    broke = _buttons(rs, after)["port:hull"]
    assert not broke.enabled and broke.reason == "Costs 50 silver a hull point"


def test_armor_and_a_foul_hull_are_mended_with_the_same_button(rs):
    state = _port(rs, silver=900, armor=0, careened=0)
    state["clock"] = 150 * DAY
    buttons = _buttons(rs, state)
    mend = buttons["port:mend"]
    assert mend.options == (
        ("careen:shipwright", "Clean, shipwright"),
        ("careen:crew", "Clean, crew"),
    )
    assert mend.option_rolls == ("400 silver · 2 days", "4 days") and mend.roll == "Speed −2"
    assert buttons["port:armor"].reason == "Costs 1,000 silver"
    after, told = _press(rs, state, "port:mend", "careen:crew")
    assert told["slip"] == [["Hull", "Cleaned"]] and _silver(after) == 900


def test_silver_paid_before_counts_and_is_not_taken_again(rs):
    state = _port(rs, silver=100, hp=30, unshared=800)
    done = _apply(state, _do(rs, state, "repair_ship", by="shipwright", days=9, paid=450))
    assert _ship(done)["hp"] == 40 and _silver(done) == 50
    assert _ship(done)["unshared"] == 800 - 500  # the ship cost all of it, whenever it was paid


def test_stores_are_paid_for_by_the_size_of_the_crew(rs):
    state = _port(rs, silver=50, crew=15)
    stores = _buttons(rs, state)["port:stores"]
    assert stores.roll == "30 silver"  # one choice only, so the button says its price
    assert stores.options == (("10", "10 days"),) and stores.option_rolls == ("30 silver",)
    after, _ = _press(rs, state, "port:stores", "10")
    assert _silver(after) == 20 and _ship(after)["food"] == 16


def test_an_upgrade_shows_what_it_does_and_only_what_you_can_pay_for(rs):
    state = _port(rs, silver=2000, upgrades=["beak"])
    offer = _buttons(rs, state)["port:upgrade"]
    assert offer.options == (("big_guns", "Heavier cannon"),) and offer.go == "Buy"
    assert offer.option_lists == ((("Broadsides damage", "+2"), ("Price", "2,000 silver")),)
    after, _ = _press(rs, state, "port:upgrade", "big_guns")
    assert _silver(after) == 0
    poor = _buttons(rs, after)["port:upgrade"]
    assert not poor.enabled and poor.reason == "A second gun deck costs 4,000 silver"


def test_what_the_ship_earned_is_shared_and_lifts_the_crew(rs):
    state = _port(rs, prize_at=0, shared_at=0, **HOLD)
    state["clock"] = 60 * DAY
    assert [way for way, _ in _buttons(rs, state)["port:crew"].options] == ["hire", "leave", "land"]
    sold, _ = _press(rs, state, "port:sell", "*")
    share = _buttons(rs, sold)["port:crew"]
    assert share.roll == "9 of 20 · low spirits" and share.go == "Share"
    assert share.options[3:] == (("half", "Share, crew's half"), ("equal", "Share equally"))
    assert share.option_rolls[3] == "You keep 246 silver"
    assert share.option_lists[:3] == ((), (), ())
    assert share.option_lists[3] == (
        ("Crew (9)", "234 silver"),
        ("Each hand", "26 silver"),
        ("You keep", "246 silver"),
    )
    half, told = _press(rs, sold, "port:crew", "half")
    assert _silver(half) == 1480 - 234 and told["slip"] == [["Shared", "234 silver to the crew"]]
    assert _ship(half)["shared_at"] == 60 * DAY and _ship(half)["unshared"] == 0
    assert _buttons(rs, half)["port:crew"].options == (("hire", "Hire hands"), LAND)
    sold["entities"]["ann"]["captain"] = True
    mean = _do(rs, sold, "share_plunder", captain_shares=40)  # a greedy captain
    assert _ship(_apply(sold, mean))["shared_at"] == 0
    assert "spirits don't lift" in mean.details["notes"][-1]


def test_new_hands_are_hired_as_far_as_room_and_silver_go(rs):
    state = _port(rs, silver=70)
    hire = _buttons(rs, state)["port:crew"]
    assert hire.options == (("hire", "Hire hands"), LAND)
    assert hire.option_rolls == ("+3 crew · 60 silver", "4 fight beside you")
    assert hire.roll == "9 of 20"
    after, told = _press(rs, state, "port:crew", "hire")
    assert (_ship(after)["crew"], _silver(after)) == (12, 10)
    assert told["slip"] == [["Hired", "3 hands"], ["Paid", "60 silver"]] and told["settled"]
    poor = _buttons(rs, after)["port:hire"]
    assert not poor.enabled and poor.reason == "Costs 20 silver a hand"
    assert _buttons(rs, after)["port:crew"].options == (LAND,)
    full = _buttons(rs, _port(rs, crew=20))
    assert "port:hire" not in full and full["port:crew"].options == (LAND,)
    for count, why in ((12, "from 1 to 11"), (0, "from 1 to 11"), (5, "costs 100 silver")):
        with pytest.raises(IntentError, match=why):
            _do(rs, state, "hire_crew", count=count)
    with pytest.raises(IntentError, match="no room"):
        _do(rs, _port(rs, crew=20), "hire_crew")


def test_prisoners_who_would_join_are_taken_on_in_port(rs):
    state = _port(rs, silver=0, captives=6, willing=4, crew=18)
    crew = _buttons(rs, state)["port:crew"]
    assert crew.options == (("join", "Let prisoners join"), LAND)
    assert crew.option_rolls[0] == "+2 crew"
    after, told = _press(rs, state, "port:crew", "join")
    ship = _ship(after)
    assert (ship["crew"], ship["captives"], ship["willing"]) == (20, 4, 2)
    assert told["slip"] == [["Joined", "2 prisoners"]] and told["settled"]
    assert _buttons(rs, after)["port:join"].reason == "No room for more crew"


def test_shore_leave_takes_days_and_lifts_low_spirits(rs):
    state = _port(rs, silver=0, crew=20, prize_at=0, shared_at=9 * DAY)
    state["clock"] = 14 * DAY  # two weeks without a prize
    leave = _buttons(rs, state)["port:crew"]
    assert leave.options == (("leave", "Shore leave"), LAND)
    assert leave.option_rolls[0] == "3 days" and leave.roll == "20 of 20 · low spirits"
    after, told = _press(rs, state, "port:crew", "leave")
    assert after["clock"] == 17 * DAY and _ship(after)["spirits"] == 2
    assert told["slip"] == [["Shore leave", "3 days"]] and not told.get("settled")
    assert _buttons(rs, after)["port:crew"].options == (LAND,)


def test_a_party_member_out_of_the_scene_still_pays_and_gets_a_share(rs):
    state = _port(rs, unshared=480, prize_at=0, shared_at=0)
    state["entities"]["bo"] = {**state["entities"]["ann"], "coins": {"silver": 200}}
    state["party"], state["scene"]["present"] = ["ann", "bo"], ["ann"]
    assert rs.panel("ann", state).note == "Silver: 1,200"
    share = _buttons(rs, state)["port:crew"]
    shown = dict(share.option_lists[[value for value, _ in share.options].index("equal")])
    after, told = _press(rs, state, "port:crew", "equal")
    assert told["slip"] == [["Shared", f"{shown['Crew (9)']} to the crew"]]
    kept = _silver(after) + after["entities"]["bo"]["coins"]["silver"] - (1200 - 480)
    assert shown["You keep"] == f"{kept} silver"


def test_what_the_ship_costs_comes_off_what_is_shared(rs):
    sold, _ = _press(rs, _port(rs, hp=36, **HOLD), "port:sell", "*")
    mended, _ = _press(rs, sold, "port:mend", "hull:shipwright")
    assert _ship(mended)["unshared"] == 480 - 200


def test_what_the_party_pays_of_its_own_is_no_debt_of_the_crews(rs):
    bought, _ = _press(rs, _port(rs, silver=2000, **HOLD), "port:upgrade", "big_guns")
    assert _silver(bought) == 0 and _ship(bought).get("unshared", 0) == 0
    sold, _ = _press(rs, bought, "port:sell", "*")
    lists = _buttons(rs, sold)["port:crew"].option_lists
    assert dict(lists[-2])["You keep"] == "246 silver"


def test_the_gm_has_a_limit_on_what_prisoners_bring(rs):
    done = _do(rs, _port(rs, captives=5), "captives", way="hand_over", count=3)
    assert done.details["pays_most"] == 30 and "at most 30 silver" in done.details["notes"][-1]


def test_silver_the_story_paid_is_shared_when_the_player_says_how_much(rs):
    state = _port(rs, silver=60, unshared=0)
    assert _buttons(rs, state)["port:crew"].options == (("hire", "Hire hands"), LAND)
    shared = _do(rs, state, "share_plunder", crew="half", silver=36)  # a ransom, say
    assert _silver(_apply(state, shared)) == 60 - 18


def test_no_one_adds_more_coins_to_a_deal_than_the_rules_allow(rs):
    state = _port(rs)
    state["entities"]["olla"] = {"kind": "character", "name": "Olla"}
    state["scene"]["present"].append("olla")
    game = GameState.from_json(state)
    row = {"id": "ann", "item": "silver", "count": 500, "change": "gained", "from": "olla"}
    paid = {"ann": {"silver": 300}}

    def got(most: int | None, *rows: dict) -> int:
        report = {"items": list(rows)}
        deltas, _ = item_deltas(report, game, ["ann"], rs.coin_units(), earned=paid, pays_most=most)
        mine = (d.value for d in deltas if (d.target, d.path) == ("ann", "coins"))
        purse = next(mine, {"silver": 1000})
        return purse["silver"] - 1000

    assert got(None, row) == 200 and got(0, row) == 0
    assert got(30, row, row) == 30  # one limit for the whole turn
    game.entities["olla"].attrs["coins"] = {"silver": 900}
    hands = {"id": "olla", "item": "silver", "count": 500, "change": "given", "to": "ann"}
    assert got(None, hands) == 500  # as before, without a limit
    assert got(0, hands) == 0 and got(30, hands) == 30 and got(30, row, hands) == 30


def test_the_port_is_there_ashore_too_but_not_at_sea(rs):
    state = _port(rs, **HOLD)
    state["entities"]["inn"] = {"kind": "place", "name": "Inn", "scale": "area", "inside": "isle"}
    state["scene"]["location"] = "inn"
    shown = rs.panel("ann", state)
    assert shown.heading == "Port" and shown.note == "Silver: 1,000" and shown.rows == ()
    assert _silver(_press(rs, state, "port:sell", "*")[0]) == 1480
    state["entities"]["gull"]["inside"] = "rot"  # the ship lies somewhere else
    assert rs.panel("ann", state) is None
    state["scene"]["location"] = "gull"
    state["entities"]["gull"]["inside"] = "sea"
    assert rs.panel("ann", state) is None


def test_a_ship_out_at_sea_is_not_reached_from_a_port_in_that_sea(rs):
    state = _port(rs, hp=10)
    assert state["entities"]["isle"]["inside"] == "sea"
    state["scene"]["location"], state["entities"]["gull"]["inside"] = "isle", "sea"
    with pytest.raises(IntentError, match="not aboard"):
        _do(rs, state, "repair_ship", by="crew", days=1)
    state["scene"]["location"] = "gull"  # her crew can still mend her out there
    assert _ship(_apply(state, _do(rs, state, "repair_ship", by="crew", days=1)))["hp"] > 10


def test_wounds_are_one_button_in_port(rs):
    state = _port(rs)
    state["entities"]["ann"]["hp"] = 1
    state["entities"]["ann"]["items"] = {}
    wounds = _buttons(rs, state)["wounds"]
    assert wounds.options == (("rest_short", "Short rest"), ("rest_long", "Long rest"))
    assert rs.press("ann", "wounds", "rest_long", state).params == {"length": "long"}


def test_the_packs_prices_are_checked():
    base = {"width": 9, "height": 9, "range": 3, "dr": 12, "start": 3}
    with pytest.raises(ValueError, match="stores gives a price for"):
        read({"sea": {**base, "stores": {"beer": 1}}})
    with pytest.raises(ValueError, match="whole numbers of 0 or more"):
        read({"sea": {**base, "ransom": -1}})


@pytest.mark.parametrize("table", ["meetings", "traders", "hunters"])
def test_the_loot_a_ship_at_sea_carries_must_exist(table):
    data = tomllib.loads((SAMPLE / "rules.toml").read_text())
    ship = {"text": "A sail.", "ships": {"cog": 1}, "flag": True, "from": 1, "loot": "typo"}
    data["sea"].setdefault(table, {})["odd"] = ship
    with pytest.raises(ValueError, match="loot has no typo"):
        read(data)


def test_some_of_the_crew_go_ashore_and_back_again(rs):
    state = _port(rs, crew=20)
    button = _buttons(rs, state)["port:crew"]  # nothing else to do with a full, glad crew
    assert (button.options, button.roll) == ((LAND,), "4 fight beside you")
    out, told = _press(rs, state, "port:crew", "land")
    assert _ship(out)["ashore"] == 4 and _ship(out)["crew"] == 20  # still her crew
    assert told["slip"] == [["Ashore", "4 hands"]] and told["settled"]
    assert rs.company(out) == "4 of The Gull's crew"
    button = _buttons(rs, out)["port:crew"]
    assert (button.options, button.roll) == ((("back", "Send hands back"),), "20 of 20 · 4 ashore")
    home, told = _press(rs, out, "port:crew", "back")
    assert _ship(home)["ashore"] == 0 and told["slip"] == [["Back aboard", "4 hands"]]
    assert rs.company(home) == ""
    two = _apply(state, _do(rs, state, "landing_party", count=2))
    assert _ship(two)["ashore"] == 2
    assert _buttons(rs, _port(rs, ashore=2))["port:crew"].roll == "9 of 20 · 2 ashore"


@pytest.mark.parametrize("count", [-1, 5, "all"])
def test_no_more_go_ashore_than_may(rs, count):
    with pytest.raises(IntentError, match="from 1 to 4 of the crew"):
        _do(rs, _port(rs), "landing_party", count=count)


def test_hands_are_sent_back_from_anywhere_but_taken_only_at_the_ship(rs):
    state = _port(rs, ashore=3)
    state["entities"]["moor"] = {"kind": "place", "name": "The moor", "scale": "location"}
    state["scene"]["location"] = "moor"
    assert _ship(_apply(state, _do(rs, state, "landing_party", count=0)))["ashore"] == 0
    with pytest.raises(IntentError):
        _do(rs, state, "landing_party", count=4)
    with pytest.raises(IntentError, match="can be sent back"):
        _do(rs, _port(rs), "landing_party", count=0)
    with pytest.raises(IntentError, match="no crew"):
        _do(rs, _port(rs, crew=0), "landing_party")
