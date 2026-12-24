"""The core of the d20_dr ruleset (D-122, issue #481): tests, HP, the 0-HP table, rests,
treatment, reaction and morale."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from aigm import registry
from aigm.core import Entity, GameState
from aigm.dice import Dice
from aigm.llm import Completion, FakeProvider, Usage
from aigm.memory import MemoryStore
from aigm.pipeline import Providers, TurnPipeline, TurnPrompts
from aigm.ruleset import Action, CardDie, Foe, IntentError, RulesPackError, StateDelta
from aigm.rulesets.d20_dr import D20DR, with_rules_pack
from aigm.rulesets.d20_dr import sheet as sh
from aigm.rulesets.d20_dr.pack import load_rules_pack
from aigm.rulesets.d20_dr.rolls import roll_of

ROOT = Path(__file__).resolve().parents[1] / "playtests" / "rules"
SAMPLE = ROOT / "d20_dr-sample"


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _state(rs: D20DR, **pc: object) -> dict:
    hero = {"kind": "character", **rs.new_character({"name": "Hero", "toughness": 1}), **pc}
    foe = {"kind": "character", "name": "Brute"}
    return {"entities": {"pc": hero, "foe": foe}, "turn": 1}


def _seed_where(check, tries: int = 500) -> int:
    for seed in range(tries):
        if check(seed):
            return seed
    raise AssertionError("no seed found")


# --- the pack ---------------------------------------------------------------------------


def test_pack_must_be_made_for_this_ruleset(tmp_path):
    shutil.copy(SAMPLE / "rules.toml", tmp_path / "rules.toml")
    text = (tmp_path / "rules.toml").read_text().replace('ruleset = "d20_dr"', "")
    (tmp_path / "rules.toml").write_text(text)
    with pytest.raises(RulesPackError, match="not made for d20_dr"):
        load_rules_pack(tmp_path)


def test_each_ruleset_refuses_the_others_pack():
    with pytest.raises(RulesPackError):
        registry.load("d20_dr", ROOT / "sample")
    with pytest.raises(RulesPackError):
        registry.load("d20", SAMPLE)


def test_dice_notation():
    assert roll_of("2d4+1", "x") == sh.Roll(2, 4, 1)
    assert roll_of("d6", "x").most == 6
    assert roll_of(3, "x") == sh.Roll(0, 1, 3)
    with pytest.raises(ValueError):
        roll_of("d", "x")


def test_scores_turn_into_modifiers(rs):
    assert [rs.pack.modifier(t) for t in (3, 5, 8, 10, 13, 16, 18)] == [-3, -2, -1, 0, 1, 2, 3]


# --- tests ------------------------------------------------------------------------------


def test_a_test_is_d20_plus_ability_against_the_dr(rs):
    state = _state(rs, agility=2)
    action = Action("test", "pc", {"ability": "agility", "difficulty": "usual"})
    result = rs.resolve(action, state, Dice(7))
    test = result.details["test"]
    assert test["dr"] == 12 and test["modifier"] == 2
    assert result.success == (test["d20"] + 2 >= 12)
    cards = rs.roll_cards(result)
    assert cards[0].versus is not None and cards[0].versus.target == "DR 12"
    assert cards[0].dice == (CardDie(20, test["d20"]),)  # the die to spin (D-155)


def test_unknown_difficulty_or_ability_is_an_intent_error(rs):
    state = _state(rs)
    with pytest.raises(IntentError):
        rs.resolve(Action("test", "pc", {"ability": "luck"}), state, Dice(1))
    with pytest.raises(IntentError):
        rs.resolve(Action("test", "pc", {"ability": "spirit", "difficulty": "12"}), state, Dice(1))


def test_bleeding_and_carrying_raise_the_dr(rs):
    bleeding = {"dies_at": 5000, "dr": 16, "last_dr": 18}
    state = _state(rs, bleeding=bleeding, items={"rock": 20})
    action = Action("test", "pc", {"ability": "strength", "difficulty": "easy"})
    assert rs.resolve(action, state, Dice(1)).details["test"]["dr"] == 18  # 16 + 2
    state["clock"] = 4500  # last hour
    assert rs.resolve(action, state, Dice(1)).details["test"]["dr"] == 20


def test_injuries_change_an_ability_until_they_heal(rs):
    char = {"presence": 1, "injuries": [{"ability": "presence", "amount": -3, "until": 100}]}
    assert sh.ability(char, "presence", 50) == -2
    assert sh.ability(char, "presence", 100) == 1


# --- HP and the 0-HP table --------------------------------------------------------------


def _changes(rs: D20DR, **pc: object) -> sh.Changes:
    return sh.Changes(_state(rs, **pc))


def test_below_zero_is_death_and_zero_rolls_the_table(rs):
    changes = _changes(rs, hp=3)
    sh.take_damage(changes, "pc", 4, Dice(1), rs.pack, pc=True)
    assert changes["pc"]["dead"] is True
    changes = _changes(rs, hp=3)
    sh.take_damage(changes, "pc", 3, Dice(1), rs.pack, pc=True)
    assert any("at 0 HP and rolls" in n for n in changes.notes)


@pytest.mark.parametrize("number", [1, 2, 3, 4, 5, 6])
def test_each_row_of_the_0_hp_table(rs, number):
    changes = _changes(rs, hp=0)
    sh._apply_broken(changes, "pc", rs.pack.broken[number], Dice(4), rs.pack)
    pc = changes["pc"]
    if number == 1:
        assert pc["dead"] is True
    elif number == 2:
        assert pc["bleeding"]["dr"] == 16 and pc["bleeding"]["dies_at"] in (600, 1200)
    elif number == 3:
        assert pc["out_until"] == 600 and pc["injuries"][0]["amount"] == -3
        assert pc["hp"] == 0
    else:
        assert pc["out_until"] >= 1 and pc["hp"] >= 1
    if number == 4:
        assert pc["scars"][0] in ("a broken arm", "a lost eye")
    if number == 5:
        assert pc["luck"] == 0 and pc["hp"] == 1


def test_a_foe_at_zero_is_down_without_the_table(rs):
    changes = _changes(rs)
    changes["foe"]["hp"] = 2
    sh.take_damage(changes, "foe", 2, Dice(1), rs.pack, pc=False)
    assert changes["foe"]["hp"] == 0 and "dead" not in changes["foe"]


def test_bleeding_out_kills_in_upkeep_and_treatment_stops_it(rs):
    state = _state(rs, hp=0, bleeding={"dies_at": 600, "dr": 16, "last_dr": 18})
    assert rs.upkeep(state, Dice(1)) is None
    state["clock"] = 600
    result = rs.upkeep(state, Dice(1))
    assert result is not None and StateDelta("set", "pc", "dead", True) in result.deltas
    state["clock"] = 0
    state["entities"]["pc"]["items"] = {"bandages": 1}
    treated = rs.resolve(Action("treat", "pc", {"target": "pc"}), state, Dice(2))
    assert StateDelta("set", "pc", "bleeding", None) in treated.deltas
    assert StateDelta("set", "pc", "treatment_uses", 3) in treated.deltas  # 4 uses, one used


def test_treatment_comes_too_late_once_the_bleeding_time_is_up(rs):
    state = _state(rs, hp=0, bleeding={"dies_at": 600, "dr": 16, "last_dr": 18})
    state["entities"]["foe"]["items"] = {"bandages": 1}
    state["clock"] = 600
    result = rs.resolve(Action("treat", "foe", {"target": "pc"}), state, Dice(2))
    assert not result.success
    assert StateDelta("set", "pc", "dead", True) in result.deltas
    assert not any(d.path == "treatment_uses" for d in result.deltas)


def test_a_character_out_cold_cannot_act(rs):
    state = _state(rs, out_until=600)
    state["clock"] = 0
    result = rs.resolve(Action("test", "pc", {"ability": "strength"}), state, Dice(2))
    assert not result.success and "out cold" in result.summary and not result.deltas
    rest = rs.resolve(Action("rest", "pc", {"length": "long"}), state, Dice(2))
    assert any(d.target == "@clock" for d in rest.deltas)  # time still passes


def test_a_lone_hero_out_cold_lies_there_until_they_wake(rs):
    # D-302, #840: whatever the player writes, the turn is spent coming to.
    state = {**_state(rs, out_until=630), "clock": 30}
    for action in (Action("freeform", "pc"), Action("test", "pc", {"ability": "strength"})):
        result = rs.resolve_compelled(action, state, Dice(2))
        assert result.deltas == [StateDelta("add", "@clock", "", 600)]
        assert "After 60 minutes Hero comes to" in result.summary
    assert rs.resolve_compelled(Action("rest", "pc", {"length": "long"}), state, Dice(2)) is None
    state["clock"] = 630
    assert rs.resolve_compelled(Action("freeform", "pc"), state, Dice(2)) is None


def test_a_hero_out_cold_does_nothing_in_a_fight_or_beside_a_friend(rs):
    state = {**_state(rs, out_until=600), "fight": {"round": 1, "foes": ["foe"]}}
    result = rs.resolve_compelled(Action("freeform", "pc"), state, Dice(2))
    assert not result.success and not result.deltas and "does nothing" in result.summary
    state["fight"] = None
    state["entities"]["mate"] = {"kind": "character", **rs.new_character({"name": "Mate"})}
    state |= {"party": ["pc", "mate"], "scene": {"present": ["pc", "mate"]}}
    result = rs.resolve_compelled(Action("freeform", "pc"), state, Dice(2))
    assert not result.success and not result.deltas
    state["entities"]["mate"]["out_until"] = 50  # both are out: the first to wake wakes
    result = rs.resolve_compelled(Action("freeform", "pc"), state, Dice(2))
    assert result.deltas == [StateDelta("add", "@clock", "", 50)]
    assert "Mate comes to" in result.summary
    state["entities"]["mate"]["dead"] = True  # the dead never come to
    result = rs.resolve_compelled(Action("freeform", "pc"), state, Dice(2))
    assert result.deltas == [StateDelta("add", "@clock", "", 600)]
    assert "Hero comes to" in result.summary


def test_a_turn_out_cold_moves_nobody(rs, tmp_path):
    usage = Usage(0, 0, 0.0)
    state = GameState.from_json(
        {**_state(rs, out_until=20), "party": ["pc"], "scene": {"present": ["pc"]}}
    )
    for place in ("dock", "lane"):
        state.add(Entity(place, "place", {"name": place, "scale": "location"}))
    state.scene.location = "dock"
    report = {"deltas": [], "scene": {"location": "lane", "came_along": [], "shown": []}}
    providers = Providers(
        *(
            FakeProvider([Completion(text, usage)])
            for text in (
                json.dumps({"kind": "freeform", "foes": [], "surprise": []}),
                "The hero wakes on the dock.",
                json.dumps(report),
            )
        )
    )
    with MemoryStore(tmp_path / "c.sqlite") as store:
        pipeline = TurnPipeline(rs, providers, store, TurnPrompts.load(), "pc")
        result = pipeline.run("I walk up the lane.", state, 1)
    assert (result.state.scene.location, result.state.clock) == ("dock", 20)
    brief = providers.narrator.calls[0].messages[-1]["content"]
    assert "does nothing of what was meant" in brief


def _play(rs, tmp_path, state, line, intent, location):
    """One typed turn from the dock that the narration ends at ``location``."""
    usage = Usage(0, 0, 0.0)
    report = {"deltas": [], "scene": {"location": location, "came_along": [], "shown": []}}
    intent = {"foes": [], "surprise": [], **intent}
    texts = (json.dumps(intent), "So it goes.", json.dumps(report))
    providers = Providers(*(FakeProvider([Completion(text, usage)]) for text in texts))
    with MemoryStore(tmp_path / "c.sqlite") as store:
        pipeline = TurnPipeline(rs, providers, store, TurnPrompts.load(), "pc")
        return pipeline.run(line, state, 1).state


def _fight_on_the_dock(rs) -> GameState:
    state = _state(rs, hp=40, max_hp=40)
    state["entities"]["foe"] |= {"hp": 9, "max_hp": 9, "armor": 0, "damage": "d2", "morale": 12}
    state |= {"party": ["pc"], "scene": {"present": ["pc", "foe"]}}
    made = GameState.from_json({**state, "fight": {"first": "pcs", "round": 1, "foes": ["foe"]}})
    for place in ("dock", "lane"):
        made.add(Entity(place, "place", {"name": place, "scale": "location"}))
    made.scene.location = "dock"
    return made


@pytest.mark.parametrize("kind", [None, "thug"])
def test_a_named_person_fights_with_their_own_sheet(tmp_path, kind):
    # D-334: the setting's person has the pack's numbers, with or without a kind from the GM.
    text = (SAMPLE / "rules.toml").read_text() + (
        "\n[foes.old-mara]\nunique = true\nhp = 31\nmorale = 11\narmor = 3\n"
        'attacks = [{ name = "Cold hand", damage = "d10" }]\n'
    )
    (tmp_path / "rules.toml").write_text(text)
    rs = with_rules_pack(tmp_path)
    kinds = rs.action_schema()["foe_kinds"]
    assert "thug" in kinds["enum"] and "old-mara" not in [*kinds["enum"], *kinds["creatures"]]
    state = _fight_on_the_dock(rs)
    state.fight = None
    mara = {"name": "Mara", "home": "dock", "fights_as": "old-mara"}
    state.add(Entity("mara", "character", mara))
    state.scene.present.append("mara")
    foes = [{"id": "mara", **({"kind": kind} if kind else {})}]
    attack = {"kind": "attack", "params": {"target": "mara"}, "foes": foes}
    met = _play(rs, tmp_path, state, "I strike at Mara.", attack, "dock").entities["mara"].attrs
    assert (met["max_hp"], met["armor"], met["foe_kind"]) == (31, 3, "old-mara")
    assert [a["name"] for a in met["attacks"]] == ["Cold hand"]


def test_naming_no_foe_keeps_the_fight_going(rs, tmp_path):
    # D-304, #1030: the foe is still up and here, so it still fights.
    state = _fight_on_the_dock(rs)
    after = _play(rs, tmp_path, state, "I shout at it.", {"kind": "freeform"}, "dock")
    assert after.fight["foes"] == ["foe"] and after.fight["round"] == 2
    state.scene.present.remove("foe")  # one who left the scene drops out
    assert _play(rs, tmp_path, state, "I look.", {"kind": "freeform"}, "dock").fight is None


def test_a_fight_the_party_ran_from_is_over_the_same_turn(rs, tmp_path):
    state = _fight_on_the_dock(rs)
    away = _play(rs, tmp_path, state, "I run up the lane.", {"kind": "freeform"}, "lane")
    assert (away.scene.location, away.fight) == ("lane", None)
    rest = {"kind": "rest", "params": {"length": "short"}}
    assert _play(rs, tmp_path, away, "I rest.", rest, "lane").clock > away.clock + 50


def test_a_fight_goes_on_while_a_foe_is_here_or_ships_fight(rs):
    state = _fight_on_the_dock(rs).to_json()
    assert rs.fight_left(state) is None
    state["scene"]["present"] = ["pc"]
    assert rs.fight_left(state).deltas == [StateDelta("set", "@fight", "", None)]
    assert rs.fight_left({**state, "fight": {"sea": True, "foes": ["raven"]}}) is None


def test_items_are_matched_without_case(rs):
    state = _state(rs, hp=1, items={"Bandages": 1, "Ration": 2})
    treated = rs.resolve(Action("treat", "pc", {"target": "pc"}), state, Dice(2))
    assert treated.success
    state["entities"]["pc"]["treatment_uses"] = 1
    used = rs.resolve(Action("treat", "pc", {"target": "pc"}), state, Dice(2))
    assert StateDelta("remove", "pc", "items.Bandages") in used.deltas
    rested = rs.resolve(Action("rest", "pc", {"length": "long"}), state, Dice(2))
    assert StateDelta("set", "pc", "items.Ration", 1) in rested.deltas


def test_treatment_uses_up_the_kit(rs):
    state = _state(rs, hp=1, items={"bandages": 1}, treatment_uses=1, conditions=["poisoned"])
    result = rs.resolve(Action("treat", "pc", {"target": "pc"}), state, Dice(2))
    assert StateDelta("remove", "pc", "items.bandages") in result.deltas
    assert StateDelta("set", "pc", "conditions", []) in result.deltas
    state["entities"]["pc"]["items"] = {}
    assert rs.resolve(Action("treat", "pc", {"target": "pc"}), state, Dice(2)).success is False


def test_dead_and_out_cannot_act_and_the_dead_end_the_campaign(rs):
    state = _state(rs, out_until=5)
    assert rs.cannot_act(Action("freeform", "pc"), state) == "Hero is out cold."
    state["clock"] = 5
    assert rs.cannot_act(Action("freeform", "pc"), state) is None
    state["entities"]["pc"]["dead"] = True
    assert rs.cannot_act(Action("freeform", "pc"), state) == "Hero is dead."
    assert rs.campaign_over(state, ["pc"]) is True


# --- rests ------------------------------------------------------------------------------


def test_short_rest_heals_and_passes_ten_minutes(rs):
    state = _state(rs, hp=2)
    result = rs.resolve(Action("rest", "pc", {"length": "short"}), state, Dice(1))
    assert StateDelta("add", "@clock", "", 100) in result.deltas
    assert any(d.path == "hp" for d in result.deltas)


def test_long_rest_eats_heals_and_refills_empty_luck(rs):
    state = _state(rs, hp=2, items={"ration": 2})
    result = rs.resolve(Action("rest", "pc", {"length": "long"}), state, Dice(1))
    assert StateDelta("set", "pc", "items.ration", 1) in result.deltas
    assert StateDelta("add", "@clock", "", 8 * 600) in result.deltas
    assert any(d.path == "luck" and d.value >= 1 for d in result.deltas)
    assert "eats and heals" in result.summary


def test_no_food_heals_nothing_then_starves(rs):
    state = _state(rs, hp=5, luck=1)
    result = rs.resolve(Action("rest", "pc", {"length": "long"}), state, Dice(1))
    assert StateDelta("set", "pc", "unfed_days", 1) in result.deltas
    assert not any(d.path == "hp" for d in result.deltas)
    state["entities"]["pc"]["unfed_days"] = 2
    result = rs.resolve(Action("rest", "pc", {"length": "long"}), state, Dice(1))
    assert "starving" in result.summary


def _nights(rs, state: dict, hours: tuple[int, ...]) -> list[str]:
    """Long rests that begin at ``hours``; returns what each did, with the changes applied."""
    told = []
    for hour in hours:
        state["clock"] = hour * sh.HOUR
        done = rs.resolve(Action("rest", "pc", {"length": "long"}), state, Dice(1))
        told.append(done.summary)
        for delta in done.deltas:
            if delta.target != "pc":
                continue
            assert rs.validate_delta(delta, state)
            where, _, item = delta.path.partition(".")
            hero = state["entities"]["pc"]
            if item and delta.op == "remove":
                hero[where].pop(item, None)
            elif item:
                hero[where] = {**hero[where], item: delta.value}
            else:
                hero[where] = delta.value
    return told


def test_three_rests_in_a_day_eat_one_meal(rs):
    state = _state(rs, hp=1, max_hp=99, items={"ration": 3})
    told = _nights(rs, state, (0, 8, 16, 24))
    assert ["eats" in line for line in told] == [True, False, False, True]
    assert all("heals" in line for line in told)
    assert state["entities"]["pc"]["items"]["ration"] == 1


def test_three_rests_in_a_day_are_one_day_without_food(rs):
    state = _state(rs, hp=50, max_hp=99, luck=1)
    told = _nights(rs, state, (0, 8, 16, 24, 48, 56))
    assert state["entities"]["pc"]["unfed_days"] == 3
    assert ["starving" in line for line in told] == [False] * 4 + [True, False]
    state["entities"]["pc"]["items"] = {"ration": 1}  # found the same day: eaten at once
    assert "and heals" in _nights(rs, state, (62,))[0]
    assert state["entities"]["pc"]["unfed_days"] == 0
    # That meal lasts from when it was eaten, not from the hungry rest before it.
    assert "nothing to eat" not in _nights(rs, state, (70, 78))[1]


def test_the_sick_pay_once_a_day(rs):
    state = _state(rs, hp=50, max_hp=99, luck=1, items={"ration": 5}, conditions=["sick"])
    told = _nights(rs, state, (0, 8, 16, 24))
    assert ["loses" in line for line in told] == [True, False, False, True]
    assert not any("and heals 1" in line for line in told)


@pytest.mark.parametrize(("stores", "eats"), [((5, 5), True), ((0, 5), False), ((5, 0), False)])
def test_a_rest_aboard_eats_from_the_ship(rs, stores, eats):
    state = _state(rs, hp=2, luck=1, unfed_days=2)
    food, water = stores
    ship = {"type": "sloop", "food": food, "water": water}
    state["entities"]["gull"] = {"kind": "place", "name": "The Gull", "ship": ship}
    state["entities"]["cabin"] = {"kind": "place", "name": "Cabin", "inside": "gull"}
    state["scene"] = {"location": "cabin", "present": ["pc"]}
    (told,) = _nights(rs, state, (0,))
    assert ("eats and heals" in told) is eats
    assert state["entities"]["pc"]["unfed_days"] == (0 if eats else 3)


def test_the_sick_lose_hp_instead_of_healing(rs):
    state = _state(rs, hp=7, max_hp=9, items={"ration": 1}, conditions=["sick"], luck=1)
    result = rs.resolve(Action("rest", "pc", {"length": "long"}), state, Dice(1))
    assert "is sick and loses" in result.summary


def test_no_rest_mid_fight(rs):
    state = {**_state(rs), "fight": {"first": "pcs", "round": 1}}
    assert rs.resolve(Action("rest", "pc", {"length": "short"}), state, Dice(1)).success is False


# --- reaction and morale ----------------------------------------------------------------


def test_reaction_roll_sets_the_creatures_reaction(rs):
    result = rs.resolve(Action("reaction", "pc", {"target": "foe"}), _state(rs), Dice(3))
    text = result.details["reaction"]["text"]
    assert StateDelta("set", "foe", "reaction", text) in result.deltas


def test_a_lone_foe_at_a_third_of_its_hp_tests_morale(rs):
    def broke(seed: int) -> bool:
        state = _state(rs)
        state["entities"]["foe"].update(hp=1, max_hp=9, morale=2)
        state["fight"] = {"first": "pcs", "round": 1}
        result = rs.resolve_attacks(
            Action("freeform", "pc", foes=(Foe("foe"),)), None, state, Dice(seed)
        )
        return any(d.path in ("fled", "surrendered") for d in result.deltas)

    seed = _seed_where(broke)
    state = _state(rs)
    state["entities"]["foe"].update(hp=1, max_hp=9, morale=2)
    state["fight"] = {"first": "pcs", "round": 1}
    result = rs.resolve_attacks(
        Action("freeform", "pc", foes=(Foe("foe"),)), None, state, Dice(seed)
    )
    assert result.details["attacks"] == []  # it fled or gave up before attacking
    assert StateDelta("set", "@fight", "", None) in result.deltas


def test_fearless_foes_never_test(rs):
    state = _state(rs)
    state["entities"]["foe"].update(hp=1, max_hp=9, morale=None)
    state["fight"] = {"first": "pcs", "round": 1}
    for seed in range(20):
        result = rs.resolve_attacks(
            Action("freeform", "pc", foes=(Foe("foe"),)), None, state, Dice(seed)
        )
        assert not any(d.path == "morale_tested" for d in result.deltas)


# --- fights -----------------------------------------------------------------------------


def test_initiative_decides_whether_foes_attack_before_or_after(rs):
    action = Action("freeform", "pc", foes=(Foe("foe"),))
    for seed in range(10):
        state = _state(rs)
        before = rs.resolve_attacks(action, None, state, Dice(seed), "before")
        fight = next(d.value for d in before.deltas if d.target == "@fight")
        if fight["first"] == "foes":
            assert len(before.details["attacks"]) == 1
        else:
            assert before.details["attacks"] == []


def test_the_player_rolls_to_defend(rs):
    state = _state(rs, agility=3)
    state["fight"] = {"first": "pcs", "round": 1}
    state["entities"]["foe"].update(hp=5, max_hp=5, damage="d6", morale=None)
    result = rs.resolve_attacks(Action("freeform", "pc", foes=(Foe("foe"),)), None, state, Dice(9))
    (row,) = result.details["attacks"]
    d = row["defence"]
    assert row["hit"] == (d["d20"] + 3 < d["dr"])
    assert rs.roll_cards(result)[0].outcome in ("Hit", "Defended")


def test_an_attack_rolls_strength_or_presence_and_armor_soaks(rs):
    state = _state(rs, strength=1)
    state["entities"]["foe"].update(hp=20, max_hp=20, armor=3)
    seed = _seed_where(
        lambda s: rs.resolve(Action("attack", "pc", {"target": "foe"}), state, Dice(s)).success
    )
    result = rs.resolve(Action("attack", "pc", {"target": "foe"}), state, Dice(seed))
    assert result.details["test"]["ability"] == "Strength"
    assert 1 <= result.details["soak"] <= 6
    state["entities"]["pc"]["weapon"] = "Throwing stars"
    ranged = rs.resolve(Action("attack", "pc", {"target": "foe"}), state, Dice(1))
    assert ranged.details["test"]["ability"] == "Presence"


def test_validate_delta_guards_the_numbers(rs):
    state = _state(rs)
    assert rs.validate_delta(StateDelta("set", "pc", "strength", 6), state)
    assert not rs.validate_delta(StateDelta("set", "pc", "strength", 7), state)
    assert not rs.validate_delta(StateDelta("set", "pc", "hp", -1), state)
    assert not rs.validate_delta(StateDelta("create", "pc", "luck", 3), state)
    assert not rs.validate_delta(StateDelta("set", "pc", "armor", 4), state)


def test_fight_numbers_cannot_come_from_a_model(rs):
    state = _state(rs)
    assert not rs.validate_delta(StateDelta("create", "foe", "dr_to_hit", 2), state)
    new_npc = {"kind": "character", "name": "Ghost", "dr_to_defend": 20}
    assert not rs.validate_delta(StateDelta("create", "ghost", "", new_npc), state)
    assert not rs.validate_delta(StateDelta("set", "foe", "dr_to_hit", 1), state)
    assert rs.validate_delta(StateDelta("set", "foe", "dr_to_hit", 14), state)


def test_foes_still_attack_a_bleeding_character_who_can_act(rs):
    bleeding = {"dies_at": 5000, "dr": 16, "last_dr": 18}
    state = _state(rs, hp=0, bleeding=bleeding)
    state["entities"]["foe"].update(hp=5, max_hp=5, damage="d4", morale=None)
    state["fight"] = {"first": "pcs", "round": 1}
    action = Action("freeform", "pc", foes=(Foe("foe"),))
    result = rs.resolve_attacks(action, None, state, Dice(2))
    (row,) = result.details["attacks"]
    assert row["defence"]["dr"] == 16


def test_morale_is_tested_afresh_in_a_new_fight(rs):
    state = _state(rs)
    state["entities"]["foe"].update(
        hp=9, max_hp=9, morale=7, morale_tested=True, fled=True, surrendered=True
    )
    action = Action("freeform", "pc", foes=(Foe("foe"),))
    result = rs.resolve_attacks(action, None, state, Dice(1), "before")
    for flag in ("morale_tested", "fled", "surrendered"):
        assert StateDelta("set", "foe", flag, False) in result.deltas


def test_a_fixed_damage_number_round_trips(rs):
    assert roll_of("7", "x") == roll_of(7, "x")
    state = _state(rs)
    state["entities"]["foe"].update(hp=5, max_hp=5, damage="7", morale=None)
    state["fight"] = {"first": "pcs", "round": 1}
    seed = _seed_where(
        lambda s: rs.resolve_attacks(
            Action("freeform", "pc", foes=(Foe("foe"),)), None, state, Dice(s)
        ).details["attacks"][0]["hit"]
    )
    result = rs.resolve_attacks(
        Action("freeform", "pc", foes=(Foe("foe"),)), None, state, Dice(seed)
    )
    assert result.details["attacks"][0]["damage"] == 7


def test_earlier_casualties_count_for_morale(rs):
    state = _state(rs)
    for eid in ("a", "b", "c", "d"):
        state["entities"][eid] = {
            "kind": "character",
            "name": eid,
            "hp": 5,
            "max_hp": 5,
            "morale": 2,
        }
    state["entities"]["a"]["hp"] = 0
    state["entities"]["b"]["hp"] = 0
    state["fight"] = {"first": "pcs", "round": 2, "foes": ["a", "b", "c", "d"]}
    action = Action("freeform", "pc", foes=(Foe("c"), Foe("d")))
    result = rs.resolve_attacks(action, None, state, Dice(1))
    assert StateDelta("set", "c", "morale_tested", True) in result.deltas
    fight = next(d.value for d in result.deltas if d.target == "@fight")
    assert fight is None or fight["foes"] == ["a", "b", "c", "d"]
