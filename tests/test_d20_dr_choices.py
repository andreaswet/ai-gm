"""Skills the player chooses to use, or that are rolled as a fight starts (D-366, #1162)."""

from __future__ import annotations

from dataclasses import replace

import pytest
from test_d20_dr_bouts import _attack, _do, _state, rs  # noqa: F401
from test_d20_dr_ground import Script, _apply
from test_d20_dr_ground import _state as _field

from aigm.dice import Dice
from aigm.ruleset import ALLY, Action, Foe, IntentError, Pick, Resolution
from aigm.rulesets.d20_dr import growth, sheet
from aigm.rulesets.d20_dr.creation import Row, Table
from aigm.rulesets.d20_dr.rolls import Roll
from aigm.rulesets.d20_dr.sheet import Changes

START = Action("attack", "pc", {"target": "foe"}, (Foe("foe"),))


class Labels(Dice):
    """Dice that show a number by what the roll is for, and 1 for the rest."""

    def __init__(self, **shown: int) -> None:
        super().__init__(0)
        self.shown = shown

    def roll(self, count: int, sides: int, label: str = "") -> tuple[int, ...]:
        found = [n for word, n in self.shown.items() if word in label.lower()]
        return (found[0] if found else 1,) * count


def _start(rs, state, dice, **more):  # noqa: F811
    """The fight starts: what happens before the hero's first turn."""
    state["fight"] = None
    action = Action("attack", "pc", {"target": "foe"}, (Foe("foe"),), **more)
    return _do(state, rs.resolve_attacks(action, None, state, dice, "before"))


def test_an_even_throw_eases_blows_and_hampers_defence(rs):  # noqa: F811
    state = _state(rs, weapon="Club", features=["bone dice"])
    done = _start(rs, state, Labels(initiative=6, bone=2))
    assert state["entities"]["pc"]["conditions"] == ["lucky"]
    (card,) = rs.roll_cards(done)
    assert (card.title, card.outcome) == ("Hero · bone dice", "Lucky")
    assert card.notes == ("10 is even.",)
    assert _attack(rs, state, 15, 1).details["test"]["dr"] == 10
    foe = rs.resolve_attacks(START, None, state, Labels()).details["attacks"][0]
    assert foe["defence"]["dr"] == 14
    state["entities"]["pc"].update(weapon="Sleep darts")
    assert _attack(rs, state, 15, 1).details["test"]["dr"] == 12  # not for a shot
    odd = _state(rs, features=["bone dice"])
    _start(rs, odd, Labels(initiative=6, bone=1))
    assert not odd["entities"]["pc"].get("conditions")


def test_a_passed_test_takes_the_foes_by_surprise_or_keeps_them_from_it(rs):  # noqa: F811
    def begin(d20: int, *foes: str) -> tuple[dict, list[str]]:
        state = _state(rs, features=["old campaigner"], presence=0)
        done = _start(rs, state, Labels(presence=d20, initiative=1), surprise=foes)
        return state["fight"], done.details["notes"]

    fight, notes = begin(10)
    assert fight["first"] == "pcs" and fight["unseen"] == ["pc"]
    assert "By surprise: Hero." in notes
    fight, _ = begin(9)
    assert fight["first"] == "foes" and "unseen" not in fight
    fight, notes = begin(10, "foe")
    assert "caught" not in fight
    assert "unseen" not in fight and not any(n.startswith("By surprise") for n in notes)
    assert any("The foes surprise no one" in n for n in notes)
    _, notes = begin(9, "foe")
    assert "By surprise: Foe." in notes


def test_foes_caught_unaware_lose_their_first_turn(rs):  # noqa: F811
    state = _state(rs, weapon="Club", features=["old campaigner"], presence=0)
    done = _start(rs, state, Labels(presence=10))
    (card,) = rs.roll_cards(done)
    assert (card.title, card.outcome) == ("Hero · old campaigner", "Pass")
    assert card.notes == ("The foes lose their first turn.",)
    struck = []
    for _ in range(2):
        done = _do(state, rs.resolve_attacks(START, None, state, Labels()))
        struck.append(len(done.details["attacks"]))
    assert struck == [0, 1]


def _party(rs, **mate) -> dict:  # noqa: F811
    state = _state(rs, weapon="Club", features=["loud captain"], agility=20)
    hero = {**state["entities"]["pc"], "name": "Mate", "features": [], "luck": 0, **mate}
    state["entities"]["mate"] = hero
    state["scene"]["present"].append("mate")
    return state


def test_a_leader_gives_each_of_the_others_one_better_roll(rs):  # noqa: F811
    state = _party(rs)
    state["party"].append("mate")
    done = _start(rs, state, Labels(initiative=6, captain=3))
    (card,) = [c for c in rs.roll_cards(done) if c.title == "Hero · loud captain"]
    assert (card.outcome, card.notes) == ("+3", ("Each ally may add it to one roll.",))
    chars = state["entities"]
    assert (sheet.inspired(chars["pc"]), sheet.inspired(chars["mate"])) == (0, 3)
    swing = Action("attack", "mate", {"target": "foe"}, (Foe("foe"),))
    missed = rs.resolve(swing, state, Script(9))
    (choice,) = rs.choices(swing, missed, state)
    assert (choice.label, choice.hint) == (
        "Add 3 (inspired)",
        "Once this fight. The roll succeeds.",
    )
    assert rs.choices(swing, rs.resolve(swing, state, Script(8)), state) == []  # no use to them
    hit = rs.choose(swing, missed, Pick("inspired"), state, Script(2))
    assert hit.success and hit.details["test"]["dr"] == 12
    assert rs.roll_cards(hit)[0].parts[0].lines[-1] == ("Inspired", "+3")
    assert rs.choices(swing, hit, state) == []
    _do(state, hit)
    assert sheet.inspired(chars["mate"]) == 0
    assert rs.choices(swing, rs.resolve(swing, state, Script(9)), state) == []


def test_luck_and_a_leaders_words_can_both_go_into_one_roll(rs):  # noqa: F811
    state = _party(rs, luck=2, inspired=3)
    state["party"].append("mate")
    swing = Action("attack", "mate", {"target": "foe"}, (Foe("foe"),))
    done = rs.resolve(swing, state, Script(6))
    offered = [(c.id, c.hint) for c in rs.choices(swing, done, state)]
    assert offered[0] == ("inspired", "Once this fight. Fails unless you spend luck too.")
    short = rs.choose(swing, done, Pick("inspired"), state, Script())
    assert short.summary == "Mate attacks Foe: miss. Mate adds 3: not enough"
    for pick in (Pick("luck", "dr"), Pick("inspired")):
        assert not done.success
        done = rs.choose(swing, done, pick, state, Script(2))
    assert done.success and done.details["test"]["dr"] == 8
    _do(state, done)
    assert (state["entities"]["mate"]["luck"], state["entities"]["mate"]["inspired"]) == (1, 0)


def test_a_leaders_words_stop_a_blow_only_when_they_are_enough(rs):  # noqa: F811
    state = _party(rs, inspired=3, agility=0)
    state["party"].append("mate")
    wait, nothing = Action("test", "mate", {}, (Foe("foe"),)), Resolution(True, "")
    offered = rs.defence_choices(wait, nothing, state, Labels(defence=9))
    assert "defend:inspired" in [c.id for c in offered]
    assert not rs.defence_choices(wait, nothing, state, Labels(defence=8))
    pick = {"choice": "defend:inspired", "phase": "after"}
    picked = Resolution(True, "", details={"picks": [pick]})
    done = rs.resolve_attacks(wait, picked, state, Labels(defence=9))
    assert not done.details["attacks"][0]["hit"]
    _do(state, done)
    assert state["entities"]["mate"]["inspired"] == 0


def test_an_ally_of_the_moment_uses_it_when_it_saves_a_roll(rs):  # noqa: F811
    state = _party(rs, inspired=3, **{ALLY: True})
    done = rs.resolve_attacks(START, None, state, Labels(mate=9))
    assert "Mate takes heart from what was said." in done.details["notes"]
    assert "Mate strikes at Foe: hit" in " ".join(done.details["notes"])
    missed = rs.resolve_attacks(START, None, state, Labels(mate=8))
    assert "Mate takes heart from what was said." not in missed.details["notes"]


def test_a_breath_stuns_once_an_hour_and_a_drink_gives_it_back(rs):  # noqa: F811
    state = _state(rs, features=["foul breath"])
    button = "power:Breathe on them"

    def shown():
        return next(b for b in rs.panel("pc", state).buttons if b.id == button)

    assert shown().enabled and shown().label == "Breathe on them"
    action = rs.press("pc", button, "foe", state)
    _do(state, rs.resolve(action, state, Script()))
    assert rs.cannot_act(Action("test", "foe"), state)
    assert "attacks" in (done := rs.resolve_attacks(action, None, state, Dice(1))).details
    assert done.details["attacks"] == []
    assert not shown().enabled and shown().reason == "Used this hour."
    again = Action("use_power", "pc", {"power": "Breathe on them", "targets": ["foe"]})
    assert not rs.resolve(again, state, Script()).success
    state["entities"]["pc"]["items"] = {"Beer": 1}
    assert shown().enabled and shown().roll == "Uses 1 Beer"
    done = _do(state, rs.resolve(again, state, Script()))
    assert done.summary.endswith("Hero drinks the Beer first. Foe is stunned for 1 round")
    assert not state["entities"]["pc"]["items"].get("Beer")


def test_on_a_board_a_breath_needs_someone_close(rs):  # noqa: F811
    state = _field(rs, "A1", "C1", pc={"features": ["foul breath"]})
    state["scene"] = {"present": ["pc", "foe"]}
    action = rs.press("pc", "power:Breathe on them", "foe", state)
    done = rs.resolve(action, state, Script())
    assert "Hero closes in on Thug." in done.details["notes"]
    state = _apply(state, done)
    assert state["fight"]["moved"]["pc"] == 1 and state["fight"]["board"]["at"]["pc"] != [0, 0]
    state["fight"]["board"]["at"]["pc"] = [0, 0]
    plain = {"power": "Breathe on them"}
    late = rs.resolve(action, state, Script())  # used this hour, so nobody walks for it
    assert not late.success and not late.details["notes"][0].startswith("Hero closes in")
    for whom in ({"target": "foe"}, {"targets": ["foe"]}):  # either way, someone far is too far
        far = _field(rs, "A1", "J1", pc={"features": ["foul breath"]})
        far["scene"] = {"present": ["pc", "foe"]}
        far["fight"]["moved"] = {"pc": 5}
        with pytest.raises(IntentError, match="out of reach"):
            rs.resolve(replace(action, params={**plain, **whom}), far, Script())


def test_a_blade_on_the_gun_strikes_while_they_reload(rs):  # noqa: F811
    gun = "Hand cannon"
    more = {"features": ["pike on the gun"], "strength": 0, "items": {rs.pack.gear.shot: 3}}
    state = _state(rs, weapon=gun, loaded=[], **more)
    plain = _state(rs, weapon=gun, loaded=[], items=more["items"])
    assert "reload_stab" not in [b.id for b in rs.panel("pc", plain).buttons]
    action = rs.press("pc", "reload_stab", "foe", state)
    done = rs.resolve(action, state, Script(12, 4))
    assert done.player_attack.damage == 4 and done.details["test"]["ability"] == "Strength"
    assert "reload" in done.summary and "Hero stabs at Foe: hit for 4" in done.summary
    assert rs.hit_chance("pc", "reload_stab", "foe", state).percent == 45
    before = state["entities"]["pc"].get("reloading") or {}
    state["entities"]["pc"]["luck"] = 1
    missed = rs.resolve(action, state, Script(9))
    hit = rs.choose(action, missed, Pick("luck", "dr"), state, Script(3))
    assert hit.success and hit.summary.startswith("Hero")
    _do(state, hit)
    pc = state["entities"]["pc"]
    assert gun in pc["loaded"] or pc["reloading"] != before
    state["entities"]["pc"].update(loaded=[], features=["pike on the gun"] * 2)
    assert rs.resolve(action, state, Script(12, 6)).player_attack.damage == 6
    with pytest.raises(IntentError):
        rs.resolve(Action("reload", "pc", {"target": "foe"}), plain, Script(12, 4))


def test_a_cook_heals_with_food_and_makes_more_of_a_dead_animal(rs):  # noqa: F811
    state = _state(rs, features=["camp cook"], hp=2, items={"Smoked fish": 1})
    eat = rs.press("pc", "power:Eat smoked fish", "pc", state)
    _do(state, rs.resolve(eat, state, Script(3)))
    pc = state["entities"]["pc"]
    assert pc["hp"] == 5 and not pc["items"].get("Smoked fish")
    shown = next(b for b in rs.panel("pc", state).buttons if b.id == "power:Eat smoked fish")
    assert (shown.enabled, shown.reason) == (False, "No Smoked fish left.")
    cook = Action("use_power", "pc", {"power": "Smoke the meat", "targets": ["foe"]})
    beast = state["entities"]["foe"]
    beast["creature"] = "animal"
    with pytest.raises(IntentError):  # still alive
        rs.resolve(cook, state, Script(2))
    beast.update(hp=0, dead=True)
    _do(state, rs.resolve(cook, state, Script(2)))
    assert pc["items"]["Smoked fish"] == 2
    with pytest.raises(IntentError):  # nothing left on it
        rs.resolve(cook, state, Script(2))
    pc["features"] *= 2
    _do(state, rs.resolve(eat, state, Script(4)))
    assert pc["hp"] == 9


def test_a_skill_learned_later_brings_its_things_once(rs):  # noqa: F811
    food = {"Smoked fish": Roll(1, 8)}
    table = Table("t", 1, (Row(1, 1, "", feature="camp cook", items=food),))
    changes = Changes(_state(rs, items={}))
    for _ in range(2):
        growth._new_feature(rs.pack, changes, "pc", table, Labels(smoked=5))
    assert changes["pc"]["items"] == {"Smoked fish": 5}
    assert changes["pc"]["features"].count("camp cook") == 2
