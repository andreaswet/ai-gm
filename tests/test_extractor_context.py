"""The extractor sees only what it can use (D-151)."""

import json

from aigm.core import Entity, GameState, Scene
from aigm.pipeline.extraction import extractor_entities

SHEET = {"looks": "Tall.", "past": "A long story.", "wants": "The ferry.", "secret": "Hid it."}


def _state() -> GameState:
    def place(name: str, scale: str, inside: str | None = None) -> dict[str, object]:
        attrs: dict[str, object] = {"name": name, "scale": scale, "position": {"x": 1, "y": 2}}
        return {**attrs, "inside": inside} if inside else attrs

    return GameState(
        entities={
            "pc": Entity("pc", "character", {"name": "Ash"}),
            "mira": Entity("mira", "character", {"name": "Mira", "sheet": SHEET}),
            "hermit": Entity("hermit", "character", {"label": "a far-off hermit"}),
            "vale": Entity("vale", "place", place("The Vale", "region")),
            "hills": Entity("hills", "place", place("The Hills", "region")),
            "dock": Entity("dock", "place", place("The Dock", "location", "vale")),
            "mill": Entity("mill", "place", place("The Mill", "location", "vale")),
            "fort": Entity("fort", "place", place("The Fort", "location", "hills")),
        },
        scene=Scene(location="dock", present=["pc", "mira"]),
    )


def test_full_records_leave_out_map_positions_and_most_of_the_sheet() -> None:
    shown = extractor_entities(_state(), found=[])
    assert "position" not in shown["dock"]
    assert shown["mira"]["sheet"] == {"wants": "The ferry.", "secret": "Hid it."}


def test_places_outside_the_region_get_no_line_unless_search_finds_them() -> None:
    shown = extractor_entities(_state(), found=[])
    assert shown["mill"] == "place: The Mill"
    assert shown["hermit"] == "character: a far-off hermit"  # people stay, for recognition
    assert "fort" not in shown and "hills" not in shown
    assert extractor_entities(_state(), found=["fort"])["fort"]["name"] == "The Fort"


def test_every_place_gets_a_line_when_the_player_is_in_no_region() -> None:
    state = _state()
    state.scene.location = None
    assert extractor_entities(state, found=[])["fort"] == "place: The Fort"


def _people(state: GameState) -> GameState:
    def person(name: str, **where: str) -> Entity:
        return Entity(name.lower(), "character", {"name": name, **where})

    for entity in (
        person("Tam", last_place="fort"),  # last seen in the hills
        person("Una", last_place="mill"),  # last seen in the vale
        person("Vik", home="fort"),  # never seen, lives in the hills
        person("Wyn", last_place="mill", home="fort"),  # last seen wins over home
    ):
        state.add(entity)
    return state


def test_people_last_seen_outside_the_region_get_no_line_unless_found() -> None:
    shown = extractor_entities(_people(_state()), found=[])
    assert "tam" not in shown and "vik" not in shown  # D-207
    assert shown["una"] == "character: Una" and shown["wyn"] == "character: Wyn"
    assert shown["hermit"] == "character: a far-off hermit"  # no known place: kept
    found = extractor_entities(_people(_state()), found=["tam"])
    assert found["tam"] == {"kind": "character", "name": "Tam", "last_place": "fort"}


def test_far_people_keep_their_line_near_a_lead_or_with_no_region() -> None:
    assert extractor_entities(_people(_state()), found=[], leads=["fort"])["tam"]
    state = _people(_state())
    state.scene.location = None
    assert extractor_entities(state, found=[])["tam"] == "character: Tam"


def test_far_away_crowds_do_not_grow_the_extractor_input() -> None:
    small = json.dumps(extractor_entities(_people(_state()), found=[]))
    state = _people(_state())
    for n in range(2000):
        state.add(Entity(f"npc{n}", "character", {"name": f"Npc {n}", "last_place": "fort"}))
    big = extractor_entities(state, found=[])
    assert json.dumps(big) == small
    assert extractor_entities(state, found=[]) == big  # the same every time
