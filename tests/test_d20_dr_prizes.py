"""What becomes of a ship the party has beaten and lashed to its own (D-255, issue #896)."""

from __future__ import annotations

import copy

import pytest
from test_d20_dr_seafight import SAMPLE
from test_d20_dr_seafight import _state as _at_sea

from aigm.core import GameState, apply_delta
from aigm.dice import Dice
from aigm.ruleset import Action, Foe, IntentError
from aigm.rulesets.d20_dr import D20DR, ships, with_rules_pack


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _state(rs: D20DR, mine: dict | None = None, theirs: dict | None = None) -> dict:
    """The Raven lies taken beside the Gull."""
    mine = {"boarded": "raven", **(mine or {})}
    state = _at_sea(rs, mine, {"boarded": "gull", "broken": True, **(theirs or {})})
    state["entities"]["raven"]["in_sight_of"] = "gull"
    state["entities"]["gull"]["at"] = {"map": "isles", "point": [5, 6]}
    return state


def _press(rs: D20DR, state: dict, button: str, option: str | None = None) -> dict:
    """The state after a press, with every change checked as the turn checks it."""
    result = rs.resolve(rs.press("ann", button, option, state), state, Dice(1))
    assert result.success, result.summary
    after = GameState.from_json(copy.deepcopy(state))
    for delta in result.deltas:
        assert rs.validate_delta(delta, after.to_json()), delta
        after = apply_delta(after, delta)
    return after.to_json()


def _ship(rs: D20DR, state: dict, ship: str) -> dict:
    block = ships.block(state["entities"][ship], rs.pack.ships)
    assert block is not None
    return block


def test_the_panel_waits_beside_the_story_until_the_party_chooses(rs):
    shown = rs.panel("ann", _state(rs))
    assert shown is not None and shown.docked and shown.heading == "Prize"
    assert [(b.label, b.enabled) for b in shown.buttons] == [
        ("Take command", True),
        ("Cast off", True),
        ("Scuttle", True),
    ]
    assert [(r.id, r.detail) for r in shown.rows] == [
        ("raven", "taken, hull 40 of 40, crew 20"),
        ("gull", "your ship, hull 40 of 40, crew 20"),
    ]
    for way in ("prize:command", "prize:scuttle"):  # hard to take back, so asked first
        assert next(b for b in shown.buttons if b.id == way).confirm
    assert rs.panel("ann", _at_sea(rs)) is None
    assert not rs.panel("ann", {**_state(rs), "fight": {"foes": [], "round": 1}}).docked


def test_the_wounded_can_still_be_treated(rs):
    state = _state(rs)
    state["entities"]["ann"]["hp"] = 1
    state["entities"]["ann"]["max_hp"] = 5
    assert rs.panel("ann", state).buttons[-1].id == "treat"


def test_a_ship_not_taken_can_only_be_cast_off_from(rs):
    state = _state(rs, theirs={"broken": False})
    shown = rs.panel("ann", state)
    assert shown.heading == "Lashed together"
    assert [b.id for b in shown.buttons if b.enabled] == ["prize:cast_off"]
    assert "has not given up" in shown.buttons[0].reason
    with pytest.raises(IntentError, match="not given up"):
        rs.resolve(Action("prize", "ann", {"way": "scuttle"}), state, Dice(1))
    sunk = _state(rs, theirs={"sunk": True, "hp": 0})  # it went down while they were lashed
    assert "has sunk" in rs.panel("ann", sunk).buttons[0].reason
    assert _ship(rs, _press(rs, sunk, "prize:cast_off"), "gull")["boarded"] is None


def test_winning_the_fight_on_deck_takes_the_ship(rs):
    state = _state(rs, theirs={"broken": False})
    down = {"kind": "character", "name": "Mate", "hp": 0, "max_hp": 4, "dead": True}
    state["entities"]["mate"] = down
    state["fight"] = {"first": "pcs", "round": 1, "foes": ["mate"]}
    action = Action("rest", "ann", {}, (Foe("mate"),))
    result = rs.resolve_attacks(action, None, state, Dice(1))
    assert "The Raven is taken." in result.details["notes"]
    block = [d.value for d in result.deltas if d.target == "raven" and d.path == "ship"][-1]
    assert block["broken"] is True and block["crew"] == 19  # the mate is dead


def test_casting_off_frees_both_ships_and_leaves_the_beaten_behind(rs):
    state = _state(rs)
    state["entities"]["mate"] = {"kind": "character", "name": "Mate", "surrendered": True}
    state["entities"]["mate"]["last_place"] = "gull"
    down = {"kind": "character", "name": "Bosun", "hp": 0, "max_hp": 4}  # down, not dead
    state["entities"]["bosun"] = down
    state["entities"]["clerk"] = {"kind": "character", "name": "Clerk"}  # a guest comes along
    state["scene"] = {"location": "raven", "present": ["ann", "bo", "mate", "bosun", "clerk"]}
    after = _press(rs, state, "prize:cast_off")
    assert _ship(rs, after, "gull")["boarded"] is None
    assert _ship(rs, after, "raven")["boarded"] is None
    assert after["scene"]["location"] == "gull"
    assert after["scene"]["present"] == ["ann", "bo", "clerk"]
    assert after["entities"]["mate"]["last_place"] == "raven"  # not still aboard the Gull
    assert rs.panel("ann", after) is None


def test_scuttling_sinks_the_prize(rs):
    after = _press(rs, _state(rs), "prize:scuttle", "yes")
    assert _ship(rs, after, "raven")["sunk"] is True
    assert "in_sight_of" not in after["entities"]["raven"]
    assert not _ship(rs, after, "gull").get("sunk")


def test_taking_command_moves_the_crew_the_stores_and_the_party(rs):
    mine = {"crew": 9, "food": 4, "cargo": 3, "specialists": ["gun_captain"]}
    state = _state(rs, mine, {"hp": 20})
    after = _press(rs, state, "prize:command", "adrift")
    new, old = _ship(rs, after, "raven"), _ship(rs, after, "gull")
    assert (new["crew"], new["food"], new["specialists"]) == (9, 4, ["gun_captain"])
    assert new["broken"] is False and new["hp"] == 20 and new["cargo"] == 0
    assert old["cargo"] == 3 and not old.get("specialists") and not old.get("sunk")
    assert old["food"] == 0  # moved, not copied
    raven = after["entities"]["raven"]
    assert raven["at"] == {"map": "isles", "point": [5, 6]} and "in_sight_of" not in raven
    assert after["scene"]["location"] == "raven"
    assert {after["entities"][pc]["own_ship"] for pc in ("ann", "bo")} == {"raven"}
    assert after["entities"]["ann"]["captain"] is True
    assert rs.panel("ann", after) is None


def test_the_old_ship_can_be_sunk_and_a_wreck_cant_be_taken(rs):
    after = _press(rs, _state(rs), "prize:command", "scuttle")
    assert _ship(rs, after, "gull")["sunk"] is True
    wreck = _state(rs, theirs={"hp": 0})
    assert "derelict" in rs.panel("ann", wreck).buttons[0].reason
    with pytest.raises(IntentError, match="derelict"):
        rs.press("ann", "prize:command", "adrift", wreck)


def test_a_choice_needs_a_ship_and_no_fight(rs):
    action = Action("prize", "ann", {"way": "cast_off"})
    with pytest.raises(IntentError, match="no ship is lashed"):
        rs.resolve(action, _at_sea(rs), Dice(1))
    with pytest.raises(IntentError, match="fight goes on"):
        rs.resolve(action, {**_state(rs), "fight": {"foes": [], "round": 1}}, Dice(1))
    with pytest.raises(IntentError, match="way is one of"):
        rs.resolve(Action("prize", "ann", {"way": "sell"}), _state(rs), Dice(1))


def test_nothing_is_chosen_or_taken_from_the_shore(rs):
    state = _state(rs, theirs={"broken": False})
    state["scene"]["location"] = "sea"
    state["entities"]["thug"] = {"kind": "character", "name": "Thug", "hp": 0, "dead": True}
    assert rs.panel("ann", state) is None
    with pytest.raises(IntentError, match="no ship is lashed"):
        rs.resolve(Action("prize", "ann", {"way": "cast_off"}), state, Dice(1))
    state["fight"] = {"first": "pcs", "round": 1, "foes": ["thug"]}
    result = rs.resolve_attacks(Action("rest", "ann", {}, (Foe("thug"),)), None, state, Dice(1))
    assert not any(d.target == "raven" for d in result.deltas)  # a brawl ashore takes no ship


def test_the_beaten_crew_takes_its_own_people_and_songs_along(rs):
    songs = {"day": 0, "sung": 1}
    theirs = {"specialists": ["gun_captain"], "shanties": ["heave"], "songs": songs}
    after = _press(rs, _state(rs, theirs=theirs), "prize:command", "adrift")
    new, old = _ship(rs, after, "raven"), _ship(rs, after, "gull")
    assert not {"specialists", "shanties", "songs"} & new.keys()  # the party's crew had none
    assert (old["specialists"], old["shanties"], old["songs"]) == (
        *list(theirs.values())[:2],
        songs,
    )


def test_crew_a_smaller_ship_has_no_room_for_is_told_of_and_counted(rs):
    state = _state(rs, {"crew": 18}, {"type": "skiff", "crew": 4})
    warned = next(b for b in rs.panel("ann", state).buttons if b.id == "prize:command")
    assert "room for only 4 of your 18 crew" in warned.confirm
    after = _press(rs, state, "prize:command", "adrift")
    assert _ship(rs, after, "raven")["crew"] == 4 and _ship(rs, after, "gull")["crew"] == 18
    full = _state(rs, {"crew": 20}, {"type": "skiff", "crew": 4})
    result = rs.resolve(Action("prize", "ann", {"way": "command"}), full, Dice(1))
    assert "She has no room for 16 of them, who stay behind." in result.details["notes"]
    assert _ship(rs, _press(rs, full, "prize:command", "adrift"), "gull")["crew"] == 20
