"""Dragons and demons on dodge and parry, armor wear, donning time, visors and mount armor
(D-140, issue #597)."""

from __future__ import annotations

from pathlib import Path

import pytest
from aigm_d20 import D20, D20Roll, equipment, gear, riding
from aigm_d20 import fight as fights
from aigm_d20.pack import load_rules_pack

from aigm.dice import Dice, Roll
from aigm.ruleset import Action, IntentError, StateDelta

SAMPLE = Path(__file__).resolve().parents[3] / "playtests" / "rules" / "sample"
SWITCHES = "defence_rolls = true\narmor_wear = true\ndon_time = true\nmount_armor = true\n"
EXTRA = """
[helmets.Sallet]
value = 1
bane = ["Noticing"]
visor = "Greathelm"
metal = true
"""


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


@pytest.fixture(scope="module")
def rules(tmp_path_factory: pytest.TempPathFactory) -> D20:
    folder = tmp_path_factory.mktemp("pack")
    text = (SAMPLE / "rules.toml").read_text().replace("[gear]\n", "[gear]\n" + SWITCHES, 1)
    text = text.replace("[combat]\n", '[combat]\ncrafting_skill = "Mending"\n', 1)
    (folder / "rules.toml").write_text(text + EXTRA)
    return D20(load_rules_pack(folder))


def _state(rules: D20, **pc: object) -> dict:
    fight = fights.join(None, ["pc", "orc"], ["pc"], Dice(1))
    foe = {"kind": "character", "name": "Orc", "hp": 12, "max_hp": 12, "attack": 20, "damage": 4}
    me = {"kind": "character", **rules.new_character({"name": "Wren"}), "armor": None, **pc}
    return {
        "scene": {"location": None, "present": ["pc", "orc", "ash"], "summary": ""},
        "party": ["pc"],
        "fight": {**fight, "cards": {"pc": 1, "orc": 2}},
        "entities": {"pc": me, "orc": foe, "ash": {"kind": "character", "name": "Ash"}},
    }


def _roll(natural: int) -> D20Roll:
    return D20Roll(12, (natural,), natural, natural <= 12)


def test_a_demon_on_a_dodge_knocks_down_and_dents_armor(rules: D20) -> None:
    state = _state(rules, armor="Plate", helmet="Visor")
    char = state["entities"]["pc"]
    fight, worn, lines = rules._defence_after("dodge", _roll(20), char, "pc", state["fight"])
    assert fights.is_prone(fight, "pc")
    assert worn == {equipment.DENTS: {"Plate": 1}}
    assert lines == ["Wren stumbles and falls", "Wren's plate is dented"]
    dented = {**char, **worn}
    assert rules._armor(dented, "slash") == rules._armor(char, "slash") - 1
    fight, worn, _ = rules._defence_after("parry", _roll(20), char, "pc", state["fight"])
    assert not fights.is_prone(fight, "pc") and worn
    assert rules._defence_after("dodge", _roll(5), char, "pc", state["fight"])[1] == {}


def test_a_dragon_on_a_dodge_moves_up_to_four_meters(rules: D20) -> None:
    near = rules._step_choice({"move": "dodge", "apart": 2, "attacker": "Orc", "far": True})
    assert "4" in dict(near.options) and "up to 4 m" in near.hint
    plain = rules._step_choice({"move": "dodge", "apart": 2, "attacker": "Orc"})
    assert "4" not in dict(plain.options)


def test_dented_armor_is_mended_with_tools_and_crafting(rules: D20) -> None:
    state = _state(rules, armor="Plate", crafting_tools=True)
    state["fight"] = None
    state["entities"]["pc"][equipment.DENTS] = {"Plate": 2}
    result = rules.resolve(Action("repair", "pc", {"item": "Plate"}), state, Scripted(1))
    assert result.success and "mends the Plate over a shift" in result.summary
    assert StateDelta("set", "pc", equipment.DENTS, None) in result.deltas
    state["entities"]["pc"]["crafting_tools"] = False
    with pytest.raises(IntentError, match="tools"):
        rules.resolve(Action("repair", "pc", {"item": "Plate"}), state, Scripted(1))


def test_armor_takes_a_round_a_point_to_put_on_in_a_fight(rules: D20) -> None:
    state = _state(rules, items={"Plate": 1})
    put_on = Action("put_on", "pc", {"slot": "armor", "item": "Plate"})
    result = rules.resolve(put_on, state, Dice(1))
    busy = {"slot": "armor", "left": 3, "on": True}  # Plate is 3; this turn's upkeep counts one
    assert StateDelta("set", "pc", equipment.DONNING, busy) in result.deltas
    assert "busy 2 more rounds" in result.summary
    char = {**state["entities"]["pc"], "armor": "Plate", equipment.DONNING: busy}
    assert rules._worn_armor(char) == []
    state["entities"]["pc"].update(armor="Plate", **{equipment.DONNING: busy})
    assert "busy with their armor" in (rules.cannot_act(Action("attack", "pc"), state) or "")
    upkeep = rules.upkeep(state, Dice(1))  # the same turn's upkeep, as the pipeline runs it
    assert upkeep is not None
    assert StateDelta("set", "pc", equipment.DONNING, {**busy, "left": 2}) in upkeep.deltas
    helped = Action("put_on", "pc", {"slot": "armor", "item": "Plate", "helper": "ash"})
    fresh = _state(rules, items={"Plate": 1})
    fresh["party"].append("ash")
    after = rules.resolve(helped, fresh, Dice(1))
    assert StateDelta("set", "pc", equipment.DONNING, {**busy, "left": 2}) in after.deltas
    by_foe = Action("put_on", "pc", {"slot": "armor", "item": "Plate", "helper": "orc"})
    alone = rules.resolve(by_foe, _state(rules, items={"Plate": 1}), Dice(1))
    assert StateDelta("set", "pc", equipment.DONNING, busy) in alone.deltas  # no help


def test_a_visor_switches_the_helmet_it_counts_as(rules: D20) -> None:
    state = _state(rules, helmet="Sallet")
    assert rules._armor(state["entities"]["pc"], "slash") == 1
    result = rules.resolve(Action("visor", "pc"), state, Dice(1))
    assert "lowers the visor" in result.summary
    state["entities"]["pc"][equipment.VISOR] = True
    assert rules._armor(state["entities"]["pc"], "slash") == 3
    assert "visor" in str(gear.schema(rules))
    with pytest.raises(IntentError, match="no helmet with a visor"):
        rules.resolve(Action("visor", "pc"), _state(rules, helmet="Visor"), Dice(1))


def test_armor_on_a_mount_slows_it_and_takes_off_damage(rules: D20) -> None:
    state = _state(rules, items={"War pony": 1, "Plate": 1}, riding="War pony")
    put_on = Action("put_on", "pc", {"slot": "mount", "item": "Plate"})
    result = rules.resolve(put_on, state, Dice(1))
    assert "puts the Plate on the war pony" in result.summary
    rider = {**state["entities"]["pc"], equipment.MOUNT_ARMOR: {"War pony": "Plate"}}
    assert riding.movement(rules, rider) == 16 - 3
    assert riding.armor(rules, rider) == 3


def test_a_dent_stays_with_its_piece_and_is_mended_carried(rules: D20) -> None:
    state = _state(rules, armor="Leather", items={"Plate": 1}, crafting_tools=True)
    state["fight"] = None
    state["entities"]["pc"][equipment.DENTS] = {"Plate": 1}
    assert rules._armor(state["entities"]["pc"], "slash") == 1  # the leather is whole
    result = rules.resolve(Action("repair", "pc", {"item": "Plate"}), state, Scripted(1))
    assert result.success and StateDelta("set", "pc", equipment.DENTS, None) in result.deltas
