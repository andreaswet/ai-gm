"""Magic: schools, preparing and casting (D-101, issue #383)."""

from __future__ import annotations

from pathlib import Path

import pytest
from aigm_d20 import D20
from aigm_d20 import fight as fights
from aigm_d20.pack import load_rules_pack

from aigm import registry
from aigm.dice import Dice, Roll
from aigm.ruleset import Action, IntentError, Pick, Resolution, RulesPackError

SAMPLE = Path(__file__).resolve().parents[3] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)


class Scripted(Dice):
    def __init__(self, *results: int) -> None:
        super().__init__(0)
        self._results = list(results)

    def roll(
        self, count: int, sides: int, label: str = "", by: str | None = None
    ) -> tuple[int, ...]:
        if not self._results:
            return super().roll(count, sides, label)
        rolled = tuple(self._results.pop(0) for _ in range(count))
        self.log.append(Roll(label, sides, rolled))
        return rolled


def _mage(**extra: object) -> dict:
    sheet = RS.new_character({"name": "Wren"})
    sheet = {
        **sheet,
        "kind": "character",
        "skills": {**sheet["skills"], "Tidecraft": 12},
        "spells": ["Read the tide", "Still water", "Salt circle", "Long listening", "Drip"],
        "prepared": ["Read the tide", "Salt circle"],
        "items": {"Spellbook": 1, "Pinch of salt": 2},
        "weapon": "Club",
        "armor": "Leather",
        "wp": 10,
        "max_wp": 10,
    }
    return {**sheet, **extra}


def _state(fight: bool = False, **extra: object) -> dict:
    toad = {"kind": "character", "name": "Toad", "hp": 8, "max_hp": 8}
    state: dict = {
        "scene": {"location": None, "present": ["pc", "toad"], "summary": ""},
        "entities": {"pc": _mage(**extra), "toad": toad},
        "party": ["pc"],
        "clock": 0,
    }
    if fight:
        made = fights.join(None, ["pc", "toad"], ["pc"], Dice(1))
        state["fight"] = {**made, "cards": {"pc": 1, "toad": 2}, "distance": {"toad": 6}}
    return state


def _cast(state: dict, dice: Dice, spell: str, **params: object) -> Resolution:
    return RS.resolve(Action("cast", "pc", {"spell": spell, **params}), state, dice)


def _sets(result: Resolution) -> dict:
    return {(d.target, d.path): d.value for d in result.deltas if d.op == "set"}


def test_the_pack_reads_schools_and_spells() -> None:
    pack = RS.pack
    assert pack.schools == ("Tidecraft", "Emberlore")
    assert pack.skills["Tidecraft"] == "WIT"
    assert "Tidecraft" not in pack.common_skills()
    assert pack.spells["Drip"].trick and not pack.spells["Drip"].power
    assert pack.spells["Still water"].focus == "Sea glass"


def test_nobody_has_a_base_chance_in_a_school() -> None:
    plain = RS.new_character({"name": "A"})
    assert "Tidecraft" not in plain["skills"]
    state = _state()
    state["entities"]["pc"] = {**plain, "kind": "character", "spells": ["Read the tide"]}
    with pytest.raises(IntentError, match="no skill in a school"):
        _cast(state, Dice(1), "Read the tide")
    with pytest.raises(IntentError, match="no skill in Tidecraft"):
        RS.resolve(Action("test", "pc", {"skill": "Tidecraft"}), state, Dice(1))


def test_a_cast_spends_two_wp_a_level_and_rolls_the_school() -> None:
    result = _cast(_state(), Scripted(5), "Read the tide", power=3)
    assert result.success and _sets(result)[("pc", "wp")] == 4
    assert result.details["skill"] == "Tidecraft" and result.details["target"] == 12
    brief = RS.narration_brief(result)
    assert "Read the tide works" in brief and "As game master" in brief
    failed = _cast(_state(), Scripted(15), "Read the tide")
    assert not failed.success and _sets(failed)[("pc", "wp")] == 8
    assert "has no effect, though the WP is spent" in RS.narration_brief(failed)


def test_a_spell_without_levels_costs_two_and_a_trick_one_without_a_roll() -> None:
    dice = Dice(3)
    trick = _cast(_state(), dice, "Drip")
    assert trick.success and dice.log == [] and _sets(trick)[("pc", "wp")] == 9
    with pytest.raises(IntentError, match="power level"):
        _cast(_state(), Dice(1), "Read the tide", power=4)
    flat = _cast(_state(), Scripted(5), "Salt circle", power=3)
    assert _sets(flat)[("pc", "wp")] == 8


def test_a_general_spell_uses_the_best_school() -> None:
    state = _state()
    state["entities"]["pc"]["skills"]["Emberlore"] = 14
    result = _cast(state, Scripted(5), "Salt circle")
    assert result.details["skill"] == "Emberlore"


def test_an_ingredient_is_used_up_and_a_focus_is_needed() -> None:
    result = _cast(_state(), Scripted(5), "Salt circle")
    assert _sets(result)[("pc", "items")] == {"Spellbook": 1, "Pinch of salt": 1}
    with pytest.raises(IntentError, match="needs Sea glass"):
        _cast(_state(prepared=["Still water"]), Scripted(5), "Still water")
    state = _state(prepared=["Still water"], items={"Sea glass": 1, "Spellbook": 1})
    assert _cast(state, Scripted(5), "Still water").success
    gagged = _cast(_state(), Scripted(5), "Read the tide", cannot=True, cannot_reason="Gagged")
    assert not gagged.success and gagged.details["refused"] and gagged.deltas == []


def test_metal_armor_or_a_metal_weapon_at_hand_blocks_magic() -> None:
    with pytest.raises(IntentError, match="wearing the Plate"):
        _cast(_state(armor="Plate"), Scripted(5), "Read the tide")
    with pytest.raises(IntentError, match="Hookblade at hand"):
        _cast(_state(at_hand=["Hookblade"]), Scripted(5), "Read the tide")
    carried = _state(items={"Spellbook": 1, "Hookblade": 1})
    assert _cast(carried, Scripted(5), "Read the tide").success


def test_unprepared_spells_need_the_grimoire_and_rituals_take_time() -> None:
    with pytest.raises(IntentError, match="isn't prepared"):
        _cast(_state(), Scripted(5), "Long listening")
    long = _cast(_state(), Scripted(5), "Long listening", grimoire=True)
    assert long.success and "twice a shift" in long.summary
    clock = sum(d.value for d in long.deltas if d.op == "add" and d.target == "@clock")
    assert clock == 2 * 90 * 24
    with pytest.raises(IntentError, match="no grimoire"):
        _cast(_state(items={}), Scripted(5), "Long listening", grimoire=True)
    with pytest.raises(IntentError, match="not in a fight"):
        _cast(_state(fight=True, prepared=["Long listening"]), Scripted(5), "Long listening")


def test_a_grimoire_cast_in_a_fight_takes_two_turns() -> None:
    state = _state(fight=True, items={"Spellbook": 1, "Sea glass": 1})
    first = _cast(state, Scripted(5), "Still water", grimoire=True)
    assert first.details["spell"]["reading"] and "roll" not in first.details
    assert ("pc", "wp") not in _sets(first)
    reading = _sets(first)[("pc", "casting")]
    state["entities"]["pc"] = {**state["entities"]["pc"], "casting": reading}
    state["fight"] = {**state["fight"], "round": state["fight"]["round"] + 1}
    second = _cast(state, Scripted(5), "Still water", grimoire=True)
    assert second.success and _sets(second)[("pc", "casting")] is None


def test_zero_wp_draws_power_from_the_body() -> None:
    with pytest.raises(IntentError, match="drawn from the body"):
        _cast(_state(wp=0), Scripted(5), "Read the tide")
    with pytest.raises(IntentError, match="needs 2 WP; Wren has 1"):
        _cast(_state(wp=1), Scripted(5), "Read the tide", body_die=6)
    result = _cast(_state(wp=0), Scripted(4, 5), "Read the tide", body_die=6)
    assert result.success and result.details["body"] == 4
    assert _sets(result)[("pc", "hp")] == RS.new_character({})["hp"] - 4
    short = _cast(_state(wp=0), Scripted(3), "Read the tide", power=2, body_die=6)
    assert not short.success and "only 3 WP" in short.summary
    assert _sets(short)[("pc", "hp")] == RS.new_character({})["hp"] - 3


def test_a_failed_cast_can_be_pushed_but_not_a_natural_20() -> None:
    state = _state()
    action = Action("cast", "pc", {"spell": "Read the tide"})
    failed = RS.resolve(action, state, Scripted(15))
    (push,) = RS.choices(action, failed, state)
    assert push.id == "push"
    pushed = RS.choose(action, failed, Pick("push", "worn"), state, Scripted(3))
    assert pushed.success and pushed.details["spell_works"]
    assert ("pc", "conditions") in {(d.target, d.path) for d in pushed.deltas}
    demon = RS.resolve(action, state, Scripted(20))
    assert RS.choices(action, demon, state) == []


def test_a_natural_1_offers_a_pick() -> None:
    state = _state(fight=True)
    action = Action("cast", "pc", {"spell": "Read the tide", "power": 2})
    dragon = RS.resolve(action, state, Scripted(1))
    ids = [c.id for c in RS.choices(action, dragon, state)]
    assert ids == ["dragon_double", "dragon_free", "dragon_again"]
    free = RS.choose(action, dragon, Pick("dragon_free"), state, Dice(1))
    assert ("pc", "wp") not in _sets(free)
    assert RS.choices(action, free, state) == []
    again = RS.choose(action, dragon, Pick("dragon_again"), state, Dice(1))
    assert _sets(again)[("pc", "cast_again")] == state["fight"]["round"]
    calm = _state()
    outside = RS.resolve(action, calm, Scripted(1))
    assert "dragon_again" not in [c.id for c in RS.choices(action, outside, calm)]


def test_casting_again_after_a_dragon_has_a_bane_and_no_action() -> None:
    state = _state(fight=True)
    state["entities"]["pc"]["cast_again"] = state["fight"]["round"]
    state["fight"]["turn"] = {"pc": "pc", "moved": 0, "action": True, "dash": False, "free": []}
    action = Action("cast", "pc", {"spell": "Salt circle"})
    assert RS.cannot_act(action, state) is None
    result = RS.resolve(action, state, Scripted(5, 5))
    assert "a second spell at once" in result.details["banes"]
    assert result.details["free_cast"] == "again" and _sets(result)[("pc", "cast_again")] is None


def test_two_spells_in_one_action_with_the_ability() -> None:
    state = _state(fight=True, abilities=["Twin weaving"])
    turn = {"pc": "pc", "moved": 0, "action": True, "dash": False, "free": [], "cast": "Drip"}
    state["fight"]["turn"] = turn
    same = Action("cast", "pc", {"spell": "Drip", "abilities": ["Twin weaving"]})
    assert "already used their action" in (RS.cannot_act(same, state) or "")
    other = Action("cast", "pc", {"spell": "Read the tide", "abilities": ["Twin weaving"]})
    assert RS.cannot_act(other, state) is None
    result = RS.resolve(other, state, Scripted(5))
    assert result.details["free_cast"] == "second"
    assert _sets(result)[("pc", "wp")] == 10 - 3 - 2
    plain = Action("cast", "pc", {"spell": "Read the tide"})
    assert "already used their action" in (RS.cannot_act(plain, state) or "")


def test_range_is_a_hard_limit_in_a_fight() -> None:
    state = _state(fight=True, prepared=["Read the tide"])
    assert _cast(state, Scripted(5), "Read the tide", target="toad").success
    state["fight"]["distance"] = {"toad": 12}
    with pytest.raises(IntentError, match="reaches 10 m"):
        _cast(state, Scripted(5), "Read the tide", target="toad")


def test_preparing_takes_a_shift_and_keeps_to_the_limit() -> None:
    state = _state()
    action = Action("prepare", "pc", {"spells": ["Still water", "Long listening", "Drip"]})
    result = RS.resolve(action, state, Dice(1))
    assert _sets(result)[("pc", "prepared")] == ["Still water", "Long listening"]
    too_many = ["Read the tide", "Still water", "Salt circle", "Long listening"]
    state["entities"]["pc"]["WIT"] = 4  # base chance 2
    with pytest.raises(IntentError, match="only 2 spells"):
        RS.resolve(Action("prepare", "pc", {"spells": too_many}), state, Dice(1))
    with pytest.raises(IntentError, match="no grimoire"):
        RS.resolve(Action("prepare", "pc", {"spells": []}), _state(items={}), Dice(1))
    with pytest.raises(IntentError, match="doesn't know"):
        RS.resolve(Action("prepare", "pc", {"spells": ["Warm hands"]}), _state(), Dice(1))


def test_preparing_during_a_shift_rest() -> None:
    params = {
        "spells": ["Still water"],
        "rest": True,
        "safe": True,
        "safety_reason": "A locked room",
        "interrupted": False,
        "reason": "Quiet night",
    }
    result = RS.resolve(Action("prepare", "pc", params), _state(wp=2), Dice(1))
    assert _sets(result)[("pc", "prepared")] == ["Still water"]
    assert _sets(result)[("pc", "wp")] == 10 and "shift rest" in result.summary


def test_a_mage_is_made_with_a_school_spells_tricks_and_a_grimoire() -> None:
    draft = {"profession": "tide-witch"}
    steps = {s.id: s for s in RS.creation_steps(draft)}
    assert "ability" not in steps and steps["school"].open == 0
    assert {o.id for o in steps["spells"].options} == {
        "Read the tide",
        "Still water",
        "Salt circle",
        "Brine dart",
        "Mend tide",
        "Undertow",
        "Grave hush",
        "Tide shell",
        "Quick current",
        "Sure stroke",
        "Kelp snare",
        "Still mind",
        "Unweave",
        "Spray shield",
        "Share strength",
        "Fill the shell",
    }
    assert {o.id for o in steps["tricks"].options} == {"Drip", "Glimmer"}
    draft = RS.apply_creation_choice(draft, "spells", "Still water", Dice(1))
    draft = RS.apply_creation_choice(draft, "spells", "Salt circle", Dice(1))
    with pytest.raises(Exception, match="that's all"):
        RS.apply_creation_choice(draft, "spells", "Read the tide", Dice(1))
    sheet = RS.finish(RS.roll_rest(draft, Dice(4)))
    assert sheet["skills"]["Tidecraft"] == 2 * RS.pack.base(sheet["WIT"])
    assert "Emberlore" not in sheet["skills"]
    assert sheet["spells"][:2] == ["Still water", "Salt circle"] and len(sheet["spells"]) == 4
    assert sheet["prepared"] == ["Still water", "Salt circle"]
    assert sheet["items"]["Spellbook"] == 1
    trained = [
        s for s in sheet["skills"] if sheet["skills"][s] > RS.pack.base(sheet[RS.pack.skills[s]])
    ]
    assert (
        len(trained)
        == 1 + RS.pack.creation.skill_count - 1 + {"young": 1, "adult": 2, "old": 3}[sheet["age"]]
    )


def test_a_mage_with_one_spell_to_pick_changes_it_by_picking_another() -> None:
    from dataclasses import replace

    from aigm_d20 import creation

    pack = replace(RS.pack, magic=replace(RS.pack.magic, start_spells=1))
    draft = creation.apply(pack, {"profession": "tide-witch"}, "spells", "Still water", Dice(1))
    draft = creation.apply(pack, draft, "spells", "Salt circle", Dice(1))
    assert draft["spells"] == ["Salt circle"]


def test_the_drawer_lists_spells_with_cast_buttons() -> None:
    state = _state()
    rows = {r.name: r for r in RS.ability_rows("pc", state)}
    tide = rows["Read the tide"]
    assert tide.cost == "2 WP a level" and tide.use and tide.use.enabled
    assert [o for o, _ in tide.use.options] == ["1", "2", "3"]
    assert rows["Drip"].cost == "1 WP" and "Trick" in rows["Drip"].note
    assert "not prepared" in rows["Long listening"].note
    assert rows["Still water"].use and not rows["Still water"].use.enabled
    action = RS.press("pc", "cast:Read the tide", "2", state)
    assert action.kind == "cast" and action.params == {"spell": "Read the tide", "power": 2}
    grim = RS.press("pc", "cast:Long listening", "1", state)
    assert grim.params["grimoire"] is True
    dry = {r.name: r for r in RS.ability_rows("pc", _state(wp=0))}
    assert "Needs 2 WP" in dry["Read the tide"].use.reason


def test_the_schema_offers_cast_and_prepare() -> None:
    kinds = {
        spec["properties"]["kind"].get("const")
        for spec in RS.action_schema()["oneOf"]
        if "kind" in spec["properties"]
    }
    assert {"cast", "prepare"} <= kinds


def test_magic_talent_works_and_two_spells_is_listed() -> None:
    state = _state(abilities=["Twin weaving", "Spark of the gift"])
    rows = {r.name: r for r in RS.ability_rows("pc", state)}
    assert "doesn't have yet" not in rows["Spark of the gift"].note
    assert "second, different spell" in rows["Twin weaving"].note


def test_the_pack_checks_magic(tmp_path: Path) -> None:
    text = (SAMPLE / "rules.toml").read_text()
    for bad, match in (
        ('[spells.Drip]\nschool = "Tidecraft"', '[spells.Drip]\nschool = "Nope"'),
        ('effect = "gm"\nrange = 2', 'effect = "fly"\nrange = 2'),
        ('schools = ["Tidecraft", "Emberlore"]', 'schools = ["Noticing"]'),
        ('prerequisite = ["Still water"]', 'prerequisite = ["Nothing"]'),
    ):
        folder = tmp_path / str(abs(hash(match)))
        folder.mkdir()
        (folder / "rules.toml").write_text(text.replace(bad, match, 1))
        with pytest.raises(RulesPackError):
            load_rules_pack(folder)


def _adds(result: Resolution) -> list:
    return [(d.target, d.path, d.value) for d in result.deltas if d.op == "add"]


def _mishap(row: int, *more: int, **extra: object) -> Resolution:
    """A cast that rolls a natural 20, then mishap row ``row`` (1-based)."""
    return _cast(_state(**extra), Scripted(20, row, *more), "Read the tide", power=2)


def test_a_natural_20_rolls_on_the_mishap_table() -> None:
    result = _mishap(1)
    assert not result.success and _adds(result) == [("pc", "conditions", "fearful")]
    assert "magical mishap: The spell leaves you shaking" in RS.narration_brief(result)
    hurt = _mishap(2, 3, 4)  # D6 per power level, power 2
    assert _sets(hurt)[("pc", "hp")] == RS.new_character({})["hp"] - 7
    drained = _mishap(3, 2, 2)
    assert _sets(drained)[("pc", "wp")] == 10 - 4 - 4


def test_mishap_disease_curse_animal_and_stray_spell() -> None:
    sick = _mishap(4, 4, 4, 4, 1, 20)  # virulence 12; Wren rolls 1, the sickness 20
    assert "virulence 12" in RS.narration_brief(sick)
    stray = _mishap(5, 1)
    assert stray.details["magic_mishap"]["stray"] == "Still water"
    cursed = _mishap(6)
    assert _sets(cursed)[("pc", "curses")] == [
        {"text": "Your shadow lags a step behind you.", "ends": 4}
    ]
    beast = _mishap(7, 1)
    assert _sets(beast)[("pc", "curses")][0]["kind"] == "marsh-hound"


def test_a_curse_ends_on_a_morning_roll_of_1() -> None:
    class Morning(Dice):
        def __init__(self, value: int) -> None:
            super().__init__(0)
            self.value = value

        def roll(
            self, count: int, sides: int, label: str = "", by: str | None = None
        ) -> tuple[int, ...]:
            if "morning roll" in label:
                self.log.append(Roll(label, sides, (self.value,)))
                return (self.value,)
            return super().roll(count, sides, label)

    curse = {"text": "Shadow", "ends": 4}
    state = {**_state(curses=[curse]), "clock": 90 * 24 * 3}
    walk = Action("pass_time", "pc", {"unit": "shift", "reason": "walking"})
    stays = RS.resolve(walk, state, Morning(2))
    assert ("pc", "curses") not in _sets(stays)
    ends = RS.resolve(walk, state, Morning(1))
    assert _sets(ends)[("pc", "curses")] == []
    assert "free of a curse" in RS.narration_brief(ends)


def test_mishap_ages_follow_the_creation_table() -> None:
    older = _mishap(9, age="adult", MIG=11, WIT=10)
    sets = _sets(older)
    assert sets[("pc", "age")] == "old" and sets[("pc", "MIG")] == 9 and sets[("pc", "WIT")] == 11
    young = _mishap(8, age="young", MIG=11, GRT=13)
    sets = _sets(young)
    assert sets[("pc", "MIG")] == 9 and sets[("pc", "GRT")] == 11
    assert sets[("pc", "max_hp")] == RS.new_character({})["max_hp"] - 2


def test_a_pushed_roll_that_comes_up_20_also_misfires() -> None:
    state = _state()
    action = Action("cast", "pc", {"spell": "Read the tide"})
    failed = RS.resolve(action, state, Scripted(15))
    pushed = RS.choose(action, failed, Pick("push", "worn"), state, Scripted(20, 1))
    assert pushed.details["magic_mishap"]["effect"] == "condition"
    assert ("pc", "conditions", "fearful") in _adds(pushed)
    assert ("pc", "conditions", "worn") in _adds(pushed)


def test_the_drawer_groups_spells_under_the_school_the_mage_casts_with() -> None:
    """Issue #584: general spells sit under the mage's own school; power is asked on Cast."""
    from aigm.session.campaign import sort_abilities

    state = _state(abilities=["Twin weaving"])
    groups, _, notes = sort_abilities(RS.ability_rows("pc", state))
    titles = {name: group for group, rows in groups for name in (r.name for r in rows)}
    assert titles["Read the tide"] == "Tidecraft"
    assert titles["Salt circle"] == "Tidecraft"  # a general spell, cast with Tidecraft
    assert [g for g, _ in groups] == ["Tidecraft"]
    assert [r.name for r in notes] == ["Twin weaving"]  # no Use button: folded, not grouped
