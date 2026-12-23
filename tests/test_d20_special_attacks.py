"""Special attacks a pack can switch on: aim, mounted charge, drop strike, knock out,
sacrifice shield and tactical retreat (D-140, issue #598)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm.dice import Dice, Roll
from aigm.ruleset import Action, Foe, IntentError, StateDelta
from aigm.rulesets.d20 import D20, equipment, schema
from aigm.rulesets.d20 import fight as fights
from aigm.rulesets.d20.pack import load_rules_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"


class Scripted(Dice):
    def __init__(self, *results: int) -> None:
        super().__init__(0)
        self._results = list(results)

    def roll(self, count: int, sides: int, label: str = "") -> tuple[int, ...]:
        if not self._results:
            return super().roll(count, sides, label)
        rolled = tuple(self._results.pop(0) for _ in range(count))
        self.log.append(Roll(label, sides, rolled))
        return rolled


def _load(folder: Path, on: bool = True) -> D20:
    text = (SAMPLE / "rules.toml").read_text()
    text = text.replace("[combat]\n", '[combat]\nfooting_skill = "Climbing"\n', 1)
    if on:
        text = text.replace("[gear]\n", "[gear]\nspecial_attacks = true\n", 1)
    (folder / "rules.toml").write_text(text)
    return D20(load_rules_pack(folder))


@pytest.fixture(scope="module")
def rules(tmp_path_factory: pytest.TempPathFactory) -> D20:
    return _load(tmp_path_factory.mktemp("pack"))


def _state(rules: D20, **pc: object) -> dict:
    fight = fights.join(None, ["pc", "orc"], ["pc"], Dice(1))
    foe = {"kind": "character", "name": "Orc", "hp": 12, "max_hp": 12, "attack": 20, "damage": 4}
    hero = {"kind": "character", **rules.new_character({"name": "Wren"}), "armor": None, **pc}
    return {
        "scene": {"location": None, "present": ["pc", "orc"], "summary": ""},
        "party": ["pc"],
        "fight": {**fight, "cards": {"pc": 1, "orc": 2}},
        "entities": {"pc": hero, "orc": foe},
    }


def _apply(state: dict, deltas: list[StateDelta]) -> dict:
    for d in deltas:
        if d.target == "@fight":
            state["fight"] = d.value
        else:
            state["entities"][d.target][d.path] = d.value
    return state


def test_the_attack_fields_appear_only_when_the_pack_switches_them_on(
    rules: D20, tmp_path: Path
) -> None:
    assert "aim" in schema.special_fields(rules.pack)
    assert schema.special_fields(_load(tmp_path, on=False).pack) == {}


def test_aiming_waits_and_gives_a_boon_on_the_next_shot_at_that_target(rules: D20) -> None:
    state = _state(rules, weapon="Sling", items={"Stones": 5})
    state["fight"]["cards"] = {"pc": 1, "orc": 2}
    aim = rules.resolve(Action("attack", "pc", {"target": "orc", "aim": True}), state, Dice(1))
    assert "takes aim" in aim.summary
    assert any(d.path == equipment.AIMING and d.value == "orc" for d in aim.deltas)
    state["entities"]["pc"][equipment.AIMING] = "orc"
    shot = rules.resolve(Action("attack", "pc", {"target": "orc"}), state, Dice(2))
    assert "aimed" in shot.details.get("boons", []) or any(
        "aimed" in str(row) for row in shot.details.get("slip", [])
    )
    assert any(d.path == equipment.AIMING and d.value is None for d in shot.deltas)


def test_doing_something_else_loses_the_aim(rules: D20) -> None:
    state = _state(rules, weapon="Sling")
    state["entities"]["pc"][equipment.AIMING] = "orc"
    other = rules.resolve(Action("test", "pc", {"skill": "Noticing"}), state, Dice(1))
    assert any(d.path == equipment.AIMING and d.value is None for d in other.deltas)


def test_aiming_needs_a_ranged_weapon(rules: D20) -> None:
    state = _state(rules, weapon="Sword")
    with pytest.raises(IntentError, match="aim"):
        rules.resolve(Action("attack", "pc", {"target": "orc", "aim": True}), state, Dice(1))


def test_a_charge_needs_a_trained_mount_and_a_run(rules: D20) -> None:
    state = _state(rules, weapon="Sword")
    with pytest.raises(IntentError, match="combat-trained mount"):
        rules.resolve(Action("attack", "pc", {"target": "orc", "charge": True}), state, Dice(1))


def test_knocking_out_needs_a_sneak_attack(rules: D20) -> None:
    state = _state(rules, weapon="Sword")
    act = Action("attack", "pc", {"target": "orc", "knock_out": True})
    with pytest.raises(IntentError, match="sneak attack"):
        rules.resolve(act, state, Dice(1))


def test_a_won_knock_out_leaves_the_target_out_and_unhurt(rules: D20) -> None:
    state = _state(rules)
    slip: list = []
    foe = {**state["entities"]["orc"], "attributes": {"GRT": 10}}
    out = rules._knock_out("orc", foe, 12, Scripted(5, 15, 3), slip, state)
    assert out and out[0].path == "asleep" and out[0].value["knocked_out"] is True
    assert rules._knock_out("orc", foe, 12, Scripted(15, 5), [], state) == []


def test_a_landed_drop_strike_adds_a_d6_shares_the_fall_and_may_floor_the_target(
    rules: D20,
) -> None:
    state = _state(rules)
    slip: list = []
    foe = {**state["entities"]["orc"], "attributes": {"FIN": 10}}
    # D6 4, a 6 m fall: 2D6 = 3+4 = 7, half rounded up 4 each; the target fails at 18.
    damage, deltas = rules._drop_hit(
        "pc", "orc", foe, 5, 6, Scripted(4, 3, 4, 18), slip, state, state["fight"]
    )
    assert damage == 5 + 4 + 4
    assert any(d.target == "pc" and d.path == "hp" for d in deltas)
    assert any(d.target == "@fight" and fights.is_prone(d.value, "orc") for d in deltas)


def test_a_failed_drop_strike_floors_the_attacker_with_the_whole_fall(rules: D20) -> None:
    state = _state(rules, weapon="Sword")
    act = Action("attack", "pc", {"target": "orc", "drop": 6})
    result = rules.resolve(act, state, Scripted(20, 3, 4))
    assert "falls" in result.summary
    assert any(d.target == "pc" and d.path == "hp" for d in result.deltas)


def test_a_drop_strike_from_below_is_refused(rules: D20) -> None:
    state = _state(rules, weapon="Sling", items={"Stones": 5})
    act = Action("attack", "pc", {"target": "orc", "drop": 3, "ranged": True})
    with pytest.raises(IntentError, match="drop"):
        rules.resolve(act, state, Dice(1))


def _foe_turn(rules: D20, choice: str) -> tuple[dict, list]:
    state = _state(rules, weapon="Sword", shield="Buckler")
    state["fight"]["cards"] = {"orc": 1, "pc": 2}
    act = Action("test", "pc", {"skill": "Climbing"}, foes=(Foe("orc"),))
    choices = rules.defence_choices(act, None, state, Scripted(1), phase="before")
    picks = {"picks": [{"choice": choice, "option": None, "phase": "before"}]}
    from aigm.ruleset import Resolution

    result = rules.resolve_attacks(
        act, Resolution(True, "", [], picks), state, Scripted(1, 4), phase="before"
    )
    return {"choices": choices, "result": result}, result.details.get("attacks", [])


def test_sacrificing_the_shield_stops_the_blow_and_breaks_it(rules: D20) -> None:
    out, attacks = _foe_turn(rules, "sacrifice")
    assert any(c.id == "sacrifice" and c.enabled for c in out["choices"])
    assert attacks and attacks[0]["defended"] and not attacks[0]["damage"]
    broken = [d for d in out["result"].deltas if d.path == "broken_weapons"]
    assert broken and "Buckler" in broken[-1].value


def test_no_sacrifice_without_the_switch(tmp_path: Path) -> None:
    off = _load(tmp_path, on=False)
    out, attacks = _foe_turn(off, "sacrifice")
    assert not any(c.id == "sacrifice" for c in out["choices"])
    assert attacks and not attacks[0]["defended"]


def test_a_tactical_retreat_needs_a_shield_and_spends_the_action(rules: D20) -> None:
    state = _state(rules, weapon="Sword")
    act = Action("move", "pc", {"meters": 4, "away_from": "orc", "retreat": True})
    with pytest.raises(IntentError, match="shield"):
        rules.resolve(act, state, Dice(1))


def test_a_tactical_retreat_with_a_shield_draws_no_free_attack(rules: D20) -> None:
    state = _state(rules, weapon="Sword", shield="Buckler")
    act = Action("move", "pc", {"meters": 4, "away_from": "orc", "retreat": True})
    dice = Dice(1)
    result = rules.resolve(act, state, dice)
    assert result.details.get("retreat") is True
    assert not any("Evading" in r.label for r in dice.log)


def test_a_tactical_retreat_needs_a_whole_shield_and_no_dash(rules: D20) -> None:
    state = _state(rules, weapon="Sword", shield="Buckler", broken_weapons=["Buckler"])
    act = Action("move", "pc", {"meters": 4, "away_from": "orc", "retreat": True})
    with pytest.raises(IntentError, match="whole shield"):
        rules.resolve(act, state, Dice(1))
    state = _state(rules, weapon="Sword", shield="Buckler")
    act = Action("move", "pc", {"meters": 4, "away_from": "orc", "retreat": True, "dash": True})
    with pytest.raises(IntentError, match="retreat and dash"):
        rules.resolve(act, state, Dice(1))


def test_only_code_takes_aim(rules: D20) -> None:
    state = _state(rules, weapon="Sling")
    delta = StateDelta("create", "pc", equipment.AIMING, "orc")
    assert not rules.validate_delta(delta, state)


def test_a_drop_strike_keeps_the_targets_spent_defence(rules: D20) -> None:
    state = _state(rules)
    foe = {**state["entities"]["orc"], "attributes": {"FIN": 10}}
    spent = {**state["fight"], "reacted": ["orc"]}
    _, deltas = rules._drop_hit("pc", "orc", foe, 5, 6, Scripted(4, 3, 4, 18), [], state, spent)
    down = [d.value for d in deltas if d.target == "@fight"][-1]
    assert fights.is_prone(down, "orc") and "orc" in down["reacted"]


def test_a_knock_out_on_an_armored_foe_never_breaks_the_weapon(rules: D20) -> None:
    for seed in range(30):
        state = _state(rules, weapon="Sword")
        state["entities"]["orc"]["natural_armor"] = 2
        state["fight"]["sneak"] = ["pc"]
        act = Action("attack", "pc", {"target": "orc", "knock_out": True})
        result = rules.resolve(act, state, Dice(seed))
        assert not any(d.path == "broken_weapons" for d in result.deltas)
        if result.success:
            assert "knock" in result.summary and "0 damage" not in result.summary
