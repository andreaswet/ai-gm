"""d20 fights on a square-grid board: placement, distances, moves and line of sight (D-120)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm import registry
from aigm.core import FIGHT_TARGET
from aigm.core.board import parse_board
from aigm.dice import Dice
from aigm.pipeline.intent import FREEFORM
from aigm.ruleset import Action, Foe, IntentError, Resolution
from aigm.rulesets.d20 import D20, surroundings
from aigm.rulesets.d20 import fight as fights

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)

HALL = parse_board(
    "hall",
    "A hall",
    """
    ##########
    #P......F#
    #...#....#
    #P..#..rF#
    ##########
    """,
    {"r": "rough"},
    environment="hall",
)


def _orc() -> dict:
    return {"kind": "character", "name": "Orc", "hp": 6, "max_hp": 6, "attack": 20, "damage": 2}


def _state(**at: tuple[int, int]) -> dict:
    fight = fights.join(None, ["pc", "orc"], ["pc"], Dice(1))
    fight = fights.on_board(fight, HALL, 2, ["pc", "orc"])
    for eid, spot in at.items():
        fight = fights._with_at(fight, eid, spot)
    return {
        "scene": {"location": None, "present": ["pc", "orc"], "summary": ""},
        "fight": fight,
        "entities": {
            "pc": {"kind": "character", **RS.new_character({"name": "Wren"})},
            "orc": _orc(),
        },
    }


def _fight(result) -> dict:
    return [d for d in result.deltas if d.target == FIGHT_TARGET][-1].value


def test_a_fight_starts_on_the_start_squares() -> None:
    fight = _state()["fight"]
    assert fights.at(fight, "pc") == (1, 1) and fights.at(fight, "orc") == (8, 1)
    assert fights.distance(fight, "orc") == 14 == fights.distance(fight, "pc", "orc")


def test_more_fighters_than_start_squares_take_the_nearest_free_ones() -> None:
    fight = fights.join(None, ["pc", "a", "b", "c"], ["pc"], Dice(1))
    fight = fights.on_board(fight, HALL, 2, ["pc", "a", "b", "c"])
    assert fights.at(fight, "a") == (8, 1) and fights.at(fight, "b") == (8, 3)
    assert fights.at(fight, "c") == (7, 1)


def test_nobody_starts_inside_a_solid_object() -> None:
    yard = parse_board(
        "yard", "A yard", "P..F", environment="yard", objects=[{"at": "A1", "name": "tree"}]
    )
    fight = fights.join(None, ["pc", "orc"], ["pc"], Dice(1))
    fight = fights.on_board(fight, yard, 2, ["pc", "orc"])
    assert fights.at(fight, "pc") == (1, 0) and fights.at(fight, "orc") == (3, 0)


def test_a_fight_begun_with_a_board_is_set_on_it() -> None:
    state = _state()
    del state["fight"]
    action = Action(FREEFORM, "pc", foes=(Foe("orc"),), board=HALL.to_json())
    result = RS.resolve_attacks(action, Resolution(True, ""), state, Dice(1))
    fight = _fight(result)
    assert fights.board_of(fight) == HALL
    assert fights.at(fight, "pc") is not None and fights.at(fight, "orc") is not None


def test_next_to_each_other_is_melee_and_two_squares_is_4_m() -> None:
    fight = _state(pc=(5, 1), orc=(6, 2))["fight"]
    assert fights.distance(fight, "pc", "orc") == 0
    fight = fights._with_at(fight, "orc", (7, 1))
    assert fights.distance(fight, "pc", "orc") == 4


def test_moving_closer_walks_the_squares_and_stops_next_to_the_foe() -> None:
    state = _state(pc=(3, 1), orc=(8, 1))
    result = RS.resolve(RS.press("pc", "move_in", "orc", state), state, Dice(1))
    fight = _fight(result)
    assert fights.at(fight, "orc") == (8, 1)  # the foe stays put
    assert fights.distance(fight, "pc", "orc") == 0 and fights.at(fight, "pc") == (7, 1)
    assert result.details["moved"] == 8


def test_a_wall_makes_the_walk_longer() -> None:
    # From B4 to the orc at G4 the wall at E3-E4 is in the way: round its end at E2.
    state = _state(pc=(1, 3), orc=(6, 3))
    result = RS.resolve(RS.press("pc", "move_in", "orc", state), state, Dice(1))
    assert fights.distance(_fight(result), "pc", "orc") == 0
    assert fights.at(_fight(result), "pc") == (5, 2) and result.details["moved"] == 8


def test_moving_away_from_melee_takes_the_evade_roll() -> None:
    state = _state(pc=(6, 1), orc=(7, 1))
    dice = Dice(3)
    result = RS.resolve(RS.press("pc", "move_away", None, state), state, dice)
    assert [roll.label for roll in dice.log] == [f"{RS.pack.evade_skill} roll"]
    assert fights.distance(_fight(result), "pc", "orc") > 0
    calm = _state(pc=(4, 1), orc=(8, 1))
    dice = Dice(3)
    RS.resolve(RS.press("pc", "move_away", None, calm), calm, dice)
    assert dice.log == []  # nobody in reach: no roll


def test_a_wall_blocks_a_shot_and_someone_in_the_way_gives_a_bane() -> None:
    fight = _state(pc=(1, 3), orc=(7, 3))["fight"]
    assert fights.sight(fight, "pc", "orc").state == "blocked"
    fight = fights._with_at(fights._with_at(fight, "pc", (1, 1)), "orc", (7, 1))
    assert fights.sight(fight, "pc", "orc").state == "clear"
    fight = fights.place(
        {**fight, "fighters": [*fight["fighters"], "ally"], "pcs": ["pc", "ally"]}, []
    )
    fight = fights._with_at(fight, "ally", (4, 1))
    assert fights.sight(fight, "pc", "orc").state == "partly"


def test_a_rough_square_counts_as_rough_ground() -> None:
    fight = _state(orc=(7, 3))["fight"]
    assert surroundings.rough(fight, "orc") and not surroundings.rough(fight, "pc")


def test_a_foe_walks_to_the_nearest_party_member() -> None:
    state = _state(pc=(1, 1), orc=(8, 1))
    fight = fights.with_distance(state["fight"], "orc", 6)
    assert fights.at(fight, "orc") == (4, 1) and fights.distance(fight, "orc") == 6
    fight = fights.with_distance(fight, "orc", 0)
    assert fights.at(fight, "orc") == (2, 1) and fights.distance(fight, "orc") == 0


def test_without_a_board_distances_work_as_before() -> None:
    fight = fights.join(None, ["pc", "orc"], ["pc"], Dice(1))
    fight = fights.with_distance(fight, "orc", 6)
    assert fights.distance(fight, "orc") == 6 == fights.distance(fight, "pc", "orc")
    assert fights.board_of(fight) is None and fights.sight(fight, "pc", "orc").state == "clear"


def test_moving_away_from_a_corner_with_nowhere_farther_is_refused() -> None:
    state = _state(pc=(1, 1), orc=(8, 3))
    with pytest.raises(IntentError, match="no free square"):
        RS.resolve(RS.press("pc", "move_away", None, state), state, Dice(1))


def test_moving_to_a_named_square_walks_there_or_says_why_not() -> None:
    state = _state(pc=(1, 1), orc=(8, 3))
    result = RS.resolve(Action("move", "pc", {"to": "d2"}), state, Dice(1))
    assert fights.at(_fight(result), "pc") == (3, 1) and "moves to D2" in result.summary
    for square, why in (("E3", "not open ground"), ("I4", "someone stands"), ("H2", "too far")):
        with pytest.raises(IntentError, match=why):
            RS.resolve(Action("move", "pc", {"to": square}), state, Dice(1))
    with pytest.raises(IntentError, match="not a square name"):
        RS.resolve(Action("move", "pc", {"to": "the door"}), state, Dice(1))


def test_the_ruleset_shows_the_board_and_who_stands_where() -> None:
    state = _state(pc=(1, 1), orc=(8, 3))
    view = RS.fight_board(state)
    assert view is not None
    data, positions = view
    assert data["id"] == "hall" and data["size"] == 2 and "at" not in data
    assert data["party"] == ["pc"] and set(data.get("reach", {})) <= {"pc"}
    assert positions == {"pc": (1, 1), "orc": (8, 3)}
    assert RS.fight_board({**state, "fight": None}) is None


def test_walking_past_a_foe_takes_the_evade_roll() -> None:
    # D2 to I2 runs past the orc at F3: in its reach on the way, out of it at both ends.
    state = _state(pc=(3, 1), orc=(5, 2))
    dice = Dice(3)
    result = RS.resolve(Action("move", "pc", {"to": "I2"}), state, dice)
    assert fights.at(_fight(result), "pc") == (8, 1)
    assert [roll.label for roll in dice.log] == [f"{RS.pack.evade_skill} roll"]


def _yard(**more: object) -> dict:
    """The orc at F2 of an open yard, the hero at B2."""
    yard = parse_board("yard", "A yard", "P......\n.......\n......F", environment="yard", **more)  # type: ignore[arg-type]
    fight = fights.join(None, ["pc", "orc"], ["pc"], Dice(1))
    fight = fights.on_board(fight, yard, 2, ["pc", "orc"])
    fight = fights._with_at(fights._with_at(fight, "pc", (1, 1)), "orc", (5, 1))
    return {**_state(), "fight": fight}


def test_a_half_wall_on_the_line_partly_hides_the_target() -> None:  # D-236
    for more in (
        {"edges": {"half_wall": ["D2w"]}},
        {
            "objects": [{"at": "D2", "name": "old_crate"}],
            "counts_as": {"old_crate": "half_wall"},
        },
    ):
        seen = fights.sight(_yard(**more)["fight"], "pc", "orc")
        assert seen.state == "partly"
        assert seen.by == ("a half wall" if "edges" in more else "an old crate")


def test_a_shot_past_a_half_wall_gets_a_bane_and_through_a_wall_is_refused() -> None:
    def shoot(more: dict) -> Resolution:
        state = _yard(**more)
        state["entities"]["pc"] |= {"weapon": "Sling"}
        return RS.resolve(Action("attack", "pc", {"target": "orc"}), state, Dice(1))

    result = shoot({"edges": {"half_wall": ["D2w"]}})
    assert "partly hidden behind a half wall" in str(result.details)
    with pytest.raises(IntentError, match="a wall is in the way"):
        shoot({"edges": {"wall": ["D2w"]}})


def test_a_wall_between_two_squares_keeps_blows_out() -> None:
    state = _yard(edges={"wall": ["F1w", "F2w", "F3w"]})
    state["fight"] = fights._with_at(state["fight"], "pc", (4, 1))
    assert fights.distance(state["fight"], "pc", "orc") == 4  # beside it, but out of reach
    with pytest.raises(IntentError, match="out of reach"):
        RS.resolve(Action("attack", "pc", {"target": "orc"}), state, Dice(1))


def test_the_way_to_someone_on_the_floor_above_goes_by_the_ladder() -> None:
    loft = {
        "floors": [{"grid": ".......\n.......\n.......", "heights": ["4444444"] * 3}],
        "links": {"ladder": [["C2", "C2/1"]]},
    }
    state = _yard(**loft)
    state["fight"] = fights._with_at(state["fight"], "orc", (1, 1, 1))  # right above the hero
    moved = RS.resolve(RS.press("pc", "move_in", "orc", state), state, Dice(1))
    assert fights.at(_fight(moved), "pc") == (2, 1, 1) and moved.details["moved"] == 4
    struck = RS.resolve(Action("attack", "pc", {"target": "orc"}), state, Dice(1))
    assert fights.at(_fight(struck), "pc") == (2, 1, 1)
    foe = fights.close_in(state["fight"], "orc", 0, 10)
    assert fights.at(foe, "orc") == (2, 1)


def test_a_ladder_shorter_than_the_drop_costs_only_the_walk() -> None:
    loft = {
        "floors": [{"grid": ".......\n.......\n.......", "heights": ["eeeeeee"] * 3}],
        "links": {"ladder": [["C2", "C2/1"]]},
    }
    state = _yard(**loft)  # seven squares up, but only two steps by the ladder
    state["fight"] = fights._with_at(state["fight"], "orc", (1, 1, 1))
    attack = {b.id: b for b in RS.panel("pc", state).buttons}["attack"]
    assert attack.enabled and attack.options[0][0] == "orc"
    struck = RS.resolve(Action("attack", "pc", {"target": "orc"}), state, Dice(1))
    assert fights.at(_fight(struck), "pc") == (2, 1, 1) and struck.details["closed"] == 4


def test_the_page_gets_the_squares_the_hero_can_still_reach() -> None:
    state = _yard(objects=[{"at": "C2", "name": "half_wall"}])
    data, _ = RS.fight_board(state) or ({}, {})
    shown = data["reach"]["pc"]
    assert (2, 0) in shown and (2, 1) not in shown and (5, 1) not in shown


def test_the_shaded_squares_do_not_give_a_hidden_foe_away() -> None:  # D-208
    state = _yard()
    state["fight"] = {**fights._with_at(state["fight"], "orc", (2, 1)), "late": {"orc": 3}}
    data, positions = RS.fight_board(state) or ({}, {})
    assert "orc" not in positions and (2, 1) in data["reach"]["pc"]


def _long_reach_map() -> dict:
    """The hero at C1 on the ground, the orc at F1/1 on a ledge with its ladder at the far end."""
    ledge = {"grid": "_____..", "heights": ["0000044"]}
    row = parse_board(
        "ledge",
        "A ledge",
        "P.....F",
        environment="yard",
        floors=[ledge],
        links={"ladder": [["A1", "G1/1"]]},
    )
    fight = fights.join(None, ["pc", "orc"], ["pc"], Dice(1))
    fight = fights.on_board(fight, row, 2, ["pc", "orc"])
    return fights._with_at(fights._with_at(fight, "pc", (2, 0)), "orc", (5, 0, 1))


def test_a_long_weapon_strikes_from_the_nearest_square_it_reaches_from() -> None:
    fight = _long_reach_map()
    near = fights.strike_from(fight, "pc", ["orc"], 4, 2)
    assert near is not None and fights.at(near, "pc") == (3, 0)  # not back to the ladder
    state = {**_state(), "fight": fight}
    state["entities"]["pc"] |= {"weapon": "Hookblade"}
    attack = {b.id: b for b in RS.panel("pc", state).buttons}["attack"]
    assert attack.enabled
    struck = RS.resolve(
        Action("attack", "pc", {"target": "orc", "damage_type": "slash"}), state, Dice(1)
    )
    assert fights.at(_fight(struck), "pc") == (3, 0) and struck.details["closed"] == 2
    assert fights.strike_from(fight, "pc", ["orc"], 4, 0) is None
    assert fights.strike_from(fight, "pc", ["orc"], 2, 2) is None


def test_a_long_weapon_goes_round_a_wall_it_is_near_enough_to_strike_over() -> None:
    state = _yard(edges={"wall": ["D2w"]})
    fight = fights._with_at(fights._with_at(state["fight"], "pc", (2, 1)), "orc", (4, 1))
    assert fights.distance(fight, "pc", "orc") == 4
    for eid, other in (("pc", "orc"), ("orc", "pc")):
        near = fights.strike_from(fight, eid, [other], 4, 10)
        assert near is not None and fights.at(near, eid) != fights.at(fight, eid)
        assert fights.sight(near, eid, other).state != "blocked"
