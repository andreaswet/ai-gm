"""Ports with their own prices (D-352, #1139)."""

import copy
import re
import shutil

import pytest
from charted import sailing_saltreach
from test_d20_dr_convoy import CARGO, _brought, _button, _in_port
from test_d20_dr_convoy import _press as _press_convoy
from test_d20_dr_port import _apply, _buttons, _do, _port, _press, _ship, _silver, rs
from test_d20_dr_voyage import SAMPLE

from aigm.core import market as core_market
from aigm.dice import Dice
from aigm.ruleset import Action, IntentError
from aigm.rulesets.d20_dr import market
from aigm.rulesets.d20_dr.sheet import DAY
from aigm.session import CampaignSession, fake_providers
from aigm.session.settings import SettingPackError, load_setting_pack

__all__ = ["rs"]

PRICES = {"barley": 75, "Beeswax": 120, "Moon cheese": 90}


def _market(rs, slots=1, **ship):
    state = _port(rs, **ship)
    state["entities"]["isle"]["market"] = {"prices": PRICES, "slots": slots}
    return state


def test_a_month_is_30_days():
    assert market.MONTH == 30 * DAY


def test_what_the_port_wants_sells_for_more_until_it_has_enough(rs):
    state = _market(rs, hold={"Beeswax": 3}, cargo=3)
    sell = _buttons(rs, state)["port:sell"]
    assert sell.roll == "3 slots · 480 silver"  # one at 180, two at the usual 150
    after, told = _press(rs, state, "port:sell", "Beeswax")
    assert _silver(after) == 1000 + 480 and told["slip"] == [
        ["Sold", "Beeswax, 3 slots · 480 silver"]
    ]
    assert after["entities"]["isle"]["traded"] == {"Beeswax": [1, state["clock"]]}
    again = copy.deepcopy(after)
    again["entities"]["gull"]["ship"] = {**_ship(after), "hold": {"Beeswax": 1}, "cargo": 1}
    assert _silver(_press(rs, again, "port:sell", "Beeswax")[0]) - _silver(after) == 150
    again["clock"] += market.MONTH
    assert _silver(_press(rs, again, "port:sell", "Beeswax")[0]) - _silver(after) == 180


def test_cheap_goods_run_out_and_sell_cheaply_too(rs):
    state = _market(rs)
    got = _apply(state, _do(rs, state, "stow_cargo", slots=2, what="Barley"))
    assert _silver(got) == 1000 - 30 - 40
    back, _ = _press(rs, got, "port:sell", "Barley")
    assert _silver(back) == 1000 - 70 + 60  # never a profit in one port


@pytest.mark.parametrize("what", ["Barley", "Beeswax", "Bog amber", "Dried herring"])
@pytest.mark.parametrize("specialists", [[], ["purser"]])
def test_no_goods_bring_a_profit_where_they_were_bought(rs, what, specialists):
    state, silver = _market(rs, slots=2, specialists=specialists), []
    for _ in range(4):
        silver.append(_silver(state))
        state = _apply(state, _do(rs, state, "stow_cargo", slots=1, what=what))
        state, _ = _press(rs, state, "port:sell", what)
    assert silver == sorted(silver, reverse=True)


@pytest.mark.parametrize("percent", [52, 99, 101, 113])
def test_splitting_a_trade_never_earns_the_rounding(percent):
    port = market.Market("isle", {"Barley": percent}, {"Barley": 3})
    for usual in (40, 41, 150):
        bought = sum(port.cost(usual, "Barley", 1, buying=True) for _ in range(3))
        assert port.cost(usual, "Barley", 3, buying=True) == bought
        if percent < 100:
            assert port.cost(usual, "Barley", 3, buying=False) <= bought


def test_goods_the_rules_dont_know_and_other_ports_change_nothing(rs):
    state = _market(rs, hold={"Barley": 1, "freight for Olla": 1}, cargo=2)
    assert _buttons(rs, state)["port:sell"].roll == "1 slot · 30 silver"
    del state["entities"]["isle"]["market"]
    assert _buttons(rs, state)["port:sell"].roll == "1 slot · 40 silver"


@pytest.mark.parametrize(
    "row",
    [
        [],
        {},
        {"prices": {}},
        {"prices": {"Barley": 10}},
        {"prices": {"Barley": "75"}},
        {"prices": {"Barley": 75}, "slots": 0},
        {"prices": {"Barley": 75}, "sells": 1},
    ],
)
def test_a_wrong_market_says_what_is_wrong(row):
    assert core_market.problem(row).startswith("market")


def test_what_sailors_know_of_a_port():
    held = {"market": {"prices": {"Barley": 75, "Beeswax": 120, "Bog amber": 100}}}
    assert core_market.words(held) == ("Cheap: Barley", "Pays well for: Beeswax")
    assert core_market.words({}) == ()


def test_cargo_and_a_prizes_cargo_share_what_the_port_wants(rs):
    state = _in_port(rs, _brought(rs, CARGO))
    state["entities"]["isle"]["market"] = {"prices": {"Barley": 200}, "slots": 2}
    whole = _button(rs, state, "port:sell").roll
    sold = _button(rs, state, "port:sell").option_rolls[-1]
    assert dict(rs.helm(state).facts)["Prize"].endswith(f" · {sold}")  # the Map tab says it too
    silver = [state["entities"]["ann"]["coins"]["silver"]]
    for option in ("Barley", "@prize"):
        state = _press_convoy(rs, state, "port:sell", option)
        silver.append(state["entities"]["ann"]["coins"]["silver"])
    assert whole == f"Cargo and prize · {silver[-1] - silver[0]} silver"


def test_one_button_buys_stores_and_goods_a_slot_at_a_time(rs):
    state = _market(rs, silver=300)
    buy = _buttons(rs, state)["port:buy"]
    assert buy.label == "Buy" and buy.roll == "Stores for 6 days · 8 of 8 slots free"
    assert buy.options[0] == ("10", "Stores, 10 days")
    assert buy.options[-1] == ("Barley", "Barley")  # it doesn't sell the Beeswax it wants
    assert buy.option_rolls[-1] == "1 slot · 30 silver · cheap" and not buy.option_lists
    after, told = _press(rs, state, "port:buy", "Barley")
    assert told["slip"] == [["Bought", "Barley, 1 slot"], ["Paid", "30 silver"]]
    assert told["settled"] and _ship(after)["hold"] == {"Barley": 1} and _silver(after) == 270
    again = _buttons(rs, after)["port:buy"]
    assert again.option_rolls[-1] == "1 slot · 40 silver"  # its cheap slot is gone
    fed, _ = _press(rs, after, "port:buy", "10")
    assert _ship(fed)["food"] == _ship(after)["food"] + 10


def test_a_button_for_goods_alone_or_a_few_words_why_not(rs):
    def why(state):
        return _buttons(rs, state)["port:goods"].reason

    poor = _market(rs, silver=20)
    assert why(poor) == "Costs 30 silver a slot"
    poor["entities"]["isle"]["market"]["prices"] = {"Barley": 50}
    poor["entities"]["gull"]["ship"]["crew"] = 40  # too many mouths for so little silver
    alone = _buttons(rs, poor)["port:buy"]
    assert (alone.label, alone.roll) == ("Buy cargo", "1 slot · 20 silver · cheap")
    assert why(_market(rs, hold={"Beeswax": 8}, cargo=8)) == "Hold is full"
    unknown = _market(rs)
    unknown["entities"]["isle"]["market"]["prices"] = {"Beeswax": 120}
    assert _buttons(rs, unknown)["port:buy"].label == "Take on stores"


def test_buying_can_be_typed_too(rs):
    state = _market(rs)
    done = _apply(state, _do(rs, state, "buy_cargo", what="beeswax", slots=2))
    assert _ship(done)["hold"] == {"Beeswax": 2} and _silver(done) == 1000 - 2 * 180
    for wrong in ({"what": "Moon cheese"}, {"what": "Barley", "slots": 0}, {"what": None}):
        with pytest.raises(IntentError):
            rs.resolve(Action("buy_cargo", "ann", wrong), state, Dice(1))


MARKET = """[places.market]
prices = { Barley = 75, Beeswax = 120 }

"""


def _pack(folder, row: str):
    sailing_saltreach(folder)
    file = folder / "setting.toml"
    text = file.read_text()
    at = re.search(r'\[\[places\]\]\nid = "thornkey"', text).start()
    file.write_text(text[:at] + row + text[at:])


def _campaign(tmp_path, row: str) -> CampaignSession:
    _pack(tmp_path / "settings" / "saltreach", row)
    shutil.copytree(SAMPLE, tmp_path / "rules" / "sea", dirs_exist_ok=True)
    return CampaignSession.create(
        tmp_path / "one.sqlite3",
        "d20_dr",
        "Ann",
        providers_factory=fake_providers,
        setting_id="saltreach",
        rules_pack="sea",
        data_dir=tmp_path,
    )


def test_the_map_says_what_a_port_trades_in_and_an_old_campaign_gets_new_prices(tmp_path):
    game = _campaign(tmp_path, "")
    assert not any(p.trade for p in game.map_view(whole=True).points)
    shutil.rmtree(tmp_path / "settings")
    _pack(tmp_path / "settings" / "saltreach", MARKET)
    game = CampaignSession.open(
        tmp_path / "one.sqlite3", providers_factory=fake_providers, data_dir=tmp_path
    )
    trade = {p.id: p.trade for p in game.map_view(whole=True).points}
    lines = ("Cheap: Barley", "Pays well for: Beeswax")
    assert trade == {"gullhaven": lines, "thorn_landing": ()}
    game.play_turn("I look around.")
    assert "market" in game._state.entities["gullhaven"].attrs
    game.undo_turn()  # starts again from the stored beginning, which has no prices
    assert "market" in game._state.entities["gullhaven"].attrs


def test_a_pack_with_a_wrong_market_is_refused(tmp_path):
    _pack(tmp_path / "one", MARKET.replace("75", "7"))
    with pytest.raises(SettingPackError, match="whole percents"):
        load_setting_pack(tmp_path / "one")
    with pytest.raises(SettingPackError, match="no trade goods 'Barly'"):
        _campaign(tmp_path, MARKET.replace("Barley", "Barly"))


def test_an_island_speaks_for_its_only_port_and_not_for_several(tmp_path):
    two = MARKET + '[[places]]\nid = "gull_quay"\nname = "Gull Quay"\nscale = "location"\n'
    two += 'inside = "gull_island"\ndescription = "A quay."\n' + MARKET
    for folder, row, said in ((tmp_path / "a", MARKET, 2), (tmp_path / "b", two, 0)):
        _pack(folder / "settings" / "saltreach", row)
        file = folder / "settings" / "saltreach" / "setting.toml"
        island = 'id = "gull_island"\n'
        file.write_text(
            file.read_text().replace(island, island + "position = { x = 30, y = 40 }\n")
        )
        shutil.copytree(SAMPLE, folder / "rules" / "sea", dirs_exist_ok=True)
        game = CampaignSession.create(
            folder / "one.sqlite3",
            "d20_dr",
            "Ann",
            providers_factory=fake_providers,
            setting_id="saltreach",
            rules_pack="sea",
            data_dir=folder,
        )
        trade = {p.id: p.trade for p in game.map_view(whole=True).points}
        assert len(trade["gull_island"]) == said and len(trade["gullhaven"]) == 2
