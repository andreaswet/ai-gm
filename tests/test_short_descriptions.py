"""A person's description stays one short line until they matter (D-152)."""

from aigm.core import Entity, GameState, Scene
from aigm.pipeline.extraction import (
    MINOR_WORDS,
    extractor_entities,
    matters,
    short_description,
    shortened,
)
from aigm.ruleset import StateDelta

LONG = (
    "A wiry woman hunched over a dented tin cup at the Green Kraken's dice table. "
    "Dry-voiced and guarded, she trades gossip for a throw of the dice. She told the "
    "player about the musicians in Death's Head Swamp. Her name is Nell Ketch; a "
    "magistrate once sentenced her."
)
FIRST_TWO = (
    "A wiry woman hunched over a dented tin cup at the Green Kraken's dice table. "
    "Dry-voiced and guarded, she trades gossip for a throw of the dice."
)


def _state(step: int | None = None) -> GameState:
    attrs: dict[str, object] = {"name": "Nell", "description": "A gossip."}
    if step is not None:
        attrs["sheet"] = {"step": step, "wants": "News."}
    return GameState(
        entities={"nell": Entity("nell", "character", attrs)},
        scene=Scene(location=None, present=["nell"]),
    )


def test_whole_sentences_that_fit_are_kept() -> None:
    assert shortened(LONG) == FIRST_TWO
    assert shortened("Short and sweet.") == "Short and sweet."
    one = " ".join(["word"] * 40) + "."
    cut = shortened(one)  # one long sentence is cut by words, and says so
    assert len(cut.split()) == MINOR_WORDS and cut.endswith("…")
    doctor = "Dr. Voss is " + " ".join(["tall"] * 40) + ". Second."
    assert shortened(doctor).startswith("Dr. Voss is tall")  # not just "Dr."


def test_a_new_person_and_a_rewrite_are_cut_until_they_matter() -> None:
    new = StateDelta("create", "tom", "", {"kind": "character", "description": LONG})
    assert short_description(new, _state()).value["description"] == FIRST_TWO
    rewrite = StateDelta("set", "nell", "description", LONG)
    assert short_description(rewrite, _state()).value == FIRST_TWO
    assert short_description(rewrite, _state(step=1)).value == FIRST_TWO
    assert short_description(rewrite, _state(step=2)).value == LONG
    place = StateDelta("create", "inn", "", {"kind": "place", "description": LONG})
    assert short_description(place, _state()) == place


def test_matters_reads_the_sheet_step() -> None:
    assert not matters({}) and not matters({"sheet": {"step": 1}})
    assert matters({"sheet": {"step": 2}})
    assert matters({"companion": True})  # a companion whose sheet never got written


def test_the_extractor_sees_the_sheet_step() -> None:
    assert extractor_entities(_state(step=2), found=[])["nell"]["sheet"]["step"] == 2
