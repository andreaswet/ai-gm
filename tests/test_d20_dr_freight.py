"""Freight carried to another port for pay (D-397, #1272)."""

import copy
import shutil

import pytest
from charted import sailing_saltreach
from test_d20_dr_port import _buttons, _port, _press, _ship, _silver, rs
from test_d20_dr_voyage import SAMPLE, _apply

from aigm.dice import Dice
from aigm.ruleset import Action, IntentError
from aigm.rulesets.d20_dr import freight
from aigm.rulesets.d20_dr.sheet import DAY
from aigm.session import CampaignSession, fake_providers

__all__ = ["rs"]

COURSE = {"map": "isles", "way": [[0, 0], [300, 400], [300, 700]], "unit": [1, 10], "done": 0}
ROUTE = {"to": "far", "course": {**COURSE, "to": "far"}}  # 80 miles


def _two_ports(rs, silver=0, **ship):
    state = _port(rs, silver=silver, **ship)
    place = {"kind": "place", "scale": "location", "inside": "sea"}
    state["entities"]["far"] = {**place, "name": "Far Quay", "law": "none"}
    state["entities"]["isle"]["law"] = "none"
    state["entities"]["cave"] = {**place, "name": "A cave"}
    return state


def _take(rs, state, to="far", route=ROUTE):
    done = rs.resolve(Action("freight", "ann", {"to": to}, route=route), state, Dice(1))
    for delta in done.deltas:
        assert rs.validate_delta(delta, state), delta
    return _apply(state, done), done.details


def _arrive(state, port="far"):
    state = copy.deepcopy(state)
    state["entities"]["gull"]["inside"] = port
    return state


def test_a_captain_without_silver_earns_half_now_and_half_there(rs):
    state = _two_ports(rs)
    carry = _buttons(rs, state)["port:carry"]
    assert carry.options == (("far", "Far Quay"),) and carry.roll == "1 silver a mile · half now"
    assert rs.press("ann", "port:carry", "far", state) == Action("freight", "ann", {"to": "far"})
    loaded, told = _take(rs, state)
    assert told["slip"] == [
        ["Took", "freight for Far Quay · 80 miles"],
        ["Got", "40 silver"],
        ["On delivery", "40 silver"],
    ]
    assert _silver(loaded) == 40 and _ship(loaded)["hold"] == {"freight for Far Quay": 1}
    assert _buttons(rs, loaded)["port:carry"].reason == "Carrying freight for Far Quay"
    there = _arrive(loaded)
    assert "port:carry" not in _buttons(rs, there)
    deliver = _buttons(rs, there)["port:sell"]
    assert deliver.options == (("@freight", "1 slot"),)
    assert (deliver.label, deliver.roll, deliver.go) == ("Deliver freight", "40 silver", "Deliver")
    paid, told = _press(rs, there, "port:sell", "@freight")
    assert told["slip"] == [["Delivered", "freight for Far Quay"], ["Got", "40 silver"]]
    assert told["pays_most"] == 0 and _silver(paid) == 80 and _ship(paid)["cargo"] == 0
    assert _buttons(rs, paid)["port:carry"].enabled


def test_freight_stands_beside_cargo_to_sell(rs):
    loaded, _ = _take(rs, _two_ports(rs, hold={"Barley": 1, "Bog amber": 1}, cargo=2))
    sell = _buttons(rs, _arrive(loaded))["port:sell"]
    assert sell.label == "Sell or deliver"
    assert sell.options[-1] == ("@freight", "Deliver freight")
    assert len(sell.option_lists) == len(sell.option_rolls) == len(sell.options) == 4
    sold, _ = _press(rs, _arrive(loaded), "port:sell", "*")
    assert _ship(sold)["hold"] == {"freight for Far Quay": 1}


def test_lost_freight_leaves_the_captain_without_for_a_month(rs):
    loaded, _ = _take(rs, _two_ports(rs))
    loaded["entities"]["gull"]["ship"] |= {"hold": {}, "cargo": 0}
    loaded["clock"] += 18 * DAY
    assert _buttons(rs, loaded)["port:carry"].reason == "No freight for 12 more days"
    with pytest.raises(IntentError, match="no freight is delivered here"):
        rs.resolve(Action("freight", "ann", {}), _arrive(loaded), Dice(1))
    loaded["clock"] += 12 * DAY
    assert _silver(_take(rs, loaded)[0]) == 80


def test_no_freight_without_room_a_way_or_a_port(rs):
    full = _two_ports(rs, hold={"Olla's things": 8}, cargo=8)
    assert _buttons(rs, full)["port:carry"].reason == "Hold is full"
    with pytest.raises(IntentError, match="Hold is full"):
        _take(rs, full)
    with pytest.raises(IntentError, match="freight for: Far Quay"):
        _take(rs, _two_ports(rs), to="cave")
    hidden = _two_ports(rs)
    for unknown in ({"lead": "vague"}, {"unheard": True}):
        hidden["entities"]["far"] |= {"lead": "exact", **unknown}
        assert "port:carry" not in _buttons(rs, hidden)
    with pytest.raises(IntentError, match="freight for: nowhere"):
        _take(rs, hidden)
    with pytest.raises(IntentError, match="no way by sea"):
        _take(rs, _two_ports(rs), route={"to": "far", "course": None})
    unmapped, told = _take(rs, _two_ports(rs), route=None)
    assert _silver(unmapped) == freight.UNCHARTED // 2 and told["slip"][0][1].endswith("Quay")


def test_a_port_that_refuses_the_party_has_no_freight(rs):
    state = _two_ports(rs)
    state["entities"]["crown"] = {
        **{"kind": "group", "name": "The Crown", "ports": ["isle"]},
        "standing": {"score": -100},
    }
    assert _buttons(rs, state)["port:carry"].reason.startswith("The Crown is")
    done = rs.resolve(Action("freight", "ann", {"to": "far"}, route=ROUTE), state, Dice(1))
    assert not done.success and not done.deltas


def test_the_button_pays_by_the_chart_in_a_real_game(tmp_path):
    shutil.copytree(SAMPLE, tmp_path / "rules" / SAMPLE.name)
    pack = sailing_saltreach(tmp_path / "settings" / "saltreach")
    manifest = tmp_path / "settings" / "saltreach" / "setting.toml"
    port = 'id = "thorn_landing"\n'
    manifest.write_text(manifest.read_text().replace(port, f'{port}law = "none"\n', 1))
    given = {"providers_factory": fake_providers, "data_dir": tmp_path}
    path = tmp_path / "freight.sqlite3"
    start = {"rules_pack": SAMPLE.name, "setting_id": pack.id, "start": "own_ship"}
    CampaignSession.create(path, "d20_dr", "Ann", 7, **start, **given)
    session = CampaignSession.open(path, **given)
    carry = next(b for b in session.panel().buttons if b.id == "port:carry")
    session.press_turn("port:carry", carry.options[0][0])
    held = session._state.entities["gull"].attrs["ship"]["freight"]  # noqa: SLF001
    assert held["to"] == carry.options[0][0] and held["due"] > 10
