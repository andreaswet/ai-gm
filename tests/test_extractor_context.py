"""The extractor sees only what it can use (D-151)."""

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
