"""Land fights of the d20_dr ruleset on a square-grid board (D-236, issue #915): movement,
range, sight, foes who have to close in, and the buttons."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from aigm.core import Entity, GameState, Scene
from aigm.core.board import describe, parse_board, parse_square, square_name
from aigm.dice import Dice, Roll
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.ruleset import (
    TYPED,
    Action,
    Bar,
    FightBoards,
    Foe,
    IntentError,
    Pick,
    Resolution,
    StoryOnly,
)
from aigm.rulesets.d20_dr import D20DR, with_rules_pack
from aigm.rulesets.d20_dr.ground import read
from aigm.session.settings import load_setting_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "d20_dr-sample"
# The sample pack: squares of 4 feet, 20 feet (5 squares) a round, reach weapons 8 feet.
FIELD = "P" + "." * 13 + "F"


class Script(Dice):
    """Dice that show the given numbers in order, then fall back to seeded rolls."""

    def __init__(self, *values: int) -> None:
        super().__init__(0)
        self.values = list(values)

    def roll(self, count: int, sides: int, label: str = "") -> tuple[int, ...]:
        if self.values:
            out = tuple(self.values.pop(0) for _ in range(count))
            self.log.append(Roll(label, sides, out))
            return out
        return super().roll(count, sides, label)


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _state(rs: D20DR, hero: str, thug_at: str, grid: str = FIELD, first="pcs", **more) -> dict:
    """A fight between Hero and Thug on the squares named; ``pc`` and ``foe`` add to their
    sheets, the rest to the board."""
    pc = {"kind": "character", **rs.new_character({"name": "Hero"}), "hp": 30, "max_hp": 30}
    thug = {"kind": "character", "name": "Thug", "hp": 20, "max_hp": 20, "armor": 0}
    pc |= more.pop("pc", {})
    thug |= more.pop("foe", {})
    board = parse_board("field", "A field", grid, more.pop("tags", None), environment="w", **more)
    at = {"pc": list(parse_square(hero)), "foe": list(parse_square(thug_at))}
    data = {**board.to_json(), "size": 4, "unit": "feet", "at": at}
    return {
        "entities": {"pc": pc, "foe": thug},
        "party": ["pc"],
        "fight": {"first": first, "round": 1, "foes": ["foe"], "board": data},
        "clock": 0,
        "turn": 1,
    }


def _apply(state: dict, resolution: Resolution) -> dict:
    state = copy.deepcopy(state)
    for delta in resolution.deltas:
        if delta.target == "@fight":
            state["fight"] = delta.value
        elif delta.target == "@clock":
            state["clock"] += delta.value
        elif delta.target != "@scene":  # beaten foes gone, and foes who won and left
            assert delta.op == "set"
            state["entities"][delta.target][delta.path] = delta.value
    return state


FOES = (Foe("foe"),)


def _turn(rs: D20DR, state: dict, action: Action, dice: Dice) -> tuple[dict, Resolution]:
    """One turn as the pipeline plays it: the foes who go first, the action, the rest."""
    stub = Action("freeform", action.actor, foes=action.foes)
    first = rs.resolve_attacks(stub, Resolution(True, ""), state, dice, "before")
    state = _apply(state, first)
    mine = rs.resolve(action, state, dice)
    after = rs.resolve_attacks(action, mine, _apply(state, mine), dice, "after")
    rest = Resolution(True, "", after.deltas[len(mine.deltas) :])
    told = [*first.details.get("attacks", ()), *after.details.get("attacks", ())]
    after.details["attacks"] = told
    return _apply(_apply(state, mine), rest), after


def _press(rs, state, button, option=None, dice=None) -> tuple[dict, Resolution]:
    return _turn(rs, state, rs.press("pc", button, option, state), dice or Dice(3))


def _where(state: dict, eid: str) -> str:
    return square_name(tuple(state["fight"]["board"]["at"][eid]))


def _buttons(rs, state) -> dict:
    return {b.id: b for b in rs.panel("pc", state).buttons}


GUN = {"weapon": "Hand cannon", "loaded": ["Hand cannon"], "items": {"shot": 3}}


# --- the hero's own attacks ---------------------------------------------------------------


def test_a_shot_beyond_the_range_is_refused_with_the_reason(rs):
    shoot = Action("attack", "pc", {"target": "foe"}, FOES)
    far = _state(rs, "A1", "I1", pc=GUN)  # 32 feet; the gun reaches 30
    with pytest.raises(IntentError, match="Thug is 32 feet away: the Hand cannon reaches 30 feet"):
        rs.resolve(shoot, far, Dice(1))
    assert rs.resolve(shoot, _state(rs, "A1", "H1", pc=GUN), Script(15, 2, 2)).success


def test_nobody_shoots_through_a_wall_but_a_half_wall_costs_nothing(rs):
    shoot = Action("attack", "pc", {"target": "foe"}, FOES)
    walled = _state(rs, "A1", "F1", pc=GUN, edges={"wall": ["C1e"]})
    with pytest.raises(IntentError, match="no clear shot at Thug: a wall is in the way"):
        rs.resolve(shoot, walled, Dice(1))
    low = _state(rs, "A1", "F1", pc=GUN, edges={"half_wall": ["C1e"]})
    high = _state(rs, "A1", "F1", pc=GUN, heights="4" + "0" * 14)
    for state in (low, high):
        assert rs.resolve(shoot, state, Script(15, 2, 2)).details["test"]["dr"] == 12


def test_a_blow_walks_up_to_its_target_first(rs):
    state = _state(rs, "A1", "G1", pc={"weapon": "Club"})
    state, told = _turn(rs, state, Action("attack", "pc", {"target": "foe"}, FOES), Script(15, 3))
    assert _where(state, "pc") == "F1" and state["entities"]["foe"]["hp"] == 17
    assert "Hero closes in on Thug." in told.details["notes"]
    far = _state(rs, "A1", "H1", pc={"weapon": "Club"})
    with pytest.raises(IntentError, match="28 feet away, with 20 feet of movement left this turn"):
        rs.resolve(Action("attack", "pc", {"target": "foe"}, FOES), far, Dice(1))


def test_a_reach_weapon_strikes_two_squares_off_but_not_through_a_wall(rs):
    strike = Action("attack", "pc", {"target": "foe"}, FOES)
    state, _ = _turn(rs, _state(rs, "A1", "C1", pc={"weapon": "Spear"}), strike, Script(15))
    assert _where(state, "pc") == "A1"
    walled = _state(rs, "A1", "B1", pc={"weapon": "Spear"}, edges={"wall": ["A1e"]})
    with pytest.raises(IntentError, match="can't get to Thug this turn"):
        rs.resolve(strike, walled, Dice(1))


def test_code_decides_what_is_close_for_a_close_range_gun(rs):
    gun = {"weapon": "Scattergun", "loaded": ["Scattergun"]}
    lie = Action("attack", "pc", {"target": "foe", "close": True}, FOES)
    far = rs.resolve(lie, _state(rs, "A1", "D1", pc=gun), Script(15, 4))
    assert far.player_attack.damage == 4
    honest = Action("attack", "pc", {"target": "foe"}, FOES)
    near = rs.resolve(honest, _state(rs, "A1", "C1", pc=gun), Script(15, 9))
    assert near.player_attack.damage == 9  # its close d10


def test_spending_luck_keeps_the_walk(rs):
    state = _state(rs, "A1", "D1", pc={"weapon": "Club", "luck": 1})
    action = Action("attack", "pc", {"target": "foe"}, FOES)
    missed = rs.resolve(action, state, Script(9))
    lucky = rs.choose(action, missed, Pick("luck", "dr"), state, Script(3))
    assert lucky.success and _where(_apply(state, lucky), "pc") == "C1"
    assert _apply(state, lucky)["fight"]["moved"] == {"pc": 2}


# --- moving -------------------------------------------------------------------------------


def test_a_round_allows_so_much_walking(rs):
    state = _state(rs, "A1", "O1")
    with pytest.raises(IntentError, match="can't move to G1"):
        rs.resolve(Action("move", "pc", {"to": "G1"}, FOES), state, Dice(1))
    state, _ = _turn(rs, state, Action("move", "pc", {"to": "D1"}, FOES), Dice(1))
    assert _where(state, "pc") == "D1" and state["fight"]["round"] == 1
    with pytest.raises(IntentError, match="can't move to G1"):  # two squares are left
        rs.resolve(Action("move", "pc", {"to": "G1"}, FOES), state, Dice(1))
    state, _ = _turn(rs, state, Action("move", "pc", {"to": "F1"}, FOES), Dice(1))
    with pytest.raises(IntentError, match="no movement left this turn"):
        rs.resolve(Action("move", "pc", {"to": "G1"}, FOES), state, Dice(1))


@pytest.mark.parametrize("ground", ["rough", "water"])
def test_hard_ground_halves_the_walk(rs, ground):
    state = _state(rs, "A1", "O1", "P" + "h" * 13 + "F", tags={"h": ground})
    with pytest.raises(IntentError, match="can't move to D1"):
        rs.resolve(Action("move", "pc", {"to": "D1"}, FOES), state, Dice(1))
    assert rs.resolve(Action("move", "pc", {"to": "C1"}, FOES), state, Dice(1)).success


def test_moving_with_a_button_goes_on_with_the_round_until_the_attack(rs):
    state = _state(rs, "A1", "I1", pc={"weapon": "Club"})
    assert not _buttons(rs, state)["attack"].enabled
    assert rs.panel("pc", state).moves == Bar("feet", 20, 20)
    state, moved = _press(rs, state, "move_in", "foe")
    assert _where(state, "pc") == "F1" and moved.details["attacks"] == []
    assert state["fight"]["round"] == 1 and state["clock"] == 0
    shown = {r.id: r.detail for r in rs.panel("pc", state).rows}
    assert shown == {"pc": "standing, 0 feet left to move", "foe": "standing, 12 feet away"}
    assert rs.panel("pc", state).moves == Bar("feet", 0, 20)
    state, done = _press(rs, state, "end_turn")
    assert state["fight"]["round"] == 2 and state["clock"] == 1 and "moved" not in state["fight"]
    assert _where(state, "foe") == "G1" and len(done.details["attacks"]) == 1


def test_foes_who_go_first_act_once_a_round_however_often_the_hero_moves(rs):
    state = _state(rs, "C1", "E1", first="foes")
    state, first = _press(rs, state, "move_away")
    assert len(first.details["attacks"]) == 1 and state["fight"]["foes_done"]
    state, second = _press(rs, state, "move_in", "foe")
    assert second.details["attacks"] == []
    state, last = _press(rs, state, "end_turn")
    assert last.details["attacks"] == [] and state["fight"]["round"] == 2
    _, again = _press(rs, state, "end_turn")
    assert len(again.details["attacks"]) == 1


def test_a_typed_move_ends_the_round(rs):
    state = _state(rs, "A1", "O1")
    action = Action("move", "pc", {"toward": "foe"}, FOES)
    mine = rs.resolve(action, state, Dice(1))
    mine.details[TYPED] = True
    after = rs.resolve_attacks(action, mine, _apply(state, mine), Dice(1))
    assert _apply(state, after)["fight"]["round"] == 2


def test_a_refusal_after_the_foes_went_first_leaves_the_round_going(rs):
    state = _state(rs, "A1", "O1", first="foes")
    refused = Resolution(True, "", details={"refused": True})
    after = rs.resolve_attacks(Action("freeform", "pc", foes=FOES), refused, state, Dice(1))
    assert _apply(state, after)["fight"]["round"] == 1 and "attacks" in after.details


def test_who_is_held_can_strike_but_not_walk(rs):
    held = {"conditions": ["entangled"], "weapon": "Club"}
    state = _state(rs, "A1", "D1", pc=held)
    with pytest.raises(IntentError, match="Hero is entangled and can't move"):
        rs.resolve(Action("move", "pc", {"toward": "foe"}, FOES), state, Dice(1))
    with pytest.raises(IntentError, match="out of reach, and Hero is entangled"):
        rs.resolve(Action("attack", "pc", {"target": "foe"}, FOES), state, Dice(1))
    shown = _buttons(rs, state)
    assert not shown["move_in"].enabled and "entangled" in shown["move_in"].reason
    assert rs.panel("pc", state).moves is None  # nothing to count
    assert rs.panel("pc", state).rows[0].detail == "entangled"
    assert _buttons(rs, _state(rs, "A1", "B1", pc=held))["attack"].enabled


def test_moving_is_story_without_a_fight_and_plain_without_a_board(rs):
    state = _state(rs, "A1", "O1")
    del state["fight"]["board"]
    assert rs.resolve(Action("move", "pc", {}, FOES), state, Dice(1)).deltas == []
    assert set(_buttons(rs, state)) == {"attack"} and rs.fight_board(state) is None
    state["fight"] = None
    with pytest.raises(StoryOnly):
        rs.resolve(Action("move", "pc", {}), state, Dice(1))


# --- the foes -----------------------------------------------------------------------------


def _foes_turn(rs, state, dice=None) -> tuple[dict, Resolution]:
    return _turn(rs, state, Action("end_turn", "pc", {}, FOES), dice or Dice(5))


def test_a_foe_out_of_reach_closes_in_before_it_strikes(rs):
    state, far = _foes_turn(rs, _state(rs, "A1", "K1"))
    assert far.details["attacks"] == [] and _where(state, "foe") == "F1"
    assert far.details["notes"] == ["Thug moves closer to Hero, now 20 feet away."]
    state, near = _foes_turn(rs, state)
    assert _where(state, "foe") == "B1" and len(near.details["attacks"]) == 1
    assert near.details["notes"][0] == "Thug closes in on Hero."


def test_hard_ground_slows_a_foe_too(rs):
    muddy = _state(rs, "A1", "F1", "P" + "h" * 13 + "F", tags={"h": "rough"})
    state, told = _foes_turn(rs, muddy)
    assert told.details["attacks"] == [] and _where(state, "foe") == "D1"


def test_a_foe_shoots_from_where_it_sees_and_its_gun_reaches(rs):
    gun = {"attacks": [{"name": "Hand cannon", "damage": "2d4", "gun": True}]}
    state, told = _foes_turn(rs, _state(rs, "A1", "K1", foe=gun))  # 40 feet; it reaches 30
    assert _where(state, "foe") == "H1" and len(told.details["attacks"]) == 1
    assert told.details["notes"][0] == "Thug moves into range of Hero, 28 feet away."
    grid = "P....\n##.##\n....F"
    state, told = _foes_turn(rs, _state(rs, "A1", "E3", grid, foe=gun))
    assert told.details["attacks"] and _where(state, "foe") != "E3"  # out from behind the wall


def test_a_foe_picks_only_attacks_that_get_there(rs):
    beast = {
        "attacks": [
            {"name": "Bite", "damage": "d8"},
            {"name": "Lash", "damage": "d4", "range": 12},
        ],
        "per_round": 2,
        "conditions": ["entangled"],  # so it can't close in
    }
    _, told = _foes_turn(rs, _state(rs, "A1", "D1", foe=beast))
    assert [row["with"] for row in told.details["attacks"]] == ["Lash", "Lash"]


def test_a_foe_goes_for_someone_it_can_reach(rs):
    state = _state(rs, "A1", "K1")
    state["entities"]["mate"] = {**state["entities"]["pc"], "name": "Mate"}
    state["party"].append("mate")
    state["scene"] = {"present": ["pc", "mate", "foe"]}
    state["fight"]["board"]["at"]["mate"] = [8, 0]
    _, told = _foes_turn(rs, state)
    assert told.details["attacks"][0]["target"] == "Mate"
    assert set(rs.fight_board(state)[0]) >= {"party"} and "reach" not in rs.fight_board(state)[0]


def test_no_free_blow_at_a_foe_out_of_reach(rs):
    gun = {"attacks": [{"name": "Hand cannon", "damage": "2d4", "gun": True}]}
    state = _state(rs, "A1", "E1", pc={"weapon": "Club"}, foe=gun)
    _, told = _foes_turn(rs, state, Script(20))
    assert not any("strikes back" in n for n in told.details.get("notes", []))
    _, told = _foes_turn(rs, _state(rs, "A1", "B1", pc={"weapon": "Club"}), Script(20, 15, 3))
    assert any("strikes back" in n for n in told.details["notes"])


# --- the whole fight, the board and the pack ----------------------------------------------


def _play(rs, seed: int) -> tuple[dict, list]:
    grid = "P..r....#....\nP..r...##...F\nP..r........F"
    board = parse_board("yard", "A yard", grid, {"r": "rough"}, environment="town").to_json()
    state = _state(rs, "A1", "M2", grid, tags={"r": "rough"}, pc={"weapon": "Club"})
    state["fight"] = None
    dice = Dice(seed)
    opening = Action("freeform", "pc", foes=FOES, board=board)
    state = _apply(state, rs.resolve_attacks(opening, None, state, dice, "before"))
    seen = [copy.deepcopy(state["fight"])]
    for _ in range(60):
        if not state["fight"] or not rs.panel("pc", state).buttons:
            break
        shown = _buttons(rs, state)
        button = next(b for b in ("attack", "move_in", "end_turn") if shown[b].enabled)
        option = shown[button].options[0][0] if shown[button].options else None
        state, _ = _press(rs, state, button, option, dice)
        seen.append(copy.deepcopy(state["fight"]))
    return state, [seen, dice.log]


def test_a_fight_replays_the_same_from_its_seed(rs):
    for seed in (1, 2, 3):
        end, told = _play(rs, seed)
        assert (end, told) == _play(rs, seed)
        assert end["fight"] is None or end["entities"]["pc"].get("dead") or len(told[0]) > 3
        assert told[0][0]["board"]["at"].keys() == {"pc", "foe"}


def test_the_board_shows_who_stands_and_where_the_hero_can_walk(rs):
    assert isinstance(rs, FightBoards)
    state = _state(rs, "A1", "D1")
    board, at = rs.fight_board(state)
    assert at == {"pc": (0, 0), "foe": (3, 0)} and board["party"] == ["pc"]
    assert list(board["reach"]["pc"]) == [(1, 0), (2, 0)]  # not past the thug
    text = describe(parse_board("f", "F", FIELD, environment="w"), at, {}, 4, board["unit"])
    assert "15 by 1 squares of 4 feet" in text
    alone = json.loads(json.dumps(state).replace('"pc"', '"player"'))
    del alone["party"]  # a new campaign's lone hero is on no party list
    lone, _ = rs.fight_board(alone)
    assert lone["party"] == ["player"] and lone["reach"]["player"] == board["reach"]["pc"]
    state["entities"]["foe"]["fled"] = True
    board, at = rs.fight_board(state)
    assert set(at) == {"pc"} and len(board["reach"]["pc"]) == 5


def test_the_movement_table_is_checked_and_optional(rs):
    assert read({}) is None
    with pytest.raises(ValueError, match="movement.slow"):
        read({"movement": {"square": 5, "round": 30, "reach": 10, "slow": 0}})


def test_the_pipeline_plays_a_board_fight_with_buttons(rs):
    road = load_setting_pack(SAMPLE.parents[1] / "settings" / "board-road")
    state = GameState(scene=Scene("forest_road", ["pc", "foe"]))
    for place in road.places:
        state.add(place)
    hero = {**rs.new_character({"name": "Hero"}), "hp": 30, "max_hp": 30, "weapon": "Club"}
    state.add(Entity("pc", "character", hero))
    state.add(Entity("foe", "character", {"name": "Thug", "hp": 9, "max_hp": 9, "armor": 0}))
    state.party = ["pc"]
    usage = Usage(0, 0, 0.0)
    story = FakeProvider([Completion("Steel rings.", usage)] * 9)
    opening = Completion('{"kind": "freeform", "foes": [{"id": "foe"}]}', usage)
    providers = Providers(
        FakeProvider([opening]), story, FakeProvider([Completion('{"deltas":[]}', usage)] * 9)
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(rs, providers, memory, TurnPrompts.load(), "pc")
        pipeline.boards = road.boards
        state = pipeline.run("The thug charges!", state, 4).state
        assert state.fight["board"]["id"] == "rutted_road" and state.fight["round"] == 2
        for seed in range(2, 6):
            start = state.fight["board"]["at"]["pc"]
            move = rs.press("pc", "move_away", None, state.to_json())
            result = pipeline.run("Move away", state, seed, pressed=move)
            if result.state.fight["board"]["at"]["pc"] != start:
                break
        assert result.state.fight["round"] == state.fight["round"]
    assert "14 by 6 squares of 4 feet" in story.calls[0].messages[-1]["content"]


def test_each_attack_button_shows_the_odds_of_the_roll_it_makes(rs, tmp_path):
    from aigm.session import CampaignSession, fake_providers

    session = CampaignSession.create(
        tmp_path / "c.db", "d20_dr", "Hero", 1, providers_factory=fake_providers,
        rules_pack="d20_dr-sample", data_dir=SAMPLE.parents[1],
    )  # fmt: skip
    state = _state(rs, "A1", "B1")
    del state["fight"]["board"]
    button = _buttons(rs, state)["attack"]
    shown = session._with_roll(button, "pc", state)
    chance = rs.hit_chance("pc", "attack", "foe", state)
    assert shown.roll == f"{chance.percent}% to hit" and shown.why
    hits = 0
    for d20 in range(1, 21):  # every face of the die, by the very rules the press uses
        press = rs.press("pc", "attack", "foe", state)
        hits += rs.resolve(press, state, Script(d20)).success
    assert chance.percent == hits * 5
    others = [b for b in rs.panel("pc", state).buttons if b.group != "attack"]
    assert not any(session._with_roll(b, "pc", state).roll for b in others)
