"""Land fights of the d20_dr ruleset with free movement (D-432): walking, range, cover, high
ground, foes who have to close in, the buttons and the view from above."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
from aigm_d20_dr import D20DR, with_rules_pack
from aigm_d20_dr.ground import Place, check, read
from aigm_d20_dr.landfight import Charts, _apart, outline
from aigm_d20_dr.sheet import Changes

from aigm.core import Entity, GameState, Scene
from aigm.dice import Dice, Roll
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.ruleset import Action, Foe, IntentError, Pick, Resolution, StoryOnly

SAMPLE = Path(__file__).resolve().parents[3] / "playtests" / "rules" / "d20_dr-sample"
# The sample pack: 20 feet a round, blows within 5 feet, reach weapons within 8.


def box(name: str, height: float, left: float, low: float, right: float, top: float) -> dict:
    shape = [[left, low], [right, low], [right, top], [left, top]]
    return {"name": name, "height": height, "shape": shape}


def logs(left: float, low: float, right: float, top: float) -> dict:
    return box("logs", 3, left, low, right, top)


def house(left: float, low: float, right: float, top: float) -> dict:
    return box("house", 15, left, low, right, top)


class Script(Dice):
    """Dice that show the given numbers in order, then fall back to seeded rolls."""

    def __init__(self, *values: int) -> None:
        super().__init__(0)
        self.values = list(values)

    def roll(
        self, count: int, sides: int, label: str = "", by: str | None = None
    ) -> tuple[int, ...]:
        if self.values:
            out = tuple(self.values.pop(0) for _ in range(count))
            self.log.append(Roll(label, sides, out))
            return out
        return super().roll(count, sides, label, by)


@pytest.fixture(scope="module")
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _state(rs: D20DR, hero, thug, *things: dict, slow=(), first="pcs", pc=None, foe=None) -> dict:
    """A fight between Hero and Thug, who stand where told on a field of 80 by 20 feet."""
    ground = {
        "size": [80, 20],
        "things": list(things),
        "slow": [{"name": s["name"], "shape": s["shape"]} for s in slow],
        "party": [[0, 0]],
        "foes": [[80, 20]],
    }
    base = {"kind": "character", **rs.new_character({"name": "Hero"}), "hp": 30, "max_hp": 30}
    thug_ = {"kind": "character", "name": "Thug", "hp": 20, "max_hp": 20, "armor": 0}
    at = {"pc": list(hero), "foe": list(thug)}
    return {
        "entities": {
            "pc": base | (pc or {}),
            "foe": thug_ | (foe or {}),
            "field": {"kind": "place", "name": "A field", "scale": "location", "ground": ground},
        },
        "party": ["pc"],
        "scene": {"location": "field", "present": ["pc", "foe"]},
        "fight": {"first": first, "round": 1, "foes": ["foe"], "place": "field", "at": at},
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
        elif delta.op == "remove":
            *way, last = delta.path.split(".")
            held = state["entities"][delta.target]
            for key in way:
                held = held[key]
            del held[last]
        else:
            assert delta.op == "set"
            state["entities"][delta.target][delta.path] = delta.value
    return state


FOES = (Foe("foe"),)
STRIKE = Action("attack", "pc", {"target": "foe"}, FOES)
GUN = {"weapon": "Hand cannon", "loaded": ["Hand cannon"], "items": {"shot": 3}}
CLUB = {"weapon": "Club"}
PISTOLEER = {"attacks": [{"name": "Hand cannon", "damage": "2d4", "gun": True}]}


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


def _foes_turn(rs, state, dice=None) -> tuple[dict, Resolution]:
    return _turn(rs, state, Action("end_turn", "pc", {}, FOES), dice or Dice(5))


def _buttons(rs, state) -> dict:
    return {b.id: b for b in rs.panel("pc", state).buttons}


def _dr(rs, state) -> int:
    return rs.resolve(STRIKE, state, Script(15, 2, 2)).details["test"]["dr"]


def _defence(rs, state) -> int:
    return _foes_turn(rs, state, Script(9))[1].details["attacks"][0]["defence"]["dr"]


# --- shots, cover and high ground -----------------------------------------------------------


def test_a_shot_beyond_the_range_is_refused_with_the_reason(rs):
    with pytest.raises(IntentError, match="Thug is 31 feet away: the Hand cannon reaches 30 feet"):
        rs.resolve(STRIKE, _state(rs, (0, 10), (31, 10), pc=GUN), Dice(1))
    assert rs.resolve(STRIKE, _state(rs, (0, 10), (30, 10), pc=GUN), Script(15, 2, 2)).success


def test_nobody_shoots_through_a_house(rs):
    walled = _state(rs, (0, 10), (25, 10), house(10, 5, 15, 15), pc=GUN)
    with pytest.raises(IntentError, match="no clear shot at Thug: something is in the way"):
        rs.resolve(STRIKE, walled, Dice(1))


@pytest.mark.parametrize(
    ("things", "dr"),
    [
        ([logs(20, 5, 22, 15)], 14),  # right in front of the target
        ([logs(20, 11, 22, 15)], 12),  # the shot passes beside them
        ([logs(15, 5, 17, 15)], 12),  # 8 feet in front of the target
        ([logs(1, 5, 3, 15)], 12),  # the shooter's own cover
        ([logs(24, 5, 28, 15)], 12),  # the target stands on them
        ([box("crate", 2, 20, 5, 22, 15)], 12),  # too low
    ],
)
def test_cover_is_something_low_close_beside_the_target(rs, things, dr):
    state = _state(rs, (0, 10), (25, 10), *things, pc=GUN)
    assert _dr(rs, state) == dr


def test_an_angled_thing_covers_from_where_it_really_stands(rs):
    slant = {"name": "logs", "height": 3, "shape": [[18, 4], [20, 2], [28, 10], [26, 12]]}
    assert _dr(rs, _state(rs, (10, 0), (22, 10), slant, pc=GUN)) == 12
    assert _dr(rs, _state(rs, (30, 0), (22, 10), slant, pc=GUN)) == 14


def test_what_the_shooter_stands_on_is_no_cover(rs):
    assert _dr(rs, _state(rs, (9, 10), (12, 10), logs(5, 5, 10, 15), pc=GUN)) == 12


def test_cover_helps_the_hero_against_shots_only(rs):
    wood = logs(3, 5, 4, 15)
    assert _defence(rs, _state(rs, (2, 10), (25, 10), wood, foe=PISTOLEER)) == 10
    assert _defence(rs, _state(rs, (2, 10), (6, 10), wood)) == 12


@pytest.mark.parametrize(
    ("hero", "thug", "hit", "defend"),
    [((9, 10), (13, 10), 10, 10), ((13, 10), (9, 10), 14, 14), ((20, 10), (24, 10), 12, 12)],
)
def test_high_ground_counts_both_ways_in_close_fighting(rs, hero, thug, hit, defend):
    state = _state(rs, hero, thug, logs(5, 5, 10, 15), pc=CLUB)
    assert _dr(rs, state) == hit
    assert _defence(rs, state) == defend


def test_height_changes_nothing_for_a_shot(rs):
    assert _dr(rs, _state(rs, (9, 10), (25, 10), logs(5, 5, 10, 15), pc=GUN)) == 12


def test_the_attack_button_says_what_is_needed_and_why(rs):
    def options(state: dict) -> tuple:
        return _buttons(rs, state)["attack"].options

    wood = logs(5, 5, 10, 15)
    behind = _state(rs, (0, 10), (12, 10), wood, pc={**GUN, "presence": 1})
    assert options(behind) == (("foe", "Thug: 13 or more, in cover behind the logs"),)
    club = {**CLUB, "strength": 0}
    up = _state(rs, (9, 10), (13, 10), wood, pc=club)
    assert options(up) == (("foe", "Thug: 10 or more, you stand higher"),)
    down = _state(rs, (20, 10), (9, 10), wood, pc=club)
    assert options(down) == (("foe", "Thug: 14 or more, Thug stands higher, walk 6 feet"),)
    row = rs.resolve(STRIKE, behind, Script(15, 2, 2)).details["slip"]
    assert ["Behind the logs", "DR +2"] in row


# --- the hero's attacks and walks ----------------------------------------------------------


def test_a_blow_walks_up_to_its_target_first(rs):
    state, told = _turn(rs, _state(rs, (0, 10), (24, 10), pc=CLUB), STRIKE, Script(15, 3))
    assert state["fight"]["at"]["pc"] == [19, 10] and state["entities"]["foe"]["hp"] == 17
    assert "Hero closes in on Thug." in told.details["notes"]
    with pytest.raises(IntentError, match="26 feet away, with 20 feet of movement left this turn"):
        rs.resolve(STRIKE, _state(rs, (0, 10), (26, 10), pc=CLUB), Dice(1))


def test_a_reach_weapon_strikes_farther_but_not_through_a_wall(rs):
    spear = {"weapon": "Spear"}
    state, _ = _turn(rs, _state(rs, (0, 10), (8, 10), pc=spear), STRIKE, Script(15))
    assert state["fight"]["at"]["pc"] == [0, 10]
    walled = _state(rs, (0, 10), (8, 10), house(3, 0, 5, 20), pc=spear)
    with pytest.raises(IntentError, match="can't get to Thug this turn"):
        rs.resolve(STRIKE, walled, Dice(1))


def test_code_decides_what_is_close_for_a_close_range_gun(rs):
    gun = {"weapon": "Scattergun", "loaded": ["Scattergun"]}
    lie = Action("attack", "pc", {"target": "foe", "close": True}, FOES)
    far = rs.resolve(lie, _state(rs, (0, 10), (14, 10), pc=gun), Script(15, 4))
    assert far.player_attack.damage == 4
    near = rs.resolve(STRIKE, _state(rs, (0, 10), (8, 10), pc=gun), Script(15, 9))
    assert near.player_attack.damage == 9  # its close d10


def test_spending_luck_keeps_the_walk(rs):
    state = _state(rs, (0, 10), (12, 10), pc={**CLUB, "luck": 1})
    missed = rs.resolve(STRIKE, state, Script(9))
    lucky = rs.choose(STRIKE, missed, Pick("luck", "dr"), state, Script(3))
    after = _apply(state, lucky)["fight"]
    assert lucky.success and after["at"]["pc"] == [7, 10] and after["moved"] == {"pc": 7}


def test_the_way_goes_round_a_house_and_a_foe_bars_it(rs):
    walled = _state(rs, (0, 10), (20, 10), house(8, 5, 12, 20), pc=CLUB)

    def spots(state: dict) -> dict:
        return rs.ground(Changes(state), state["fight"], ["pc"]).spots("pc", 60)

    found = spots(walled)
    assert 25 <= found[(20, 14)] <= 29 and (10, 10) not in found  # 20.4 feet as the crow flies
    corridor = _state(rs, (0, 1), (10, 1), house(0, 4, 70, 20))
    assert max(x for x, _ in spots(corridor)) < 10


def test_a_round_allows_so_much_walking_and_goes_on_until_the_attack(rs):
    state = _state(rs, (0, 10), (34, 10), pc=CLUB)
    shown = _buttons(rs, state)
    assert not shown["attack"].enabled
    assert shown["move_in"].options == (("foe", "Thug: ends 14 feet away"),)
    state, moved = _press(rs, state, "move_in", "foe")
    assert moved.details["attacks"] == [] and moved.summary.endswith("now 14 feet away")
    assert state["fight"]["round"] == 1 and state["clock"] == 0
    rows = {r.id: r.detail for r in rs.panel("pc", state).rows}
    assert rows == {"pc": "standing, 0 feet left to move", "foe": "standing, 14 feet away"}
    assert "no movement left" in _buttons(rs, state)["move_in"].reason
    with pytest.raises(IntentError, match="no movement left this turn"):
        rs.resolve(Action("move", "pc", {"toward": "foe"}, FOES), state, Dice(1))
    state, done = _press(rs, state, "end_turn")
    assert state["fight"]["round"] == 2 and state["clock"] == 1 and "moved" not in state["fight"]
    assert state["fight"]["at"]["foe"] == [25, 10] and len(done.details["attacks"]) == 1


def test_hard_ground_takes_double(rs):
    mud = box("mud", 0, 0, 0, 80, 20)
    state = _state(rs, (0, 10), (40, 10), slow=[mud], pc=CLUB)
    state, _ = _press(rs, state, "move_in", "foe")
    assert state["fight"]["at"]["pc"] == [10, 10] and state["fight"]["moved"] == {"pc": 20}


def test_take_cover_goes_to_the_nearest_spot_behind_something(rs):
    state = _state(rs, (0, 10), (40, 10), logs(10, 5, 12, 15), foe=PISTOLEER, pc=GUN)
    options = _buttons(rs, state)["cover"].options
    assert options == (("logs", "Behind the logs: 7 feet"),)
    state, told = _press(rs, state, "cover", "logs")
    assert told.summary == "Hero takes cover behind the logs"
    assert state["fight"]["at"]["pc"] == [7, 10]
    assert rs.panel("pc", state).rows[0].detail == "in cover, 13 feet left to move"
    again = _buttons(rs, state)["cover"]
    assert not again.enabled and again.reason == "Nothing more that gives cover is within 13 feet."
    typed = Action("move", "pc", {"behind": "The logs"}, FOES)
    with pytest.raises(IntentError, match="already behind the logs"):
        rs.resolve(typed, state, Dice(1))


def test_climbing_is_hard_ground_and_a_house_is_not_climbed(rs):
    state = _state(rs, (0, 10), (30, 10), logs(5, 5, 10, 15), house(12, 5, 20, 15))
    assert _buttons(rs, state)["climb"].options == (("logs", "Onto the logs: 6 feet"),)
    with pytest.raises(IntentError, match="can't climb onto the house"):
        rs.resolve(Action("move", "pc", {"onto": "house"}, FOES), state, Dice(1))
    state, _ = _press(rs, state, "climb", "logs")
    assert rs.panel("pc", state).rows[0].detail.startswith("on the logs, ")


def test_a_things_name_works_however_the_pack_writes_it(rs):
    barrels = {**logs(10, 5, 12, 15), "name": "The Rum barrels"}
    state = _state(rs, (0, 10), (40, 10), barrels, foe=PISTOLEER)
    for button in ("cover", "climb"):
        (option,) = _buttons(rs, state)[button].options
        moved, _ = _press(rs, state, button, option[0])
        assert moved["fight"]["at"]["pc"] != [0, 10]


def test_who_gets_up_right_beside_a_foe_can_walk_away(rs):
    for thug in ((40, 10), (41, 10)):
        state = _state(rs, (40, 10), thug)
        state, _ = _press(rs, state, "move_away")
        assert abs(state["fight"]["at"]["pc"][0] - 40) >= 19


def test_nobody_walks_through_a_foe_they_got_up_beside(rs):
    walls = house(0, 0, 80, 6), house(0, 14, 70, 20)
    state = _state(rs, (20, 10), (21, 10), *walls)
    state["entities"]["field"]["ground"]["party"] = [[1, 10]]
    ground = rs.ground(Changes(state), state["fight"], ["pc"])
    found = ground.spots("pc", 20)
    assert (21, 10) not in found and found.get((26, 10), 99) > 6.5  # round, not through


def test_pieces_that_would_cover_each_other_are_drawn_apart() -> None:
    drawn = _apart([(10, 10), (12, 10), (40, 10), (40, 10)], 7)
    for i, a in enumerate(drawn):
        for b in drawn[:i]:
            assert max(abs(a[0] - b[0]), abs(a[1] - b[1])) > 6.9


def test_a_thin_thing_is_hard_to_cross_wherever_it_stands(rs):
    for left in (20.0, 20.4, 20.5):
        state = _state(rs, (15, 10), (60, 10), logs(left, 0, left + 0.3, 20))
        ground = rs.ground(Changes(state), state["fight"], ["pc"])
        assert ground.spots("pc", 20)[(25, 10)] >= 11
    slant = {"name": "fence", "height": 3, "shape": [[15, 20], [35, 0], [35.2, 0], [15.2, 20]]}
    state = _state(rs, (20, 5), (60, 10), slant)
    ground = rs.ground(Changes(state), state["fight"], ["pc"])
    assert ground.spots("pc", 20)[(30, 15)] >= 16  # 14.1 on open ground


def test_nobody_squeezes_between_two_corners_that_touch(rs):
    pinch = house(0, 11, 10, 20), house(11, 0, 80, 10)
    state = _state(rs, (5, 5), (40, 15), *pinch)
    state["entities"]["field"]["ground"]["foes"] = [[40, 15]]
    ground = rs.ground(Changes(state), state["fight"], ["pc"])
    assert (12, 12) not in ground.spots("pc", 60)


def test_the_higher_of_two_things_counts(rs):
    rug = box("rug", 0.2, 6, 6, 9, 9)
    assert _dr(rs, _state(rs, (8, 8), (12, 8), logs(5, 5, 10, 15), rug, pc=CLUB)) == 10


def test_a_defence_choice_is_offered_with_the_ground_counted(rs):
    # A 9 misses DR 12, but on the logs the DR is 10; the 1 of the wound die is never asked for.
    high = _state(rs, (9, 10), (13, 10), logs(5, 5, 10, 15), pc={"luck": 2, "agility": 0})
    flat = _state(rs, (9, 10), (13, 10), pc={"luck": 2, "agility": 0})
    turn = Action("end_turn", "pc", {}, FOES)

    def asked(state: dict) -> bool:
        mine = rs.resolve(turn, state, Dice(0))
        return bool(rs.defence_choices(turn, mine, state, Script(11), "after"))

    assert asked(flat) and not asked(high)


def test_moving_away_gets_as_far_as_the_walk_goes(rs):
    state, _ = _press(rs, _state(rs, (40, 10), (44, 10)), "move_away")
    assert state["fight"]["at"]["pc"][0] <= 21
    cornered = _buttons(rs, _state(rs, (0, 0), (30, 20)))["move_away"]
    assert not cornered.enabled and cornered.reason == "Nowhere is farther from the foes."


def test_foes_who_go_first_act_once_a_round_however_often_the_hero_moves(rs):
    state = _state(rs, (20, 10), (24, 10), first="foes")
    state, first = _press(rs, state, "move_away")
    assert len(first.details["attacks"]) == 1 and state["fight"]["foes_done"]
    state, last = _press(rs, state, "end_turn")
    assert last.details["attacks"] == [] and state["fight"]["round"] == 2
    _, again = _press(rs, state, "end_turn")
    assert len(again.details["attacks"]) == 1


def test_a_refusal_after_the_foes_went_first_leaves_the_round_going(rs):
    state = _state(rs, (0, 10), (60, 10), first="foes")
    refused = Resolution(True, "", details={"refused": True})
    after = rs.resolve_attacks(Action("freeform", "pc", foes=FOES), refused, state, Dice(1))
    assert _apply(state, after)["fight"]["round"] == 1 and "attacks" in after.details


def test_who_is_held_can_strike_but_not_walk(rs):
    held = {"conditions": ["entangled"], "weapon": "Club"}
    state = _state(rs, (0, 10), (12, 10), pc=held)
    with pytest.raises(IntentError, match="Hero is entangled and can't move"):
        rs.resolve(Action("move", "pc", {"toward": "foe"}, FOES), state, Dice(1))
    with pytest.raises(IntentError, match="out of reach, and Hero is entangled"):
        rs.resolve(STRIKE, state, Dice(1))
    assert "entangled" in _buttons(rs, state)["move_in"].reason
    assert rs.panel("pc", state).rows[0].detail == "entangled"
    assert _buttons(rs, _state(rs, (0, 10), (4, 10), pc=held))["attack"].enabled


def test_moving_is_story_without_a_fight_and_plain_where_nothing_is_measured(rs):
    state = _state(rs, (0, 10), (60, 10))
    del state["entities"]["field"]["ground"]
    assert rs.resolve(Action("move", "pc", {}, FOES), state, Dice(1)).deltas == []
    assert set(_buttons(rs, state)) == {"attack"}
    state["fight"] = None
    with pytest.raises(StoryOnly):
        rs.resolve(Action("move", "pc", {}), state, Dice(1))


# --- the foes -----------------------------------------------------------------------------


def test_a_foe_out_of_reach_closes_in_before_it_strikes(rs):
    state, far = _foes_turn(rs, _state(rs, (0, 10), (40, 10)))
    assert far.details["attacks"] == [] and state["fight"]["at"]["foe"] == [20, 10]
    assert far.details["notes"] == ["Thug moves closer to Hero, now 20 feet away."]
    state, near = _foes_turn(rs, state)
    assert state["fight"]["at"]["foe"] == [5, 10] and len(near.details["attacks"]) == 1
    assert near.details["notes"][0] == "Thug closes in on Hero."


def test_a_foe_walks_round_a_house_to_get_at_the_hero(rs):
    state = _state(rs, (0, 15), (30, 15), house(12, 5, 18, 20))
    for _ in range(3):
        state, told = _foes_turn(rs, state)
    assert told.details["attacks"]


def test_a_foe_shoots_from_where_it_sees_and_its_gun_reaches(rs):
    state, told = _foes_turn(rs, _state(rs, (0, 10), (40, 10), foe=PISTOLEER))
    assert state["fight"]["at"]["foe"] == [30, 10] and len(told.details["attacks"]) == 1
    assert told.details["notes"][0] == "Thug moves into range of Hero, 30 feet away."
    hidden = _state(rs, (0, 15), (20, 15), house(8, 8, 12, 20), foe=PISTOLEER)
    state, told = _foes_turn(rs, hidden)
    assert told.details["attacks"] and state["fight"]["at"]["foe"] != [20, 15]


def test_a_foe_picks_only_attacks_that_get_there(rs):
    beast = {
        "attacks": [
            {"name": "Bite", "damage": "d8"},
            {"name": "Lash", "damage": "d4", "range": 12},
        ],
        "per_round": 2,
        "conditions": ["entangled"],  # so it can't close in
    }
    _, told = _foes_turn(rs, _state(rs, (0, 10), (12, 10), foe=beast))
    assert [row["with"] for row in told.details["attacks"]] == ["Lash", "Lash"]


def test_a_foe_goes_for_someone_it_can_reach(rs):
    state = _state(rs, (0, 10), (40, 10))
    state["entities"]["mate"] = {**state["entities"]["pc"], "name": "Mate"}
    state["party"].append("mate")
    state["scene"]["present"].append("mate")
    state["fight"]["at"]["mate"] = [30, 10]
    _, told = _foes_turn(rs, state)
    assert told.details["attacks"][0]["target"] == "Mate"


def test_no_free_blow_at_a_foe_out_of_reach(rs):
    _, told = _foes_turn(rs, _state(rs, (0, 10), (16, 10), pc=CLUB, foe=PISTOLEER), Script(20))
    assert not any("strikes back" in n for n in told.details.get("notes", []))
    _, told = _foes_turn(rs, _state(rs, (0, 10), (4, 10), pc=CLUB), Script(20, 15, 3))
    assert any("strikes back" in n for n in told.details["notes"])


# --- the whole fight, the view and the packs -------------------------------------------------


def _play(rs, seed: int) -> tuple[dict, list]:
    state = _state(rs, (0, 0), (0, 0), house(30, 5, 40, 20), logs(50, 2, 55, 8), pc=CLUB)
    state["fight"] = None
    dice = Dice(seed)
    state = _apply(
        state, rs.resolve_attacks(Action("freeform", "pc", foes=FOES), None, state, dice, "before")
    )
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
    for seed in (1, 2):
        end, told = _play(rs, seed)
        assert (end, told) == _play(rs, seed)
        assert end["fight"] is None or end["entities"]["pc"].get("dead") or len(told[0]) > 3
        assert told[0][0]["at"].keys() == {"pc", "foe"}


def test_the_view_shows_who_stands_where_and_the_walk(rs):
    state = _state(rs, (10, 10), (30, 10), logs(20, 5, 22, 15), house(40, 0, 60, 20))
    board = Charts(rs).board(GameState.from_json(state))
    data = board.data
    assert data.grid == "free" and (data.width, data.height) == (80, 20)
    assert [(p.mark, p.party, p.at, p.current) for p in data.pieces] == [
        ("H", True, (10, 10), True),
        ("T", False, (30, 10), False),
    ]
    assert [(a.name, a.kind) for a in data.areas] == [
        ("Logs", "low"),
        ("House", "wall"),
        ("", "reach"),
    ]
    assert data.scale == (10, "10 feet") and data.legend[-1][1] == "Hero can walk here this turn"
    assert "Thug: standing, 20 feet away" in board.svg
    told = Charts(rs).board_text(GameState.from_json(state))
    assert "logs: gives cover, can be climbed" in told and "Thug (foe): standing" in told
    state["fight"]["moved"] = {"pc": 20}
    spent = Charts(rs).board(GameState.from_json(state)).data
    assert all(a.kind != "reach" for a in spent.areas) and dict(spent.legend).keys() >= {"low"}


def test_names_in_the_view_are_escaped_and_marks_differ(rs):
    state = _state(rs, (10, 10), (30, 10), foe={"name": "H<b>"})
    board = Charts(rs).board(GameState.from_json(state))
    assert "<b>" not in board.svg and [p.mark for p in board.data.pieces] == ["H1", "H2"]


def test_an_outline_goes_round_the_spots_and_their_holes() -> None:
    hole = {(x, y) for x in range(3, 6) for y in range(3, 6)}
    ring = {(x, y) for x in range(9) for y in range(9)} - hole
    assert sorted(outline(ring)) == [
        ((-0.5, -0.5), (8.5, -0.5), (8.5, 8.5), (-0.5, 8.5)),
        ((2.5, 2.5), (2.5, 5.5), (5.5, 5.5), (5.5, 2.5)),
    ]
    stairs = {(x, y) for x in range(20) for y in range(x + 1)}
    assert len(outline(stairs)[0]) <= 5


def test_packs_are_checked(rs):
    assert read({}) is None
    with pytest.raises(ValueError, match="movement.slow"):
        read({"movement": {"round": 30, "melee": 5, "reach": 10, "slow": 0}})
    field = {"size": [20, 20], "party": [[1, 1]], "foes": [[19, 19]]}
    assert check(field) == (field, [])
    for change, why in (
        ({"foes": []}, "both sides"),
        ({"things": [house(0, 0, 5, 5)]}, "nobody can stand at"),
        ({"size": [20]}, "misspells"),
        ({"things": [{"name": "logs", "height": 3, "shape": [[1, 1], [2, 2]]}]}, "three corners"),
    ):
        value, reasons = check({**field, **change})
        assert value is None and why in reasons[0]
    assert Place.from_json(field).open((20, 20))


def test_the_pipeline_plays_a_land_fight_with_buttons(rs):
    fight = _state(rs, (0, 0), (0, 0), logs(20, 5, 22, 15))
    state = GameState(scene=Scene("field", ["pc", "foe"]))
    for eid, kind in (("field", "place"), ("pc", "character"), ("foe", "character")):
        attrs = {k: v for k, v in fight["entities"][eid].items() if k != "kind"}
        state.add(Entity(eid, kind, attrs))
    state.party = ["pc"]
    usage = Usage(0, 0, 0.0)
    story = FakeProvider([Completion("Steel rings.", usage)] * 9)
    opening = Completion('{"kind": "freeform", "foes": [{"id": "foe"}]}', usage)
    providers = Providers(
        FakeProvider([opening]), story, FakeProvider([Completion('{"deltas":[]}', usage)] * 9)
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(rs, providers, memory, TurnPrompts.load(), "pc")
        state = pipeline.run("The thug charges!", state, 4).state
        assert state.fight["place"] == "field" and state.fight["round"] == 2
        move = rs.press("pc", "move_in", "foe", state.to_json())
        result = pipeline.run("Move closer", state, 2, pressed=move)
        assert result.state.fight["at"]["pc"] != state.fight["at"]["pc"]
        assert result.state.fight["round"] == state.fight["round"]
    told = "".join(str(m["content"]) for call in story.calls for m in call.messages)
    assert "distances in feet" in told and '"shape"' not in told
