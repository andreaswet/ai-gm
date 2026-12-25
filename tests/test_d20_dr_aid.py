"""Prayers said after a roll, without an action (D-370, #1193)."""

from __future__ import annotations

import shutil

import pytest
from test_d20_dr_choices import Labels
from test_d20_dr_seafight import SAMPLE, Script

from aigm.ruleset import Action, Foe, IntentError, Pick, Resolution, RulesPackError
from aigm.rulesets.d20_dr import D20DR, with_rules_pack

ROWS = """
[prayers."Steady hand"]
effect = "aid"
roll = "d4"
[prayers."Shield prayer"]
effect = "aid"
amount = -4
[prayers.Spite]
effect = "harm"
roll = "d8"
dr = 10
"""
STEADY, SHIELD = "aid:ann:Steady hand", "aid:ann:Shield prayer"
SWING = Action("attack", "ann", {"target": "rat"}, (Foe("rat"),))
WAIT, NOTHING = Action("test", "ann", {}, (Foe("rat"),)), Resolution(True, "")


def _pack(folder, rows: str = ROWS) -> D20DR:
    shutil.copytree(SAMPLE, folder / "pack")
    rules = folder / "pack" / "rules.toml"
    rules.write_text(rules.read_text() + rows)
    return with_rules_pack(folder / "pack")


@pytest.fixture
def rs(tmp_path) -> D20DR:
    return _pack(tmp_path)


def _state(rs: D20DR, left: int | None = 3, **ann) -> dict:
    hero = {**rs.new_character({"name": "Ann"}), "kind": "character", "hp": 20, "max_hp": 20}
    hero.update({"spirit": 0, "strength": 0, "agility": 0, "luck": 0, "weapon": None})
    bo = {**hero, "name": "Bo", "prayers": []}
    hero["prayers"] = ["Steady hand", "Shield prayer", "Spite"]
    if left is not None:
        hero["_prayed"] = {"day": 0, "left": left}
    rat = {"kind": "character", "name": "Rat", "hp": 10, "max_hp": 10, "armor": 0}
    rat["attacks"] = [{"name": "bite", "damage": "d4"}]
    return {
        "entities": {"ann": {**hero, **ann}, "bo": bo, "rat": rat},
        "party": ["ann", "bo"],
        "scene": {"location": "deck", "present": ["ann", "bo", "rat"]},
        "clock": 0,
        "fight": {"first": "pcs", "round": 1, "foes": ["rat"]},
    }


def _left(done: Resolution, who: str = "ann") -> int:
    return [d.value["left"] for d in done.deltas if (d.target, d.path) == (who, "_prayed")][-1]


def _offers(rs, action, done, state) -> list[tuple]:
    return [(c.id, c.label, c.hint) for c in rs.choices(action, done, state) if c.enabled]


def test_a_die_is_added_after_a_failed_roll(rs):
    state = _state(rs)
    done = rs.resolve(SWING, state, Script(9))
    said = "Adds d4. 3 or more succeeds. 3 left today."
    assert _offers(rs, SWING, done, state) == [(STEADY, "Pray Steady hand", said)]
    hit = rs.choose(SWING, done, Pick(STEADY), state, Script(3))
    assert hit.success and _left(hit) == 2
    assert "Ann prays Steady hand." in hit.details["notes"]
    assert rs.roll_cards(hit)[0].parts[0].lines[-1] == ("Steady hand", "+3")
    assert rs.choices(SWING, hit, state) == []
    missed = rs.choose(SWING, done, Pick(STEADY), state, Script(2))
    assert not missed.success and _left(missed) == 2
    assert missed.summary.endswith("Steady hand adds 2: not enough")
    assert rs.choices(SWING, missed, state) == []  # once a roll


def test_it_is_offered_only_when_it_could_be_enough(rs):
    state = _state(rs)
    near = rs.resolve(SWING, state, Script(11))
    assert _offers(rs, SWING, near, state)[0][2] == "The roll succeeds. 3 left today."
    for d20 in (1, 7, 12):  # a natural 1, too far off, and a hit
        assert rs.choices(SWING, rs.resolve(SWING, state, Script(d20)), state) == []


def test_it_goes_together_with_luck_and_is_said_once(rs):
    state = _state(rs, luck=2)
    done = rs.resolve(SWING, state, Script(6))
    offered = _offers(rs, SWING, done, state)
    assert offered[0][2] == "Adds d4. Needs luck too. 3 left today."
    done = rs.choose(SWING, done, Pick(STEADY), state, Script(2))
    done = rs.choose(SWING, done, Pick("luck", "dr"), state, Script())
    assert done.success and _left(done) == 2
    assert done.details["notes"].count("Ann prays Steady hand.") == 1
    done = rs.choose(SWING, done, Pick("luck", "max"), state, Script())
    assert done.success and _left(done) == 2 and done.details["luck_left"] == 0
    assert ("Steady hand", "+2") in rs.roll_cards(done)[0].parts[0].lines


def test_two_prayers_are_not_reckoned_together(tmp_path):
    rs = _pack(tmp_path, ROWS + '[prayers."Third"]\neffect = "aid"\nroll = "d4"\n')
    state = _state(rs)
    state["entities"]["ann"]["prayers"].append("Third")
    done = rs.resolve(SWING, state, Script(6))  # six short
    assert rs.choices(SWING, done, state) == []
    done = rs.resolve(SWING, state, Script(8))  # four short: each could be enough
    assert [c[0] for c in _offers(rs, SWING, done, state)] == [STEADY, "aid:ann:Third"]
    done = rs.choose(SWING, done, Pick(STEADY), state, Script(1))
    assert [c[0] for c in _offers(rs, SWING, done, state)] == ["aid:ann:Third"]


def test_another_hero_there_can_say_it(rs):
    state = _state(rs)
    swing = Action("attack", "bo", {"target": "rat"}, (Foe("rat"),))
    done = rs.resolve(swing, state, Script(9))
    ((pick, label, _),) = _offers(rs, swing, done, state)
    assert label == "Ann prays Steady hand"
    assert _left(rs.choose(swing, done, Pick(pick), state, Script(3))) == 2
    state["scene"]["present"].remove("ann")
    assert rs.choices(swing, done, state) == []


def test_who_can_still_pray_says_it(rs):
    state = _state(rs, left=0)
    done = rs.resolve(SWING, state, Script(9))
    assert rs.choices(SWING, done, state) == []  # nothing else to pick
    state["entities"]["ann"]["luck"] = 1
    shut = rs.choices(SWING, done, state)[0]
    assert (shut.enabled, shut.reason) == (False, "Ann has no prayers left today.")
    state["entities"]["bo"]["prayers"] = ["Steady hand"]
    assert _offers(rs, SWING, done, state)[0][:2] == ("aid:bo:Steady hand", "Bo prays Steady hand")


def test_a_day_without_prayers_leaves_the_roll_as_it_was(rs):
    state = _state(rs, left=None, spirit=-2)
    done = rs.resolve(SWING, state, Script(9))
    assert _offers(rs, SWING, done, state)[0][2] == "Adds d4. 3 or more succeeds. Uses a prayer."
    after = rs.choose(SWING, done, Pick(STEADY), state, Script(1))
    assert not after.success and _left(after) == 0
    assert after.summary.endswith("Ann has no prayers left today")
    assert rs.choices(SWING, after, state) == []
    assert rs.roll_cards(after)[0].parts[0].lines[-1] == ("Steady hand", "none left today")


def test_a_prayer_can_help_another_prayer(rs):
    state = _state(rs)
    pray = Action("pray", "ann", {"prayer": "Spite", "targets": ["rat"]}, (Foe("rat"),))
    done = rs.resolve(pray, state, Script(8))
    assert not done.success and _left(done) == 2
    assert _offers(rs, pray, done, state)[0][2].endswith("2 left today.")
    done = rs.choose(pray, done, Pick(STEADY), state, Script(2, 5))
    assert done.success and _left(done) == 1
    with pytest.raises(IntentError, match="Steady hand is said after a roll"):
        rs.resolve(Action("pray", "ann", {"prayer": "Steady hand"}), state, Script())


def test_a_blow_is_turned_after_the_roll(rs):
    state = _state(rs)
    offered = rs.defence_choices(WAIT, NOTHING, state, Labels(defence=9))
    assert [(c.id, c.hint) for c in offered] == [
        ("defend:" + SHIELD, "The hit misses. 3 left today."),
        ("defend:" + STEADY, "Adds d4. 3 or more stops the hit. 3 left today."),
    ]
    assert rs.defence_choices(WAIT, NOTHING, state, Labels(defence=7)) == []

    def meet(pick: str, dice) -> Resolution:
        picks = [{"choice": f"defend:{pick}", "phase": "after"}]
        return rs.resolve_attacks(WAIT, Resolution(True, "", details={"picks": picks}), state, dice)

    done = meet(SHIELD, Labels(defence=9))
    assert not done.details["attacks"][0]["hit"] and _left(done) == 2
    assert rs.roll_cards(done)[-1].parts[0].lines[-1] == ("Shield prayer", "DR −4")
    assert not meet(STEADY, Labels(defence=9, steady=3)).details["attacks"][0]["hit"]
    failed = meet(STEADY, Labels(defence=9, steady=2, damage=3))
    assert failed.details["attacks"][0]["hit"] and _left(failed) == 2


def test_a_blow_brings_two_prayers_at_most_and_says_when_there_are_none(tmp_path):
    rs = _pack(tmp_path, ROWS + '[prayers."Third"]\neffect = "aid"\nroll = "d6"\n')
    state = _state(rs, left=None, spirit=-2)
    state["entities"]["ann"]["prayers"].insert(0, "Third")
    offered = rs.defence_choices(WAIT, NOTHING, state, Labels(defence=9))
    assert [c.id for c in offered] == ["defend:" + SHIELD, "defend:" + STEADY]
    assert offered[0].hint == "The hit misses. Uses a prayer."
    details = {"picks": [{"choice": "defend:" + SHIELD, "phase": "after"}]}
    done = rs.resolve_attacks(WAIT, Resolution(True, "", details=details), state, Labels(defence=9))
    assert done.details["attacks"][0]["hit"]
    (card,) = [c for c in rs.roll_cards(done) if c.title == "Ann · prayers"]
    assert (card.outcome, card.notes, card.slip) == ("none left", ("Ann can't pray today.",), True)


@pytest.mark.parametrize(
    "row",
    [
        '[prayers.Odd]\neffect = "aid"',
        '[prayers.Odd]\neffect = "aid"\nroll = "d4"\namount = -4',
        '[prayers.Odd]\neffect = "aid"\namount = 4',
        '[relics.Odd]\neffect = "aid"\nroll = "d4"',
    ],
)
def test_a_pack_with_an_odd_one_is_refused(tmp_path, row):
    with pytest.raises((RulesPackError, ValueError), match="aid"):
        _pack(tmp_path, "\n" + row + "\n")
