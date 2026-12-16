"""A passive relic brings its carrier back from death once (#486)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm.dice import Dice
from aigm.ruleset import Action, IntentError
from aigm.rulesets.d20_dr import D20DR, casting, with_rules_pack
from aigm.rulesets.d20_dr.magic import read
from aigm.rulesets.d20_dr.sheet import Changes

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "d20_dr-sample"


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _state(rs: D20DR, ann: dict | None = None, bo: dict | None = None) -> dict:
    def pc(name: str, extra: dict | None) -> dict:
        base = {**rs.new_character({"name": name}), "kind": "character", "hp": 0, "max_hp": 8}
        return {**base, "armor": 0, "weapon": None, **(extra or {})}

    return {
        "entities": {"ann": pc("Ann", ann), "bo": pc("Bo", bo or {"hp": 5})},
        "party": ["ann", "bo"],
        "scene": {"location": "deck", "present": ["ann", "bo"]},
        "clock": 10,
    }


def test_the_relic_goes_at_death_and_they_come_back_next_round(rs):
    state = _state(rs, ann={"dead": True, "items": {"Last coin": 1}})
    changes = Changes(state)
    casting.return_from_death(rs.pack, changes, ["ann", "bo"])
    assert changes["ann"]["dead"] and changes["ann"]["returns_at"] == 11
    assert "Last coin" not in (changes["ann"].get("items") or {})
    changes.tick(1)
    casting.return_from_death(rs.pack, changes, ["ann", "bo"])
    ann = changes["ann"]
    assert not ann["dead"] and ann["hp"] == 1 and ann["returns_at"] is None
    assert changes.notes == [
        "The Last coin is spent. Ann will come back next round.",
        "Ann comes back with 1 HP.",
    ]


def test_it_works_only_once(rs):
    changes = Changes(_state(rs, ann={"dead": True}))
    casting.return_from_death(rs.pack, changes, ["ann", "bo"])
    assert not changes.deltas


def test_with_no_one_standing_they_come_back_at_once(rs):
    state = _state(rs, ann={"dead": True, "items": {"Last coin": 1}}, bo={"dead": True})
    assert not rs.campaign_over(state, ["ann", "bo"])
    changes = Changes(state)
    casting.return_from_death(rs.pack, changes, ["ann", "bo"])
    assert not changes["ann"]["dead"] and changes["ann"]["hp"] == 1
    assert changes.notes == ["The Last coin is spent.", "Ann comes back with 1 HP."]
    del state["entities"]["ann"]["items"]
    assert rs.campaign_over(state, ["ann", "bo"])


def test_heavy_armor_stops_it(rs):
    state = _state(rs, ann={"dead": True, "items": {"Last coin": 1}, "armor": 3})
    changes = Changes(state)
    casting.return_from_death(rs.pack, changes, ["ann", "bo"])
    assert not changes.deltas


def test_upkeep_runs_it_and_the_relic_cannot_be_used(rs):
    state = _state(rs, ann={"dead": True, "items": {"Last coin": 1}})
    done = rs.upkeep({**state, "fight": {"round": 1}}, Dice(1))
    assert done is not None and any(d.path == "returns_at" for d in done.deltas)
    alive = _state(rs, ann={"hp": 4, "items": {"Last coin": 1}})
    with pytest.raises(IntentError, match="works on its own"):
        rs.resolve(Action("use_relic", "ann", {"relic": "Last coin"}), alive, Dice(1))


def test_only_a_revive_relic_can_be_passive(rs):
    bad = {"magic": {}, "relics": {"Odd": {"effect": "heal", "roll": "d4", "passive": True}}}
    with pytest.raises(ValueError, match="only a revive relic"):
        read(bad, {})


def test_outside_a_fight_they_come_back_at_once(rs):
    changes = Changes(_state(rs, ann={"dead": True, "items": {"Last coin": 1}}))
    casting.return_from_death(rs.pack, changes, ["ann", "bo"], fighting=False)
    assert not changes["ann"]["dead"] and changes["ann"]["hp"] == 1


def test_a_hero_killed_last_round_comes_back_this_round(rs):
    changes = Changes(_state(rs, ann={"dead": True, "died_at": 9, "items": {"Last coin": 1}}))
    casting.return_from_death(rs.pack, changes, ["ann", "bo"])
    assert not changes["ann"]["dead"] and changes.notes[0] == "The Last coin is spent."


def test_a_lone_hero_with_no_party_list_comes_back(rs):
    state = _state(rs, ann={"dead": True, "items": {"Last coin": 1}})
    del state["party"], state["entities"]["bo"]
    done = rs.upkeep({**state, "fight": {"round": 1}}, Dice(1))
    assert done is not None and any(d.path == "hp" and d.value == 1 for d in done.deltas)


def test_death_keeps_when_it_happened(rs):
    from aigm.rulesets.d20_dr import sheet

    changes = Changes(_state(rs, ann={"hp": 1}))
    sheet.take_damage(changes, "ann", 5, Dice(1), rs.pack, pc=True)
    assert changes["ann"]["dead"] and changes["ann"]["died_at"] == 10


def test_a_spent_return_does_not_cover_a_second_death(rs):
    from aigm.rulesets.d20_dr import sheet

    changes = Changes(_state(rs, ann={"hp": 1, "returns_at": 11}))
    sheet.take_damage(changes, "ann", 5, Dice(1), rs.pack, pc=True)
    assert changes["ann"]["dead"] and changes["ann"]["returns_at"] is None
    assert not casting.will_return(rs.pack, changes["ann"])
