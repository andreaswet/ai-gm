"""The map maker: fair fight maps from the file of a kind of place (D-245)."""

from __future__ import annotations

import json
import logging
import shutil
import tomllib
from dataclasses import replace
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.core.board import Board, BoardError, parse_board, steps
from aigm.core.mapmaker import (
    HIGH,
    STARTS,
    Ask,
    ask_schema,
    check_map,
    make_map,
    parse_kind,
    start_again,
)
from aigm.core.mapmaker import read_ask as read
from aigm.core.sight import look
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.rulesets.d20.fight import WAYS
from aigm.session.settings import SettingPackError, load_setting_pack

PLAYTESTS = Path(__file__).parents[1] / "playtests"
ROAD = PLAYTESTS / "settings" / "board-road"
PACK = load_setting_pack(ROAD)
(ORCHARD,) = PACK.place_kinds
ORCHARD_TEXT = (ROAD / "orchard.toml").read_text()
RS = registry.load("d20", PLAYTESTS / "rules" / "sample")
SLOW = replace(WAYS, cost={"rough": 2, "water": 2})


def _made(ask: Ask, seed: int, sides: tuple[int, int] = (3, 4)) -> Board | None:
    return make_map(ORCHARD, ask, sides, WAYS, Dice(seed))


@pytest.mark.parametrize("start", STARTS)
@pytest.mark.parametrize("high", HIGH)
def test_every_map_passes_every_check(start: str, high: str) -> None:
    ask = Ask(start, high)
    for seed in range(12):
        ways, sides = (WAYS, SLOW)[seed % 2], ((1, 1), (3, 4), (5, 8))[seed % 3]
        board = make_map(ORCHARD, ask, sides, ways, Dice(seed))
        assert board is not None
        assert check_map(board, ask, sides, ways) == []
        assert Board.from_json(json.loads(json.dumps(board.to_json()))) == board


def test_the_same_seed_makes_the_same_map_from_one_roll() -> None:
    a, b = Dice(7), Dice(7)
    first = make_map(ORCHARD, Ask(), (3, 4), WAYS, a)
    assert first == make_map(ORCHARD, Ask(), (3, 4), WAYS, b) != _made(Ask(), 8)
    assert [roll.label for roll in a.log] == ["orchard map"] and a.log == b.log


def test_what_the_gm_asked_for_is_on_the_map() -> None:
    for seed in range(8):
        board = _made(Ask("foes_hold", "foes", ("shed", "press")), seed)
        assert board is not None and board.top_floor == 1 and "boards" in board.edges.values()
        assert 10 in {thing.hp for thing in board.objects.values()}  # the press
        party, foes = board.starts(foes=False), board.starts(foes=True)
        assert min(map(board.level, foes)) >= min(map(board.level, party))
        assert {board.tag(sq) for sq in party + foes} <= {"grass", "dirt"}  # the names are kept


def test_a_house_stands_level_with_its_upper_floor_above() -> None:
    board = _made(Ask("meeting", "party", ("shed",)), 3)
    assert board is not None
    rooms = [(x, y) for y in range(board.height) for x in range(board.width)]
    rooms = [sq for sq in rooms if board.tag(sq) == "floorboards"]
    for x, y in rooms:
        if board.char((x, y, 1)) is not None:
            assert board.level((x, y, 1)) == board.level((x, y)) + 4
    assert [link.name for link in board.links] == ["ladder"] * len(board.links) != []


def test_a_field_that_is_not_on_the_list_is_refused(caplog: pytest.LogCaptureFixture) -> None:
    data = {"start": "sneak", "high_ground": "me", "features": ["castle", "shed", "shed", "press"]}
    with caplog.at_level(logging.WARNING):
        assert read(ORCHARD, data) == Ask("meeting", "nobody", ("shed", "press"))
    assert [r.args[2] for r in caplog.records] == ["sneak", "me", "castle", "shed"]  # type: ignore[index]
    assert read(ORCHARD, {"start": ["x"], "high_ground": {}, "features": [["shed"]]}) == Ask()


def test_flat_ground_gives_nobody_the_high_ground() -> None:
    data = tomllib.loads(ORCHARD_TEXT)
    flat = parse_kind("flat", {**data, "layouts": data["layouts"][1:]})
    assert read(flat, {"high_ground": "foes"}) == Ask()
    assert read(ORCHARD, {"high_ground": "foes"}) == Ask(high="foes")


def test_no_map_when_nothing_fits() -> None:
    data = tomllib.loads(ORCHARD_TEXT)
    bare = {"grid": "\n".join(["g" * 16] * 12)}
    kind = parse_kind("bare", {**data, "layouts": [bare], "scatter": {}, "pieces": {}})
    dice = Dice(1)
    assert make_map(kind, Ask(), (3, 3), WAYS, dice) is None and len(dice.log) == 1


def test_an_ambush_is_hidden_from_everyone_on_the_other_side() -> None:
    for start in ("party_ambush", "foes_hold"):
        for seed in range(6):
            board = _made(Ask(start), seed)
            assert board is not None
            foes_hide = start.startswith("foes")
            hiding, others = board.starts(foes_hide), board.starts(not foes_hide)
            seen = [
                sq
                for sq in hiding
                if any(look(board, o, sq, WAYS).state == "clear" for o in others)
            ]
            assert 2 * len(seen) <= len(hiding)


def test_another_fight_on_the_same_map_starts_as_the_gm_says() -> None:
    first = _made(Ask("meeting", "party"), 4)
    assert first is not None
    again = start_again(first, "foes_ambush", "foes", (2, 5), WAYS, Dice(9))
    assert replace(again, first=first.first) == first and again.first != first.first
    assert check_map(again, Ask("foes_ambush", "foes"), (2, 5), WAYS) == []
    odd = start_again(first, ["x"], None, (3, 4), WAYS, Dice(9))  # off the lists: they meet
    distances = [steps(a, b) for a in odd.starts(foes=False) for b in odd.starts(foes=True)]
    assert 8 <= min(distances) <= 14


def test_a_check_names_what_is_wrong() -> None:
    def wrong(grid: str, ask: Ask = Ask(), **more: object) -> list[str]:  # noqa: B008
        board = parse_board("b", "B", grid, environment="yard", **more)  # type: ignore[arg-type]
        return check_map(board, ask, (1, 1), WAYS)

    row = "P........F"
    assert wrong(row) == ["the map is too bare or too cramped"]
    assert "the sides are too near or too far apart" in wrong("P..F.....#")
    assert "the high ground is not where it was asked for" in wrong(f"{row}#", Ask(high="party"))
    assert wrong("P...#....F") == ["part of the map can't be reached"]
    assert wrong(f"{row}#") == [
        "nothing for the party to hide behind",
        "nothing for the foes to hide behind",
    ]


@pytest.mark.parametrize(
    ("old", "new", "why"),
    [
        ('name = "An old orchard"', "", "name must be text"),
        ("[scatter]", "[scatters]", "unknown fields scatters"),
        ('takes = ["wood_pile", "press"] }', 'takes = ["wood_pile", "barn"] }', "is no piece"),
        ('at = "B1:F4"', 'at = "B1:D4"', "shed is too large"),
        ('at = "K1:P4"', 'at = "F1:P4"', "on top of each other"),
        ("dirt = { low_stone = 2 }", "sand = { low_stone = 2 }", "scatter 'sand'"),
        (
            "[pieces.wood_pile]",
            "[pieces.wood_pile]\nfeature = true\n[pieces.x]",
            "must be a table with a grid",
        ),
        ('fits = ["orchard_farm", "village"]', 'fits = ["mars"]', "no place or land mars"),
    ],
)
def test_a_wrong_file_is_refused(tmp_path: Path, old: str, new: str, why: str) -> None:
    folder = shutil.copytree(ROAD, tmp_path / "board-road")
    assert old in ORCHARD_TEXT
    text = ORCHARD_TEXT.replace(old, new, 1)
    (folder / "orchard.toml").write_text(text)
    with pytest.raises(SettingPackError) as caught:
        load_setting_pack(folder)
    assert why in "; ".join(caught.value.problems)


def test_a_feature_no_slot_takes_is_refused() -> None:
    data = tomllib.loads(ORCHARD_TEXT)
    data["pieces"]["well"] = {"grid": "?", "feature": True}
    with pytest.raises(BoardError, match="no slot takes well"):
        parse_kind("orchard", data)


# -- In a turn ------------------------------------------------------------------------------


def _attack(
    place: str, board: dict | None = None, surprise: tuple[str, ...] = ()
) -> tuple[dict | None, dict]:
    """The board of a fight the GM starts at ``place``, and the fields it was offered."""
    state = GameState(scene=Scene(place, ["pc", "orc"]))
    for entity in PACK.places:
        state.add(entity)
    state.add(Entity("pc", "character", RS.new_character({"name": "Wren"})))
    orc = {"name": "Orc", "hp": 6, "max_hp": 6, "attack": 20, "damage": 2}
    state.add(Entity("orc", "character", orc))
    state.add(Entity("away", "character", RS.new_character({"name": "Ash"})))
    state.add(Entity("lost", "character", {**RS.new_character({"name": "Fen"}), "dead": True}))
    state.scene.present.append("lost")
    state.party = ["pc", "away", "lost"]
    intent = {"kind": "freeform", "foes": [{"id": "orc"}], "surprise": list(surprise)}
    gm = FakeProvider([Completion(json.dumps({**intent, "board": board}), Usage(0, 0, 0.0))])
    narrator = FakeProvider([Completion("Steel rings.", Usage(0, 0, 0.0))] * 3)
    keeper = FakeProvider([Completion('{"deltas":[]}', Usage(0, 0, 0.0))])
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(
            RS, Providers(gm, narrator, keeper), memory, TurnPrompts.load(), "pc"
        )
        pipeline.boards, pipeline.place_kinds = PACK.boards, PACK.place_kinds
        fight = pipeline.run("The orc charges!", state, 1).state.fight
    schema = gm.calls[0].json_schema
    assert fight is not None and schema is not None
    return fight.get("board"), schema["properties"].get("board", {}).get("properties", {})


def test_a_fight_here_is_fought_on_a_made_map() -> None:
    said = {"environment": "orchard", "start": "party_hold", "high_ground": "party", "reason": "x"}
    board, offered = _attack("orchard_farm", said)
    assert board is not None and board["environment"] == "orchard" and board["at"].keys() >= {"pc"}
    assert offered["environment"] == {"enum": ["hall", "orchard", "woods", "other"]}
    assert offered["features"]["items"] == {"enum": ["press", "shed"]}
    assert offered.keys() - {"environment", "reason"} == ask_schema([ORCHARD]).keys()


def test_only_those_who_fight_get_a_start_square() -> None:
    board, _ = _attack("orchard_farm", {"environment": "orchard", "reason": "x"})
    assert board is not None and [len(side) for side in board["starts"].values()] == [1, 1]


def test_a_kind_that_does_not_fit_the_place_is_neither_offered_nor_made() -> None:
    board, offered = _attack("beech_hollow", {"environment": "orchard", "reason": "trees"})
    assert board is not None and board["environment"] in ("woods", "hall")
    assert offered.keys() == {"environment", "reason"}
    assert offered["environment"] == {"enum": ["hall", "woods"]}


def test_the_places_own_board_wins() -> None:
    board, offered = _attack("forest_road", {"environment": "orchard", "reason": "trees"})
    assert board is not None and board["id"] == "rutted_road" and not offered


def test_the_gm_may_say_no_made_map_fits() -> None:
    board, _ = _attack("orchard_farm", {"environment": "other", "reason": "in the cellar"})
    assert board is not None and board["environment"] in ("woods", "hall")


def test_without_the_gms_word_code_picks_a_kind_that_fits() -> None:
    board, _ = _attack("orchard_farm")
    assert board is not None and board["environment"] == "orchard"


def test_a_surprise_makes_it_that_sides_ambush() -> None:
    said = {"environment": "orchard", "start": "meeting", "reason": "x"}
    board, _ = _attack("orchard_farm", said, surprise=("orc",))
    assert board is not None
    party, foes = board["at"]["pc"], board["at"]["orc"]
    assert max(abs(party[0] - foes[0]), abs(party[1] - foes[1])) <= 7
