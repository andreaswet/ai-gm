"""Square-grid fight boards: parsing, pack loading and geometry (D-040, D-120)."""

import shutil
from pathlib import Path

import pytest

from aigm.core.board import (
    Board,
    BoardError,
    board_for_place,
    generic_board,
    parse_board,
    parse_square,
    path,
    reach,
    square_name,
    steps,
)
from aigm.core.sight import crossings
from aigm.dice import Dice
from aigm.session.settings import SettingPackError, load_setting_pack

FOREST = Path(__file__).parents[1] / "playtests" / "settings" / "board-road"

ROOM = """
#######
#P...F#
#..#..#
#P.#.F#
#######
"""


def room(**kw: object) -> Board:
    return parse_board("room", "A room", kw.pop("grid", ROOM), environment="hall", **kw)  # type: ignore[arg-type]


def test_parses_a_board() -> None:
    board = room(tags={"r": "rough"}, grid=ROOM.replace("#..#", "#.r#"))
    assert (board.width, board.height) == (7, 5)
    assert board.starts(foes=False) == [(1, 1), (1, 3)]
    assert board.starts(foes=True) == [(5, 1), (5, 3)]
    assert not board.is_open((0, 0)) and board.is_open((1, 1)) and not board.is_open((9, 9))
    assert board.tag((2, 2)) == "rough" and board.tag((1, 1)) is None
    assert Board.from_json(board.to_json()) == board


@pytest.mark.parametrize(
    ("kw", "error"),
    [
        ({"grid": "#P.F\n#P."}, "same length"),
        ({"grid": "#P.Fx"}, "unknown characters: 'x'"),
        ({"grid": "#P.."}, "one P and one F"),
        ({"grid": ""}, "empty grid"),
        ({"grid": "P" + "." * 39 + "F"}, "larger than"),
        ({"tags": {"#": "rough"}}, "one new character"),
        ({"tags": {"r": "Rough"}}, "lowercase name"),
    ],
)
def test_refuses_bad_boards(kw: dict[str, object], error: str) -> None:
    with pytest.raises(BoardError, match=error):
        room(**kw)


def test_needs_a_place_or_an_environment() -> None:
    with pytest.raises(BoardError, match="place or an environment"):
        parse_board("x", "X", "PF")
    with pytest.raises(BoardError, match="place or an environment"):
        parse_board("x", "X", "PF", place="inn", environment="hall")


def test_square_names() -> None:
    assert square_name((3, 7)) == "D8"
    assert parse_square("D8") == (3, 7) == parse_square(" d8 ")
    assert parse_square("D0") is None and parse_square("8D") is None


def test_steps_count_a_diagonal_as_one() -> None:
    assert steps((0, 0), (3, 1)) == 3
    assert steps((2, 2), (2, 2)) == 0


def test_path_goes_around_walls_and_taken_squares() -> None:
    board = room()
    walk = path(board, (2, 3), {(4, 3)})
    assert walk is not None and walk[-1] == (4, 3) and (3, 3) not in walk
    assert len(walk) == 4  # up round the end of the wall and down again
    assert path(board, (2, 3), {(2, 3)}) == []
    assert path(board, (2, 3), {(4, 3)}, taken={(3, 1), (2, 1), (4, 1)}) is None


def test_no_squeezing_between_two_walls() -> None:
    assert path(parse_board("c", "C", "P#\n.F", environment="hall"), (0, 0), {(1, 1)}) == [(1, 1)]
    assert path(parse_board("c", "C", "P#\n#F", environment="hall"), (0, 0), {(1, 1)}) is None


def test_reach_counts_steps_up_to_the_limit() -> None:
    found = reach(room(), (1, 1), 2)
    assert found[(1, 1)] == 0 and found[(3, 1)] == 2 and (4, 1) not in found
    assert (3, 2) not in found  # a wall


def line(a: tuple[int, int], b: tuple[int, int]) -> list[tuple[int, int]]:
    return [(c.x, c.y) for c in crossings(a, b)][1:-1]


def test_line_lists_the_squares_between() -> None:
    assert line((0, 0), (4, 0)) == [(1, 0), (2, 0), (3, 0)]
    assert line((0, 0), (1, 1)) == []
    assert line((0, 0), (2, 2)) == [(1, 1)]
    assert line((0, 0), (2, 1)) == [(1, 0), (1, 1)]
    crossing = line((1, 3), (5, 1))
    assert (3, 2) in crossing  # the wall between the two starts is on the line


def test_picks_the_board_for_a_place_or_an_environment() -> None:
    setting = load_setting_pack(FOREST)
    road = board_for_place(setting.boards, ["beech_hollow", "forest_road", "greenwood"])
    assert road is not None and road.id == "rutted_road"
    assert board_for_place(setting.boards, ["greenwood"]) is None
    woods = generic_board(setting.boards, "woods", Dice(1))
    assert woods is not None and woods.id == "beech_glade"
    anything = generic_board(setting.boards, "swamp", Dice(1))
    assert anything is not None and anything.place is None
    assert generic_board([], "woods", Dice(1)) is None


@pytest.fixture
def forest(tmp_path: Path) -> Path:
    return shutil.copytree(FOREST, tmp_path / "settings" / "board-road")


@pytest.mark.parametrize(
    ("old", "new", "error"),
    [
        ('place = "forest_road"', 'place = "nowhere"', "place must name a place"),
        ('id = "beech_glade"', 'id = "rutted_road"', "two boards share this id"),
        ('name = "A glade among beeches"', "", "beech_glade name must be non-empty text"),
        ('environment = "hall"', 'environment = "hall"\nsize = 3', "unknown fields size"),
        ('environment = "hall"', 'environment = "hall"\npicture = "inn.png"', "inn.png"),
        ("#ccc....^#", "#ccc....^", "same length"),
    ],
)
def test_pack_refuses_bad_boards(forest: Path, old: str, new: str, error: str) -> None:
    manifest = forest / "setting.toml"
    text = manifest.read_text()
    assert old in text
    manifest.write_text(text.replace(old, new, 1))
    with pytest.raises(SettingPackError) as caught:
        load_setting_pack(forest)
    assert error in str(caught.value.args)


def test_pack_board_picture(forest: Path) -> None:
    (forest / "inn.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 16)
    manifest = forest / "setting.toml"
    manifest.write_text(
        manifest.read_text().replace(
            'environment = "hall"', 'environment = "hall"\npicture = "inn.png"'
        )
    )
    inn = next(b for b in load_setting_pack(forest).boards if b.id == "roadside_inn")
    assert inn.picture == "inn.png"


def test_line_misses_no_square_it_crosses() -> None:
    crossed = line((0, 0), (16, 17))
    assert (0, 1) in crossed and (16, 16) in crossed  # near the ends, through the interiors
    assert all(steps(p, q) == 1 for p, q in zip([(0, 0), *crossed], crossed, strict=False))
