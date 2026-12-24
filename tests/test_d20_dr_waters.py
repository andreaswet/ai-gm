"""The sea round a fight, cut from the chart (D-252, issue #902)."""

from dataclasses import replace
from itertools import product
from pathlib import Path

import pytest

from aigm.core import hexes
from aigm.core.events import action_from_json, action_to_json
from aigm.core.terrain import Terrain
from aigm.dice import Dice
from aigm.ruleset import Action
from aigm.rulesets.d20_dr import seafight, waters, with_rules_pack
from aigm.rulesets.d20_dr.sea import Sea
from aigm.rulesets.d20_dr.waters import Lie

SAMPLE = Path(__file__).parent.parent / "playtests" / "rules" / "d20_dr-sample"
OPEN_SEA = {"rows": [[1] * 5] * 5, "at": [2.5, 2.5]}
SOUTH = {"rows": [[1] * 5] * 3 + [[0] * 5] * 2, "at": [2.5, 2.7]}
REEF = {"rows": [[4] * 5] * 5, "at": [2.5, 2.5]}
CHANNEL = {"rows": [[0] * 5] * 2 + [[1] * 5] + [[0] * 5] * 2, "at": [2.5, 2.5]}


@pytest.fixture
def sea() -> Sea:
    found = with_rules_pack(SAMPLE).pack.sea
    assert found is not None
    return found


def _tags(board: hexes.HexBoard, name: str) -> list[hexes.Hex]:
    return [h for h in board.hexes() if board.tag(h) == name]


def test_the_chart_is_cut_round_the_ship() -> None:
    chart = Terrain(4, 3, 100, 1.0, bytes([1, 1, 1, 0, 1, 4, 1, 0, 1, 1, 1, 0]))
    cut = chart.around((250, 160), 1)
    assert cut == {"rows": [[1, 1, 0], [4, 1, 0], [1, 1, 0]], "at": [1.5, 1.6]}
    assert chart.around((10, 10), 1)["rows"][0] == [1, 1, 1]  # beyond the chart is open sea


def test_the_shore_lies_on_the_side_it_has_on_the_chart(sea: Sea) -> None:
    board = waters.cut_board(sea, SOUTH, Dice(1))
    land = _tags(board, "land")
    assert land and all(y > sea.height // 2 for _, y in land)
    assert not any(board.is_open(h) for h in land)
    assert waters.land_lies(board) == "Land lies to the south."
    for flip, side in (
        (lambda r: r[::-1], "north"),
        (lambda r: list(zip(*r, strict=True)), "east"),
    ):
        rows = [list(row) for row in flip(SOUTH["rows"])]
        board = waters.cut_board(sea, {"rows": rows, "at": [2.5, 2.5]}, Dice(1))
        assert waters.land_lies(board) == f"Land lies to the {side}."


def test_reef_water_has_reefs_and_open_sea_has_none(sea: Sea) -> None:
    board = waters.cut_board(sea, REEF, Dice(2))
    reefs = _tags(board, "reef")
    assert 8 <= len(reefs) <= 45 and not _tags(board, "land")
    assert board == waters.cut_board(sea, REEF, Dice(2)) != waters.cut_board(sea, REEF, Dice(3))
    dice = Dice(2)
    assert set("".join(waters.cut_board(sea, OPEN_SEA, dice).rows)) == {"."} and not dice.log


@pytest.mark.parametrize("chart", [OPEN_SEA, SOUTH, REEF, CHANNEL])
def test_the_ships_lie_as_on_the_chart_with_room_to_sail(sea: Sea, chart: dict) -> None:
    cut = waters.cut_board(sea, chart, Dice(4))
    for where in range(0, 360, 15):
        lie = Lie(90, {"raven": (where, 270)})
        board, spots = waters.place(sea, cut, "gull", ["raven"], lie, Dice(0))
        ours, theirs = (hexes.parse_hex(spots[sid]["at"]) for sid in ("gull", "raven"))
        assert ours and theirs and board.is_open(ours) and board.is_open(theirs)
        assert not any(board.tag(h) == "land" for h in hexes.line(ours, theirs))
        off = abs((hexes.bearing(ours, theirs) - where + 180) % 360 - 180)
        assert off <= 15 and hexes.distance(ours, theirs) > sea.start // 2
        for sid in spots:
            at, facing = hexes.parse_hex(spots[sid]["at"]), spots[sid]["facing"]
            assert at and board.is_open(hexes.neighbour(at, facing))
        if chart is OPEN_SEA and where == 90:  # else the board may be too small for it
            assert spots["gull"]["facing"] in (1, 2) and spots["raven"]["facing"] in (4, 5)


@pytest.mark.parametrize(("width", "height"), [(14, 4), (4, 14), (4, 4)])
def test_a_small_board_has_the_ships_closer_together(sea: Sea, width: int, height: int) -> None:
    small = replace(sea, width=width, height=height, start=6)
    for where, chart in product(range(0, 360, 5), (OPEN_SEA, SOUTH, CHANNEL)):
        cut = waters.cut_board(small, chart, Dice(4))
        lie = Lie(where, {"raven": (where, where)})
        board, spots = waters.place(small, cut, "gull", ["raven"], lie, Dice(0))
        at = {hexes.parse_hex(spot["at"]) for spot in spots.values()}
        assert len(at) == 2 and all(h and board.is_open(h) for h in at)


def test_a_ship_is_turned_only_when_it_would_soon_sail_off_the_board(sea: Sea) -> None:
    board = waters.cut_board(sea, OPEN_SEA, Dice(0))
    for heading in range(0, 360, 60):
        lie = Lie(heading, {"raven": (90, heading)})
        _, spots = waters.place(sea, board, "gull", ["raven"], lie, Dice(0))
        for spot in spots.values():
            at = hexes.parse_hex(spot["at"])
            assert at and waters._room(board, at, spot["facing"]) == waters.ROOM
            true = heading // 60
            assert spot["facing"] == true or waters._room(board, at, true) < waters.ROOM


def test_an_unknown_bearing_is_rolled_and_a_second_foe_lies_near(sea: Sea) -> None:
    dice = Dice(5)
    board = waters.cut_board(sea, OPEN_SEA, dice)
    _, spots = waters.place(sea, board, "gull", ["raven", "crow"], Lie(), dice)
    assert [r.label for r in dice.log] == ["where the enemy lies"]
    at = [hexes.parse_hex(s["at"]) or (0, 0) for s in spots.values()]
    assert len(set(at)) == 3 and hexes.distance(at[1], at[2]) == 2


def test_the_crew_sees_land_and_reefs(sea: Sea) -> None:
    rows = ["........"] * 5 + ["R......."] + ["LLLLLLLL"]
    board = hexes.parse_hex_board(rows, waters.TAGS, ("land", "reef"))
    near, far = {"gull": {"at": "B4"}}, {"gull": {"at": "H1"}}
    assert waters.around(board, near) == (
        "Land lies to the south. Reefs break the water around the ships."
    )
    assert waters.around(board, far).endswith("Reefs break the water.")
    text = hexes.describe(board, {}, {})
    assert "Blocked by reef: A6. Blocked by land: A7, B7" in text
    assert hexes.HexBoard.from_json(board.to_json()) == board
    ring = hexes.parse_hex_board(["LLLLL", "L...L", "L...L", "LLLLL"], waters.TAGS, ("land",))
    assert waters.land_lies(ring) == "Land lies on every side."


def test_a_ship_penned_in_by_the_shore_may_turn_where_it_lies() -> None:
    rs = with_rules_pack(SAMPLE)
    ship = {"kind": "place", "scale": "area", "ship": {"type": "cog"}}
    state = {"entities": {"gull": {**ship}, "raven": {**ship}}, "clock": 0}
    assert rs.pack.sea is not None
    fight = seafight.start(rs.pack.sea, "gull", ["raven"], [], None, Dice(1), OPEN_SEA)
    rows = ["LLL......."] + ["L.L......."] + ["LLL......."] + [".........."] * 5
    fight["board"] = hexes.parse_hex_board(rows, waters.TAGS, ("land",)).to_json()
    fight["ships"] = {"gull": {"at": "H6", "facing": 0}, "raven": {"at": "B2", "facing": 0}}
    changes = seafight.Changes(state)
    sail = seafight.Sail(rs.pack, rs.pack.sea, changes, fight, Dice(1))
    assert sail.penned_in("raven") and not sail.penned_in("gull")
    seafight.enemy_turn(sail, "raven", "gull")
    assert (sail.spot("raven")["at"], sail.spot("raven")["facing"]) == ("B2", 1)
    with pytest.raises(seafight.IntentError, match="at least one hex"):
        sail.move("gull", ["port"], 0, 0)


def test_the_event_keeps_the_chart_round_the_ship() -> None:
    action = Action("ship_turn", "ann", {"target": "raven"}, waters=SOUTH)
    assert action_from_json(action_to_json(action)) == action
