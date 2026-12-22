"""Summons, bringing back the dead and magic items (D-101, issue #387)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aigm import registry
from aigm.dice import Dice, Roll
from aigm.ruleset import Action, IntentError, Resolution
from aigm.rulesets.d20 import D20, ROUND, _Changes, arcana, lasting
from aigm.rulesets.d20 import fight as fights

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


SPELLS = [
    "Call the hound", "Turn back the tide", "Knot the current", "Fill the shell",
    "Set in stone", "Brine dart", "Tide shell",
]  # fmt: skip


def _state(fight: bool = False, **pc: object) -> dict:
    sheet = RS.new_character({"name": "Wren"})
    mage = {
        **sheet,
        "kind": "character",
        "RES": 12,
        "skills": {**sheet["skills"], "Tidecraft": 15},
        "spells": SPELLS,
        "prepared": SPELLS,
        "items": {"Spellbook": 1, "Sea glass": 1},
        "wp": 15,
        "max_wp": 15,
        **pc,
    }
    friend = {
        "kind": "character",
        "name": "Kerri",
        "hp": 0,
        "max_hp": 10,
        "dead": True,
        "died_at": 0,
        "skills": {"Blades": 12, "Sneaking": 5},
    }
    state: dict = {
        "scene": {"location": None, "present": ["pc", "kerri"], "summary": ""},
        "entities": {"pc": mage, "kerri": friend},
        "party": ["pc"],
        "clock": 0,
    }
    if fight:
        state["fight"] = {**fights.join(None, ["pc"], ["pc"], Dice(1)), "cards": {"pc": 1}}
    return state


def _cast(state: dict, dice: Dice, spell: str, **params: object) -> Resolution:
    return RS.resolve(Action("cast", "pc", {"spell": spell, **params}), state, dice)


def _sets(result: Resolution) -> dict:
    return {(d.target, d.path): d.value for d in result.deltas if d.op == "set"}


def test_a_summoned_helper_joins_and_leaves_with_concentration() -> None:
    result = _cast(_state(fight=True), Scripted(5), "Call the hound", power=2)
    created = next(d for d in result.deltas if d.op == "create")
    assert created.target == "marsh-hound-1"
    assert created.value["companion"] and created.value["hp"] == 8
    assert created.value["foe_kind"] == "marsh-hound"
    fight = [d.value for d in result.deltas if d.target == "@fight"][-1]
    assert "marsh-hound-1" in fight["joining"]
    assert "A Marsh hound answers the call" in RS.narration_brief(result)
    state = _state()
    state["entities"]["marsh-hound-1"] = {**created.value, "id": "marsh-hound-1"}
    changes = _Changes(state)
    lines = lasting.end_concentration(changes, "pc")
    assert lines == ["Marsh hound fades away"]
    assert any(d.op == "remove" and d.value == "marsh-hound-1" for d in changes.deltas)


def test_bringing_back_the_dead_once_in_time() -> None:
    state = _state()
    result = _cast(state, Scripted(5), "Turn back the tide", target="kerri")
    sets = _sets(result)
    assert sets[("kerri", "dead")] is None and sets[("kerri", "hp")] == 1
    assert sets[("kerri", "skills")] == {"Blades": 11, "Sneaking": 4}
    assert sets[("pc", "RES")] == 11
    state["entities"]["kerri"]["raised"] = True
    again = _cast(state, Scripted(5), "Turn back the tide", target="kerri")
    assert "one try" in again.details["spell_rows"][0]["note"]


def test_too_long_dead() -> None:
    state = _state()
    state["clock"] = 10 * ROUND
    result = _cast(state, Scripted(5), "Turn back the tide", target="kerri")
    assert "too long" in result.details["spell_rows"][0]["note"]
    assert _sets(result)[("kerri", "raised")] is True  # the one try is spent


def test_death_is_timed() -> None:
    changes = _Changes({**_state(), "clock": 7})
    changes.set("pc", "dead", True)
    assert changes["pc"]["died_at"] == 7


def test_a_death_in_passing_time_counts_from_when_it_happened() -> None:
    # issue #802: dead at round 3 of a skip that started at 0; power 1 allows one round
    changes = _Changes(_state())
    changes.kill("pc", 3 * ROUND)
    assert changes["pc"]["died_at"] == 3 * ROUND
    for clock, raised in ((4 * ROUND, True), (4 * ROUND + 1, False)):
        state = _state()
        state["clock"] = clock
        state["entities"]["kerri"]["died_at"] = 3 * ROUND
        result = _cast(state, Scripted(5), "Turn back the tide", target="kerri", power=1)
        assert (_sets(result).get(("kerri", "dead"), True) is None) is raised


def test_a_spell_bound_into_an_item_is_cast_with_the_users_wp_and_no_roll() -> None:
    state = _state()
    knot = _cast(state, Scripted(5), "Knot the current", item="Sea glass", bound_spell="Tide shell",
                 power=2)  # fmt: skip
    table = _sets(knot)[("pc", arcana.BOUND)]
    assert table == {"Sea glass": {"spell": "Tide shell", "power": 2}}
    state["entities"]["pc"] = {**state["entities"]["pc"], arcana.BOUND: table, "wp": 0}
    with pytest.raises(IntentError, match="needs 4 WP"):  # the user pays (issue #419)
        _cast(state, Dice(1), "Tide shell", from_item="Sea glass")
    state["entities"]["pc"]["wp"] = 5
    used = _cast(state, Dice(1), "Tide shell", from_item="Sea glass")
    sets = _sets(used)
    assert used.success and sets[("pc", arcana.BOUND)] == {} and sets[("pc", "wp")] == 1
    assert sets[("pc", lasting.LASTING)][0]["power"] == 2
    with pytest.raises(IntentError):
        _cast(state, Dice(1), "Knot the current", item="Rope", bound_spell="Tide shell")


def test_wp_stored_in_an_item_pays_for_a_spell() -> None:
    state = _state()
    filled = _cast(state, Scripted(5), "Fill the shell", item="Sea glass", amount=9)
    sets = _sets(filled)
    assert sets[("pc", arcana.STORES)] == {"Sea glass": 5}
    state["entities"]["pc"] = {**state["entities"]["pc"], arcana.STORES: {"Sea glass": 5}, "wp": 1}
    paid = _cast(state, Scripted(5), "Tide shell", wp_from="Sea glass")
    assert _sets(paid)[("pc", arcana.STORES)] == {"Sea glass": 3}


def test_permanence_keeps_a_running_spell() -> None:
    state = _state()
    state["entities"]["kerri"] = {"kind": "character", "name": "Kerri", "hp": 5, "max_hp": 5,
        lasting.LASTING: [{"spell": "Tide shell", "effect": "boost", "power": 1, "caster": "pc",
                           "until": 99, "boost": "armor", "amount": 1, "boosts": []}]}  # fmt: skip
    result = _cast(state, Scripted(5), "Set in stone", target="kerri", keep="Tide shell")
    (entry,) = _sets(result)[("kerri", lasting.LASTING)]
    assert entry["until"] is None


def _scaled(**spells: dict) -> D20:
    from dataclasses import replace

    table = {**RS.pack.spells}
    for name, fields in spells.items():
        table[name] = replace(table[name], **fields)
    return D20(replace(RS.pack, spells=table))


def test_a_per_level_table_sets_wp_moved_and_a_helpers_damage() -> None:  # issue #458
    from aigm.rulesets.d20 import monsters

    rs = _scaled(
        **{
            "Share strength": {"level_dice": ((4, 1), (8, 1), (12, 1))},
            "Call the hound": {"summons": "bog-wyrm", "level_dice": ((1, 6), (2, 6), (3, 6))},
        }
    )
    for power, moved in ((1, 4), (2, 8), (3, 12)):
        state = _state(wp=8, max_wp=30, spells=[*SPELLS, "Share strength"],
                       prepared=[*SPELLS, "Share strength"])  # fmt: skip
        state["entities"]["kerri"].update(dead=False, hp=5, wp=15, max_wp=15)
        action = Action(
            "cast", "pc", {"spell": "Share strength", "target": "kerri", "direction": "take",
                           "power": power}
        )  # fmt: skip
        result = rs.resolve(action, state, Scripted(5))
        assert result.details["spell_rows"][0]["moved"] == moved
    helpers = {}
    for power in (1, 3):
        action = Action("cast", "pc", {"spell": "Call the hound", "power": power})
        result = rs.resolve(action, _state(fight=True), Scripted(5))
        helpers[power] = next(d.value for d in result.deltas if d.op == "create")
    assert helpers[1][arcana.ATTACK_DICE] == [1, 6] and helpers[3][arcana.ATTACK_DICE] == [3, 6]
    teeth = rs.pack.foes["bog-wyrm"].attacks[2]  # needle teeth: 1D10 on the sheet
    target = {"name": "Orc", "hp": 20}
    for power, count in ((1, 1), (3, 3)):
        dice = Dice(1)
        monsters.blow(rs, teeth, helpers[power], target, dice, "Bog wyrm", False)
        assert [len(r.results) for r in dice.log if r.label == "Bog wyrm damage"] == [count]


def test_resurrection_windows_and_a_rolled_loss_in_named_skills() -> None:  # issue #458
    from aigm.rulesets.d20 import DAY

    rs = _scaled(
        **{
            "Turn back the tide": {
                "within": ("shift", "day", "week"),
                "loss_dice": (1, 3),
                "loss_skills": ("MIG",),
                "loss_floor": 3,
            }
        }
    )

    def raise_(clock: int, power: int, *rolls: int) -> Resolution:
        state = {**_state(), "clock": clock}
        state["entities"]["kerri"]["skills"] = {"Blades": 12, "Brawling": 4, "Sneaking": 5}
        action = Action("cast", "pc", {"spell": "Turn back the tide", "target": "kerri",
                                       "power": power})  # fmt: skip
        return rs.resolve(action, state, Scripted(5, *rolls))

    late = raise_(2 * DAY, 2)
    assert "too long" in late.details["spell_rows"][0]["note"]
    week = raise_(2 * DAY, 3, 2)
    assert _sets(week)[("kerri", "skills")] == {"Blades": 10, "Brawling": 3, "Sneaking": 5}
    again = raise_(2 * DAY, 3, 2)
    assert _sets(again) == _sets(week)  # replayable from the same rolls


def test_a_pack_spell_can_give_level_dice_without_dice(tmp_path: Path) -> None:  # issue #458
    from aigm.rulesets.d20.pack import load_rules_pack

    text = (SAMPLE / "rules.toml").read_text()
    old = 'effect = "transfer"\ncreatures = ["humanoid"]\ndice = [1, 6]'
    assert old in text
    new = 'effect = "transfer"\ncreatures = ["humanoid"]\nlevel_dice = [[4, 1], [8, 1], [12, 1]]'
    (tmp_path / "rules.toml").write_text(text.replace(old, new))
    spell = load_rules_pack(tmp_path).spells["Share strength"]
    assert spell.dice is None and spell.level_dice == ((4, 1), (8, 1), (12, 1))

    shatter = text.replace(
        old, 'effect = "shatter"\ncreatures = ["humanoid"]\nlevel_dice = [[1, 6]]'
    )
    (tmp_path / "rules.toml").write_text(shatter)
    with pytest.raises(ValueError, match="shatter needs dice"):
        load_rules_pack(tmp_path)

    hound = text.replace(
        'summons = "marsh-hound"', 'summons = "marsh-hound"\nlevel_dice = [[1, 6]]'
    )
    (tmp_path / "rules.toml").write_text(hound)
    with pytest.raises(ValueError, match="summons with attacks"):
        load_rules_pack(tmp_path)
