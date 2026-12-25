"""Weapons with a trick of their own, and conditions that hurt (D-363, issue #1160)."""

from __future__ import annotations

import json
import shutil
import sqlite3

import pytest
from test_d20_dr_bouts import SAMPLE, Script, _attack, _state
from test_d20_dr_bouts import _do as _put
from test_d20_dr_ground import _state as _field

from aigm.dice import Dice
from aigm.ruleset import ALLY, Action, CardPart, Foe, IntentError
from aigm.rulesets.d20_dr import D20DR, hands, sheet, with_rules_pack
from aigm.rulesets.d20_dr.gear import read
from aigm.session import CampaignSession, fake_providers

WAIT = Action("test", "pc", {}, (Foe("foe"),))


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _do(state: dict, result):
    """Put a resolution in the state, the time that passed as well."""
    state["clock"] = state.get("clock", 0) + sum(
        d.value for d in result.deltas if d.target == "@clock"
    )
    return _put(state, result)


def _throw(rs: D20DR, state: dict, *dice: int):
    return rs.resolve(rs.press("pc", "attack_thrown", "foe", state), state, Script(*dice))


def test_armor_counts_a_tier_lower_against_a_weapon_that_pierces(rs):
    state = _state(rs, weapon="Capstan bar")
    state["entities"]["foe"]["armor"] = 2
    result = _attack(rs, state, 15, 5, 2)
    assert result.player_attack.damage == 3
    assert ("Armor, a tier lower", "−2") in rs.roll_cards(result)[0].parts[1].lines
    assert not any(d.path == "armor" for d in result.deltas)
    state["entities"]["foe"]["armor"] = 1
    assert _attack(rs, state, 15, 5).details["soak"] == 0


def test_more_damage_on_a_critical_hit_is_not_doubled(rs):
    result = _attack(rs, _state(rs, weapon="Capstan bar"), 20, 5, 4)
    assert result.player_attack.damage == 14
    assert ("Capstan bar", "+4") in rs.roll_cards(result)[0].parts[1].lines
    assert _attack(rs, _state(rs, weapon="Capstan bar"), 15, 5).player_attack.damage == 5


def test_the_lowest_number_on_the_damage_die_leaves_a_wound_that_festers(rs):
    state = _state(rs, weapon="Rusty saw")
    assert not any(d.path == "effects" for d in _attack(rs, state, 15, 2).deltas)
    hit = _do(state, _attack(rs, state, 15, 1))
    assert hit.summary == "Hero attacks Foe: hit for 1. Foe is festering for 2 rounds."
    assert rs.roll_cards(hit)[0].notes == ("Foe is festering for 2 rounds.",)
    assert state["entities"]["foe"]["hp"] == 29
    for left in (24, 19, 19):  # the start of its next two turns, and no more
        _do(state, rs.resolve_attacks(WAIT, None, state, Script(5)))
        assert state["entities"]["foe"]["hp"] == left


@pytest.mark.parametrize("first", ["pcs", "foes"])
def test_a_wound_an_ally_gives_lasts_as_long_as_a_heros(rs, first):
    state = _state(rs, weapon="Club", fight={"first": first})
    state["entities"]["foe"]["attacks"] = [{"name": "Nothing", "damage": "0"}]
    saw = [{"name": "Saw", "damage": "1", "on_hit": {"condition": "festering", "rounds": "2"}}]
    state["entities"]["mate"] = {"name": "Mate", "kind": "character", ALLY: True, "attacks": saw}
    state["entities"]["mate"].update({"hp": 5, "max_hp": 5})
    state["scene"]["present"].append("mate")
    told: list[str] = []
    for n in range(5):
        for phase in ("before", "after"):
            dice = Script(15) if n == 0 and phase == "after" else Script()
            done = _do(state, rs.resolve_attacks(WAIT, None, state, dice, phase))
            told += [n for n in done.details.get("notes", ()) if "festering and loses" in n]
        state["entities"]["mate"]["attacks"] = [{"name": "Nothing", "damage": "0"}]
    assert len(told) == 2


def test_a_condition_brings_down_a_foe_before_it_strikes(rs):
    state = _state(rs, weapon="Club")
    state["entities"]["foe"].update({"hp": 1, "effects": {"festering": 9}})
    done = _do(state, rs.resolve_attacks(WAIT, None, state, Script(3)))
    assert not done.details["attacks"] and state["fight"] is None
    assert "Foe is festering and loses 3 HP." in done.details["notes"]
    (card,) = rs.roll_cards(done)
    assert (card.title, card.outcome, card.good) == ("Foe · festering", "−3 HP", True)
    assert card.slip and card.notes == ("Foe is dead.",)
    assert card.parts == (CardPart("HP lost", "3", (("d6", "3"),)),)


@pytest.mark.parametrize("first", ["pcs", "foes"])
def test_a_hero_is_hurt_once_for_every_round_it_lasts(rs, first):
    """Set alight by a foe for two rounds, whichever side goes first, and a sailor as well."""
    state = _state(rs, weapon="Club", fight={"first": first}, hp=50, max_hp=50, agility=-20)
    sailor = {"name": "Sailor", ALLY: True, hands.HAND_OF: "ship", "attacks": []}
    state["entities"]["sailor"] = {**state["entities"]["pc"], **sailor}
    state["scene"]["present"].append("sailor")
    burn = {"condition": "ablaze", "rounds": "2"}
    lamp = {"name": "Lamp", "damage": "0", "on_hit": burn, "area": True}
    state["entities"]["foe"]["attacks"] = [lamp]
    told: list[str] = []
    for _ in range(5):
        for phase in ("before", "after"):
            done = _do(state, rs.resolve_attacks(WAIT, None, state, Script(), phase))
            told += [n for n in done.details.get("notes", ()) if "ablaze and loses" in n]
        state["entities"]["foe"]["attacks"] = [{"name": "Nothing", "damage": "0"}]
    assert sorted(n.split()[0] for n in told) == ["Hero", "Hero", "Sailor", "Sailor"]


@pytest.mark.parametrize("roll", [6, 1])
def test_an_old_wound_costs_hp_from_the_first_turn_of_a_new_fight(rs, roll):
    """Whichever side wins the initiative, the hero's own first turn starts with it."""
    state = _state(rs, weapon="Club", effects={"festering": 9}, hp=50, max_hp=50, agility=20)
    state["fight"] = None
    start = Action("attack", "pc", {"target": "foe"}, (Foe("foe"),))
    done = _do(state, rs.resolve_attacks(start, None, state, Script(roll), "before"))
    assert state["fight"]["first"] == ("pcs" if roll == 6 else "foes")
    assert sum("festering and loses" in n for n in done.details["notes"]) == 1


def test_a_hero_knocked_out_as_their_turn_starts_loses_that_turn(rs):
    """The harm comes at the end of a round but counts from the next one, which is theirs."""
    state = _state(rs, weapon="Club", effects={"festering": 9}, hp=3, agility=20)
    state["entities"]["mate"] = {**state["entities"]["pc"], "name": "Mate", "effects": {}}
    state["party"], state["clock"] = ["pc", "mate"], 0
    state["scene"]["present"].append("mate")
    state["entities"]["foe"]["attacks"] = [{"name": "Nothing", "damage": "0"}]

    class Knock(Dice):
        """The wound takes the last 3 HP; the hero is out for a single round."""

        def roll(self, count: int, sides: int, label: str = "") -> tuple[int, ...]:
            return (3 if "festering" in label else 5 if "at 0 HP" in label else 1,) * count

    done = _do(state, rs.resolve_attacks(WAIT, None, state, Knock(0)))
    clock = sum(d.value for d in done.deltas if d.target == "@clock")
    assert clock == 1 and sheet.is_out(state["entities"]["pc"], clock)
    assert not sheet.is_out(state["entities"]["pc"], clock + 1)


@pytest.mark.parametrize("first", ["pcs", "foes"])
def test_a_beaten_party_has_no_turn_to_be_hurt_in(rs, first):
    """The foe's blow knocks the last hero out: the wound doesn't kill them on top of it."""
    fight = {"first": first}
    state = _state(rs, fight=fight, weapon="Club", effects={"festering": 9}, hp=3, agility=-3)
    state["clock"] = 0
    state["entities"]["foe"]["attacks"] = [{"name": "Fist", "damage": "3"}]

    class Knock(Dice):
        def roll(self, count: int, sides: int, label: str = "") -> tuple[int, ...]:
            return (3 if "festering" in label else 5 if "at 0 HP" in label else 2,) * count

    phase = "after" if first == "pcs" else "before"
    done = rs.resolve_attacks(WAIT, None, state, Knock(0), phase)
    assert not any("festering" in note for note in done.details["notes"])
    _do(state, done)
    assert not sheet.is_dead(state["entities"]["pc"]) and sheet.is_out(state["entities"]["pc"], 0)


@pytest.mark.parametrize("first", ["pcs", "foes"])
def test_a_won_fight_has_no_next_turn_to_be_hurt_in(rs, first):
    """The last foe dies of its own wound, so the hero with the same wound is left alone."""
    state = _state(rs, fight={"first": first}, effects={"festering": 9}, hp=1)
    state["entities"]["foe"].update(hp=1, effects={"festering": 9})
    phase = "after" if first == "pcs" else "before"
    done = rs.resolve_attacks(WAIT, None, state, Script(3, 3), phase)
    _do(state, done)
    assert sheet.is_dead(state["entities"]["foe"]) and state["entities"]["pc"]["hp"] == 1


def test_a_burning_foe_counts_its_armor_a_tier_lower(rs):
    state = _state(rs, weapon="Club")
    state["entities"]["foe"].update({"armor": 1, "effects": {"ablaze": 9}})
    assert _attack(rs, state, 15, 3).player_attack.damage == 3


def test_a_net_is_thrown_with_its_own_ability_and_holds(rs):
    state = _state(rs, weapon="Weighted net", agility=3, presence=0)
    state["entities"]["foe"]["armor"] = 3
    result = _do(state, _attack(rs, state, 9, 2))
    (card,) = rs.roll_cards(result)
    assert result.summary.endswith(": hit. Foe is netted for 2 rounds.") and [
        p.label for p in card.parts
    ] == ["Roll"]
    assert result.success and result.details["test"]["ability"] == "Agility"
    assert state["entities"]["foe"]["effects"] and state["entities"]["foe"]["hp"] == 30
    _do(state, rs.resolve_attacks(WAIT, None, state, Script(2)))
    assert state["entities"]["foe"]["hp"] == 28


def test_a_gun_can_be_easier_to_hit_with_up_close(rs):
    state = _state(rs, weapon="Bell gun", loaded=["Bell gun"], presence=0)
    near = rs.hit_chance("pc", "attack_close", "foe", state)
    assert "Up close: DR −4" in near.reasons
    assert near.percent == rs.hit_chance("pc", "attack", "foe", state).percent + 20
    state["entities"]["foe"]["dr_to_hit"] = 14
    action = Action("attack", "pc", {"target": "foe", "close": True})
    assert rs.resolve(action, state, Script(15)).details["test"]["dr"] == 10


@pytest.mark.parametrize("d20", [2, 15])
def test_a_thrown_weapon_leaves_the_hand_and_can_be_taken_up_again(rs, d20):
    state = _state(rs, weapon="Boathook", agility=0, items={})
    result = _do(state, _throw(rs, state, d20, 4))
    hero = state["entities"]["pc"]
    assert result.success is (d20 == 15)
    assert (result.details["test"]["ability"], result.details["test"]["dr"]) == ("Agility", 10)
    assert hero["weapon"] is None and hero["items"] == {"Boathook": 1}
    assert rs.worn_items(hero) == ()
    _do(state, rs.resolve(Action("wield", "pc", {"weapon": "Boathook"}), state, Script()))
    assert state["entities"]["pc"]["weapon"] == "Boathook"


def test_a_fumbled_throw_loses_the_weapon(rs):
    state = _state(rs, weapon="Boathook", items={})
    _do(state, _throw(rs, state, 1))
    hero = state["entities"]["pc"]
    assert hero["weapon"] is None and not hero["items"]


def test_only_one_attack_a_turn_when_the_first_is_thrown(rs):
    state = _state(rs, weapon="Boathook", conditions=["frantic"])
    assert _throw(rs, state, 15, 4).details["more"] == []
    assert _attack(rs, state, 15, 4).details["more"]


def test_a_throw_played_again_is_the_same(rs):
    state = _state(rs, weapon="Boathook", luck=1)
    assert _throw(rs, state) == _throw(rs, state)


def test_on_a_board_it_is_thrown_at_whoever_is_out_of_reach(rs):
    """Squares of 4 feet, five of them a turn; the boathook flies 30 feet."""

    def field(foe: str, weapon: str = "Boathook") -> dict:
        return _field(rs, "A1", foe, pc={"weapon": weapon, "agility": 0})

    def let_go(done) -> bool:
        return any(d.path == "weapon" and d.value is None for d in done.deltas)

    def enabled(state: dict) -> dict:
        return {b.id: b.enabled for b in rs.panel("pc", state).buttons if b.group == "attack"}

    assert enabled(field("H1")) == {"attack": False, "attack_thrown": True}
    assert enabled(field("D1")) == {"attack": True, "attack_thrown": True}
    assert enabled(field("N1")) == {"attack": False, "attack_thrown": False}
    assert enabled(field("D1", "Club")) == {"attack": True}
    assert "Thrown: DR −2" in rs.hit_chance("pc", "attack_thrown", "foe", field("H1")).reasons
    thrown = _throw(rs, field("H1"), 15, 4)
    assert let_go(thrown) and thrown.player_attack.damage == 4
    assert thrown.summary == "Hero throws the Boathook at Thug: hit for 4"
    assert not let_go(_attack(rs, field("D1"), 15, 4))  # walks up and strikes
    with pytest.raises(IntentError, match="out of reach"):
        _attack(rs, field("H1"), 15, 4)
    with pytest.raises(IntentError, match="reaches 30 feet"):
        asked = Action("attack", "pc", {"target": "foe", "thrown": True})
        rs.resolve(asked, field("N1"), Script(15, 4))


def test_the_gear_page_says_how_far_it_flies(rs):
    page = rs.gear_page("pc", _state(rs, weapon="Boathook"))
    held = next(p.item for p in page.body if p.item and p.item.name == "Boathook")
    assert ("Thrown", "30 feet") in [(f.label, f.value) for f in held.facts]


@pytest.mark.parametrize(
    "row",
    [
        {"damage": "d6", "ability": "luck"},
        {"damage": "d6", "throw": {"ability": "agility"}},
        {"damage": "d6", "throw": {"ability": "luck", "dr": 10}},
        {"damage": "d6", "ranged": True, "throw": {"ability": "agility", "dr": 10}},
    ],
)
def test_a_pack_with_a_wrong_trick_is_refused(row):
    with pytest.raises(ValueError):
        read({"weapons": {"Thing": row}})


def test_a_throw_is_not_told_as_an_item_gained(rs, tmp_path):
    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "rules" / "d20_dr-sample")
    path = tmp_path / "c.sqlite3"
    make = {"providers_factory": fake_providers, "data_dir": data}
    CampaignSession.create(path, "d20_dr", "Wren", 3, rules_pack="d20_dr-sample", **make)
    with sqlite3.connect(path) as db:
        (raw,) = db.execute("SELECT initial_state FROM campaign").fetchone()
        state = json.loads(raw)
        state["entities"]["player"]["weapon"] = "Boathook"
        state["entities"]["foe"] = {"kind": "character", "name": "Foe", "hp": 90, "max_hp": 90}
        state["scene"]["present"].append("foe")
        state["fight"] = {"round": 1, "first": "pcs", "foes": ["foe"]}
        db.execute("UPDATE campaign SET initial_state=?", (json.dumps(state),))
    session = CampaignSession.open(path, **make)
    view = session.press_turn("attack_thrown", "foe")
    lost = session.latest().item_changes
    assert view.item_changes == lost and not [c for c in lost if c.count > 0]
