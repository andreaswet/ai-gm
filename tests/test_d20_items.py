"""Using items in plain words: potions (issue #228)."""

from __future__ import annotations

from pathlib import Path

from aigm import registry
from aigm.dice import Dice
from aigm.ruleset import Action
from aigm.rulesets.d20 import D20

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)


def _state(draughts: int) -> dict:
    pc = {"kind": "character", **RS.new_character({"name": "Wren"})}
    pc["hp"] = 3
    if draughts:
        pc["items"] = {"Healing draught": draughts, "Rope": 1}
    kerri = {"kind": "character", "name": "Kerri", "hp": 1, "max_hp": 9}
    return {
        "scene": {"location": None, "present": ["pc", "kerri"], "summary": ""},
        "entities": {"pc": pc, "kerri": kerri},
    }


def _use(state: dict, *targets: str) -> object:
    params = {"item": "healing draught", **({"targets": list(targets)} if targets else {})}
    return RS.resolve(Action("use_item", "pc", params), state, Dice(4))


def test_a_potion_is_used_up_and_heals() -> None:
    state = _state(2)
    result = _use(state, "kerri")
    changes = {(d.target, d.path): d.value for d in result.deltas}
    assert changes[("pc", "items")] == {"Healing draught": 1, "Rope": 1}
    assert 1 < changes[("kerri", "hp")] <= 7
    assert result.details["used"][0]["healed"] == changes[("kerri", "hp")] - 1


def test_one_each_uses_two_and_a_missing_one_is_said_plainly() -> None:
    both = _use(_state(2), "pc", "kerri")
    changes = {(d.target, d.path): d.value for d in both.deltas}
    assert changes[("pc", "items")] == {"Rope": 1} and len(both.details["used"]) == 2
    short = _use(_state(1), "kerri", "pc")
    assert short.deltas[0].value == {"Rope": 1} and len(short.details["used"]) == 1
    assert "has no healing draught left for themselves: nothing is used" in short.summary


def test_no_potion_means_no_roll_and_no_change() -> None:
    dice = Dice(4)
    result = RS.resolve(Action("use_item", "pc", {"item": "Healing draught"}), _state(0), dice)
    assert not result.success and result.deltas == [] and dice.log == []


def test_the_intent_schema_offers_use_item_for_pack_items() -> None:
    kinds = [o["properties"]["kind"].get("const") for o in RS.action_schema()["oneOf"]]
    assert "use_item" in kinds
    assert RS.pack.items["Flask of oil"].say and RS.pack.items["Flask of oil"].heal is None


def test_a_turn_in_plain_words_uses_the_potions(tmp_path: Path) -> None:
    import json
    import shutil
    import sqlite3

    from aigm.session import CampaignSession, fake_providers

    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "rules" / "sample")
    path = data / "p.sqlite3"
    CampaignSession.create(
        path, "d20", "Wren", 5, providers_factory=fake_providers, rules_pack="sample",
        data_dir=data,
    )  # fmt: skip
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["player"]["items"] = {"Healing draught": 1}
        db.execute("UPDATE campaign SET initial_state = ?", (json.dumps(state),))
    session = CampaignSession.open(path, providers_factory=fake_providers, data_dir=data)
    intent = {
        "kind": "use_item",
        "params": {"item": "Healing draught", "targets": ["player", "player"]},
    }
    view = session.play_turn(json.dumps(intent))
    assert "nothing is used" in str(view)
    assert session._state.entities["player"].attrs["items"] == {}  # one used, none left
