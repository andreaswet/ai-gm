"""What the setting's map tells the game master, worked out by code (D-217)."""

import json
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import Entity, GameState
from aigm.core.state import Scene
from aigm.llm import Completion, FakeProvider, Usage
from aigm.llm.prompts import load_fragment
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.charts import locate, map_brief, route_to, with_route
from aigm.pipeline.extraction import check_extracted
from aigm.ruleset import Action, StateDelta
from aigm.rulesets.d20.journey import _mapped_km
from aigm.session.settings import SettingPack, load_setting_pack

GUIDE = load_fragment("map", 1)
SALTREACH = Path(__file__).parent.parent / "playtests" / "settings" / "saltreach"


@pytest.fixture(scope="module")
def pack() -> SettingPack:
    return load_setting_pack(SALTREACH)


def _state(pack: SettingPack, at: str) -> GameState:
    entities = {p.id: Entity(p.id, p.kind, dict(p.attrs)) for p in pack.places}
    return GameState(entities=entities, scene=Scene(location=at))


def test_the_brief_says_where_the_party_is_and_what_lies_near(pack: SettingPack) -> None:
    brief = map_brief(_state(pack, "gullhaven"), pack.atlas, GUIDE)
    assert "The party is at Gullhaven on The Saltreach (forest, on the coast, Gull Island)" in brief
    assert "- Thorn Landing: east, 150 miles by sea (6 hexes)." in brief


def test_the_same_question_gets_the_same_answer(pack: SettingPack) -> None:
    state = _state(pack, "gullhaven")
    asked = "How far is it to Thorn Landing?"
    assert map_brief(state, pack.atlas, GUIDE, asked) == map_brief(state, pack.atlas, GUIDE, asked)


def test_no_brief_off_the_map(pack: SettingPack) -> None:
    state = _state(pack, "gullhaven")
    state.add(Entity("far", "place", {"name": "Far Port", "scale": "region", "beyond": True}))
    state.scene = Scene(location="far")
    assert map_brief(state, pack.atlas, GUIDE) == ""
    assert map_brief(_state(pack, "gullhaven"), None, GUIDE) == ""


def test_a_ship_in_harbour_is_found_through_its_harbour(pack: SettingPack) -> None:
    state = _state(pack, "gullhaven")
    ship = {"name": "The Gull", "scale": "area", "inside": "gullhaven"}
    state.add(Entity("gull", "place", ship))
    state.scene = Scene(location="gull")
    route = route_to(state, pack.atlas, "thorn_landing")  # type: ignore[arg-type]
    assert route is not None and route["water"]["hexes"] == 6
    assert route["water"]["heading"] == "east" and route["land"] is None


def test_an_action_bound_for_a_mapped_place_carries_the_way(pack: SettingPack) -> None:
    state = _state(pack, "gullhaven")
    action = with_route(Action("sail", "ann", {"to": "Thorn Landing"}), state, pack.atlas)
    assert action.route is not None and action.route["to"] == "thorn_landing"
    assert action.route["water"]["length"] == 150.0
    unknown = Action("sail", "ann", {"to": "Atlantis"})
    assert with_route(unknown, state, pack.atlas) is unknown


def test_a_journey_reads_the_maps_overland_length_in_km() -> None:
    leg = {"hexes": 2, "length": 50.0, "heading": "east", "passes": []}
    assert _mapped_km({"unit": "miles", "land": leg}) == 80
    assert _mapped_km({"unit": "km", "land": leg}) == 50
    assert _mapped_km({"unit": "leagues", "land": leg}) is None
    assert _mapped_km({"unit": "miles", "land": None}) is None
    assert _mapped_km(None) is None


def test_a_place_asked_about_comes_first(pack: SettingPack) -> None:
    import aigm.pipeline.charts as charts

    state = _state(pack, "gullhaven")
    limit = charts.MAX_LINES
    charts.MAX_LINES = 1
    try:
        brief = map_brief(state, pack.atlas, GUIDE, "Is Thorn Landing far?")
    finally:
        charts.MAX_LINES = limit
    assert "- Thorn Landing:" in brief


def test_a_stored_action_keeps_its_route(pack: SettingPack) -> None:
    from aigm.core.events import action_from_json, action_to_json

    state = _state(pack, "gullhaven")
    action = with_route(Action("sail", "ann", {"to": "Thorn Landing"}), state, pack.atlas)
    stored = action_from_json(action_to_json(action))
    assert stored.route == action.route
    assert with_route(stored, state, None) is stored


def test_a_ship_out_at_sea_has_no_spot_on_the_map(pack: SettingPack) -> None:
    state = _state(pack, "gullhaven")
    ship = {"name": "The Gull", "scale": "area", "inside": "gull_island"}
    state.add(Entity("gull", "place", ship))
    state.scene = Scene(location="gull")
    assert map_brief(state, pack.atlas, GUIDE) == ""
    assert route_to(state, pack.atlas, "thorn_landing") is None  # type: ignore[arg-type]


@pytest.mark.parametrize("under_way", [False, True])
def test_no_brief_while_the_party_is_part_way_along(
    pack: SettingPack, under_way: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    usage = Usage(0, 0, 0.0)
    narrator = FakeProvider([Completion("The gulls cry.", usage)])
    providers = Providers(
        FakeProvider([Completion('{"kind":"freeform"}', usage)]),
        narrator,
        FakeProvider([Completion('{"deltas": []}', usage)]),
    )
    state = _state(pack, "gullhaven")
    state.add(Entity("pc", "character", {"name": "Wren"}))
    state.scene = Scene("gullhaven", ["pc"])
    state.party = ["pc"]
    rules = registry.load("simple_d6")
    monkeypatch.setattr(rules, "under_way", lambda state: under_way, raising=False)
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(rules, providers, memory, TurnPrompts.load(), "pc")
        pipeline.atlas = pack.atlas
        pipeline.run("We walk on.", state, 1)
    told = "\n".join(m["content"] for m in narrator.calls[0].messages)
    assert ("The map (D-217)" in told) is not under_way


@pytest.mark.parametrize("under_way", [False, True])
def test_no_new_route_while_the_party_is_part_way_along(
    pack: SettingPack, under_way: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    usage = Usage(0, 0, 0.0)
    intent = {"kind": "travel", "actor": "pc", "params": {"to": "thorn_landing"}}
    providers = Providers(
        FakeProvider([Completion(json.dumps(intent), usage)]),
        FakeProvider([Completion("The gulls cry.", usage)]),
        FakeProvider([Completion('{"deltas": []}', usage)]),
    )
    state = _state(pack, "gullhaven")
    state.add(Entity("pc", "character", {"name": "Wren"}))
    state.scene = Scene("gullhaven", ["pc"])
    state.party = ["pc"]
    rules = registry.load("simple_d6")
    monkeypatch.setattr(rules, "under_way", lambda state: under_way, raising=False)
    seen: list[Action] = []
    resolve = rules.resolve
    rules.resolve = lambda action, *rest: seen.append(action) or resolve(action, *rest)  # type: ignore[method-assign]
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(rules, providers, memory, TurnPrompts.load(), "pc")
        pipeline.atlas = pack.atlas
        pipeline.run("We turn for Thorn Landing.", state, 1)
    assert seen and (seen[0].route is None) is under_way


def test_a_made_spot_must_be_whole_numbers_on_the_map(pack: SettingPack) -> None:
    state = _state(pack, "gullhaven")
    for spot in (["one", 0], [1.5, 2], [99, 99], [3]):
        place = {"name": "Odd", "scale": "location", "at": {"map": "isles", "hex": spot}}
        state.entities["odd"] = Entity("odd", "place", place)
        assert locate(state, pack.atlas, "odd") is None  # type: ignore[arg-type]
    assert map_brief(state, pack.atlas, GUIDE) != ""


def test_the_extractor_cannot_place_a_spot_on_the_map(pack: SettingPack) -> None:
    place = {"kind": "place", "name": "Cove", "scale": "location", "at": {"map": "isles"}}
    made = StateDelta("create", "cove", "", place)
    assert "kept by code" in (check_extracted(made, _state(pack, "gullhaven"), ["pc"]) or "")
