"""Sailing freely on a map with a chart (D-238): courses, voyages, stopping and saving."""

import copy
import json
import random
import re
import shutil
from collections.abc import Iterable
from dataclasses import replace
from itertools import pairwise, product
from pathlib import Path

import pytest
from charted import ROOT, charted_saltreach, sail_in_sight, sailing_saltreach
from fastapi.testclient import TestClient
from httpx import Response

from aigm.core import Entity, Event, GameState, apply_delta
from aigm.core.state import Scene
from aigm.core.terrain import Terrain, distance
from aigm.dice import Dice
from aigm.llm import load_fragment as engine_fragment
from aigm.llm.fake import FakeProvider
from aigm.memory import MemoryStore
from aigm.pipeline.apply import _apply_checked
from aigm.pipeline.charts import here_on_map, map_brief, with_route
from aigm.pipeline.pace import held_days
from aigm.pipeline.render import _render_scene
from aigm.pipeline.stays import held_deltas
from aigm.pipeline.turn import Providers, TurnPipeline, TurnPrompts, replay
from aigm.ruleset import Action, IntentError, Resolution, StateDelta
from aigm.rulesets.d20_dr import D20DR, weather, with_rules_pack
from aigm.rulesets.d20_dr.prompts import load_fragment
from aigm.rulesets.d20_dr.sea import _meetings
from aigm.rulesets.d20_dr.sheet import DAY, HOUR
from aigm.rulesets.d20_dr.world.passages import (
    berth,
    chase,
    course,
    helm_of,
    passages_brief,
    ship_spot,
    with_waters,
    with_way,
)
from aigm.session import CampaignSession, fake_providers
from aigm.session.campaign import use_setting
from aigm.session.sailing import Order
from aigm.session.settings import SettingPack, SettingPackError
from aigm.web import create_app

RULES = ROOT / "rules" / "d20_dr-sample"
CHARTS: dict[str, Terrain] = {}  # of the pack below, by map
SHIPS = ("trader", "fishers", "pilgrims", "patrol")  # the sample meetings that lie miles off
COG = 3 * 50  # the sample ship's speed in hexes, and the book's 50 miles a hex


@pytest.fixture(scope="module")
def pack(tmp_path_factory: pytest.TempPathFactory) -> SettingPack:
    pack = charted_saltreach(tmp_path_factory.mktemp("sea") / "saltreach")
    assert pack.atlas is not None
    CHARTS.update((m.id, m.terrain) for m in pack.atlas.maps.values() if m.terrain)
    return pack


@pytest.fixture(scope="module")
def rules() -> D20DR:
    return with_rules_pack(RULES)


def _state(pack: SettingPack, rules: D20DR, clock: int = 0, **ship: object) -> GameState:
    entities = {p.id: Entity(p.id, p.kind, dict(p.attrs)) for p in pack.places}
    ann = {**rules.new_character({"name": "Ann"}), "own_ship": "gull", "captain": True}
    entities["ann"] = Entity("ann", "character", ann)
    entities["gull"] = Entity(
        "gull",
        "place",
        {
            "name": "The Gull",
            "scale": "area",
            "inside": "gullhaven",
            "ship": {"type": "cog", "food": 90, "water": 90, "rum": 90, **ship},
        },
    )
    scene = Scene(location="gull", present=["ann"])
    return GameState(entities=entities, scene=scene, party=["ann"], clock=clock, turn=1)


def _course(pack: SettingPack, rules: D20DR, state: GameState, to: str | None, *points):
    helm = helm_of(rules, state, pack.atlas)
    assert helm is not None and pack.atlas is not None
    return course(state, pack.atlas, helm, to, points)


def _sail(rules: D20DR, state: GameState, held: dict, seed: int = 5, until: int | None = None):
    done = rules.sail(state.to_json(), held, CHARTS[held["map"]], seed, until)
    for delta in done.resolution.deltas:
        state = _apply_checked(rules, state, delta)
    assert state.clock == done.clock
    return state, done


def _let_go(state: GameState) -> GameState:
    """The ships alongside no longer hunt the party (D-298)."""
    for entity in state.entities.values():
        entity.attrs.pop("hunting", None)
    return state


def _calm(seed: int, rules: D20DR) -> D20DR:
    """The same rules with no encounter die."""
    assert rules.pack.sea is not None
    return D20DR(replace(rules.pack, sea=replace(rules.pack.sea, encounter=0)))


def test_a_voyage_takes_the_books_time_and_ends_in_port(pack: SettingPack, rules: D20DR) -> None:
    rules = _calm(0, rules)
    state = _state(pack, rules)
    held = _course(pack, rules, state, "thorn_landing")
    assert held is not None and len(held["way"]) > 2  # round the reef
    way = [tuple(p) for p in held["way"]]
    miles = sum(map(distance, way, way[1:])) / 16093.44
    assert 100 < miles < 200
    after, done = _sail(rules, state, held)
    assert done.stop == "arrived"
    # Never faster than the ship's speed; an hour or more slower while it heads east.
    assert miles / COG < done.clock / DAY <= miles / (COG - 50) + 0.01
    gull = after.entities["gull"].attrs
    assert gull["inside"] == "thorn_landing" and "at" not in gull
    assert gull["ship"]["course"] is None
    assert done.resolution.summary == f"The Gull reaches Thorn Landing after {round(miles)} miles"
    sea = pack.atlas.maps["isles"].terrain  # type: ignore[union-attr]
    assert sea is not None and all(sea.is_water((x, y)) for _, x, y in done.track)


def test_the_landing_party_comes_aboard_when_the_ship_sails(
    pack: SettingPack, rules: D20DR
) -> None:
    state = _state(pack, rules, crew=6, ashore=3)
    held = _course(pack, rules, state, "thorn_landing")
    out, _ = _sail(rules, state, held, until=state.clock + HOUR)
    ship = out.entities["gull"].attrs["ship"]
    assert (ship["ashore"], ship["crew"]) == (0, 6)


def test_the_way_east_is_slower_than_the_way_back(pack: SettingPack, rules: D20DR) -> None:
    rules = _calm(0, rules)
    there = _sail(rules, s := _state(pack, rules), _course(pack, rules, s, "thorn_landing"))[0]
    back = _course(pack, rules, there, "gullhaven")
    home, _ = _sail(rules, there, back)
    assert home.clock - there.clock < there.clock


def test_a_prize_sets_the_pace_only_when_she_is_the_slower(pack: SettingPack, rules: D20DR) -> None:
    """The way there heads east for a part, which slows each ship by itself (D-293)."""
    rules = _calm(0, rules)

    def takes(speed: int, prize: int | None = None) -> int:
        state = _state(pack, rules, speed=speed)
        if prize is not None:
            block = {"type": "cog", "crew": 6, "speed": prize}
            state.entities["raven"] = Entity(
                "raven", "place", {"name": "The Raven", "scale": "area", "ship": block}
            )
            state.entities["gull"].attrs["ship"]["brings"] = "raven"
        return _sail(rules, state, _course(pack, rules, state, "thorn_landing"))[0].clock

    assert takes(5) < takes(3) == takes(5, 3) == takes(3, 5)


def _whole(rules: D20DR, state: GameState, held: dict, seed: int, cuts: random.Random | None):
    """Sail to the end, going on after each event; with ``cuts``, stopping at random too."""
    met = []
    while True:
        until = None if cuts is None else state.clock + cuts.choice((1, 7, 600, 5000, 14400, 40000))
        state, done = _sail(rules, _let_go(state), held, seed, until)
        if done.stop != "ordered":
            met.append((done.clock, done.stop))
        if done.stop == "arrived":
            return state, met
        held = state.entities["gull"].attrs["ship"]["course"]


def test_a_thousand_voyages_end_the_same_however_often_they_stop(
    pack: SettingPack, rules: D20DR
) -> None:
    rng = random.Random(238)
    assert pack.atlas is not None
    sea = pack.atlas.maps["isles"].terrain
    assert sea is not None
    courses = []
    for _ in range(40):  # planning is the slow part, so each course is sailed many times
        state = _state(pack, rules)
        points = [
            (rng.randrange(sea.width * sea.cell), rng.randrange(sea.height * sea.cell))
            for _ in range(rng.randint(1, 6))
        ]
        points = [p for p in points if sea.is_water(p)]
        courses.append(_course(pack, rules, state, rng.choice(("thorn_landing", None)) if points
                               else "thorn_landing", *points))  # fmt: skip
    kinds = set()
    for n in range(1000):
        clock = rng.randrange(3 * DAY)
        state = _state(
            pack,
            rules,
            clock,
            food=rng.randint(0, 4),
            careened=0,
            boons=[{"kind": "speed", "amount": 1, "until": clock + rng.randrange(DAY)}],
        )
        held = courses[n % len(courses)]
        assert held is not None
        whole, met = _whole(rules, state, held, n, None)
        cut, met_cut = _whole(rules, state, held, n, rng)
        assert whole.to_json() == cut.to_json() and met == met_cut
        kinds |= {stop for _, stop in met}
    assert kinds == {"arrived", "met", "event"}


def test_stores_go_down_at_midnight_and_running_out_stops_the_ship(
    pack: SettingPack, rules: D20DR
) -> None:
    rules = _calm(0, rules)
    state = _state(pack, rules, clock=20 * HOUR, food=1)
    held = _course(pack, rules, state, "thorn_landing")
    after, done = _sail(rules, state, held)
    assert (done.stop, done.clock) == ("event", DAY)
    assert done.resolution.details["notes"] == [
        "The food has run out. The crew starts to die in 8 days."
    ]
    ship = after.entities["gull"].attrs["ship"]
    assert (ship["food"], ship["water"]) == (0, 89)
    assert "inside" not in after.entities["gull"].attrs  # out of the harbour and its island


def _dry(pack: SettingPack, rules: D20DR, **stores: int) -> tuple[GameState, dict]:
    """The Gull with little left aboard, on a long course over open sea."""
    state = _state(pack, rules, **{"food": 90, "water": 90, "rum": 90, **stores})
    state.entities["ann"].attrs["hp"] = 6
    corner = pack.atlas.maps["isles"].point((13, 0))  # type: ignore[union-attr]
    held = _course(pack, rules, state, None, *(corner, (100000, 100000)) * 12)
    assert held is not None
    return state, held


def _crew(rules: D20DR, state: GameState) -> int:
    ship = state.entities["gull"].attrs["ship"]
    return ship.get("crew", rules.pack.ships["cog"].crew_max)


def _on(rules: D20DR, state: GameState, until: int | None = None):
    """The ship holds its course."""
    return _sail(rules, state, state.entities["gull"].attrs["ship"]["course"], until=until)


def test_the_crew_dies_of_thirst_after_a_warning(pack: SettingPack, rules: D20DR) -> None:
    rules = _calm(0, rules)
    state, held = _dry(pack, rules, water=1)
    crew = _crew(rules, state)
    dry, done = _sail(rules, state, held)
    assert (done.stop, done.clock) == ("event", DAY)
    assert done.resolution.details["notes"] == [
        "The water has run out. The crew starts to die in 3 days."
    ]
    helm = helm_of(rules, dry, pack.atlas)
    assert helm is not None and ("Water", "none, deaths in 3 days") in helm.facts
    dying, done = _on(rules, dry)
    assert (done.stop, done.clock) == ("event", 4 * DAY)  # two whole days without cost nothing
    first = -(-crew // 5)
    assert _crew(rules, dying) == crew - first
    assert f"{first} of the crew" in done.resolution.details["notes"][0]
    assert 1 <= dying.entities["ann"].attrs["hp"] < 6
    helm = helm_of(rules, dying, pack.atlas)
    assert helm is not None and ("Water", "none, the crew is dying") in helm.facts
    # Going on is the player's choice; the characters suffer but live.
    last, done = _on(rules, dying, dying.clock + 30 * DAY)
    assert f"{crew - first} of the crew die of thirst." in done.resolution.details["notes"]
    helm = helm_of(rules, last, pack.atlas)
    assert helm is not None and ("Water", "none") in helm.facts
    assert _crew(rules, last) == 0 and last.entities["ann"].attrs["hp"] == 1


def test_the_hands_on_a_prize_die_of_thirst_too(pack: SettingPack, rules: D20DR) -> None:
    rules = _calm(0, rules)
    state, held = _dry(pack, rules, water=0)
    ship = {"type": "cog", "crew": 5}
    raven = {"name": "The Raven", "scale": "area", "ship": ship}
    state.entities["raven"] = Entity("raven", "place", raven)
    state.entities["gull"].attrs["ship"] |= {"brings": "raven", "crew": 10}

    def hands(state: GameState) -> tuple[int, int]:
        return _crew(rules, state), state.entities["raven"].attrs["ship"]["crew"]

    dying, _ = _sail(rules, state, held)
    assert hands(dying) == (8, 4)  # one in five of fifteen
    last, done = _on(rules, dying, dying.clock + 30 * DAY)
    assert hands(last) == (0, 0)
    assert "12 of the crew die of thirst." in done.resolution.details["notes"]


def test_hunger_is_slower_and_water_ends_the_thirst(pack: SettingPack, rules: D20DR) -> None:
    rules = _calm(0, rules)
    state, held = _dry(pack, rules, food=0)
    crew = _crew(rules, state)
    after, done = _sail(rules, state, held)
    assert (done.stop, done.clock) == ("event", 8 * DAY)
    assert _crew(rules, after) == crew - -(-crew // 10)
    assert "of hunger." in done.resolution.details["notes"][0]
    after.entities["gull"].attrs["ship"]["food"] = 20
    fed, done = _on(rules, after, after.clock + 5 * DAY)
    assert _crew(rules, fed) == _crew(rules, after)
    assert not fed.entities["gull"].attrs["ship"]["dry"]


def test_thirst_is_over_in_port_and_the_same_however_often_the_ship_stops(
    pack: SettingPack, rules: D20DR
) -> None:
    rules = _calm(0, rules)
    state, held = _dry(pack, rules, water=0)
    whole, _ = _on(rules, _sail(rules, state, held)[0], 8 * DAY)
    cut, _ = _sail(rules, state, held, until=40001)
    while cut.clock < 8 * DAY:
        cut, _ = _on(rules, cut, min(cut.clock + 40001, 8 * DAY))
    assert whole.to_json() == cut.to_json()
    state = _state(pack, rules, water=0)
    after, done = _sail(rules, state, _course(pack, rules, state, "thorn_landing"))
    assert done.stop == "arrived" and not after.entities["gull"].attrs["ship"]["dry"]


def test_a_day_ends_even_when_the_ship_arrives_at_midnight(pack: SettingPack, rules: D20DR) -> None:
    rules = _calm(0, rules)
    held = _course(pack, rules, _state(pack, rules), "thorn_landing")
    for start in range(DAY):  # find a start that ends the voyage at midnight
        state = _state(pack, rules, clock=start).to_json()
        if rules.forecast(state, held, CHARTS["isles"], 1)[-1][0] % DAY == 0:
            break
    after, done = _sail(rules, _state(pack, rules, clock=start), held)
    assert done.stop == "arrived" and done.clock % DAY == 0
    days = done.clock // DAY - start // DAY
    assert after.entities["gull"].attrs["ship"]["food"] == 90 - days


def test_someone_bleeding_aboard_dies_on_time_and_stops_the_ship(
    pack: SettingPack, rules: D20DR
) -> None:
    rules = _calm(0, rules)
    state = _state(pack, rules)
    state.entities["ann"].attrs |= {"hp": 0, "bleeding": {"dies_at": 777, "dr": 16, "last_dr": 18}}
    held = _course(pack, rules, state, "thorn_landing")
    after, done = _sail(rules, state, held)
    assert (done.stop, done.clock) == ("event", 777)
    assert done.resolution.details["notes"] == ["Ann bleeds to death."]
    early, _ = _sail(rules, state, held, until=500)
    late, _ = _sail(rules, early, early.entities["gull"].attrs["ship"]["course"])
    assert late.to_json() == after.to_json()


def test_the_encounter_die_is_thrown_for_the_day_and_kept_quiet_until_it_settles(
    pack: SettingPack, rules: D20DR
) -> None:
    state = _state(pack, rules)
    corner = pack.atlas.maps["isles"].point((13, 0))  # type: ignore[union-attr]
    held = _course(pack, rules, state, None, corner, (100000, 100000), corner)
    for seed in range(30):
        _, done = _sail(rules, state, held, seed)
        if done.stop == "met":
            labels = [r.label for r in done.rolls]
            thrown = labels[labels.index("hour of the encounter") - 1 :]
            assert thrown[2] == "what is met"
            hour = done.rolls[-len(thrown) + 1].results[0]
            assert done.clock % DAY == hour * HOUR % DAY
            early, before = _sail(rules, state, held, seed, done.clock - 1)
            assert before.rolls == done.rolls[: len(before.rolls)]
            assert len(before.rolls) == len(done.rolls) - len(thrown)
            assert _sail(rules, early, early.entities["gull"].attrs["ship"]["course"], seed)[1].stop
            break
    else:
        pytest.fail("no day met anything")


def test_the_day_picks_what_is_met_and_its_ships_are_real(pack: SettingPack, rules: D20DR) -> None:
    state = _state(pack, rules)
    corner = pack.atlas.maps["isles"].point((13, 0))  # type: ignore[union-attr]
    held = _course(pack, rules, state, None, corner, (100000, 100000), corner)
    seen = set()
    for seed in range(60):
        after, done = _sail(rules, state, held, seed)
        if done.stop != "met":
            continue
        cut, _ = _sail(rules, state, held, seed, done.clock // 2)  # a stop changes nothing
        again, _ = _sail(rules, cut, cut.entities["gull"].attrs["ship"]["course"], seed)
        assert again.to_json() == after.to_json()
        gull = after.entities["gull"].attrs["ship"]
        (row,) = gull["met"]
        seen.add(row)
        sighted = after.places_in_sight(after.place_chain("gull"))
        meeting = next(m for m in rules.pack.sea.meetings if m.id == row)  # type: ignore[union-attr]
        assert done.resolution.details["met"].startswith(meeting.text)
        assert {e.attrs["ship"]["type"] for e in sighted} == {k for k, _ in meeting.ships}
        for ship in sighted:  # how full a trader is, is settled before anyone looks (D-268)
            if ship.attrs["ship"]["type"] == "cog" and row != "patrol":
                assert 6 <= ship.attrs["ship"]["laden"] <= 8
        sail = "A sail is sighted." in done.resolution.details["notes"]
        assert sail == (row in SHIPS)
        assert meeting.text not in " ".join(done.resolution.details["notes"])
        for ship in sighted:  # it can be fought
            turn = Action("ship_turn", "ann", {"target": ship.id, "moves": ["ahead"], "orders": []})
            if row == "trader":
                fight = rules.resolve(turn, after.to_json(), Dice(1)).deltas
                assert StateDelta("remove", ship.id, "sighted") in fight  # they are alongside
        gone, _ = _sail(rules, after, gull["course"], seed, done.clock + 1)
        # What was beside the ship falls behind; what is miles off stays in sight.
        still = gone.places_in_sight(gone.place_chain("gull"))
        assert bool(still) == (row in SHIPS)
        assert all(e.id in gone.entities for e in sighted)
    assert seen == {*SHIPS, "wreckage", "beast"}


def _with(state: GameState, mind: str, miles: tuple[int, int], kind: str = "skiff") -> GameState:
    """The Gull at sea off Gullhaven, with another ship so many miles east and south of it."""
    chart, unit = CHARTS["isles"], CHARTS["isles"].unit
    here = OPEN
    spot = (here[0] + round(miles[0] * unit), here[1] + round(miles[1] * unit))
    assert chart.open(here, spot)
    gull = state.entities["gull"].attrs
    gull.pop("inside", None)
    gull["at"] = {"map": "isles", "point": list(here)}
    sighted = {"mind": mind, "heading": 90, "way": [list(spot)], "since": state.clock - HOUR}
    attrs = {"label": "Other", "scale": "area", "ship": {"type": kind}, "in_sight_of": "gull"}
    attrs["sighted"] = {**sighted, "unit": ["miles", unit], "seen": ""}
    state.entities["other"] = Entity("other", "place", attrs)
    return state


OPEN = (1_760_000, 1_040_000)
"""Open water of the sample map, on its chart."""


def _hunt(pack: SettingPack, rules: D20DR, state: GameState) -> dict:
    helm = helm_of(rules, state, pack.atlas)
    assert helm is not None and pack.atlas is not None
    held = chase(state, pack.atlas, helm, "other")
    assert held is not None
    return held


def _on_water(track: Iterable[tuple[int, int, int]]) -> bool:
    points = [(x, y) for _, x, y in track]
    return all(CHARTS["isles"].open(a, b) for a, b in pairwise(points))


def test_a_faster_hunter_comes_up_and_a_slower_one_falls_behind(
    pack: SettingPack, rules: D20DR
) -> None:
    rules = _calm(0, rules)
    for kind, miles in (("skiff", (8, 3)), ("cog", (12, 0))):
        state = _with(_state(pack, rules), "hunts", miles, kind)
        # Away from it, to the west. The cog is as fast as the Gull, which is foul-free too.
        held = _course(pack, rules, state, "gullhaven")
        after, done = _sail(rules, state, held)
        ((other, track),) = done.others
        assert other == "other" and _on_water(track) and track[0][0] == 0
        if kind == "skiff":
            assert done.stop == "met"
            assert done.resolution.details["notes"] == ["Other comes up with The Gull."]
            assert distance(track[-1][1:], done.track[-1][1:]) <= CHARTS["isles"].unit
            near = after.places_in_sight(after.place_chain("gull"))
            assert [e.id for e in near] == ["other"] and "sighted" not in near[0].attrs
            course = after.entities["gull"].attrs["ship"]["course"]
            with pytest.raises(IntentError, match="Other lies alongside and won't let you go"):
                _sail(rules, after, course)  # it hunts the party: no getting away for free
            onward, _ = _sail(rules, _let_go(after), course)
            assert not onward.places_in_sight(onward.place_chain("gull"))
        else:
            assert done.stop == "arrived"
            assert not after.places_in_sight(after.place_chain("gull"))


def test_running_from_a_hunter_is_played_on_the_chart(pack: SettingPack, rules: D20DR) -> None:
    rules = _calm(0, rules)
    state = _with(_state(pack, rules), "hunts", (8, 3))
    after, _ = _sail(rules, state, _course(pack, rules, state, "gullhaven"))
    run = Action("ship_turn", "ann", {"way": "away"})
    assert with_waters(run, after, pack.atlas, rules).waters is not None  # it may end in a fight
    assert with_waters(run, _let_go(after), pack.atlas, rules).waters is None


def test_a_ship_that_falls_behind_leaves_the_map_when_it_is_lost(
    pack: SettingPack, rules: D20DR
) -> None:
    state = _with(_state(pack, rules), "holds", (12, 0), "cog")
    after, done = _sail(_calm(0, rules), state, _course(pack, rules, state, "gullhaven"))
    ((_, track),) = done.others
    assert "Other is lost from sight." in done.resolution.details["notes"]
    assert track[-1][0] == HOUR < done.clock
    assert not after.places_in_sight(after.place_chain("gull"))


def test_ships_lost_from_sight_together_share_one_line(pack: SettingPack, rules: D20DR) -> None:
    state = _with(_state(pack, rules), "holds", (12, 0), "cog")
    for n in (2, 3):
        attrs = {**state.entities["other"].attrs, "label": f"Other {n}"}
        state.entities[f"other{n}"] = Entity(f"other{n}", "place", attrs)
    _, done = _sail(_calm(0, rules), state, _course(pack, rules, state, "gullhaven"))
    lost = [n for n in done.resolution.details["notes"] if "lost from sight" in n]
    assert lost == ["Other and 2 more are lost from sight."]


def test_the_party_can_run_down_a_slower_ship_and_not_a_faster_one(
    pack: SettingPack, rules: D20DR
) -> None:
    rules = _calm(0, rules)
    fast = _with(_state(pack, rules), "runs", (4, 2))
    with pytest.raises(IntentError, match="The Gull can't catch Other"):
        rules.forecast(fast.to_json(), _hunt(pack, rules, fast), CHARTS["isles"], 1)
    after, done = _sail(rules, fast, _hunt(pack, rules, fast))
    assert done.stop == "event" and "Other is lost from sight." in done.resolution.details["notes"]
    assert after.entities["gull"].attrs["ship"]["course"] is None
    assert not {"sighted", "in_sight_of"} & after.entities["other"].attrs.keys()

    state = _with(_state(pack, rules), "holds", (4, 2), "cog")
    held = _hunt(pack, rules, state)
    forecast = rules.forecast(state.to_json(), held, CHARTS["isles"], 1)
    after, done = _sail(rules, state, held)
    assert done.stop == "met" and done.track[-1] == forecast[-1]
    assert done.resolution.details["notes"] == ["The Gull comes up with Other."]
    assert after.entities["gull"].attrs["ship"]["course"] is None


def test_other_ships_sail_the_same_however_often_the_party_stops(
    pack: SettingPack, rules: D20DR
) -> None:
    rules = _calm(0, rules)
    rng = random.Random(248)
    stops = set()
    for n in range(200):
        miles = (rng.randint(-9, 9), rng.randint(-9, 9))
        mind, kind = rng.choice(("hunts", "runs", "holds")), rng.choice(("skiff", "cog"))
        clock = rng.randrange(DAY)
        state = _with(_state(pack, rules, clock), mind, miles, kind)
        closing = rng.random() < 0.5
        held = _hunt(pack, rules, state) if closing else _course(pack, rules, state, "gullhaven")
        until = clock + rng.randrange(1, DAY)
        whole, done = _sail(rules, state, held, n, until)
        assert all(_on_water(track) for _, track in done.others)
        cut = state
        while cut.clock < done.clock:
            cut, part = _sail(rules, cut, held, n, min(until, cut.clock + rng.randrange(1, 2000)))
            held = cut.entities["gull"].attrs["ship"]["course"]
        assert cut.to_json() == whole.to_json() and part.stop == done.stop
        stops.add((closing, done.stop))
    assert stops >= {(True, "met"), (True, "event"), (True, "ordered"), (False, "met")}


def _under(rules: D20DR, effect: str, seed_day: int = 0) -> tuple[D20DR, int]:
    """The rules with weather and no encounters, and a seed that gives that day's weather."""
    calm = _calm(0, rules)
    assert calm.pack.sea is not None
    sea = replace(calm.pack.sea, weather=True)
    seeds = (s for s in range(1000) if weather.of_day(sea, s, seed_day).words(0) == effect)
    return D20DR(replace(calm.pack, sea=sea)), next(seeds)


def test_the_days_weather_changes_a_ships_speed(pack: SettingPack, rules: D20DR) -> None:
    taken = {}
    for words in ("Dead calm", "Light wind", "Fair wind", "Strong wind"):
        under, seed = _under(rules, words)
        state = _state(pack, under)
        held = _course(pack, under, state, "thorn_landing")
        assert held is not None
        after, done = _sail(under, state, held, seed, HOUR * 6)
        taken[words] = after.entities["gull"].attrs["ship"]["course"]["done"]
        assert done.resolution.details["weather"] == words
        assert [r.label for r in done.rolls] == ["weather"]  # logged, whatever it was
        assert under.weather(state.to_json(), seed) == words
        assert under.forecast(state.to_json(), held, CHARTS["isles"], seed)[-1][0] > 0
    assert taken["Dead calm"] == 0
    assert taken["Light wind"] < taken["Fair wind"] < taken["Strong wind"]
    assert rules.weather(_state(pack, rules).to_json(), 1) == ""  # the pack has none


def test_a_replay_tells_the_narrator_the_ships_own_weather(
    pack: SettingPack, rules: D20DR, monkeypatch: pytest.MonkeyPatch
) -> None:
    told: list[str] = []
    monkeypatch.setattr("aigm.pipeline.turn.sky_brief", lambda words: told.append(words) or "")
    under, seed = _under(rules, "Dead calm")
    state, prompts = _state(pack, under), TurnPrompts.load()
    providers = fake_providers("I watch the sails.")
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(under, providers, memory, prompts, "ann")
        pipeline.atlas, pipeline.campaign_seed = pack.atlas, seed
        played = pipeline.run("I watch the sails.", state, 1)
    with MemoryStore(":memory:") as memory:
        replay(
            played.event,
            state,
            ruleset=under,
            memory=memory,
            prompts=prompts,
            player_id="ann",
            prepare=lambda p: use_setting(p, pack, state),
            campaign_seed=seed,
        )
    assert told == ["Dead calm", "Dead calm"]


def test_a_ship_that_needs_no_wind_sails_in_a_calm_and_fog_hides_ships(
    pack: SettingPack, rules: D20DR
) -> None:
    under, seed = _under(rules, "Dead calm")
    state = _with(_state(pack, under), "hunts", (4, 0), "sea_beast")
    held = _course(pack, under, state, "gullhaven")
    assert _sail(under, state, held, seed)[1].stop == "met"  # it needs no wind
    state = _with(_state(pack, under), "hunts", (4, 0), "cog")
    after, done = _sail(under, state, held, seed, HOUR * 3)
    assert done.others[0][1][-1][1:] == done.others[0][1][0][1:]  # becalmed as well
    under, seed = _under(rules, "Fog")
    state = _with(_state(pack, under), "holds", (6, 0), "cog")
    after, done = _sail(under, state, held, seed, HOUR)
    assert "Other is lost from sight." in done.resolution.details["notes"]


def test_a_storm_is_seen_coming_and_never_sinks_a_ship(pack: SettingPack, rules: D20DR) -> None:
    corner = pack.atlas.maps["isles"].point((13, 0))  # type: ignore[union-attr]
    ends = set()
    whole = rules.pack.ships["cog"].hp
    under, _ = _under(rules, "Fair wind")
    assert under.pack.sea is not None
    storms = [s for s in range(600) if weather.of_day(under.pack.sea, s, 1).breaks is not None]
    for seed, hull in product(storms, (2, whole)):
        state = _state(pack, under, clock=DAY - HOUR, hp=hull)
        held = _course(pack, under, state, None, *(corner, OPEN) * 4)
        state, done = _sail(under, state, held, seed)
        assert (done.stop, done.clock) == ("warned", DAY)
        assert [r.label for r in done.rolls] == ["weather"]  # only the day it sailed
        assert "a storm will break" in done.resolution.details["notes"][-1]
        gull = state.entities["gull"].attrs["ship"]
        early = _sail(under, state, gull["course"], seed, DAY + HOUR)[1]
        assert [r.label for r in early.rolls] == ["weather"]  # the hour isn't given away
        state, done = _sail(under, state, gull["course"], seed)
        labels = [r.label for r in done.rolls]
        assert labels[:3] == ["weather", "hour of the storm", "crew in the storm"]
        assert done.stop == "event" and 6 * HOUR <= done.clock - DAY < DAY
        notes = done.resolution.details["notes"]
        assert notes[0] == "A storm breaks over The Gull."
        assert done.resolution.details["weather"] == "Clearing after the storm"
        hp = state.entities["gull"].attrs["ship"]["hp"]
        assert (hp == hull) == (notes[1] == "The crew rides it out.") and 1 <= hp
        ends.add((hull, hp == hull))
    assert ends >= {(2, False), (whole, True), (whole, False)}


def test_the_map_warns_of_a_storm_and_names_the_choices(tmp_path: Path) -> None:
    data = tmp_path / "data"
    sailing_saltreach(data / "settings" / "saltreach")
    shutil.copytree(RULES, data / "rules" / "sea")
    toml = data / "rules" / "sea" / "rules.toml"
    toml.write_text(toml.read_text().replace("wind = false", "wind = false\nweather = true", 1))
    for seed in range(100):
        (path := data / "g.sqlite3").unlink(missing_ok=True)
        game = CampaignSession.create(
            path, "d20_dr", "Ann", seed, providers_factory=fake_providers,
            setting_id="saltreach", rules_pack="sea", data_dir=data, start="own_ship",
        )  # fmt: skip
        order = Order("thorn_landing")
        voyage = game.voyage(order, 0)
        assert "Weather" in dict((game.sea_view() or pytest.fail()).facts)
        if voyage.stop == "warned":
            break
    assert voyage.arrivals[-1][0] == voyage.track[-1][0] == DAY
    game.stop_ship(order, 0, DAY)
    view = game.sea_view()
    assert view is not None and view.held is not None and not view.tell
    assert dict(view.facts)["Weather"] == "A storm is coming"
    assert view.lines[-1].startswith("Choose a port to shelter in, or sail on")
    assert "Choose a port" not in passages_brief(game._latest, load_fragment("sailed", 4))


def test_weather_is_the_same_however_often_the_ship_stops(pack: SettingPack, rules: D20DR) -> None:
    assert rules.pack.sea is not None
    under = D20DR(replace(rules.pack, sea=replace(rules.pack.sea, weather=True)))
    rng = random.Random(251)
    corner = pack.atlas.maps["isles"].point((13, 0))  # type: ignore[union-attr]
    stops = set()
    for seed in range(150):
        state = _state(pack, under, rng.randrange(DAY))
        held = _course(pack, under, state, "thorn_landing", corner)
        assert held is not None
        whole, met = _whole(under, state, held, seed, None)
        cut, met_cut = _whole(under, state, held, seed, rng)
        assert whole.to_json() == cut.to_json() and met == met_cut
        stops |= {stop for _, stop in met}
    assert stops == {"arrived", "met", "event", "warned"}


def test_a_ship_met_and_taken_sails_on_from_where_it_was_met(
    pack: SettingPack, rules: D20DR
) -> None:
    state = _state(pack, rules)
    corner = pack.atlas.maps["isles"].point((13, 0))  # type: ignore[union-attr]
    held = _course(pack, rules, state, None, corner, (100000, 100000), corner)
    for seed in range(60):
        after, done = _sail(rules, state, held, seed)
        if "cog-1" in after.entities:
            break
    after.scene.location = "cog-1"
    taken = rules.resolve(Action("take_command", "ann"), after.to_json(), Dice(1))
    for delta in taken.deltas:
        after = _apply_checked(rules, after, delta)
    helm = helm_of(rules, after, pack.atlas)
    assert helm is not None and helm.ship == "cog-1" and pack.atlas is not None
    assert helm.point == tuple(after.entities["gull"].attrs["at"]["point"])
    assert ship_spot(after, pack.atlas, helm) == (pack.atlas.maps["isles"], helm.point)
    assert not after.places_in_sight(after.place_chain("cog-1"))


def test_nothing_is_met_twice(pack: SettingPack, rules: D20DR) -> None:
    state = _state(pack, rules)
    every = [m.id for m in rules.pack.sea.meetings]  # type: ignore[union-attr]
    state.entities["gull"].attrs["ship"]["met"] = every[1:]
    old = {"scale": "area", "ship": {"type": "cog", "met": every[:1]}}
    state.entities["old"] = Entity("old", "place", old)  # a ship the party had before
    corner = pack.atlas.maps["isles"].point((13, 0))  # type: ignore[union-attr]
    held = _course(pack, rules, state, None, corner, (100000, 100000), corner)
    met = [d for s in range(30) if (d := _sail(rules, state, held, s)[1]).stop == "met"]
    assert met and all("met" not in d.resolution.details for d in met)  # the GM's to make up


def test_a_trader_is_met_again_and_again(pack: SettingPack, rules: D20DR) -> None:
    sea = rules.pack.sea
    assert sea is not None
    text = {"text": "A trader on her round.", "ships": {"cog": 1}}
    kinds = {k: {} for k in rules.pack.ships}
    traders = _meetings({"traders": {"round": text}}, kinds, "traders")
    assert traders[0].mind == "runs"
    with pytest.raises(ValueError, match="needs ships"):
        _meetings({"traders": {"round": {"text": "Nobody."}}}, kinds, "traders")
    state = _state(pack, rules)
    state.entities["gull"].attrs["ship"]["met"] = [m.id for m in sea.meetings]
    corner = pack.atlas.maps["isles"].point((13, 0))  # type: ignore[union-attr]
    held = _course(pack, rules, state, None, corner, (100000, 100000), corner)

    def met(die: int) -> list[bool]:
        trade = D20DR(replace(rules.pack, sea=replace(sea, traders=traders, trader_die=die)))
        ends = [_sail(trade, state, held, seed) for seed in range(60)]
        for after, _ in ends:  # it isn't one of those met once a campaign
            assert "round" not in after.entities["gull"].attrs["ship"]["met"]
        ends = [d.resolution.details for _, d in ends if d.stop == "met"]
        return ["on her round" in d.get("met", "") for d in ends]

    assert met(1) and all(met(1))
    some = met(4)
    assert 0 < sum(some) < len(some) / 2


def test_turning_at_sea_starts_from_the_exact_spot(pack: SettingPack, rules: D20DR) -> None:
    rules = _calm(0, rules)
    state = _state(pack, rules)
    state, _ = _sail(rules, state, _course(pack, rules, state, "thorn_landing"), until=3333)
    helm = helm_of(rules, state, pack.atlas)
    assert helm is not None and helm.point is not None and helm.port is None
    assert helm.ahead[0] == helm.point and len(helm.ahead) >= 2
    back = _course(pack, rules, state, "gullhaven")
    assert back is not None and tuple(back["way"][0]) == helm.point
    home, done = _sail(rules, state, back)
    assert done.stop == "arrived" and home.entities["gull"].attrs["inside"] == "gullhaven"


def test_a_ship_at_sea_has_its_spot_in_the_narrators_brief(pack: SettingPack, rules: D20DR) -> None:
    state = _state(pack, rules)
    state, _ = _sail(rules, state, _course(pack, rules, state, "thorn_landing"), until=5 * HOUR)
    assert pack.atlas is not None
    found = here_on_map(state, pack.atlas)
    assert found is not None and found[2] == "gull"
    brief = map_brief(state, pack.atlas, engine_fragment("map", 1))
    assert "The party is at The Gull on The Saltreach (at sea" in brief
    assert "- Gullhaven: " in brief and "- Thorn Landing: " in brief


def test_a_ship_the_story_brought_into_port_lies_there(pack: SettingPack, rules: D20DR) -> None:
    state = _state(pack, rules)
    state, _ = _sail(rules, state, _course(pack, rules, state, "thorn_landing"), until=5 * HOUR)
    state.entities["gull"].attrs["inside"] = "thorn_landing"
    helm = helm_of(rules, state, pack.atlas)
    assert helm is not None and helm.point is None and helm.port == "thorn_landing"
    found = here_on_map(state, pack.atlas)  # type: ignore[arg-type]
    assert found is not None and found[2] == "thorn_landing"
    home, _ = _sail(rules, state, _course(pack, rules, state, "gullhaven"))
    assert home.entities["gull"].attrs["inside"] == "gullhaven"
    # Told to sail to the old end again, the ship gets a new way there from where it is now.
    state.entities["gull"].attrs["inside"] = "gullhaven"
    assert helm_of(rules, state, pack.atlas).course is None  # type: ignore[union-attr]
    said = with_way(Action("sail", "ann", {"to": "Thorn Landing"}), state, pack.atlas, rules)
    assert said is not None
    for delta in rules.resolve(said, state.to_json(), Dice(1)).deltas:
        state = _apply_checked(rules, state, delta)
    assert helm_of(rules, state, pack.atlas).course["done"] == 0  # type: ignore[union-attr,index]


def test_words_set_the_course_and_no_time_passes(pack: SettingPack, rules: D20DR) -> None:
    state = _state(pack, rules)
    said = Action("sail", "ann", {"to": "Thorn Landing"})
    action = with_way(with_route(said, state, pack.atlas), state, pack.atlas, rules)
    assert action is not None and action.route is not None
    result = rules.resolve(action, state.to_json(), Dice(1))
    assert result.success and result.summary == "The Gull's course is set for Thorn Landing"
    for delta in result.deltas:
        state = _apply_checked(rules, state, delta)
    assert state.clock == 0
    helm = helm_of(rules, state, pack.atlas)
    assert helm is not None and helm.course is not None and helm.port == "gullhaven"
    again = rules.resolve(Action("sail", "ann", {}), state.to_json(), Dice(1))
    assert again.success and not again.deltas


def test_a_map_without_a_chart_keeps_the_sailing_day(rules: D20DR) -> None:
    from aigm.session.settings import load_setting_pack

    plain = load_setting_pack(ROOT / "settings" / "saltreach")
    state = _state(plain, rules)
    assert helm_of(rules, state, plain.atlas) is None
    said = Action("sail", "ann", {"to": "Thorn Landing"})
    action = with_way(with_route(said, state, plain.atlas), state, plain.atlas, rules)
    assert action is not None and action.route is not None and "course" not in action.route
    result = rules.resolve(action, state.to_json(), Dice(1))
    assert result.summary == "The Gull sails for a day"


def test_the_ruleset_checks_a_course(pack: SettingPack, rules: D20DR) -> None:
    state = _state(pack, rules)
    held = _course(pack, rules, state, "thorn_landing")
    assert held is not None

    def ok(value: object) -> bool:
        return rules.validate_delta(StateDelta("set", "gull", "ship.course", value), state.view())

    assert ok(held) and ok(None)
    for bad in ({}, {**held, "way": [[1, 2]]}, {**held, "done": -1}, {**held, "unit": ["m", 0]}):
        assert not ok(bad)


def test_why_a_ship_cannot_sail(pack: SettingPack, rules: D20DR) -> None:
    state = _state(pack, rules)
    ashore = state.copy()
    ashore.scene.location = "gullhaven"
    helm = helm_of(rules, ashore, pack.atlas)
    assert helm is not None and helm.refusal == "The party is not aboard The Gull"
    held = _course(pack, rules, state, "thorn_landing")
    with pytest.raises(IntentError, match="not aboard"):
        rules.sail(ashore.to_json(), held, CHARTS["isles"], 1)
    wreck = _state(pack, rules, hp=0)
    assert "derelict" in helm_of(rules, wreck, pack.atlas).refusal  # type: ignore[union-attr]
    assert helm_of(rules, _state(pack, rules, sunk=True), pack.atlas) is None


def test_a_place_with_a_picture_spot_is_found_there(pack: SettingPack, rules: D20DR) -> None:
    state = _state(pack, rules)
    assert pack.atlas is not None
    world = pack.atlas.maps["isles"]
    plain = berth(state, pack.atlas, "gullhaven")
    x, y = world.percent(world.places["gullhaven"])
    state.entities["gullhaven"].attrs["position"] = {"x": x + 2, "y": y}
    moved = berth(state, pack.atlas, "gullhaven")
    assert plain is not None and moved is not None and moved[1][0] > plain[1][0]
    state.entities["gullhaven"].attrs["position"] = {"x": 90.0, "y": 90.0}  # another picture's
    assert berth(state, pack.atlas, "gullhaven") == plain
    helm = helm_of(rules, state, pack.atlas)
    assert helm is not None and ship_spot(state, pack.atlas, helm) == plain


# --- the session: playing back, saving, undoing ---


@pytest.fixture
def game(tmp_path: Path) -> CampaignSession:
    data = tmp_path / "data"
    shutil.copytree(RULES, data / "rules" / "sample")
    charted_saltreach(data / "settings" / "saltreach")
    session = CampaignSession.create(
        tmp_path / "c.sqlite3",
        "d20_dr",
        "Ann",
        7,
        providers_factory=fake_providers,
        setting_id="saltreach",
        rules_pack="sample",
        data_dir=data,
    )
    state = session._state
    pc = session._pcs()[0]
    ship = {"type": "cog", "food": 9, "water": 9, "rum": 9}
    gull = {"name": "The Gull", "scale": "area", "inside": "gullhaven", "ship": ship}
    for delta in (
        StateDelta("create", "gull", "", {"kind": "place", **gull}),
        StateDelta("set", pc, "own_ship", "gull"),
        StateDelta("set", "@scene", "location", "gull"),
    ):
        state = apply_delta(state, delta)
    with session._open() as store:
        store.replace_initial_state(state)
    again = CampaignSession.open(session.path, providers_factory=fake_providers, data_dir=data)
    again.play_turn("I look out over the harbour.")
    return again


def _open(game: CampaignSession, data: Path) -> CampaignSession:
    return CampaignSession.open(game.path, providers_factory=fake_providers, data_dir=data)


def test_a_voyage_is_shown_then_saved_where_the_player_stopped(
    game: CampaignSession, tmp_path: Path
) -> None:
    view = game.sea_view()
    assert view is not None and view.port == "Gullhaven" and not view.refusal
    assert "thorn_landing" in view.ports and "gullhaven" not in view.ports
    order = Order("thorn_landing")
    plot = game.plot(order, view.clock)
    assert plot.bound == "Thorn Landing" and plot.unit == "miles" and plot.takes == "26 hours"
    voyage = game.voyage(order, view.clock)
    assert voyage.course == plot and voyage.track[0][1:3] == view.at
    assert game.sea_view() == view  # nothing is saved yet
    end = voyage.track[-1][0]
    with pytest.raises(IntentError, match="stopped before"):
        game.stop_ship(order, view.clock, end + 1)
    cost = game.usage()
    half = (view.clock + end) // 2
    lines = game.stop_ship(order, view.clock, half)
    assert lines[0].startswith("The Gull sails ") and "toward Thorn Landing" in lines[0]
    assert game.usage() == cost  # no model, no turn
    with pytest.raises(IntentError, match="moved on"):
        game.stop_ship(order, view.clock, half)  # the same request twice
    now = game.sea_view()
    assert now is not None and now.clock == half and now.port is None and now.tell == ""
    assert now.held is not None and now.held.line[0] == now.at
    assert game.latest().sailed == (" ".join(lines),)  # type: ignore[union-attr]
    other = _open(game, tmp_path / "data")
    assert other.sea_view() == now and other._state.to_json() == game._state.to_json()
    going_on = game.voyage(Order(), now.clock)
    game.stop_ship(Order(), now.clock, going_on.track[-1][0])
    assert other.sea_view() == game.sea_view()  # another open session follows
    assert len(other.latest().sailed) == 2  # type: ignore[union-attr]
    arrived = other.sea_view()
    assert arrived is not None and "The ship has reached Thorn Landing." in arrived.tell
    told = other.play_turn(arrived.tell)
    assert told.player_input == "" and arrived.tell in other._latest.player_input  # type: ignore[union-attr]


def test_a_course_is_dropped_when_the_story_moves_the_ship(game: CampaignSession) -> None:
    clock = game.sea_view().clock  # type: ignore[union-attr]
    game.stop_ship(Order("thorn_landing"), clock, clock + 900)
    assert game.sea_view().held is not None  # type: ignore[union-attr]
    game._state.entities["gull"].attrs["inside"] = "gullhaven"
    view = game.sea_view()
    assert view is not None and view.port == "Gullhaven" and view.held is None
    with pytest.raises(IntentError, match="no course"):
        game.voyage(Order(), view.clock)


def test_undo_takes_back_the_last_stretch_then_the_turn(
    game: CampaignSession, tmp_path: Path
) -> None:
    start = game.sea_view()
    assert start is not None
    game.stop_ship(Order("thorn_landing"), start.clock, start.clock + 900)
    middle = game.sea_view()
    game.stop_ship(Order(), start.clock + 900, start.clock + 1800)
    with pytest.raises(LookupError):
        game.undo_turn(1, legs=1)
    game.undo_turn(1, legs=2)
    assert game.sea_view() == middle
    reopened = _open(game, tmp_path / "data")
    assert reopened.sea_view() == middle
    reopened.undo_turn(1, legs=1)
    assert game.sea_view() == start and game.latest() is not None
    with game._open() as store:
        saved = {e.entity.id: e for e in store.retrieve(game._state.scene, "", 0).scene_entities}
    assert "at" not in saved["gull"].entity.attrs
    game.undo_turn(1)
    assert game.latest() is None


def test_an_order_that_cannot_be_sailed_is_refused(game: CampaignSession) -> None:
    clock = game.sea_view().clock  # type: ignore[union-attr]
    for order, why in (
        (Order(), "no course"),
        (Order("nowhere"), "no such place"),
        (Order(None, ((25.0, 45.0),)), "no way by sea"),  # the middle of Gull Island
        (Order(None, ((50.0, 10.0),) * 21), "at most 20"),
    ):
        with pytest.raises(IntentError, match=why):
            game.plot(order, clock)


def test_a_new_campaign_sails_before_its_first_turn(game: CampaignSession, tmp_path: Path) -> None:
    game.undo_turn()
    start, view = game._state.to_json(), game.sea_view()
    assert game.latest() is None and view is not None and not view.refusal
    first = game.stop_ship(Order("thorn_landing"), view.clock, view.clock + 5 * HOUR)
    middle = game._state.to_json()
    game.stop_ship(Order(), view.clock + 5 * HOUR, view.clock + 9 * HOUR)
    data = tmp_path / "data"
    again = _open(game, data)
    assert again._state.to_json() == game._state.to_json() and again.sea_view() == game.sea_view()
    assert again.latest() is None and again.history() == []  # still not a turn
    assert len(again.summary().sailed) == 2 and again.summary().sailed[0] == " ".join(first)
    before = again._state.to_json()

    with again._open() as store:
        brief = passages_brief(store.opening(), "$lines")
    assert brief.count("- The Gull sails ") == 2
    models: list[Providers] = []
    again._providers_factory = lambda line: models.append(fake_providers(line)) or models[-1]
    again.play_turn("I ask the crew how it went.")
    for model in (models[0].intent, models[0].narrator):  # both hear of the voyage
        assert isinstance(model, FakeProvider)
        assert "toward Thorn Landing." in json.dumps(model.calls[0].messages)
    played = _open(game, data)
    assert played.latest().sailed == () and len(played.summary().sailed) == 2  # type: ignore[union-attr]
    assert played._state.to_json() == again._state.to_json()

    played.undo_turn(1, legs=0)
    assert played._state.to_json() == before and played.latest() is None
    played.undo_turn(0, legs=2)
    assert played._state.to_json() == middle == _open(game, data)._state.to_json()
    played.undo_turn(0, legs=1)
    assert played._state.to_json() == start == _open(game, data)._state.to_json()
    with pytest.raises(LookupError):
        played.undo_turn(0, legs=0)


def test_a_changed_plot_after_the_first_voyage_is_undone_with_it(
    game: CampaignSession, tmp_path: Path
) -> None:
    game.undo_turn()
    game.set_plot("off")
    start, clock = game._state.to_json(), game.sea_view().clock  # type: ignore[union-attr]
    game.stop_ship(Order("thorn_landing"), clock, clock + 5 * HOUR)
    legs = 1
    while game._state.clock // DAY == clock // DAY:
        game.stop_ship(Order(), game._state.clock, game._state.clock + 4 * HOUR)
        legs += 1
    game.set_plot("full")
    assert game.plot_pace() == "full" and held_days(game._state) == 1
    again = _open(game, tmp_path / "data")
    assert again._state.to_json() == game._state.to_json()
    assert len(again.summary().sailed) == legs
    for left in range(legs, 0, -1):
        again.undo_turn(0, legs=left)
    assert again._state.to_json() == start and held_days(again._state) == 0
    assert _open(game, tmp_path / "data")._state.to_json() == start


def test_the_map_warns_of_a_dying_hero(game: CampaignSession) -> None:
    pc, due = game._pcs()[0], game._state.clock + HOUR + 1
    assert game.sea_view().warnings == ()
    bleeding = StateDelta("set", pc, "bleeding", {"dies_at": due, "dr": 16, "last_dr": 18})
    with game._open():
        game._state = apply_delta(game._state, bleeding)
        sea = game._sea()
    assert sea is not None and sea.view().warnings == ("Ann bleeds to death in 2 hours.",)


@pytest.mark.parametrize("heir", ["pc2", "mara"])
def test_whoever_plays_on_has_the_ship(game: CampaignSession, tmp_path: Path, heir: str) -> None:
    pc = game._pcs()[0]
    mara = {"kind": "character", "name": "Mara", "hp": 5, "max_hp": 5, "companion": True}
    fallen = [StateDelta("set", pc, "hp", 0), StateDelta("set", pc, "dead", True)]
    gull = {**game._state.entities["gull"].attrs["ship"], "broken": True}
    fallen.append(StateDelta("set", "gull", "ship", gull))
    if heir == "mara":
        fallen += [
            StateDelta("create", "mara", "", mara),
            StateDelta("add", "@scene", "present", "mara"),
        ]
    with game._open() as store:
        event = Event(game._state.turn + 1, 1, "", resolution=Resolution(True, "", fallen, {}))
        store.save_turn(event, [])
    game = _open(game, tmp_path / "data")
    assert game.ended
    if heir == "mara":
        game.take_over("mara")
    else:
        assert game.start_new_character("Bess") == heir
        game.create_step(heir, "roll_rest")
        game.create_step(heir, "finish")
    sheet = game._state.entities[heir].attrs
    assert sheet["own_ship"] == "gull" and sheet["captain"] is True
    assert game._state.entities["gull"].attrs["ship"] == gull  # as she was, her crew too
    assert game.history()[-1].narration.endswith(" is now captain of The Gull.")
    assert game.history()[0].actor_name == "Ann"  # her turns keep her name
    panel = game.panel()  # the ship's buttons are theirs, not only the Map tab
    assert panel is not None and "port" in {b.id.split(":")[0] for b in panel.buttons}
    game = _open(game, tmp_path / "data")
    game.undo_turn()
    assert game.ended and "own_ship" not in game._state.entities.get(heir, Entity("x", "x")).attrs


def test_the_next_turn_hears_of_the_voyage(game: CampaignSession) -> None:
    clock = game.sea_view().clock  # type: ignore[union-attr]
    game.stop_ship(Order("thorn_landing"), clock, clock + 5 * HOUR)
    brief = passages_brief(game._latest, load_fragment("sailed", 4))
    assert "- The Gull sails " in brief and "toward Thorn Landing." in brief
    assert passages_brief(None, "x") == ""
    game.play_turn("I ask the crew how it went.")
    seen = game.narrator_input()
    assert seen is not None
    assert game.latest().sailed == ()  # type: ignore[union-attr]
    first = game.history()[0]
    assert len(first.sailed) == 1 and json.dumps(first.sailed)


def test_a_start_gives_the_party_its_own_ship(tmp_path: Path) -> None:
    data = tmp_path / "data"
    shutil.copytree(RULES, data / "rules" / "sample")
    sailing_saltreach(data / "settings" / "saltreach")

    def begin(name: str, build: bool = False) -> CampaignSession:
        return CampaignSession.create(
            tmp_path / name,
            "d20_dr",
            "Ann",
            7,
            providers_factory=fake_providers,
            more_names=["Bo"],
            setting_id="saltreach",
            rules_pack="sample",
            data_dir=data,
            start="own_ship",
            build=build,
        )

    made = begin("made.sqlite3", build=True)  # heroes made step by step keep the ship too
    unmade = made.sea_view()
    assert unmade is None or unmade.refusal == "The characters are not ready yet"
    for pc in made._pcs():
        for action in ("start_over", "roll_rest", "finish"):
            made.create_step(pc, action)
    made = CampaignSession.open(made.path, providers_factory=fake_providers, data_dir=data)
    assert made.creating() is None
    sheets = [made._state.entities[pc].attrs for pc in made._pcs()]
    assert [(c["own_ship"], c["captain"]) for c in sheets] == [("gull", True), ("gull", False)]
    assert made.sea_view() is not None

    game = begin("a.sqlite3")
    view = game.sea_view()
    assert view is not None and not view.refusal  # it can sail at once
    crew = [game._state.entities[pc].attrs for pc in game._pcs()]
    assert [(c["own_ship"], c["captain"]) for c in crew] == [("gull", True), ("gull", False)]
    game.stop_ship(Order("thorn_landing"), 0, 5 * HOUR)
    game.set_bond(*game._pcs(), "Close", "Bo once pulled me out of the harbour.")
    again = CampaignSession.open(game.path, providers_factory=fake_providers, data_dir=data)
    assert again._state.to_json() == game._state.to_json()
    with again._open() as store:
        saved = {e.entity.id: e for e in store.retrieve(game._state.scene, "", 0).scene_entities}
    assert "at" in saved["gull"].entity.attrs  # the records are as they stand now
    again.undo_turn(0)
    assert again.sea_view() == view  # what was sailed is undone, and the bond stays
    assert any(bond[4].startswith("Bo once") for bond in again.summary().bonds)
    game.play_turn("We cast off.")
    view = game.sea_view()
    assert view is not None and not view.refusal and ("Food", "9 days") in view.facts
    manifest = data / "settings" / "saltreach" / "setting.toml"
    good = manifest.read_text()
    manifest.write_text(good.replace('type = "cog"', 'type = "ark"'))
    with pytest.raises(SettingPackError, match="own_ship: gull is not a ship"):
        begin("b.sqlite3")
    manifest.write_text(good.replace('ship = "gull"', 'ship = "gullhaven"'))
    with pytest.raises(SettingPackError, match="ship must name a place in the pack with a ship"):
        begin("c.sqlite3")


def test_a_meeting_waits_for_the_story(game: CampaignSession) -> None:
    for seed in range(100):  # a campaign seed that meets something on the way
        game._campaign_seed = seed
        if game.voyage(Order("thorn_landing"), 0).stop == "met":
            break
    end = game.voyage(Order("thorn_landing"), 0).track[-1][0]
    game.stop_ship(Order("thorn_landing"), 0, end)
    view = game.sea_view()
    assert view is not None and view.stop == "met"
    assert view.lines[-1] in ("Something happens at sea.", "A sail is sighted.")
    assert "What is met: " in passages_brief(game._latest, "$lines")
    assert view.tell.startswith("(At sea) Something is met on the way.")
    with pytest.raises(IntentError, match="the story goes on there"):
        game.plot(Order("thorn_landing"), end)
    game.play_turn("I look.")
    view = game.sea_view()
    assert view is not None and (view.stop, view.refusal, view.lines) == ("", "", ())
    assert view.held is not None


def test_the_map_tab_asks_and_answers_over_the_web(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "data"
    shutil.copytree(RULES, data / "rules" / "sample")
    sailing_saltreach(data / "settings" / "saltreach")
    for key, value in (
        ("AIGM_PASSWORD", "pw"),
        ("AIGM_SECRET_KEY", "key"),
        ("AIGM_DATA_DIR", str(data)),
        ("AIGM_CONFIG", str(data / "aigm.toml")),
    ):
        monkeypatch.setenv(key, value)
    CampaignSession.create(
        data / "sea.sqlite3",
        "d20_dr",
        "Ann",
        7,
        providers_factory=fake_providers,
        setting_id="saltreach",
        rules_pack="sample",
        data_dir=data,
        start="own_ship",
    ).play_turn("I look out over the harbour.")
    client = TestClient(create_app(providers_factory=fake_providers), base_url="https://testserver")

    def token(page: str) -> str:
        found = re.search(r'name="csrf" value="([^"]+)"', page)
        assert found is not None
        return found[1]

    client.post("/login", data={"password": "pw", "csrf": token(client.get("/login").text)})
    page = client.get("/campaigns/sea/map").text
    assert 'id="sea-ship">The Gull</h2>' in page and "You are here" not in page
    order = {"csrf": token(page), "to": "thorn_landing", "via": "50.5,85", "clock": 0}

    def ask(what: str, **more: object) -> Response:
        return client.post(f"/campaigns/sea/sea/{what}", data={**order, **more})

    plot = ask("plot").json()
    assert plot["bound"] == "Thorn Landing" and plot["length"] > 130
    assert ask("voyage").json()["course"] == plot
    assert ask("stop", until=900).json()["clock"] == 900
    late = ask("stop", until=900)
    assert late.status_code == 409 and late.json()["moved"] is True
    for via, clock in (("here", 900), ("nan,nan", 900), ("1,2,3", 900), ("25,45", 900)):
        bad = ask("plot", via=via, clock=clock)
        assert bad.status_code == 409 and bad.json()["moved"] is False, via
    assert ask("plot", csrf="wrong").status_code == 403
    assert ask("sink").status_code == 422
    play = client.get("/campaigns/sea").text
    assert "Undo the last stretch sailed" in play and "Sail it on the map" in play
    undo = {"csrf": order["csrf"], "turn": 1, "legs": 1}
    assert client.post("/campaigns/sea/undo", data=undo).status_code == 200
    assert client.post("/campaigns/sea/undo", data=undo).status_code == 409
    assert "Undo last turn" in client.get("/campaigns/sea").text


def test_the_player_says_who_sails_along(game: CampaignSession, tmp_path: Path) -> None:
    people = {"tom": {"name": "the wet sailor"}, "liv": {}}
    people["rex"] = {"companion": True, "stays": "gullhaven"}  # told to wait here (D-282)
    people["kit"] = {"companion": True, "stays": "gull"}  # told to wait aboard
    for eid, attrs in people.items():
        person = {"kind": "character", "name": eid.title(), **attrs}
        game._state = apply_delta(game._state, StateDelta("create", eid, "", person))
        game._state = apply_delta(game._state, StateDelta("add", "@scene", "present", eid))
    with game._open() as store, store._connection:  # as if they were there from the start
        start = store.load_campaign()[3]
        start.entities.update(copy.deepcopy({e: game._state.entities[e] for e in people}))
        start.scene.present += list(people)
        store._connection.execute(
            "UPDATE campaign SET initial_state = ?", (json.dumps(start.to_json()),)
        )
    before, view = game._state.to_json(), game.sea_view()
    assert view is not None and view.others == (
        ("tom", "the wet sailor"),
        ("liv", "Liv"),
        ("rex", "Rex"),
        ("kit", "Kit"),
    )
    order = Order("thorn_landing", along=("liv", "rex"))
    assert "The wet sailor was left behind at Gullhaven." in game.voyage(order, 0).lines
    lines = game.stop_ship(order, 0, 5 * HOUR)
    left = "The wet sailor was left behind at Gullhaven."
    ashore = "Kit was left behind at Gullhaven."
    assert lines[1:] == (left, "Liv sailed along.", "Rex sailed along.", ashore)
    state = game._state
    assert "tom" not in state.scene.present and {"liv", "rex"} <= set(state.scene.present)
    assert state.entities["rex"].attrs["stays"] is None  # asked aboard after all
    assert state.entities["kit"].attrs["stays"] == "gullhaven"  # not on the ship any more
    assert held_deltas(state) == []  # so the next turn brings nobody back aboard
    assert state.entities["tom"].attrs["last_place"] == "gullhaven"
    assert game.sea_view().others == ()  # type: ignore[union-attr]
    game.stop_ship(Order(), 5 * HOUR, 6 * HOUR)  # nobody is asked about again
    assert "liv" in game._state.scene.present
    assert _open(game, tmp_path / "data")._state.to_json() == game._state.to_json()
    game.undo_turn(1, legs=2)
    game.undo_turn(1, legs=1)
    assert game._state.to_json() == before

    game.stop_ship(order, 0, 5 * HOUR)
    game.play_turn("I look back.")
    game.stop_ship(Order(), 5 * HOUR, 6 * HOUR)  # out at sea there is no place to be left in
    assert game.latest().sailed[0].endswith("Liv was left behind at sea.")  # type: ignore[union-attr]
    assert "last_place" not in game._state.entities["liv"].attrs


def test_a_ship_in_sight_shows_on_the_map_and_can_be_chased(tmp_path: Path) -> None:
    game = sail_in_sight(tmp_path / "data")
    view = game.sea_view()
    assert view is not None
    (other,) = view.sights
    assert re.fullmatch(r"\d+ miles? [a-z-]+", other.off)
    scene = json.loads(_render_scene(game._state))
    assert scene["places_in_sight"][0]["seen"].startswith(other.off)
    order = Order(chase=other.id)
    plan = game.plot(order, view.clock)
    assert (plan.bound, plan.chase) == (other.name, other.id)
    voyage = game.voyage(order, view.clock)
    assert [eid for eid, _ in voyage.others] == [other.id]
    middle = (view.clock + voyage.track[-1][0]) // 2
    game.stop_ship(order, view.clock, middle)  # it closes in still, after a stop
    paused = game.sea_view()
    assert paused is not None and paused.held is not None and paused.held.chase == other.id
    with pytest.raises(IntentError, match="no longer in sight"):
        game.plot(Order(chase="gullhaven"), middle)
    rest = game.voyage(Order(), middle)
    assert rest.track[-1] == voyage.track[-1]
    game.stop_ship(Order(), middle, rest.track[-1][0])
    met = game.sea_view()
    assert met is not None and met.stop == "met" and not met.sights and met.tell
    assert met.lines[-1] == f"The Gull comes up with {other.name}."
    # The fight begins as the ships lie on the chart (D-252).
    ann = next(e.id for e in game._state.entities.values() if "own_ship" in e.attrs)
    lies = game._state.entities["gull"].attrs["at"]
    assert lies["beside"].keys() == {other.id}
    order = Action("ship_turn", ann, {"target": other.id, "moves": ["ahead"]})
    order = with_waters(order, game._state, game.setting.atlas, game.ruleset)
    assert order.waters is not None and order.waters["rows"][2][2] == 1
    begun = game.ruleset.resolve(order, game._state.to_json(), Dice(1))
    assert f"A sea fight with {other.name} begins." in begun.details["notes"]
    fight = next(d.value for d in begun.deltas if d.target == "@fight")
    assert fight["board"]["closed"] == ["land", "reef"]
