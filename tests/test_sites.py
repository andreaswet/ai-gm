"""Quest sites the AI makes up, placed on the setting's map by code (D-217)."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import CAMPAIGN_TARGET, Entity, GameState
from aigm.core.delta import apply_delta
from aigm.core.hexes import distance
from aigm.core.state import Scene
from aigm.core.worldmap import Atlas, parse_world_map
from aigm.dice import BACKGROUND, Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.llm.prompts import load_fragment
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.charts import (
    AREA,
    LEAD,
    NEAR_NAME,
    VAGUE,
    locate,
    map_brief,
    route_to,
    unheard,
    with_route,
)
from aigm.pipeline.sites import (
    FALSE_LEADS,
    LEARNED,
    MAP_PIECES,
    SITES,
    TORN,
    false_brief,
    false_leads,
    fits,
    learned_deltas,
    made_rumors,
    map_lines,
    open_leads,
    piece_deltas,
    prep_spots,
    site_deltas,
    told_deltas,
    vague_sites,
)
from aigm.ruleset import Action, StateDelta
from aigm.session.settings import SettingPack, load_setting_pack

SALTREACH = Path(__file__).parent.parent / "playtests" / "settings" / "saltreach"


@pytest.fixture(scope="module")
def pack() -> SettingPack:
    return load_setting_pack(SALTREACH)


def _state(pack: SettingPack) -> GameState:
    entities = {p.id: Entity(p.id, p.kind, dict(p.attrs)) for p in pack.places}
    return GameState(entities=entities, scene=Scene(location="gullhaven"))


def _site(name: str, kind: str, area: str, lead: str = "exact") -> dict:
    told = f"They say there is a {kind} on {area}."
    return {"name": name, "type": kind, "description": "A quiet place.", "area": area} | {
        "lead": lead,
        "told": told,
    }


def _made(rows: list[dict], state: GameState, pack: SettingPack, seed: int) -> list:
    """The new places only, without the campaign's secret false-lead record."""
    deltas, bad = site_deltas({SITES: rows}, state, pack.atlas, Dice(seed))
    assert bad == []
    return [d for d in deltas if d.target != CAMPAIGN_TARGET]


def test_a_cove_lands_on_the_coast_of_the_island_named(pack: SettingPack) -> None:
    state = _state(pack)
    deltas = _made([_site("Smugglers' Cove", "cove", "Thornkey")], state, pack, 7)
    assert len(deltas) == 1
    made = deltas[0]
    assert made.target == "smugglers_cove" and made.value["inside"] == "thornkey"
    state = apply_delta(state, made)
    world, spot = locate(state, pack.atlas, "smugglers_cove")  # type: ignore[arg-type, misc]
    assert world.is_coast(spot)
    assert spot in world.feature("Thornkey").hexes  # type: ignore[union-attr]


def test_the_same_seed_gives_the_same_spot(pack: SettingPack) -> None:
    rows = {SITES: [_site("Old Watch", "watchtower", "Gull Island")]}
    first, _ = site_deltas(rows, _state(pack), pack.atlas, Dice(3))
    again, _ = site_deltas(rows, _state(pack), pack.atlas, Dice(3))
    assert first == again


def test_a_wreck_lies_in_water_beside_land_or_on_the_shore(pack: SettingPack) -> None:
    deltas = _made([_site("The Sunk Brig", "wreck", "The Teeth")], _state(pack), pack, 1)
    assert deltas
    world = pack.atlas.maps["isles"]  # type: ignore[union-attr]
    spot = tuple(deltas[0].value["at"]["hex"])
    assert fits(world, spot, "wreck")  # type: ignore[arg-type]


def test_two_sites_never_share_a_hex(pack: SettingPack) -> None:
    deltas = _made([_site(f"Camp {n}", "camp", "Thornkey") for n in "ABC"], _state(pack), pack, 5)
    spots = [tuple(d.value["at"]["hex"]) for d in deltas]
    assert len(spots) == 3 == len(set(spots))


@pytest.mark.parametrize(
    ("row", "why"),
    [
        (_site("Lost Bay", "cove", "Atlantis"), "area must name"),
        (_site("Gullhaven", "cove", "Thornkey"), "already kept"),
        (_site("Odd Spot", "castle", "Thornkey"), "listed type"),
        ({"name": "Bare"}, "listed type"),
        (_site("Lost Camp", [], "Thornkey"), "listed type"),  # type: ignore[arg-type]
        (_site("Odd Spot", "cove", "Thornkey", lead="rough"), "vague (an area)"),
    ],
)
def test_bad_sites_are_refused(pack: SettingPack, row: dict, why: str) -> None:
    deltas, bad = site_deltas({SITES: [row]}, _state(pack), pack.atlas, Dice(1))
    assert deltas == [] and why in bad[0][1]


def test_no_sites_without_a_map(pack: SettingPack) -> None:
    rows = {SITES: [_site("Smugglers' Cove", "cove", "Thornkey")]}
    assert site_deltas(rows, _state(pack), None, Dice(1)) == ([], [])
    assert site_deltas("not json", _state(pack), pack.atlas, Dice(1)) == ([], [])


def test_a_made_site_shows_in_the_map_brief(pack: SettingPack) -> None:
    state = _state(pack)
    deltas = _made([_site("Gull Rock Camp", "camp", "Gull Island")], state, pack, 2)
    state = apply_delta(state, deltas[0])
    assert "- Gull Rock Camp:" in map_brief(state, pack.atlas, load_fragment("map", 1))


def test_a_vague_rumor_shows_an_area_around_the_spot_not_the_spot(pack: SettingPack) -> None:
    state = _state(pack)
    (made,) = _made([_site("Pirate Hoard", "cache", "Thornkey", "vague")], state, pack, 4)
    spot, area = made.value["at"]["hex"], made.value[AREA]
    assert made.value[LEAD] == VAGUE and made.value[NEAR_NAME] == "Thornkey"
    assert 0 < distance(tuple(spot), tuple(area["hex"])) < area["radius"]  # type: ignore[arg-type]
    state = apply_delta(state, made)
    known = locate(state, pack.atlas, "pirate_hoard", known=True)  # type: ignore[arg-type]
    assert known is not None and list(known[1]) == area["hex"]
    brief = map_brief(state, pack.atlas, load_fragment("map", 1), "Where is the Pirate Hoard?")
    assert "- Pirate Hoard: somewhere around Thornkey," in brief
    assert made_rumors(state) == [
        ("They say there is a cache on Thornkey.", "Pirate Hoard, somewhere around Thornkey", None)
    ]


def test_a_vague_lead_sharpens_when_the_narration_tells_the_spot(pack: SettingPack) -> None:
    state = _state(pack)
    (made,) = _made([_site("Pirate Hoard", "cache", "Thornkey", "vague")], state, pack, 4)
    state = apply_delta(state, made)
    assert vague_sites(state) == ["pirate_hoard"]
    narration = 'Marra leans in. "Under the split palm on the north beach, they say."'
    rows = {
        LEARNED: [
            {"site": "pirate_hoard", "quote": "under the split palm on the north beach"},
            {"site": "gullhaven", "quote": "Marra leans in"},
            {"site": ["pirate_hoard"], "quote": "Marra leans in"},
            {"site": "pirate_hoard", "quote": "a quote nobody said"},
        ]
    }
    deltas, bad = learned_deltas(rows, state, pack.atlas, narration)
    assert [(d.target, d.path, d.value) for d in deltas] == [("pirate_hoard", LEAD, "exact")]
    assert [why for _, why in bad] == ["only a vague lead's spot can be learned"] * 3
    bad_quote = {LEARNED: [{"site": "pirate_hoard", "quote": "a quote nobody said"}]}
    assert "quote the narration" in learned_deltas(bad_quote, state, pack.atlas, narration)[1][0][1]


def test_reaching_a_made_site_makes_it_exact_and_found(pack: SettingPack) -> None:
    state = _state(pack)
    (made,) = _made([_site("Pirate Hoard", "cache", "Thornkey", "vague")], state, pack, 4)
    state = apply_delta(state, made)
    assert open_leads(state) == ["pirate_hoard"]
    state.scene = Scene(location="pirate_hoard")
    deltas, _ = learned_deltas({}, state, pack.atlas, "")
    for delta in deltas:
        state = apply_delta(state, delta)
    assert state.entities["pirate_hoard"].attrs[LEAD] == "exact"
    assert open_leads(state) == [] and vague_sites(state) == []


def test_about_one_made_site_in_six_is_false_in_secret(pack: SettingPack) -> None:
    rows = [_site(f"Camp {n}", "camp", "Gull Island") for n in "ABC"]
    false = 0
    for seed in range(60):
        deltas, _ = site_deltas({SITES: rows}, _state(pack), pack.atlas, Dice(seed))
        record = [d.value for d in deltas if d.target == CAMPAIGN_TARGET]
        false += len(record[0][FALSE_LEADS]) if record else 0
    assert 15 <= false <= 45  # 180 sites, about 30 false
    state = _state(pack)
    deltas, _ = site_deltas({SITES: rows}, state, pack.atlas, Dice(0))
    for delta in deltas:
        state = apply_delta(state, delta)
    secret = false_leads(state)
    brief = false_brief(state, secret, load_fragment("false_leads", 1))
    assert (brief != "") is bool(secret)


def test_the_circle_is_never_on_the_spot_and_the_rolls_stay_hidden(pack: SettingPack) -> None:
    for seed in range(30):
        dice = Dice(seed)
        rows = {SITES: [_site("Pirate Hoard", "cache", "Thornkey", "vague")]}
        deltas, _ = site_deltas(rows, _state(pack), pack.atlas, dice)
        made = deltas[0].value
        assert made[AREA]["hex"] != made["at"]["hex"]
        assert all(roll.label.startswith(BACKGROUND) for roll in dice.log)


def test_setting_out_for_a_vague_lead_puts_in_at_the_nearest_known_place(
    pack: SettingPack,
) -> None:
    state = _state(pack)
    (made,) = _made([_site("Pirate Hoard", "cache", "Thornkey", "vague")], state, pack, 4)
    state = apply_delta(state, made)
    action = with_route(Action("travel", "pc", {"to": "Pirate Hoard"}), state, pack.atlas)
    assert action.params["to"] == "thorn_landing"  # not the hoard: its spot is unknown
    assert action.route is not None and action.route["to"] == "thorn_landing"
    # A place prep made nearer the middle isn't where they put in, until they hear of it (D-303).
    spot = {"map": "isles", "hex": made.value[AREA]["hex"]}
    secret = {"name": "Hollow", "scale": "location", "at": spot, "unheard": True}
    hidden = apply_delta(state, StateDelta("create", "hollow", "", {"kind": "place", **secret}))
    action = with_route(Action("travel", "pc", {"to": "Pirate Hoard"}), hidden, pack.atlas)
    assert action.params["to"] == "thorn_landing"
    there = replace(state, scene=Scene(location="thorn_landing"))
    for kind in ("travel", "sail"):  # a search in the story, for any ruleset's trip
        assert with_route(Action(kind, "pc", {"to": "Pirate Hoard"}), there, pack.atlas) is None
    far = {k: v for k, v in made.value.items() if k != "kind"} | {
        AREA: {"hex": [7, 6], "radius": 2}
    }
    state.entities["pirate_hoard"] = Entity("pirate_hoard", "place", far)
    lost = with_route(Action("travel", "pc", {"to": "Pirate Hoard"}), state, pack.atlas)
    assert lost.params["to"] == "Pirate Hoard" and lost.route is None  # nowhere known near


def test_a_vague_cove_inland_middle_still_gets_a_way_by_sea(pack: SettingPack) -> None:
    state = _state(pack)
    cove = {"kind": "place", "name": "Hidden Cove", "scale": "location", "type": "cove"}
    cove |= {"at": {"map": "isles", "hex": [10, 4]}, LEAD: VAGUE, NEAR_NAME: "Thornkey"}
    cove |= {AREA: {"hex": [11, 3], "radius": 2}, "inside": "thornkey"}
    state = apply_delta(state, StateDelta("create", "hidden_cove", "", cove))
    route = route_to(state, pack.atlas, "hidden_cove")  # type: ignore[arg-type]
    assert route is not None and route["water"] is not None


def test_a_vague_lead_puts_in_only_where_the_area_is_reached_the_same_way(
    pack: SettingPack,
) -> None:
    state = _state(pack)
    rows = [_site("Old Shrine", "shrine", "Thornkey", "exact")]
    state = apply_delta(state, _made(rows, state, pack, 5)[0])
    (cove,) = _made([_site("Hidden Cove", "cove", "Thornkey", "vague")], state, pack, 5)
    state = apply_delta(state, cove)
    by_sea = route_to(state, pack.atlas, "hidden_cove")  # type: ignore[arg-type]
    assert by_sea is not None and by_sea["water"] is not None
    action = with_route(Action("sail", "pc", {"to": "Hidden Cove"}), state, pack.atlas)
    assert action is not None and action.route is not None
    assert action.route["water"] is not None  # an inland shrine is no landing by sea


FOUND_ONE = "Marra slides the torn north corner across the table"
CORNERS = ("north corner", "south corner", "east corner", "west corner")


def _torn(pack: SettingPack, pieces: int, seed: int = 4, kind: str = "cache") -> GameState:
    state = _state(pack)
    row = {**_site("Pirate Hoard", kind, "Thornkey", "vague"), "pieces": pieces}
    return apply_delta(state, _made([row], state, pack, seed)[0])


def _piece(
    piece: object = CORNERS[0], site: object = "pirate_hoard", quote: str = FOUND_ONE
) -> dict:
    return {"site": site, "piece": piece, "quote": quote}


def _get(state: GameState, pack: SettingPack, *rows: dict, seed: int = 1) -> tuple:
    out = {MAP_PIECES: list(rows)}
    deltas, bad = piece_deltas(out, state, pack.atlas, FOUND_ONE, Dice(seed))
    for delta in deltas:
        state = apply_delta(state, delta)
    return state, [why for _, why in bad]


@pytest.mark.parametrize("pieces", [2, 3, 4])
def test_each_map_piece_shrinks_the_circle_and_the_last_gives_the_spot(
    pack: SettingPack, pieces: int
) -> None:
    for seed in range(40):
        state = _torn(pack, pieces, seed)
        hoard = state.entities["pirate_hoard"].attrs
        spot, area = tuple(hoard["at"]["hex"]), hoard[AREA]
        assert area["radius"] == pieces + 1
        for corner in CORNERS[: pieces - 1]:
            before, (state, bad) = area, _get(state, pack, _piece(corner), seed=seed)
            area = state.entities["pirate_hoard"].attrs[AREA]
            assert bad == [] and vague_sites(state) == ["pirate_hoard"]
            assert area["radius"] == before["radius"] - 1
            assert 0 < distance(spot, tuple(area["hex"])) < area["radius"]
            # the new circle lies inside the old one
            assert distance(tuple(before["hex"]), tuple(area["hex"])) <= 1
        state, bad = _get(state, pack, _piece(CORNERS[pieces - 1]))
        assert bad == [] and vague_sites(state) == []
        assert open_leads(state) == ["pirate_hoard"]
        assert made_rumors(state)[0][1:] == ("Pirate Hoard", (pieces, pieces))


def test_the_same_seed_gives_the_same_smaller_circle_in_secret(pack: SettingPack) -> None:
    state = _torn(pack, 3)
    out = {MAP_PIECES: [_piece()]}
    dice = Dice(9)
    first, _ = piece_deltas(out, state, pack.atlas, FOUND_ONE, dice)
    again, _ = piece_deltas(out, state, pack.atlas, FOUND_ONE, Dice(9))
    assert first == again and all(r.label.startswith(BACKGROUND) for r in dice.log)


def test_map_pieces_that_dont_fit_are_refused(pack: SettingPack) -> None:
    state = _torn(pack, 2)
    plain = _made([_site("Old Camp", "camp", "Gull Island", "vague")], state, pack, 2)[0]
    state = apply_delta(state, plain)
    state, bad = _get(
        state,
        pack,
        _piece(site="nowhere"),
        _piece(site=["pirate_hoard"]),
        _piece(site="old_camp"),
        _piece(""),
        _piece("one two three four five six seven eight nine"),
        _piece(quote="a quote nobody said"),
        _piece(),
        _piece("North  Corner"),
    )
    assert bad[:3] == ["no map in pieces leads to that place"] * 3
    assert "at most 8 words" in bad[3] and "at most 8 words" in bad[4]
    assert "quote the narration" in bad[5] and "holds that piece already" in bad[6]
    assert state.entities["pirate_hoard"].attrs[TORN] == {"of": 2, "held": ["north corner"]}
    state, bad = _get(state, pack, _piece(CORNERS[1]), _piece(CORNERS[2]))
    assert bad == ["the party holds every piece of that map"]
    assert _get(state, pack, _piece(CORNERS[3]))[1] == bad


def test_a_piece_found_after_the_spot_is_known_is_refused(pack: SettingPack) -> None:
    state = apply_delta(_torn(pack, 3), StateDelta("set", "pirate_hoard", LEAD, "exact"))
    assert _get(state, pack, _piece())[1] == ["the party knows that spot already"]


def test_a_map_has_two_to_four_pieces_and_makes_the_lead_vague(pack: SettingPack) -> None:
    row = _site("Pirate Hoard", "cache", "Thornkey", "exact")
    for wrong in (1, 5, True, "3"):
        rows = {SITES: [{**row, "pieces": wrong}]}
        deltas, bad = site_deltas(rows, _state(pack), pack.atlas, Dice(1))
        assert deltas == [] and "two to four pieces" in bad[0][1]
    (made,) = _made([{**row, "pieces": 2}], _state(pack), pack, 1)
    assert made.value[LEAD] == VAGUE and made.value[TORN] == {"of": 2, "held": []}


def test_a_piece_doesnt_tell_the_spot_the_same_turn(pack: SettingPack) -> None:
    rows = {LEARNED: [{"site": "pirate_hoard", "quote": FOUND_ONE}]}
    state = _torn(pack, 3)
    both = {**rows, MAP_PIECES: [_piece()]}
    deltas, bad = learned_deltas(both, state, pack.atlas, FOUND_ONE)
    assert deltas == [] and "doesn't tell the spot" in bad[0][1]
    assert learned_deltas(rows, state, pack.atlas, FOUND_ONE)[0]  # told later, it counts


def test_a_false_leads_map_still_ends_at_a_real_place(pack: SettingPack) -> None:
    rows = {SITES: [{**_site("Pirate Hoard", "cache", "Thornkey"), "pieces": 2}]}
    for seed in range(60):
        state = _state(pack)
        for delta in site_deltas(rows, state, pack.atlas, Dice(seed))[0]:
            state = apply_delta(state, delta)
        if false_leads(state):
            break
    state, _ = _get(state, pack, _piece(CORNERS[0]), _piece(CORNERS[1]))
    assert false_leads(state) == ["pirate_hoard"] and vague_sites(state) == []
    assert locate(state, pack.atlas, "pirate_hoard", known=True) is not None


def test_the_ai_reads_which_pieces_are_held(pack: SettingPack) -> None:
    state = _torn(pack, 2)
    assert "holds 0 of 2 pieces" in map_lines(state)
    state, _ = _get(state, pack, _piece())
    assert "Pirate Hoard" in map_lines(state)
    assert "holds 1 of 2 pieces: north corner" in map_lines(state)
    assert map_lines(_get(state, pack, _piece(CORNERS[1]))[0]) == ""


def test_a_turn_tells_of_a_torn_map_then_finds_its_pieces(
    pack: SettingPack, tmp_path: Path
) -> None:
    state = _state(pack)
    state.add(Entity("pc", "character", {"name": "Wren"}))
    state.scene.present = ["pc"]
    told = {**_site("Pirate Hoard", "cache", "Thornkey", "vague"), "pieces": 2}
    marra = {"kind": "character", "name": "Marra", "label": "the tavern keeper"}
    new = {"op": "create", "target": "teller", "path": "", "value": marra}
    turns = [
        {"deltas": [new], "scene": {}, SITES: [told], MAP_PIECES: [_piece()]},
        {
            "deltas": [],
            "scene": {},
            MAP_PIECES: [_piece()],
            LEARNED: [{"site": "pirate_hoard", "quote": FOUND_ONE}],
        },
        {"deltas": [], "scene": {}, MAP_PIECES: [_piece(CORNERS[1])]},
    ]
    intent = json.dumps({"kind": "freeform", "actor": "pc", "params": {}})
    providers = Providers(
        FakeProvider([Completion(intent, Usage(1, 1, 0)) for _ in turns]),
        FakeProvider([Completion(FOUND_ONE, Usage(1, 1, 0)) for _ in turns]),
        FakeProvider([Completion(json.dumps(t), Usage(1, 1, 0)) for t in turns]),
    )
    held, told_by = [], []
    with MemoryStore(tmp_path / "c.sqlite") as store:
        pipeline = TurnPipeline(
            registry.load("simple_d6"), providers, store, TurnPrompts.load(), "pc"
        )
        pipeline.atlas = pack.atlas
        pipeline.names = {"Marra": ("Bess",)}  # a quote is checked as it was told
        for seed, _ in enumerate(turns, 1):
            result = pipeline.run("I ask about the map.", state, seed)
            state = result.state
            told_by.append(result.event.narration.split()[0])
            attrs = state.entities["pirate_hoard"].attrs
            held.append((attrs[TORN]["held"], attrs[LEAD]))
    first, both = [CORNERS[0]], [CORNERS[0], CORNERS[1]]
    assert told_by[0] == "Bess"  # renamed this turn, and the piece still counts
    assert held[0] == (first, VAGUE)
    assert held[1] == (first, VAGUE)  # the same piece told again adds nothing
    assert held[2] == (both, "exact")
    asked = [c.messages[-1]["content"] for c in providers.extractor.calls]
    assert "Treasure maps in pieces now:" not in asked[0]
    assert "holds 1 of 2 pieces: north corner" in asked[1]
    assert "Pieces of these maps are still missing" in str(providers.narrator.calls[1].messages)


def _prepped(state: GameState, pack: SettingPack, *rows: dict, seed: int = 1) -> GameState:
    """The state with prep's new places, each inside a region unless the row says otherwise."""
    base = {"kind": "place", "scale": "location", "inside": "thornkey"}
    deltas = [StateDelta("create", r["name"].lower(), "", {**base, **r}) for r in rows]
    for delta in prep_spots(deltas, state, pack.atlas, Dice(seed)):
        state = apply_delta(state, delta)
    return state


def test_a_site_prep_makes_stands_on_its_own_regions_land(pack: SettingPack) -> None:
    (world,) = pack.atlas.maps.values()
    for seed in range(12):
        rows = [
            {"name": "Mine"},
            {"name": "Cove", "type": "cove"},
            {"name": "Hulk", "type": "wreck"},
        ]
        state = _prepped(_state(pack), pack, *rows, seed=seed)
        spots = [locate(state, pack.atlas, sid)[1] for sid in ("mine", "cove", "hulk")]
        assert len({*spots, *world.places.values()}) == 3 + len(world.places)
        assert spots[0] in world.feature("Thornkey").hexes and world.is_coast(spots[1])
        assert fits(world, spots[2], "wreck")
    # A place inside a town has no spot of its own, nor has one on land with no room.
    state = _prepped(_state(pack), pack, {"name": "Cellar", "scale": "area", "inside": "gullhaven"})
    assert "at" not in state.entities["cellar"].attrs


def test_a_typed_site_keeps_to_its_regions_ground() -> None:
    # One row of land with a region near each end: B's half is not for A's hut.
    lands = {"~": {"type": "sea", "water": True}, "g": {"type": "grass"}}
    data = {"name": "Row", "hex_size": 1, "unit": "miles", "lands": lands}
    rows = ["~" * 12, "~" + "g" * 10 + "~", "~" * 12]
    errors: list[str] = []
    places = {"a": [1, 1], "b": [7, 1]}
    world = parse_world_map("row", {**data, "rows": rows, "places": places}, errors)
    assert world is not None, errors
    regions = {r: Entity(r, "place", {"name": r, "scale": "region"}) for r in "ab"}
    row = {"kind": "place", "name": "Hut", "scale": "location", "inside": "a", "type": "hut"}
    for seed in range(12):
        (made,) = prep_spots(
            [StateDelta("create", "hut", "", row)],
            GameState(entities=dict(regions)),
            Atlas({"row": world}),
            Dice(seed),
        )
        assert made.value["at"]["hex"][0] <= 4


def test_a_site_prep_makes_stays_off_the_players_map_until_told(pack: SettingPack) -> None:
    state = _prepped(_state(pack), pack, {"name": "Hollow"})
    assert unheard(state, "hollow")
    assert told_deltas(state, "The hollows of the island are dark.") == []
    (told,) = told_deltas(state, "He whispers of the Hollow, inland.")
    assert not unheard(apply_delta(state, told), "hollow")
    state.scene.location = "hollow"  # found with no word of it
    assert [d.target for d in told_deltas(state, "You stop.")] == ["hollow"]
