"""Hex geometry in core (D-123, issue #483)."""

from __future__ import annotations

import pytest

from aigm.core.board import BoardError
from aigm.rulesets.d20_dr.hexes import (
    HexBoard,
    bearing,
    distance,
    from_cube,
    hex_name,
    line,
    neighbour,
    neighbours,
    parse_hex,
    parse_hex_board,
    to_cube,
    turn,
)


def test_cube_round_trip():
    for h in [(0, 0), (1, 0), (3, 7), (4, 2), (25, 25)]:
        assert from_cube(to_cube(h)) == h
        assert sum(to_cube(h)) == 0


def test_neighbours_of_even_and_odd_columns():
    # Even column: north-east is the row above in the next column.
    assert neighbours((2, 2)) == [(2, 1), (3, 1), (3, 2), (2, 3), (1, 2), (1, 1)]
    # Odd column sits half a hex lower.
    assert neighbours((3, 2)) == [(3, 1), (4, 2), (4, 3), (3, 3), (2, 3), (2, 2)]
    for h in [(2, 2), (3, 2)]:
        assert all(distance(h, n) == 1 for n in neighbours(h))


def test_distance():
    assert distance((0, 0), (0, 0)) == 0
    assert distance((0, 0), (0, 5)) == 5
    assert distance((0, 0), (4, 0)) == 4
    assert distance((0, 0), (4, 2)) == 4
    assert distance((0, 0), (4, 3)) == 5
    assert distance((1, 1), (7, 4)) == distance((7, 4), (1, 1))


def test_turning_wraps():
    assert turn(0, -1) == 5
    assert turn(5, 1) == 0
    assert turn(2, 2) == 4
    assert neighbour((2, 2), 6) == neighbour((2, 2), 0)


def test_line_steps_one_hex_at_a_time():
    for a, b in [((0, 0), (5, 3)), ((4, 4), (0, 0)), ((2, 0), (2, 6)), ((1, 5), (6, 0))]:
        hexes = line(a, b)
        assert hexes[0] == a and hexes[-1] == b
        assert len(hexes) == distance(a, b) + 1
        assert all(distance(x, y) == 1 for x, y in zip(hexes, hexes[1:], strict=False))
    assert line((3, 3), (3, 3)) == [(3, 3)]


def test_bearing_matches_the_facings():
    centre = (4, 4)
    for facing in range(6):
        assert round(bearing(centre, neighbour(centre, facing))) == (facing * 60) % 360
    assert bearing(centre, centre) == 0.0


def test_names_are_like_squares():
    assert hex_name((3, 7)) == "D8"
    assert parse_hex("d8") == (3, 7)
    assert parse_hex("nope") is None


def test_hex_board_parsing_and_tags():
    board = parse_hex_board(
        """
        ....
        .#r.
        ....
        """,
        {"r": "reef"},
    )
    assert (board.width, board.height) == (4, 3)
    assert board.is_open((0, 0)) and not board.is_open((1, 1)) and not board.is_open((9, 9))
    assert board.tag((2, 1)) == "reef" and board.tag((0, 0)) is None
    assert HexBoard.from_json(board.to_json()) == board


@pytest.mark.parametrize(
    ("grid", "tags"),
    [("", {}), ("..\n...", {}), ("..x", {}), ("..", {".": "sea"}), ("." * 27, {})],
)
def test_bad_hex_boards_are_refused(grid, tags):
    with pytest.raises(BoardError):
        parse_hex_board(grid, tags)


def test_a_hex_board_as_text_for_the_ai():
    from aigm.rulesets.d20_dr.hexes import describe, parse_hex_board

    board = parse_hex_board(["....", ".#..", "...."])
    text = describe(board, {"gull": ((0, 1), 2)}, {"gull": "The Gull"})
    assert text.startswith("Hex board: 4 by 3 flat-topped hexes, columns A-D")
    assert "Blocked: B2." in text and "The Gull at A2 facing south-east." in text
