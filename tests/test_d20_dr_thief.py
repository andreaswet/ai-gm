"""Skills of a thief: tests on a subject, blows from the shadows, leaps, luck that comes back,
a brew for the blade, and cards drawn for a skill taken again (D-365, issue #1161)."""

from __future__ import annotations

import pytest
from test_d20_dr_bouts import _attack, _do, _state, rs  # noqa: F401
from test_d20_dr_ground import Script
from test_d20_dr_ground import _state as _field

from aigm.ruleset import Action, IntentError, Pick
from aigm.rulesets.d20_dr import cards, features, fight, growth, sheet
from aigm.rulesets.d20_dr.creation import Row, Table
from aigm.rulesets.d20_dr.sheet import Changes

UNSEEN = {"round": 1, "unseen": ["pc"]}
TEN, NINE, JOKER = 9, 8, 53  # the ten and the nine of spades, and a joker


def test_a_test_on_its_subject_is_easier_and_more_so_when_taken_again(rs):  # noqa: F811
    def dr(about: str | None, *taken: str) -> int:
        params = {"ability": "agility", **({"about": about} if about else {})}
        state = _state(rs, features=list(taken))
        return rs.resolve(Action("test", "pc", params), state, Script(10)).details["test"]["dr"]

    skill = "light fingers"
    assert [dr("traps"), dr(None, skill), dr("traps", skill)] == [12, 12, 8]
    assert dr("picking pockets", skill, skill) == 6


def test_a_blow_from_the_shadows_is_a_sure_critical_hit(rs):  # noqa: F811
    state = _state(rs, weapon="Club", features=["from the shadows"], fight=UNSEEN)
    hit = _attack(rs, state, 12, 3)
    assert hit.details["test"]["ability"] == "Agility" and hit.player_attack.damage == 6
    assert "(critical)" in hit.summary
    assert hit.details["more"] == ["from the shadows: a sure critical hit."]
    missed = _attack(rs, state, 11, 15, 3)
    assert missed.details["test"]["ability"] == "Strength" and missed.player_attack.damage == 3
    assert missed.details["more"] == ["from the shadows: d20 11 +0 vs DR 12, seen."]
    seen = _attack(rs, _state(rs, weapon="Club", features=["from the shadows"]), 12, 3)
    assert seen.details["test"]["ability"] == "Strength"
    chance = rs.hit_chance("pc", "attack", "foe", state)
    assert chance is not None and chance.percent == 70  # 45, and 45 of the 55 left
    assert chance.reasons[0].startswith("from the shadows: 45% sure critical, else Strength")
    state["entities"]["pc"]["features"] *= 2
    assert _attack(rs, state, 10, 3).details["test"]["dr"] == 10


def test_a_leap_rolls_agility_and_hits_harder(rs):  # noqa: F811
    state = _state(rs, weapon="Club", features=["flying leap"] * 2, strength=-3)
    action = rs.press("pc", "attack_leap", "foe", state)
    result = rs.resolve(action, state, Script(10, 3))
    assert result.details["test"]["dr"] == 10 and result.player_attack.damage == 6
    assert result.summary == "Hero leaps at Foe: hit for 6"
    plain = _state(rs, weapon="Club")
    assert "attack_leap" not in [b.id for b in rs.panel("pc", plain).buttons]
    with pytest.raises(IntentError):
        rs.press("pc", "attack_leap", "foe", plain)


def test_on_a_board_a_leap_needs_a_run_up(rs):  # noqa: F811
    state = _field(rs, "A1", "B1", pc={"features": ["flying leap"]})

    def button():
        return next(b for b in rs.panel("pc", state).buttons if b.id == "attack_leap")

    assert not button().enabled and "run-up" in button().reason
    with pytest.raises(IntentError):
        leap = Action("attack", "pc", {"target": "foe", "leap": True})
        rs.resolve(leap, state, Script(15, 1))
    state["fight"]["moved"] = {"pc": 1}
    assert button().enabled


def _lucky(rs, card: int, *more: int, times: int = 1, luck: int = 2):  # noqa: F811
    """A failed test on which one point of luck is spent, and the card it draws."""
    state = _state(rs, features=["old debt"] * times, luck=luck)
    action = Action("test", "pc", {"ability": "agility"})
    first = rs.resolve(action, state, Script(9))
    pick = Pick("luck", "dr")
    done = rs.choose(action, first, pick, state, Script(card, *more))
    _do(state, done)
    return state["entities"]["pc"], done


def test_luck_spent_comes_back_on_a_high_card(rs):  # noqa: F811
    hero, done = _lucky(rs, TEN)
    assert hero["luck"] == 2 and done.success
    card = rs.roll_cards(done)[-1]
    assert (card.title, card.outcome, card.slip) == ("Hero · old debt", "+1 luck", True)
    assert card.notes == ("Hero draws the 10 of spades.",)
    assert _lucky(rs, NINE - 1)[0]["luck"] == 1
    assert _lucky(rs, NINE - 1, times=2)[0]["luck"] == 2


def test_a_joker_may_take_everything(rs):  # noqa: F811
    assert _lucky(rs, JOKER, 5)[0]["luck"] == 0
    assert _lucky(rs, JOKER, 12)[0]["luck"] == 3
    assert _lucky(rs, JOKER, 20)[0]["luck"] == 4
    hero, done = _lucky(rs, JOKER, 1)
    assert sheet.is_dead(hero) and rs.roll_cards(done)[-1].outcome == "dead"
    before = _state(rs, features=["old debt"], luck=3)  # nor is there anything more to spend
    assert rs.choices(Action("test", "pc", {"ability": "agility"}), done, before) == []


def test_a_second_spend_starts_from_what_the_first_left(rs):  # noqa: F811
    state = _state(rs, weapon="Club", features=["old debt"], luck=1)
    action = Action("attack", "pc", {"target": "foe"})
    first = rs.resolve(action, state, Script(9))
    once = rs.choose(action, first, Pick("luck", "dr"), state, Script(2, TEN))
    assert rs.choices(action, once, state)  # the one point came back
    twice = rs.choose(action, once, Pick("luck", "max"), state, Script(NINE - 5))
    _do(state, twice)
    assert state["entities"]["pc"]["luck"] == 0
    assert [c.outcome for c in rs.roll_cards(twice)[1:]] == ["+1 luck", "no luck back"]
    assert sum("draws" in n for n in twice.details["notes"]) == 2


def test_luck_spent_in_defence_draws_too(rs):  # noqa: F811
    state = _state(rs, features=["old debt"], luck=1)
    changes = Changes(state)
    blow = fight.foe_attacks(state["entities"]["foe"], rs.pack)[0]
    spend = fight.Defence(luck=True)
    fight.defend(rs.pack, changes, "pc", "foe", blow, Script(3, 4, 2, TEN), spend, pc=True)
    assert changes["pc"]["luck"] == 1 and changes.cards[0]["outcome"] == "+1 luck"


def test_each_melee_hit_puts_a_serving_of_the_brew_in_the_wound(rs):  # noqa: F811
    pack = {"weapon": "Club", "items": {"Black brew": 2}, "features": ["swamp brewer"]}
    state = _state(rs, **pack)
    done = _do(state, _attack(rs, state, 15, 1, 13, 4))
    assert state["entities"]["foe"]["hp"] == 25
    assert done.summary.endswith("hit for 1. Black brew in the wound: Foe loses 4 HP.")
    assert state["entities"]["pc"]["items"] == {"Black brew": 1}
    _do(state, _attack(rs, state, 5))
    assert state["entities"]["pc"]["items"] == {"Black brew": 1}
    resisted = _do(state, _attack(rs, state, 15, 1, 14))
    assert resisted.details["befell"] == ["Foe shrugs off the Black brew."]
    assert not state["entities"]["pc"]["items"]["Black brew"]
    state["entities"]["pc"]["items"]["Black brew"], state["entities"]["foe"]["hp"] = 2, 1
    assert _attack(rs, state, 15, 1).details["befell"] == []  # the blow was enough
    _do(state, _attack(rs, state, 15, 1))
    assert state["entities"]["pc"]["items"]["Black brew"] == 1
    state["entities"]["pc"]["items"]["Black brew"] = 0
    assert _attack(rs, state, 15, 1).details["befell"] == []


def test_a_new_batch_is_brewed_every_dawn(rs):  # noqa: F811
    state = _state(rs, features=["swamp brewer"], items={"Black brew": 1})
    state.pop("fight")
    _do(state, rs.catch_up(state, Script(3)))
    assert state["entities"]["pc"]["items"]["Black brew"] == 3
    assert rs.catch_up(state, Script(4)) is None  # once a day
    state["clock"] = 24 * sheet.HOUR + state.get("clock", 0)
    _do(state, rs.catch_up(state, Script(2)))
    assert state["entities"]["pc"]["items"]["Black brew"] == 2


def test_a_skill_taken_again_draws_a_card(rs):  # noqa: F811
    skill = "knife in the dark"
    state = _state(rs, weapon="Club", features=[skill], fight=UNSEEN)
    hero = state["entities"]["pc"]

    def drawn(*faces: int):
        hero["features"] = [skill] * (1 + len(faces))
        hero.pop(cards.DRAWN, None)
        for n in faces:
            hero[cards.DRAWN] = cards.add(hero, skill, cards.draw(Script(n), "Hero"))
        return features.by_surprise(rs.pack.features, hero, "Club")[0]

    black, red = 1, 30
    assert [str(x) for x in drawn()] == [skill, "-2", "d2"]
    assert [str(x) for x in drawn(black)] == [skill, "-3", "d2"]
    assert [str(x) for x in drawn(red, red)] == [skill, "-2", "d6"]
    assert [str(x) for x in drawn(JOKER)] == [skill, "-3", "d4"]
    hero["feature_text"] = {skill: "Strikes before anyone looks round."}
    row = rs.sheet_view(hero).sections[0].groups[0][1][0]
    assert row.label == f"{skill} ×2"
    assert row.note == "Strikes before anyone looks round. Now: DR −3 and d4 extra damage."


def test_getting_better_draws_the_card(rs):  # noqa: F811
    skill = "knife in the dark"
    changes = Changes(_state(rs, features=[skill]))
    table = Table("skills", 1, (Row(1, 1, "", feature=skill),))
    growth._new_feature(rs.pack, changes, "pc", table, Script(1, 30))
    assert changes["pc"][cards.DRAWN] == {skill: {"black": 0, "red": 1}}
    assert changes.notes[0] == f"Hero draws the 5 of hearts for {skill}."
