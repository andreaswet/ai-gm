"""What becomes of a ship the party has beaten and lashed to its own (D-255, issue #896)."""

from __future__ import annotations

import copy
import json
from dataclasses import replace

import pytest
from test_d20_dr_seafight import SAMPLE
from test_d20_dr_seafight import _state as _at_sea

from aigm.core import GameState, apply_delta
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.ruleset import Action, Button, Foe, IntentError
from aigm.rulesets.d20_dr import D20DR, prizes, ships, with_rules_pack
from aigm.rulesets.d20_dr.sheet import Changes


@pytest.fixture
def rs() -> D20DR:
    """The sample pack without trade goods and kinds of prize: any goods will do (D-264)."""
    pack = with_rules_pack(SAMPLE).pack
    assert pack.sea is not None
    return D20DR(replace(pack, sea=replace(pack.sea, goods={}, loot={})))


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


def _button(rs: D20DR, state: dict, button: str) -> Button:
    return next(b for b in rs.panel("ann", state).buttons if b.id == button)


def _ship(rs: D20DR, state: dict, ship: str) -> dict:
    block = ships.block(state["entities"][ship], rs.pack.ships)
    assert block is not None
    return block


def test_the_panel_waits_beside_the_story_until_the_party_chooses(rs):
    shown = rs.panel("ann", _state(rs))
    assert shown is not None and shown.docked and shown.heading == "Prize"
    assert [(b.label, b.enabled) for b in shown.buttons] == [
        ("Take cargo", False),  # nobody has seen her hold yet
        ("Capture crew", True),
        ("Take command", True),
        ("Cast off", True),
        ("Scuttle", True),
    ]
    assert not shown.rows
    # A second line only where a number helps the choice.
    assert [b.label for b in shown.buttons if b.roll] == ["Take cargo", "Capture crew"]
    for way in ("prize:command", "prize:scuttle"):  # hard to take back, so asked first
        assert next(b for b in shown.buttons if b.id == way).confirm
    assert rs.panel("ann", _at_sea(rs)) is None
    assert not rs.panel("ann", {**_state(rs), "fight": {"foes": [], "round": 1}}).docked


def test_the_wounded_can_still_be_treated(rs):
    state = _state(rs)
    state["entities"]["ann"]["hp"] = 1
    state["entities"]["ann"]["max_hp"] = 5
    assert rs.panel("ann", state).buttons[-1].id == "prize:scuttle"  # with nothing to do it with
    state["entities"]["ann"]["items"] = {"bandages": 1}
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
    after = _press(rs, state, "prize:cast_off", "adrift")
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
    assert new["broken"] is False and new["hp"] == 20
    assert (new["cargo"], old["cargo"]) == (3, 0)  # what fits comes too
    assert not old.get("specialists") and not old.get("sunk")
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
    assert "derelict" in _button(rs, wreck, "prize:command").reason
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


def _fill(rs: D20DR, state: dict, *goods: tuple[object, object]) -> tuple[dict, list[str]]:
    rows = [{"goods": what, "slots": slots} for what, slots in goods]
    deltas, refused = rs.fill_holds(state, rows)
    after = GameState.from_json(copy.deepcopy(state))
    for delta in deltas:
        assert rs.validate_delta(delta, after.to_json()), delta
        after = apply_delta(after, delta)
    return after.to_json(), refused


def _waits(rs: D20DR, state: dict) -> list[str]:
    return [ship.ship for ship in rs.ship_holds(state) if ship.waits]


def test_the_gm_picks_the_goods_once_and_code_counts_them(rs):
    state = _state(rs)
    (waits,) = rs.ship_holds(state)
    assert (waits.ship, waits.waits, waits.exact) == ("raven", 8, False)
    after, refused = _fill(rs, state, ("sugar", 5), ("tar", 0), ("rum", 4), ("Rum", 2))
    assert _ship(rs, after, "raven")["hold"] == {"sugar": 5, "rum": 3}  # cut to what fits
    assert refused == [
        "tar fills a whole number of slots, 1 or more",
        "The Raven has no slot left for Rum",
    ]
    assert not _waits(rs, after)
    assert _fill(rs, after, ("gold", 1))[1] == ["no ship waits for its cargo"]
    empty, _ = _fill(rs, state)
    assert _ship(rs, empty, "raven")["hold"] == {} and not _waits(rs, empty)
    for waiting in (_state(rs, theirs={"broken": False}), {**state, "fight": {"foes": []}}):
        assert not _waits(rs, waiting)


PEOPLE = (
    *("slaves", "African slaves", "Slave-made sugar", "four prisoners", "Captive", "women"),
    *("captured crew", "passengers", "Spanish soldiers", "seamen", "a crewman", "natives"),
)


@pytest.mark.parametrize("what", PEOPLE)
def test_people_are_never_cargo(rs, what):
    after, refused = _fill(rs, _state(rs), (what, 1))
    assert "people are never cargo" in refused[0]
    assert _waits(rs, after)  # nothing was laid in the hold
    action = Action("stow_cargo", "ann", {"slots": 1, "what": what})
    with pytest.raises(IntentError, match="never cargo"):
        rs.resolve(action, _state(rs), Dice(1))


def test_things_made_for_people_may_be_cargo(rs):
    goods = (
        *("sailors' clothes", "cannons", "women's shoes", "manacles"),
        *("crew rations", "pirate flags", "ottoman rugs", "talismans"),
    )
    assert not _fill(rs, _state(rs), *((what, 1) for what in goods))[1]


def test_cargo_moves_to_the_partys_hold_as_far_as_it_fits(rs):
    held = {"cargo": 5, "hold": {"rum": 5}}
    state, _ = _fill(rs, _state(rs, held), ("sugar", 4), ("Rum", 2))
    button = next(b for b in rs.panel("ann", state).buttons if b.id == "prize:cargo")
    assert button.options == (
        ("all", "Fill your hold"),
        ("sugar", "Sugar"),
        ("Rum", "Rum"),
    )
    assert button.option_rolls == ("3 slots", "3 of 4 slots", "2 slots")
    one = _press(rs, state, "prize:cargo", "Rum")
    assert _ship(rs, one, "gull")["hold"] == {"rum": 7}
    assert _ship(rs, one, "raven")["hold"] == {"sugar": 4}
    assert _ship(rs, one, "gull")["boarded"] == "raven"  # still lashed, to choose again
    full = _press(rs, one, "prize:cargo", "sugar")
    assert _ship(rs, full, "gull")["hold"] == {"rum": 7, "sugar": 1}
    assert _ship(rs, full, "raven")["cargo"] == 3
    button = next(b for b in rs.panel("ann", full).buttons if b.id == "prize:cargo")
    assert not button.enabled and button.reason == "Your hold is full"
    with pytest.raises(IntentError, match="hold is full"):
        rs.resolve(Action("prize", "ann", {"way": "cargo"}), full, Dice(1))


def test_cargo_counted_before_goods_had_names_is_kept(rs):
    state = _state(rs, theirs={"cargo": 3})
    assert not _waits(rs, state)
    after = _press(rs, state, "prize:cargo", "cargo")
    assert _ship(rs, after, "gull")["hold"] == {"cargo": 3}
    assert _ship(rs, after, "raven")["cargo"] == 0


def test_no_cargo_from_an_empty_or_untaken_ship(rs):
    empty, _ = _fill(rs, _state(rs))
    for state, why in (
        (empty, "hold is empty"),
        (_state(rs), "Nobody has seen"),
        (_state(rs, theirs={"broken": False, "cargo": 2}), "not given up"),
    ):
        with pytest.raises(IntentError, match=why):
            rs.resolve(Action("prize", "ann", {"way": "cargo"}), state, Dice(1))


def test_taking_command_brings_the_cargo_that_fits(rs):
    held = {"cargo": 6, "hold": {"rum": 6}}
    state, _ = _fill(rs, _state(rs, held), ("sugar", 5))
    warned = _button(rs, state, "prize:command").confirm
    assert "room for 3 of your 6 cargo; the rest stays on The Gull" in warned
    after = _press(rs, state, "prize:command", "adrift")
    assert _ship(rs, after, "raven")["hold"] == {"sugar": 5, "rum": 3}
    assert _ship(rs, after, "gull")["hold"] == {"rum": 3}
    full, _ = _fill(rs, _state(rs, held), ("sugar", 8))
    assert "no room for your cargo; it stays on" in _button(rs, full, "prize:command").confirm


def test_a_turn_beside_a_captured_ship_fills_her_hold_once(rs):
    """The narrator is asked to show the hold, and the extractor's report goes through code."""
    usage = Usage(0, 0, 0.0)
    found = [{"goods": "sugar", "slots": 3}, {"goods": "captives", "slots": 1}]
    report = {"deltas": [], "scene": {}, "happened": "", "cargo_found": found}
    story = FakeProvider([Completion("Her hold smells of sugar.", usage)] * 2)
    notes = FakeProvider([Completion(json.dumps(report), usage)] * 2)
    intent = FakeProvider([Completion('{"kind": "freeform"}', usage)] * 2)
    with MemoryStore(":memory:") as memory:
        providers = Providers(intent, story, notes)
        pipeline = TurnPipeline(rs, providers, memory, TurnPrompts.load(), "ann")
        state = GameState.from_json(_state(rs))
        first = pipeline.run("I open her hatches.", state, 1)
        assert _ship(rs, first.state.to_json(), "raven")["hold"] == {"sugar": 3}
        assert "people are never cargo: captives" in [d.reason for d in first.dropped]
        second = pipeline.run("I look again.", first.state, 2)
    assert second.state.entities["raven"].attrs["ship"]["cargo"] == 3
    asked = [
        "Of her hold, at most 8 cargo slots are full" in c.messages[-1]["content"]
        for c in story.calls
    ]
    offered = ["- cargo_found" in c.messages[-1]["content"] for c in notes.calls]
    assert asked == offered == [True, False]


# --- her crew (D-290) -------------------------------------------------------------------


def _hand(rs: D20DR, state: dict, **params: object) -> tuple[dict, str]:
    result = rs.resolve(Action("captives", "ann", params), state, Dice(1))
    after = GameState.from_json(copy.deepcopy(state))
    for delta in result.deltas:
        assert rs.validate_delta(delta, after.to_json()), delta
        after = apply_delta(after, delta)
    return after.to_json(), result.summary


def _brief(rs: D20DR, state: dict, button: str) -> list[str]:
    return rs.resolve(rs.press("ann", button, None, state), state, Dice(1)).details["notes"]


def test_the_surviving_crew_is_captured_as_far_as_the_ship_can_hold_them(rs):
    state = _state(rs, {"captives": 5}, {"crew": 18})
    button = _button(rs, state, "prize:crew")
    assert (button.enabled, button.roll) == (True, "Room for 15 of 18 aboard")
    after = _press(rs, state, "prize:crew")
    assert (_ship(rs, after, "gull")["captives"], _ship(rs, after, "raven")["crew"]) == (20, 3)
    assert _ship(rs, after, "gull")["crew"] == 20 and not _ship(rs, after, "gull").get("hold")
    assert _button(rs, after, "prize:crew").reason == "Your ship can hold no more prisoners"
    assert "The Gull has no room for 3 more, who stay on their own ship." in _brief(
        rs, state, "prize:crew"
    )
    ghost = rs.panel("ann", _state(rs, theirs={"crew": 0}))
    assert "prize:crew" not in [b.id for b in ghost.buttons]
    with pytest.raises(IntentError, match="not given up"):
        rs.resolve(
            Action("prize", "ann", {"way": "crew"}), _state(rs, theirs={"broken": False}), Dice(1)
        )


def test_prisoners_who_would_join_have_a_button_beside_a_captured_ship(rs):
    state = _state(rs, {"captives": 9, "willing": 4, "crew": 17}, {"crew": 5})
    assert "prize:join" not in {b.id for b in rs.panel("ann", state).buttons}  # after the capture
    state = _press(rs, state, "prize:crew")
    state["entities"]["gull"]["ship"]["willing"] = 4
    join = _button(rs, state, "prize:join")
    assert (join.label, join.roll) == ("Let prisoners join", "Room for 3 of 4")
    done = rs.resolve(rs.press("ann", "prize:join", None, state), state, Dice(1))
    assert done.details["slip"] == [["Joined", "3 prisoners"]] and done.details["to_tell"]
    after = _press(rs, state, "prize:join")
    assert _ship(rs, after, "gull")["crew"] == 20
    assert _button(rs, after, "prize:join").reason == "No room for more crew"


def test_prisoners_sign_on_go_free_or_are_handed_over(rs):
    state = _state(rs, {"captives": 9, "willing": 4, "crew": 17})
    after, said = _hand(rs, state, way="join")  # as far as there are berths
    gull = _ship(rs, after, "gull")
    assert (gull["crew"], gull["captives"], gull["willing"]) == (20, 6, 1)
    assert said == "3 prisoners sign on with the crew of The Gull"
    with pytest.raises(IntentError, match="no room for more crew"):
        _hand(rs, after, way="join")
    after, said = _hand(rs, after, way="free", count=1)
    assert said == "1 prisoner is set free" and _ship(rs, after, "gull")["captives"] == 5
    for count in (0, 6, "two"):
        with pytest.raises(IntentError, match="from 1 to 5"):
            _hand(rs, after, way="hand_over", count=count)
    after, said = _hand(rs, after, way="hand_over")
    gull = _ship(rs, after, "gull")
    assert said == "5 prisoners are handed over" and (gull["captives"], gull["willing"]) == (0, 0)
    with pytest.raises(IntentError, match="holds no prisoners"):
        _hand(rs, after, way="free")


def test_the_player_is_warned_of_prisoners_left_behind(rs):
    state = _state(rs, {"captives": 20}, {"type": "skiff", "crew": 1})
    room = rs.pack.ships["skiff"].crew_max
    warned = _button(rs, state, "prize:command").confirm
    assert f"She has room for only {room} of your 20 prisoners." in warned
    after = _press(rs, state, "prize:command", "adrift")
    assert _ship(rs, after, "raven")["captives"] == room


def test_prisoners_come_along_when_the_party_takes_command(rs):
    state = _state(rs, {"captives": 7, "willing": 2}, {"crew": 3})
    after = _press(rs, state, "prize:command", "adrift")
    assert (_ship(rs, after, "raven")["captives"], _ship(rs, after, "raven")["willing"]) == (7, 2)
    assert not _ship(rs, after, "gull").get("captives") and _ship(rs, after, "gull")["crew"] == 3


@pytest.mark.parametrize("aboard", ["raven", "gull"])
def test_a_beaten_party_is_left_on_its_own_ship(rs, aboard):
    """The fallen of the other ship go with her, unless they fell on the party's deck (D-278)."""
    state = _state(rs, theirs={"broken": False})
    state["scene"] = {"location": aboard, "present": ["ann", "guard"]}
    state["entities"]["guard"] = {"kind": "character", "name": "Guard", "hp": 0, "dead": True}
    changes = Changes(state)
    prizes.adrift(changes, state, "ann", rs.pack)
    after = GameState.from_json(copy.deepcopy(state))
    for delta in changes.deltas:
        after = apply_delta(after, delta)
    assert after.scene.location == "gull"
    assert ("guard" in after.scene.present) == (aboard == "gull")
    assert after.entities["guard"].attrs.get("last_place") == (
        "raven" if aboard == "raven" else None
    )
    assert not _ship(rs, after.to_json(), "gull").get("boarded")
