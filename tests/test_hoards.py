"""Treasure a pack counts out: amounts as dice, locks, keys and what is behind them (D-338)."""

import json
import shutil
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import Entity, GameState, Scene, apply_delta
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.pipeline.tasks import TASKS, open_tasks, task_deltas, task_try
from aigm.pipeline.treasure import amount, roll_amounts
from aigm.ruleset import Resolution
from aigm.session import CampaignSession, fake_providers
from aigm.session.settings import SettingPackError, load_setting_pack

SAMPLE = Path(__file__).parents[1] / "playtests" / "settings" / "brackenreach"
RULES = SAMPLE.parents[1] / "rules" / "d20_dr-sample"
RS = registry.load("d20_dr", RULES)
UNITS = RS.clock_units()
VAULT = {
    "id": "vault_lock",
    "name": "Pick the vault's lock",
    "roll": "agility",
    "successes": 2,
    "time": {"amount": 1, "unit": "hour"},
    "key": "iron key",
    "opens": {"silver": 9000, "gold cup": 2},
    "done": "The door swings open.",
}


def _state(**items: int) -> GameState:
    state = GameState(scene=Scene("vault", ["pc"]))
    state.add(Entity("vault", "place", {"name": "Vault", "items": {"gold cup": 1}, TASKS: [VAULT]}))
    state.add(Entity("pc", "character", {**RS.new_character({"name": "Wren"}), "items": items}))
    state.party = ["pc"]
    return state


@pytest.mark.parametrize(
    ("given", "kept"),
    [
        (3, 3),
        ("2d6", [2, 6, 1]),
        ("3d6 x 1000", [3, 6, 1000]),
        ("d10", None),
        ("2d6 + 1", None),
        (0, None),
        (True, None),
    ],
)
def test_an_amount_is_a_number_or_dice(given: object, kept: object) -> None:
    assert amount(given) == kept


def test_dice_are_rolled_once_and_logged() -> None:
    attrs = {"items": {"silver": [3, 6, 100], "cup": 1}, TASKS: [{"opens": {"gem": [2, 6, 1]}}]}
    dice = Dice(4)
    roll_amounts(attrs, dice)
    silver, gems = attrs["items"]["silver"], attrs[TASKS][0]["opens"]["gem"]
    assert (silver, gems) == (sum(dice.log[0].results) * 100, sum(dice.log[1].results))
    roll_amounts(attrs, dice)
    assert attrs["items"]["silver"] == silver and len(dice.log) == 2


def test_a_picked_lock_lays_what_it_held_at_its_place_once() -> None:
    state = _state()
    for tries in (1, 2):
        tried = task_try({"task": "vault_lock"}, state, "pc", RS, UNITS)
        assert isinstance(tried, tuple) and tried[1].params == {"ability": "agility"}
        deltas, line = task_deltas(tried[0], True, state, RS, UNITS, Dice(1))
        for delta in deltas:
            state = apply_delta(state, delta)
        lying = state.entities["vault"].attrs["items"]
        assert lying == ({"gold cup": 1} if tries == 1 else {"gold cup": 3, "silver": 9000})
    assert "It opens on: 9000 silver, 2 gold cup" in line
    assert open_tasks(state) == [] and "opens" not in state.entities["vault"].attrs[TASKS][0]


def test_the_key_does_it_at_once_without_a_roll_or_time() -> None:
    state = _state(**{"Iron key": 1})
    tried = task_try({"task": "vault_lock"}, state, "pc", RS, UNITS)
    assert isinstance(tried, tuple) and tried[0].keyed and tried[1] is None
    deltas, line = task_deltas(tried[0], True, state, RS, UNITS, Dice(1))
    for delta in deltas:
        state = apply_delta(state, delta)
    assert state.clock == 0 and state.entities["vault"].attrs["items"]["silver"] == 9000
    assert "they have the iron key" in line and state.entities["pc"].attrs["items"] == {
        "Iron key": 1
    }


def test_only_the_partys_own_key_opens_it() -> None:
    state = _state()
    guard = Entity("guard", "character", {"name": "Guard", "items": {"iron key": 1}})
    state.add(guard)
    state.scene.present.append("guard")
    tried = task_try({"task": "vault_lock"}, state, "pc", RS, UNITS)
    assert isinstance(tried, tuple) and not tried[0].keyed  # it has to be taken from them
    guard.attrs["companion"] = True
    tried = task_try({"task": "vault_lock"}, state, "pc", RS, UNITS)
    assert isinstance(tried, tuple) and tried[0].keyed


def _turn(state: GameState, intent: dict, report: dict, turn: int = 1) -> tuple[GameState, str]:
    usage = Usage(0, 0, 0.0)
    narrator = FakeProvider([Completion("So it goes.", usage)])
    pipeline = TurnPipeline(
        RS,
        Providers(
            FakeProvider([Completion(json.dumps(intent), usage)]),
            narrator,
            FakeProvider([Completion(json.dumps({"deltas": [], **report}), usage)]),
        ),
        MemoryStore(":memory:"),
        TurnPrompts.load(),
        "pc",
    )
    state.turn = turn - 1
    result = pipeline.run("I act.", state, 1)
    return result.state, "\n".join(str(m) for call in narrator.calls for m in call.messages)


TAKE = [{"id": "pc", "item": "silver", "count": 9000, "change": "picked up"}]


def test_a_hoard_is_taken_once_and_only_after_the_door_is_open() -> None:
    state, sent = _turn(_state(**{"iron key": 1}), {"kind": "freeform"}, {"items": TAKE})
    assert "Pick the vault" in sent and "9000" not in sent  # nobody knows what is behind it
    assert not state.entities["pc"].attrs.get("silver")
    had = state.to_json()["entities"]["pc"].get("coins", {}).get("silver", 0)
    state, sent = _turn(state, {"kind": "freeform", "task": "vault_lock"}, {"items": TAKE}, 2)
    assert "It opens on: 9000 silver" in sent
    assert state.entities["pc"].attrs["coins"]["silver"] == had + 9000
    state, _ = _turn(state, {"kind": "freeform", "task": "vault_lock"}, {"items": TAKE}, 3)
    assert state.entities["pc"].attrs["coins"]["silver"] == had + 9000


@pytest.mark.parametrize("why", ["out cold", "compelled"])
def test_a_key_is_no_use_to_who_cannot_act(why: str, monkeypatch: pytest.MonkeyPatch) -> None:
    state = _state(**{"iron key": 1})
    state.add(Entity("ann", "character", RS.new_character({"name": "Ann"})))
    state.party = state.scene.present = ["pc", "ann"]
    if why == "out cold":
        state.entities["pc"].attrs["out_until"] = 600
    else:
        lost = Resolution(False, "Wren runs in fear")
        monkeypatch.setattr(RS, "resolve_compelled", lambda *_: lost)
    intent = {"kind": "freeform", "actor": "pc", "task": "vault_lock"}
    state, sent = _turn(state, intent, {"items": TAKE})
    assert "It opens on" not in sent and not state.entities["pc"].attrs.get("coins")
    assert state.entities["vault"].attrs[TASKS][0].get("status") != "done"


def test_a_door_opened_with_its_key_lets_them_through_on_the_same_turn() -> None:
    for bag, place in (({}, "vault"), ({"iron key": 1}, "tomb")):
        state = _state(**bag)
        state.entities["vault"].attrs |= {"scale": "area", "inside": "keep"}
        state.entities["vault"].attrs[TASKS] = [{**VAULT, "blocks": True}]
        state.add(Entity("keep", "place", {"name": "Keep", "scale": "location"}))
        tomb = {"name": "Tomb", "scale": "area", "inside": "keep"}
        state.add(Entity("tomb", "place", tomb))
        move = {"scene": {"location": "tomb", "came_along": []}}
        intent = {"kind": "freeform", "task": "vault_lock", "goes_to": "tomb"}
        intent = intent if bag else {"kind": "freeform", "goes_to": "tomb"}
        state, sent = _turn(state, intent, move)
        assert state.scene.location == place and ("keeps that way shut" in sent) is not bool(bag)


TOML = """
[[places]]
id = "drowned_vault"
name = "The Drowned Vault"
scale = "area"
inside = "reedcross"
description = "A cellar under water."
items = { "pearl" = "2d6" }

[[places.tasks]]
id = "vault_door"
name = "Force the vault door"
roll = "strength"
successes = 1
key = "brass key"
opens = { silver = "3d6 x 100" }
done = "The door gives way."
"""


def _data(tmp_path: Path, toml: str = TOML) -> Path:
    pack = shutil.copytree(SAMPLE, tmp_path / "data" / "settings" / "brackenreach")
    shutil.copytree(RULES, tmp_path / "data" / "rules" / "sample")
    text = (pack / "setting.toml").read_text()
    at = text.index("[[places]]")
    (pack / "setting.toml").write_text(text[:at] + toml + "\n" + text[at:])
    return tmp_path / "data"


def _create(data: Path, path: Path) -> CampaignSession:
    CampaignSession.create(
        path,
        "d20_dr",
        "Ann",
        1,
        providers_factory=fake_providers,
        setting_id="brackenreach",
        rules_pack="sample",
        data_dir=data,
    )
    return CampaignSession.open(path, providers_factory=fake_providers, data_dir=data)


def _amounts(game: CampaignSession) -> tuple[object, object]:
    vault = game._state.entities["drowned_vault"].attrs
    return vault["items"]["pearl"], vault[TASKS][0]["opens"]["silver"]


def test_a_campaign_rolls_its_hoard_when_it_begins_and_keeps_it(tmp_path: Path) -> None:
    data = _data(tmp_path)
    first = _amounts(_create(data, tmp_path / "c.sqlite3"))
    assert 2 <= first[0] <= 12 and first[1] in range(300, 1801, 100)
    again = CampaignSession.open(
        tmp_path / "c.sqlite3", providers_factory=fake_providers, data_dir=data
    )
    assert _amounts(again) == first


def test_a_running_campaign_rolls_what_a_grown_pack_adds(tmp_path: Path) -> None:
    data = _data(tmp_path, "")
    path = tmp_path / "c.sqlite3"
    _create(data, path)
    shutil.rmtree(data)
    data = _data(tmp_path)

    def opened() -> CampaignSession:
        return CampaignSession.open(path, providers_factory=fake_providers, data_dir=data)

    first = _amounts(opened())
    assert all(type(n) is int for n in first) and _amounts(opened()) == first


@pytest.mark.parametrize(
    ("good", "bad", "why"),
    [
        ('"2d6"', '"2d6 and more"', "items needs a whole-number count of 1 or more, or dice"),
        ('"3d6 x 100"', '"lots"', "opens needs a whole-number count"),
        ('{ silver = "3d6 x 100" }', '"silver"', "opens needs a whole-number count"),
        ('{ silver = "3d6 x 100" }', '{ "a chart with a cross on it" = 1 }', "at most 6 words"),
        ('"brass key"', "3", "key must be an item's name"),
    ],
)
def test_a_bad_hoard_is_refused(tmp_path: Path, good: str, bad: str, why: str) -> None:
    assert good in TOML
    data = _data(tmp_path, TOML.replace(good, bad))
    with pytest.raises(SettingPackError, match=why):
        load_setting_pack(data / "settings" / "brackenreach")
