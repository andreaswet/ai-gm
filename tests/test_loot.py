"""Loot from beaten foes and treasure lying at places, kept by code (issue #569)."""

from __future__ import annotations

import shutil
from pathlib import Path

from aigm import registry
from aigm.coins import COINS
from aigm.core import Entity, GameState, Scene, apply_delta
from aigm.dice import Dice
from aigm.memory import MemoryStore
from aigm.pipeline.items import ITEMS, Gear, item_deltas, items_brief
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


def test_taking_a_foes_weapon_and_armor_takes_them_off_the_foe() -> None:
    state = GameState(scene=Scene("road", ["pc", "c1", "h1"]))
    state.add(Entity("road", "place", {"name": "The Road", "scale": "location"}))
    state.add(Entity("pc", "character", {"name": "Wren"}))
    state.add(Entity("c1", "character", {"name": "Cutpurse", ITEMS: {"Purse": 1}}))
    state.add(Entity("h1", "character", {"name": "Hound"}))
    changes = _Changes(state.to_json())
    RS._first_fight(changes, Foe("c1", kind="cutpurse"), Dice(1))
    RS._first_fight(changes, Foe("h1", kind="marsh-hound"), Dice(1))
    for eid in ("c1", "h1"):
        state.entities[eid].attrs.update(changes[eid], hp=0)
    plain = state.to_json()
    assert RS.worn_gear("h1", plain) == {}  # a beast's fangs are not gear
    brief = items_brief(state, ["pc"], lambda h: RS.loot_refusal(h, plain), UNITS, _gear(state))
    assert "Cutpurse is beaten and carries: Club, Leather, Purse." in brief
    rows = [
        {"id": "pc", "item": "club", "change": "taken", "from": "c1"},
        {"id": "pc", "item": "Leather", "change": "taken", "from": "c1"},
        {"id": "pc", "item": "Club", "change": "taken", "from": "c1"},
    ]
    deltas, bad = item_deltas(
        {"items": rows},
        state,
        ["pc"],
        UNITS,
        beaten=lambda h: RS.loot_refusal(h, plain),
        gear=_gear(state),
    )
    state = _apply(state, deltas)
    assert [why for _, why in bad] == ["Cutpurse doesn't carry 1 Club"]  # one club only
    assert state.entities["pc"].attrs[ITEMS] == {"Club": 1, "Leather": 1}
    foe = state.entities["c1"].attrs
    assert foe.get("weapon") is None and foe.get("armor") is None and foe[ITEMS] == {"Purse": 1}


def test_a_body_that_died_here_this_turn_can_be_searched() -> None:
    state = _state(dead=True)
    state.scene = Scene("road", ["pc"])  # the death took them out of the scene
    rows = [{"id": "pc", "item": "Sword", "change": "taken", "from": "thug"}]
    _, bad = item_deltas({"items": rows}, state, ["pc"], UNITS)
    assert "a beaten foe who is present" in bad[0][1]
    deltas, bad = item_deltas({"items": rows}, state, ["pc"], UNITS, bodies=["thug"])
    assert bad == [] and _apply(state, deltas).entities["pc"].attrs[ITEMS]["Sword"] == 1


def _gear(state: GameState) -> Gear:
    plain = state.to_json()
    return lambda holder: RS.worn_gear(holder, plain)


def _apply(state: GameState, deltas: list) -> GameState:
    for delta in deltas:
        state = apply_delta(state, delta)
    return state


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


def test_two_of_the_same_weapon_are_two_things_to_take() -> None:
    state = _state(weapon="Sword", shield="Sword", dead=True, **{ITEMS: {}})
    plain = state.to_json()
    assert len(RS.worn_gear("thug", plain)["Sword"]) == 2
    one = [{"id": "pc", "item": "Sword", "change": "taken", "from": "thug"}]
    deltas, bad = item_deltas({"items": one}, state, ["pc"], UNITS, gear=_gear(state))
    after = _apply(state, deltas)
    assert bad == [] and after.entities["pc"].attrs[ITEMS]["Sword"] == 1
    held = after.entities["thug"].attrs
    assert [held.get("weapon"), held.get("shield")].count("Sword") == 1
    two = [{**one[0], "count": 2}]
    deltas, bad = item_deltas({"items": two}, state, ["pc"], UNITS, gear=_gear(state))
    after = _apply(state, deltas)
    assert bad == [] and after.entities["pc"].attrs[ITEMS]["Sword"] == 2
    assert after.entities["thug"].attrs["weapon"] is None
    assert after.entities["thug"].attrs["shield"] is None


def test_a_carried_and_a_worn_copy_can_be_taken_together() -> None:
    state = _state(weapon="Sword", dead=True, **{ITEMS: {"Sword": 1}})
    two = [{"id": "pc", "item": "Sword", "change": "taken", "from": "thug", "count": 2}]
    deltas, bad = item_deltas({"items": two}, state, ["pc"], UNITS, gear=_gear(state))
    after = _apply(state, deltas)
    assert bad == [] and after.entities["pc"].attrs[ITEMS]["Sword"] == 2
    assert after.entities["thug"].attrs["weapon"] is None
    assert "Sword" not in after.entities["thug"].attrs.get(ITEMS, {})
    three = [{**two[0], "count": 3}]
    _, bad = item_deltas({"items": three}, state, ["pc"], UNITS, gear=_gear(state))
    assert len(bad) == 1


def test_a_beaten_foe_left_behind_this_turn_can_still_be_searched() -> None:
    for foe, ok in (({"hp": 3, "surrendered": True}, True), ({"hp": 3}, False)):
        state = _state(**foe)
        plain = state.to_json()
        state.scene = Scene("road", ["pc"])  # the party moved on in the same turn
        rows = [{"id": "pc", "item": "Sword", "change": "taken", "from": "thug"}]
        _, bad = item_deltas(
            {"items": rows},
            state,
            ["pc"],
            UNITS,
            beaten=lambda h, plain=plain: RS.loot_refusal(h, plain),
            bodies=["thug"],
        )
        assert (bad == []) is ok


def test_the_loot_list_counts_every_copy_a_foe_has() -> None:
    from aigm.session.loot import loot_view

    state = _state(weapon="Sword", shield="Sword", dead=True, **{ITEMS: {"Sword": 1}})
    view = loot_view(state, RS, ["pc"], "pc")
    assert view is not None
    assert "Sword × 3" in dict(view.lines)["On Thug"]
    assert "3 Sword from Thug" in view.take_all
