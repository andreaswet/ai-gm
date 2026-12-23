"""Fight maps with heights, floors, edges and objects: format, paths and sight (D-236)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from aigm.core.board import (
    Board,
    BoardError,
    Thing,
    Ways,
    apart,
    can_stand,
    describe,
    parse_board,
    parse_square,
    path,
    reach,
    square_name,
)
from aigm.core.sight import look
from aigm.session.settings import SettingPackError, load_setting_pack

ROAD = Path(__file__).parents[1] / "playtests" / "settings" / "board-road"

WAYS = Ways(
    walls=frozenset({"wall"}),
    solid=frozenset({"wall", "half_wall"}),
    tall={"wall": 4, "half_wall": 1, "tree": 4},
    thin=frozenset({"tree"}),
    cost={"mud": 2, "half_wall": 2, "ladder": 2},
)


def board(grid: str = "P....F", **more: object) -> Board:
    return parse_board("b", "B", grid, more.pop("tags", None), environment="hall", **more)  # type: ignore[arg-type]


def ship() -> Board:
    """A hold with a deck above it, reached by a ladder; the deck stops short on the right."""
    return board(
        """
        P....F
        ......
        """,
        floors=[{"grid": "....__\n....__", "heights": "444400\n444400"}],
        links={"ladder": [["B2", "B2/1"]]},
        objects=[{"at": "D1/1", "name": "sea_chest", "hp": 8}, {"at": "C1", "name": "mast"}],
        edges={"rail": ["D1/1e", "D2/1e"], "bulkhead": ["C2w", "F1e", "A1n"]},
        counts_as={"sea_chest": "half_wall", "bulkhead": "wall"},
        tags={"m": "mud"},
    )


def sees(b: Board, start: str, end: str, others: tuple[str, ...] = ()) -> str:
    a, z = parse_square(start), parse_square(end)
    assert a is not None and z is not None
    return look(b, a, z, WAYS, [sq for o in others if (sq := parse_square(o))]).state


def test_a_saved_map_loads_back_identical() -> None:
    first = ship()
    saved = json.loads(json.dumps(first.to_json()))
    again = Board.from_json(saved)
    assert again == first and again.to_json() == saved
    assert again.objects[(3, 0, 1)] == Thing("sea_chest", 8)
    assert set(saved["edges"]["bulkhead"]) == {"C2w", "F1e", "A1n"}


def test_a_flat_board_saves_as_it_always_did() -> None:
    assert board().to_json() == {
        "id": "b",
        "name": "B",
        "rows": ["P....F"],
        "tags": {},
        "environment": "hall",
    }


def test_square_names_past_z_and_on_other_floors() -> None:
    names = {(25, 0): "Z1", (26, 0): "AA1", (39, 39): "AN40", (3, 7, 1): "D8/1"}
    for square, name in names.items():
        assert square_name(square) == name and parse_square(name.lower()) == square
    assert parse_square("D8/0") == (3, 7) and parse_square("D8/x") is None
    wide = board("P" + "." * 38 + "F")
    assert wide.width == 40 and "columns A-AN" in describe(wide, {}, {}, 2)


@pytest.mark.parametrize(
    ("more", "error"),
    [
        ({"heights": "000"}, "the size of the floor"),
        ({"heights": "0000!0"}, "digits, or a to z"),
        ({"floors": [{"grid": "...."}]}, "size of the ground floor"),
        ({"floors": [{"grid": "......"}]}, "heights must be a grid"),
        ({"floors": [{"grid": "......", "heights": "000000"}]}, "not above the last"),
        ({"floors": [{"grid": "......", "heights": "444444"}], "tags": {"_": "mud"}}, "new char"),
        ({"floors": [{"grid": "......", "heights": "444444"}] * 10}, "more than 9 floors"),
        ({"edges": {"wall": ["H1n"]}}, "on the map"),
        ({"edges": {"wall": ["B1x"]}}, "on the map"),
        ({"edges": {"wall": ["B1e"], "door": ["C1w"]}}, "two edges"),
        ({"edges": {"wall": [""]}}, "on the map"),
        ({"links": {"stairs": [["A1", "Z9"]]}}, "not an open square"),
        ({"links": {"stairs": [["A1"]]}}, "pairs of two"),
        ({"objects": [{"at": "B1", "name": "Crate"}]}, "lowercase name"),
        ({"objects": [{"at": "B1", "name": "crate", "hp": -1}]}, "whole number"),
        ({"objects": [{"at": "B1", "name": "crate", "look": "red"}]}, "only at, name and hp"),
        ({"objects": [{"at": "B1", "name": "a"}, {"at": "B1", "name": "b"}]}, "two objects"),
        ({"objects": {"crate": "B1"}}, "must be a list"),
        ({"counts_as": ["crate"]}, "must be a table"),
    ],
)
def test_refuses_bad_maps(more: dict[str, object], error: str) -> None:
    with pytest.raises(BoardError, match=error):
        board(**more)


def test_a_ledge_needs_a_way_up() -> None:
    steep = board("P....F\n......", heights="000222\n000122")
    # Up the slope at D2, one level at a time, not straight up the ledge.
    walk = path(steep, (2, 0), {(4, 0)}, ways=WAYS)
    assert walk == [(3, 1), (4, 0)]
    assert (3, 0) not in reach(steep, (2, 0), 1, ways=WAYS)
    climbers = Ways(climb=(1, 3))
    assert reach(steep, (2, 0), 3, ways=climbers)[(3, 0)] == 2  # the slope is still quicker
    assert reach(board("PF", heights="02"), (0, 0), 3, ways=climbers)[(1, 0)] == 3


def test_a_diagonal_past_high_corners_is_barred_both_ways() -> None:
    bumps = parse_board("bumps", "Bumps", "P.\n.F", environment="hill", heights="23\n31")
    assert (1, 1) not in reach(bumps, (0, 0), 1) and (0, 0) not in reach(bumps, (1, 1), 1)


def test_a_link_onto_hard_ground_costs_what_the_ground_does() -> None:
    steps = board(objects=[{"at": "F1", "name": "mud"}], links={"stairs": [["A1", "F1"]]})
    assert reach(steps, (0, 0), 2, ways=WAYS)[(5, 0)] == 2
    assert (5, 0) not in reach(steps, (0, 0), 1, ways=WAYS)


def test_paths_between_floors_use_the_ladder() -> None:
    hold = ship()
    walk = path(hold, (0, 0), {(0, 0, 1)}, ways=WAYS)
    assert walk is not None and (1, 1) in walk and (1, 1, 1) in walk
    assert reach(hold, (1, 1), 2, ways=WAYS)[(1, 1, 1)] == 2  # the ladder takes two steps
    assert not hold.is_open((4, 0, 1))  # the deck has a gap there
    assert (3, 0, 1) not in reach(hold, (1, 1, 1), 9, ways=WAYS)  # the sea chest fills it


def test_edges_stop_or_slow_a_walk() -> None:
    walled = board("P....F\n......", edges={"wall": ["C1w"], "half_wall": ["C2w"]})
    walk = path(walled, (1, 0), {(2, 0)}, ways=WAYS)
    assert walk is not None and len(walk) == 2  # round the wall's end, over the half wall
    assert reach(walled, (1, 1), 1, ways=WAYS).keys().isdisjoint({(2, 1), (2, 0)})
    assert reach(walled, (1, 1), 2, ways=WAYS)[(2, 1)] == 2
    assert reach(walled, (1, 0), 1)[(2, 0)] == 1  # names mean nothing without a ruleset
    room = board("P....F\n......", edges={"wall": ["B1e", "B1s"]})
    assert (2, 1) not in reach(room, (1, 0), 1, ways=WAYS)  # not through the corner either


def test_hard_ground_costs_and_a_walk_goes_round_it() -> None:
    muddy = board("P.m.F\n.....", tags={"m": "mud"})
    assert reach(muddy, (1, 0), 1, ways=WAYS).get((2, 0)) is None
    assert reach(muddy, (1, 0), 2, ways=WAYS)[(2, 0)] == 2
    assert path(muddy, (1, 0), {(3, 0)}, ways=WAYS) == [(2, 1), (3, 0)]


def test_objects_count_as_what_the_board_says() -> None:
    yard = board(objects=[{"at": "C1", "name": "crate"}], counts_as={"crate": "half_wall"})
    assert not can_stand(yard, (2, 0), WAYS) and can_stand(yard, (2, 0))
    assert path(yard, (0, 0), {(5, 0)}, ways=WAYS) is None


@pytest.mark.parametrize(
    ("more", "expected"),
    [
        ({}, "clear"),
        ({"edges": {"wall": ["C1w"]}}, "blocked"),
        ({"edges": {"half_wall": ["C1w"]}}, "partly"),
        ({"edges": {"rail": ["C1w"]}}, "clear"),
        ({"objects": [{"at": "C1", "name": "wall"}]}, "blocked"),
        ({"objects": [{"at": "C1", "name": "half_wall"}]}, "partly"),
        ({"objects": [{"at": "C1", "name": "tree"}]}, "partly"),
        ({"objects": [{"at": "C1", "name": "lamp"}]}, "clear"),
        ({"heights": "001000"}, "partly"),
        ({"heights": "002000"}, "blocked"),
        ({"heights": "555555"}, "clear"),
    ],
)
def test_sight_past_edges_objects_and_higher_ground(more: dict, expected: str) -> None:
    assert sees(board(**more), "A1", "F1") == expected == sees(board(**more), "F1", "A1")


def test_what_the_target_stands_in_hides_part_of_it() -> None:
    copse = board(objects=[{"at": "F1", "name": "tree"}])
    assert sees(copse, "A1", "F1") == sees(copse, "E1", "F1") == "partly"
    assert sees(copse, "F1", "A1") == "clear"  # looking out of it


def test_someone_in_the_way_hides_part_of_the_target() -> None:
    assert sees(board(), "A1", "F1", ("C1",)) == "partly"
    assert sees(board(), "A1", "F1", ("A1", "F1")) == "clear"
    below = board(heights="600000")
    assert sees(below, "A1", "F1", ("B1",)) == "clear"  # over their head


def test_from_high_up_a_shot_clears_what_is_near_the_shooter() -> None:
    high = {"heights": "600000"}
    near = board(**high, objects=[{"at": "B1", "name": "half_wall"}])
    far = board(**high, objects=[{"at": "E1", "name": "half_wall"}])
    assert sees(near, "A1", "F1") == "clear" and sees(far, "A1", "F1") == "partly"


def test_a_floor_blocks_sight_but_its_edge_can_be_leaned_over() -> None:
    hold = ship()
    assert sees(hold, "A1", "A1/1") == "blocked"  # straight up through the deck
    assert sees(hold, "A1/1", "C2") == "blocked"
    assert sees(hold, "D2/1", "E2") == "clear" == sees(hold, "E2", "D2/1")
    assert sees(hold, "A2/1", "C2/1") == "clear"


def test_sight_through_a_corner_takes_the_clearer_side() -> None:
    grid = "P....F\n......"
    assert sees(board(grid, edges={"wall": ["B1e"]}), "B1", "C2") == "clear"
    assert sees(board(grid, edges={"wall": ["B1e", "B1s"]}), "B1", "C2") == "blocked"
    assert sees(board(grid, edges={"wall": ["B1e", "B2e"]}), "B1", "C2") == "blocked"


def test_height_counts_in_the_distance() -> None:
    cliff = board(heights="009000")
    assert apart(cliff, (0, 0), (1, 0)) == 1 and apart(cliff, (1, 0), (2, 0)) == 5
    assert apart(ship(), (0, 0), (0, 0, 1)) == 2


def test_the_ai_reads_floors_edges_and_objects() -> None:
    text = describe(ship(), {"pc": (0, 0, 1)}, {"pc": "Wren"}, 2)
    for part in ("1...__", "bulkhead", "ladder B2 to B2/1", "sea_chest D1/1", "Wren at A1/1"):
        assert part in text


def test_a_pack_holds_such_a_map_and_says_what_is_wrong(tmp_path: Path) -> None:
    folder = shutil.copytree(ROAD, tmp_path / "settings" / "board-road")
    manifest = folder / "setting.toml"
    text = manifest.read_text()
    row = """
[[boards]]
id = "jetty"
name = "A jetty"
environment = "shore"
grid = "P..F"
heights = "0011"
objects = [{ at = "B1", name = "barrel", hp = 6 }]
counts_as = { barrel = "half_wall" }
edges = { rail = ["C1n"] }
"""
    manifest.write_text(text + row)
    jetty = next(b for b in load_setting_pack(folder).boards if b.id == "jetty")
    assert jetty.objects == {(1, 0): Thing("barrel", 6)} and jetty.level((3, 0)) == 1
    manifest.write_text(text + row.replace('"C1n"', '"Z9n"'))
    with pytest.raises(SettingPackError, match="on the map"):
        load_setting_pack(folder)
