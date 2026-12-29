"""Companions, crew, their five orders and the foes' aims in land fights of the d20_dr
ruleset (D-432, issue #1396)."""

from __future__ import annotations

import copy
import time
from dataclasses import replace

import pytest
from aigm_d20_dr import D20DR, with_rules_pack
from aigm_d20_dr.ground import read
from aigm_d20_dr.landfight import Charts
from aigm_d20_dr.sheet import Changes
from test_d20_dr_ground import (
    CLUB,
    GUN,
    PISTOLEER,
    SAMPLE,
    Script,
    _apply,
    _buttons,
    _press,
    _state,
    _turn,
    house,
    logs,
)

from aigm.core import Entity, GameState, Scene
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.ruleset import Action, Foe, IntentError, StoryOnly, UnknownTargetError

BOND = {"approves": "wit", "disapproves": "theft", "goal": "home", "agreed_by": "pc", "step": 0}
BRIN = {"kind": "character", "name": "Brin", "companion": True, "companionship": BOND}
BRIN |= {"hp": 30, "max_hp": 30, "armor": 0, "weapon": "Club"}
HAND = {"kind": "character", "name": "Odo", "hp": 9, "max_hp": 9, "armor": 0, "hand_of": "sloop"}
HAND |= {"attacks": [{"name": "Knife", "damage": "d4"}]}


@pytest.fixture(scope="module")
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _with(state: dict, foes: dict | None = None, **allies: tuple[dict, tuple[int, int]]) -> dict:
    """The fight with more foes and with allies, each where told."""
    for eid, (who, at) in {**(foes or {}), **allies}.items():
        state["entities"][eid] = copy.deepcopy(who)
        state["fight"]["at"][eid] = list(at)
        state["scene"]["present"].append(eid)
    state["fight"]["foes"] += list(foes or {})
    state["fight"]["allies"] = list(allies)
    return state


def _end(rs, state, dice=None):
    return _press(rs, state, "end_turn", None, dice or Dice(5))


def _rows(rs, state) -> dict:
    return {r.id: r.detail for r in rs.panel("pc", state).rows}


def _at(state: dict, eid: str) -> tuple[int, int]:
    x, y = state["fight"]["at"][eid]
    return x, y


def _far(state: dict, a: str, b: str) -> float:
    (ax, ay), (bx, by) = _at(state, a), _at(state, b)
    return ((ax - bx) ** 2 + (ay - by) ** 2) ** 0.5


# --- fighting by themselves -----------------------------------------------------------------


def test_a_companion_walks_up_and_strikes_with_dice_thrown_by_code(rs):
    state = _with(_state(rs, (0, 0), (30, 10)), brin=(BRIN, (12, 10)))
    dice = Script(15, 3, 1, 1)
    state, told = _end(rs, state, dice)
    (blow, *_) = told.details["blows"]
    assert blow["side"] == "ours" and blow["by"] == "Brin" and blow["hit"] and blow["damage"] == 3
    assert state["entities"]["foe"]["hp"] == 17 and _far(state, "brin", "foe") <= 5
    assert "Brin attacks Thug and hits for 3." in rs.narration_brief(told)


def test_no_dice_are_thrown_for_the_hero_by_an_ally_or_an_order(rs):
    state = _with(_state(rs, (0, 0), (30, 10)), brin=(BRIN, (22, 10)), odo=(HAND, (30, 16)))
    dice = Dice(4)
    state, _ = _press(rs, state, "order_everyone", "attack:foe", dice)
    assert dice.log == []
    _end(rs, state, dice)
    assert dice.log and not [r for r in dice.log if r.label.startswith("Hero")]


def test_a_foe_goes_for_the_nearest_on_the_partys_side(rs):
    state = _with(_state(rs, (0, 10), (30, 10)), brin=(BRIN | {"weapon": "Club"}, (20, 10)))
    state, told = _end(rs, state, Script(2, 2))
    assert [b["target"] for b in told.details["blows"] if b["side"] == "theirs"] == ["Brin"]
    assert told.details["attacks"] == []
    near = _with(_state(rs, (24, 10), (30, 10)), brin=(BRIN, (0, 0)))
    assert len(_end(rs, near)[1].details["attacks"]) == 1


def test_an_empty_gun_is_reloaded_and_one_without_shot_is_put_away(rs):
    gunner = {**BRIN, **GUN, "loaded": []}
    state = _with(_state(rs, (0, 0), (30, 10)), brin=(gunner, (10, 10)))
    for n in (1, 2):  # the foe's blows land, or Brin would fire back
        state, told = _end(rs, state, Script(2, 1))
        assert not [b for b in told.details["blows"] if b["by"] == "Brin"]
        assert "reload" in " ".join(told.details["notes"]) or n == 2
    assert state["entities"]["brin"]["loaded"] == ["Hand cannon"]
    state, told = _end(rs, state)
    assert [b for b in told.details["blows"] if b["by"] == "Brin"]
    dry = {**BRIN, **GUN, "loaded": [], "items": {"Club": 1}}
    state = _with(_state(rs, (0, 0), (30, 10)), brin=(dry, (10, 10)))
    assert _end(rs, state)[0]["entities"]["brin"]["weapon"] == "Club"
    bare = {**dry, "items": {}}
    state = _with(_state(rs, (0, 0), (30, 10)), brin=(bare, (10, 10)))
    after = _end(rs, state)[0]["entities"]["brin"]
    assert after["weapon"] is None and after["items"] == {"Hand cannon": 1}


def test_a_shooter_backs_off_and_takes_cover(rs):
    gunner = {**BRIN, **GUN}
    state = _with(_state(rs, (0, 0), (40, 10)), brin=(gunner, (36, 10)))
    state, told = _end(rs, state)
    assert _far(state, "brin", "foe") > 3 and [b["by"] for b in told.details["blows"]][0] == "Brin"
    open_ = _with(_state(rs, (0, 0), (40, 10), logs(20, 5, 22, 15)), brin=(gunner, (14, 10)))
    open_["entities"]["foe"] |= {"hp": 90, "max_hp": 90, **PISTOLEER}
    ground = rs.ground(Changes(open_ := _end(rs, open_)[0]), open_["fight"], ["pc"])
    assert ground.posture("brin", "pc") == "in cover"


def test_who_has_carried_out_another_order_this_round_does_not_act_again(rs):
    state = _with(_state(rs, (0, 0), (30, 10)), brin=(BRIN | {"order_round": 1}, (24, 10)))
    state, told = _end(rs, state)
    assert not [b for b in told.details.get("blows", ()) if b["by"] == "Brin"]
    assert [b for b in _end(rs, state)[1].details["blows"] if b["by"] == "Brin"]


# --- the five orders ------------------------------------------------------------------------


def test_attack_goes_for_the_one_named(rs):
    tom = {"kind": "character", "name": "Tom", "hp": 20, "max_hp": 20, "armor": 0}
    state = _state(rs, (0, 0), (24, 4))
    state = _with(state, {"tom": (tom, (30, 16))}, brin=(BRIN, (18, 10)))
    assert _rows(rs, state)["brin"].startswith("fights freely")
    free = _end(rs, state)[1].details["blows"]
    assert free[0]["target"] == "Thug"
    state, given = _press(rs, state, "order_brin", "attack:tom")
    assert _rows(rs, state)["brin"].startswith("attacks Tom")
    assert given.details["cards"] == [
        {"title": "Order", "outcome": "Brin attacks Tom. Hero can still act."}
    ]
    assert _end(rs, state)[1].details["blows"][0]["target"] == "Tom"


def test_attack_passes_by_a_nearer_foe(rs):
    tom = {"kind": "character", "name": "Tom", "hp": 20, "max_hp": 20, "armor": 0}
    state = _with(_state(rs, (0, 0), (14, 10)), {"tom": (tom, (90, 10))}, brin=(BRIN, (10, 10)))
    state, _ = _press(rs, state, "order_brin", "attack:tom")
    before = _far(state, "brin", "tom")
    state, told = _end(rs, state)
    assert not [b for b in told.details.get("blows") or () if b["by"] == "Brin"]
    assert _far(state, "brin", "tom") < before - 15


def test_a_condition_that_gives_two_attacks_gives_an_ally_both(rs):
    frantic = {**BRIN, "conditions": ["frantic"]}
    state = _with(_state(rs, (0, 0), (14, 10)), brin=(frantic, (10, 10)))
    told = _end(rs, state, Script(19, 2, 18, 3))[1]
    ours = [b for b in told.details["blows"] if b["side"] == "ours"]
    assert [(b["hit"], b["hp"][:2]) for b in ours] == [(True, [20, 18]), (True, [18, 15])]
    fumbled = _end(rs, state, Script(1, 1, 1, 1, 1, 1))[1].details["blows"]
    assert len([b for b in fumbled if b["side"] == "ours"]) == 1


def test_an_attack_order_ends_with_its_foe(rs):
    tom = {"kind": "character", "name": "Tom", "hp": 1, "max_hp": 20, "armor": 0}
    state = _with(_state(rs, (0, 0), (70, 4)), {"tom": (tom, (24, 10))}, brin=(BRIN, (18, 10)))
    state, _ = _press(rs, state, "order_brin", "attack:tom")
    state, _ = _end(rs, state, Script(15, 4))
    state, _ = _end(rs, state)
    assert _rows(rs, state)["brin"].startswith("fights freely")


def test_hold_stays_at_the_spot_and_strikes_who_comes_near(rs):
    far = _with(_state(rs, (0, 0), (79, 10)), brin=(BRIN, (20, 10)))
    far["entities"]["foe"] |= PISTOLEER
    far, _ = _press(rs, far, "order_brin", "hold")
    for _ in range(2):
        far, told = _end(rs, far)
    assert _at(far, "brin") == (20, 10) and "holds here" in _rows(rs, far)["brin"]
    near = _with(_state(rs, (0, 0), (28, 10)), brin=(BRIN, (20, 10)))
    near, _ = _press(rs, near, "order_brin", "hold")
    near, told = _end(rs, near)
    assert told.details["blows"][0]["by"] == "Brin"
    x, y = _at(near, "brin")
    assert (x - 20) ** 2 + (y - 10) ** 2 <= 25


def test_protect_follows_the_hero_who_gave_it(rs):
    state = _with(_state(rs, (0, 10), (70, 10)), brin=(BRIN, (30, 10)))
    state["entities"]["foe"] |= PISTOLEER
    state, _ = _press(rs, state, "order_brin", "protect")
    assert _rows(rs, state)["brin"].startswith("protects Hero")
    for _ in range(2):
        state, _ = _end(rs, state)
    assert _far(state, "brin", "pc") <= 5


def test_keep_your_distance_and_fall_back_get_away(rs):
    for order in ("keep_distance", "fall_back"):
        state = _with(_state(rs, (0, 0), (24, 10)), brin=(BRIN, (28, 10)))
        state, _ = _press(rs, state, "order_brin", order)
        state, told = _end(rs, state)
        assert not [b for b in told.details.get("blows", ()) if b["by"] == "Brin"]
        assert _at(state, "brin")[0] >= 34


def test_who_falls_back_into_a_corner_fights(rs):
    walls = house(0, 0, 80, 8), house(0, 12, 80, 20)
    state = _with(_state(rs, (40, 10), (3, 10), *walls), brin=(BRIN, (0, 10)))
    state["entities"]["field"]["ground"] |= {"party": [[1, 10]], "foes": [[79, 10]]}
    state, _ = _press(rs, state, "order_brin", "fall_back")
    assert _end(rs, state)[1].details["blows"][0]["by"] == "Brin"


def test_a_hero_gives_one_order_a_round_and_it_costs_nothing(rs):
    state = _with(_state(rs, (0, 0), (40, 10)), brin=(BRIN, (6, 10)), odo=(HAND, (6, 14)))
    shown = _buttons(rs, state)
    assert [k for k in shown if k.startswith("order_")] == [
        "order_everyone",
        "order_brin",
        "order_odo",
    ]
    assert shown["order_brin"].group == "order" and len(shown["order_brin"].options) == 5
    state, given = _press(rs, state, "order_everyone", "hold")
    assert given.summary == "Hero orders: Brin and Odo hold here"
    assert state["fight"]["round"] == 1 and state["clock"] == 0
    assert "attack" in _buttons(rs, state) and _buttons(rs, state)["move_in"].enabled
    shut = [b for k, b in _buttons(rs, state).items() if k.startswith("order_")]
    assert [b.enabled for b in shut] == [False] and "The next can be given" in shut[0].reason
    with pytest.raises(IntentError, match="has given this round's order"):
        rs.resolve(Action("order", "pc", {"to": "crew", "order": "hold"}), state, Dice(1))
    state, _ = _end(rs, state)
    assert _buttons(rs, state)["order_everyone"].enabled
    assert _rows(rs, state)["odo"].startswith("holds here")  # until a new one


def test_a_typed_order_is_checked(rs):
    state = _with(_state(rs, (0, 0), (40, 10)), brin=(BRIN, (6, 10)), odo=(HAND, (6, 14)))

    def order(actor: str = "pc", **params):
        return rs.resolve(Action("order", actor, params), state, Dice(1))

    assert order(to="crew", order="hold").summary == "Hero orders: Odo holds here"
    assert (
        order(to="brin", order="attack", target="foe").summary == "Hero orders: Brin attacks Thug"
    )
    # The model named the one who gets it as the actor.
    assert (
        order("brin", to="everyone", order="protect").summary == "Hero orders: Brin protects Hero"
    )
    for bad in ({"to": "brin", "order": "dance"}, {"to": "foe", "order": "hold"}):
        with pytest.raises(IntentError):
            order(**bad)
    with pytest.raises(UnknownTargetError):
        order(to="brin", order="attack", target="odo")
    state["fight"] = None
    with pytest.raises(StoryOnly):
        order(to="brin", order="hold")


def test_a_companion_who_refuses_stays_out_of_it(rs):
    sulky = BRIN | {"companionship": BOND | {"step": 3}}
    state = _with(_state(rs, (0, 0), (30, 10)), brin=(sulky, (6, 10)))
    state["fight"] = None
    start = Action("freeform", "pc", foes=(Foe("foe"),))
    told = rs.resolve_attacks(start, None, state, Dice(2), "before")
    state = _apply(state, told)
    assert "allies" not in state["fight"] and "brin" not in state["fight"]["at"]
    why = "they dislike what the party has done"
    cards = [(c.title, c.outcome) for c in rs.roll_cards(told)]
    assert ("Brin refuses to fight", why) in cards
    button = _buttons(rs, state)["order_brin"]
    assert not button.enabled and button.reason == f"Brin refuses to fight: {why}"
    assert _rows(rs, state)["brin"] == "refuses to fight"
    with pytest.raises(IntentError, match="Brin refuses to fight"):
        rs.resolve(Action("order", "pc", {"to": "brin", "order": "hold"}), state, Dice(1))


# --- the crew -------------------------------------------------------------------------------


def _ashore(rs, count: int) -> dict:
    ship = {"type": next(iter(rs.pack.ships)), "crew": 4, "ashore": count}
    state = _state(rs, (0, 0), (0, 0), pc={"own_ship": "sloop"})
    state["entities"]["sloop"] = {"kind": "place", "name": "The Gull", "ship": ship}
    return state | {"fight": None}


def test_the_crew_ashore_join_the_fight_and_leave_it_with_their_dead(rs):
    state = _ashore(rs, 2)
    start = Action("freeform", "pc", foes=(Foe("foe"),))
    first = rs.resolve_attacks(start, None, state, Dice(3), "before")
    made = {d.target: dict(d.value) for d in first.deltas if d.op == "create"}
    assert {m["name"] for m in made.values()} == {"Deckhand 1", "Deckhand 2"}
    for delta in first.deltas:
        if delta.op == "create":
            state["entities"][delta.target] = dict(delta.value)
        elif delta.target == "@fight":
            state["fight"] = delta.value
        elif delta.op == "set":
            state["entities"][delta.target][delta.path] = delta.value
    assert state["fight"]["allies"] == ["deckhand-1", "deckhand-2"]
    assert all(state["entities"][e]["hp"] >= 1 for e in made)
    state["entities"]["deckhand-1"] |= {"dead": True, "hp": 0}
    state["entities"]["foe"]["hp"] = 0
    after = rs.resolve_attacks(Action("end_turn", "pc", {}, (Foe("foe"),)), None, state, Dice(3))
    assert {d.target for d in after.deltas if d.op == "remove"} == set(made)
    ship = [d.value for d in after.deltas if d.target == "sloop"][-1]
    assert (ship["crew"], ship["ashore"]) == (3, 1)
    assert "The Gull lost 1 of her crew: 3 left." in after.details["notes"]


def test_the_party_takes_crew_ashore_from_its_own_ship(rs):
    state = _ashore(rs, 0)
    ashore = Action("landing_party", "pc", {"count": 2})
    with pytest.raises(IntentError, match="not aboard"):
        rs.resolve(ashore, state, Dice(1))
    state["scene"]["location"] = "sloop"
    done = rs.resolve(ashore, state, Dice(1))
    assert done.deltas[-1].value["ashore"] == 2 and "2 of The Gull's crew" in done.summary
    with pytest.raises(IntentError, match="at most 4"):
        rs.resolve(Action("landing_party", "pc", {"count": 9}), state, Dice(1))


def test_the_pack_may_name_the_crews_sheets(rs):
    row = {"round": 30, "melee": 5, "reach": 10, "slow": 2, "crew": ["thug"]}
    assert read({"movement": row, "foes": {"thug": {}}}).crew == ("thug",)
    with pytest.raises(ValueError, match="movement.crew"):
        read({"movement": row})


def test_the_crew_fall_back_while_every_hero_is_down(rs):
    state = _with(_state(rs, (0, 0), (30, 10)), odo=(HAND, (34, 10)))
    state["entities"]["pc"] |= {"out_until": 99}
    state, told = _end(rs, state)
    assert not [b for b in told.details.get("blows", ()) if b["by"] == "Odo"]


# --- the foes' aims -------------------------------------------------------------------------


def test_a_foe_with_a_gun_keeps_its_distance(rs):
    state = _state(rs, (20, 10), (26, 10), foe=PISTOLEER)
    state, told = _end(rs, state)
    assert _far(state, "pc", "foe") >= 10 and len(told.details["attacks"]) == 1


def test_a_foe_stays_by_its_leader(rs):
    boss = {"kind": "character", "name": "Boss", "hp": 20, "max_hp": 20, "armor": 0}
    boss |= {"leader": True, **PISTOLEER}
    state = _with(_state(rs, (0, 10), (58, 10)), {"boss": (boss, (60, 10))})
    state, told = _end(rs, state)
    assert _far(state, "foe", "boss") <= 5 and "Thug stays by Boss." in told.details["notes"]


def test_a_foe_who_loses_heart_runs_and_can_be_caught(rs):
    foe = {"hp": 1, "morale": 2, "attacks": [{"name": "Knife", "damage": "d4"}]}
    other = {"kind": "character", "name": "Tom", "hp": 20, "max_hp": 20, "armor": 0}
    state = _with(_state(rs, (10, 10), (14, 10), foe=foe, pc=CLUB), {"tom": (other, (70, 10))})
    state["entities"]["foe"]["hp"] = 1
    state["fight"]["aims"] = {"foe": {"aim": "fall_back"}, "tom": {"aim": "close_in"}}
    state, told = _end(rs, state)
    assert _rows(rs, state)["foe"].startswith("running away, ")
    assert told.details["attacks"] == []
    gone, told = _end(rs, copy.deepcopy(state))
    assert gone["entities"]["foe"]["fled"] and "Thug gets away." in told.details["notes"]
    caught = copy.deepcopy(state)
    x, y = _at(caught, "foe")
    caught["fight"]["at"]["pc"] = [x - 4, y]
    assert not _end(rs, caught)[0]["entities"]["foe"].get("fled")


def test_the_fight_is_over_when_every_foe_left_runs(rs):
    state = _state(rs, (0, 10), (30, 10), foe={"hp": 3, "max_hp": 20, "morale": 2})
    for seed in range(20):
        after, told = _end(rs, copy.deepcopy(state), Dice(seed))
        if after["entities"]["foe"].get("fled"):
            assert after["fight"] is None
            return
    raise AssertionError("nobody ever fled")


# --- what the player sees, and the whole ----------------------------------------------------


def test_the_blows_of_a_side_are_one_card_with_each_throw_in_it(rs):
    state = _with(_state(rs, (0, 0), (30, 10)), brin=(BRIN, (24, 10)), odo=(HAND, (30, 16)))
    _, told = _end(rs, state, Script(15, 3, 2))
    cards = {c.title: c for c in rs.roll_cards(told)}
    ours = cards["Your side"]
    assert ours.outcome == "1 of 2 blows hit" and not ours.dice
    assert [(p.label, p.total) for p in ours.parts] == [
        ("Brin → Thug", "Hit, 3 damage"),
        ("Odo → Thug", "Miss"),
    ]
    assert [(h.name, h.before, h.after) for h in ours.health] == [("Thug", 20, 17)]
    assert cards["Foes against your side"].outcome.startswith("1 blow, ")


def test_allies_are_diamonds_in_the_view(rs):
    state = _with(_state(rs, (0, 0), (30, 10)), brin=(BRIN, (24, 10)), odo=(HAND, (30, 16)))
    charts, held = Charts(rs), GameState.from_json(state)
    board = charts.board(held)
    helpers = [p.id for p in board.data.pieces if p.helper]
    assert helpers == ["brin", "odo"] and ("helper", "companions and crew") in board.data.legend
    assert "Brin (brin): an ally, fights freely" in charts.board_text(held)


def _big(rs) -> tuple[D20DR, dict]:
    """Four against four, most with guns, and a book's walk of 30 feet on a wide place."""
    move = replace(rs.pack.movement, round=30, reach=10)
    wide = D20DR(replace(rs.pack, movement=move))
    foes = {
        f"t{n}": (
            {"kind": "character", "name": f"Tom {n}", "hp": 20, "max_hp": 20, "armor": 0}
            | (PISTOLEER if n else {}),
            (70, 12 + 14 * n),
        )
        for n in range(3)
    }
    crew = {
        f"h{n}": (HAND | {"name": f"Hand {n}"} | (PISTOLEER if n else {}), (40, 12 + 14 * n))
        for n in range(3)
    }
    things = [logs(20 + 9 * n, 8 * n, 24 + 9 * n, 8 * n + 5) for n in range(7)]
    things += [house(8, 60, 30, 75), house(80, 40, 95, 60)]
    state = _state(wide, (36, 30), (74, 36), *things)
    state["entities"]["field"]["ground"] |= {"size": [100, 80], "foes": [[99, 79]]}
    return wide, _with(state, foes, **crew)


def test_a_fight_with_crew_replays_the_same_and_is_quick(rs):
    slowest = []

    def play() -> tuple:
        (rules, state), dice, told = _big(rs), Dice(7), []
        for _ in range(5):
            if not state["fight"]:
                break
            start = time.process_time()
            state, done = _end(rules, state, dice)
            slowest.append(time.process_time() - start)
            told.append(done.details.get("blows"))
        return state, told

    assert play() == play()
    assert max(slowest) < 1.5  # about half a second here; a build machine may be slower


def _engine(rs, state: dict, *intents: str) -> tuple[TurnPipeline, GameState]:
    held = GameState(scene=Scene(state["scene"]["location"], state["scene"]["present"]))
    for eid, entity in state["entities"].items():
        held.add(Entity(eid, entity["kind"], {k: v for k, v in entity.items() if k != "kind"}))
    held.party = ["pc"]
    usage = Usage(0, 0, 0.0)
    providers = Providers(
        FakeProvider([Completion(text, usage) for text in intents]),
        FakeProvider([Completion("Steel rings.", usage)] * 60),
        FakeProvider([Completion('{"deltas":[]}', usage)] * 60),
    )
    memory = MemoryStore(":memory:")
    return TurnPipeline(rs, providers, memory, TurnPrompts.load(), "pc"), held


CHARGE = '{"kind": "freeform", "foes": [{"id": "foe"}]}'


def test_a_landing_a_dead_deckhand_and_sailing_in_the_engine(rs):
    state = _ashore(rs, 0)
    state["scene"]["location"] = "sloop"
    land = '{"kind": "landing_party", "actor": "pc", "params": {"count": 2}, "foes": []}'
    engine, held = _engine(rs, state, land, CHARGE)
    held = engine.run("Two of you, with me", held, 1).state
    assert held.entities["sloop"].attrs["ship"]["ashore"] == 2
    held.scene.location = "field"
    held = engine.run("The thug charges!", held, 4).state
    assert held.fight["allies"] == ["deckhand-1", "deckhand-2"]
    held.entities["deckhand-1"].attrs |= {"dead": True, "hp": 0}
    held.entities["foe"].attrs |= {"hp": 1, "armor": 0}
    held.entities["pc"].attrs |= {"strength": 6, "weapon": "Club"}
    for seed in range(20):
        if not held.fight:
            break
        x, y = held.fight["at"]["foe"]
        held.fight["at"]["pc"] = [max(0, x - 4), y]
        blow = rs.press("pc", "attack", "foe", held.to_json())
        held = engine.run("I strike", held, seed, pressed=blow).state
    ship = held.entities["sloop"].attrs["ship"]
    assert not held.fight and ship["crew"] <= 3 and ship["ashore"] == ship["crew"] - 2
    assert not [e for e in held.entities if e.startswith("deckhand")]


def test_an_order_of_an_earlier_fight_costs_no_turn(rs):
    state = _state(rs, (0, 0), (0, 0)) | {"fight": None}
    state["entities"]["brin"] = BRIN | {"order_round": 1}
    state["scene"]["present"] = ["pc", "foe", "brin"]
    engine, held = _engine(rs, state, CHARGE)
    held = engine.run("The thug charges!", held, 4).state
    assert held.entities["brin"].attrs.get("order_round") is None


def test_one_of_the_crew_the_hero_attacks_turns_on_them(rs):
    engine, held = _engine(rs, _ashore(rs, 2), CHARGE, *["{}"] * 3)
    held = engine.run("The thug charges!", held, 4).state
    x, y = held.fight["at"]["deckhand-1"]
    held.fight["at"]["pc"] = [x + 3, y]
    foes = (Foe("foe"),)
    strike = Action("attack", "pc", {"target": "deckhand-1"}, foes)
    held.entities["deckhand-1"].attrs |= {"hp": 90, "max_hp": 90}
    held = engine.run("I hit the deckhand", held, 2, pressed=strike).state
    assert held.fight["allies"] == ["deckhand-2"] and "deckhand-1" in held.fight["foes"]
    held.scene.location, held.scene.present = "sloop", ["pc"]  # the hero leaves them behind
    end = Action("end_turn", "pc", {})
    held = engine.run("I am aboard", held, 3, pressed=end).state
    assert not held.fight and not [e for e in held.entities if e.startswith("deckhand")]


def test_crew_of_a_fight_the_law_ended_do_not_join_the_next_twice(rs):
    engine, held = _engine(rs, _ashore(rs, 2), CHARGE, CHARGE)
    held = engine.run("The thug charges!", held, 4).state
    held.fight = None  # as giving up to the law does
    held.entities["deckhand-1"].attrs |= {"dead": True, "hp": 0}
    held = engine.run("The thug charges again!", held, 4).state
    crew = [e for e in held.entities if e.startswith("deckhand")]
    assert len(crew) == 1 and held.fight["allies"] == crew
    assert held.entities["sloop"].attrs["ship"]["crew"] == 3


def test_a_typed_order_without_foes_named_does_not_end_the_fight(rs):
    state = _with(_state(rs, (0, 0), (40, 10)), brin=(BRIN, (6, 10)))
    given = Action("order", "pc", {"to": "brin", "order": "hold"})
    state, told = _turn(rs, state, given, Dice(1))
    assert state["fight"]["foes"] == ["foe"] and told.details["attacks"] == []


def test_the_pipeline_plays_a_fight_with_an_order_and_crew(rs):
    fight = _ashore(rs, 2)
    state = GameState(scene=Scene("field", ["pc", "foe", "brin"]))
    fight["entities"]["brin"] = copy.deepcopy(BRIN)
    for eid, entity in fight["entities"].items():
        state.add(Entity(eid, entity["kind"], {k: v for k, v in entity.items() if k != "kind"}))
    state.party = ["pc"]
    usage = Usage(0, 0, 0.0)
    story = FakeProvider([Completion("Steel rings.", usage)] * 40)
    opening = Completion('{"kind": "freeform", "foes": [{"id": "foe"}]}', usage)
    providers = Providers(
        FakeProvider([opening]), story, FakeProvider([Completion('{"deltas":[]}', usage)] * 40)
    )
    with MemoryStore(":memory:") as memory:
        pipeline = TurnPipeline(rs, providers, memory, TurnPrompts.load(), "pc")
        state = pipeline.run("The thug charges!", state, 4).state
        assert state.fight["allies"] == ["brin", "deckhand-1", "deckhand-2"]
        order = rs.press("pc", "order_crew", "protect", state.to_json())
        state = pipeline.run("Protect me", state, 2, pressed=order).state
        assert set(state.fight["orders"]) == {"deckhand-1", "deckhand-2"}
        for seed in range(30):
            if not state.fight:
                break
            end = rs.press("pc", "end_turn", None, state.to_json())
            state = pipeline.run("End turn", state, seed, pressed=end).state
        assert not state.fight and not [e for e in state.entities if e.startswith("deckhand")]
    told = "".join(str(m["content"]) for call in story.calls for m in call.messages)
    assert "Deckhand 1 (deckhand-1): an ally" in told
