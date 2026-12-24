"""Journeys by the shift (issue #373, D-097)."""

from __future__ import annotations

import copy
import json
import shutil
import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest
from test_foe_morale import RS, Scripted

from aigm.core import CLOCK_TARGET, Entity, GameState, Scene
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.ruleset import Action, IntentError
from aigm.rulesets.d20 import DAY, SHIFT, journey
from aigm.session import CampaignSession, fake_providers


def _state(clock: int = 0, **wren: object) -> dict:
    pc = {"kind": "character", **RS.new_character({"name": "Wren"}), **wren}
    return {
        "entities": {"p": pc},
        "scene": {"location": None, "present": ["p"], "summary": ""},
        "party": ["p"],
        "clock": clock,
    }


def _go(state: dict, dice: Dice, rules=RS, **params: object):
    params.setdefault("terrain", "road")
    return rules.resolve(Action("travel", "p", params), state, dice)


def _set(result, path: str, eid: str = "p") -> object:
    return [d.value for d in result.deltas if d.target == eid and d.path == path][-1]


def _start(**more: object) -> dict:
    return {"to": "Fenmouth", "km": 50, "reason": "two days' walk on the chart", **more}


def test_a_road_shift_covers_the_foot_distance_and_takes_a_shift() -> None:
    result = _go(_state(), Scripted(4), **_start())
    assert result.details["km"] == 12 and result.details["slip"] == [["Encounter die", "4 on d6"]]
    assert _set(result, journey.JOURNEY) == {"to": "Fenmouth", "km": 50, "done": 12, "lost": False}
    assert [d.value for d in result.deltas if d.target == CLOCK_TARGET] == [SHIFT]
    assert "38 km to go" in result.summary


def test_a_new_journey_needs_a_place_a_distance_and_a_reason() -> None:
    with pytest.raises(IntentError, match="where the journey goes"):
        _go(_state(), Dice(1))
    with pytest.raises(IntentError, match="say why"):
        _go(_state(), Dice(1), to="Fenmouth", km=5)


def test_riding_needs_a_seat_for_everyone_and_goes_twice_as_far() -> None:
    with pytest.raises(IntentError, match="enough mounts"):
        _go(_state(), Dice(1), mounted=True, **_start())
    riding = _go(_state(items={"Pony": 1}), Dice(1), mounted=True, **_start())
    assert riding.details["km"] == 24
    with pytest.raises(IntentError, match="enough mounts"):
        _go(_state(items={"Mule": 1}), Dice(1), mounted=True, **_start())


def test_slow_ground_and_a_long_stop_cut_the_distance() -> None:
    assert _go(_state(), Scripted(5, 5), terrain="reeds", **_start()).details["km"] == 6
    assert _go(_state(), Dice(1), long_stop=True, **_start()).details["km"] == 6


def test_a_third_shift_is_a_forced_march_and_a_fourth_never() -> None:
    day = {"day": 0, "shifts": 2}
    with pytest.raises(IntentError, match="forced march"):
        _go(_state(travelled=day), Dice(1), **_start())
    forced = _go(_state(travelled=day), Dice(1), forced=True, **_start())
    assert "worn" in _set(forced, "conditions")
    with pytest.raises(IntentError, match="too worn"):
        _go(_state(travelled=day, conditions=["worn"]), Dice(1), forced=True, **_start())
    with pytest.raises(IntentError, match="more than 3"):
        _go(_state(travelled={"day": 0, "shifts": 3}), Dice(1), forced=True, **_start())
    tomorrow = _go(_state(DAY, travelled=day), Dice(1), **_start())
    assert _set(tomorrow, journey.TRAVELLED) == {"day": 1, "shifts": 1}


def test_weapons_are_put_away_for_the_march() -> None:
    result = _go(_state(weapon="Sword", at_hand=[]), Dice(1), **_start())
    assert _set(result, "weapon") is None and _set(result, "at_hand") == ["Sword"]


def test_pathfinding_gets_a_bane_without_a_chart_and_a_boon_with_a_far_glass() -> None:
    bare = _go(_state(), Scripted(5, 5), terrain="open", **_start())
    assert ["Bane", "no Chart"] in bare.details["slip"]
    kit = _go(_state(items={"Chart": 1, "Far-glass": 1}), Scripted(5, 5), terrain="bog", **_start())
    assert ["Boon", "Far-glass"] in kit.details["slip"] and ["Bane", "hard terrain"] in kit.details[
        "slip"
    ]


def test_a_pathfinder_who_stays_behind_leaves_the_hero_to_find_the_way() -> None:
    # A ferryman named as the pathfinder is not travelling: the hero leads (#874).
    result = _go(_state(), Scripted(5, 5), terrain="open", pathfinder="osk", **_start())
    assert ["Wren", "Tracking 5 against 12"] in result.details["slip"]
    assert "12 km covered" in result.summary


def test_a_natural_success_doubles_the_distance() -> None:
    result = _go(_state(items={"Chart": 1}), Scripted(1), terrain="open", **_start())
    assert result.details["km"] == 24 and "shortcut" in result.summary


def _mishap(row: int, *rolls: int, **wren: object):
    """Fail pathfinding (20) and roll mishap ``row``, then ``rolls``."""
    wren.setdefault("items", {"Chart": 1})
    return _go(_state(**wren), Scripted(20, row, *rolls), terrain="open", **_start())


def test_mist_halves_and_circles_lose_the_shift_and_maybe_the_next() -> None:
    assert _mishap(1).details["km"] == 6
    lost = _mishap(2, 20)
    assert lost.details["km"] == 0 and _set(lost, journey.JOURNEY)["lost"] is True
    state = _state(
        items={"Chart": 1}, journey={"to": "Fenmouth", "km": 50, "done": 0, "lost": True}
    )
    found = _go(state, Scripted(3), terrain="open")
    assert found.details["km"] == 0 and _set(found, journey.JOURNEY)["lost"] is False


def test_a_ditch_stops_those_who_fail_even_with_help() -> None:
    blocked = _mishap(3, 20)
    assert blocked.details["km"] == 0


def test_midges_spare_those_with_oilskins() -> None:
    assert "glum" in _set(_mishap(4), "conditions")
    assert not any(
        d.path == "conditions" for d in _mishap(4, items={"Chart": 1, "Oilskin": 1}).deltas
    )


def test_a_turned_foot_hurts_less_in_hobnails() -> None:
    hurt = _mishap(5, 1, 4)  # one traveller, 4 damage
    full = _state()["entities"]["p"]["hp"]
    assert _set(hurt, "hp") == full - 4
    shod = _go(
        _state(items={"Chart": 1, "Hobnails": 1}), Scripted(20, 5, 1, 4), terrain="open", **_start()
    )
    assert _set(shod, "hp") == full - 2


def test_thorns_turn_a_coat_to_tatters_and_a_snapped_strap_loses_an_item() -> None:
    torn = _mishap(6, 1, items={"Chart": 1, "Fine coat": 1})
    assert _set(torn, "items") == {"Chart": 1, "Tatters": 1}
    dropped = _mishap(7, 1, 2, items={"Chart": 1, "Rope": 2})
    assert _set(dropped, "items") == {"Chart": 1, "Rope": 1}


def test_sinking_mud_takes_conditions_until_free_or_gone() -> None:
    free = _mishap(8, 20, 3)
    assert len(_set(free, "conditions")) == 1
    every = list(RS.pack.conditions)
    state = _state(items={"Chart": 1}, conditions=every)  # every roll has a bane: two dice
    gone = _go(state, Scripted(20, 20, 8, 20, 20), terrain="open", **_start())
    assert _set(gone, "dead") is True


def test_reaching_the_end_clears_the_journey() -> None:
    near = {"to": "Fenmouth", "km": 50, "done": 45, "lost": False}
    result = _go(_state(journey=near), Dice(1))
    assert result.details["arrived"] == "Fenmouth" and _set(result, journey.JOURNEY) is None


def test_the_same_seed_gives_the_same_shift() -> None:
    assert _go(_state(), Dice(9), terrain="bog", **_start()) == _go(
        _state(), Dice(9), terrain="bog", **_start()
    )


def test_mounts_and_pulled_vehicles_carry_more() -> None:
    char = _state(items={"Mule": 1, "Barrow": 1})["entities"]["p"]
    assert journey.mount_carry(RS.pack.mounts, char) == 14
    assert journey.mount_carry(RS.pack.mounts, {"items": {"Barrow": 1}}) == 0


def test_one_who_gets_over_the_ditch_helps_the_other() -> None:
    state = _state(items={"Chart": 1})
    state["entities"]["q"] = {"kind": "character", **RS.new_character({"name": "Ash"})}
    state["party"].append("q")
    state["scene"]["present"].append("q")
    stuck = _go(state, Scripted(20, 3, 3, 20, 20, 20), terrain="open", **_start())
    assert "help the others" in stuck.summary and stuck.details["km"] == 0
    over = _go(state, Scripted(20, 3, 3, 20, 20, 2), terrain="open", **_start())
    assert over.details["km"] == 12
    assert _set(over, journey.JOURNEY, "q")["done"] == 12


def test_each_shift_rolls_for_an_encounter_and_a_one_asks_the_gm_for_one() -> None:
    quiet = _go(_state(), Scripted(2), **_start())
    assert "encounter" not in quiet.summary and "encounter" not in quiet.details
    met = _go(_state(), Scripted(1), **_start())
    assert met.details["encounter"] is True
    assert "A random encounter on the way" in met.summary and "bestiary" in met.summary


def test_the_encounter_die_comes_from_the_pack() -> None:
    assert journey.read({**_raw(), "encounter": 8}, SKILLS, CONDITIONS).encounter == 8
    assert journey.read(_raw(), SKILLS, CONDITIONS).encounter is None
    with pytest.raises(ValueError, match="encounter"):
        journey.read({**_raw(), "encounter": 1}, SKILLS, CONDITIONS)


def test_the_pack_can_widen_the_encounter_faces_to_the_books_odds() -> None:
    raw = {**_raw(), "encounter": 12, "encounter_on": 6}
    assert journey.read(raw, SKILLS, CONDITIONS).encounter_on == 6
    assert journey.read(_raw(), SKILLS, CONDITIONS).encounter_on == 1
    for bad in (0, 12, "6"):
        with pytest.raises(ValueError, match="encounter_on"):
            journey.read({**raw, "encounter_on": bad}, SKILLS, CONDITIONS)
    rules = copy.copy(RS)
    assert RS.pack.journey is not None
    rule = replace(RS.pack.journey, encounter=12, encounter_on=6)
    rules.pack = replace(RS.pack, journey=rule)
    assert _go(_state(), Scripted(6), rules=rules, **_start()).details["encounter"] is True
    assert "encounter" not in _go(_state(), Scripted(7), rules=rules, **_start()).details


SKILLS = {"Tracking": "WIS"}
CONDITIONS = {"worn": "STR"}


def _raw() -> dict:
    return {
        "skill": "Tracking",
        "km": 12,
        "mounted_km": 24,
        "shifts": 2,
        "most": 3,
        "forced": "worn",
        "terrain": {"road": {"path": True}},
        "mishaps": [{"text": "Mist"}],
    }


def _at_the_pass() -> dict:
    state = _state()
    state["entities"].update(
        pass_={"kind": "place", "name": "Drakmar Pass"},
        outskirt={"kind": "place", "name": "Outskirt"},
        drigel={"kind": "character", "name": "Drigel"},
    )
    state["scene"].update(location="pass_", present=["p", "drigel"])
    return state


def test_arriving_at_a_known_place_moves_the_party_there() -> None:
    """Code moves the party on arrival, not the extractor (#560, golden rule 7)."""
    state = _at_the_pass()
    start = _go(state, Dice(1), to="outskirt", km=50, reason="two days down the road")
    assert start.summary.startswith("Wren sets out for Outskirt, 50 km away")
    assert _set(start, journey.JOURNEY)["place"] == "outskirt"
    assert not [d for d in start.deltas if d.target == "@scene"]

    by_name = {"to": "Outskirt", "km": 10, "done": 0, "lost": False, "place": "outskirt"}
    state["entities"]["p"]["journey"] = by_name
    arrived = _go(state, Dice(1))
    scene = [(d.op, d.path, d.value) for d in arrived.deltas if d.target == "@scene"]
    assert scene == [("set", "location", "outskirt"), ("remove", "present", "drigel")]
    assert "They reach Outskirt" in arrived.summary


def test_a_companion_told_to_stay_is_no_traveller() -> None:
    state = _at_the_pass()
    state["entities"]["drigel"]["companion"] = True
    assert journey.travellers(state, "p") == ["p", "drigel"]
    state["entities"]["drigel"]["stays"] = "pass_"  # so needs no mount and carries nothing
    assert journey.travellers(state, "p") == ["p"]


def test_a_companion_called_along_counts_for_the_whole_journey() -> None:
    state = _at_the_pass()
    state["entities"]["drigel"].update(RS.new_character({"name": "Drigel"}))
    state["entities"]["drigel"].update(companion=True, stays="pass_")
    trip = {"to": "outskirt", "km": 10, "reason": "down the road", "mounted": True}
    state["entities"]["p"]["items"] = {"Pony": 1}
    alone = _go(state, Dice(1), **trip)
    assert alone.details["travellers"] == ["p"]
    with pytest.raises(IntentError, match="enough mounts"):
        _go(state, Dice(1), called=["drigel"], **trip)
    on_foot = _go(state, Dice(1), called=["drigel", "nobody"], **{**trip, "mounted": False})
    assert on_foot.details["travellers"] == ["p", "drigel"]
    assert _set(on_foot, "stays", "drigel") is None
    assert _set(on_foot, "travelled", "drigel") == _set(on_foot, "travelled")
    assert not [d for d in on_foot.deltas if d.path == "present"]


def test_a_companion_told_to_wait_as_the_party_leaves_is_no_traveller() -> None:
    state = _at_the_pass()
    state["entities"]["drigel"].update(RS.new_character({"name": "Drigel"}), companion=True)
    state["entities"]["p"]["items"] = {"Pony": 1}
    trip = {"to": "outskirt", "km": 10, "reason": "down the road", "mounted": True}
    with pytest.raises(IntentError, match="enough mounts"):
        _go(state, Dice(1), **trip)
    gone = _go(state, Dice(1), staying=["drigel", "p"], **trip)
    assert gone.details["travellers"] == ["p"]
    mine = [(d.path, d.value) for d in gone.deltas if d.target == "drigel"]
    assert mine == [("stays", "pass_")]
    assert [d.value for d in gone.deltas if d.path == "present"] == ["drigel"]


def test_a_place_named_by_its_name_is_found_and_an_unknown_one_stays_a_name() -> None:
    state = _at_the_pass()
    found = _go(state, Dice(1), to="outskirt ", km=50, reason="near")
    assert _set(found, journey.JOURNEY)["place"] == "outskirt"
    named = _go(_at_the_pass(), Dice(1), to="OUTSKIRT", km=50, reason="near")
    assert _set(named, journey.JOURNEY)["place"] == "outskirt"
    unknown = _go(_at_the_pass(), Dice(1), to="Far Away", km=50, reason="far")
    assert "place" not in _set(unknown, journey.JOURNEY)


def test_an_unfinished_or_lost_journey_leaves_the_party_where_it_is() -> None:
    state = _at_the_pass()
    state["entities"]["p"]["journey"] = {
        "to": "Outskirt",
        "km": 50,
        "done": 0,
        "lost": False,
        "place": "outskirt",
    }
    assert not [d for d in _go(state, Dice(1)).deltas if d.target == "@scene"]
    state["entities"]["p"]["journey"] = {
        "to": "Outskirt",
        "km": 1,
        "done": 0,
        "lost": True,
        "place": "outskirt",
    }
    lost = _go(state, Scripted(20, 4))
    assert not [d for d in lost.deltas if d.target == "@scene"]


def _journey_session(tmp_path: Path, providers=fake_providers) -> CampaignSession:
    data = tmp_path / "data"
    shutil.copytree(
        Path(__file__).parents[1] / "playtests" / "rules" / "sample", data / "rules" / "sample"
    )
    path = tmp_path / "c.sqlite3"
    CampaignSession.create(
        path, "d20", "Wren", 3, providers_factory=providers, rules_pack="sample", data_dir=data
    )
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"].update(
            pass_={"kind": "place", "name": "Drakmar Pass"},
            outskirt={"kind": "place", "name": "Outskirt"},
            drigel={"kind": "character", "name": "Drigel"},
            bo={"kind": "character", "name": "Bo", "companion": True},
        )
        state["scene"].update(location="pass_", present=["player", "drigel", "bo"])
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    return CampaignSession.open(path, providers_factory=providers, data_dir=data)


TRIP = '{"kind":"travel","params":{"to":"outskirt","km":5,"reason":"near","terrain":"road"}}'


def test_a_finished_journey_moves_the_saved_scene_with_no_extractor(tmp_path: Path) -> None:
    session = _journey_session(tmp_path)
    view = session.play_turn(TRIP)
    assert view.outcome and "They reach Outskirt" in view.outcome
    assert session._state.scene.location == "outskirt"
    assert session._state.scene.present == ["player", "bo"]  # Drigel stays behind


def test_the_extractor_does_not_leave_a_travelling_companion_behind(tmp_path: Path) -> None:
    scene = {"location": "outskirt", "came_along": [], "arrived": []}

    def providers(text: str) -> Providers:
        usage = Usage(0, 0, 0)
        return Providers(
            FakeProvider([Completion(text, usage)]),
            FakeProvider([Completion("You arrive.", usage)]),
            FakeProvider([Completion(json.dumps({"deltas": [], "scene": scene}), usage)]),
        )

    session = _journey_session(tmp_path, providers)
    session.play_turn(TRIP)
    assert session._state.scene.location == "outskirt"
    assert session._state.scene.present == ["player", "bo"]


def test_a_second_journey_starts_from_where_a_gated_first_one_left_the_party() -> None:
    """A lead's move to a shut place doesn't count for the next character either (#560)."""
    state = GameState()
    for eid in ("pc", "pc2", "pc3"):
        sheet = {**RS.new_character({"name": eid.upper()}), "hp": 10, "max_hp": 10}
        state.entities[eid] = Entity(eid, "character", sheet)
    for eid in ("gate", "home", "open_"):
        state.entities[eid] = Entity(eid, "place", {"name": eid})
    state.entities["npc"] = Entity("npc", "character", {"name": "Drigel"})
    state.scene = Scene(location="home", present=["pc", "pc2", "pc3", "npc"])
    state.party = ["pc", "pc2", "pc3"]
    trip = {"km": 5, "reason": "near", "terrain": "road"}
    intent = {
        "kind": "travel",
        "actor": "pc",
        "params": {"to": "gate", **trip},
        "also": [
            {"kind": "travel", "actor": "pc2", "params": {"to": "open_", **trip}},
            {"kind": "test", "actor": "pc3", "params": {"skill": "Sneaking"}},
        ],
    }
    usage = Usage(0, 0, 0)
    providers = Providers(
        FakeProvider([Completion(json.dumps(intent), usage)]),
        FakeProvider([Completion("You go.", usage)]),
        FakeProvider([Completion('{"deltas": []}', usage)]),
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
        pipeline.gates = {"gate": {"crown piece": 3}}
        after = pipeline.run("We set off.", state, 1).state
    assert after.scene.location == "open_"
    assert "npc" not in after.scene.present


def test_a_mishap_ending_in_a_full_stop_gives_no_double_period() -> None:
    """Issue #565: "walks in circles.." in the journey line."""
    rules = copy.copy(RS)
    rule = RS.pack.journey
    assert rule is not None
    texts = [replace(m, text=m.text + ".") for m in rule.mishaps]
    rules.pack = replace(RS.pack, journey=replace(rule, mishaps=tuple(texts)))
    state = _state(items={"Chart": 1})
    lost = _go(state, Scripted(20, 2, 20), rules=rules, terrain="open", **_start())
    assert "Going round in circles" in lost.summary and ".." not in lost.summary


def _map() -> dict:
    """Two sites on the map, one with a dock inside it, and a made-up place off the map."""
    state = _state()
    state["entities"].update(
        {
            "vale": {"kind": "place", "name": "Vale", "scale": "region"},
            "ford": {"kind": "place", "name": "Ford", "scale": "location", "inside": "vale"},
            "mill": {"kind": "place", "name": "Mill", "scale": "location", "inside": "vale"},
            "dock": {"kind": "place", "name": "Dock", "scale": "area", "inside": "ford"},
            "hut": {"kind": "place", "name": "Hut", "scale": "location", "inside": "vale"},
        }
    )
    state["entities"]["ford"]["position"] = {"x": 10, "y": 10}
    state["entities"]["mill"]["position"] = {"x": 60, "y": 40}
    state["scene"]["location"] = "ford"
    return state


def test_another_site_on_the_map_is_a_journey_away() -> None:
    """#822: the narration alone can't take the party to another site on the map."""
    state = _map()
    assert "Mill is another site" in (RS.departure_refusal(state, state, ["p"], "mill") or "")
    assert RS.departure_refusal(state, state, ["p"], "dock") is None  # inside the same site
    assert RS.departure_refusal(state, state, ["p"], "hut") is None  # not on the map
    later = {**state, "clock": state["clock"] + SHIFT}  # a cut in the story passed time
    assert RS.departure_refusal(state, later, ["p"], "mill") is None
    at_dock = {**state, "scene": {**state["scene"], "location": "dock"}}
    assert RS.departure_refusal(at_dock, at_dock, ["p"], "mill") is not None
    rules = copy.copy(RS)
    rules.pack = replace(RS.pack, journey=None)  # a pack without journeys moves as before
    assert rules.departure_refusal(state, state, ["p"], "mill") is None


def test_a_narrated_arrival_at_another_town_is_refused(tmp_path: Path) -> None:
    """#822: a freeform turn whose narration crosses the map leaves the party where it was."""
    playtests = Path(__file__).resolve().parents[1] / "playtests"
    data = tmp_path / "data"
    shutil.copytree(playtests / "rules" / "sample", data / "rules" / "sample")
    shutil.copytree(playtests / "settings" / "brackenreach", data / "settings" / "brackenreach")

    def providers(text: str) -> Providers:
        usage = Usage(0, 0, 0)
        extracted = {"deltas": [], "scene": {"location": "reedcross", "came_along": []}}
        return Providers(
            FakeProvider([Completion('{"kind":"freeform"}', usage)]),
            FakeProvider([Completion("You arrive in Reedcross.", usage)]),
            FakeProvider([Completion(json.dumps(extracted), usage)]),
        )

    session = CampaignSession.create(
        tmp_path / "c.sqlite3",
        "d20",
        "Wren",
        4,
        providers_factory=providers,
        rules_pack="sample",
        setting_id="brackenreach",
        data_dir=data,
    )
    session.play_turn("I go to Reedcross")
    assert session._state.scene.location == "alderbank"


def test_a_party_part_way_along_is_under_way() -> None:
    assert RS.under_way(_state()) is False
    assert RS.under_way(_state(journey={"to": "Fenmouth", "km": 50, "done": 12})) is True
    assert RS.under_way(_state(journey=None)) is False


def test_a_walk_inside_the_same_site_is_no_journey() -> None:
    """#842: forge to ferry dock inside one village moves the party with no shift of travel,
    game time or encounter roll; another site is still a journey."""
    state = _state(travelled={"day": 0, "shifts": 2})
    town = {"kind": "place", "name": "Alderbank", "scale": "location", "position": [0, 0]}
    state["entities"].update(
        alderbank=town,
        forge={"kind": "place", "name": "the forge", "inside": "alderbank"},
        landing={"kind": "place", "name": "East Landing", "inside": "alderbank"},
        reedcross={**town, "name": "Reedcross", "position": [1, 0]},
    )
    state["scene"]["location"] = "forge"
    walk = _go(state, Dice(1), to="East Landing", km=1, reason="down the lane")
    assert walk.summary == "Wren walks to East Landing, inside Alderbank: no journey"
    paths = {d.path: d.value for d in walk.deltas}
    assert paths["location"] == "landing" and journey.TRAVELLED not in paths
    assert not [d for d in walk.deltas if d.target == CLOCK_TARGET] and not walk.details["slip"]
    with pytest.raises(IntentError, match="forced march"):
        _go(state, Dice(1), to="Reedcross", km=1, reason="over the river")
    # Codex on PR 894: a load too heavy still holds them on a short walk.
    laden = copy.deepcopy(state)
    laden["entities"]["p"]["items"] = {"Iron anvil": 3}
    stuck = _go(laden, Scripted(20), to="East Landing", km=1, reason="down the lane")
    assert not stuck.success and "location" not in {d.path for d in stuck.deltas}
    # Codex on PR 894: under way, the scene's place is where the journey began.
    state["entities"]["p"][journey.JOURNEY] = {"to": "Reedcross", "km": 30, "done": 12}
    state["entities"]["p"][journey.TRAVELLED] = {"day": 0, "shifts": 1}
    back = _go(state, Dice(1), to="East Landing", km=1, reason="turn back")
    assert "sets out for East Landing" in back.summary
