"""Overused names made rarer (issue #232)."""

from __future__ import annotations

import copy
import json
import shutil
from functools import partial
from pathlib import Path

import pytest

from aigm.core import Entity, GameState, Scene
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPrompts, replay
from aigm.pipeline.names import rarer_names
from aigm.session import CampaignSession
from aigm.session.campaign import use_setting
from aigm.session.settings import SettingPackError, load_setting_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "settings" / "brackenreach"
NAMES = {"Elara": ("Ysolde", "Brenna")}
USAGE = Usage(0, 0, 0.0)


def _new(name: str, eid: str = "healer") -> dict:
    return {"op": "create", "target": eid, "path": "", "value": {"kind": "character", "name": name}}


def _state() -> GameState:
    state = GameState(scene=Scene("inn", []))
    state.add(Entity("inn", "place", {"name": "The Inn", "scale": "location"}))
    state.add(Entity("cook", "character", {"label": "the cook"}))
    return state


def _swap(seed: int, proposals: list, state: GameState | None = None) -> tuple[list, str]:
    proposals = copy.deepcopy(proposals)
    text = rarer_names(proposals, "Elara Vane smiles.", state or _state(), NAMES, Dice(seed))
    return proposals, text


def test_swap_and_keep_both_happen_and_repeat_from_the_seed() -> None:
    results = {seed: _swap(seed, [_new("Elara Vane")]) for seed in range(40)}
    names = {p[0]["value"]["name"] for p, _ in results.values()}
    assert "Elara Vane" in names and names - {"Elara Vane"} <= {"Ysolde Vane", "Brenna Vane"}
    assert len(names) == 3
    kept = sum(p[0]["value"]["name"] == "Elara Vane" for p, _ in results.values())
    assert 3 <= kept <= 20  # about one in four
    for seed, (proposals, text) in results.items():
        assert _swap(seed, [_new("Elara Vane")]) == (proposals, text)
        assert text == f"{proposals[0]['value']['name']} smiles."  # the story matches


def test_naming_an_unnamed_known_person_counts_as_new() -> None:
    named = {"op": "create", "target": "cook", "path": "name", "value": "Elara"}
    swapped = [p for seed in range(20) for p in _swap(seed, [named])[0]]
    assert {p["value"] for p in swapped} == {"Elara", "Ysolde", "Brenna"}


def test_known_names_and_other_names_are_untouched() -> None:
    state = _state()
    state.add(Entity("elara", "character", {"name": "Elara"}))
    for seed in range(10):
        assert _swap(seed, [_new("Elara Vane")], state)[0][0]["value"]["name"] == "Elara Vane"
        assert _swap(seed, [_new("Mira")])[0][0]["value"]["name"] == "Mira"
    rename = {"op": "set", "target": "elara", "path": "description", "value": "Elara"}
    assert _swap(0, [rename], state)[0] == [rename]


def test_bad_tables_are_refused(tmp_path: Path) -> None:
    pack = tmp_path / "pack"
    shutil.copytree(SAMPLE, pack)
    text = (pack / "setting.toml").read_text().split("[rarer_names]")[0]
    (pack / "setting.toml").write_text(text + '[rarer_names]\nElara = "Ysolde"\n')
    with pytest.raises(SettingPackError, match="rarer_names"):
        load_setting_pack(pack)


def test_a_campaign_saves_and_shows_the_swapped_name(tmp_path: Path) -> None:
    def providers(text: str) -> Providers:
        out = {"deltas": [_new("Elara", "healer")], "scene": {"came_along": []}}
        return Providers(
            FakeProvider([Completion('{"kind":"freeform","foes":[]}', USAGE)]),
            FakeProvider([Completion("Elara waves from the bank.", USAGE)]),
            FakeProvider([Completion(json.dumps(out), USAGE)]),
        )

    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "settings" / "brackenreach")
    names = set()
    for seed in range(8):
        game = CampaignSession.create(
            tmp_path / f"c{seed}.sqlite3",
            "simple_d6",
            "Ash",
            seed,
            providers_factory=providers,
            setting_id="brackenreach",
            data_dir=data,
        )
        before = game._state.copy()
        shutil.copy(game.path, tmp_path / "scratch.sqlite3")
        result = game.play_turn("I look around")
        name = game._state.entities["healer"].attrs["name"]
        assert result.narration == f"{name} waves from the bank."
        names.add(name)
        with MemoryStore(game.path) as store:
            event = list(store.iter_events())[-1]
        with MemoryStore(tmp_path / "scratch.sqlite3") as scratch:
            again = replay(
                event,
                before,
                ruleset=game.ruleset,
                memory=scratch,
                prompts=TurnPrompts.load(),
                player_id=game._player_id,
                prepare=partial(use_setting, setting=game.setting, state=before),
            )
        assert again.event.narration == event.narration
        assert again.state.entities["healer"].attrs["name"] == name
        (tmp_path / "scratch.sqlite3").unlink()
    assert names - {"Elara"}
