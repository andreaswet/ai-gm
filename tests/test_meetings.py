"""Captains met at sea in their own ship (D-374, issue #1215)."""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from pathlib import Path

import pytest
from charted import ROOT, charted_saltreach, sailing_saltreach
from test_developments import NOW as TODAY
from test_developments import _apply, _record, _row
from test_developments import _state as _shore
from test_sailing import CHARTS, _calm, _course, _sail, _state

from aigm.core import Entity, GameState
from aigm.core.state import IN_SIGHT_OF
from aigm.pipeline.apply import _apply_checked
from aigm.pipeline.deeds import REMEMBERS
from aigm.pipeline.turn import Providers
from aigm.rulesets.d20_dr import D20DR, with_rules_pack
from aigm.rulesets.d20_dr.sheet import DAY
from aigm.rulesets.d20_dr.ships import of_size
from aigm.rulesets.d20_dr.world.captains import (
    CAPTAIN,
    CAPTAINS,
    CREW,
    ROSTER,
    VESSEL,
    aboard,
    busy_captains,
    captain_lines,
    captains,
    captains_brief,
    light,
    new_captain,
)
from aigm.rulesets.d20_dr.world.developments import (
    AT_SEA,
    days_due,
    development_deltas,
    development_slots,
    entrance_deltas,
)
from aigm.rulesets.d20_dr.world.meetings import met_deltas, vessel_deltas, waiting
from aigm.session import CampaignSession, fake_providers
from aigm.session.sailing import Order
from aigm.session.settings import SettingPack

LINES = captain_lines()


@pytest.fixture(scope="module")
def pack(tmp_path_factory: pytest.TempPathFactory) -> SettingPack:
    pack = charted_saltreach(tmp_path_factory.mktemp("meet") / "saltreach")
    assert pack.atlas is not None
    CHARTS.update((m.id, m.terrain) for m in pack.atlas.maps.values() if m.terrain)
    return pack


@pytest.fixture(scope="module")
def rules() -> D20DR:
    return _calm(0, with_rules_pack(ROOT / "rules" / "d20_dr-sample"))


def _comes(wants: str = "fight", **more: object) -> dict:
    return {
        **{"id": "vex", "place": AT_SEA, "wants": wants, "day": 0},
        **{"how": "Vex swore an oath.", "why": "Ann owes her a mast", "deeds": [], **more},
    }


def _waits(state: GameState, *rows: dict, ship: int = 2, **more: object) -> GameState:
    """``state`` with Vex, a light captain, on her way to the party."""
    record, _ = new_captain(
        {"ship": ship, "crew": CREW[ship] // 2, "temper": "bold", "ambition": "first", **more}
    )
    state.add(Entity(ROSTER, CAPTAINS, {"vex": {"name": "Vex", "home": "gullhaven", **record}}))
    state.campaign = {CAPTAINS: {"day": 0, "news": [], "entrances": [*rows]}}
    return state


def _meet(
    pack: SettingPack, rules: D20DR, state: GameState, stop: int | None = None, seed: int = 5
) -> tuple[GameState, object]:
    """Sail toward Thorn Landing with whoever waits, in one go or in steps of ``stop``."""
    while True:
        course = (state.entities["gull"].attrs["ship"] or {}).get("course")
        held = course or _course(pack, rules, state, "thorn_landing")
        found = waiting(state, state.party, state.clock // DAY, DAY, LINES)
        assert found is not None
        until = state.clock + stop if stop else None
        chart = CHARTS[held["map"]]
        done = rules.sail_to(state.to_json(), held, chart, seed, until, found[1])
        came = done.resolution.details.get("came")
        deltas = [*done.resolution.deltas]
        if came:
            deltas += met_deltas(state, found[0], came, done.clock // DAY, DAY, done.clock)
        for delta in deltas:
            state = _apply_checked(rules, state, delta)
        if done.stop != "ordered":
            assert came
            return state, done


def _settled(rules: D20DR, state: GameState, day: int = 1) -> GameState:
    return _apply(state, vessel_deltas(state, rules, day, LINES))


def _vex(state: GameState) -> dict:
    return state.entities["vex"].attrs[CAPTAIN]


def test_a_captain_who_waits_is_met_on_the_first_day_at_sea(
    pack: SettingPack, rules: D20DR
) -> None:
    state, done = _meet(pack, rules, _waits(_state(pack, rules), _comes()))
    assert done.stop == "met" and state.clock <= DAY  # no die decided whether
    ship = _vex(state)[VESSEL]["id"]
    place = state.entities[ship].attrs
    assert place[IN_SIGHT_OF] == "gull" and place["sighted"]["mind"] == "hunts"
    kind = rules.pack.ships[place["ship"]["type"]]
    assert kind.id in of_size(rules.pack.ships, 2)
    assert place["ship"]["crew"] == round(kind.crew_max / 2)
    # She is a person now, nobody waits any more, and she has no days of her own meanwhile.
    assert light(state) == {} and aboard(state) == ["vex"]
    assert state.campaign[CAPTAINS]["entrances"] == []
    assert busy_captains(state, ()) == {"vex"}
    met = done.resolution.details["met"]
    assert "Vex (vex)" in met and "owes her a mast" in met and ship in met
    # The player sees a sail, and not whose it is.
    assert "Vex" not in " ".join([done.resolution.summary, *done.resolution.details["notes"]])
    brief, _ = captains_brief(state, [], 1, LINES)
    assert "Vex" in brief and f"is aboard {ship}, in sight" in brief


@pytest.mark.parametrize("wants", ["fight", "talk"])
def test_who_comes_closes_in_and_only_a_fighter_holds_the_party(
    pack: SettingPack, rules: D20DR, wants: str
) -> None:
    state, _ = _meet(pack, rules, _waits(_state(pack, rules), _comes(wants)))
    ship = _vex(state)[VESSEL]["id"]
    state.entities["gull"].attrs["ship"]["speed"] = 0  # the party lies to
    held = state.entities["gull"].attrs["ship"]["course"]
    after, done = _sail(rules, state, held)
    assert done.stop == "met" and "comes up with The Gull" in done.resolution.details["notes"][0]
    assert after.entities[ship].attrs.get("hunting", False) is (wants == "fight")
    assert bool(rules.pursuers(after.to_json())) is (wants == "fight")


def test_a_voyage_stopped_often_meets_the_captain_at_the_same_spot(
    pack: SettingPack, rules: D20DR
) -> None:
    for seed in range(8):
        whole, _ = _meet(pack, rules, _waits(_state(pack, rules), _comes()), None, seed)
        for stop in (700, 3601):
            cut, _ = _meet(pack, rules, _waits(_state(pack, rules), _comes()), stop, seed)
            assert cut.to_json() == whole.to_json()


def _parted(state: GameState) -> GameState:
    ship = _vex(state)[VESSEL]["id"]
    for key in (IN_SIGHT_OF, "sighted", "hunting"):
        state.entities[ship].attrs.pop(key, None)
    return state


def test_she_comes_back_in_the_same_ship_with_the_hands_she_has_left(
    pack: SettingPack, rules: D20DR
) -> None:
    state, _ = _meet(pack, rules, _waits(_state(pack, rules), _comes()))
    ship = _vex(state)[VESSEL]["id"]
    block = state.entities[ship].attrs["ship"]
    assert _settled(rules, state).to_json() == state.to_json()  # still in sight
    most = rules.pack.ships[block["type"]].crew_max
    block |= {"crew": most // 4, "hp": 1, "broken": True}
    state = _settled(rules, _parted(state))
    captain = _vex(state)
    assert captain["ship"] == 2 and captain["crew"] == round(CREW[2] * (most // 4) / most)
    assert captain["life"][-1]["text"] == LINES["beaten"]
    assert busy_captains(state, ()) == set()
    assert _settled(rules, state).to_json() == state.to_json()  # once
    state.campaign[CAPTAINS]["entrances"] = [_comes("talk", day=1)]
    state.entities["gull"] = _state(pack, rules).entities["gull"]  # back in port, a day later
    state.clock = 2 * DAY
    again, _ = _meet(pack, rules, state)
    assert _vex(again)[VESSEL]["id"] == ship
    block = again.entities[ship].attrs["ship"]
    assert block["hp"] > 1 and not block["broken"] and block["crew"] == most // 4
    # With a ship of another size she comes in that one.
    state.entities["vex"].attrs[CAPTAIN] |= {"ship": 3, "crew": 100}
    larger, _ = _meet(pack, rules, state)
    assert _vex(larger)[VESSEL]["id"] != ship


@pytest.mark.parametrize("lost", ["sunk", "taken", "brought"])
def test_a_ship_that_is_lost_stays_lost_and_is_remembered(
    pack: SettingPack, rules: D20DR, lost: str
) -> None:
    state, _ = _meet(pack, rules, _waits(_state(pack, rules), _comes()))
    ship = _vex(state)[VESSEL]["id"]
    if lost == "sunk":
        state.entities[ship].attrs["ship"]["sunk"] = True
    elif lost == "taken":
        state.entities["ann"].attrs["own_ship"] = ship
    else:
        state.entities["gull"].attrs["ship"]["brings"] = ship
    state.fight = {"foes": []}
    assert vessel_deltas(state, rules, 1, LINES) == []  # not before the fight is over
    state.fight = None
    state = _settled(rules, state)
    captain, word = _vex(state), "sunk" if lost == "sunk" else "taken"
    assert captain["ship"] == captain["crew"] == 0 and VESSEL not in captain
    assert captain["life"][-1]["text"] == LINES[word]
    (memory,) = state.entities["vex"].attrs[REMEMBERS]
    assert memory["what"] == LINES[f"{word}_deed"] and not memory["good"]
    # Without a ship nobody waits at sea.
    state.campaign[CAPTAINS]["entrances"] = [_comes(day=1)]
    assert waiting(state, ["ann"], 1, DAY, LINES) is None


def test_what_the_story_already_remembers_is_not_remembered_twice(
    pack: SettingPack, rules: D20DR
) -> None:
    state, _ = _meet(pack, rules, _waits(_state(pack, rules), _comes()))
    told = {"what": "You burned her to the waterline.", "good": False, "at": state.clock}
    state.entities["vex"].attrs[REMEMBERS] = [{**told, "turn": 2}]
    state.entities[_vex(state)[VESSEL]["id"]].attrs["ship"]["sunk"] = True
    assert [m["what"] for m in _settled(rules, state).entities["vex"].attrs[REMEMBERS]] == [
        told["what"]
    ]


def test_nobody_waits_for_ever(pack: SettingPack, rules: D20DR) -> None:
    state = _waits(_state(pack, rules), _comes())
    assert waiting(state, ["ann"], 20, DAY, LINES) is not None
    assert waiting(state, ["ann"], 21, DAY, LINES) is None
    after = _apply(state, entrance_deltas(state, ["ann"], 21, DAY, LINES["enters"])[0])
    assert after.campaign[CAPTAINS]["entrances"] == []


def _asked(state: GameState, *rows: dict, sea: bool) -> tuple[GameState, list[str]]:
    text = json.dumps({"developments": rows})
    days = days_due(state, TODAY)
    deltas, bad = development_deltas(text, state, TODAY, days, state.party, sea)
    return _apply(state, deltas), [why for _, why in bad]


def test_the_game_master_can_send_one_captain_to_sea() -> None:
    comes = {"id": "ann", "place": AT_SEA, "why": "Wren owes her", "wants": "talk"}
    row = _row(touches="beach", comes=comes)
    state, bad = _asked(_shore(), row, sea=True)
    assert not bad and _record(state)["entrances"][0]["wants"] == "talk"
    second = _row(who="bob", others=[], touches="beach", comes={**comes, "id": "bob"})
    for change, sea, why in (
        ({}, False, "no ship to be met on"),
        ({"wants": "dance"}, True, "wants to fight or to talk"),
    ):
        _, bad = _asked(_shore(), {**row, "comes": {**comes, **change}}, sea=sea)
        assert len(bad) == 1 and why in bad[0]
    wreck = _row(touches="beach", comes=comes, changes=[{"id": "ann", "ship": 0}])
    assert "has no ship" in _asked(_shore(), wreck, sea=True)[1][0]
    state.campaign[CAPTAINS] |= {"day": TODAY - 3}
    state.campaign[CAPTAINS]["entrances"][0]["day"] = TODAY - 3
    assert "waits for them at sea already" in _asked(state, second, sea=True)[1][0]
    leaves = {"place": AT_SEA, "sign": "A burnt spar floats by."}
    bad = _asked(_shore(), _row(touches="beach", leaves=leaves), sea=True)[1]
    assert "listed place" in bad[0]
    slots: Callable[[bool], dict] = lambda sea: development_slots(  # noqa: E731
        _shore(), TODAY, 3, ["pc"], 20, DAY, "", "", sea
    )
    assert AT_SEA in slots(True)["sea"] and slots(False)["sea"] == ""


def test_a_campaign_meets_a_captain_and_the_game_master_hears_who(tmp_path: Path) -> None:
    sailing_saltreach(tmp_path / "settings" / "saltreach")
    shutil.copytree(ROOT / "rules" / "d20_dr-sample", tmp_path / "rules" / "sea")
    heard: list = []

    def providers(line: str) -> Providers:
        heard.append(fake_providers(line))
        return heard[-1]

    path = tmp_path / "c.sqlite3"
    game = CampaignSession.create(
        path,
        "d20_dr",
        "Ann",
        3,
        providers_factory=providers,
        setting_id="saltreach",
        rules_pack="sea",
        data_dir=tmp_path,
        start="own_ship",
    )
    _waits(game._state, _comes("talk"))
    order, clock = Order("thorn_landing"), game._state.clock
    voyage = game.voyage(order, clock)
    assert voyage.stop == "met" and "Vex" not in " ".join(voyage.lines)
    game.stop_ship(order, clock, voyage.track[-1][0])
    assert captains(game._state)["vex"][VESSEL]["at"] == game._state.clock
    view = game.sea_view()
    assert view is not None
    game.play_turn(view.tell)
    prompt = str(heard[-1].narrator.calls[-1].messages)
    assert "Vex (vex)" in prompt and "wants to talk" in prompt
    vex = game._state.entities["vex"].attrs[CAPTAIN]
    assert VESSEL in vex and _record(game._state)["entrances"] == []
