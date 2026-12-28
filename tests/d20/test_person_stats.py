"""Named people get a profession and a few skills, picked by the AI and set by code (#329)."""

from __future__ import annotations

from pathlib import Path

from test_people_sheets import SHEET_ONE, Script, game

from aigm import registry
from aigm.pipeline.people import SHEET
from aigm.ruleset import PersonStats
from aigm.rulesets.d20 import D20

SAMPLE = Path(__file__).resolve().parents[2] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20) and isinstance(RS, PersonStats)
STATS = {"profession": "innkeeper", "skills": ["Noticing", "Pleading"]}


def test_picks_from_the_lists_get_the_packs_level() -> None:
    stats, why = RS.person_stats(
        {**STATS, "magic": {"school": "Tidecraft", "spells": ["Brine dart"]}}
    )
    assert why is None
    assert stats == {
        "profession": "innkeeper",
        "skills": {"Noticing": 12, "Pleading": 12, "Tidecraft": 12},
        "magic": {"school": "Tidecraft", "spells": ["Brine dart"]},
    }
    mastered, _ = RS.person_stats({"profession": "drifter", "skills": ["Blades", "Sneaking"],
                                   "abilities": ["Quick exit"]})  # fmt: skip
    assert mastered["abilities"] == ["Quick exit"]
    assert "innkeeper" in RS.person_stats_schema()["properties"]["profession"]["enum"]


def test_picks_off_the_lists_are_refused() -> None:
    for bad in (
        {**STATS, "profession": "wizard-king"},
        {**STATS, "skills": ["Noticing"]},
        {**STATS, "skills": ["Noticing", "Juggling"]},
        {**STATS, "abilities": ["Quick exit"]},  # a drifter's, not an innkeeper's
        {**STATS, "magic": {"school": "Necromancy", "spells": []}},
    ):
        assert RS.person_stats(bad)[1] is not None
    assert not isinstance(registry.load("simple_d6"), PersonStats)


def test_a_named_person_gets_stats_that_their_rolls_use(tmp_path: Path) -> None:
    script = Script([{**SHEET_ONE, "stats": STATS}, {**SHEET_ONE, "stats": {"profession": "x"}}])
    session = game(tmp_path, script, "d20", "sample")
    session.play_turn("I walk into the forge")
    schema = script.writers[-1].calls[0].json_schema
    assert "stats" in schema["required"]
    smith = session._state.entities["brannoc"].attrs
    assert smith["profession"] == "innkeeper" and smith["skills"]["Pleading"] == 12
    assert RS._target(smith, "Pleading", "Brannoc", npc=True) == ("PRE", 12)
    tova = session._state.entities["tova"].attrs  # a bad pick: the sheet stays, no stats
    assert SHEET in tova and "profession" not in tova
