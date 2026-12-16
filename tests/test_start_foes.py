"""Starts that place foes, and loosely named targets (D-129, issue #532)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from aigm.core import Entity, GameState
from aigm.core.events import action_from_json, action_to_json
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline.companions import COMPANION
from aigm.pipeline.intent import (
    START_FOE,
    _parse_foes,
    loose_id,
    start_foes_in,
    with_loose_target,
)
from aigm.pipeline.turn import Providers, TurnPipeline, TurnPrompts, TurnResult
from aigm.ruleset import START_DISTANCE, Action, Foe
from aigm.rulesets.d20 import with_rules_pack
from aigm.session import CampaignSession
from aigm.session.providers import fake_providers
from aigm.session.settings import SettingPackError, load_setting_pack

SETTING_SAMPLE = Path(__file__).parents[1] / "playtests" / "settings" / "brackenreach"
RULES_SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
USAGE = Usage(0, 0, 0.0)
FOES = '\n[[starts.foes]]\nkind = "cutpurse"\ncount = "party"\nname = "River thief"\n'


def _pack(tmp_path: Path, foes: str = FOES) -> Path:
    pack = shutil.copytree(SETTING_SAMPLE, tmp_path / "data" / "settings" / "brackenreach")
    toml = pack / "setting.toml"
    text = toml.read_text()
    at = text.index('pace = "action"') + len('pace = "action"\n')
    toml.write_text(text[:at] + foes + text[at:])
    return pack


def test_a_start_lists_its_foes(tmp_path: Path) -> None:
    starts = {s.id: s for s in load_setting_pack(_pack(tmp_path)).starts}
    (foe,) = starts["ferry_brawl"].foes
    assert (foe.kind, foe.count, foe.name) == ("cutpurse", "party", "River thief")


@pytest.mark.parametrize("count", ["0", '"many"', "13"])
def test_a_bad_foe_count_is_refused(tmp_path: Path, count: str) -> None:
    pack = _pack(tmp_path, f'\n[[starts.foes]]\nkind = "cutpurse"\ncount = {count}\n')
    with pytest.raises(SettingPackError, match="foe count"):
        load_setting_pack(pack)


def test_the_start_foes_are_present_from_the_first_turn(tmp_path: Path) -> None:
    _pack(tmp_path)
    game = CampaignSession.create(
        tmp_path / "c.sqlite3",
        "simple_d6",
        "Ash",
        1,
        providers_factory=fake_providers,
        setting_id="brackenreach",
        data_dir=tmp_path / "data",
        start="ferry_brawl",
        more_names=["Bo"],
    )
    state = game._state
    foes = [state.entities[e] for e in state.scene.present if START_FOE in state.entities[e].attrs]
    assert [f.attrs["name"] for f in foes] == ["River thief 1", "River thief 2"]
    assert {f.attrs[START_FOE] for f in foes} == {"cutpurse"}


def _state() -> GameState:
    state = GameState()
    state.add(Entity("pc", "character", {"name": "Qwucksum"}))
    state.add(Entity("goblin_archer", "character", {"name": "Goblin archer"}))
    state.add(Entity("drigel", "character", {"name": "Drigel Weatherman"}))
    state.add(Entity("goblin_shaman", "character", {"name": "Goblin shaman"}))
    state.scene.present = ["pc", "goblin_archer", "drigel"]
    return state


def test_a_loose_name_finds_the_one_present_character() -> None:
    state = _state()
    present = state.scene.present
    assert loose_id("the goblin", state, present) == "goblin_archer"
    assert loose_id("Goblin-Archer", state, present) == "goblin_archer"
    assert loose_id("drigel", state, present) == "drigel"
    assert loose_id("troll", state, present) is None
    state.scene.present.append("goblin_shaman")
    assert loose_id("the goblin", state, state.scene.present) is None  # never guesses


def test_an_attack_on_the_goblin_targets_the_goblin_archer() -> None:
    action = with_loose_target(Action("attack", "pc", {"target": "goblin"}), _state())
    assert action.params == {"target": "goblin_archer"}
    unknown = Action("attack", "pc", {"target": "troll"})
    assert with_loose_target(unknown, _state()) is unknown


def test_start_foes_join_the_first_turn_with_their_kind() -> None:
    state = _state()
    state.entities["goblin_archer"].attrs[START_FOE] = "goblin-scout"
    assert start_foes_in(state, ()) == (Foe("goblin_archer", kind="goblin-scout"),)
    named = _parse_foes({"foes": [{"id": "goblin", "kind": "orc"}]}, state, "pc", 1)
    assert named == (Foe("goblin_archer", kind="goblin-scout"),)
    state.turn = 1
    assert start_foes_in(state, ()) == ()


def _stab(tmp_path: Path, seed: int) -> TurnResult | None:
    rules = with_rules_pack(RULES_SAMPLE)
    state = GameState()
    state.add(Entity("p", "character", rules.new_character({"name": "Qwucksum"})))
    state.add(Entity("t_foe_1", "character", {"name": "Goblin archer", START_FOE: "cutpurse"}))
    state.scene.present = ["p", "t_foe_1"]
    state.party = ["p"]
    intent = '{"kind":"attack","actor":"p","params":{"target":"the goblin"},"foes":[]}'
    gm = FakeProvider([Completion(intent, USAGE)] + [Completion('{"target":"p"}', USAGE)] * 20)
    narrator = FakeProvider([Completion("Steel flashes.", USAGE)] * 5)
    extractor = FakeProvider([Completion('{"deltas":[]}', USAGE)] * 5)
    with MemoryStore(tmp_path / f"{seed}.sqlite") as store:
        pipeline = TurnPipeline(
            rules, Providers(gm, narrator, extractor), store, TurnPrompts.load(), "p"
        )
        result = pipeline.start("I stab the goblin", state, seed)
    return result if isinstance(result, TurnResult) else None  # None: a roll waits


def test_stabbing_the_goblin_on_turn_one_starts_the_fight_with_dice(tmp_path: Path) -> None:
    result = next(r for n in range(1, 40) if (r := _stab(tmp_path, n)) is not None)
    assert result.intent_error is None
    assert result.event.action is not None and result.event.action.params["target"] == "t_foe_1"
    assert result.event.rolls  # a fight began (it may already be over)
    assert result.state.entities["t_foe_1"].attrs["foe_kind"] == "cutpurse"


def test_a_button_on_turn_one_also_starts_the_fight(tmp_path: Path) -> None:
    rules = with_rules_pack(RULES_SAMPLE)
    state = GameState()
    state.add(Entity("p", "character", rules.new_character({"name": "Qwucksum"})))
    state.add(Entity("t_foe_1", "character", {"name": "Goblin archer", START_FOE: "cutpurse"}))
    state.scene.present = ["p", "t_foe_1"]
    state.party = ["p"]
    pressed = Action("attack", "p", {"target": "t_foe_1"})
    for seed in range(1, 40):
        gm = FakeProvider([Completion('{"target":"p"}', USAGE)] * 20)
        narrator = FakeProvider([Completion("Steel flashes.", USAGE)] * 5)
        extractor = FakeProvider([Completion('{"deltas":[]}', USAGE)] * 5)
        with MemoryStore(tmp_path / f"b{seed}.sqlite") as store:
            pipeline = TurnPipeline(
                rules, Providers(gm, narrator, extractor), store, TurnPrompts.load(), "p"
            )
            result = pipeline.start("Attack", state, seed, pressed=pressed)
        if isinstance(result, TurnResult):
            break
    assert isinstance(result, TurnResult) and result.event.rolls
    assert result.state.entities["t_foe_1"].attrs["foe_kind"] == "cutpurse"


def test_a_loosely_named_companion_the_player_attacks_is_a_foe() -> None:
    state = _state()
    state.entities["drigel"].attrs[COMPANION] = True
    data = {"params": {"target": "the drigel"}, "foes": [{"id": "drigel"}]}
    assert [f.id for f in _parse_foes(data, state, "pc", 1)] == ["drigel"]


def test_a_start_foe_may_stand_away_and_keeps_it_only_for_the_first_fight(
    tmp_path: Path,
) -> None:
    # Issue #620: archers on a ledge start the fight at range, not point blank.
    pack = _pack(tmp_path, '\n[[starts.foes]]\nkind = "cutpurse"\ndistance = 20\n')
    starts = {s.id: s for s in load_setting_pack(pack).starts}
    assert starts["ferry_brawl"].foes[0].distance == 20
    state = _state()
    state.entities["goblin_archer"].attrs.update({START_FOE: "goblin-scout", START_DISTANCE: 20})
    assert start_foes_in(state, ())[0].distance == 20
    assert _parse_foes({"foes": [{"id": "goblin"}]}, state, "pc", 1)[0].distance == 20
    state.turn = 1  # a later fight starts in reach unless the intent step says otherwise
    assert _parse_foes({"foes": [{"id": "goblin"}]}, state, "pc", 1)[0].distance == 0


@pytest.mark.parametrize("meters", ["-1", "101", '"far"'])
def test_a_bad_start_foe_distance_is_refused(tmp_path: Path, meters: str) -> None:
    pack = _pack(tmp_path, f'\n[[starts.foes]]\nkind = "cutpurse"\ndistance = {meters}\n')
    with pytest.raises(SettingPackError, match="distance"):
        load_setting_pack(pack)


def test_the_intent_step_may_place_a_foe_at_range() -> None:
    state = _state()
    far = _parse_foes({"foes": [{"id": "goblin_archer", "distance": 15}]}, state, "pc", 1)
    assert far == (Foe("goblin_archer", distance=15),)
    bad = _parse_foes({"foes": [{"id": "goblin_archer", "distance": 500}]}, state, "pc", 1)
    assert bad == (Foe("goblin_archer"),)


def test_a_foe_distance_is_kept_in_the_event_log() -> None:
    action = Action("freeform", "pc", foes=(Foe("goblin_archer", distance=20), Foe("drigel")))
    assert action_from_json(action_to_json(action)) == action
    assert "distance" not in action_to_json(action)["foes"][1]
