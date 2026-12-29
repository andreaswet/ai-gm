"""Finding earlier turns by their words (#1403)."""

from __future__ import annotations

from aigm.web.journal import find_turns


def turn(number: int = 1, **told: object) -> dict:
    empty = {"actor": "Wren", "words": "", "narration": [], "test": None, "attacks": []}
    return empty | {"turn": number, "rolls": [], "cards": [], "items": [], "entered": None} | told


def said(speaker: str | None, *runs: str) -> list[dict]:
    texts = [{"text": run, "bold": False, "italic": False} for run in runs]
    return [{"speaker": speaker, "manner": None, "runs": texts}]


def test_every_word_must_be_in_the_turn_and_capitals_and_accents_do_not_count() -> None:
    turns = [
        turn(2, narration=said("Señor Åke", "The rum is ", "behind", " the church.")),
        turn(1, words="I ask for rum"),
    ]
    assert [t["turn"] for t in find_turns(turns, "RUM")] == [2, 1]
    assert [t["turn"] for t in find_turns(turns, "senor ake rum")] == [2]
    assert [t["turn"] for t in find_turns(turns, "rum behind")] == [2]  # across bold words
    assert find_turns(turns, "rum gold") == []
    assert find_turns([turn(words="The captain’s Søren")], "captain's soren")


def test_throws_results_and_places_are_searched_but_not_what_the_player_never_sees() -> None:
    card = {"title": "Wren → Imp", "outcome": "Critical", "subtitle": "Cutlass", "notes": []}
    card |= {"parts": [{"label": "Bite", "total": "Defended", "lines": []}], "tags": ["hidden_tag"]}
    card |= {"versus": {"roll": "20", "target": "12", "margin": "a natural 20"}}
    card |= {"health": [{"name": "Bosun", "before": 8, "after": 3}]}
    blow = {"attacker": "Imp", "target": "Wren", "hit": True, "damage": 4}
    place = {"id": "secret_cove", "name": "The Cove", "description": "Smells of tar."}
    turns = [turn(cards=[card], rolls=[], entered=place, attacks=[blow])]
    turns[0]["rolls"] = [{"label": "Clear the pier", "results": [17]}]
    for words in ("imp critical", "cutlass", "clear pier 17", "cove tar", "natural against"):
        assert find_turns(turns, words), words
    for words in ("bosun", "bite defended", "4 damage"):
        assert find_turns(turns, words), words
    assert find_turns(turns, "secret_cove") == find_turns(turns, "hidden_tag") == []


def test_the_excerpt_is_short_and_holds_the_match_as_it_was_written() -> None:
    words = "far away and long ago " * 5 + "stood Señora  Ruiz\nand waited " + "for a ship " * 20
    piece = find_turns([turn(words=words)], "senora")[0]["excerpt"]
    assert piece["match"] == "Señora"
    assert piece["before"].startswith("…") and piece["before"].endswith("ago stood ")
    assert piece["after"].startswith(" Ruiz and waited") and piece["after"].endswith("…")
    assert len("".join(piece.values())) <= 82
    whole = find_turns([turn(words="Straße")], "strasse")[0]["excerpt"]
    assert whole == {"before": "", "match": "Straße", "after": ""}
