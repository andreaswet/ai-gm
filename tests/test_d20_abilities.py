"""Heroic and kin abilities: the engine, abilities on a roll and on their own (D-093)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm import registry
from aigm.dice import Dice
from aigm.ruleset import AbilityLists, Action, IntentError, RulesPackError
from aigm.rulesets.d20 import D20
from aigm.rulesets.d20.pack import load_rules_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)


def _state(*names: str, wp: int | None = None) -> dict:
    pc = {"kind": "character", **RS.new_character({"name": "Wren"}), "abilities": list(names)}
    if wp is not None:
        pc["wp"] = wp
    toad = {"kind": "character", "name": "Toad", "hp": 5, "max_hp": 5}
    return {
        "scene": {"location": None, "present": ["pc", "toad"], "summary": ""},
        "entities": {"pc": pc, "toad": toad},
        "party": ["pc"],
    }


def _test(state: dict, skill: str, *names: str, **extra: object) -> object:
    params = {"skill": skill, "abilities": list(names), **extra}
    return RS.resolve(Action("test", "pc", params), state, Dice(7))


def _set(result: object) -> dict:
    return {(d.target, d.path): d.value for d in result.deltas if d.op == "set"}


def test_passive_abilities_raise_max_hp_and_wp_when_added() -> None:
    plain = RS.new_character({"name": "A"})
    pack = RS.pack
    from aigm.rulesets.d20 import abilities

    sheet = abilities.grant(pack.abilities, plain, ["Stout", "Steady mind", "Stout"])
    assert sheet["max_hp"] == plain["max_hp"] + 4 and sheet["hp"] == plain["hp"] + 4
    assert sheet["max_wp"] == plain["max_wp"] + 2 and sheet["wp"] == plain["wp"] + 2
    assert sheet["abilities"] == ["Stout", "Steady mind", "Stout"]
    again = abilities.grant(pack.abilities, sheet, ["Steady oar", "Steady oar"])
    assert again["abilities"].count("Steady oar") == 1


def test_a_boon_ability_adds_a_boon_and_spends_wp() -> None:
    result = _test(_state("Sure-footed"), "Climbing", "Sure-footed")
    assert "Sure-footed" in result.details["boons"]
    assert _set(result)[("pc", "wp")] == RS.new_character({})["wp"] - 1
    assert ["Ability", "Sure-footed (1 WP)"] in result.details["slip"]
    assert "Wren uses Sure-footed" in RS.narration_brief(result)


def test_an_ability_needs_the_wp_the_sheet_and_the_right_skill() -> None:
    with pytest.raises(IntentError, match="needs 1 WP"):
        _test(_state("Sure-footed", wp=0), "Climbing", "Sure-footed")
    with pytest.raises(IntentError, match="doesn't have"):
        _test(_state(), "Climbing", "Sure-footed")
    with pytest.raises(IntentError, match="only on Climbing"):
        _test(_state("Sure-footed"), "Swimming", "Sure-footed")


def test_no_roll_ability_succeeds_without_dice() -> None:
    dice = Dice(7)
    state = _state("Quick exit")
    result = RS.resolve(
        Action("test", "pc", {"skill": "Sneaking", "abilities": ["Quick exit"]}), state, dice
    )
    assert result.success and dice.log == [] and result.details["no_roll"] == "Quick exit"
    assert RS.choices(Action("test", "pc", {}), result, state) == []
    with pytest.raises(IntentError, match="opposed"):
        _test(state, "Sneaking", "Quick exit", opponent={"id": "toad", "skill": "Noticing"})


def test_swap_skill_needs_the_skill_it_replaces() -> None:
    result = _test(_state("Any port"), "Stories", "Any port", instead_of="Pleading")
    assert ["Skill", "Stories instead of Pleading"] in result.details["slip"]
    with pytest.raises(IntentError, match="instead_of"):
        _test(_state("Any port"), "Stories", "Any port")


def test_boon_with_a_condition_and_its_excluded_attribute() -> None:
    result = _test(_state("Hot blood"), "Climbing", "Hot blood")
    assert "Hot blood" in result.details["boons"]
    assert any(d.op == "add" and d.value == "glum" for d in result.deltas)
    with pytest.raises(IntentError, match="WIT"):
        _test(_state("Hot blood"), "Noticing", "Hot blood")


def test_several_abilities_on_one_roll_pay_each() -> None:
    state = _state("Sure-footed", "Hot blood")
    result = _test(state, "Climbing", "Sure-footed", "Hot blood")
    assert _set(result)[("pc", "wp")] == state["entities"]["pc"]["wp"] - 2


def test_a_gm_ability_spends_wp_and_tells_the_narrator() -> None:
    state = _state("Reed-sense")
    action = Action("ability", "pc", {"name": "Reed-sense", "question": "Which path is dry?"})
    result = RS.resolve(action, state, Dice(1))
    assert result.success and _set(result)[("pc", "wp")] == state["entities"]["pc"]["wp"] - 1
    brief = RS.narration_brief(result)
    assert "as game master, give what it promises" in brief and "Which path is dry?" in brief


def test_a_gm_ability_with_a_roll_tells_nothing_on_a_failure() -> None:
    state = _state("River-wise")
    outcomes = set()
    for seed in range(30):
        result = RS.resolve(Action("ability", "pc", {"name": "River-wise"}), state, Dice(seed))
        outcomes.add(result.success)
        assert result.details["skill"] == "Noticing"
        if not result.success:
            assert "learns nothing" in RS.narration_brief(result)
            assert not result.details["gm_tells"]
    assert outcomes == {True, False}


def test_marking_prey_saves_it_with_the_clock() -> None:
    state = {**_state("Scent of prey"), "clock": 40}
    result = RS.resolve(
        Action("ability", "pc", {"name": "Scent of prey", "target": "toad"}), state, Dice(1)
    )
    assert _set(result)[("pc", "prey")] == {"id": "toad", "at": 40}
    with pytest.raises(IntentError, match="creature present"):
        RS.resolve(Action("ability", "pc", {"name": "Scent of prey"}), state, Dice(1))


def test_roll_abilities_cant_be_used_on_their_own() -> None:
    with pytest.raises(IntentError, match="used on a roll"):
        RS.resolve(Action("ability", "pc", {"name": "Sure-footed"}), _state("Sure-footed"), Dice(1))


def test_the_drawer_lists_abilities_with_use_buttons_and_reasons() -> None:
    assert isinstance(RS, AbilityLists)
    state = _state("Stout", "Sure-footed", "Reed-sense", "Scent of prey", wp=0)
    rows = {r.name: r for r in RS.ability_rows("pc", state)}
    assert rows["Stout"].use is None and rows["Stout"].note == "Always on."
    assert rows["Sure-footed"].use is None and "roll" in rows["Sure-footed"].note
    assert rows["Reed-sense"].use is not None and not rows["Reed-sense"].use.enabled
    assert "needs 1 WP" in rows["Reed-sense"].use.reason
    state["entities"]["pc"]["wp"] = 5
    rows = {r.name: r for r in RS.ability_rows("pc", state)}
    assert rows["Scent of prey"].use.options == (("toad", "Toad"),)
    action = RS.press("pc", "ability:Scent of prey", "toad", state)
    assert action == Action("ability", "pc", {"name": "Scent of prey", "target": "toad"})
    with pytest.raises(IntentError):
        RS.press("pc", "ability:Stout", None, state)


def test_the_schema_offers_abilities_from_the_pack() -> None:
    options = RS.action_schema()["oneOf"]
    test = next(o for o in options if o["properties"]["kind"]["const"] == "test")
    assert "Sure-footed" in test["properties"]["params"]["properties"]["abilities"]["items"]["enum"]
    use = next(o for o in options if o["properties"]["kind"]["const"] == "ability")
    assert {"Reed-sense", "River-wise", "Scent of prey"} <= set(
        use["properties"]["params"]["properties"]["name"]["enum"]
    )


def test_the_pack_checks_abilities(tmp_path: Path) -> None:
    manifest = (SAMPLE / "rules.toml").read_text()
    for wrong, message in (
        ('effect = "mark_prey"', "effect must be one of"),
        ('skills = ["Climbing"]', "skills must list skills"),
    ):
        broken = manifest.replace(wrong, wrong.replace("mark_prey", "fly").replace("Climb", "X"))
        (tmp_path / "rules.toml").write_text(broken)
        with pytest.raises(RulesPackError, match=message):
            load_rules_pack(tmp_path)
    (tmp_path / "rules.toml").write_text(
        manifest.replace('weapon = "Sword"\n', 'weapon = "Sword"\nabilities = ["Stout"]\n', 1)
    )
    pack = load_rules_pack(tmp_path)
    sheet = D20(pack).new_character({"name": "B"})
    assert sheet["abilities"] == ["Stout"]
    assert sheet["max_hp"] == pack.character["attributes"][pack.hp_attribute] + 2


def test_a_no_roll_ability_is_for_the_user_alone() -> None:
    state = _state("Quick exit")
    state["entities"]["kerri"] = {"kind": "character", **RS.new_character({"name": "Kerri"})}
    state["scene"]["present"].append("kerri")
    state["party"] = ["pc", "kerri"]
    with pytest.raises(IntentError, match="alone"):
        _test(state, "Sneaking", "Quick exit", group=["kerri"])


def test_a_no_roll_ability_can_take_time() -> None:
    time = {"unit": "stretch", "reason": "a long way round"}
    params = {"skill": "Sneaking", "abilities": ["Quick exit"], "time": time}
    result = RS.resolve(Action("test", "pc", params), _state("Quick exit"), Dice(7))
    assert result.success and "A stretch passes" in result.summary


def test_the_drawer_puts_usable_abilities_first_and_folds_the_rest_with_reasons() -> None:
    """Issue #584: the ruleset decides what is usable; the drawer keeps that order."""
    from aigm.session.campaign import sort_abilities

    names = ("Stout", "Sure-footed", "Reed-sense", "Scent of prey", "Steady mind")
    state = _state(*names, wp=5)
    groups, shut, notes = sort_abilities(RS.ability_rows("pc", state))
    (group, rows) = groups[0]
    assert len(groups) == 1 and group == "" and shut == ()
    assert [r.name for r in rows] == ["Reed-sense", "Scent of prey"]  # Use buttons only
    assert [r.name for r in notes] == ["Stout", "Sure-footed", "Steady mind"]  # ruleset order
    state["scene"]["present"] = ["pc"]  # nobody left to mark
    _, shut, _ = sort_abilities(RS.ability_rows("pc", state))
    assert [(r.name, r.use.reason) for r in shut] == [("Scent of prey", "Nobody here to mark.")]
    state["entities"]["pc"]["wp"] = 0
    groups, shut, notes = sort_abilities(RS.ability_rows("pc", state))
    assert groups == () and [r.name for r in notes] == ["Stout", "Sure-footed", "Steady mind"]
    assert [(r.name, r.cost) for r in shut] == [("Reed-sense", "1 WP"), ("Scent of prey", "1 WP")]
    assert all("needs 1 WP" in r.use.reason for r in shut)


def test_a_use_button_makes_the_same_action_as_typing_the_ability() -> None:
    state = _state("Reed-sense", wp=5)
    pressed = RS.press("pc", "ability:Reed-sense", None, state)
    typed = Action("ability", "pc", {"name": "Reed-sense"})
    assert pressed == typed
    assert RS.resolve(pressed, state, Dice(3)) == RS.resolve(typed, state, Dice(3))
