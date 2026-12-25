"""Bodies unlike others: tougher, never ill, shelled, fast at night, deadly to bite or to kill
(D-367, #1163)."""

from __future__ import annotations

import pytest
from test_d20_dr_bouts import _attack, _do, _state, rs  # noqa: F401
from test_d20_dr_choices import START, Labels
from test_d20_dr_ground import Script
from test_d20_dr_ground import _state as _field

from aigm.dice import Dice
from aigm.ruleset import Action, RulesPackError
from aigm.rulesets.d20_dr import creation, features, fight, growth
from aigm.rulesets.d20_dr.creation import Row, Table
from aigm.rulesets.d20_dr.effects import OnHit, on_hit_from, on_hit_json
from aigm.rulesets.d20_dr.rolls import Roll
from aigm.rulesets.d20_dr.sheet import DAY, Changes

HARDY = Table("hardy", 6, (Row(1, 6, "Hard living", feature="hard living"),))


def test_what_a_skill_adds_is_there_from_the_first_time_it_is_taken(rs):  # noqa: F811
    state = _state(rs, toughness=1, conditions=["poisoned", "cursed"])
    changes = Changes(state)
    (told,) = growth._new_feature(rs.pack, changes, "pc", HARDY, Labels(hp=3))
    hero = changes["pc"]
    assert (hero["toughness"], hero["max_hp"], hero["hp"]) == (2, 12, 9)
    assert told == "Hard living (Toughness up to +2, max HP 12)"
    assert hero["conditions"] == ["cursed"]
    (told,) = growth._new_feature(rs.pack, changes, "pc", HARDY, Labels(hp=2))
    assert (hero["toughness"], hero["max_hp"]) == (2, 14) and told == "Hard living (max HP 14)"


def test_a_new_hero_starts_with_what_the_skill_adds(rs):  # noqa: F811
    c, klass = rs.pack.creation, next(iter(rs.pack.creation.classes.values()))
    even = dict.fromkeys(creation.ABILITY_IDS, 1)
    plain = creation._kit(c, rs.pack, klass, even, Labels())
    rows = [(HARDY, HARDY.rows[0])]
    hardy = creation._kit(c, rs.pack, klass, even, Labels(living=4), rows)
    assert hardy["hp"] == plain["hp"] + 1 + 4 and "abilities" not in plain
    assert hardy["abilities"] == {**even, "toughness": 2} and "Toughness now +2" in hardy["lines"]
    twice = creation._kit(c, rs.pack, klass, even, Labels(living=4), rows * 2)
    assert twice["hp"] == hardy["hp"] + 4 and twice["abilities"] == hardy["abilities"]


def test_the_hardy_are_never_ill_and_grow_wise_in_the_wild(rs):  # noqa: F811
    state = _state(rs, features=["hard living"])
    changes = Changes(state)
    venom = OnHit(condition="poisoned", damage=Roll(0, 1, 2))
    assert fight.befall(rs.pack, changes, "pc", venom, Script(), pc=True)
    assert not changes["pc"].get("conditions") and changes["pc"]["hp"] == 7  # hurt all the same
    assert not fight.befall(rs.pack, changes, "pc", OnHit(condition="poisoned"), Script(), pc=True)
    assert changes.notes[-1] == "Hero can't be poisoned."
    assert fight.befall(rs.pack, changes, "foe", venom, Script(), pc=False)
    assert changes["foe"]["conditions"] == ["poisoned"]
    known, hero, wild = rs.pack.features, {"features": ["hard living"]}, "living off the land"
    assert features.about(known, hero, wild) == []
    hero["features"] *= 2
    assert features.about(known, hero, wild) == [("hard living", -4)]


def test_a_shell_takes_more_off_each_hit(rs):  # noqa: F811
    state = _state(rs, features=["tortoise back"], armor=1, hp=30, max_hp=30)
    changes = Changes(state)
    assert fight.soak(rs.pack, changes, "pc", Labels(armor=2, tortoise=2)) == 4
    changes.set("pc", "armor", 0)
    assert fight.soak(rs.pack, changes, "pc", Labels(tortoise=2)) == 2


def test_a_bite_in_six_kills_within_rounds(rs):  # noqa: F811
    state = _state(rs, "mate", weapon="Rat bite")
    spared = _attack(rs, state, 15, 1, 2)  # it hits, 1 damage, 2 in 6
    assert spared.details["test"] and not any("mortally" in n for n in spared.details["notes"])
    done = _attack(rs, state, 15, 1, 1, 2)  # it hits, 1 damage, 1 in 6, two rounds
    _do(state, done)
    line = "Foe is mortally ill and dies in 2 rounds."
    assert line in done.details["notes"] and rs.roll_cards(done)[0].notes == (line,)
    assert state["entities"]["foe"]["effects"] == {"mortally ill": 2}
    again = _attack(rs, state, 15, 1)  # a second bite neither rolls nor puts it off
    _do(state, again)
    assert state["entities"]["foe"]["effects"] == {"mortally ill": 2}
    state["clock"] = 1
    end = rs.resolve_attacks(START, None, state, Labels(), "after")
    assert "Foe was mortally ill and dies." in end.details["notes"]
    (card,) = end.details["cards"]
    assert (card["title"], card["outcome"], card["good"]) == ("Foe · mortally ill", "Dies", True)
    _do(state, end)
    assert state["entities"]["foe"]["dead"] and state["entities"]["foe"]["hp"] == 0
    assert "effects" not in state["entities"]["foe"] or not state["entities"]["foe"]["effects"]


def test_a_second_deadly_bite_still_wounds(rs):  # noqa: F811
    changes = Changes(_state(rs, effects={"mortally ill": 3}, hp=9))
    bite = OnHit(condition="mortally ill", rounds=Roll(1, 4), damage=Roll(0, 1, 2))
    assert fight.befall(rs.pack, changes, "pc", bite, Script(), pc=True)
    assert changes["pc"]["hp"] == 7 and changes["pc"]["effects"] == {"mortally ill": 3}
    assert not changes.cards


def test_a_deadly_bite_on_a_hero_says_how_long_is_left(rs):  # noqa: F811
    changes = Changes(_state(rs))
    bite = OnHit(condition="mortally ill", rounds=Roll(1, 4))
    assert fight.befall(rs.pack, changes, "pc", bite, Script(3), pc=True)
    (card,) = changes.cards
    assert (card["title"], card["outcome"], card["good"]) == (
        "Hero · mortally ill",
        "Dies in 3 rounds",
        False,
    )
    assert card["notes"] == ["Only a cure in time saves them."]


def test_time_that_passes_kills_and_a_cure_saves(rs):  # noqa: F811
    ill = {"effects": {"mortally ill": 3}}
    state = _state(rs)
    state["fight"], state["clock"] = None, 50
    state["entities"]["foe"].update(ill)
    done = rs.upkeep(state, Dice(0))
    assert "Foe was mortally ill and dies." in done.details["notes"]
    changes = Changes(_state(rs))
    changes.set("foe", "effects", {})
    fight.perish(rs.pack, changes, ["foe"], later=99)
    assert not changes["foe"].get("dead")


def test_the_killer_of_the_haunted_dies_too(rs):  # noqa: F811
    state = _state(rs, features=["angry ghosts"], hp=1, max_hp=9)
    state["entities"]["foe"]["attacks"] = [{"name": "Axe", "damage": "d12"}]
    done = rs.resolve_attacks(START, None, state, Labels(damage=12), "after")
    assert "Hero is dead." in done.details["notes"]
    line = "Hero's angry ghosts: The dead close in on the killer. Foe dies."
    assert line in done.details["notes"]
    assert done.details["cards"][-1]["title"] == "Foe · Hero's angry ghosts"
    _do(state, done)
    assert state["entities"]["foe"]["dead"]
    spared = _state(rs, features=["angry ghosts"], hp=30, max_hp=30)
    spared["entities"]["foe"]["attacks"] = [{"name": "Axe", "damage": "d12"}]
    done = rs.resolve_attacks(START, None, spared, Labels(damage=12), "after")
    assert not any("ghosts" in n for n in done.details["notes"])


def test_a_hero_who_kills_the_haunted_dies_too(rs):  # noqa: F811
    state = _state(rs)
    state["entities"]["foe"].update(features=["angry ghosts"], hp=1, max_hp=1)
    changes = Changes(state)
    strike = fight.player_attack(rs.pack, changes, "pc", "foe", Script(18, 2), target_is_pc=True)
    assert strike.hit and changes["foe"]["dead"] and changes["pc"]["dead"]
    assert strike.befell[-1] == "Foe's angry ghosts: The dead close in on the killer. Hero dies."


@pytest.mark.parametrize(("clock", "left"), [(0, 0), (DAY // 2, 1), (DAY - 1, 1), (DAY, 0)])
def test_the_night_makes_some_faster(rs, clock, left):  # noqa: F811
    state = _field(rs, "A1", "C1", pc={"features": ["night legs"]})
    state["clock"] = clock
    ground = rs.ground(Changes(state), state["fight"], ["pc"])
    plain = ground.move.steps
    more = 40 // ground.move.square - plain
    assert more > 0
    assert ground.left("pc") == plain + more * left and ground.left("foe") == plain
    ground.moved["pc"] = 1
    state["fight"] = ground.into(state["fight"])
    shown = rs.panel("pc", state).moves
    assert shown.maximum == (plain + more * left) * ground.move.square
    assert shown.current == shown.maximum - ground.move.square


def test_the_sun_weighs_on_some(rs):  # noqa: F811
    state = _state(rs, features=["night legs"], toughness=0)
    params = {"ability": "toughness", "about": "bearing direct sunlight"}
    done = rs.resolve(Action("test", "pc", params), state, Script(13))
    assert not done.success and ["night legs", "DR +2"] in done.details["slip"]


def test_a_row_with_odds_is_kept_on_a_sheet(rs):  # noqa: F811
    hit = rs.pack.gear.weapons["Rat bite"].on_hit
    assert on_hit_from(on_hit_json(hit), rs.pack.gear.conditions) == hit


@pytest.mark.parametrize(
    "row", [{"immune": ["bored"]}, {"gain": {"charm": 1}}, {"gain": {"toughness": "d4"}}]
)
def test_a_wrong_pack_is_told(rs, row):  # noqa: F811
    with pytest.raises((ValueError, RulesPackError)):
        features.read({"features": {"x": row}}, set(), rs.pack.gear.conditions)
