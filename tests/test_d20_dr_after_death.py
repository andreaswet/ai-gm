"""Bones that reform, and coming back after death as an optional class (#488)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from aigm.dice import Dice
from aigm.dice import Roll as DiceRoll
from aigm.rulesets.d20_dr import D20DR, with_rules_pack
from aigm.rulesets.d20_dr.rolls import Roll
from aigm.rulesets.d20_dr.sheet import Changes, take_damage

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "d20_dr-sample"


class Script(Dice):
    def __init__(self, *values: int) -> None:
        super().__init__(0)
        self.values = list(values)

    def roll(self, count: int, sides: int, label: str = "") -> tuple[int, ...]:
        if self.values:
            out = tuple(self.values.pop(0) for _ in range(count))
            assert all(1 <= v <= sides for v in out), (label, out, sides)
            self.log.append(DiceRoll(label, sides, out))
            return out
        return super().roll(count, sides, label)


@pytest.fixture
def rs() -> D20DR:
    return with_rules_pack(SAMPLE)


def _state(rs: D20DR, **ann) -> dict:
    base = {**rs.new_character({"name": "Ann"}), "kind": "character", "hp": 2, "max_hp": 8}
    base.update(ann)
    return {"entities": {"ann": base}, "party": ["ann"], "scene": {"present": ["ann"]}}


def test_bones_reform_when_the_killing_dice_roll_low(rs):
    changes = Changes(_state(rs, features=["knitting bones"]))
    take_damage(changes, "ann", 5, Script(2), rs.pack, pc=True, spec=Roll(1, 6))
    assert changes["ann"]["hp"] == 1 and not changes["ann"].get("dead")
    assert "Ann's knitting bones: rolls 2 (3 or less), comes back with 1 HP." in changes.notes


def test_reforming_ends_bleeding(rs):
    changes = Changes(_state(rs, features=["knitting bones"], hp=0, bleeding={"dies_at": 99}))
    take_damage(changes, "ann", 3, Script(1), rs.pack, pc=True, spec=Roll(1, 6))
    assert changes["ann"]["hp"] == 1 and changes["ann"]["bleeding"] is None


def test_magic_with_a_spirit_bonus_still_offers_its_dice(rs):
    from aigm.rulesets.d20_dr import casting
    from aigm.rulesets.d20_dr.magic import Effect

    smite = Effect("Smite", "harm", roll=Roll(1, 6), spirit=True)
    changes = Changes(_state(rs, features=["knitting bones"]))
    changes._entities["zed"] = {"kind": "character", "name": "Zed", "spirit": 0}
    casting.apply(smite, rs.pack, changes, "zed", ["ann"], Script(5, 2), ["ann"])
    assert changes["ann"]["hp"] == 1 and not changes["ann"].get("dead")


def test_a_backlash_with_dice_offers_the_reroll_too(rs):
    from aigm.rulesets.d20_dr import casting
    from aigm.rulesets.d20_dr.magic import Effect

    hurt = Effect("Backlash", "self_harm", roll=Roll(1, 4))
    changes = Changes(_state(rs, features=["knitting bones"], hp=1))
    casting.apply(hurt, rs.pack, changes, "ann", ["ann"], Script(4, 1), ["ann"])
    assert changes["ann"]["hp"] == 1 and not changes["ann"].get("dead")


def test_bones_stay_down_on_a_high_roll_or_without_dice(rs):
    changes = Changes(_state(rs, features=["knitting bones"]))
    take_damage(changes, "ann", 5, Script(5), rs.pack, pc=True, spec=Roll(1, 6))
    assert changes["ann"]["dead"] is True
    plain = Changes(_state(rs, features=["knitting bones"]))
    take_damage(plain, "ann", 5, Dice(1), rs.pack, pc=True)
    assert plain["ann"]["dead"] is True


def test_a_foes_killing_blow_is_rolled_again(rs):
    state = _state(rs, features=["knitting bones"], hp=1, agility=0)
    state["entities"]["thug"] = {
        "kind": "character",
        "name": "Thug",
        "hp": 5,
        "max_hp": 5,
        "attacks": [{"name": "Cudgel", "damage": "d4"}],
    }
    # Defence d20 2 fails; cudgel d4 4 kills (1 - 4 < 0); the d4 again: 1, so back at 1 HP.
    from aigm.rulesets.d20_dr import fight

    changes = Changes(state)
    attack = fight.foe_attacks(state["entities"]["thug"], rs.pack)[0]
    fight.defend(rs.pack, changes, "ann", "thug", attack, Script(2, 4, 1), fight.Defence())
    assert changes["ann"]["hp"] == 1 and not changes["ann"].get("dead")


def _after_death(rs: D20DR) -> D20DR:
    creation = replace(rs.pack.creation, after_death="cursed")
    return D20DR(replace(rs.pack, creation=creation))


def test_the_dead_come_back_once_as_the_after_death_class(rs):
    rs = _after_death(rs)
    state = _state(rs, dead=True, hp=0, features=[], strength=0, **{"class": "brawler"})
    assert not rs.campaign_over(state, ["ann"])
    done = rs.upkeep(state, Script(1))  # affliction 1: a drowned sailor's voice
    sets = {d.path: d.value for d in done.deltas if d.target == "ann"}
    assert sets["dead"] is False and sets["hp"] == 1
    assert sets["_calling"] == {"class": "cursed", "kinds": ["a drowned sailor's voice"]}
    assert "drowned voice" in sets["features"] and sets["_risen"] is True
    assert (
        "Ann comes back from death as Cursed: a drowned sailor's voice, with 1 HP."
        in done.details["notes"]
    )
    again = {**state["entities"]["ann"], **sets, "dead": True}
    assert rs.campaign_over({**state, "entities": {"ann": again}}, ["ann"])


def test_no_coming_back_unless_the_pack_allows_it(rs):
    state = _state(rs, dead=True, hp=0)
    assert rs.upkeep(state, Dice(1)) is None
    assert rs.campaign_over(state, ["ann"])


def test_coming_back_keeps_the_class_and_its_level_ups(rs):
    rs = _after_death(rs)
    state = _state(rs, dead=True, hp=0, features=[], **{"class": "hexer"})
    done = rs.upkeep(state, Script(2))
    assert not any(d.path == "class" for d in done.deltas)
    sheet = {**state["entities"]["ann"]}
    for d in done.deltas:
        sheet[d.path] = d.value
    assert ("Cursed", "bones that knit") in rs.sheet_facts(sheet)
    assert ("Main class", "Hexer") in rs.sheet_facts(sheet)


def test_after_death_must_name_an_optional_class(tmp_path):
    import shutil

    shutil.copytree(SAMPLE, tmp_path / "p")
    toml = tmp_path / "p" / "rules.toml"
    toml.write_text(toml.read_text().replace("shot = 3\n", 'shot = 3\nafter_death = "hexer"\n'))
    with pytest.raises(Exception, match="not an optional class"):
        with_rules_pack(tmp_path / "p")


def test_a_lone_hero_with_no_party_comes_back_too(rs):
    rs = _after_death(rs)
    hero = {**rs.new_character({"name": "Ann"}), "kind": "character", "dead": True, "hp": 0}
    state = {"entities": {"player": {**hero, "class": "brawler"}}, "scene": {"present": []}}
    assert not rs.campaign_over(state, ["player"])
    done = rs.upkeep(state, Script(1))
    sets = {d.path: d.value for d in done.deltas if d.target == "player"}
    assert sets["dead"] is False and sets["hp"] == 1


def test_a_derelict_blast_offers_its_dice_again(rs):
    from aigm.rulesets.d20_dr import seafight

    state = _state(rs, features=["knitting bones"], hp=1, agility=0)
    fight_now = {"aboard": {"wreck": ["ann"]}}
    state["entities"]["wreck"] = {"kind": "place", "name": "The Wreck"}
    sail = seafight.Sail(rs.pack, rs.pack.sea, Changes(state), fight_now, Script(6, 2, 4, 1))
    sail.sinking("wreck")  # sinking 6: small blast; agility 2 fails; d6 4 kills; d6 1 reforms
    assert sail.changes["ann"]["hp"] == 1 and not sail.changes["ann"].get("dead")


def test_a_model_cannot_write_the_coming_back_records(rs):
    from aigm.ruleset import StateDelta

    state = _state(rs)
    for key in ("_risen", "_calling"):
        assert not rs.validate_delta(StateDelta("create", "ann", key, True), state)
