"""The d20 roll-under ruleset and its rules data pack (D-024)."""

from __future__ import annotations

import shutil
from dataclasses import replace
from pathlib import Path

import pytest

from aigm import registry
from aigm.dice import Dice, Roll
from aigm.ruleset import (
    Action,
    Foe,
    IntentError,
    Pick,
    RulesPackError,
    StateDelta,
    UnknownTargetError,
)
from aigm.rulesets.d20 import D20, roll_under
from aigm.rulesets.d20.pack import load_rules_pack
from aigm.session import CampaignSession, fake_providers, list_rules_packs
from aigm.session.campaign import INTENT_ERROR_MESSAGE

PLAYTESTS = Path(__file__).resolve().parents[1] / "playtests"
SAMPLE = PLAYTESTS / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)


class ScriptedDice(Dice):
    """Seeded dice that return the given d20 results first, still logged."""

    def __init__(self, *results: int) -> None:
        super().__init__(0)
        self._results = list(results)

    def roll(self, count: int, sides: int, label: str = "") -> tuple[int, ...]:
        if not self._results:
            return super().roll(count, sides, label)
        rolled = tuple(self._results.pop(0) for _ in range(count))
        self.log.append(Roll(label, sides, rolled))
        return rolled


NPC = {"kind": "character", "name": "Ash"}
"""A story-made character with no stats."""


def _state(sheet: dict | None = None, **others: dict) -> dict:
    pc = {"kind": "character", **RS.new_character({"name": "Wren"}), **(sheet or {})}
    return {
        "scene": {"location": None, "present": ["pc", *others], "summary": ""},
        "entities": {"pc": pc, **others},
    }


def _action(skill: str, **params: object) -> Action:
    return Action("test", "pc", {"skill": skill, **params})


def _test(skill: str, dice: Dice, sheet: dict | None = None, **params: object):
    return RS.resolve(_action(skill, **params), _state(sheet), dice)


def test_sample_pack_loads() -> None:
    pack = load_rules_pack(SAMPLE)
    assert pack.name == "Sample rules"
    assert len(pack.attributes) == 6
    assert sorted(pack.conditions.values()) == sorted(pack.attributes)
    assert pack.skills["Climbing"] == "FIN"
    assert RS.name == "d20 roll-under (Sample rules)"


def test_base_chance_and_trained_skills_double() -> None:
    char = RS.new_character({"name": "Wren"})
    # FIN 14 → base 8 in the sample table; Climbing is trained, Riding is not.
    assert char["FIN"] == 14
    assert char["skills"]["Riding"] == 8
    assert char["skills"]["Climbing"] == 16
    # WIT 10 → base 6; Noticing is trained.
    assert (char["skills"]["Stories"], char["skills"]["Noticing"]) == (6, 12)
    assert (char["hp"], char["max_hp"], char["wp"], char["max_wp"]) == (13, 13, 9, 9)
    assert char["conditions"] == []
    assert all(RS.validate_delta(StateDelta("set", "pc", k, v), {}) for k, v in char.items())


@pytest.mark.parametrize(("rolled", "success"), [(15, True), (16, True), (17, False)])
def test_roll_equal_to_or_under_the_skill_succeeds(rolled: int, success: bool) -> None:
    result = _test("Climbing", ScriptedDice(rolled))  # Climbing 16
    assert result.success is success
    assert result.details["roll"] == rolled and result.details["target"] == 16
    assert result.details["natural"] is None


def test_attribute_roll_when_no_skill_fits() -> None:
    result = _test("MIG", ScriptedDice(11))  # MIG 11
    assert result.success and result.details["target"] == 11


def test_natural_1_and_20_are_special() -> None:
    one = _test("Stories", ScriptedDice(1), sheet={"skills": {"Stories": 1}})
    assert one.success and one.details["natural"] == 1
    assert "natural 1" in RS.narration_brief(one)
    twenty = _test("Climbing", ScriptedDice(20), sheet={"skills": {"Climbing": 25}})
    assert not twenty.success and twenty.details["natural"] == 20
    assert "natural 20" in RS.narration_brief(twenty)


@pytest.mark.parametrize(
    ("boons", "banes", "dice", "kept"),
    [
        (1, 0, (18, 4), 4),
        (2, 0, (18, 9, 4), 4),
        (0, 1, (4, 18), 18),
        (2, 1, (18, 4), 4),
        (1, 2, (4, 18), 18),
        (1, 1, (12,), 12),
    ],
)
def test_boons_and_banes_net_then_keep_best_or_worst(
    boons: int, banes: int, dice: tuple[int, ...], kept: int
) -> None:
    roller = ScriptedDice(*dice)
    roll = roll_under(10, ["help"] * boons, ["dark"] * banes, roller, "x")
    assert roll.dice == dice and roll.kept == kept
    assert roller.log[0].results == dice


def test_boons_and_banes_carry_the_gm_reasons() -> None:
    params = {"boons": ["a knotted rope", " dry stone "], "banes": ["gusting wind"]}
    result = _test("Climbing", ScriptedDice(18, 3), **params)
    assert result.success and result.details["dice"] == [18, 3]
    assert result.details["boons"] == ["a knotted rope", "dry stone"]
    assert "boons: a knotted rope, dry stone; banes: gusting wind" in result.summary
    assert result.details["slip"] == [
        ["Boon", "a knotted rope"],
        ["Boon", "dry stone"],
        ["Bane", "gusting wind"],
        ["Roll", "3 against 16"],
    ]
    assert "odds" not in result.details


def test_condition_gives_a_bane_on_its_attribute_and_skills_only() -> None:
    # "clumsy" is the FIN condition in the sample pack.
    skill = _test("Climbing", ScriptedDice(3, 18), sheet={"conditions": ["clumsy"]})
    assert skill.details["banes"] == ["clumsy condition"] and not skill.success
    attribute = _test("FIN", ScriptedDice(3, 18), sheet={"conditions": ["clumsy"]})
    assert attribute.details["banes"] == ["clumsy condition"]
    other = _test("Stories", ScriptedDice(3), sheet={"conditions": ["clumsy"]})
    assert other.details["banes"] == [] and other.success


def test_rule_given_banes_net_against_the_gm_boons() -> None:
    sheet = {"conditions": ["clumsy"]}
    netted = _test("Climbing", ScriptedDice(17), boons=["a ladder"], sheet=sheet)
    assert netted.details["boons"] == ["a ladder"]
    assert netted.details["banes"] == ["clumsy condition"]
    assert netted.details["dice"] == [17] and not netted.success
    two = _test("Climbing", ScriptedDice(3, 18), boons=["a ladder"], banes=["ice"], sheet=sheet)
    assert two.details["banes"] == ["ice", "clumsy condition"] and two.details["roll"] == 18


def test_a_present_helper_gives_a_boon_with_their_name() -> None:
    state = _state(ally=NPC)
    result = RS.resolve(_action("Climbing", helper="ally"), state, ScriptedDice(18, 2))
    assert result.success and result.details["boons"] == ["help from Ash"]
    assert result.details["helper"] == "ally"
    assert ["Boon", "help from Ash"] in result.details["slip"]


def test_in_a_fight_helping_uses_up_the_helpers_action() -> None:
    state = _state(ally=NPC)
    state["fight"] = {"round": 1, "pcs": ["pc"], "fighters": ["pc"], "reacted": []}
    result = RS.resolve(_action("Climbing", helper="ally"), state, ScriptedDice(18, 2))
    (delta,) = result.deltas
    assert delta.value["reacted"] == ["ally"]
    state["fight"] = delta.value
    with pytest.raises(IntentError, match="already used their action"):
        RS.resolve(_action("Climbing", helper="ally"), state, ScriptedDice(18, 2))
    assert not RS.resolve(_action("Climbing"), state, ScriptedDice(18)).deltas


@pytest.mark.parametrize(
    ("params", "present", "error", "match"),
    [
        ({"helper": "ally"}, False, IntentError, "helper 'ally' isn't present"),
        ({"helper": "ghost"}, True, UnknownTargetError, "ghost"),
        ({"helper": "pc"}, True, IntentError, "can't be the helper"),
        ({"helper": "mill"}, True, IntentError, "can't be the helper"),
        ({"opponent": {"id": "ally", "skill": "Noticing"}}, False, IntentError, "isn't present"),
        ({"opponent": {"id": "ghost", "skill": "Noticing"}}, True, UnknownTargetError, "ghost"),
        ({"opponent": {"id": "ally", "skill": "Juggling"}}, True, IntentError, "unknown skill"),
        ({"opponent": {"id": "ally"}}, True, IntentError, "needs a skill"),
        ({"opponent": "ally"}, True, IntentError, "must be an object"),
        (
            {"opponent": {"id": "ally", "skill": "Noticing"}, "helper": "ally"},
            True,
            IntentError,
            "can't be the helper",
        ),
        ({"boons": "luck"}, True, IntentError, "list of reasons"),
        ({"banes": [""]}, True, IntentError, "list of reasons"),
    ],
)
def test_choices_the_rules_dont_offer_are_intent_failures(
    params: dict, present: bool, error: type[Exception], match: str
) -> None:
    state = _state(ally=NPC, mill={"kind": "place", "name": "Mill"})
    if not present:
        state["scene"]["present"].remove("ally")
    with pytest.raises(error, match=match):
        RS.resolve(_action("Climbing", **params), state, Dice(1))


@pytest.mark.parametrize(
    ("dice", "wins"),
    [
        ((17, 2), False),  # I fail: I lose, whatever they roll
        ((4, 12), True),  # I succeed, they fail
        ((4, 4), True),  # both succeed, equal: the active side wins
        ((3, 4), True),  # both succeed, mine lower
        ((4, 3), False),  # both succeed, mine higher
    ],
)
def test_opposed_roll_compares_both_sides(dice: tuple[int, int], wins: bool) -> None:
    # Sneaking 16 against an NPC with no stats: Noticing is the pack's npc_skill, 5.
    state = _state(ally=NPC)
    opponent = {"id": "ally", "skill": "Noticing"}
    result = RS.resolve(_action("Sneaking", opponent=opponent), state, ScriptedDice(*dice))
    assert result.success is wins
    assert result.details["opponent"] == {
        "id": "ally",
        "skill": "Noticing",
        "target": 5,
        "roll": dice[1],
        "banes": [],
        "open": False,
        "rerolls": 0,
    }
    assert result.details["slip"][-2:] == [
        ["Wren", f"Sneaking {dice[0]} against 16"],
        ["Ash", f"Noticing {dice[1]} against 5"],
    ]
    assert ("wins" if wins else "loses") + " at Sneaking against Ash's Noticing" in result.summary


@pytest.mark.parametrize(
    ("dice", "wins", "rerolls"),
    [
        ((17, 9, 4, 12), True, 1),  # both fail, then I succeed alone
        ((3, 3, 2, 1), False, 1),  # both succeed with the same number, then theirs is lower
        ((17, 9, 4, 4, 2, 1), False, 2),
        ((4, 4), True, 0),  # not open: an equal number is the active side's win
    ],
)
def test_open_opposed_roll_rerolls_ties(dice: tuple[int, ...], wins: bool, rerolls: int) -> None:
    state = _state(ally=NPC)
    opponent = {"id": "ally", "skill": "Noticing", "open": rerolls > 0}
    result = RS.resolve(_action("Sneaking", opponent=opponent), state, ScriptedDice(*dice))
    assert result.success is wins
    assert result.details["opponent"]["rerolls"] == rerolls
    assert result.details["roll"] == dice[-2]
    assert ("Re-rolls" in dict(result.details["slip"])) is (rerolls > 0)


def test_opponent_with_a_sheet_uses_it_and_its_conditions() -> None:
    sheet = RS.new_character({"name": "Bryn"})
    state = _state(ally={"kind": "character", **sheet, "conditions": ["muddled"]})
    opponent = {"id": "ally", "skill": "Noticing"}
    result = RS.resolve(_action("Sneaking", opponent=opponent), state, ScriptedDice(4, 2, 15))
    # Noticing 12 from the sheet, with a bane from the WIT condition: keeps 15, a failure.
    assert result.details["opponent"]["target"] == 12
    assert result.details["opponent"]["banes"] == ["muddled condition"]
    assert result.success and ["Bane", "Bryn: muddled condition"] in result.details["slip"]
    assert "Bryn rolled 15 against 12; banes: muddled condition" in result.summary
    skilled = _state(ally={**NPC, "skills": {"Noticing": 9}})
    result = RS.resolve(_action("Sneaking", opponent=opponent), skilled, ScriptedDice(4, 2))
    assert result.details["opponent"]["target"] == 9


def test_skill_missing_from_the_sheet_uses_the_base_chance() -> None:
    result = _test("Riding", ScriptedDice(8), sheet={"skills": {}})
    assert result.success and result.details["target"] == 8


def test_rolls_are_seeded_and_logged() -> None:
    a, b = Dice(5), Dice(5)
    assert _test("Climbing", a, boons=["rope"]) == _test("Climbing", b, boons=["rope"])
    assert [roll.label for roll in a.log] == ["Climbing roll"]
    assert a.log[0].sides == 20 and len(a.log[0].results) == 2


@pytest.mark.parametrize(
    ("action", "error"),
    [
        (Action("test", "pc", {"skill": "Juggling"}), "unknown skill"),
        (Action("test", "pc", {}), "needs a skill"),
        (Action("juggle", "pc", {"target": "pc"}), "unknown action kind"),
    ],
)
def test_unknown_actions_and_skills_raise(action: Action, error: str) -> None:
    with pytest.raises(ValueError, match=error):
        RS.resolve(action, _state(), Dice(1))


def test_validate_delta_checks_pack_values() -> None:
    def ok(path: str, value: object, op: str = "set") -> bool:
        return RS.validate_delta(StateDelta(op, "pc", path, value), {})

    assert ok("conditions", "worn", "add") and not ok("conditions", "sleepy", "add")
    assert ok("conditions", ["worn", "glum"]) and not ok("conditions", ["worn", "worn"])
    assert ok("skills.Climbing", 12) and not ok("skills.Juggling", 12)
    assert ok("FIN", 20) and not ok("FIN", 21) and not ok("FIN", 0)
    assert not ok("hp", -1) and not ok("max_wp", 0)
    assert ok("mood", "cheerful")


def test_foes_first_fight_numbers_are_kept_and_hp_floors_at_zero() -> None:
    # Only a pack without foe sheets still uses danger words (D-062).
    rules = D20(replace(RS.pack, foes={}))
    state = _state({"hp": 1})
    state["entities"]["foe"] = {"kind": "character", "name": "Brute"}
    action = Action("freeform", "pc", foes=(Foe("foe", "tough"),))
    result = rules.resolve_attacks(action, None, state, ScriptedDice(1, 1, 8))
    numbers = {d.path: d.value for d in result.deltas if d.target == "foe"}
    assert numbers == {"hp": 10, "max_hp": 10, "attack": 14, "damage": 8, "danger": "tough"}
    assert [d.value for d in result.deltas if d.target == "pc" and d.path == "hp"] == [0]
    assert result.details["fight"][0]["state"] == "at 0 HP and making death rolls"
    assert "Wren is at 0 HP and making death rolls" in rules.narration_brief(result)


def test_bad_rules_packs_are_refused(tmp_path: Path) -> None:
    with pytest.raises(RulesPackError, match="missing its rules.toml"):
        load_rules_pack(tmp_path / "none")
    folder = tmp_path / "bad"
    folder.mkdir()
    text = (SAMPLE / "rules.toml").read_text()
    for broken, error in [
        (text.replace('"PRE"]', '"MIG"]'), "6 different IDs"),
        (text.replace('glum = "PRE"', 'glum = "MIG"'), "one condition for each attribute"),
        (text.replace('Slings = "FIN"', 'Slings = "DEX"'), "unknown attribute"),
        (text.replace("PRE = 12", "PRE = 21"), "each from 1 to 20"),
        (text.replace('"Tracking"]', '"Juggling"]'), "trained skills"),
        (text.replace("up_to = 8,", "up_to = 3,"), "must rise"),
        (text.replace('name = "Sample rules"', ""), "missing 'name'"),
        (text.replace("npc_skill = 5", "npc_skill = 0"), "npc_skill"),
        (text.replace("npc_skill = 5", ""), "missing 'npc_skill'"),
    ]:
        (folder / "rules.toml").write_text(broken)
        with pytest.raises(RulesPackError, match=error):
            load_rules_pack(folder)


def test_registry_needs_a_pack_for_d20_only() -> None:
    assert registry.uses_rules_pack("d20") and not registry.uses_rules_pack("simple_d6")
    with pytest.raises(RulesPackError, match="needs a rules pack"):
        registry.load("d20")
    with pytest.raises(RulesPackError, match="doesn't use a rules pack"):
        registry.load("simple_d6", SAMPLE)


def test_campaign_records_its_pack_and_rolls_a_skill(tmp_path: Path) -> None:
    data = tmp_path / "data"
    shutil.copytree(SAMPLE, data / "rules" / "sample")
    assert list_rules_packs(data) == ["sample"]
    path = tmp_path / "c.sqlite3"
    session = CampaignSession.create(
        path, "d20", "Wren", 4, providers_factory=fake_providers, rules_pack="sample", data_dir=data
    )
    view = session.play_turn('{"kind":"test","params":{"skill":"Sneaking","banes":["gravel"]}}')
    assert view.rolls[0].label == "Sneaking roll" and len(view.rolls[0].results) == 2
    assert view.outcome and "at Sneaking (rolled" in view.outcome
    assert view.roll_odds is None and view.slip[0] == ("Bane", "gravel")
    assert view.intent_error is None

    for bad, message in (
        ('{"skill":"Juggling"}', "Not possible now. Unknown skill 'Juggling'."),  # #559
        ('{"skill":"Sneaking","helper":"nobody"}', INTENT_ERROR_MESSAGE),
    ):
        failed = session.play_turn(f'{{"kind":"test","params":{bad}}}')
        assert failed.intent_error == message and failed.rolls == ()

    reopened = CampaignSession.open(path, providers_factory=fake_providers, data_dir=data)
    assert reopened.ruleset.name == "d20 roll-under (Sample rules)"
    assert reopened.history() == session.history()
    assert reopened.summary().sheet["skills"]["Sneaking"] == 16

    with pytest.raises(RulesPackError, match="Invalid rules pack ID"):
        CampaignSession.create(
            tmp_path / "x.sqlite3",
            "d20",
            "W",
            1,
            providers_factory=fake_providers,
            rules_pack="../sample",
            data_dir=data,
        )
    shutil.rmtree(data / "rules")
    with pytest.raises(RulesPackError, match="missing its rules.toml"):
        CampaignSession.open(path, providers_factory=fake_providers, data_dir=data)


# Pushing (D-035, D-038)

CONDITIONS = ["worn", "feverish", "clumsy", "muddled", "fearful", "glum"]


def _push(condition: str = "clumsy") -> Pick:
    return Pick("push", condition)


def test_push_is_offered_under_a_failed_roll_with_the_conditions_not_held() -> None:
    state = _state({"conditions": ["worn", "glum"]})
    failed = RS.resolve(_action("Climbing"), state, ScriptedDice(18))
    (push,) = RS.choices(_action("Climbing"), failed, state)
    assert (push.id, push.label) == ("push", "Push")
    assert [value for value, _ in push.options] == ["feverish", "clumsy", "muddled", "fearful"]
    assert not push.ask  # a button press is enough (D-170)
    # Each condition says what it harms; the short hint says what the push costs (#451).
    assert push.options[0][1] == "Feverish: GRT rolls"
    assert push.hint == "Roll again; the new roll stands. Costs a condition."


@pytest.mark.parametrize(
    ("rolled", "sheet"),
    [
        (16, {}),  # a success
        (20, {"skills": {"Climbing": 25}}),  # a natural 20 can't be pushed
    ],
)
def test_push_is_not_offered(rolled: int, sheet: dict) -> None:
    state = _state(sheet)
    result = RS.resolve(_action("Climbing"), state, ScriptedDice(rolled, rolled))
    assert RS.choices(_action("Climbing"), result, state) == []


def test_push_rerolls_once_with_the_same_boons_and_banes_and_adds_the_condition() -> None:
    state = _state()
    action = _action("Climbing", boons=["a rope"], banes=["rain", "dark"])
    failed = RS.resolve(action, state, ScriptedDice(4, 18))  # bane: keep 18
    dice = ScriptedDice(3, 15)
    pushed = RS.choose(action, failed, _push(), state, dice)
    assert dice.log == [Roll("Climbing push", 20, (3, 15))]
    assert pushed.success and pushed.details["roll"] == 15  # the new result stands
    assert pushed.deltas == [StateDelta("add", "pc", "conditions", "clumsy")]
    assert all(RS.validate_delta(d, state) for d in pushed.deltas)
    assert pushed.details["pushed"] == {"condition": "clumsy", "first_roll": 18}
    assert pushed.details["slip"][-2:] == [
        ["Pushed", "Clumsy"],
        ["Re-roll", "15 against 16"],
    ]
    brief = RS.narration_brief(pushed)
    assert "fails at Climbing (rolled 18" in brief
    assert "pushes the roll, becoming clumsy, and re-rolls" in brief
    assert "Show in the story how pushing on leaves them clumsy." in brief
    assert "re-rolls: succeeds (rolled 15 against 16)" in brief
    assert RS.choices(action, pushed, state) == []  # already pushed


def test_a_pushed_failure_stands() -> None:
    state = _state()
    failed = RS.resolve(_action("Climbing"), state, ScriptedDice(18))
    pushed = RS.choose(_action("Climbing"), failed, _push("worn"), state, ScriptedDice(20))
    assert not pushed.success and pushed.details["natural"] == 20
    assert "natural 20" in RS.narration_brief(pushed)
    assert RS.choices(_action("Climbing"), pushed, state) == []


@pytest.mark.parametrize(
    "pick",
    [Pick("push", "worn"), Pick("push", "dizzy"), Pick("charge", "clumsy")],
)
def test_push_refuses_a_condition_held_or_unknown_and_other_choices(pick: Pick) -> None:
    state = _state({"conditions": ["worn"]})
    failed = RS.resolve(_action("Climbing"), state, ScriptedDice(18))
    with pytest.raises(IntentError):
        RS.choose(_action("Climbing"), failed, pick, state, ScriptedDice(3))


def test_success_cant_be_pushed() -> None:
    state = _state()
    won = RS.resolve(_action("Climbing"), state, ScriptedDice(3))
    with pytest.raises(IntentError):
        RS.choose(_action("Climbing"), won, _push(), state, ScriptedDice(3))


def test_opposed_push_rerolls_only_the_players_dice() -> None:
    state = _state(ally=NPC)
    action = _action("Sneaking", opponent={"id": "ally", "skill": "Noticing"})
    lost = RS.resolve(action, state, ScriptedDice(17, 9))
    assert [c.id for c in RS.choices(action, lost, state)] == ["push"]
    pushed = RS.choose(action, lost, _push(), state, ScriptedDice(4))
    assert pushed.success and pushed.details["opponent"]["roll"] == 9
    assert "re-rolls: wins against Ash" in pushed.summary
    # A success that lost to a lower roll is not a failed roll: no pushing.
    beaten = RS.resolve(action, state, ScriptedDice(4, 3))
    assert not beaten.success and RS.choices(action, beaten, state) == []


def test_open_opposed_push_rerolls_both_after_a_tie() -> None:
    state = _state(ally=NPC)
    action = _action("Sneaking", opponent={"id": "ally", "skill": "Noticing", "open": True})
    lost = RS.resolve(action, state, ScriptedDice(17, 2))
    pushed = RS.choose(action, lost, _push(), state, ScriptedDice(2, 9, 4))
    # The pushed 2 ties their 2, so both roll again: 9 fails, their 4 succeeds.
    assert not pushed.success and pushed.details["opponent"]["roll"] == 4
    assert pushed.details["roll"] == 9


def _liked(score: int) -> dict:
    return {**NPC, "relationship": {"score": score}}


def test_standing_tilts_persuasion_and_haggling_rolls() -> None:
    """D-219: a Friendly person is easier to sway, an Unfriendly one harder."""
    persuade = {"opponent": {"id": "ash", "skill": "Noticing"}}
    for score, word in ((50, "Boon"), (-50, "Bane")):
        state = _state(ash=_liked(score))
        result = RS.resolve(_action("Pleading", **persuade), state, ScriptedDice(5, 5, 5))
        assert [word, "Ash " + ("thinks well of you" if score > 0 else "dislikes you")] in (
            result.details["slip"]
        )
    plain = RS.resolve(_action("Pleading", **persuade), _state(ash=_liked(0)), ScriptedDice(5, 5))
    assert not any("Ash" in row[1] for row in plain.details["slip"] if row[0] in ("Boon", "Bane"))
    climb = RS.resolve(_action("Climbing", **persuade), _state(ash=_liked(-50)), ScriptedDice(5, 5))
    assert not any("dislikes" in row[1] for row in climb.details["slip"])
    haggle = RS.resolve(
        _action("Pleading", trader="ash"), _state(ash=_liked(-80)), ScriptedDice(5, 5)
    )
    assert ["Bane", "Ash dislikes you"] in haggle.details["slip"]


def test_a_failed_sneak_makes_noise() -> None:
    """D-220: the pack's sneak skill, failed outside a fight, sets ``noise``."""
    sneak = RS.pack.sneak_skill
    assert sneak is not None
    failed = RS.resolve(_action(sneak), _state(), ScriptedDice(19))
    assert not failed.success and failed.details["noise"] == 1
    worst = RS.resolve(_action(sneak), _state(), ScriptedDice(20))
    assert worst.details["noise"] == 2
    other = RS.resolve(_action("Climbing"), _state(), ScriptedDice(19))
    assert "noise" not in other.details
