"""Remaining d20 melee rules from issue 161, with invented gear and seeded rolls."""

from dataclasses import replace
from pathlib import Path

import pytest

from aigm.core import FIGHT_TARGET
from aigm.dice import Dice
from aigm.ruleset import Action, Foe, IntentError, Pick, Resolution
from aigm.rulesets.d20 import D20
from aigm.rulesets.d20.pack import load_rules_pack

SAMPLE = Path(__file__).resolve().parents[1] / "playtests" / "rules" / "sample"
PACK = load_rules_pack(SAMPLE)
GUARD = replace(PACK.weapons["Club"], durability=1)
RULES = D20(replace(PACK, crafting_skill="Mending", weapons={**PACK.weapons, "Guard": GUARD}))
FOES = (Foe("raider"),)


def state(**foe: object) -> dict:
    pc = {"kind": "character", **RULES.new_character({"name": "Wren"})}
    raider = {
        "kind": "character",
        "name": "Raider",
        "hp": 20,
        "max_hp": 20,
        "attack": 13,
        "damage": 4,
        "weapon": "Club",
        **foe,
    }
    return {
        "entities": {"p": pc, "raider": raider},
        "scene": {"location": None, "present": ["p", "raider"], "summary": ""},
        "fight": {
            "round": 1,
            "pcs": ["p"],
            "fighters": ["p", "raider"],
            "joining": [],
            "cards": {"p": 1, "raider": 2},
        },
        "party": ["p"],
    }


@pytest.mark.parametrize("move", ["disarm", "grapple"])
def test_maneuvers_are_opposed_and_monsters_are_ineligible(move: str) -> None:
    game = state()
    order = RULES.press("p", move, "raider", game)
    dice = Dice(1)
    result = RULES.resolve(order, game, dice)
    assert RULES.resolve(order, game, Dice(1)) == result
    assert result.success and result.details[move]
    assert [r.results for r in dice.log][:2] == [(5,), (19,)]  # then where a weapon lands
    assert ("raider", "dropped_weapon", "Club") in [
        (d.target, d.path, d.value) for d in result.deltas
    ]
    assert ("raider", "weapon", None) in [(d.target, d.path, d.value) for d in result.deltas]
    assert all(d.path != "hp" for d in result.deltas)
    game["entities"]["raider"]["creature"] = "monster"
    disabled = next(b for b in RULES.panel("p", game).buttons if b.id == move)
    assert not disabled.enabled
    dice = Dice(1)
    with pytest.raises(IntentError, match="monster"):
        RULES.resolve(order, game, dice)
    assert not dice.log


def test_a_grapple_restricts_movement_until_it_is_released() -> None:
    game = state()
    order = RULES.press("p", "grapple", "raider", game)
    result = RULES.resolve(order, game, Dice(1))
    (game["fight"],) = [d.value for d in result.deltas if d.target == FIGHT_TARGET]
    assert game["fight"]["prone"] == ["raider", "p"]
    with pytest.raises(IntentError, match="grapple"):
        RULES.resolve(Action("move", "p"), game, Dice(2))
    release = RULES.press("p", "release", None, game)
    assert RULES.resolve(release, game, Dice(2)).deltas[0].value["grapples"] == {}


def test_monster_attacks_cannot_be_parried_and_monsters_cannot_be_shoved() -> None:
    game = state(creature="monster", MIG=11)
    strike = RULES.press("p", "attack", "raider", game)
    result = RULES.resolve(strike, game, Dice(2))
    assert result.success and "shove" not in {c.id for c in RULES.choices(strike, result, game)}
    game["fight"]["cards"] = {"p": 2, "raider": 1}
    hold = Action("hold", "p", foes=FOES)
    offered = RULES.defence_choices(hold, None, game, Dice(18), phase="before")
    assert [c.id for c in offered] == ["dodge", "take"]  # no parry offered (issue #619)
    assert offered[0].enabled
    forged = Resolution(True, "", details={"picks": [{"choice": "parry", "phase": "before"}]})
    hit = RULES.resolve_attacks(hold, forged, game, Dice(18), phase="before")
    assert hit.details["attacks"][0]["hit"] and hit.details["attacks"][0]["defence"] is None


@pytest.mark.parametrize(("seed", "breaks"), [(2, False), (18, True)])
def test_parry_uses_the_chosen_shield_and_breaks_only_above_durability(
    seed: int, breaks: bool
) -> None:
    game = state()
    pc = game["entities"]["p"]
    pc["shield"] = "Guard"
    game["fight"]["cards"] = {"p": 2, "raider": 1}
    hold = Action("hold", "p", foes=FOES)
    offered = RULES.defence_choices(hold, None, game, Dice(seed), phase="before")
    assert offered[0].options == (("Sword", "Sword"), ("Guard", "Guard"))
    pick = {"choice": "parry", "option": "Guard", "phase": "before"}
    result = RULES.resolve_attacks(
        hold, Resolution(True, "", details={"picks": [pick]}), game, Dice(seed), phase="before"
    )
    assert result.details["attacks"][0]["defended"]
    assert result.details["attacks"][0].get("broken") == ("Guard" if breaks else None)
    if breaks:
        (pc["broken_weapons"],) = [d.value for d in result.deltas if d.path == "broken_weapons"]
        offered = RULES.defence_choices(hold, None, game, Dice(seed), phase="before")
        assert offered[0].enabled and offered[0].options == ()  # only the Sword remains


def test_grip_and_repairs_use_equipment_state() -> None:
    game = state()
    pc = game["entities"]["p"]
    pc.update(weapon="Hookblade", shield="Guard", MIG=16)
    attack = Action("attack", "p", {"target": "raider"})
    with pytest.raises(IntentError, match="both hands"):
        RULES.resolve(attack, game, Dice(1))
    pc.update(weapon="Sword", shield=None, broken_weapons=["Sword"])
    with pytest.raises(IntentError, match="broken"):
        RULES.resolve(attack, game, Dice(1))

    game["fight"] = None
    repair = Action("repair", "p", {"item": "Sword"})
    with pytest.raises(IntentError, match="tools"):
        RULES.resolve(repair, game, Dice(1))
    pc["crafting_tools"] = True
    result = RULES.resolve(repair, game, Dice(1))
    assert result.success and result == RULES.resolve(repair, game, Dice(1))
    assert ("broken_weapons", []) in [(d.path, d.value) for d in result.deltas]
    assert sum(d.value for d in result.deltas if d.target == "@clock") == 2160
    failed = RULES.resolve(repair, game, Dice(5))
    assert not failed.success and all(d.path != "broken_weapons" for d in failed.deltas)
    assert sum(d.value for d in failed.deltas if d.target == "@clock") == 2160

    pc.update(broken_weapons=[], weapon_damaged=True)
    artisan = replace(repair, params={**repair.params, "artisan": "raider"})
    with pytest.raises(IntentError, match="artisan"):
        RULES.resolve(artisan, game, Dice(1))
    game["entities"]["raider"]["artisan"] = True
    assert RULES.resolve(artisan, game, Dice(1)).deltas[0].value is False


def test_pack_loads_one_handed_shields_and_repair_settings(tmp_path: Path) -> None:
    raw = (SAMPLE / "rules.toml").read_text()
    raw = raw.replace("[character]", '[character]\nshield = "Club"\ncrafting_tools = true')
    raw = raw.replace("[combat]", '[combat]\ncrafting_skill = "Mending"')
    path = tmp_path / "rules.toml"
    path.write_text(raw)
    rules = D20(load_rules_pack(tmp_path))
    assert rules.pack.crafting_skill == "Mending"
    assert rules.new_character({})["shield"] == "Club"
    assert rules.new_character({})["crafting_tools"] is True


def test_a_grappler_strikes_with_fists_through_crits_and_mishaps() -> None:
    def grappling() -> dict:
        game = state()
        game["entities"]["p"]["weapon"] = "Spear"  # piercing, but unused while grappling
        game["fight"]["grapples"] = {"p": "raider"}
        return game

    strike = Action("attack", "p", {"target": "raider"})
    game = grappling()
    crit = RULES.resolve(strike, game, Dice(31))
    assert crit.details["crit"] and crit.details["skill"] == "Brawling"
    armor = next(c for c in RULES.choices(strike, crit, game) if c.id == "crit_armor")
    assert not armor.enabled
    with pytest.raises(IntentError, match="piercing"):
        RULES.choose(strike, crit, Pick("crit_armor"), game, Dice(1))
    game = grappling()
    unarmed = RULES.pack.weapons[RULES.pack.unarmed]
    assert all(m.effect == "none" for m in RULES._mishaps(game["entities"]["p"], unarmed))
    fumble = RULES.resolve(strike, game, Dice(421))  # two 20s: the holder rolls with a boon
    assert fumble.details["natural"] == 20
    assert all(d.path not in ("weapon", "weapon_damaged", "dropped_weapon") for d in fumble.deltas)
