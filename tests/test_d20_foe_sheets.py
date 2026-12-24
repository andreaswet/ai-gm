"""Foe sheets from the pack (D-054, issue #209): the intent AI names a kind, code copies its
sheet, and a sheet foe attacks with its weapon like a player character."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm import registry
from aigm.core import GameState
from aigm.core.events import action_from_json, action_to_json
from aigm.dice import Dice, Roll
from aigm.pipeline.intent import _parse_foes
from aigm.ruleset import Action, Foe, RulesPackError, StateDelta
from aigm.rulesets.d20 import D20, roll_under
from aigm.rulesets.d20.pack import load_rules_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)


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


def _state(**foes: dict) -> dict:
    entities = {"pc": {"kind": "character", **RS.new_character({"name": "Wren"})}, **foes}
    return {
        "scene": {"location": None, "present": list(entities), "summary": ""},
        "entities": entities,
    }


def _sheet(result, eid: str) -> dict:
    return {d.path: d.value for d in result.deltas if d.target == eid and d.op == "set"}


def _fight(state: dict, *foes: Foe, seed: int = 1):
    return RS.resolve_attacks(Action("freeform", "pc", foes=foes), None, state, Dice(seed))


def test_a_new_foe_gets_the_sheet_of_the_kind_the_ai_names() -> None:
    state = _state(rat={"kind": "character", "label": "a wiry thief"})
    sheet = _sheet(_fight(state, Foe("rat", "tough", "animal", "cutpurse")), "rat")
    assert sheet["foe_kind"] == "cutpurse"
    assert sheet["hp"] == sheet["max_hp"] == 7
    assert sheet["skills"] == {"Blades": 11, "Evading": 12, "Sneaking": 13}
    assert (sheet["weapon"], sheet["armor"]) == ("Club", "Leather")
    assert sheet["creature"] == "humanoid"  # the sheet's word, not the AI's
    assert "attack" not in sheet and "danger" not in sheet


def test_a_settings_person_has_their_own_sheet_whatever_kind_the_ai_names() -> None:
    boss = {"kind": "character", "name": "Holm", "fights_as": "reeve"}
    for foe in (Foe("boss"), Foe("boss", kind="cutpurse")):
        assert _sheet(_fight(_state(boss=boss), foe), "boss")["foe_kind"] == "reeve"
    lost = _state(boss={**boss, "fights_as": "not in the pack"})
    assert _sheet(_fight(lost, Foe("boss", kind="marsh-hound")), "boss")["foe_kind"] == (
        "marsh-hound"
    )


def test_a_sheet_brings_its_optional_entries() -> None:
    state = _state(boss={"kind": "character", "name": "Reeve Holm"})
    sheet = _sheet(_fight(state, Foe("boss", kind="reeve")), "boss")
    assert sheet["wp"] == sheet["max_wp"] == 12 and sheet["MIG"] == 15
    assert sheet["damage_bonus"] == 4 and sheet["armor"] == "Plate"
    assert sheet["nature"] == ["mortal"] and sheet["abilities"] == ["Stand fast"]
    hound = _sheet(_fight(_state(h={"kind": "character"}), Foe("h", kind="marsh-hound")), "h")
    assert hound["creature"] == "animal" and hound["movement"] == 14 and "wp" not in hound


def test_a_foe_keeps_its_sheet_in_later_fights() -> None:
    state = _state(rat={"kind": "character", "foe_kind": "cutpurse", "hp": 3, "max_hp": 7})
    assert _sheet(_fight(state, Foe("rat", kind="reeve")), "rat").get("hp", 3) <= 3
    assert "foe_kind" not in _sheet(_fight(state, Foe("rat", kind="reeve")), "rat")


def test_an_unknown_or_missing_kind_gets_the_first_npc_sheet(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # A pack with foe sheets never uses danger words, and invents no monster (D-062).
    state = _state(ogre={"kind": "character", "name": "Ogre"})
    sheet = _sheet(_fight(state, Foe("ogre", "tough", "monster", "ogre")), "ogre")
    assert sheet["foe_kind"] == "cutpurse" and sheet["creature"] == "humanoid"
    assert "danger" not in sheet and "attack" not in sheet
    assert "no foe sheet 'ogre'" in caplog.text
    state = _state(thug={"kind": "character", "name": "Thug"})
    assert _sheet(_fight(state, Foe("thug", "weak")), "thug")["foe_kind"] == "cutpurse"


def test_a_sheet_foe_rolls_its_weapon_skill_with_banes() -> None:
    foe = {"foe_kind": "cutpurse", "skills": {"Blades": 11}, "weapon": "Club", "hp": 7}
    assert RS._foe_roll(foe, [], Scripted(11), "Cutpurse", "attack").success
    assert not RS._foe_roll(foe, [], Scripted(12), "Cutpurse", "attack").success
    worn = {**foe, "conditions": ["worn"]}  # a bane on MIG, Blades' attribute
    roll = RS._foe_roll(worn, [], Scripted(3, 12), "Cutpurse", "attack")
    assert not roll.success and roll.banes == ("worn condition",)


def test_a_sheet_foe_without_strength_wields_a_heavy_weapon() -> None:
    foe = {"foe_kind": "reeve", "skills": {"Blades": 14}, "weapon": "Greataxe", "hp": 14}
    assert RS._foe_roll(foe, [], Scripted(14), "Reeve", "attack").banes == ()
    assert not RS._too_weak(foe, RS.pack.weapons["Greataxe"])


def test_a_sheet_foes_hit_does_weapon_dice_and_its_damage_bonus_less_armor() -> None:
    reeve = {"foe_kind": "reeve", "MIG": 15, "weapon": "Sword", "damage_bonus": 4, "hp": 14}
    hit = roll_under(14, [], [], Scripted(5), "attack")
    target = {"armor": "Leather"}  # 1 against slash
    # The sheet's d4 bonus stands, though MIG 15 would give a d6 to a player character.
    dice = Scripted(6, 3)
    assert RS._foe_damage(reeve, target, hit, dice, "Reeve") == 6 + 3 - 1
    assert [r.sides for r in dice.log] == [8, 4]
    crit = roll_under(14, [], [], Scripted(1), "attack")  # weapon dice doubled
    assert RS._foe_damage(reeve, {}, crit, Scripted(6, 5, 3), "Reeve") == 6 + 5 + 3
    hound = {"foe_kind": "marsh-hound", "weapon": "Fangs", "damage_bonus": 0, "hp": 9}
    assert RS._foe_damage(hound, {}, hit, Scripted(4), "Hound") == 4


def test_a_sheet_foe_fights_a_whole_exchange_from_the_seed() -> None:
    state = _state(rat={"kind": "character", "label": "a wiry thief"})
    first = _fight(state, Foe("rat", kind="cutpurse"), seed=4)
    assert first == _fight(state, Foe("rat", kind="cutpurse"), seed=4)
    assert first.details["attacks"] and first.details["attacks"][0]["name"]


def test_the_action_schema_lists_the_foe_kinds() -> None:
    kinds = RS.action_schema()["foe_kinds"]
    assert kinds["enum"] == [
        "cutpurse",
        "poacher",
        "reeve",
        "marsh-witch",
        "marsh-hound",
        "bog-wyrm",
        "thorn-ogre",
        "barrow-bones",
        "rook-swarm",
        "moss-troll",
        "mist-shade",
        "gloom-kite",
        "hollow-wisp",
        "hill-hulk",
        "reed-drake",
        "eel-hound",
    ]
    assert kinds["creatures"]["marsh-hound"] == "animal"


def test_only_code_writes_a_foe_kind() -> None:
    state = _state(rat={"kind": "character"})
    for path, value in (("foe_kind", "cutpurse"), ("nature", ["undead"])):
        assert not RS.validate_delta(StateDelta("create", "rat", path, value), state)
    assert RS.validate_delta(StateDelta("set", "rat", "foe_kind", "reeve"), state)
    assert not RS.validate_delta(StateDelta("set", "rat", "foe_kind", "dragon"), state)


def test_the_foe_kind_is_kept_in_the_event_log_and_parsed_from_intent() -> None:
    action = Action("freeform", "pc", foes=(Foe("rat", None, None, "cutpurse"),))
    assert action_from_json(action_to_json(action)) == action
    state = GameState.from_json(_state(rat={"kind": "character", "name": "Rat"}))
    data = {"foes": [{"id": "rat", "kind": " cutpurse "}]}
    assert _parse_foes(data, state, "pc", 1) == (Foe("rat", kind="cutpurse"),)
    assert _parse_foes({"foes": [{"id": "rat", "kind": 3}]}, state, "pc", 1) == (Foe("rat"),)


@pytest.mark.parametrize(
    ("old", "new", "error"),
    [
        ('creature = "animal"', 'creature = "monster"', "only a monster, has an attacks"),
        ('weapon = "Fangs"\nmovement', 'weapon = "Bite"\nmovement', "'Bite' is not in"),
        ('"animal"\nhp = 9', '"animal"\nhp = 0', "hp must be a whole number"),
        ("Tracking = 15 }", "Tracking = 25 }", "skills must map"),
        (
            'MIG = 15 }\nskills = { Blades = 14, Evading = 10, Pleading = 13 }\nweapon = "Sword"',
            'MIG = 6 }\nskills = { Blades = 14, Evading = 10, Pleading = 13 }\nweapon = "Greataxe"',
            "too weak to use its weapon",
        ),
    ],
)
def test_a_bad_foe_sheet_is_rejected(tmp_path: Path, old: str, new: str, error: str) -> None:
    text = (SAMPLE / "rules.toml").read_text()
    assert old in text
    (tmp_path / "rules.toml").write_text(text.replace(old, new))
    with pytest.raises(RulesPackError, match=error):
        load_rules_pack(tmp_path)


def test_a_foe_sheet_without_a_weapon_needs_an_unarmed_attack(tmp_path: Path) -> None:
    text = (SAMPLE / "rules.toml").read_text().replace('weapon = "Club"\narmor', "armor")
    (tmp_path / "rules.toml").write_text(text)
    assert load_rules_pack(tmp_path).foes["cutpurse"].weapon is None  # Fists, unarmed
    fists = text.replace(
        'creature = "humanoid"\nhp = 7', 'creature = "humanoid"\nhp = 7\nweapon = "Fists"'
    )
    (tmp_path / "rules.toml").write_text(fists)
    assert load_rules_pack(tmp_path).foes["cutpurse"].weapon is None  # bare hands aren't held
    (tmp_path / "rules.toml").write_text(text.replace('unarmed = "Fists"', ""))
    with pytest.raises(RulesPackError, match="without a weapon needs combat.unarmed"):
        load_rules_pack(tmp_path)


def test_a_sheet_foe_attacks_as_far_as_its_weapon_reaches() -> None:
    from aigm.rulesets.d20 import fight as fights

    long = {"kind": "character", "foe_kind": "cutpurse", "weapon": "Hookblade", "hp": 7}
    long |= {"skills": {"Blades": 20}, "movement": 0}
    state = _state(rat=long)
    fight = fights.join(None, ["pc", "rat"], ["pc"], Dice(1))
    state["fight"] = fights.with_distance(fight, "rat", 3)  # Hookblade reaches 4 m
    result = _fight(state, Foe("rat"))
    assert [a["name"] for a in result.details["attacks"]] == ["rat"]
    assert RS._foe_reach(long) == 4 and RS._foe_reach({"attack": 9}) == RS.pack.reach


def test_foe_numbers_stay_under_the_packs_highest_attribute(tmp_path: Path) -> None:
    text = (SAMPLE / "rules.toml").read_text().replace("Tracking = 15 }", "Tracking = 20 }")
    (tmp_path / "rules.toml").write_text(text)
    assert load_rules_pack(tmp_path).foes["marsh-hound"].skills["Tracking"] == 20
    low = text.replace("{ up_to = 20, chance = 10 }", "{ up_to = 18, chance = 10 }")
    (tmp_path / "rules.toml").write_text(low)
    with pytest.raises(RulesPackError, match="skills must map known names to 1-18"):
        load_rules_pack(tmp_path)
