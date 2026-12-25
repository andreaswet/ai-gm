"""A boarding is fought across both ships' decks (D-261, issue #920)."""

from __future__ import annotations

import copy
import json
import tomllib
from dataclasses import replace
from pathlib import Path

import pytest
from test_d20_dr_seafight import Script, _touching, _turn, _with_fight
from test_d20_dr_seafight import _state as _at_sea

from aigm import registry
from aigm.core import GameState
from aigm.core.board import Board, BoardError, floor_of, parse_board, path, square_name
from aigm.core.delta import apply_delta
from aigm.core.hexes import hex_name, neighbour
from aigm.core.mapmaker import squares, walked
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts, TurnResult
from aigm.pipeline.battlefields import FIGHT_MAPS, kept_maps
from aigm.ruleset import Action, Foe
from aigm.rulesets.d20_dr import defeat, hands, prizes, seafight
from aigm.rulesets.d20_dr.decks import PLANK, Decks, Lashed, Ship, lash, man, on_theirs, parse_decks
from aigm.rulesets.d20_dr.sheet import Changes
from aigm.session.settings import SettingPackError, load_setting_pack

PLAYTESTS = Path(__file__).parents[1] / "playtests"
SALTREACH = PLAYTESTS / "settings" / "saltreach"
PACK = load_setting_pack(SALTREACH)
RS = registry.load("d20_dr", PLAYTESTS / "rules" / "d20_dr-sample")
WAYS = RS.board_ways()
USAGE = Usage(0, 0, 0.0)
FIELDS = tomllib.loads((SALTREACH / "decks.toml").read_text())


def _pair(ours: str = "cog", theirs: str = "warship", worn: int = 0, **lies: bool) -> Lashed:
    return Lashed(Ship("gull", ours, "The Gull"), Ship("raven", theirs, "The Raven", worn), **lies)


def _map(pair: Lashed, seed: int = 1, sides: tuple[int, int] = (2, 5)) -> Board:
    board = lash(PACK.own["decks"], pair, sides, WAYS, Dice(seed))
    assert board is not None
    return board


# --- the map -------------------------------------------------------------------------------


@pytest.mark.parametrize("starboard", [True, False])
@pytest.mark.parametrize("against", [True, False])
def test_each_side_starts_on_its_own_ship_and_can_walk_from_hold_to_hold(starboard, against):
    for ours, theirs in (("cog", "warship"), ("warship", "cog"), ("cog", "cog")):
        pair = _pair(ours, theirs, worn=70, starboard=starboard, against=against)
        board = _map(pair, sides=(3, 6))
        starts = [(sq, False) for sq in board.starts(foes=False)]
        starts += [(sq, True) for sq in board.starts(foes=True)]
        assert len(starts) == 9
        for sq, foe in starts:
            assert on_theirs(board, sq, pair) is foe and floor_of(sq) == 1
        holds = [
            next(
                sq
                for sq in squares(board)
                if board.tag(sq) == "hold"
                and sq not in board.objects
                and on_theirs(board, sq, pair) is side
            )
            for side in (False, True)
        ]
        way = path(board, holds[0], {holds[1]}, (), WAYS)
        assert way and {floor_of(sq) for sq in way} == {0, 1}
        assert any(board.char(sq) == PLANK for sq in way)
        assert not any(board.tag(sq) == "deep_water" for sq in way)


def test_the_other_ship_lies_where_it_lay_at_sea():
    """The party's bow points left, so starboard is the top of the map."""
    for starboard in (True, False):
        for against in (True, False):
            pair = _pair(starboard=starboard, against=against)
            board = _map(pair)
            cabins = [sq for sq in squares(board) if board.tag(sq) == "cabin"]
            planks = [sq for sq in squares(board) if board.char(sq) == PLANK]
            assert all((sq[1] < planks[0][1]) is starboard for sq in cabins)
            astern = max(sq[0] for sq in cabins) > board.width // 2
            assert astern is not against  # the cabin is at the stern


def test_the_same_seed_gives_the_same_map():
    assert _map(_pair(), 7).to_json() == _map(_pair(), 7).to_json()
    assert len({json.dumps(_map(_pair(), seed).to_json()) for seed in range(6)}) > 1


def test_there_is_more_than_one_way_over_and_no_rail_in_it():
    for seed in range(20):
        board = _map(_pair(), seed)
        planks = [sq for sq in squares(board) if board.char(sq) == PLANK]
        assert len(planks) >= 2
        for x, y, floor in planks:
            assert not {((x, y, floor), "n"), ((x, y + 1, floor), "n")} & board.edges.keys()


def _flat(height: str, sea_level: int) -> Decks:
    row = {"grid": "ddddddd\n" * 3, "heights": f"{height * 7}\n" * 3}
    return parse_decks({**FIELDS, "sea_level": sea_level, "plans": {"cog": row}})


def test_a_map_where_someone_could_walk_into_the_water_is_refused():
    pair = _pair("cog", "cog")
    assert lash(_flat("0", 0), pair, (2, 3), WAYS, Dice(1)) is None
    board = lash(_flat("4", 0), pair, (2, 3), WAYS, Dice(1))
    assert board is not None
    assert not any(board.char(sq) == "w" for sq in walked(board, board.first["party"][0], WAYS))


def test_planks_lie_between_decks_of_any_height():
    board = lash(_flat("a", 2), _pair("cog", "cog"), (2, 3), WAYS, Dice(1))
    assert board is not None
    planks = [sq for sq in squares(board) if board.char(sq) == PLANK]
    assert planks and {board.level(sq) for sq in planks} == {10}


def test_debris_lies_on_the_ship_whose_hull_has_suffered():
    def debris(worn: int) -> list[bool | None]:
        board, pair = _map(_pair(worn=worn)), _pair()
        found = [sq for sq, t in board.objects.items() if t.name in ("splinters", "fallen_spar")]
        return [on_theirs(board, sq, pair) for sq in found]

    assert debris(0) == []
    assert 0 < len(debris(40)) < len(debris(100)) and set(debris(100)) == {True}


def test_a_party_already_over_starts_on_the_other_ship():
    pair = _pair(aboard=True)
    board = _map(pair)
    party, foes = board.starts(foes=False), board.starts(foes=True)
    assert all(on_theirs(board, sq, pair) for sq in (*party, *foes))
    assert not set(party) & set(foes)


def test_a_map_of_open_water_has_no_sides():
    grid = parse_board("sea", "Sea", "PF", environment="sea")
    assert on_theirs(grid, (0, 0), _pair()) is None


# --- the pack's file -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"rails": 1}, "unknown fields rails"),
        ({"sea": "z"}, "must name the sea"),
        ({"tags": {"w": "sea"}}, "name the sea and '='"),
        ({"title": "Lashed together"}, "title must hold"),
        ({"plans": {"cog": {"grid": "h=h"}}}, "="),
        ({"sea_level": 12}, "sea_level"),
        ({"debris": "spars"}, "debris"),
        ({"plans": {}}, "needs"),
        ({"plans": {"cog": {"grid": "w" * 39}}}, "too large"),
        ({"plans": {"cog": {"grid": "hh", "deck": 1}}}, "unknown fields deck"),
        ({"plans": {"cog": {}}}, "a grid"),
        ({"plans": {"cog": {"grid": "hh", "fits": "sloop"}}}, "fits must be"),
        ({"plans": {"cog": {"grid": "hh"}, "hulk": {"grid": "hh", "fits": ["cog"]}}}, "two plans"),
    ],
)
def test_a_wrong_file_says_what_is_wrong(change, why):
    with pytest.raises(BoardError, match=why):
        parse_decks({**FIELDS, **change})


def test_a_pack_with_a_broken_file_does_not_load(tmp_path):
    folder = tmp_path / "isles"
    folder.mkdir()
    for file in SALTREACH.iterdir():
        (folder / file.name).write_bytes(file.read_bytes())
    (folder / "decks.toml").write_text("sea = 1")
    with pytest.raises(SettingPackError, match="deck plans"):
        load_setting_pack(folder)
    (folder / "decks.toml").unlink()
    with pytest.raises(SettingPackError, match="decks"):
        load_setting_pack(folder)


# --- from the sea fight to the deck and back -------------------------------------------------


@pytest.mark.parametrize(
    ("side", "turned", "lies"),
    [
        (2, 0, {"starboard": True, "against": False}),
        (4, 1, {"starboard": False, "against": False}),
        (1, 3, {"starboard": True, "against": True}),
        (5, 2, {"starboard": False, "against": True}),
    ],
)
def test_the_lie_of_the_ships_comes_from_the_hexes(side, turned, lies):
    for facing in range(6):
        ours = {"at": "E5", "facing": facing}
        there = hex_name(neighbour((4, 4), (facing + side) % 6))
        theirs = {"at": there, "facing": (facing + turned) % 6}
        assert seafight.beside(ours, theirs) == lies


def _boarded(theirs: dict | None = None) -> dict:
    """The state after the party's crew has boarded the Raven."""
    state = _at_sea(RS, {}, theirs)
    state["fight"] = _touching(RS, state)
    order = [{"order": "board"}]
    result = _turn(RS, state, Script(6, 1), moves=[], orders=order)
    for delta in result.deltas:
        assert delta.target == "@fight" or RS.validate_delta(delta, state), delta
    after = _with_fight(state, result)
    assert any("of her crew are aboard" in note for note in result.details["notes"])
    after["fight"] = None
    return after


def _foe(n: int, **more: object) -> dict:
    return {"kind": "character", "name": f"Hand {n}", "hp": 1, "max_hp": 1, **more}


def _begin(state: dict, foes: int = 3) -> GameState:
    for n in range(foes):
        state["entities"][f"hand{n}"] = _foe(n)
        state["scene"]["present"].append(f"hand{n}")
    for pc in ("ann", "bo"):
        state["entities"][pc].update(hp=60, max_hp=60, dr_to_hit=2)
    return GameState.from_json(copy.deepcopy(state))


def _play(state: GameState, intent: dict, seed: int, decks: bool = True) -> TurnResult:
    providers = Providers(
        FakeProvider([Completion(json.dumps(intent), USAGE)]),
        FakeProvider([Completion("Steel rings.", USAGE)] * 3),
        FakeProvider([Completion('{"deltas":[]}', USAGE)]),
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(RS, providers, memory, TurnPrompts.load(), "ann")
        pipeline.own = PACK.own if decks else {}
        result = pipeline.run("At them!", state, seed)
    assert isinstance(result, TurnResult)
    return result


def _strike(target: str, foes: int = 3) -> dict:
    rows = [{"id": f"hand{n}"} for n in range(foes)]
    return {"kind": "attack", "params": {"target": target}, "foes": rows}


REST = {"kind": "end_turn", "params": {}, "foes": [{"id": f"hand{n}"} for n in range(3)]}


def test_a_ship_without_a_plan_borrows_the_deck_of_the_likest():
    before = _boarded({"type": "skiff", "hp": 10})
    pair = RS.lashed_ships(before, "ann")
    assert pair is not None and pair.theirs.type == "skiff" and pair.theirs.like[0] == "cog"
    result = _play(_begin(before), REST, 3)
    assert result.state.fight is not None
    assert Board.from_json(result.state.fight["board"]).id == pair.map_id
    # A boat has no hold, so it borrows none.
    boats = {**RS.pack.ships, "skiff": replace(RS.pack.ships["skiff"], cargo=0)}
    changes = Changes(before)
    held = prizes.lashed(changes, before, "ann", boats)
    assert held is not None
    boat = prizes.ships_of(held, changes, before, boats).theirs
    assert boat.like == () and PACK.own["decks"].plan(boat) is None


def test_a_boarding_starts_on_the_joined_map():
    before = _begin(_boarded({"hp": 10}))
    result = _play(before, REST, 3)
    fight = result.state.fight
    assert fight is not None
    board, pair = Board.from_json(fight["board"]), RS.lashed_ships(before.to_json(), "ann")
    assert board.place == "raven" and board.name == "The Gull and The Raven, lashed together"
    assert pair.theirs.worn == 75
    assert any(t.name in PACK.own["decks"].debris for t in board.objects.values())
    for pc in ("ann", "bo"):
        spot = tuple(fight["board"]["at"][pc])
        assert on_theirs(board, spot, pair) is False, square_name(spot)
    again = _play(before, REST, 3)
    assert again.state.to_json() == result.state.to_json()


def test_without_any_plans_it_is_as_before():
    bare = _play(_begin(_boarded()), REST, 3, decks=False)
    assert bare.state.fight is not None and "board" not in bare.state.fight


def _round(state: dict, dead: list[str], foes: int = 3) -> tuple[dict, list[str]]:
    """The state after a round in which the ``dead`` fell."""
    state = copy.deepcopy(state)
    for eid in dead:
        state["entities"][eid].update(hp=0, dead=True)
    action = Action("end_turn", "ann", {}, tuple(Foe(f"hand{n}") for n in range(foes)))
    result = RS.resolve_attacks(action, None, state, Dice(1))
    for delta in result.deltas:
        if delta.target in state["entities"] and "." not in delta.path:
            state["entities"][delta.target][delta.path] = delta.value
        elif delta.target == "@fight":
            state["fight"] = delta.value
        elif delta.path == "location":
            state["scene"]["location"] = delta.value
    return state, result.details.get("notes", [])


def test_the_dead_are_missing_from_the_ships_crew_and_counted_once():
    state = _begin(_boarded()).to_json()
    crew = RS.pack.ships["cog"].crew_max
    state["fight"] = {"first": "pcs", "round": 1, "foes": ["hand0", "hand1", "hand2"]}
    state, notes = _round(state, ["hand0"])
    assert state["entities"]["raven"]["ship"]["crew"] == crew - 1
    assert f"The Raven has {crew - 1} of her crew left." in notes
    state, notes = _round(state, [])
    assert state["entities"]["raven"]["ship"]["crew"] == crew - 1
    assert not any("crew left" in note for note in notes)
    state, _ = _round(state, ["hand1", "hand2"])
    ship = state["entities"]["raven"]["ship"]
    assert ship["crew"] == crew - 3 and ship["broken"] is True and state["fight"] is None
    capture = next(b for b in RS.panel("ann", state).buttons if b.id == "prize:crew")
    assert str(crew - 3) in capture.roll


def test_a_fight_away_from_the_ships_costs_no_crew():
    state = _begin(_boarded()).to_json()
    state["scene"]["location"] = "sea"
    state["fight"] = {"first": "pcs", "round": 1, "foes": ["hand0", "hand1", "hand2"]}
    after, _ = _round(state, ["hand0"])
    assert after["entities"]["raven"]["ship"] == state["entities"]["raven"]["ship"]


def test_the_party_ends_on_the_ship_it_stands_on_and_the_map_is_kept_with_it():
    state = _begin(_boarded()).to_json()
    pair = RS.lashed_ships(state, "ann")
    board = _map(pair)
    over = next(sq for sq in board.starts(foes=True))
    at = {"ann": list(over), "bo": list(board.starts(foes=False)[0])}
    at |= {f"hand{n}": list(sq) for n, sq in enumerate(board.starts(foes=True)[1:4])}
    size = {"size": 4, "unit": "feet", "at": at}
    fight = {"first": "pcs", "round": 1, "foes": ["hand0", "hand1", "hand2"]}
    state["fight"] = {**fight, "board": {**board.to_json(), **size}}
    for n in (1, 2):
        state["entities"][f"hand{n}"].update(hp=0, dead=True)
    before = GameState.from_json(state)
    for seed in range(60):
        won = _play(before, _strike("hand0"), seed).state
        if not won.fight:
            break
    assert won.scene.location == "raven" and won.fight is None
    assert set(won.scene.present) >= {"ann", "bo", "hand0"}  # the fallen can be searched
    assert list(won.entities["raven"].attrs[FIGHT_MAPS]) == [pair.map_id]
    kept = kept_maps(won, "raven")[pair.map_id]
    assert {change.who for change in kept.changes} == {"hand0", "hand1", "hand2"}
    assert kept_maps(won) == {}  # one deck alone is no place for this map

    # More of them come up from the hold: the same decks, with the party over there now.
    more = won.to_json()
    more["entities"]["raven"]["ship"]["broken"] = False
    for n in range(3):
        more["entities"][f"hand{n}"] = _foe(n)
    again = _play(GameState.from_json(more), REST, 5).state.fight
    assert again is not None and again["board"]["rows"] == list(board.rows)
    assert again["board"]["objects"] == board.to_json()["objects"]
    here = RS.lashed_ships(more, "ann")
    now = Board.from_json(again["board"])
    assert here.aboard and man(now, here, (2, 3), WAYS) is not None
    assert all(on_theirs(now, tuple(again["board"]["at"][pc]), here) for pc in ("ann", "bo"))


def test_prisoners_are_held_on_the_ship_they_fell_on(monkeypatch):
    """Ann crossed over before the last of them went down (D-278)."""
    state = _begin(_boarded()).to_json()
    pair = RS.lashed_ships(state, "ann")
    board = _map(pair)
    foes = board.starts(foes=True)
    at = {"ann": list(foes[0]), "bo": list(board.starts(foes=False)[0])}
    at |= {f"hand{n}": list(sq) for n, sq in enumerate(foes[1:4])}
    state["fight"] = {"first": "pcs", "round": 1, "foes": ["hand0", "hand1", "hand2"]}
    state["fight"]["board"] = {**board.to_json(), "size": 4, "unit": "feet", "at": at}
    for pc in ("ann", "bo"):
        state["entities"][pc]["out_until"] = state["clock"] + 5
    assert pair.aboard is False and state["scene"]["location"] == "gull"
    monkeypatch.setattr(defeat, "_pick", lambda *_: ("hand0", defeat.PRISONER))
    after, notes = _round(state, [])
    assert after["fight"] is None and after["scene"]["location"] == "raven"
    assert after["entities"]["ann"][defeat.CAPTIVE] == {"by": "hand0", "at": "raven"}
    assert "The party is aboard The Raven." in notes


# --- the party's own crew on deck (D-296) ----------------------------------------------------


def _hands(state: GameState) -> dict[str, dict]:
    return {e: v.attrs for e, v in state.entities.items() if v.attrs.get(hands.HAND_OF)}


def _crew(state: GameState) -> int:
    block = state.entities["gull"].attrs["ship"]
    return block.get("crew", RS.pack.ships[block["type"]].crew_max)


def _tough(state: dict) -> GameState:
    """Foes nobody brings down in a round."""
    for n in range(3):
        state["entities"][f"hand{n}"].update(hp=500, max_hp=500)
    return GameState.from_json(state)


@pytest.mark.parametrize("decks", [True, False])
def test_some_of_the_crew_board_with_the_party(decks):
    before = _tough(_begin(_boarded()).to_json())
    result = _play(before, REST, 3, decks=decks)
    crew = _hands(result.state)
    assert list(crew) == [f"deckhand-{n}" for n in range(1, 5)]  # one more than the foes
    assert not set(crew) & set(result.state.scene.present)  # nobody the GM has to play
    raw = result.state.to_json()
    row = next(r for r in RS.panel("ann", raw).rows if r.id == "hands")
    assert row.name == hands.CREW and row.detail.endswith("of 4 fighting")
    assert any("crew fight beside the party" in n for n in result.event.resolution.details["notes"])
    if decks:
        board, at = RS.fight_board(raw)
        up = [e for e, char in crew.items() if char["hp"] > 0]
        assert set(up) <= set(at) and set(up) <= set(board["party"])


def test_never_more_of_them_than_the_ship_has():
    state = _begin(_boarded()).to_json()
    state["entities"]["gull"]["ship"]["crew"] = 1
    assert len(_hands(_play(_tough(state), REST, 3).state)) == 1
    state["entities"]["gull"]["ship"]["crew"] = 0
    assert not _hands(_play(_tough(state), REST, 3).state)


def test_foes_strike_at_the_crew_and_the_dead_are_off_the_ship():
    state = _tough(_begin(_boarded()).to_json())
    crew = _crew(state)
    fallen, hurt = 0, False
    for seed in range(40):
        state = _play(state, REST, seed).state
        told = _hands(state)
        fallen = sum(1 for char in told.values() if char.get("dead"))
        hurt = hurt or any(0 < c["hp"] < c["max_hp"] for c in told.values())
        assert _crew(state) == crew  # counted at the end
        if fallen:
            break
    assert fallen and hurt
    raw = state.to_json()
    raw["scene"]["location"] = "sea"  # the party gets away from the fight
    raw["scene"]["present"] = ["ann", "bo"]
    gone = RS.fight_left(raw)
    after = state
    for delta in gone.deltas:
        after = apply_delta(after, delta)
    assert not _hands(after) and after.fight is None
    assert _crew(after) == crew - fallen


def test_they_go_back_to_work_when_the_ship_is_taken():
    before = _begin(_boarded())
    crew = _crew(before)
    state = before
    for seed in range(40):
        state = _play(state, REST, seed).state
        if not state.fight:
            break
    assert state.fight is None and not _hands(state)
    assert state.entities["raven"].attrs["ship"]["broken"] is True  # by the crew alone
    assert crew - 4 <= _crew(state) <= crew


def test_with_every_hero_down_the_crew_does_not_win_it_for_them():
    state = _play(_begin(_boarded()), REST, 3).state.to_json()
    for pc in ("ann", "bo"):
        state["entities"][pc]["out_until"] = state["clock"] + 1000
    for n in range(3):  # one blow would do
        foe = {"hp": 1, "dead": False, "fled": False, "surrendered": False, "dr_to_hit": 2}
        state["entities"][f"hand{n}"].update(foe)
    foes = tuple(Foe(f"hand{n}") for n in range(3))
    result = RS.resolve_attacks(Action("end_turn", "ann", {}, foes), None, state, Dice(1))
    notes = result.details["notes"]
    assert "The Raven is taken." not in notes and any("can fight on" in n for n in notes)
    assert not any(a.attacker == hands.CREW for a in result.foe_attacks)


def test_a_deckhand_never_takes_the_id_of_someone_else():
    state = _begin(_boarded()).to_json()
    state["entities"]["deckhand-1"] = {"kind": "character", "name": "Old Rook"}
    after = _play(_tough(state), REST, 3).state
    assert list(_hands(after)) == [f"deckhand-{n}" for n in range(2, 6)]
    assert after.entities["deckhand-1"].attrs["name"] == "Old Rook"


def _landed(ashore: int) -> dict:
    """The party at a place on land, its ship nowhere near a fight."""
    state = _begin(_boarded()).to_json()
    ship = state["entities"]["gull"]["ship"]
    ship.update(boarded=None, crew=9, ashore=ashore)
    state["entities"]["moor"] = {"kind": "place", "name": "The Moor", "scale": "location"}
    state["scene"]["location"] = "moor"
    return state


def test_only_those_who_came_ashore_fight_on_land():
    assert not _hands(_play(_tough(_landed(0)), REST, 3).state)
    result = _play(_tough(_landed(2)), REST, 3)
    assert list(_hands(result.state)) == ["deckhand-1", "deckhand-2"]
    assert (
        "2 of The Gull's crew fight beside the party." in result.event.resolution.details["notes"]
    )
    told = RS.fight_left(
        {**result.state.to_json(), "scene": {"location": "sea", "present": ["ann"]}}
    )
    after = result.state
    for delta in told.deltas:
        after = apply_delta(after, delta)
    assert not _hands(after) and after.entities["gull"].attrs["ship"]["ashore"] == 2


def test_who_dies_ashore_is_off_the_crew_and_the_landing_party():
    changes = Changes(_play(_tough(_landed(3)), REST, 3).state.to_json())
    changes.set("deckhand-2", "dead", True)
    hands.leave(changes, RS.pack)
    ship = changes["gull"]["ship"]
    assert (ship["crew"], ship["ashore"]) == (8, 2)


def test_when_every_hero_is_down_the_rest_flee_to_the_ship():
    state = _play(_tough(_landed(3)), REST, 3).state.to_json()
    for pc in ("ann", "bo"):
        state["entities"][pc]["out_until"] = state["clock"] + 1000
    foes = tuple(Foe(f"hand{n}") for n in range(3))
    done = RS.resolve_attacks(Action("end_turn", "ann", {}, foes), None, state, Dice(1))
    after = GameState.from_json(state)
    for delta in done.deltas:
        after = apply_delta(after, delta)
    assert after.fight is None and after.entities["gull"].attrs["ship"]["ashore"] == 0
    assert any("flees to the ship" in note for note in done.details["notes"])


def test_the_narrator_hears_of_the_landing_party_only_outside_a_fight():
    def told(state: GameState, intent: dict) -> str:
        seen = FakeProvider([Completion("Wind.", USAGE)] * 3)
        providers = Providers(
            FakeProvider([Completion(json.dumps(intent), USAGE)]),
            seen,
            FakeProvider([Completion('{"deltas":[]}', USAGE)]),
        )
        with MemoryStore(":memory:") as memory:
            TurnPipeline(RS, providers, memory, TurnPrompts.load(), "ann").run("On.", state, 3)
        return json.dumps(seen.calls[0].messages)

    line = "2 of The Gull's crew walk with the party."
    assert line in told(GameState.from_json(_landed(2)), {"kind": "freeform"})
    assert "walk with the party" not in told(_tough(_landed(2)), REST)
    assert "walk with the party" not in told(GameState.from_json(_landed(0)), {"kind": "freeform"})


def test_the_result_has_one_row_for_each_foe_they_struck_at():
    assert hands.rows([("Rook", 3), ("Rook", 1), ("Rook", 0), ("Finch", 0)]) == [
        {"name": "Your crew", "target": "Rook", "hit": True, "damage": 4},
        {"name": "Your crew", "target": "Finch", "hit": False, "damage": 0},
    ]
    result = _play(_tough(_begin(_boarded()).to_json()), REST, 3, decks=False)
    mine = [a for a in result.event.resolution.foe_attacks if a.attacker == hands.CREW]
    assert mine and all(a.target.startswith("Hand ") for a in mine)
    assert not any(hands.CREW in card.title for card in RS.roll_cards(result.event.resolution))
