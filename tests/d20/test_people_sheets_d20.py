"""The parts of ``tests/test_people_sheets.py`` that play with the d20 rules."""

from __future__ import annotations

from pathlib import Path

from test_people_sheets import RULES, SHEET_ONE, Script, game

from aigm import registry
from aigm.dice import Dice
from aigm.pipeline.people import (
    SHEET,
)
from aigm.ruleset import PeopleSeeds


def test_the_same_seed_gives_the_same_type_kin_and_profession(tmp_path: Path) -> None:
    picks = []
    for run in ("a", "b"):
        script = Script([SHEET_ONE, SHEET_ONE])
        session = game(tmp_path / run, script, "d20", "sample")
        session.play_turn("I walk into the forge")
        sheet = session._state.entities["brannoc"].attrs[SHEET]
        picks.append({k: sheet[k] for k in ("personality", "kin", "age")})
    assert picks[0] == picks[1]
    assert picks[0]["kin"] in ("marsh-folk", "hill-folk", "river-folk")
    assert picks[0]["age"] in ("young", "adult", "old")


def test_the_d20_ruleset_seeds_people_from_its_pack() -> None:
    rs = registry.load("d20", RULES / "sample")
    assert isinstance(rs, PeopleSeeds)
    assert rs.person_seed(Dice(5), {}) == rs.person_seed(Dice(5), {})
    assert not isinstance(registry.load("simple_d6"), PeopleSeeds)
    # A mostly-river town: the place's own weights come first; 0 rules a kin out.
    local = {"river-folk": 9, "marsh-folk": 0}
    kin = {rs.person_seed(Dice(n), local)["kin"] for n in range(60)}
    assert kin == {"river-folk", "hill-folk"}
