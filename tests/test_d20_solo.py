"""The solo rules' abilities, another starting ability and the solo extra one (issue #415,
D-106). Abilities and creation data are the sample pack's, all made up."""

from __future__ import annotations

from test_d20_ferocity import RS, Scripted, _fight

from aigm.dice import Dice
from aigm.ruleset import Action, Foe, Pick, Resolution
from aigm.rulesets.d20 import fight as fights


def _lone(*abilities: str, friend: bool = False, wp: int = 9) -> dict:
    pc = {
        "kind": "character",
        **RS.new_character({"name": "Wren"}),
        "hp": 30,
        "max_hp": 30,
        "wp": wp,
        "abilities": list(abilities),
    }
    orc = {"kind": "character", "name": "Orc", "hp": 30, "max_hp": 30, "attack": 1, "damage": 2}
    entities = {"pc": pc, "orc": orc}
    if friend:
        entities["ash"] = {"kind": "character", "name": "Ash", "companion": True, "hp": 5}
    return {
        "scene": {"location": None, "present": list(entities), "summary": ""},
        "entities": entities,
        "party": ["pc"],
        "fight": None,
    }


def test_alone_means_no_other_player_character_or_living_companion_here() -> None:
    state = _lone()
    assert RS._on_own("pc", state["entities"], state)
    state = _lone(friend=True)
    assert not RS._on_own("pc", state["entities"], state)
    state["entities"]["ash"]["dead"] = True
    assert RS._on_own("pc", state["entities"], state)


def test_a_lone_hero_with_the_ability_draws_two_cards_and_takes_two_turns() -> None:
    state = _lone("Host of one")
    assert RS._lone_cards(["pc"], state["entities"], state) == {"pc": 2}
    crowded = _lone("Host of one", friend=True)
    assert RS._lone_cards(["pc"], crowded["entities"], crowded) == {}
    fight = fights.join(None, ["pc", "orc"], ["pc"], Dice(2), ferocity={"pc": 2})
    fight = {**fight, "cards": {"pc": 1, "orc": 5}, "more": {"pc": [7]}}
    state["fight"] = fight
    first = Action("hold", "pc", foes=(Foe("orc"),))
    result = RS.resolve_attacks(first, Resolution(True, "Wren waits"), state, Dice(3))
    after = _fight(result)
    assert "pc" not in after["acted"] and after["cards"]["pc"] == 7  # the orc went between
    assert "pc" not in after.get("more", {})
    state["fight"] = after
    again = RS.resolve_attacks(first, Resolution(True, "Wren waits"), state, Dice(3))
    assert _fight(again)["round"] == 2  # the second turn ends the round


def test_a_lone_push_can_pay_wp_instead_of_a_condition() -> None:
    state = _lone("Grit alone")
    test = Action("test", "pc", {"skill": "Sneaking"})
    failed = RS.resolve(test, state, Scripted(19))
    (push,) = RS.choices(test, failed, state)
    assert ("ability:Grit alone", "Grit alone: no condition, 3 WP") in push.options
    pick = Pick("push", "ability:Grit alone", "I grit my teeth")
    pushed = RS.choose(test, failed, pick, state, Scripted(1))
    assert ("wp", 6) in [(d.path, d.value) for d in pushed.deltas if d.target == "pc"]
    assert not any(d.path == "conditions" for d in pushed.deltas)
    assert ["Pushed", "Grit alone, 3 WP (I grit my teeth)"] in pushed.details["slip"]
    crowded = _lone("Grit alone", friend=True)
    (push,) = RS.choices(test, failed, crowded)
    assert not any(o.startswith("ability:") for o, _ in push.options)
    (push,) = RS.choices(test, failed, _lone("Grit alone", wp=2))
    assert not any(o.startswith("ability:") for o, _ in push.options)


def test_any_starting_ability_and_one_more_for_a_lone_start() -> None:
    draft = {"profession": "ferryhand"}
    (step,) = [s for s in RS.creation_steps(draft) if s.id == "ability"]
    families = {o.id: o.family for o in step.options}
    assert families["River-wise"] == "profession" and families["Host of one"] == "other"
    assert not any(RS.pack.abilities[o].kin for o in families)
    assert "solo_ability" not in {s.id for s in RS.creation_steps({**draft, "party_size": 2})}
    lone = RS.roll_rest({"name": "Wren", "party_size": 1}, Dice(5))
    own = RS.pack.creation.professions[lone["profession"]].abilities
    assert lone.get("ability") in (*own, None)  # a roll keeps to the profession's list
    sheet = RS.finish(lone)
    assert lone["solo_ability"] in sheet["abilities"]
