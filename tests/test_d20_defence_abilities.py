"""Abilities at the defence pause and at the start of a round (D-093, issue #353)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm import registry
from aigm.core import FIGHT_TARGET
from aigm.dice import Dice
from aigm.ruleset import Action, Foe, IntentError, Resolution
from aigm.rulesets.d20 import D20, abilities
from aigm.rulesets.d20 import fight as fights
from aigm.rulesets.d20.npc_combat import DefendedAttack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)
ORC = {"kind": "character", "name": "Orc", "hp": 30, "max_hp": 30, "attack": 20, "damage": 4}


def _state(*names: str, kerri: tuple[str, ...] | None = None, **orc: object) -> dict:
    pcs = ["pc", "kerri"] if kerri is not None else ["pc"]
    fight = fights.join(None, [*pcs, "orc"], pcs, Dice(1))
    fight = {**fight, "cards": {"orc": 1, **{p: n for n, p in enumerate(pcs, 2)}}}
    pc = {"kind": "character", **RS.new_character({"name": "Wren"}), "abilities": list(names)}
    entities = {"pc": pc, "orc": {**ORC, **orc}}
    if kerri is not None:
        other = {"kind": "character", **RS.new_character({"name": "Kerri"})}
        entities["kerri"] = {**other, "abilities": list(kerri)}
    return {
        "scene": {"location": None, "present": list(entities), "summary": ""},
        "fight": fight,
        "entities": entities,
        "party": pcs,
    }


HOLD = Action("hold", "pc", foes=(Foe("orc"),))
AT_PC = Resolution(True, "", [], {"targets": [{"foe": "orc", "target": "pc", "phase": "before"}]})


def _choices(state: dict) -> dict:
    choices = RS.defence_choices(HOLD, AT_PC, state, Dice(4), phase="before")
    return {c.id: c for c in choices}


def _play(state: dict, *picks: tuple[str, str | None]) -> Resolution:
    rows = [{"choice": c, "option": o, "text": "", "phase": "before"} for c, o in picks]
    base = Resolution(True, "", [], {"picks": rows, "targets": AT_PC.details["targets"]})
    return RS.resolve_attacks(HOLD, base, state, Dice(4), phase="before")


def _set(result: Resolution) -> dict:
    return {(d.target, d.path): d.value for d in result.deltas if d.op == "set"}


def test_a_free_parry_works_after_the_action_is_spent_and_keeps_it() -> None:
    state = _state("Iron guard")
    state["fight"] = {**state["fight"], "reacted": ["pc"]}
    offered = _choices(state)
    assert "parry" not in offered and "dodge" not in offered  # action spent (issue #619)
    assert offered["parry+Iron guard"].enabled and "doesn't use your action" in (
        offered["parry+Iron guard"].hint
    )
    result = _play(state, ("parry+Iron guard", None))
    row = result.details["attacks"][0]
    assert (
        row["defence"] == "parry"
        and _set(result)[("pc", "wp")] == state["entities"]["pc"]["wp"] - 3
    )
    fresh = _state("Iron guard")
    kept = _play(fresh, ("parry+Iron guard", None))
    fight = [d.value for d in kept.deltas if d.target == FIGHT_TARGET][-1]
    assert "pc" not in fight.get("reacted", [])


def test_a_dodge_boon_and_its_cost() -> None:
    state = _state("Slippery", "Light feet")
    offered = _choices(state)
    assert {"dodge+Light feet", "dodge+Slippery", "dodge+Light feet+Slippery"} <= set(offered)
    result = _play(state, ("dodge+Slippery", None))
    assert _set(result)[("pc", "wp")] == state["entities"]["pc"]["wp"] - 1
    assert ["Ability", "Wren: Slippery"] in result.details["defence_slip"]
    state["entities"]["pc"]["wp"] = 0
    assert not any(c.startswith("dodge+") for c in _choices(state))


def test_a_shield_wall_parries_a_monster() -> None:
    state = _state("Shield wall", creature="monster")
    state["entities"]["pc"]["shield"] = "Buckler"
    offered = _choices(state)
    assert "parry" not in offered and offered["parry+Shield wall"].enabled
    result = _play(state, ("parry+Shield wall", None))
    assert result.details["attacks"][0]["defence"] == "parry"


def test_a_shield_wall_needs_a_shield() -> None:
    offered = _choices(_state("Shield wall"))
    assert not offered["parry+Shield wall"].enabled


def test_passing_the_blow_to_a_friend() -> None:
    state = _state("Duck behind", kerri=())
    offered = _choices(state)
    assert offered["swap:Duck behind"].options == (("kerri", "Kerri"),)
    result = _play(state, ("swap:Duck behind", "kerri"), ("take", None))
    assert result.details["attacks"][0]["target"] == "Kerri"
    assert _set(result)[("pc", "wp")] == state["entities"]["pc"]["wp"] - 3


def test_a_guardian_draws_the_blow() -> None:
    state = _state(kerri=("Bodyguard",))
    offered = _choices(state)
    assert offered["swap:Bodyguard"].options == (("kerri", "Kerri"),)
    result = _play(state, ("swap:Bodyguard", "kerri"), ("take", None))
    assert result.details["attacks"][0]["target"] == "Kerri"
    assert _set(result)[("kerri", "wp")] == state["entities"]["kerri"]["wp"] - 2
    with_nobody = _state(kerri=())
    assert "swap:Bodyguard" not in _choices(with_nobody)


def test_readying_a_round_start_ability_is_free_and_used_next_round() -> None:
    state = _state("Quick start", "Old hand")
    state["fight"] = {**state["fight"], "cards": {"orc": 2, "pc": 7}}
    ready = RS.resolve(Action("ability", "pc", {"name": "Old hand"}), state, Dice(1))
    assert _set(ready)[("pc", "ready")] == ["Old hand"] and ("pc", "wp") not in _set(ready)
    assert RS.cannot_act(Action("ability", "pc", {"name": "Old hand"}), state) is None
    with pytest.raises(IntentError, match="only in a fight"):
        RS.resolve(Action("ability", "pc", {"name": "Old hand"}), {**state, "fight": None}, Dice(1))


def test_keep_card_and_two_cards_at_the_round_start() -> None:
    table = RS.pack.abilities
    last = {"cards": {"pc": 3, "orc": 5}, "pcs": ["pc"]}
    dealt = {"cards": {"pc": 9, "orc": 3}, "pcs": ["pc"]}
    chars = {"pc": {"name": "Wren", "wp": 4, "ready": ["Old hand"]}}
    fight, changed, log = abilities.round_start(table, last, dealt, chars, Dice(1))
    assert fight["cards"] == {"pc": 3, "orc": 9} and changed["pc"] == {"ready": [], "wp": 3}
    assert log == ["Wren uses Old hand: card 3"]
    chars = {"pc": {"name": "Wren", "wp": 4, "ready": ["Quick start"]}}
    fight, changed, _ = abilities.round_start(table, last, dealt, chars, Dice(2))
    assert fight["cards"]["pc"] <= 9 and fight["cards"]["pc"] != 3
    assert changed["pc"]["wp"] == 2
    broke = {"pc": {"name": "Wren", "wp": 0, "ready": ["Quick start"]}}
    fight, changed, log = abilities.round_start(table, last, dealt, broke, Dice(2))
    assert fight["cards"]["pc"] == 9 and changed["pc"] == {"ready": []} and not log


def test_an_npc_parries_with_a_free_parry_when_its_action_is_spent() -> None:
    state = _state(
        "pc",
        foe_kind="cutpurse",
        weapon="Sword",
        skills={"Blades": 12},
        wp=4,
        abilities=["Iron guard"],
    )
    state["entities"]["pc"]["abilities"] = []
    state["fight"] = {**state["fight"], "reacted": ["orc"], "cards": {"pc": 1, "orc": 2}}
    action = DefendedAttack(
        "attack", "pc", {"target": "orc"}, (Foe("orc"),), (), "parry+Iron guard:Sword"
    )
    for seed in range(20):
        result = RS.resolve(action, state, Dice(seed))
        if result.details.get("reaction"):
            break
    assert result.details["reaction"]["how"] == "parry"
    assert _set(result)[("orc", "wp")] == 1
    assert not any(d.target == FIGHT_TARGET for d in result.deltas)


def test_a_shot_parried_with_a_blade() -> None:
    state = _state(
        "Turn the bolt",
        foe_kind="cutpurse",
        weapon="Sling",
        skills={"Slings": 20},
        attack=None,
        damage=None,
    )
    for key in ("attack", "damage"):
        del state["entities"]["orc"][key]
    state["fight"] = fights.with_distance(state["fight"], "orc", 10)
    offered = _choices(state)
    assert not offered["parry"].enabled and offered["parry+Turn the bolt"].enabled
    result = _play(state, ("parry+Turn the bolt", None))
    assert result.details["attacks"][0]["defence"] == "parry"


def _armed(case: str) -> dict:
    names = ("Iron guard", "Light feet", "Slippery", "Shield wall", "Turn the bolt")
    state = _state(*names, creature="monster") if case == "monster" else _state(*names)
    state["entities"]["pc"]["shield"] = "Buckler"
    if case == "acted":
        state["fight"] = {**state["fight"], "reacted": ["pc"]}
    return state


@pytest.mark.parametrize("case", ["monster", "acted"])
def test_every_defence_offered_is_one_the_rules_accept(case: str) -> None:
    # Issue #619: a blow that can only be dodged, or a hero whose action is spent, is not
    # offered moves the rules then refuse.
    offered = RS.defence_choices(HOLD, AT_PC, _armed(case), Dice(4), phase="before")
    ids = [c.id for c in offered]
    assert all(c.enabled for c in offered), [(c.id, c.reason) for c in offered]
    if case == "monster":
        assert "parry" not in ids and "parry+Iron guard" not in ids and "dodge" in ids
        assert "parry+Shield wall" in ids  # a shield wall still parries a monster
    else:
        assert "parry" not in ids and "dodge" not in ids and "parry+Iron guard" in ids
    for choice in offered:
        option = choice.options[0][0] if choice.options else None
        _play(_armed(case), (choice.id, option))  # refused moves would raise
