"""A setting's smaller stories, beside its adventure (D-344)."""

import json
import shutil
from functools import partial
from pathlib import Path

import pytest

from aigm.core import Entity, GameState, apply_delta
from aigm.core.standing import RELATIONSHIP, standing
from aigm.core.state import LAST_PLACE, Scene
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPrompts, replay
from aigm.pipeline.endings import SIDE, Ending, side_story_brief, side_story_deltas
from aigm.pipeline.extraction import HOME as HOME_PLACE
from aigm.pipeline.when import When
from aigm.session import CampaignSession, fake_providers
from aigm.session.campaign import use_setting
from aigm.session.settings import SettingPackError, load_setting_pack

SAMPLE = Path(__file__).parents[1] / "playtests" / "settings" / "brackenreach"
HOME = Ending(
    "home",
    When(at={"maid": "mill"}),
    "The maid is home.",
    places={"mill": "A mill with a light in the window."},
    standing={"reeve": 20},
)
FREED = Ending("freed", When(dead=("wolf",)), "The wolf is dead.", goes=(("reeve", "keep"),))


def _state() -> GameState:
    state = GameState(scene=Scene("mill", ["pc", "reeve"]))
    for pid in ("mill", "keep"):
        state.add(Entity(pid, "place", {"name": pid, "description": "As ever."}))
    for eid in ("pc", "reeve", "maid", "wolf"):
        state.add(Entity(eid, "character", {"name": eid, LAST_PLACE: "keep"}))
    state.entities["reeve"].attrs[RELATIONSHIP] = {"score": 10, "lost": 0}
    return state


def _turn(state: GameState) -> tuple[GameState, str]:
    state.turn += 1
    for delta in side_story_deltas(state, [HOME, FREED]):
        state = apply_delta(state, delta)
    return state, side_story_brief(state, [HOME, FREED], "Told:")


def test_a_story_ends_once_and_changes_the_world() -> None:
    state, told = _turn(_state())
    assert told == "" and SIDE not in (state.campaign or {})
    state.entities["maid"].attrs[LAST_PLACE] = "mill"
    state, told = _turn(state)
    assert told == "\nTold:\n- The maid is home."
    assert state.entities["mill"].attrs["description"] == "A mill with a light in the window."
    assert standing(state.entities["reeve"].attrs) == 30
    state, told = _turn(state)
    assert told == "" and standing(state.entities["reeve"].attrs) == 30


def test_two_stories_that_end_together_are_both_told_then() -> None:
    state = _state()
    state.scene = Scene("mill", ["pc"])
    state.entities["maid"].attrs[LAST_PLACE] = "mill"
    state.entities["wolf"].attrs["dead"] = True
    state, told = _turn(state)
    assert told == "\nTold:\n- The maid is home.\n- The wolf is dead."
    assert state.campaign[SIDE] == {"home": 1, "freed": 1}
    assert state.entities["reeve"].attrs[LAST_PLACE] == "keep"
    assert _turn(state)[1] == ""


def test_what_one_story_changes_counts_for_the_next() -> None:
    lost = Ending("lost", When(at={"maid": "mill"}), "The reeve drowns.", dies=("reeve",))
    wed = Ending("wed", When(at={"maid": "mill"}), "They wed.", needs=("reeve",))
    state = _state()
    state.entities["maid"].attrs[LAST_PLACE] = "mill"
    for delta in side_story_deltas(state, [lost, wed]):
        state = apply_delta(state, delta)
    assert set(state.campaign[SIDE]) == {"lost"}


def test_who_goes_home_with_the_party_lives_there_and_stays_in_the_scene() -> None:
    state = _state()
    state.entities["wolf"].attrs["dead"] = True
    state, _ = _turn(state)
    assert state.entities["reeve"].attrs[HOME_PLACE] == "keep"
    assert "reeve" in state.scene.present


def test_who_dies_in_it_does_so_before_the_party_and_only_once() -> None:
    rest = Ending(
        "rest", When(at={"maid": "mill"}), "He is at rest.", dies=("reeve",), needs=("reeve",)
    )
    state = _state()
    state.entities["maid"].attrs[LAST_PLACE] = "mill"
    deltas = side_story_deltas(state, [rest])
    for delta in deltas:
        state = apply_delta(state, delta)
    assert state.entities["reeve"].attrs["dead"] is True and state.scene.present == ["pc"]
    state = _state()
    state.entities["maid"].attrs[LAST_PLACE] = "mill"
    state.entities["reeve"].attrs["dead"] = True
    assert side_story_deltas(state, [rest]) == []  # killed before it could come to this


TOML = """
[[side_stories]]
id = "ferry_runs"
on = { at = { osk_ferryman = "reedcross" } }
text = "The ferryman is back at his rope."
standing = { osk_ferryman = 10 }
"""


def test_a_campaign_that_began_without_the_story_tells_it_and_replays_the_same(
    tmp_path: Path,
) -> None:
    data = tmp_path / "data"
    pack = shutil.copytree(SAMPLE, data / "settings" / "brackenreach") / "setting.toml"
    path, usage = tmp_path / "c.sqlite3", Usage(0, 0, 0.0)
    create = partial(CampaignSession.create, path, "simple_d6", "Ann", 1, data_dir=data)
    create(providers_factory=fake_providers, setting_id="brackenreach")
    pack.write_text(pack.read_text() + TOML)
    told = []
    for scene in ({"location": "reedcross", "arrived": ["osk_ferryman"]}, {}, {}):
        report = {"deltas": [], "scene": {"came_along": [], "arrived": [], **scene}}
        narrator = FakeProvider([Completion("So it goes.", usage)] * 3)
        models = Providers(
            FakeProvider([Completion('{"kind":"freeform"}', usage)] * 3),
            narrator,
            FakeProvider([Completion(json.dumps(report), usage)] * 3),
        )
        game = CampaignSession.open(
            path, providers_factory=lambda _, models=models: models, data_dir=data
        )
        before = game._state.copy()
        shutil.copy(path, tmp_path / "scratch.sqlite3")
        game.play_turn("I act.")
        told.append("The ferryman is back at his rope." in str(narrator.calls[0].messages))
        with MemoryStore(path) as store:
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
        assert again.state.to_json() == game._state.to_json()
    assert told == [False, True, False]


@pytest.mark.parametrize(
    ("good", "bad", "why"),
    [
        ('osk_ferryman = "reedcross" }', 'nobody = "reedcross" }', "side story ferry_runs on at"),
        ("on = {", "when = {", "unknown fields when"),
        ("standing = {", 'needs = ["reedcross"]\nstanding = {', "needs must name people"),
        ("The ferryman is", "The ferryman is" + " so" * 60, "at most 60 words"),
    ],
)
def test_a_bad_side_story_is_refused(tmp_path: Path, good: str, bad: str, why: str) -> None:
    assert good in TOML
    pack = shutil.copytree(SAMPLE, tmp_path / "brackenreach")
    toml = pack / "setting.toml"
    toml.write_text(toml.read_text() + TOML.replace(good, bad))
    with pytest.raises(SettingPackError, match=why):
        load_setting_pack(pack)
