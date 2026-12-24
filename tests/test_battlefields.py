"""Places keep the map they were fought on: open doors, bodies and all (D-249, issue #903)."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import Entity, GameState, Scene
from aigm.core.board import (
    FALLEN,
    OPENED,
    Board,
    BoardError,
    Change,
    describe,
    open_doors,
    parse_board,
    parse_square,
    reach,
)
from aigm.core.hexes import parse_hex_board
from aigm.core.mapmaker import Ask, make_map
from aigm.core.sight import look
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts, TurnResult, replay
from aigm.pipeline.battlefields import FIGHT_MAPS, kept_maps, map_deltas
from aigm.pipeline.curses import RISEN_FROM
from aigm.rulesets.d20.fight import WAYS
from aigm.session.settings import load_setting_pack
from aigm.web.board import board_legend, board_list

PLAYTESTS = Path(__file__).parents[1] / "playtests"
PACK = load_setting_pack(PLAYTESTS / "settings" / "board-road")
RULES = {
    "d20": registry.load("d20", PLAYTESTS / "rules" / "sample"),
    "d20_dr": registry.load("d20_dr", PLAYTESTS / "rules" / "d20_dr-sample"),
}
HOUSE = """
P.......#
.......F#
........#
"""
LINES = {"wall": ["D1e", "D3e"], "oak_door": ["D2e"]}
USAGE = Usage(0, 0, 0.0)


def _house(**more: object) -> Board:
    return parse_board(
        "house", "A house", HOUSE, environment="orchard", edges=LINES,
        counts_as={"oak_door": "door"}, **more,
    )  # type: ignore[arg-type]  # fmt: skip


def _state(rules: str, place: str = "orchard_farm") -> GameState:
    """The hero and an orc on its last legs, with a door between them."""
    rs = RULES[rules]
    state = GameState(scene=Scene(place, ["pc", "orc"]))
    for entity in PACK.places:
        state.add(entity)
    hero = {**rs.new_character({"name": "Wren"}), "hp": 30, "max_hp": 30}
    state.add(Entity("pc", "character", hero))
    state.add(Entity("orc", "character", {"name": "Orc", "hp": 1, "max_hp": 6}))
    state.party = ["pc"]
    board = {**_house().to_json(), "at": {"pc": [3, 1], "orc": [5, 1]}}
    if rules == "d20":
        state.fight = {
            "round": 1, "pcs": ["pc"], "fighters": ["pc", "orc"], "joining": [],
            "cards": {"pc": 1, "orc": 2}, "board": {**board, "size": 2},
        }  # fmt: skip
    else:
        size = {"size": 4, "unit": "feet"}
        state.fight = {"first": "pcs", "round": 1, "foes": ["orc"], "board": {**board, **size}}
    return state


def _play(
    rules: str,
    state: GameState,
    intent: dict,
    seed: int,
    kinds: tuple = PACK.place_kinds,
    boards: tuple = PACK.boards,
) -> tuple[TurnResult, FakeProvider]:
    gm = FakeProvider([Completion(json.dumps(intent), USAGE)])
    providers = Providers(
        gm,
        FakeProvider([Completion("Steel rings.", USAGE)] * 3),
        FakeProvider([Completion('{"deltas":[]}', USAGE)]),
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(RULES[rules], providers, memory, TurnPrompts.load(), "pc")
        pipeline.boards, pipeline.place_kinds = boards, kinds
        result = pipeline.run("Go!", state, seed)
    assert isinstance(result, TurnResult)
    return result, gm


def _won(rules: str, state: GameState) -> TurnResult:
    """The turn that kills the orc through the door."""
    attack = {"kind": "attack", "params": {"target": "orc"}, "foes": [{"id": "orc"}]}
    for seed in range(60):
        result, _ = _play(rules, state, attack, seed)
        if result.state.entities["orc"].attrs.get("dead") is True and not result.state.fight:
            return result
    raise AssertionError("the orc never fell")


@pytest.mark.parametrize("rules", RULES)
def test_a_place_is_as_the_party_left_it(rules: str) -> None:
    before = _state(rules)
    result = _won(rules, before)
    after = result.state
    (kept,) = after.entities["orchard_farm"].attrs[FIGHT_MAPS].values()
    assert "at" not in kept and "size" not in kept  # nobody living is on it
    changes = {(c["what"], c["at"], c.get("who")) for c in kept["changes"]}
    assert changes == {(OPENED, "E2w", None), (FALLEN, "F2", "orc")}

    # Quit and resume: the saved event brings the map back.
    with MemoryStore(":memory:") as memory:
        again = replay(
            result.event, before, ruleset=RULES[rules], memory=memory,
            prompts=TurnPrompts.load(), player_id="pc",
        )  # fmt: skip
    assert again.state.entities["orchard_farm"].attrs == after.entities["orchard_farm"].attrs

    # Away and back, with someone new to fight, and the pack's orchard drawn anew.
    state = GameState.from_json(json.loads(json.dumps(after.to_json())))
    state.scene.present.remove("orc")
    state.add(Entity("bandit", "character", {"name": "Bandit", "hp": 6, "max_hp": 6}))
    state.scene.present.append("bandit")
    (kind,) = PACK.place_kinds
    drawn_anew = (replace(kind, layouts=kind.layouts[1:]),)
    said = {"environment": "orchard", "start": "meeting", "high_ground": "nobody"}
    start = {"kind": "freeform", "foes": [{"id": "bandit"}], "board": {**said, "reason": "x"}}
    second, gm = _play(rules, state, start, 5, drawn_anew)
    fight = second.state.fight
    assert fight is not None and fight["board"]["at"].keys() == {"pc", "bandit"}
    board = Board.from_json(fight["board"])
    assert board.rows == _house().rows and board.edges == Board.from_json(kept).edges
    assert Change(FALLEN, "F2", "orc", "Orc", "orchard_farm") in board.changes
    assert "Bodies from an earlier fight here: Orc F2." in describe(board, {}, {}, 2)
    schema = gm.calls[0].json_schema
    assert schema is not None
    offered = schema["properties"]["board"]["properties"]["environment"]
    assert offered["description"].startswith("Fought on here before: orchard.")


def test_someone_no_longer_dead_or_here_lies_there_no_more() -> None:
    state = _won("d20", _state("d20")).state
    orc = state.entities["orc"].attrs

    def bodies() -> list[str]:
        return [c.who for c in kept_maps(state)["orchard"].changes if c.what == FALLEN]

    assert bodies() == ["orc"]
    state.entities["orc"].attrs = {**orc, "last_place": "beech_hollow"}
    assert bodies() == []
    state.entities["orc"].attrs = {**orc, "last_place": "orchard_farm"}
    assert bodies() == ["orc"]
    state.entities["orc"].attrs = {**orc, "dead": False}
    assert bodies() == []
    state.entities["orc"].attrs = {k: v for k, v in orc.items() if k != "last_place"}
    assert bodies() == ["orc"]
    state.add(Entity("orc_risen", "character", {"name": "The risen orc", RISEN_FROM: "orc"}))
    assert bodies() == []  # a cursed one got up (D-336)


def test_a_body_on_the_board_of_a_wider_place_stays_too() -> None:
    before = _state("d20")
    assert before.fight is not None
    before.fight["board"] = {**before.fight["board"], "place": "greenwood", "environment": None}
    state = _won("d20", before).state

    def bodies() -> list[str]:
        return [c.who for c in kept_maps(state, "greenwood")["house"].changes if c.what == FALLEN]

    assert state.entities["orc"].attrs["last_place"] == "orchard_farm" and bodies() == ["orc"]
    state.entities["orc"].attrs = {**state.entities["orc"].attrs, "last_place": "beech_hollow"}
    assert bodies() == []


def test_a_ready_board_keeps_its_own_start_squares() -> None:
    ready = make_map(PACK.place_kinds[0], Ask(), (1, 1), WAYS, Dice(4))
    assert ready is not None and ready.first
    state = _state("d20")
    state.fight = None
    state.entities["orchard_farm"].attrs[FIGHT_MAPS] = {"orchard": ready.to_json()}
    said = {"environment": "orchard", "start": "meeting", "high_ground": "nobody", "reason": "x"}
    start = {"kind": "freeform", "foes": [{"id": "orc"}], "board": said}
    for boards, kept in (((ready,), True), ((), False)):  # a made map gets new ones
        fight = _play("d20", state, start, 5, (), boards)[0].state.fight
        assert fight is not None
        assert (Board.from_json(fight["board"]).first == ready.first) is kept


def test_a_whole_region_keeps_no_map() -> None:
    state = _won("d20", _state("d20", "greenwood")).state
    assert FIGHT_MAPS not in state.entities["greenwood"].attrs


def test_the_end_of_a_sea_fight_keeps_no_map() -> None:
    # #1034: its hex board has rows too, and the turn that ended the fight crashed on it.
    after = _state("d20_dr")
    after.fight = None
    before = after.copy()
    before.fight = {"sea": True, "board": parse_hex_board(["...", "..."]).to_json()}
    assert map_deltas(before, after, []) == []


def test_the_model_never_sees_or_writes_the_saved_map() -> None:
    state = _won("d20", _state("d20")).state
    quiet = {"kind": "freeform", "foes": []}
    result, gm = _play("d20", state, quiet, 1)
    assert FIGHT_MAPS not in json.dumps([m["content"] for m in gm.calls[0].messages])
    assert result.state.entities["orchard_farm"].attrs[FIGHT_MAPS]


# -- Doors ----------------------------------------------------------------------------------


def _square(name: str) -> tuple:
    square = parse_square(name)
    assert square is not None
    return square


def test_walking_through_a_door_opens_it_for_sight_too() -> None:
    house, a, b = _house(), _square("B2"), _square("G2")
    assert look(house, a, b, WAYS).state == "blocked"
    after = open_doors(house, a, b, (), WAYS)
    assert after.edge(_square("D2"), _square("E2")) == "open_oak_door"
    assert after.kind("open_oak_door") == "open_door"
    assert look(after, a, b, WAYS).state == "clear"
    assert after.changes == (Change(OPENED, "E2w"),)
    assert Board.from_json(json.loads(json.dumps(after.to_json()))) == after
    assert open_doors(after, b, a, (), WAYS) is after  # it stays as it is


def test_a_walk_that_passes_no_door_opens_none() -> None:
    house = _house()
    assert open_doors(house, _square("A1"), _square("D2"), (), WAYS) is house


def test_a_step_round_a_corner_takes_the_way_without_a_door() -> None:
    free = parse_board("b", "B", "P..\n..F", environment="yard", edges={"door": ["A1e"]})
    assert open_doors(free, _square("A1"), _square("B2"), (), WAYS) is free
    lines = {"door": ["A1e"], "wall": ["A1s"]}
    shut = parse_board("b", "B", "P..\n..F", environment="yard", edges=lines)
    after = open_doors(shut, _square("A1"), _square("B2"), (), WAYS)
    assert after.edges[(1, 0), "w"] == "open_door" and after.edges[(0, 1), "n"] == "wall"


def test_a_step_round_a_corner_takes_the_way_that_was_paid_for() -> None:
    ways = replace(WAYS, cost={"rail": 2, "rough": 2})
    lines = {"door": ["A1e"], "rail": ["A1s"]}
    rail = parse_board("b", "B", "P..\n..F", environment="yard", edges=lines)
    a, b = _square("A1"), _square("B2")
    assert reach(rail, a, 1, (), ways)[b] == 1  # one step, so through the door
    assert open_doors(rail, a, b, (), ways).edge(a, _square("B1")) == "open_door"
    rough = parse_board("b", "B", "P..\n.~F", {"~": "rough"}, environment="yard", edges=lines)
    assert reach(rough, a, 2, (), ways)[b] == 2  # two steps either way, so past no door
    assert open_doors(rough, a, b, (), ways) is rough


@pytest.mark.parametrize(
    "change", [{"what": "lost", "at": "A1"}, {"what": "opened", "at": "Z9"}, {"why": "x"}, "x"]
)
def test_a_wrong_change_is_refused(change: object) -> None:
    with pytest.raises(BoardError):
        _house(changes=[change])


# -- On the play page -----------------------------------------------------------------------


def test_the_play_page_names_open_doors_and_bodies() -> None:
    dead = [{"what": "fallen", "at": at, "who": who, "name": "Orc"} for at, who in
            (("C2", "a"), ("G3", "b"))]  # fmt: skip
    board = open_doors(_house(changes=dead), _square("B2"), _square("G2"), (), WAYS)
    assert [words for _, words in board_legend(board)] == ["wall", "open oak door", "body"]
    assert board_list(board) == [("Body of Orc", "C2, G3")]
    assert [words for _, words in board_legend(_house())] == ["wall", "oak door"]
