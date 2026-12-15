"""d20 fights: who is in, the cards, who still acts, and how a fight ends (D-035, D-036)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm import registry
from aigm.core import FIGHT_TARGET, DeltaError, GameState, apply_delta
from aigm.core.state import Entity
from aigm.dice import Dice
from aigm.ruleset import Action, Foe, StateDelta
from aigm.rulesets.d20 import D20
from aigm.rulesets.d20 import fight as fights

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)


def _state(**extra: dict) -> dict:
    def foe(name: str, hp: int = 6) -> dict:
        return {"kind": "character", "name": name, "hp": hp, "max_hp": hp, "attack": 1, "damage": 2}

    entities = {
        "pc": {"kind": "character", **RS.new_character({"name": "Wren"})},
        "orc": foe("Orc"),
        "imp": foe("Imp"),
    }
    entities.update(extra)
    return {
        "scene": {"location": None, "present": list(entities), "summary": ""},
        "entities": entities,
    }


def _attack(state: dict, *foes: str, seed: int = 1):
    action = Action("freeform", "pc", foes=tuple(Foe(f, "normal") for f in foes))
    return RS.resolve_attacks(action, None, state, Dice(seed))


def _fight_delta(result) -> StateDelta:
    (delta,) = [d for d in result.deltas if d.target == FIGHT_TARGET]
    return delta


def test_a_fight_starts_at_round_one_with_a_card_for_each_fighter() -> None:
    result = _attack(_state(), "orc", "imp")
    fight = _fight_delta(result).value
    assert fight["round"] == 2  # the exchange was round 1; the next is dealt
    assert sorted(fight["fighters"]) == ["imp", "orc", "pc"]
    assert sorted(fight["cards"].values()) == sorted(set(fight["cards"].values()))
    assert result.details["round"] == 1 and len(result.details["order"]) == 3
    assert "Fight, round 1. Order of action:" in RS.narration_brief(result)


def test_cards_are_numbered_without_repeats_and_replay_from_the_seed() -> None:
    cards = fights.draw_cards(["pc", "a", "b", "c"], ["pc"], Dice(7))
    assert sorted(cards.values()) == sorted(set(cards.values())) and len(cards) == 4
    assert cards == fights.draw_cards(["pc", "a", "b", "c"], ["pc"], Dice(7))


def test_npcs_share_a_card_only_past_ten() -> None:
    npcs = [f"n{i}" for i in range(12)]
    cards = fights.draw_cards(["pc", *npcs], ["pc"], Dice(3))
    assert len(set(cards.values())) == 10 and len(cards) == 13
    assert cards["n11"] == cards["n10"] == cards["n9"] or cards["n11"] == cards["n10"]


def test_someone_who_joins_waits_for_the_next_round() -> None:
    running = fights.join(None, ["pc", "orc"], ["pc"], Dice(1))
    again = fights.join(running, ["pc", "orc", "imp"], ["pc"], Dice(1))
    assert again["joining"] == ["imp"] and "imp" not in again["cards"]
    state = _state()
    state["fight"] = again
    result = _attack(state, "orc", "imp")
    assert {a["attacker"] for a in result.details["attacks"]} == {"orc"}  # no attack from imp
    nxt = _fight_delta(result).value
    assert "imp" in nxt["fighters"] and "imp" in nxt["cards"] and nxt["joining"] == []


def test_no_target_no_roll_for_the_down_fled_surrendered_and_bound() -> None:
    state = _state()
    state["entities"]["orc"]["hp"] = 0
    state["fight"] = {
        "round": 1,
        "pcs": ["pc"],
        "fighters": ["pc", "orc", "imp", "bat"],
        "cards": {"pc": 1, "orc": 2, "imp": 3, "bat": 4},
        "joining": [],
        "out": {"imp": "fled"},
        "prisoners": ["bat"],
    }
    state["entities"]["bat"] = {"kind": "character", "name": "Bat", "hp": 3, "max_hp": 3}
    result = _attack(state, "orc", "imp", "bat")
    assert result.details["attacks"] == []
    states = {row["id"]: row["state"] for row in result.details["fight"]}
    assert states == {"pc": "unhurt", "orc": "dead", "imp": "fled", "bat": "a prisoner"}


def test_a_fight_is_won_when_no_foe_can_fight_and_the_fight_is_cleared() -> None:
    state = _state()
    state["entities"]["orc"]["hp"] = 0
    state["entities"]["imp"]["hp"] = 0
    result = _attack(state, "orc", "imp")
    assert result.details["outcome"] == "won" and _fight_delta(result).value is None
    assert "The fight is over" in RS.narration_brief(result)


def test_a_fight_is_lost_when_every_player_character_is_at_zero() -> None:
    state = _state()
    state["entities"]["pc"]["hp"] = 1
    state["entities"]["orc"]["attack"] = 20
    state["entities"]["orc"]["damage"] = 50
    state["entities"]["imp"]["attack"] = 20
    for seed in range(1, 40):
        result = _attack(state, "orc", "imp", seed=seed)
        if result.details.get("outcome") == "lost":
            assert _fight_delta(result).value is None
            return
    raise AssertionError("the player character was never brought to 0 HP")


def test_a_whole_party_must_be_down_to_lose() -> None:
    state = _state(ally={"kind": "character", **RS.new_character({"name": "Bram"})})
    state["party"] = ["pc", "ally"]
    state["entities"]["pc"]["hp"] = 0
    result = _attack(state, "orc")
    assert result.details.get("outcome") is None


def test_the_fight_is_state_the_extractor_cannot_write() -> None:
    state = GameState(entities={"a": Entity("a", "character", {"hp": 1})})
    fight = {"round": 1, "pcs": ["a"], "fighters": ["a"], "cards": {"a": 1}, "joining": []}
    after = apply_delta(state, StateDelta("set", FIGHT_TARGET, "", fight))
    assert after.fight == fight and GameState.from_json(after.to_json()).fight == fight
    assert apply_delta(after, StateDelta("set", FIGHT_TARGET, "", None)).fight is None
    for bad in (
        StateDelta("create", FIGHT_TARGET, "", fight),  # the extractor's only operation
        StateDelta("set", FIGHT_TARGET, "round", 3),
        StateDelta("set", FIGHT_TARGET, "", [1]),
    ):
        with pytest.raises(DeltaError):
            apply_delta(state, bad)
    assert not RS.validate_delta(StateDelta("set", FIGHT_TARGET, "", [1]), {})


def test_a_turn_naming_no_foes_keeps_the_fight_while_a_foe_is_up() -> None:
    """D-133: the fight goes on; the orc still up keeps fighting."""
    state = _state()
    state["fight"] = fights.join(None, ["pc", "orc"], ["pc"], Dice(1))
    result = RS.resolve_attacks(Action("freeform", "pc"), None, state, Dice(1))
    assert result.details.get("outcome") is None
    assert _fight_delta(result).value is not None
    assert {a["attacker"] for a in result.details["attacks"]} <= {"orc"}


def test_a_peaceful_turn_ends_a_fight_with_no_foe_left_up() -> None:
    for gone in ({"hp": 0, "dead": True}, {"present": False}):
        state = _state()
        state["fight"] = fights.join(None, ["pc", "orc"], ["pc"], Dice(1))
        if gone.pop("present", True) is False:
            state["scene"]["present"] = ["pc", "imp"]  # the orc left the scene (D-075)
        state["entities"]["orc"].update(gone)
        result = RS.resolve_attacks(Action("freeform", "pc"), None, state, Dice(1))
        assert result.details["outcome"] == "ended" and _fight_delta(result).value is None
    state = _state()
    state["fight"] = fights.join(None, ["pc", "orc"], ["pc"], Dice(1))
    state["entities"]["orc"].update(hp=0, dead=True)
    result = RS.resolve_attacks(Action("freeform", "pc"), None, state, Dice(1))
    assert result.details["outcome"] == "ended" and _fight_delta(result).value is None
    assert "The fight has ended" in RS.narration_brief(result)
    assert not [d for d in result.deltas if d.target == "@clock"]


def test_a_new_fight_forgets_those_who_are_no_longer_in_the_scene() -> None:
    state = _state()
    state["fight"] = fights.join(None, ["pc", "orc"], ["pc"], Dice(1))
    state["scene"]["present"] = ["pc", "imp"]  # the party moved on; the orc stayed behind
    result = _attack(state, "imp")
    assert result.details.get("outcome") is None  # the orc left behind doesn't keep it going
    assert {a["attacker"] for a in result.details["attacks"]} <= {"imp"}
    assert "orc" not in _fight_delta(result).value["fighters"]


def test_nobody_attacks_a_defender_who_has_fled_or_surrendered() -> None:
    for word in fights.OUT_WORDS:
        state = _state()
        state["entities"]["orc"].update(attack=20, damage=50)
        state["fight"] = {
            "round": 1,
            "pcs": ["pc"],
            "fighters": ["pc", "orc"],
            "cards": {"pc": 1, "orc": 2},
            "joining": [],
            "out": {"pc": word},
        }
        result = _attack(state, "orc")
        assert result.details["attacks"] == []
        assert not [d for d in result.deltas if d.target == "pc"]  # no damage
        assert result.details["fight"][0]["state"] == word


def test_a_foe_on_an_earlier_card_acts_first_even_when_no_foe_is_named() -> None:
    """D-133: the foes still up keep their place in the order (D-041)."""
    state = _state()
    fight = fights.join(None, ["pc", "orc"], ["pc"], Dice(1))
    state["fight"] = {**fight, "cards": {"orc": 1, "pc": 10}}
    result = RS.resolve_attacks(Action("freeform", "pc"), None, state, Dice(1), "before")
    assert {a["attacker"] for a in result.details.get("attacks", [])} == {"orc"}


def test_a_foe_waiting_to_join_keeps_the_fight_going() -> None:
    state = _state()
    state["entities"]["orc"].update(hp=0, dead=True)
    running = fights.join(None, ["pc", "orc"], ["pc"], Dice(1))
    state["fight"] = fights.join(running, ["pc", "orc", "imp"], ["pc"], Dice(1))
    assert state["fight"]["joining"] == ["imp"]
    result = RS.resolve_attacks(Action("freeform", "pc"), None, state, Dice(1))
    assert result.details.get("outcome") != "ended"
    assert "imp" in _fight_delta(result).value["fighters"]
