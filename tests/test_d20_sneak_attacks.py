"""Sneak attacks (book p. 43, issue #410): a Sneaking roll before a surprise, then a first
blow with a boon that can't be parried or dodged, one more die from a subtle weapon, one
attacker against one target."""

from __future__ import annotations

from pathlib import Path

from test_d20_foe_moves import Scripted, _rook

from aigm.dice import Dice
from aigm.ruleset import Action, Foe, Resolution
from aigm.rulesets.d20 import with_rules_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = with_rules_pack(SAMPLE)


def _state(fight: bool = False) -> dict:
    wren = {"kind": "character", **RS.new_character({"name": "Wren"}), "weapon": "Dirk"}
    wren["skills"] = {**wren.get("skills", {}), "Sneaking": 12, "Blades": 12}
    ash = {"kind": "character", **RS.new_character({"name": "Ash"}), "weapon": "Dirk"}
    state: dict = {
        "entities": {"p": wren, "ash": ash, "rook": _rook("Rook", hp=30, max_hp=30)},
        "scene": {"location": None, "present": ["p", "ash", "rook"], "summary": ""},
        "party": ["p", "ash"],
    }
    if fight:
        state["fight"] = {
            "round": 1,
            "pcs": ["p", "ash"],
            "fighters": ["p", "ash", "rook"],
            "joining": [],
            "cards": {"p": 1, "ash": 2, "rook": 3},
            "distance": {"rook": 0},
            "sneak": ["p", "ash"],
        }
    return state


def _begin(dice: Dice, picks: list[dict] | None = None) -> Resolution:
    action = Action("freeform", "p", foes=(Foe("rook"),), surprise=("p",))
    details = {"picks": [{**p, "phase": "before"} for p in picks or []]}
    return RS.resolve_attacks(action, Resolution(True, "", [], details), _state(), dice, "before")


def _fight(result: Resolution) -> dict:
    return [d.value for d in result.deltas if d.target == "@fight"][-1]


def test_a_good_sneaking_roll_keeps_the_surprise() -> None:
    action = Action("freeform", "p", foes=(Foe("rook"),), surprise=("p",))
    stub = Resolution(True, "", [], {})
    (card,) = RS.defence_choices(action, stub, _state(), Scripted(3), "before")
    assert card.id == "card"
    result = _begin(Scripted(3), [{"choice": "card", "option": "6"}])
    fight = _fight(result)
    assert fight["cards"]["p"] == 6 and fight["sneak"] == ["p"]
    assert result.details["sneaking"][0]["success"] is True
    assert "sneaks up unnoticed" in RS.narration_brief(result)


def test_a_failed_sneaking_roll_draws_a_card_as_usual() -> None:
    action = Action("freeform", "p", foes=(Foe("rook"),), surprise=("p",))
    stub = Resolution(True, "", [], {})
    assert not any(
        c.id == "card" for c in RS.defence_choices(action, stub, _state(), Scripted(18), "before")
    )
    result = _begin(Scripted(18))
    assert "sneak" not in _fight(result)
    assert "surprise" not in result.details
    assert "is noticed while sneaking up" in RS.narration_brief(result)


def _strike(state: dict, actor: str, dice: Dice) -> Resolution:
    return RS.resolve(Action("attack", actor, {"target": "rook"}), state, dice)


def test_the_first_blow_after_sneaking_up_has_a_boon_no_defence_and_a_subtle_die() -> None:
    state = _state(fight=True)
    # Attack (boon: two dice, keep the 2), Dirk 3, sneak die 4, no parry roll from Rook.
    dice = Scripted(2, 9, 3, 4)
    result = _strike(state, "p", dice)
    assert "sneak attack" in result.details["boons"] and result.details["sneak"] is True
    assert result.details["attack"]["hit"] is True
    assert "Wren sneak attack" in [r.label for r in dice.log]
    assert not any("Rook" in r.label for r in dice.log)  # no parry or dodge
    # The card's dice (D-155): both d20s, the Dirk's die, the damage bonus and the sneak die.
    shown = [(die.sides, die.face) for die in RS.roll_cards(result)[0].dice]
    assert shown == [(20, 2), (20, 9), (4, 3), (4, 4), (4, 4)]
    fight = _fight(result)
    assert fight["sneak"] == ["ash"] and fight["sneaked"] == ["rook"]


def test_one_sneak_attack_per_target() -> None:
    state = _state(fight=True)
    state["fight"].update(sneaked=["rook"], cards={"ash": 1, "p": 2, "rook": 3})
    result = _strike(state, "ash", Dice(5))
    assert "sneak attack" not in result.details["boons"] and "sneak" not in result.details
    assert "ash" not in _fight(result)["sneak"]


def test_no_sneak_attack_without_the_sneaking_roll() -> None:
    state = _state(fight=True)
    state["fight"]["sneak"] = []
    result = _strike(state, "p", Dice(5))
    assert "sneak attack" not in result.details["boons"]
