"""Loot from beaten foes and treasure lying at places, kept by code (issue #569)."""

from __future__ import annotations

import shutil
from pathlib import Path

from aigm import registry
from aigm.coins import COINS
from aigm.core import Entity, GameState, Scene, apply_delta
from aigm.dice import Dice
from aigm.memory import MemoryStore
from aigm.pipeline.items import ITEMS, item_deltas, items_brief
from aigm.ruleset import Foe
from aigm.rulesets.d20 import D20, _Changes
from aigm.session import CampaignSession, fake_providers

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)
UNITS = RS.coin_units()
SETTING = Path(__file__).parents[1] / "playtests" / "settings" / "brackenreach"


def _state(**foe: object) -> GameState:
    state = GameState(scene=Scene("road", ["pc", "thug"]))
    state.add(Entity("road", "place", {"name": "The Road", "scale": "location"}))
    state.add(Entity("pc", "character", {"name": "Wren", ITEMS: {"Rope": 1}}))
    thug = {"name": "Thug", "hp": 0, ITEMS: {"Sword": 1}, COINS: {"mark": 12}, **foe}
    state.add(Entity("thug", "character", thug))
    return state


def _take(state: GameState, *rows: dict) -> tuple[GameState, list]:
    plain = state.to_json()
    deltas, bad = item_deltas(
        {"items": list(rows)},
        state,
        ["pc"],
        UNITS,
        beaten=lambda holder: RS.loot_refusal(holder, plain),
    )
    for delta in deltas:
        state = apply_delta(state, delta)
    return state, bad


def test_the_party_takes_a_beaten_foes_sword_and_coins() -> None:
    state, bad = _take(
        _state(),
        {"id": "pc", "item": "sword", "change": "taken", "from": "thug"},
        {"id": "pc", "item": "marks", "change": "taken", "from": "thug", "count": 12},
    )
    assert bad == []
    assert state.entities["pc"].attrs[ITEMS] == {"Rope": 1, "Sword": 1}
    assert state.entities["pc"].attrs[COINS] == {"mark": 12}
    assert state.entities["thug"].attrs[ITEMS] == {}
    assert state.entities["thug"].attrs[COINS] == {}


def test_taking_what_a_foe_lacks_or_from_one_still_fighting_is_refused() -> None:
    _, bad = _take(_state(), {"id": "pc", "item": "Axe", "change": "taken", "from": "thug"})
    assert bad[0][1] == "Thug doesn't carry 1 Axe"
    _, bad = _take(
        _state(), {"id": "pc", "item": "crown", "change": "taken", "from": "thug", "count": 1}
    )
    assert bad[0][1] == "Thug doesn't carry 1 crown"
    fighting = _state(hp=7)
    fighting.fight = {"fighters": ["pc", "thug"], "pcs": ["pc"], "round": 1}
    _, bad = _take(fighting, {"id": "pc", "item": "Sword", "change": "taken", "from": "thug"})
    assert bad[0][1] == "Thug is still fighting"
    _, bad = _take(_state(hp=7), {"id": "pc", "item": "Sword", "change": "taken", "from": "thug"})
    assert bad[0][1] == "Thug is not beaten"
    _, bad = _take(_state(), {"id": "pc", "item": "Sword", "change": "taken", "from": "pc"})
    assert "a beaten foe who is present" in bad[0][1]
    away = _state()
    away.scene = Scene("road", ["pc"])
    _, bad = _take(away, {"id": "pc", "item": "Sword", "change": "taken", "from": "thug"})
    assert "a beaten foe who is present" in bad[0][1]


def test_a_surrendered_or_captured_foe_can_be_searched() -> None:
    for beaten in ({"surrendered": True}, {"prisoner_of": "pc"}, {"dead": True}):
        _, bad = _take(
            _state(hp=5, **beaten),
            {"id": "pc", "item": "Sword", "change": "taken", "from": "thug"},
        )
        assert bad == [], beaten


def test_the_brief_lists_what_a_beaten_foe_carries() -> None:
    state = _state()
    plain = state.to_json()
    brief = items_brief(state, ["pc"], lambda h: RS.loot_refusal(h, plain), UNITS)
    assert "Thug is beaten and carries: Sword, 12 mark." in brief
    up = _state(hp=7)
    plain = up.to_json()
    assert "Thug" not in items_brief(up, ["pc"], lambda h: RS.loot_refusal(h, plain), UNITS)


def test_a_foe_person_carries_its_gear_as_items() -> None:
    state = GameState(scene=Scene("road", ["pc", "c1", "w1"]))
    state.add(Entity("c1", "character", {"name": "Cutpurse", ITEMS: {"Purse": 1}}))
    state.add(Entity("w1", "character", {"name": "Hound"}))
    changes = _Changes(state.to_json())
    RS._first_fight(changes, Foe("c1", kind="cutpurse"), Dice(1))
    RS._first_fight(changes, Foe("w1", kind="marsh-hound"), Dice(1))
    assert changes["c1"]["items"] == {"Purse": 1, "Club": 1, "Leather": 1}
    assert "items" not in changes["w1"]


def test_a_place_in_the_setting_starts_with_its_treasure(tmp_path: Path) -> None:
    pack = shutil.copytree(SETTING, tmp_path / "settings" / SETTING.name)
    manifest = pack / "setting.toml"
    text = manifest.read_text()
    anchor = "x = 30, y = 45 }"
    assert anchor in text
    manifest.write_text(text.replace(anchor, anchor + '\nitems = { Rope = 2, "mark" = 5 }', 1))
    shutil.copytree(SAMPLE, tmp_path / "rules" / "sample")
    path = tmp_path / "campaign.sqlite3"
    CampaignSession.create(
        path,
        "d20",
        "Ash",
        providers_factory=fake_providers,
        setting_id=pack.name,
        data_dir=tmp_path,
        rules_pack="sample",
    )
    with MemoryStore(path) as store:
        _, _, player, state = store.load_campaign()
    assert state.entities["alderbank"].attrs[ITEMS] == {"Rope": 2, "mark": 5}
    assert state.scene.location == "alderbank"
    rows = [
        {"id": player, "item": "rope", "change": "picked up", "count": 2},
        {"id": player, "item": "marks", "change": "picked up", "count": 5},
        {"id": player, "item": "Lantern", "change": "picked up"},
    ]
    deltas, bad = item_deltas({"items": rows}, state, [player], UNITS)
    for delta in deltas:
        state = apply_delta(state, delta)
    assert [why for _, why in bad] == ["there is no Lantern here to pick up"]
    assert state.entities["alderbank"].attrs[ITEMS] == {}
    assert state.entities[player].attrs[ITEMS]["Rope"] == 2
    assert state.entities[player].attrs[COINS]["mark"] >= 5
