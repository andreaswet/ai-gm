"""The dice panel's cards (D-062): d20 attacks and tests, and old saves that lack facts."""

from __future__ import annotations

from aigm.ruleset import Action, CardHealth, CardPart, CardVersus, Resolution
from tests.test_d20_attacks import RS, Scripted, _attack, _foe_hits, _order, _state


def test_a_player_hit_shows_the_roll_the_target_number_the_damage_and_hp() -> None:
    # Wren: Blades 12 with a broadsword; rolls 5, the d8 gives 4, the d4 bonus 3; Leather 1.
    (card,) = RS.roll_cards(_attack(_state(armor="Leather"), Scripted(5, 4, 3)))
    assert (card.title, card.outcome, card.good) == ("Wren → Orc", "Hit", True)
    assert card.parts[0] == CardPart("Blades roll", "5", (("d20", "5"),))
    assert card.versus == CardVersus("5", "12", "made it by 7", True)
    damage = card.parts[-1]
    assert damage.label == "Damage" and damage.total.startswith("6")
    assert ("Bonus", "+3") in damage.lines and ("Armor", "-1") in damage.lines
    assert card.health == (CardHealth("Orc", 12, 6, 12),)


def test_a_miss_and_a_boon_show_every_die_and_which_was_kept() -> None:
    (card,) = RS.roll_cards(_attack(_state(), Scripted(15)))
    assert (card.outcome, card.good, card.health) == ("Miss", False, ())
    assert card.versus is not None and card.versus.margin == "missed by 3"
    result = _attack(_state(), Scripted(17, 15))
    result.details["dice"], result.details["boons"] = [17, 15], ["Orc is prone"]
    lines = RS.roll_cards(result)[0].parts[0].lines
    assert lines[0] == ("2 d20s rolled", "17, 15") and ("Boon", "Orc is prone") in lines


def test_a_foe_attack_shows_the_defence_roll_and_the_hp_it_cost() -> None:
    _, taken = _foe_hits(_order(_state()), "take")
    (card,) = RS.roll_cards(taken)
    assert (card.title, card.outcome) == ("Orc → Wren", "Hit")
    assert card.versus == CardVersus("5", "20", "made it by 15", True)
    hp = taken.details["attacks"][0]["hp_before"]
    assert card.health == (CardHealth("Wren", hp, hp - 3, card.health[0].most),)
    _, parried = _foe_hits(_order(_state()), "parry", dice=Scripted(5, 3))
    (card,) = RS.roll_cards(parried)
    assert card.outcome == "Stopped" and card.parts[1].label == "Wren's parry"
    assert "Wren stops the blow with a parry." in card.notes


def test_a_test_card_names_the_skill_and_the_margin() -> None:
    state = _state()
    del state["fight"]
    action = Action("test", "pc", {"skill": "Climbing"})
    (card,) = RS.roll_cards(RS.resolve(action, state, Scripted(1)))
    assert (card.title, card.outcome, card.good) == ("Climbing", "Success", True)
    assert card.versus is not None and card.versus.margin == "natural 1, a special success"


def test_an_old_save_without_the_new_facts_still_gets_cards() -> None:
    old = Resolution(
        True,
        "",
        details={
            "roll": 4,
            "attack": {"name": "Wren", "target": "Orc", "hit": True, "damage": 2},
            "attacks": [{"name": "Orc", "hit": False, "damage": 0}, "junk"],
            "defender": "Wren",
            "harm": [{"name": "Orc"}],
        },
    )
    own, foe = RS.roll_cards(old)
    assert own.versus is None and own.health == () and foe.title == "Orc → Wren"
    assert RS.roll_cards(Resolution(True, "", details={"attacks": "junk", "roll": "x"})) == []


def test_foe_attack_cards_come_after_the_players_own() -> None:
    own = _attack(_state(), Scripted(5, 4, 3))
    _, taken = _foe_hits(_order(_state()), "take")
    both = Resolution(True, "", details={**taken.details, **own.details})
    assert [c.title for c in RS.roll_cards(both)] == ["Wren → Orc", "Orc → Wren"]
