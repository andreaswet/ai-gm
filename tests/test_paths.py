"""A mission's waypoints taken in order (D-184)."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import CAMPAIGN_TARGET, SCENE_TARGET, Entity, GameState, Scene
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.paths import TRAIL, Waypoint, path_brief, path_refusal, trail, trail_deltas
from aigm.ruleset import StateDelta
from aigm.session.settings import SettingPackError, load_setting_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
POINTS = {"tomb": Waypoint("path"), "altar": Waypoint("tomb", 2)}
TEXT = TurnPrompts.load().path
KNOWN = frozenset({"depths", "vault", "path", "tomb", "altar"})


def _state(at: str = "vault", walked: list[str] | None = None) -> GameState:
    """A hub and a mission path holding a tomb, then two unknown waypoints, then an altar."""
    state = GameState(scene=Scene(at, ["pc"]))
    state.add(Entity("depths", "place", {"name": "Depths", "scale": "region"}))
    for pid, name, inside, scale in (
        ("vault", "Vault", "depths", "location"),
        ("path", "Path", "depths", "location"),
        ("tomb", "Tomb", "path", "area"),
        ("altar", "Altar", "path", "area"),
        ("ledge", "Ledge", "path", "area"),  # made in play
        ("stair", "Stair", "path", "area"),  # made in play
    ):
        state.add(Entity(pid, "place", {"name": name, "scale": scale, "inside": inside}))
    state.add(Entity("pc", "character", RS.new_character({"name": "Wren"})))
    state.party = ["pc"]
    if walked is not None:
        state.campaign = {TRAIL: walked}
    return state


def test_a_waypoint_waits_for_the_one_before_it() -> None:
    state = _state()
    assert "past Path" in (path_refusal(state, POINTS, KNOWN, "tomb") or "")
    assert path_refusal(state, POINTS, KNOWN, "path") is None  # the mission's first place
    walked = _state("path", ["vault", "path"])
    assert path_refusal(walked, POINTS, KNOWN, "tomb") is None


def test_unknown_waypoints_come_before_the_next_known_one() -> None:
    at_tomb = _state("tomb", ["vault", "path", "tomb"])
    assert "2 more unknown places" in (path_refusal(at_tomb, POINTS, KNOWN, "altar") or "")
    one = _state("ledge", ["path", "tomb", "ledge"])
    assert "1 more unknown place" in (path_refusal(one, POINTS, KNOWN, "altar") or "")
    two = _state("stair", ["path", "tomb", "ledge", "stair"])
    assert path_refusal(two, POINTS, KNOWN, "altar") is None
    before = _state("tomb", ["ledge", "stair", "path", "tomb"])  # found before the tomb
    assert path_refusal(before, POINTS, KNOWN, "altar") is not None
    been = _state("vault", ["path", "tomb", "altar", "vault"])  # back again later
    assert path_refusal(been, POINTS, KNOWN, "altar") is None


def test_the_trail_keeps_each_first_arrival() -> None:
    state = _state("path", ["vault"])
    (delta,) = trail_deltas(state)
    assert delta.target == CAMPAIGN_TARGET and delta.value[TRAIL] == ["vault", "depths", "path"]
    state.campaign = delta.value
    assert trail_deltas(state) == []
    state.scene.location = "vault"  # back again: already on the trail
    assert trail_deltas(state) == [] and trail(state) == ["vault", "depths", "path"]
    assert trail(_state()) == ["depths", "vault"]  # the party's place counts before saved
    moved = _state("ledge", ["depths"])  # the first turn left the start for a new place
    (delta,) = trail_deltas(moved, "tomb")
    assert delta.value[TRAIL] == ["depths", "path", "tomb", "ledge"]
    (delta,) = trail_deltas(_state("ledge", ["depths"]), "path", "tomb")  # the rules moved it
    assert delta.value[TRAIL] == ["depths", "path", "tomb", "ledge"]


def test_standing_in_an_area_reaches_the_place_around_it() -> None:
    inside = _state("ledge", ["vault", "ledge"])  # straight into an area of the path
    assert path_refusal(inside, POINTS, KNOWN, "tomb") is None


def test_a_campaign_starting_at_a_waypoint_may_go_on() -> None:
    assert path_refusal(_state("path"), POINTS, KNOWN, "tomb") is None


def test_the_brief_names_what_comes_next() -> None:
    at_tomb = _state("tomb", ["path", "tomb"])
    assert "2 unknown waypoints before Altar" in path_brief(at_tomb, POINTS, KNOWN, TEXT)
    found = _state("stair", ["path", "tomb", "ledge", "stair"])
    assert "the next waypoint is Altar" in path_brief(found, POINTS, KNOWN, TEXT)
    assert path_brief(_state(), POINTS, KNOWN, TEXT) == ""  # not on the path yet


def test_a_turn_refuses_a_skipped_waypoint_and_walks_the_trail() -> None:
    usage = Usage(0, 0, 0.0)
    extracted = {"deltas": [], "scene": {"location": "altar", "came_along": []}}
    narrator = FakeProvider([Completion("You look for the way.", usage)])
    providers = Providers(
        FakeProvider([Completion('{"kind":"freeform","foes":[],"surprise":[]}', usage)]),
        narrator,
        FakeProvider([Completion(json.dumps(extracted), usage)]),
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "pc")
        pipeline.waypoints, pipeline.pack_places = POINTS, KNOWN
        result = pipeline.run("I go on to the altar.", _state("tomb", ["path", "tomb"]), 3)
    assert result.state.scene.location == "tomb"
    assert "2 unknown waypoints before Altar" in narrator.calls[0].messages[-1]["content"]
    assert trail(result.state) == ["path", "tomb", "depths"]
    assert result.state.campaign[TRAIL] == ["path", "tomb", "depths"]


def test_a_pack_place_may_name_its_path(tmp_path: Path) -> None:
    folder = tmp_path / "vale"
    folder.mkdir()
    head = 'name = "Vale"\n'
    for pid in ("tomb", "altar"):
        head += f'[[places]]\nid = "{pid}"\nname = "{pid}"\nscale = "location"\n'
        head += 'description = "A room."\n'
    good = head + 'path = { after = "tomb", unknown = 2 }\n'
    assert load_setting_pack(_write(folder, good)).waypoints == {"altar": Waypoint("tomb", 2)}
    for bad in ('{ after = "nowhere" }', '{ after = "tomb", unknown = 9 }', '{ before = "t" }'):
        with pytest.raises(SettingPackError):
            load_setting_pack(_write(folder, head + f"path = {bad}\n"))


def _write(folder: Path, text: str) -> Path:
    (folder / "setting.toml").write_text(text)
    return folder


class _Moves:
    """The sample d20 rules, but every action also moves the party to the ledge."""

    def __getattr__(self, name: str) -> object:
        return getattr(RS, name)

    def resolve(self, action, state, dice):  # type: ignore[no-untyped-def]
        result = RS.resolve(action, state, dice)
        move = StateDelta("set", SCENE_TARGET, "location", "ledge")
        return replace(result, deltas=[*result.deltas, move])


def test_a_place_the_rules_reached_this_turn_counts_for_the_next_move() -> None:
    usage = Usage(0, 0, 0.0)
    climb = {"kind": "test", "actor": "pc", "params": {"skill": "Climbing"}}
    extracted = {"deltas": [], "scene": {"location": "altar", "came_along": []}}
    providers = Providers(
        FakeProvider([Completion(json.dumps(climb), usage)]),
        FakeProvider([Completion("You climb on.", usage)]),
        FakeProvider([Completion(json.dumps(extracted), usage)]),
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(_Moves(), providers, memory, TurnPrompts.load(), "pc")
        pipeline.waypoints = {"altar": Waypoint("tomb", 1)}
        pipeline.pack_places = KNOWN
        result = pipeline.run("I climb over the ledge to the altar.", _state("tomb"), 3)
    assert result.state.scene.location == "altar"
    assert trail(result.state)[-3:] == ["tomb", "ledge", "altar"]
