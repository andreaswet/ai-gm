"""A game may have a world of its own; the engine never learns what it is made of (D-383)."""

from __future__ import annotations

from pathlib import Path

from aigm import registry
from aigm.core import GameState, Scene
from aigm.pipeline.world import HasWorld, World, world_of
from aigm.ruleset import Action

RULES = Path(__file__).resolve().parents[1] / "playtests" / "rules"
ENGINE = Path(__file__).resolve().parents[1] / "src" / "aigm"


def test_a_game_without_a_world_of_its_own_plays_without_one() -> None:
    ruleset = registry.load("d20", RULES / "sample")
    assert not isinstance(ruleset, HasWorld)
    world, state = world_of(ruleset), GameState(scene=Scene("inn", ["pc"]))
    assert type(world) is World
    at = object()  # nothing looks at the moment
    assert world.asks(state, at) == ("", {})
    assert world.days_pass(state, at) is state
    assert world.comes(state, at) == ([], "")
    assert world.settles(state, at, {}, "pc", True) == (state, "", {})
    assert world.tells(state, at, []) == (state, "")
    assert world.shows(state, "") == "" and not world.reported(state)
    act = Action("wait", "pc")
    assert world.way(act, state, ruleset, None) is act is world.ground(act, state, ruleset, None)
    assert not world.hunting(state, ruleset) and world.between(None) == ((), "")
    assert world.carries(state, ruleset, []) == world.sky(state, ruleset, None, 1) == ""
    assert world.reports(state, ruleset) == ("", {}) and world.told(state, at, {}) is state
    assert world.sea(ruleset, state, None, [], None, "", 1) is None


def test_the_games_name_the_fields_of_their_own_in_a_setting_pack() -> None:
    assert registry.pack_fields("person").keys() == {"captain"}
    assert registry.pack_fields("place").keys() == {"works"}
    assert registry.pack_fields("person")["captain"]({"temper": "odd"})[1]
    assert registry.pack_fields("place")["works"]("no")[1]


def test_the_engine_never_imports_a_game() -> None:
    for path in ENGINE.rglob("*.py"):
        if "rulesets" not in path.relative_to(ENGINE).parts:
            assert "aigm.rulesets" not in path.read_text(encoding="utf-8").replace(
                'import_module(f"aigm.rulesets.', ""
            ), path
