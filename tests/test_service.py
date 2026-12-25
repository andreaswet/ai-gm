"""Serving under a captain (D-382, issue #1226)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from charted import ROOT, sailing_saltreach
from test_meetings import pack, rules  # noqa: F401  (fixtures)
from test_sailing import _course, _sail, _state

from aigm.core import Entity, GameState
from aigm.dice import Dice
from aigm.pipeline.apply import _apply_checked
from aigm.pipeline.deeds import REMEMBERS
from aigm.ruleset import UNDER, Action
from aigm.rulesets.d20_dr import D20DR
from aigm.rulesets.d20_dr.berths import STORE_DAYS
from aigm.rulesets.d20_dr.prizes import panel
from aigm.rulesets.d20_dr.world.captains import (
    CAPTAIN,
    CAPTAINS,
    CREW,
    SERVICE,
    VESSEL,
    busy_captains,
    new_captain,
    record_of,
)
from aigm.rulesets.d20_dr.world.service import (
    SERVE,
    bound_deltas,
    seeking_brief,
    service_brief,
    service_deltas,
    service_lines,
    service_schema,
    service_upkeep,
    serving,
)
from aigm.session import CampaignSession, fake_providers
from aigm.session.sailing import Order
from aigm.session.settings import SettingPack

LINES = service_lines()
JOIN = {SERVE: {"do": "join", "captain": "vex"}}
LEAVE = {SERVE: {"do": "leave"}}


def _ashore(pack: SettingPack, rules: D20DR, score: int = 0, **more: object) -> GameState:  # noqa: F811
    """Ann and Moss without a ship in Gullhaven, and Vex, a captain who is there."""
    state = _state(pack, rules)
    del state.entities["gull"]
    for key in ("own_ship", "captain"):
        del state.entities["ann"].attrs[key]
    moss = rules.new_character({"name": "Moss"})
    state.entities["moss"] = Entity("moss", "character", moss)
    record, why = new_captain(
        {"ship": 2, "crew": 60, "temper": "bold", "ambition": "first", "silver": 100, **more}
    )
    assert why is None
    vex = {"name": "Vex", "home": "gullhaven", CAPTAIN: record}
    vex["relationship"] = {"score": score, "lost": 0, "last_help": None, "defining": False}
    state.add(Entity("vex", "character", vex))
    state.party = ["ann", "moss"]
    state.scene.location, state.scene.present = "gullhaven", ["ann", "moss", "vex"]
    state.campaign = {CAPTAINS: {"day": 0, "news": [], "entrances": []}}
    return state


def _lay(rules: D20DR, state: GameState, deltas: list) -> GameState:  # noqa: F811
    for delta in deltas:
        state = _apply_checked(rules, state, delta)
    return state


def _do(rules: D20DR, state: GameState, data: dict) -> tuple[GameState, str]:  # noqa: F811
    args = (data, state, rules, state.party, 1, Dice(seed=1), LINES)
    deltas, text = service_deltas(*args)
    return _lay(rules, state, deltas), text


def _kept_up(rules: D20DR, state: GameState) -> tuple[GameState, str]:  # noqa: F811
    deltas, text = service_upkeep(state, rules, state.party, 2, LINES)
    return _lay(rules, state, deltas), text


def _order(state: GameState, status: str = "accepted", place: str = "thorn_landing") -> GameState:
    row = {"giver": "vex", "asked": "Fetch it.", "goal": "Fetch the chest"}
    row |= {"reward": "a share", "steps": [], "status": status, "place": place}
    state.add(Entity("job_1", "job", row))
    return state


def _silver(state: GameState, eid: str) -> int:
    return state.entities[eid].attrs.get("coins", {}).get("silver", 0)


@pytest.fixture
def aboard(pack: SettingPack, rules: D20DR) -> GameState:  # noqa: F811
    state, text = _do(rules, _ashore(pack, rules), JOIN)
    assert "Vex takes the party on" in text
    return state


def test_signing_on_makes_the_party_hands_on_a_real_ship(rules: D20DR, aboard: GameState) -> None:  # noqa: F811
    service = serving(aboard)
    assert service is not None and service["captain"] == "vex"
    ship = aboard.entities[service["ship"]].attrs
    assert ship["label"].startswith("Vex's ") and ship["inside"] == "gullhaven"
    kind = rules.pack.ships[ship["ship"]["type"]]
    assert ship["ship"]["crew"] == round(kind.crew_max * 60 / CREW[2])
    assert ship[UNDER] == {"captain": "vex", "to": ["gullhaven"]}
    for hero in ("ann", "moss"):
        attrs = aboard.entities[hero].attrs
        assert attrs["own_ship"] == service["ship"] and attrs["captain"] is False
    assert aboard.entities["vex"].attrs[CAPTAIN][VESSEL]["id"] == service["ship"]
    # She has no days of her own now, and a hand counts for nobody among captains.
    assert busy_captains(aboard, ()) == {"vex"}
    assert rules.reckoned(aboard.to_json())[0] == 0
    brief = service_brief(aboard, LINES)
    assert "serves under Vex (vex)" in brief and "no order now" in brief and "$" not in brief


@pytest.mark.parametrize(
    ("score", "more", "says"),
    [
        (0, {"ship": 0, "crew": 0}, "they have no ship"),
        (-40, {}, "don't trust them"),
        (0, {"crew": CREW[2] - 1}, "every berth"),
    ],
)
def test_a_captain_says_no_with_a_reason(
    pack: SettingPack, rules: D20DR, score: int, more: dict, says: str  # noqa: F811
) -> None:  # fmt: skip
    state = _ashore(pack, rules, score, **more)
    after, text = _do(rules, state, JOIN)
    assert says in text and after.to_json() == state.to_json()


def test_only_who_has_no_ship_and_stands_before_a_captain_can_sign_on(
    pack: SettingPack, rules: D20DR  # noqa: F811
) -> None:  # fmt: skip
    state = _ashore(pack, rules)
    fields = service_schema(state, rules)[SERVE]["properties"]
    assert fields["captain"] == {"enum": ["vex"]}
    state.scene.present.remove("vex")
    assert service_schema(state, rules) == {} and _do(rules, state, JOIN)[1] == ""
    own = _state(pack, rules)
    own.add(state.entities["vex"])
    own.scene.present.append("vex")
    assert service_schema(own, rules) == {} and _do(rules, own, JOIN)[1] == ""


def test_a_party_that_looks_for_a_berth_finds_a_captain_of_the_port(
    pack: SettingPack, rules: D20DR  # noqa: F811
) -> None:  # fmt: skip
    state = _ashore(pack, rules)
    assert seeking_brief(state, rules, LINES["seeking"]) == ""  # she stands before them
    state.scene.present.remove("vex")
    state.add(Entity("inn", "place", {"name": "Inn", "scale": "area", "inside": "gullhaven"}))
    state.scene.location = "inn"
    assert "Vex (vex)" in seeking_brief(state, rules, LINES["seeking"])
    state.entities["vex"].attrs["home"] = "thorn_landing"
    assert seeking_brief(state, rules, LINES["seeking"]) == ""


def test_no_ship_lies_inland(pack: SettingPack, rules: D20DR) -> None:  # noqa: F811
    state = _ashore(pack, rules)
    state.entities["wood"] = Entity("wood", "place", {"name": "Wood", "scale": "region"})
    state.scene.location = "wood"
    after, text = _do(rules, state, JOIN)
    assert "no ship can lie here" in text and serving(after) is None


def test_the_ship_goes_where_an_order_leads_or_home(
    pack: SettingPack, rules: D20DR, aboard: GameState  # noqa: F811
) -> None:  # fmt: skip
    ship = serving(aboard)["ship"]
    aboard.scene.location = ship

    def steer(state: GameState) -> object:
        route = {"to": "thorn_landing", "course": _course(pack, rules, state, "thorn_landing")}
        action = Action("sail", "ann", {"to": "thorn_landing"}, route=route)
        return rules.resolve(action, state.to_json(), Dice(seed=1))

    refused = steer(aboard)
    assert not refused.success and "Vex has given no order" in refused.summary
    helm = rules.helm(aboard.to_json())
    assert "given no order" in helm.refusal and not helm.remedy
    assert dict(helm.facts)["May sail to"] == "nowhere until an order"
    elsewhere = aboard.copy()
    elsewhere.entities["vex"].attrs["home"] = "brine_rock"
    elsewhere.entities["brine_rock"] = Entity(
        "brine_rock", "place", {"name": "Brine Rock", "scale": "location"}
    )
    elsewhere = _lay(rules, elsewhere, bound_deltas(elsewhere))
    assert "Vex is captain and won't sail there" in steer(elsewhere).summary
    aboard = _lay(rules, _order(aboard), bound_deltas(aboard))
    assert aboard.entities[ship].attrs[UNDER]["to"] == ["thorn_landing", "gullhaven"]
    assert bound_deltas(aboard) == []
    assert steer(aboard).success
    facts = dict(rules.helm(aboard.to_json()).facts)
    assert facts["Captain"] == "Vex" and "," not in facts["May sail to"]  # not where she lies
    assert "has given them an order" in service_brief(aboard, LINES)


def test_the_captain_decides_about_ship_and_silver(rules: D20DR, aboard: GameState) -> None:  # noqa: F811
    for kind in ("sell_cargo", "hire_crew", "share_plunder", "take_command", "provision"):
        said = rules.resolve(Action(kind, "ann", {}), aboard.to_json(), Dice(seed=1))
        assert not said.success and "for Vex to decide" in said.summary


def test_a_hand_neither_commands_nor_sells_a_beaten_ship(rules: D20DR, aboard: GameState) -> None:  # noqa: F811
    ship = serving(aboard)["ship"]
    aboard.scene.location = "prize"
    block = {"type": "cog", "boarded": ship, "broken": True}
    aboard.add(Entity("prize", "place", {"name": "Prize", "scale": "area", "ship": block}))
    aboard.entities[ship].attrs["ship"]["boarded"] = "prize"
    buttons = {b.label: b for b in panel(aboard.to_json(), "ann", rules.pack).buttons}
    for label in ("Take command", "Bring her in"):
        assert not buttons[label].enabled and "for Vex to decide" in buttons[label].reason
    assert [*buttons][-1] == "Take command" and buttons["Cast off"].options == ()
    aboard.entities["vex"].attrs["dead"] = True
    dead = {b.label: b for b in panel(aboard.to_json(), "ann", rules.pack).buttons}
    assert "Vex is dead" in dead["Take command"].reason


def test_in_port_the_takings_are_shared(rules: D20DR, aboard: GameState) -> None:  # noqa: F811
    ship = serving(aboard)["ship"]
    block = aboard.entities[ship].attrs["ship"]
    crew = block["crew"]
    # Taken at sea: silver the heroes hold for the ship.
    before = {pc: _silver(aboard, pc) for pc in aboard.party}
    aboard.entities["ann"].attrs["coins"] = {"silver": before["ann"] + 1000}
    block |= {"unshared": 1000, "hp": 3, "food": 1}
    after, text = _do(rules, aboard, {})
    share = 1000 // (crew + 2 + 2)  # everyone aboard, and two for the captain
    assert _silver(after, "ann") == before["ann"] + share
    assert _silver(after, "moss") == before["moss"] + share
    kept = after.entities["vex"].attrs[CAPTAIN]["silver"]
    assert kept == 100 + 1000 - share * (crew + 2)
    assert f"each hero got {share}" in text
    now = after.entities[ship].attrs["ship"]
    assert now["shared_at"] == now["prize_at"] == after.clock and now["spirits"] == 0
    assert now["unshared"] == 0 and now["food"] == STORE_DAYS and now["hp"] > 3
    again, text = _do(rules, after, {})
    assert text == "" and again.to_json() == after.to_json()


@pytest.mark.parametrize("status", ["done", "failed", "dropped"])
def test_an_order_done_or_refused_is_remembered_once(
    rules: D20DR, aboard: GameState, status: str  # noqa: F811
) -> None:  # fmt: skip
    state, _ = _kept_up(rules, _order(aboard, status))
    good = status == "done"
    vex = state.entities["vex"].attrs
    (memory,) = vex[REMEMBERS]
    assert memory["good"] is good and "Fetch the chest" in memory["what"]
    assert (vex["relationship"]["score"] > 0) is good
    assert (serving(state)["done"], serving(state)["refused"]) == (good, not good)
    assert _kept_up(rules, state)[0].to_json() == state.to_json()


def test_leaving_with_nothing_open_is_a_parting(rules: D20DR, aboard: GameState) -> None:  # noqa: F811
    ship = serving(aboard)["ship"]
    aboard.scene.location = ship
    after, text = _do(rules, aboard, LEAVE)
    assert "nothing owed" in text and serving(after) is None
    assert after.scene.location == "gullhaven"
    assert after.entities["ann"].attrs["own_ship"] is None
    left = after.entities[ship].attrs
    assert UNDER not in left and "inside" not in left
    assert rules.helm(after.to_json()) is None
    # They can sign on again, and it is the same ship. What is settled is not counted again.
    again, text = _do(rules, _order(after, "done"), JOIN)
    assert "takes the party on" in text and serving(again)["ship"] == ship
    kept = _kept_up(rules, again)[0]
    assert serving(kept) == serving(again) and serving(kept)["done"] == 0
    assert REMEMBERS not in kept.entities["vex"].attrs


def test_the_captain_forgets_nothing_of_the_heroes(rules: D20DR, aboard: GameState) -> None:  # noqa: F811
    rows = [{"what": f"Deed {n}", "good": True, "at": 0, "turn": n} for n in range(9)]
    aboard.entities["vex"].attrs[REMEMBERS] = rows
    after = _kept_up(rules, _order(aboard, "done"))[0]
    kept = after.entities["vex"].attrs[REMEMBERS]
    assert kept[:9] == rows and "Fetch the chest" in kept[9]["what"]


def test_walking_out_on_an_order_is_desertion(rules: D20DR, aboard: GameState) -> None:  # noqa: F811
    after, text = _do(rules, _order(aboard), LEAVE)
    assert "desertion" in text and after.entities["job_1"].attrs["status"] == "failed"
    vex = after.entities["vex"].attrs
    assert vex["relationship"]["score"] < -50
    assert vex[REMEMBERS][-1]["what"] == LINES["deserted_deed"]
    vex["relationship"]["score"] = 40
    assert "won't have the party aboard again" in _do(rules, after, JOIN)[1]


def test_nobody_leaves_at_sea_and_a_dead_captains_ship_still_gets_home(
    pack: SettingPack, rules: D20DR, aboard: GameState  # noqa: F811
) -> None:  # fmt: skip
    state = _lay(rules, _order(aboard), [])
    state = _lay(rules, state, bound_deltas(state))
    state.scene.location = serving(state)["ship"]
    held = _course(pack, rules, state, "thorn_landing")
    state, _ = _sail(rules, state, held, until=state.clock + 7200)
    assert service_schema(state, rules) == {} and _do(rules, state, LEAVE)[1] == ""
    state.entities["vex"].attrs["dead"] = True
    state, text = _kept_up(rules, state)
    assert serving(state) is not None and text == ""
    assert "gullhaven" in state.entities[state.scene.location].attrs[UNDER]["to"]
    assert "is dead" in service_brief(state, LINES)


def test_the_service_ends_with_the_captain_in_port_or_with_the_ship(
    rules: D20DR, aboard: GameState  # noqa: F811
) -> None:  # fmt: skip
    ship = serving(aboard)["ship"]
    dead = aboard.copy()
    dead.entities["vex"].attrs["dead"] = True
    after, text = _kept_up(rules, dead)
    assert serving(after) is None and "service is over" in text
    aboard.entities[ship].attrs["ship"]["sunk"] = True
    after, text = _kept_up(rules, aboard)
    assert serving(after) is None and "The ship is lost" in text
    vex = after.entities["vex"].attrs[CAPTAIN]
    assert vex["ship"] == vex["crew"] == 0 and VESSEL not in vex


def test_a_campaign_can_be_played_under_a_captain(tmp_path: Path) -> None:
    sailing_saltreach(tmp_path / "settings" / "saltreach")
    shutil.copytree(ROOT / "rules" / "d20_dr-sample", tmp_path / "rules" / "sea")
    heard: list = []

    def providers(line: str):
        heard.append(fake_providers(line))
        return heard[-1]

    game = CampaignSession.create(
        tmp_path / "c.sqlite3", "d20_dr", "Ann", 3, providers_factory=providers,
        setting_id="saltreach", rules_pack="sea", data_dir=tmp_path,
    )  # fmt: skip
    state = game._state
    record, _ = new_captain({"ship": 2, "crew": 60, "temper": "bold", "ambition": "first"})
    vex = {"name": "Vex", "home": "gullhaven", CAPTAIN: record}
    state.add(Entity("vex", "character", vex))
    state.scene.location = "gullhaven"
    state.scene.present.append("vex")
    state.campaign = {**(state.campaign or {}), CAPTAINS: {"day": 0, "news": []}}
    assert game.sea_view() is None
    deltas, _ = service_deltas(
        JOIN, state, game.ruleset, state.pcs(game._player_id), 1, Dice(seed=1), LINES
    )
    state = _lay(game.ruleset, _order(_lay(game.ruleset, state, deltas)), [])
    game._state = _lay(game.ruleset, state, bound_deltas(state))
    game._state.scene.location = serving(game._state)["ship"]
    view = game.sea_view()
    assert view is not None and view.ports == ("thorn_landing",) and view.others == ()
    assert view.facts[0] == ("Captain", "Vex")
    clock = game._state.clock
    with pytest.raises(ValueError, match="Vex is captain"):
        game.voyage(Order(None, via=((50.0, 50.0),)), clock)
    game._state.scene.present.remove("vex")
    voyage = game.voyage(Order("thorn_landing"), clock)
    game.stop_ship(Order("thorn_landing"), clock, voyage.track[-1][0])
    assert "vex" in game._state.scene.present  # she sails along, and is in the story
    game.play_turn("I look out over the rail.")
    assert "serves under Vex (vex)" in str(heard[-1].narrator.calls[-1].messages)
    assert record_of(game._state)[SERVICE]["captain"] == "vex"
    assert json.dumps(game._state.to_json())
