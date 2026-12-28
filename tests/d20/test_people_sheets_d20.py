"""The parts of ``tests/test_people_sheets.py`` that play with the d20 rules."""

from __future__ import annotations

from pathlib import Path

from test_people_sheets import RULES, SHEET_ONE, Script, game

from aigm import registry
from aigm.core.state import Entity
from aigm.dice import Dice
from aigm.pipeline.own import own_systems
from aigm.pipeline.people import (
    SHEET,
)
from aigm.ruleset import PeopleSeeds
from aigm.rulesets.d20.placed import PACK_FIELDS, local_kin
from aigm.session.campaign import _bond_side
from aigm.session.settings import load_setting_pack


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
    assert rs.person_seed(Dice(5), []) == rs.person_seed(Dice(5), [])
    assert not isinstance(registry.load("simple_d6"), PeopleSeeds)
    # A mostly-river town: the place's own weights come first; 0 rules a kin out.
    local = {"river-folk": 9, "marsh-folk": 0}
    town, region = {"name": "Ford"}, {"kin": local}
    kin = {rs.person_seed(Dice(n), [town, region])["kin"] for n in range(60)}
    assert kin == {"river-folk", "hill-folk"}


def test_the_kin_weights_around_a_place_reach_the_roll_in_a_turn(tmp_path: Path) -> None:
    for kin in ("marsh-folk", "hill-folk", "river-folk"):
        session = game(tmp_path / kin, Script([SHEET_ONE, SHEET_ONE]), "d20", "sample")
        weights = {k: 0 for k in ("marsh-folk", "hill-folk", "river-folk")} | {kin: 1}
        vale = {"name": "The Vale", "scale": "region", "kin": weights}
        session._state.add(Entity("vale", "place", vale))
        forge = {"name": "The Forge", "scale": "location", "inside": "vale"}
        session._state.add(Entity("forge", "place", forge))
        session.play_turn("I walk into the forge")
        assert session._state.entities["brannoc"].attrs[SHEET]["kin"] == kin


def test_the_nearest_place_with_kin_weights_counts() -> None:
    near, far = {"kin": {"river-folk": 9}}, {"kin": {"hill-folk": 1}}
    assert local_kin([{}, near, far]) == {"river-folk": 9}
    # Junk from anywhere else is ignored.
    assert local_kin([{"kin": {"river-folk": "lots", "marsh-folk": -1}}, far]) == {"hill-folk": 1}
    assert local_kin([{"kin": "many"}]) == {}


def test_a_setting_pack_may_weight_the_kin_of_a_place(tmp_path: Path) -> None:
    folder = tmp_path / "vale"
    folder.mkdir()
    (folder / "setting.toml").write_text(
        'name = "Vale"\n[[places]]\nid = "vale"\nname = "The Vale"\nscale = "region"\n'
        'description = "Green and wet."\nkin = { river-folk = 9, marsh-folk = 0 }\n'
    )
    (place,) = load_setting_pack(folder).places
    assert place.attrs["kin"] == {"river-folk": 9, "marsh-folk": 0}
    check = PACK_FIELDS["place"]["kin"]
    weights = {"river-folk": 9, "marsh-folk": 0}
    assert check(weights) == (weights, [])
    for bad in ({}, {"river-folk": -1}, {"river-folk": 1, "hill-folk": "two"}, "river-folk"):
        value, why = check(bad)
        assert value is None and why


def test_a_bond_suggestion_reads_a_heros_kin_and_profession_in_d20_only() -> None:
    hero = {"name": "Wren", "kin": "hill-folk", "profession": "ferryhand", "age": "old"}
    d20 = own_systems(registry.load("d20", RULES / "sample"))
    assert _bond_side(hero, d20.about) == "Wren; kin: hill-folk; profession: ferryhand; age: old"
    assert _bond_side(hero, own_systems(object()).about) == "Wren; age: old"
