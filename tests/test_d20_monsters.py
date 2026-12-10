"""Monster sheets and their attack tables (D-054, issue #211): a D6 row rolled by code,
never the same twice in a row, a hit without a roll that can be dodged but not parried,
natural armor, resistances and immunities, and the shared row effects."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm import registry
from aigm.dice import Dice, Roll
from aigm.ruleset import Action, Foe, Resolution, RulesPackError
from aigm.rulesets.d20 import D20, _Changes
from aigm.rulesets.d20 import fight as fights
from aigm.rulesets.d20.pack import MonsterAttack, load_rules_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
RS = registry.load("d20", SAMPLE)
assert isinstance(RS, D20)
WYRM = RS.pack.foes["bog-wyrm"]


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


def _wyrm(**extra: object) -> dict:
    return {"kind": "character", "name": "Wyrm", "foe_kind": "bog-wyrm", "hp": 30, **extra}


def _state(fight: bool = True, **wyrm: object) -> dict:
    state = {
        "scene": {"location": None, "present": ["pc", "wyrm"], "summary": ""},
        "entities": {
            "pc": {"kind": "character", **RS.new_character({"name": "Wren"})},
            "wyrm": _wyrm(creature="monster", max_hp=30, **wyrm),
        },
    }
    if fight:  # the wyrm acts first, before Wren's own turn
        state["fight"] = {
            **fights.join(None, ["pc", "wyrm"], ["pc"], Dice(1)),
            "cards": {"wyrm": 1, "pc": 2},
        }
    return state


def test_a_monster_gets_its_sheet() -> None:
    state = _state(fight=False)
    state["entities"]["wyrm"] = {"kind": "character", "name": "Wyrm"}
    action = Action("freeform", "pc", foes=(Foe("wyrm", "weak", "humanoid", "bog-wyrm"),))
    result = RS.resolve_attacks(action, None, state, Dice(1))
    sheet = {d.path: d.value for d in result.deltas if d.target == "wyrm" and d.op == "set"}
    assert sheet["creature"] == "monster" and sheet["hp"] == 30
    assert sheet["natural_armor"] == 2 and sheet["ferocity"] == 2 and sheet["size"] == "large"
    assert sheet["resist"] == ["slash"] and sheet["immune"] == ["blunt"]
    assert "weapon" not in sheet and "danger" not in sheet


def test_code_rolls_the_row_and_never_repeats_the_last() -> None:
    changes = _Changes(_state())
    assert RS._monster_row(changes, "wyrm", Scripted(2), "Wyrm") is WYRM.attacks[1]
    assert changes["wyrm"]["last_attack"] == 2
    assert RS._monster_row(changes, "wyrm", Scripted(2), "Wyrm") is WYRM.attacks[2]  # next row
    changes["wyrm"]["last_attack"] = 6
    assert RS._monster_row(changes, "wyrm", Scripted(6), "Wyrm") is WYRM.attacks[0]  # wraps
    assert RS._monster_row(_Changes(_state()), "pc", Scripted(1), "Wren") is None


def test_a_monster_attack_hits_without_a_roll_and_shows_its_row() -> None:
    state = _state(last_attack=5)
    action = Action("freeform", "pc", foes=(Foe("wyrm"),))
    result = RS.resolve_attacks(action, None, state, Dice(3))
    (attack,) = result.details["attacks"]
    assert attack["move"] in [row.text for row in WYRM.attacks]
    assert attack["hit"] or attack["defended"]
    assert any(d.path == "last_attack" for d in result.deltas)
    assert f"({attack['move']})" in RS.narration_brief(result)
    assert result == RS.resolve_attacks(action, None, state, Dice(3))  # replays from the seed


def test_a_monster_attack_can_be_dodged_but_not_parried() -> None:
    for seed in range(40):
        state = _state()
        action = Action("freeform", "pc", foes=(Foe("wyrm"),))
        choices = RS.defence_choices(action, Resolution(True, ""), state, Dice(seed), "before")
        if choices:
            break
    parry, dodge, take = choices
    assert not parry.enabled and "not parried" in parry.reason
    assert dodge.enabled and take.enabled


def test_monster_damage_uses_its_dice_less_armor_unless_the_row_ignores_it() -> None:
    pc = {"armor": "Leather"}  # 1, and 2 more against blunt
    tail, bile = WYRM.attacks[0], WYRM.attacks[3]
    assert RS._monster_damage(tail, pc, Scripted(4, 3), "Wyrm") == 7 - 3
    assert RS._monster_damage(bile, pc, Scripted(4), "Wyrm") == 4
    assert RS._monster_damage(WYRM.attacks[4], pc, Scripted(), "Wyrm") == 0  # no damage dice


def test_row_effects_knock_down_push_and_give_a_condition() -> None:
    state = _state()
    changes = _Changes(state)
    fight, out = RS._monster_effect(
        WYRM.attacks[0], state, state["fight"], changes, "wyrm", "pc", Dice(1), "pc"
    )
    assert fights.is_prone(fight, "pc") and out["log"] == ["Wren is knocked down"]
    fight, _ = RS._monster_effect(
        WYRM.attacks[2], state, fight, changes, "wyrm", "pc", Dice(1), "pc"
    )
    assert fights.distance(fight, "wyrm") == 4
    RS._monster_effect(WYRM.attacks[3], state, fight, changes, "wyrm", "pc", Dice(1), "pc")
    assert changes["pc"]["conditions"] == ["clumsy"]
    _, held = RS._monster_effect(
        WYRM.attacks[5], state, fight, changes, "wyrm", "pc", Dice(1), "pc"
    )
    assert "held fast" in held["log"][0]  # D-111: a real hold now
    assert changes["pc"]["lasting"][-1]["caster"] == "wyrm"


def test_a_fear_row_makes_a_fear_attack_that_cannot_be_dodged() -> None:
    state = _state(last_attack=1)
    changes = _Changes(state)
    _, out = RS._monster_effect(
        WYRM.attacks[4], state, state["fight"], changes, "wyrm", "pc", Dice(2), "pc"
    )
    assert out["log"] and "drowning wail" in out["log"][0]
    action = Action("freeform", "pc", foes=(Foe("wyrm"),))
    # Row 5 is the fear row: no defence pause, the fear test runs at once.
    pause = RS.defence_choices(action, Resolution(True, ""), state, Scripted(5), "before")
    assert pause == []
    tail = RS.defence_choices(action, Resolution(True, ""), state, Scripted(1), "before")
    assert [c.id for c in tail] == ["parry", "dodge", "take"]


def test_natural_armor_resistance_and_immunity() -> None:
    wyrm = _wyrm(natural_armor=2, resist=["slash"], immune=["blunt"])
    assert RS._armor(wyrm, "slash") == 2
    assert RS._resisted(wyrm, "slash", 7) == 4  # half, rounded up
    assert RS._resisted(wyrm, "blunt", 7) == 0
    assert RS._resisted(wyrm, "pierce", 7) == 7
    state = _state(natural_armor=2, resist=["slash"], immune=["blunt"])
    # Wren's sword: rolls 5 under Blades, d8 gives 8, d4 bonus 3: 11 less 2 armor, halved.
    result = RS.resolve(RS.press("pc", "attack", "wyrm", state), state, Scripted(5, 8, 3))
    (hp,) = [d.value for d in result.deltas if d.target == "wyrm" and d.path == "hp"]
    assert hp == 30 - 5


def test_a_monster_free_attack_brings_its_rows_effect() -> None:
    state = _state(last_attack=1)
    # A failed evade roll (20), then row 4 (bile: d4 ignoring armor, and clumsy), d4 gives 2.
    result = RS.resolve(Action("move", "pc", {}), state, Scripted(20, 4, 2))
    (free,) = result.details["free"]
    assert free["hit"] and free["damage"] == 2
    assert free["effects"] == [WYRM.attacks[3].text, "Wren is clumsy"]
    assert any(d.path == "conditions" and d.value == ["clumsy"] for d in result.deltas)
    assert "Wren is clumsy." in RS.narration_brief(result)


@pytest.mark.parametrize(
    ("old", "new", "error"),
    [
        ('creature = "monster"\nhp = 30', 'creature = "animal"\nhp = 30', "only a monster"),
        (
            '  { text = "It coils around its prey.", effect = "held", escape = "MIG", '
            "hold_damage = [1, 4], parry = true },\n",
            "",
            "6 rows",
        ),
        ('effect = "held"', 'effect = "burn"', "effect must be one of"),
        ('condition = "clumsy"', 'condition = "giddy"', "names one of the pack's conditions"),
        ("push = 4", "push = 0", "gives the meters as push"),
    ],
)
def test_a_bad_monster_sheet_is_rejected(tmp_path: Path, old: str, new: str, error: str) -> None:
    text = (SAMPLE / "rules.toml").read_text()
    assert old in text
    (tmp_path / "rules.toml").write_text(text.replace(old, new))
    with pytest.raises(RulesPackError, match=error):
        load_rules_pack(tmp_path)


def test_a_monster_attack_row_is_pack_data() -> None:
    assert isinstance(WYRM.attacks[0], MonsterAttack) and len(WYRM.attacks) == 6
