"""The d20 roll-under ruleset and its rules data pack (D-024)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from aigm import registry
from aigm.dice import Dice, Roll
from aigm.ruleset import Action, Foe, RulesPackError, StateDelta
from aigm.rulesets.d20 import D20, roll_under
from aigm.rulesets.d20.pack import load_rules_pack
from aigm.session import CampaignSession, fake_providers, list_rules_packs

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


def _state(**changes: object) -> dict:
    return {
        "entities": {"pc": {"kind": "character", **RS.new_character({"name": "Wren"}), **changes}}
    }


def _test(skill: str, dice: Dice, odds: str | None = None, **changes: object):
    params = {"skill": skill} if odds is None else {"skill": skill, "odds": odds}
    return RS.resolve(Action("test", "pc", params), _state(**changes), dice)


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
    one = _test("Stories", ScriptedDice(1), skills={"Stories": 1})
    assert one.success and one.details["natural"] == 1
    assert "natural 1" in RS.narration_brief(one)
    twenty = _test("Climbing", ScriptedDice(20), skills={"Climbing": 25})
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


def test_odds_give_a_boon_or_bane_with_a_reason() -> None:
    easier = _test("Climbing", ScriptedDice(18, 3), "easier")
    assert easier.success and easier.details["boons"] == ["the GM judged it easier"]
    assert "boons: the GM judged it easier" in easier.summary
    harder = _test("Climbing", ScriptedDice(3, 18), "harder")
    assert not harder.success and harder.details["banes"] == ["the GM judged it harder"]


def test_condition_gives_a_bane_on_its_attribute_and_skills_only() -> None:
    # "clumsy" is the FIN condition in the sample pack.
    skill = _test("Climbing", ScriptedDice(3, 18), conditions=["clumsy"])
    assert skill.details["banes"] == ["clumsy condition"] and not skill.success
    attribute = _test("FIN", ScriptedDice(3, 18), conditions=["clumsy"])
    assert attribute.details["banes"] == ["clumsy condition"]
    other = _test("Stories", ScriptedDice(3), conditions=["clumsy"])
    assert other.details["banes"] == [] and other.success
    netted = _test("Climbing", ScriptedDice(17), "easier", conditions=["clumsy"])
    assert len(netted.details["boons"]) == len(netted.details["banes"]) == 1
    assert netted.details["dice"] == [17]


def test_skill_missing_from_the_sheet_uses_the_base_chance() -> None:
    result = _test("Riding", ScriptedDice(8), skills={})
    assert result.success and result.details["target"] == 8


def test_rolls_are_seeded_and_logged() -> None:
    a, b = Dice(5), Dice(5)
    assert _test("Climbing", a, "easier") == _test("Climbing", b, "easier")
    assert [roll.label for roll in a.log] == ["Climbing roll"]
    assert a.log[0].sides == 20 and len(a.log[0].results) == 2


@pytest.mark.parametrize(
    ("action", "error"),
    [
        (Action("test", "pc", {"skill": "Juggling"}), "unknown skill"),
        (Action("test", "pc", {}), "needs a skill"),
        (Action("attack", "pc", {"target": "pc"}), "unknown action kind"),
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
    state = _state(hp=1)
    state["entities"]["foe"] = {"kind": "character", "name": "Brute"}
    action = Action("freeform", "pc", foes=(Foe("foe", "tough"),))
    result = RS.resolve_attacks(action, None, state, ScriptedDice(1, 1, 8))
    numbers = {d.path: d.value for d in result.deltas if d.target == "foe"}
    assert numbers == {"hp": 10, "max_hp": 10, "attack": 14, "damage": 8, "danger": "tough"}
    assert [d.value for d in result.deltas if d.target == "pc"] == [0]
    assert result.details["fight"][0]["state"] == "at 0 HP"
    assert "Wren is at 0 HP" in RS.narration_brief(result)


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
    view = session.play_turn('{"kind":"test","params":{"skill":"Sneaking","odds":"harder"}}')
    assert view.rolls[0].label == "Sneaking roll" and len(view.rolls[0].results) == 2
    assert view.outcome and "at Sneaking (rolled" in view.outcome
    assert view.roll_odds == "harder"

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
