"""At 0 HP in the d20 ruleset: death rolls, rally, saving a life, injuries, instant death and
the end of the campaign (D-035, issue #153)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm import registry
from aigm.dice import Dice, Roll
from aigm.ruleset import Action, Foe, IntentError, Resolution, RulesPackError, StateDelta
from aigm.rulesets.d20 import D20, DAY
from aigm.rulesets.d20 import fight as fights
from aigm.rulesets.d20.pack import load_rules_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)
DOWN = {"hp": 0, "death": {"ok": 0, "fail": 0, "fresh": False}}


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


def _state(fight: bool = False, **pc: object) -> dict:
    """Wren (GRT 13, hp 13) and a second player character, Ash, with the given changes on Wren."""
    sheet = {"kind": "character", **RS.new_character({"name": "Wren"}), **pc}
    ash = {"kind": "character", **RS.new_character({"name": "Ash"})}
    foe = {"kind": "character", "name": "Orc", "hp": 12, "max_hp": 12, "attack": 20, "damage": 4}
    state = {
        "scene": {"location": None, "present": ["pc", "ash", "orc"], "summary": ""},
        "party": ["pc", "ash"],
        "entities": {"pc": sheet, "ash": ash, "orc": foe},
    }
    if fight:
        state["fight"] = fights.join(None, ["pc", "orc"], ["pc", "ash"], Dice(1))
    return state


def _apply(state: dict, resolution: Resolution) -> dict:
    for d in resolution.deltas:
        if d.target in state["entities"]:
            state["entities"][d.target][d.path] = d.value
    return state


def _death_rolls(state: dict, *dice: int) -> tuple[dict, Resolution]:
    result = RS.upkeep(state, Scripted(*dice))
    assert result is not None
    return _apply(state, result), result


def test_a_fresh_fall_makes_no_roll_until_next_turn() -> None:
    state = _state(hp=0, death={"ok": 0, "fail": 0, "fresh": True})
    assert RS.upkeep(_state(), Scripted(1)) is None  # nobody is down
    state, result = _death_rolls(state, 20)
    assert result.details["deaths"] == [] and state["entities"]["pc"]["death"]["fresh"] is False
    state, result = _death_rolls(state, 5)  # the next turn: the first roll
    assert state["entities"]["pc"]["death"] == {"ok": 1, "fail": 0, "fresh": False}


def test_death_rolls_count_successes_and_failures_and_the_dragon_and_demon_count_twice() -> None:
    state, result = _death_rolls(_state(**DOWN), 13)  # 13 against GRT 13: a success
    assert result.details["deaths"][0]["success"] is True
    assert state["entities"]["pc"]["death"]["ok"] == 1
    state, _ = _death_rolls(state, 14)  # a failure
    assert state["entities"]["pc"]["death"] == {"ok": 1, "fail": 1, "fresh": False}
    state, result = _death_rolls(state, 1, 4, 5)  # a dragon: two successes, so the third is in
    assert result.details["deaths"][0]["twice"] is True and state["entities"]["pc"]["hp"] == 4
    demon, _ = _death_rolls(_state(**DOWN), 20)  # a demon: two failures
    assert demon["entities"]["pc"]["death"]["fail"] == 2


def test_three_failures_kill_and_three_successes_bring_the_character_back() -> None:
    state = _state(hp=0, death={"ok": 0, "fail": 2, "fresh": False})
    state, result = _death_rolls(state, 19)
    assert state["entities"]["pc"]["dead"] is True
    assert result.details["deaths"][0]["outcome"] == "dead"
    assert RS.campaign_over(state, ["pc"]) and not RS.campaign_over(state, ["pc", "ash"])
    # Two successes already; the third: HP back (a d6), then the injury check passes.
    state = _state(hp=0, death={"ok": 2, "fail": 1, "fresh": False})
    state, result = _death_rolls(state, 4, 3, 5)
    pc = state["entities"]["pc"]
    assert pc["hp"] == 3 and pc["death"] is None and not pc.get("injuries")
    assert result.details["deaths"][0]["outcome"] == "recovered"


def test_a_failed_check_on_coming_back_draws_an_injury_that_gives_a_bane() -> None:
    state = _state(hp=0, death={"ok": 2, "fail": 0, "fresh": False})
    # Death roll 4 (success), HP die 2, check 17 (fails GRT 13), table draw 6 (cracked ribs),
    # healing time D6 = 4.
    state, result = _death_rolls(state, 4, 2, 17, 6, 4)
    (injury,) = state["entities"]["pc"]["injuries"]
    assert injury == {
        "text": "cracked ribs",
        "days": 4,
        "until": 4 * DAY,
        "bane": ["MIG", "FIN"],
        "hurt": [1, 4],  # the sample's ribs hurt on every MIG or FIN roll (issue #407)
    }
    assert result.details["deaths"][0]["injury"] == "cracked ribs"
    attribute, _ = RS._target(state["entities"]["pc"], "Blades", "Wren")  # noqa: SLF001
    assert RS._condition_banes(state["entities"]["pc"], attribute) == [  # noqa: SLF001
        "cracked ribs (injury)"
    ]
    assert "severe injury: cracked ribs" in RS.narration_brief(result)


def test_a_lasting_injury_has_no_healing_time() -> None:
    state = _state(hp=0, death={"ok": 2, "fail": 0, "fresh": False})
    state, _ = _death_rolls(state, 4, 2, 17, 18)
    assert state["entities"]["pc"]["injuries"][0]["days"] is None


def _hit(state: dict, damage: int, **kw) -> Resolution:
    foe = state["entities"]["orc"]
    foe["attack"], foe["damage"] = 20, damage
    action = Action("freeform", "pc", foes=(Foe("orc"),))
    return RS.resolve_attacks(
        action, Resolution(True, ""), state, Scripted(5, damage, *kw.get("x", ()))
    )


def test_a_blow_that_drops_the_character_starts_the_death_rolls() -> None:
    state = _state(fight=True, hp=3)
    result = _hit(state, 8)
    state = _apply(state, result)
    pc = state["entities"]["pc"]
    assert pc["hp"] == 0 and pc["death"] == {"ok": 0, "fail": 0, "fresh": False}
    assert result.details["harm"] == [{"name": "Wren", "what": "falls"}]
    brief = RS.narration_brief(result)
    assert "Wren drops to 0 HP and starts making death rolls." in brief
    assert "Wren is at 0 HP and making death rolls" in brief


def test_more_damage_at_0_hp_is_a_failed_death_roll() -> None:
    state = _state(fight=True, hp=0, death={"ok": 1, "fail": 1, "fresh": False})
    result = _hit(state, 3)
    pc = _apply(state, result)["entities"]["pc"]
    assert pc["death"]["fail"] == 2 and not pc.get("dead")
    assert "failed death roll" in RS.narration_brief(result)
    third = _hit(state, 3)  # the third failure
    assert _apply(state, third)["entities"]["pc"]["dead"] is True


def test_a_blow_down_to_minus_the_full_hp_kills_outright() -> None:
    state = _state(fight=True, hp=3)  # max HP 13: 3 - 16 is minus 13
    result = _hit(state, 16 + 1)  # armor takes 1
    pc = _apply(state, result)["entities"]["pc"]
    assert pc["dead"] is True and pc["hp"] == 0 and "death" not in pc
    assert "killed outright" in RS.narration_brief(result)
    survivor = _state(fight=True, hp=3)
    assert not _apply(survivor, _hit(survivor, 15))["entities"]["pc"].get("dead")


def test_instant_death_applies_to_a_foe_hit_by_the_player() -> None:
    state = _state(fight=True)
    state["entities"]["orc"]["hp"], state["entities"]["orc"]["max_hp"] = 2, 4
    # Wren hits (5); the d8 gives 8, the d4 bonus 4: 12 less 0 armor takes the orc to minus 4.
    result = RS.resolve(RS.press("pc", "attack", "orc", state), state, Scripted(5, 8, 4))
    orc = _apply(state, result)["entities"]["orc"]
    assert orc["hp"] == 0 and orc["dead"] is True
    assert fights.state_word(state["fight"], "orc", orc) == "dead"
    assert result.details["harm"] == [{"name": "Orc", "what": "dies instantly"}]
    spared = _state(fight=True)
    spared["entities"]["orc"]["hp"], spared["entities"]["orc"]["max_hp"] = 2, 12
    result = RS.resolve(RS.press("pc", "attack", "orc", spared), spared, Scripted(5, 8, 4))
    assert not _apply(spared, result)["entities"]["orc"].get("dead")  # an NPC makes no death roll
    assert "death" not in spared["entities"]["orc"]


def test_failing_to_break_away_can_drop_the_character_for_the_next_turn() -> None:
    state = _state(fight=True, hp=2)
    state["entities"]["orc"].update(attack=20, damage=4)
    result = RS.resolve(Action("move", "pc", {}), state, Scripted(19, 1, 4))  # evade fails
    pc = _apply(state, result)["entities"]["pc"]
    assert pc["hp"] == 0 and pc["death"]["fresh"] is True  # no death roll this turn


def test_a_dead_or_downed_character_cannot_act_except_to_rally() -> None:
    state = _state(fight=True, **DOWN)
    for action in (Action("hold", "pc"), Action("test", "pc", {"skill": "Noticing"})):
        with pytest.raises(IntentError, match="can only try to rally"):
            RS.resolve(action, state, Dice(1))
    dead = _state(fight=True, hp=0, dead=True)
    with pytest.raises(IntentError, match="is dead"):
        RS.resolve(Action("hold", "pc"), dead, Dice(1))


def test_rallying_lets_a_character_act_but_not_stop_rolling() -> None:
    state = _state(fight=True, **DOWN)
    result = RS.resolve(Action("rally", "ash", {"target": "pc"}), state, Scripted(5))
    assert result.success and result.deltas[0].path == "rallied"
    pc = _apply(state, result)["entities"]["pc"]
    assert fights.can_fight(state["fight"], "pc", pc) and pc["death"] is not None
    assert RS.panel("pc", state).buttons[0].enabled  # their buttons work again
    assert "tries to rally Wren: success" in RS.narration_brief(result)
    with pytest.raises(IntentError, match="already rallied"):
        RS.resolve(Action("rally", "ash", {"target": "pc"}), state, Scripted(5))
    # A failed roll changes nothing.
    state = _state(fight=True, **DOWN)
    failed = RS.resolve(Action("rally", "ash", {"target": "pc"}), state, Scripted(19))
    assert not failed.success and failed.deltas == []


def test_rallying_yourself_takes_a_bane_unless_you_are_alone() -> None:
    state = _state(**DOWN)
    result = RS.resolve(Action("rally", "pc", {}), state, Scripted(9, 9))
    assert result.details["slip"][0] == ["Bane", "rallying without help"]
    # RES 9 with a bane keeps the higher of 9 and 9: a success; a 10 fails.
    assert RS.resolve(Action("rally", "pc", {}), state, Scripted(9, 10)).success is False
    state["scene"]["present"] = ["pc", "orc"]  # alone: no bane
    alone = RS.resolve(Action("rally", "pc", {}), state, Scripted(9))
    assert alone.success and ["Bane", "rallying without help"] not in alone.details["slip"]


def test_saving_a_life_stops_the_death_rolls_and_gives_hp_back() -> None:
    state = _state(**DOWN)
    # Ash rolls Mending (chance 6); no bandages gives a bane, so two dice are kept high: 5 and 6
    # keep 6, a success. Then the d6 for HP and the injury check.
    result = RS.resolve(Action("save_life", "ash", {"target": "pc"}), state, Scripted(5, 6, 4, 3))
    assert result.success and result.details["slip"][0] == ["Bane", "no bandages"]
    pc = _apply(state, result)["entities"]["pc"]
    assert pc["hp"] == 4 and pc["death"] is None and pc["rallied"] is False
    assert "no longer at 0 HP" in RS.narration_brief(result)
    # With bandages there is no bane, each try uses one up (#327), and a failed roll can be
    # tried again.
    state = _state(**DOWN)
    state["entities"]["ash"]["items"] = {"Bandages": 2}
    result = RS.resolve(Action("save_life", "ash", {"target": "pc"}), state, Scripted(19))
    assert not result.success and result.details["slip"][0][0] == "Roll"
    assert result.deltas == [StateDelta("set", "ash", "items", {"Bandages": 1})]


def test_only_a_character_alone_can_save_their_own_life() -> None:
    state = _state(**DOWN)
    with pytest.raises(IntentError, match="others around"):
        RS.resolve(Action("save_life", "pc", {"target": "pc"}), state, Dice(1))
    state["scene"]["present"] = ["pc", "orc"]
    result = RS.resolve(Action("save_life", "pc", {"target": "pc"}), state, Scripted(5, 6, 2, 3))
    assert result.success and _apply(state, result)["entities"]["pc"]["hp"] == 2
    with pytest.raises(IntentError, match="not at 0 HP"):
        RS.resolve(Action("save_life", "ash", {"target": "orc"}), state, Dice(1))


def test_a_downed_helper_cannot_save_anyone() -> None:
    state = _state(**DOWN)
    state["entities"]["ash"].update(DOWN)
    with pytest.raises(IntentError, match="can't act now"):
        RS.resolve(Action("save_life", "ash", {"target": "pc"}), state, Dice(1))


def test_the_buttons_offer_rally_and_save_life_only_when_someone_is_down() -> None:
    for fight in (True, False):
        buttons = RS.panel("ash", _state(fight=fight)).buttons
        assert all(button.id not in ("rally", "save_life") for button in buttons)
    for fight in (True, False):
        panel = RS.panel("ash", _state(fight=fight, **DOWN))
        rally, save = (b for b in panel.buttons if b.id in ("rally", "save_life"))
        assert (rally.id, save.id) == ("rally", "save_life")
        assert rally.enabled and rally.options == (("pc", "Wren"),)
        assert save.options == (("pc", "Wren"),)
    own = RS.panel("pc", _state(**DOWN))  # the fallen character: rally themselves only
    assert own.buttons[0].options == (("pc", "Wren"),)
    assert not own.buttons[1].enabled  # others are around: no saving yourself
    action = RS.press("ash", "save_life", "pc", _state(**DOWN))
    assert action == Action("save_life", "ash", {"target": "pc"}, ())
    with pytest.raises(IntentError):
        RS.press("ash", "save_life", "orc", _state(**DOWN))


def test_a_pack_without_death_rules_keeps_the_old_behaviour(tmp_path: Path) -> None:
    text = (SAMPLE / "rules.toml").read_text()
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "rules.toml").write_text(text.split("[death]")[0])
    rs = D20(load_rules_pack(plain))
    state = _state(fight=True, hp=3)
    state["entities"]["orc"].update(attack=20, damage=8)
    result = rs.resolve_attacks(
        Action("freeform", "pc", foes=(Foe("orc"),)), Resolution(True, ""), state, Scripted(1, 8)
    )
    assert "death" not in _apply(state, result)["entities"]["pc"]
    assert rs.upkeep(state, Dice(1)) is None and not rs.campaign_over(state, ["pc"])


@pytest.mark.parametrize(
    "change",
    [
        ("rolls = 3", "rolls = 0"),
        ('rally_skill = "Pleading"', 'rally_skill = "Nothing"'),
        ('{ up_to = 20, text = "a gap', '{ up_to = 19, text = "a gap'),
        ('days = [1, 6], bane = ["WIT"]', 'days = [0, 6], bane = ["WIT"]'),
        ('bane = ["WIT"]', 'bane = ["LUCK"]'),
    ],
)
def test_a_bad_death_table_is_a_pack_error(tmp_path: Path, change: tuple[str, str]) -> None:
    (tmp_path / "rules.toml").write_text((SAMPLE / "rules.toml").read_text().replace(*change, 1))
    with pytest.raises(RulesPackError):
        load_rules_pack(tmp_path)


def test_a_rallied_character_at_0_hp_can_still_parry_or_dodge() -> None:
    state = _state(fight=True, **DOWN)
    state["entities"]["pc"]["rallied"] = True
    state["entities"]["orc"].update(attack=20, damage=4)
    action = Action("hold", "pc", foes=(Foe("orc"),))
    picked = {"targets": [{"foe": "orc", "target": "pc", "phase": "after"}]}  # Ash is there too
    offered = RS.defence_choices(action, Resolution(True, "", [], picked), state, Scripted(5, 4))
    # Wren has held (her action is spent), so only Take it is offered (issue #619).
    assert [c.id for c in offered] == ["take"]
    # Not rallied: nobody offers a defence to someone lying down.
    state["entities"]["pc"]["rallied"] = False
    assert RS.defence_choices(action, Resolution(True, ""), state, Scripted(5, 4)) == []


def test_the_extractor_cannot_create_death_state() -> None:
    from aigm.ruleset import StateDelta

    state = _state()
    for path, value in (
        ("dead", True),
        ("death", {"ok": 0, "fail": 0}),
        ("rallied", True),
        ("injuries", []),
        ("bandages", True),
    ):
        assert not RS.validate_delta(StateDelta("create", "pc", path, value), state)
        assert RS.validate_delta(StateDelta("set", "pc", path, value), state)


def test_a_bound_character_cannot_save_a_life_or_rally() -> None:
    state = _state(fight=True, **DOWN)
    state["fight"] = {**state["fight"], "prisoners": ["ash"]}
    with pytest.raises(IntentError, match="can't act now"):
        RS.resolve(Action("save_life", "ash", {"target": "pc"}), state, Dice(1))
    with pytest.raises(IntentError, match="can't act now"):
        RS.resolve(Action("rally", "ash", {"target": "pc"}), state, Dice(1))
    buttons = RS.panel("ash", state).buttons[-2:]
    assert not buttons[0].enabled and not buttons[1].enabled


def test_a_rallied_character_still_moves_after_a_failed_evade_when_the_blows_miss() -> None:
    state = _state(fight=True, **DOWN)
    state["entities"]["pc"]["rallied"] = True
    state["entities"]["orc"].update(attack=1, damage=4)
    # Evade fails (19); the orc's free attack rolls 20 and misses.
    result = RS.resolve(Action("move", "pc", {}), state, Scripted(19, 20))
    assert result.details["moved"] == 10 and not result.details["free"][0]["hit"]
    assert any(d.target == "@fight" for d in result.deltas)


def test_the_extractor_cannot_create_a_path_beneath_death_state() -> None:
    from aigm.ruleset import StateDelta

    for path in ("dead.reason", "death.ok", "injuries.0"):
        assert not RS.validate_delta(StateDelta("create", "pc", path, True), _state())


def test_a_rallied_character_killed_by_the_free_attacks_does_not_move() -> None:
    state = _state(fight=True, hp=0, rallied=True, death={"ok": 0, "fail": 2, "fresh": False})
    state["entities"]["orc"].update(attack=20, damage=4)
    result = RS.resolve(Action("move", "pc", {}), state, Scripted(19, 5, 3))
    assert _apply(state, result)["entities"]["pc"]["dead"] is True
    assert not any(d.target == "@fight" for d in result.deltas) and not result.success


def test_harm_from_the_action_and_from_the_foes_attacks_both_reach_the_narrator() -> None:
    state = _state(fight=True, hp=2)
    state["entities"]["orc"].update(attack=20, damage=4)
    action = Action("move", "pc", {}, (Foe("orc"),))
    first = RS.resolve(action, state, Scripted(19, 5, 3))  # fails to break away and falls
    assert first.details["harm"] == [{"name": "Wren", "what": "falls"}]
    after = _apply(state, first)
    full = RS.resolve_attacks(action, first, after, Scripted(5, 3))  # a blow at 0 HP follows
    whats = [h["what"] for h in full.details["harm"]]
    assert whats == ["falls", "fails a death roll"]
    brief = RS.narration_brief(full)
    assert "drops to 0 HP" in brief and "failed death roll" in brief


def test_a_knocked_out_foe_has_words_for_the_narrator() -> None:
    """A brawl's knockout reaches the brief instead of crashing the turn (issue #567)."""
    harm = [{"name": "Cutpurse", "what": "is knocked out"}]
    result = Resolution(True, "Wren punches the cutpurse", [], {"harm": harm})
    assert "Cutpurse is knocked out, not dead." in RS.narration_brief(result)
