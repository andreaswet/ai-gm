"""A sea fight played by buttons (D-295, issues #1037 and #1038)."""

from __future__ import annotations

import copy

import pytest
from test_d20_dr_seafight import SAMPLE, Script, _alongside, _state, _touching

from aigm.core import GameState, apply_delta, hexes
from aigm.dice import Dice
from aigm.ruleset import Bar, IntentError, Panel, Resolution
from aigm.rulesets.d20_dr import D20DR, captain, seafight, voyage, with_rules_pack


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _met(rs: D20DR, mine: dict | None = None, theirs: dict | None = None) -> dict:
    """At sea with the Raven alongside."""
    state = _state(rs, mine, theirs)
    state["entities"]["raven"]["in_sight_of"] = "gull"
    return state


def _panel(rs: D20DR, state: dict) -> Panel:
    panel = rs.panel("ann", state)
    assert panel is not None
    return panel


def _press(
    rs: D20DR, state: dict, button: str, dice: Dice, option: str | None = None
) -> tuple[dict, Resolution]:
    result = rs.resolve(rs.press("ann", button, option, state), state, dice)
    assert result.success, result.summary
    after = GameState.from_json(copy.deepcopy(state))
    for delta in result.deltas:
        assert rs.validate_delta(delta, after.to_json()), delta
        after = apply_delta(after, delta)
    return after.to_json(), result


def _buttons(panel: Panel) -> dict[str, str]:
    """The buttons and why each can't be pressed."""
    return {b.label: b.reason for b in panel.buttons}


@pytest.mark.parametrize(
    ("mine", "theirs", "words"),
    [
        ({}, {}, ["", ""]),
        ({"hp": 0}, {"broken": True}, ["derelict", "surrendered"]),
        ({"broken": True}, {"broken": True, "hp": 0}, ["", "derelict"]),
    ],
)
def test_what_keeps_a_ship_from_sailing_on_is_said_in_a_word(rs, mine, theirs, words):
    state = _met(rs, mine, theirs)
    state["fight"] = _touching(rs, state)
    assert [r.state for r in _panel(rs, state).rows] == words


def test_a_ship_alongside_is_attacked_with_a_button(rs):
    state = _met(rs, theirs={"hp": 25})
    panel = _panel(rs, state)
    assert panel.heading == "The Raven alongside" and panel.docked
    assert [r.bar for r in panel.rows] == [Bar("hull", 40, 40), Bar("hull", 25, 40)]
    assert _buttons(panel) == {"Attack": ""}
    after, result = _press(rs, state, panel.buttons[0].id, Dice(3))
    assert after["fight"]["foes"] == ["raven"] and after["fight"]["round"] == 2
    assert not any("can't carry out" in n for n in result.details["notes"])


def test_only_ships_beside_the_party_are_offered(rs):
    state = _met(rs)
    state["entities"]["raven"]["sighted"] = {"mind": "holds"}  # still some way off
    assert rs.panel("ann", state) is None
    state = _met(rs)
    state["entities"]["sea"]["scale"] = "location"  # in port
    assert "The Raven alongside" != getattr(rs.panel("ann", state), "heading", "")


def test_the_panel_of_a_sea_fight(rs):
    state = _state(rs, mine={"hp": 12, "rum": 0})
    state["fight"] = _alongside(rs, state)
    panel = _panel(rs, state)
    assert panel.heading == "Sea fight · round 1" and panel.docked
    ours, theirs = panel.rows
    assert ours.bar == Bar("hull", 12, 40) and theirs.name == "The Raven"
    assert theirs.detail.startswith("2 hexes starboard") and "guns bear" in theirs.detail
    assert panel.note.startswith("Fights worse: ") and "no rum" in panel.note
    shown = _buttons(panel)
    assert list(shown)[:3] == ["Broadside", "Close in", "Board"]
    assert list(shown)[-2:] == ["Repair", "Break away"]
    assert "% to hit" in panel.buttons[0].roll


def test_a_broadside_tells_what_the_guns_of_both_ships_did(rs):
    state = _state(rs)
    state["fight"] = _alongside(rs, state)
    # The party first: 15 hits for 3 and 3, the hull takes 1; small arms and the enemy miss.
    after, result = _press(rs, state, "sea:broadside", Script(6, 1, 15, 3, 3, 1, 2, 2, 2), "raven")
    rows = result.details["slip"]
    assert rows[0] == ("Broadside", "hit · 5 damage") and rows[1] == ("Small arms", "miss")
    assert any(label.startswith("The Raven's ") for label, _ in rows)
    assert after["entities"]["raven"]["ship"]["hp"] == 35


def test_the_same_seed_gives_the_same_fight(rs):
    def played() -> list:
        state, dice, told = _met(rs), Dice(11), []
        while (panel := rs.panel("ann", state)) and len(told) < 40:
            live = [b for b in panel.buttons if b.enabled]
            if told and not state.get("fight"):
                break
            pick = next((b for b in live if b.id == "sea:broadside"), live[0])
            option = pick.options[0][0] if pick.options else None
            state, result = _press(rs, state, pick.id, dice, option)
            told.append(result.details["slip"])
        return told

    assert played() == played()


@pytest.mark.parametrize("way", ["broadside", "close", "board", "ram", "repair", "away"])
def test_every_way_gives_orders_the_rules_accept(rs, way):
    """Whatever the enemy did first that round, on open water and among rocks."""
    for seed in range(12):
        state, dice = _met(rs, mine={"hp": 15, "misfired": ["small_arms"]}), Dice(seed)
        state, _ = _press(rs, state, "sea:attack:raven", dice)
        for _ in range(6):
            if not state.get("fight"):
                break
            state["fight"]["ships"]["gull"]["anchored"] = seed % 3 == 0
            button = next((b for b in _panel(rs, state).buttons if b.id == f"sea:{way}"), None)
            if button is None or not button.enabled:
                break
            option = button.options[0][0] if button.options else None
            state, result = _press(rs, state, button.id, dice, option)
            assert not any("can't carry out" in n for n in result.details["notes"]), [
                n for n in result.details["notes"] if "carry" in n
            ]


def test_board_is_offered_only_within_reach(rs):
    state = _state(rs)
    state["fight"] = _touching(rs, state)
    after, result = _press(rs, state, "sea:board", Script(6, 1), "raven")
    assert after["entities"]["gull"]["ship"]["boarded"] == "raven" and not after.get("fight")
    assert ("Boarded", "The Raven") in result.details["slip"]
    state["fight"]["ships"]["gull"]["at"] = "A1"
    state["fight"]["ships"]["raven"]["at"] = "N10"
    assert _buttons(_panel(rs, state))["Board"] == "Too far this round"
    with pytest.raises(IntentError, match="Too far"):
        rs.press("ann", "sea:board", "raven", state)


def test_breaking_away_makes_for_the_edge_and_ends_the_fight(rs):
    state, dice = _met(rs), Dice(4)
    state, _ = _press(rs, state, "sea:attack:raven", dice)
    for _ in range(12):
        if not state.get("fight"):
            break
        state, result = _press(rs, state, "sea:away", dice)
    assert not state.get("fight") and ("The Gull", "gets clear") in result.details["slip"]
    assert rs.panel("ann", state) is None  # she is no longer alongside


def test_guns_that_misfired_are_repaired_first(rs):
    state = _state(rs, mine={"misfired": ["broadsides", "small_arms"]})
    state["fight"] = _alongside(rs, state)
    panel = _panel(rs, state)
    assert _buttons(panel)["Broadside"] == "The guns misfired: repair them first"
    assert next(b for b in panel.buttons if b.label == "Repair").roll == "the guns"
    after, result = _press(rs, state, "sea:repair", Script(6, 1, 20))
    assert result.details["slip"][0] == ("Repair", "guns fixed")
    assert after["entities"]["gull"]["ship"]["misfired"] == []


def test_an_enemy_with_no_gun_left_repairs_them(rs):
    state = _state(rs, theirs={"misfired": ["broadsides", "small_arms"]})
    sail = seafight.Sail(
        rs.pack, rs.pack.sea, captain.Changes(state), _alongside(rs, state), Script(20)
    )
    seafight.enemy_turn(sail, "raven", "gull")
    assert sail.told == [("The Raven's repair", "guns fixed")]


def test_on_a_wreck_the_round_can_only_go_by(rs):
    state = _state(rs, mine={"hp": 0})
    state["fight"] = _alongside(rs, state)
    assert _buttons(_panel(rs, state)) == {"Wait": ""}
    _, result = _press(rs, state, "sea:wait", Dice(2))
    assert not any("can't carry out" in n for n in result.details["notes"])


def test_a_ship_that_gave_up_out_of_reach_can_still_be_boarded(rs):
    for beaten in ({"broken": True}, {"hp": 0}):
        state = _met(rs, theirs=beaten)
        panel = _panel(rs, state)
        assert _buttons(panel) == {"Board": ""}
        after, result = _press(rs, state, panel.buttons[0].id, Dice(1))
        assert after["entities"]["gull"]["ship"]["boarded"] == "raven"
        assert after["entities"]["raven"]["ship"]["boarded"] == "gull"
        assert result.details["slip"] == [["Boarded", "The Raven"]]
        assert result.details.get("to_tell", False) is ("broken" in beaten)
        fights = "surrendered" not in " ".join(result.details["notes"])
        assert fights is (beaten == {"hp": 0})


def test_the_game_master_tells_only_the_big_moments_at_sea(rs):
    before = _state(rs)
    before["fight"] = _alongside(rs, before)
    now = copy.deepcopy(before)
    now["fight"]["round"] = 2
    now["entities"]["raven"]["ship"]["hp"] = 21
    assert not rs.tells_now(before, now, [])
    now["entities"]["raven"]["ship"]["hp"] = 20  # half
    assert rs.tells_now(before, now, [])
    later = copy.deepcopy(now)
    later["entities"]["raven"]["ship"]["hp"] = 3
    assert not rs.tells_now(now, later, [])
    later["entities"]["raven"]["ship"]["broken"] = True
    assert rs.tells_now(now, later, [])


def test_why_the_crew_fights_worse(rs):
    sea = rs.pack.sea
    whole = {"skill": 1, "hp": 40, "max_hp": 40, "crew": 10, "crew_min": 5, "rum": 3}
    assert voyage.worse(sea, whole, 0) == ""
    worn = {**whole, "rum": 0, "hp": 5, "crew": 2}
    words = voyage.worse(sea, worn, 0).split(", ")
    assert set(words) == {"no rum", "hull damaged", "short-handed"}


def test_the_way_out_goes_round_the_land(rs):
    """Hemmed in on three sides, the ship heads for the open water."""
    state = _state(rs)
    fight_now = _alongside(rs, state)
    fight_now["board"] = hexes.parse_hex_board(
        ["##############", "#............#", "#............#", "#............#", "#............."]
        + ["##############"]
    ).to_json()
    fight_now["ships"]["gull"] = {"at": "C3", "facing": 5}
    fight_now["ships"]["raven"] = {"at": "C5", "facing": 0}
    state["fight"], dice = fight_now, Dice(6)
    for _ in range(20):
        if not state.get("fight"):
            break
        state["entities"]["gull"]["ship"]["hp"] = 40
        state, _ = _press(rs, state, "sea:away", dice)
    assert not state.get("fight")
