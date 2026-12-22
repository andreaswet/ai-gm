"""Quest sites the AI makes up, placed on the setting's map by code (D-217)."""

from dataclasses import replace
from pathlib import Path

import pytest

from aigm.core import CAMPAIGN_TARGET, Entity, GameState
from aigm.core.delta import apply_delta
from aigm.core.hexes import distance
from aigm.core.state import Scene
from aigm.dice import BACKGROUND, Dice
from aigm.llm.prompts import load_fragment
from aigm.pipeline.charts import (
    AREA,
    LEAD,
    NEAR_NAME,
    VAGUE,
    locate,
    map_brief,
    route_to,
    with_route,
)
from aigm.pipeline.sites import (
    FALSE_LEADS,
    LEARNED,
    SITES,
    false_brief,
    false_leads,
    fits,
    learned_deltas,
    made_rumors,
    open_leads,
    site_deltas,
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
        ("They say there is a cache on Thornkey.", "Pirate Hoard, somewhere around Thornkey")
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
